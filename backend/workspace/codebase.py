"""An existing codebase as a project's starting point: import it, profile it, run its own tests, and analyze it.

Import copies the code into the project's own repository (code_factory.repo_dir) and never works in the user's
checkout: a git URL is cloned, a local folder is cloned (or copied, when it is not a git repository) and a zip is
unpacked. The profile is deterministic: languages, manifests and the install, build, test and start commands each
come with the file that suggested them, and the user confirms them before anything runs. The baseline run executes
the repository's own code, so it starts only on request: install once with the network (to reach package
registries), then the test command three times without it where this machine can enforce that, recording known
failures and flaky tests. A red baseline is recorded, not refused. The analysis (an AI pass over the code, see
ai.generate 'analyze_codebase') maps the code and proposes as-is requirements, each citing the files and lines it was
read from; the user adds them to the URS as baseline requirements.

The record lives in projects.codebase (JSON).

Change mode (the end of this file) builds the agreed changes into the imported code. The Code Factory works on a branch
of its own (work_branch, from the imported commit), so the imported branch never moves; re-planning sets that branch
and the factory's records aside instead of replacing the repository. The project's own test command is every task's
regression gate, run offline through suite_runner.py, which lets the tests that already failed at the baseline fail
again but nothing else. Each task's worktree shares the dependencies the baseline installed (share_dependencies). The
result is delivered as a patch, or as a branch added to the repository it was imported from (deliver_local).
"""
import fnmatch, json, os, re, shutil, subprocess, sys, tempfile, time, zipfile
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from . import db

MAX_MB = float(os.getenv('SDLC_CODEBASE_MAX_MB', '200'))
MAX_FILES = int(os.getenv('SDLC_CODEBASE_MAX_FILES', '20000'))
INSTALL_TIMEOUT = int(os.getenv('SDLC_CODEBASE_INSTALL_TIMEOUT', '900'))
TEST_TIMEOUT = int(os.getenv('SDLC_CODEBASE_TEST_TIMEOUT', '600'))
BASELINE_RUNS = 3
# Vendored or generated folders: not copied from a plain folder, not counted, not listed for the analysis.
SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', 'env', '__pycache__', '.mypy_cache', '.pytest_cache', '.tox',
             'dist', 'build', 'target', 'bin', 'obj', '.next', '.nuxt', '.gradle', '.idea', '.vscode', 'coverage',
             '.terraform', 'vendor', '.DS_Store'}
GIT_ENV = {'GIT_TERMINAL_PROMPT': '0', 'GIT_ALLOW_PROTOCOL': 'https:ssh:git', 'GIT_CONFIG_NOSYSTEM': '1'}
IDENTITY = ['-c', 'user.name=SDLC Workspace', '-c', 'user.email=sdlc-workspace@localhost']
REVIEW_NOTE = 'Not reviewed: the AI proposed these from the code.'

def repo_path(pid):
    from .code_factory import repo_dir
    return repo_dir(pid)

def record(conn, pid):
    row = conn.execute('SELECT codebase FROM projects WHERE id=?', (pid,)).fetchone()
    if row is None: raise LookupError('Project not found')
    return db.decode(row['codebase']) or None

def save(conn, pid, value):
    conn.execute('UPDATE projects SET codebase=?,updated_at=? WHERE id=?', (db.dump(value), db.now(), pid))
    return value

def build_check(conn, pid, action='Building'):
    """For an imported project, why the build, the factory or a change cannot start yet (raises ValueError); nothing
    for a project that started from scratch. The baseline is required: its test command is the regression gate."""
    rec = record(conn, pid)
    if not rec: return None
    if rec.get('status') == 'importing': raise ValueError(f'{action} waits for the import to finish.')
    if rec.get('status') != 'imported': raise ValueError(f'{action} needs a codebase: the import failed. Import it again on the Codebase page.')
    base = rec.get('baseline') or {}
    if not base:
        raise ValueError(f'{action} needs the baseline first: confirm the commands and run the existing tests on the Codebase '
                         'page, so a change that breaks what already works is caught.')
    if base.get('status') == 'install_failed':
        raise ValueError(f'{action} needs the dependencies installed, and the install command failed. Correct it on the '
                         'Codebase page and run the baseline again.')
    from . import contract
    missing = contract.unconfirmed(rec.get('contract') or {})
    if missing:
        raise ValueError(f"{action} needs the codebase contract confirmed first: {', '.join(missing)}. Review it on the Codebase page, "
                         'so the agents build on what the code really is.')
    return rec

# ---------------------------------------------------------------- import

def safe_git_url(url):
    """The URL to clone, refused unless it is https, ssh or git (no ext::, file:// or local paths)."""
    url = (url or '').strip()
    if re.match(r'^[\w.-]+@[\w.-]+:[\w./~-]+$', url): return url  # scp-like ssh: git@github.com:org/repo.git
    parts = urlsplit(url)
    if parts.scheme not in ('https', 'ssh', 'git') or not parts.hostname or '::' in url:
        raise ValueError('Use an https, ssh or git URL, for example https://github.com/org/repo.git. '
                         'For a repository on this machine, import it as a local folder.')
    return url

def display_url(url):
    """A URL to show and store: never with a password or token in it."""
    parts = urlsplit(url)
    if not parts.scheme or not (parts.username or parts.password): return url
    user = parts.username if parts.scheme == 'ssh' and parts.password is None else ''  # ssh://git@host keeps its user
    netloc = (user + '@' if user else '') + (parts.hostname or '') + (f':{parts.port}' if parts.port else '')
    return urlunsplit((parts.scheme, netloc, parts.path, '', ''))

def _git(args, cwd=None, timeout=600, check=True, protocols=''):
    env = {**os.environ, **GIT_ENV, **({'GIT_ALLOW_PROTOCOL': protocols} if protocols else {})}
    proc = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
    if check and proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip()[-1200:] or f'git {args[0]} failed')
    return proc.stdout.strip()

def _fresh_target(pid):
    target = repo_path(pid)
    if target.exists(): shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    return target

def _commit_all(target, message):
    _git(['init', '-q', '-b', 'main'], cwd=target)
    _git(['add', '-A'], cwd=target)
    _git([*IDENTITY, 'commit', '-q', '--no-verify', '--allow-empty', '-m', message], cwd=target)

def _copy_folder(source, target):
    def ignore(folder, names): return [n for n in names if n in SKIP_DIRS]
    shutil.copytree(source, target, ignore=ignore, symlinks=True)

def _extract_zip(archive, target):
    """Unpack a zip safely: no absolute paths, no '..', no symlinks, bounded size and count. A single top-level folder
    (as in a GitHub download) is stripped."""
    with zipfile.ZipFile(archive) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > MAX_FILES: raise ValueError(f'The archive has {len(infos)} files; the limit is {MAX_FILES}.')
        if sum(i.file_size for i in infos) > MAX_MB * 1024 * 1024: raise ValueError(f'The archive expands past {MAX_MB:.0f} MB.')
        for i in z.infolist():
            name = i.filename.replace('\\', '/')
            if name.startswith('/') or re.match(r'^[A-Za-z]:', name) or '..' in Path(name).parts:
                raise ValueError(f'The archive has an unsafe path: {i.filename}')
            if (i.external_attr >> 16) & 0o170000 == 0o120000: raise ValueError(f'The archive contains a symbolic link: {i.filename}')
        entries = [i for i in z.infolist() if Path(i.filename).parts and Path(i.filename).parts[0] != '__MACOSX']
        tops = {Path(i.filename).parts[0] for i in entries}
        strip = len(tops) == 1 and all(len(Path(i.filename).parts) > 1 or i.is_dir() for i in entries)
        target.mkdir(parents=True)
        for i in infos:
            parts = Path(i.filename.replace('\\', '/')).parts[1 if strip else 0:]
            if not parts or Path(i.filename).parts[0] == '__MACOSX' or any(p in SKIP_DIRS for p in parts[:-1]) or parts[-1] == '.DS_Store': continue
            dest = target.joinpath(*parts)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(dest, 'wb') as out: shutil.copyfileobj(src, out)

def measure(root):
    files = size = 0
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for n in names:
            files += 1
            try: size += (Path(folder) / n).lstat().st_size
            except OSError: pass
    return files, size

def import_codebase(pid, origin, location, archive=''):
    """Bring the code into the project's repository. Returns the facts for the record (no database work here)."""
    target = _fresh_target(pid);warnings = []
    try:
        if origin == 'git':
            url = safe_git_url(location)
            _git(['clone', '--no-recurse-submodules', '-q', url, str(target)], timeout=1800)
            shown = display_url(url)
        elif origin == 'local':
            source = Path(location).expanduser()
            if not source.is_absolute() or not source.is_dir(): raise ValueError('Give the absolute path of a folder on this machine.')
            source = source.resolve();shown = str(source)
            if (source / '.git').exists():
                if _git(['status', '--porcelain'], cwd=source, check=False):
                    warnings.append('The folder has uncommitted changes. Only committed work was imported.')
                _git(['clone', '--no-hardlinks', '--no-recurse-submodules', '-q', str(source), str(target)], timeout=1800, protocols='file')
            else:
                _copy_folder(source, target);_commit_all(target, f'Import {source.name}')
                warnings.append('The folder is not a git repository, so it was imported as one commit with no history.')
        elif origin == 'zip':
            _extract_zip(archive, target);_commit_all(target, f'Import {location}');shown = location
            warnings.append('A zip has no history or remote, so changes will come back as a patch to download.')
        else: raise ValueError('Import from a git URL, a local folder or a zip file.')
        files, size = measure(target)
        if files > MAX_FILES or size > MAX_MB * 1024 * 1024:
            raise ValueError(f'The codebase has {files} files and {size / 1048576:.0f} MB; the limits are {MAX_FILES} files '
                             f'and {MAX_MB:.0f} MB (SDLC_CODEBASE_MAX_FILES, SDLC_CODEBASE_MAX_MB).')
        if files == 0: raise ValueError('The codebase is empty.')
        if (target / '.gitmodules').exists(): warnings.append('Submodules were not imported.')
        branch = _git(['rev-parse', '--abbrev-ref', 'HEAD'], cwd=target)
        return {'origin': origin, 'location': shown, 'branch': branch, 'base_commit': _git(['rev-parse', 'HEAD'], cwd=target),
                'files': files, 'bytes': size, 'warnings': warnings, 'imported_at': db.now()}
    except Exception:
        shutil.rmtree(target, ignore_errors=True);raise
    finally:
        if archive: Path(archive).unlink(missing_ok=True)

# ---------------------------------------------------------------- profile

LANGUAGES = {'.py': 'Python', '.js': 'JavaScript', '.mjs': 'JavaScript', '.cjs': 'JavaScript', '.jsx': 'JavaScript',
             '.ts': 'TypeScript', '.tsx': 'TypeScript', '.java': 'Java', '.kt': 'Kotlin', '.go': 'Go', '.rs': 'Rust',
             '.cs': 'C#', '.rb': 'Ruby', '.php': 'PHP', '.swift': 'Swift', '.c': 'C', '.h': 'C', '.cpp': 'C++',
             '.hpp': 'C++', '.scala': 'Scala', '.vue': 'Vue', '.svelte': 'Svelte', '.html': 'HTML', '.css': 'CSS',
             '.scss': 'CSS', '.sql': 'SQL', '.sh': 'Shell', '.tf': 'Terraform', '.bicep': 'Bicep'}
MANIFESTS = ['package.json', 'pyproject.toml', 'requirements.txt', 'setup.py', 'Pipfile', 'pom.xml', 'build.gradle',
             'build.gradle.kts', 'go.mod', 'Cargo.toml', 'Gemfile', 'composer.json']
CI_FILES = ['.github/workflows/*', '.gitlab-ci.yml', 'azure-pipelines.yml', 'Jenkinsfile', '.circleci/config.yml', 'bitbucket-pipelines.yml']
TEST_GLOBS = {'JavaScript': ['**/*.test.*', '**/*.spec.*', 'test/**', 'tests/**', '__tests__/**'],
              'TypeScript': ['**/*.test.*', '**/*.spec.*', 'test/**', 'tests/**', '__tests__/**'],
              'Python': ['tests/**', 'test/**', '**/test_*.py', '**/*_test.py', '**/conftest.py'],
              'Java': ['src/test/**'], 'Kotlin': ['src/test/**'], 'Go': ['**/*_test.go'], 'Rust': ['tests/**'],
              'C#': ['**/*Tests/**', '**/*.Tests/**', '**/*Test.cs']}

def files_of(root, limit=None):
    """Repository-relative paths, vendored and generated folders left out, sorted."""
    root = Path(root);out = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for n in sorted(names):
            if n == '.DS_Store': continue
            out.append((Path(folder) / n).relative_to(root).as_posix())
            if limit and len(out) >= limit: return out
    return out

def _command(command, source): return {'command': command, 'source': source}

def _read(root, name):
    try: return (Path(root) / name).read_text(encoding='utf-8', errors='replace')
    except OSError: return ''

def _node(root, listing):
    pkg = json.loads(_read(root, 'package.json') or '{}')
    scripts = pkg.get('scripts') or {}
    pm = 'pnpm' if 'pnpm-lock.yaml' in listing else 'yarn' if 'yarn.lock' in listing else 'bun' if 'bun.lockb' in listing else 'npm'
    run = lambda s: f'{pm} test' if s == 'test' else f'{pm} start' if s == 'start' else f'{pm} run {s}'
    has_deps = bool(pkg.get('dependencies') or pkg.get('devDependencies'))
    install = ('npm ci' if 'package-lock.json' in listing else 'npm install') if pm == 'npm' else f'{pm} install'
    test = scripts.get('test', '')
    commands = {'install': _command(install, 'package.json dependencies') if has_deps else None,
                'build': _command(run('build'), 'package.json scripts.build') if 'build' in scripts else None,
                'test': _command(run('test'), 'package.json scripts.test') if test and 'no test specified' not in test else None,
                'start': _command(run('start'), 'package.json scripts.start') if 'start' in scripts else
                         _command(run('dev'), 'package.json scripts.dev') if 'dev' in scripts else None}
    return pm, commands

def _python(root, listing):
    text = ' '.join(_read(root, n) for n in ('pyproject.toml', 'requirements.txt', 'requirements-dev.txt', 'setup.py', 'Pipfile', 'setup.cfg', 'tox.ini'))
    py = '.venv/bin/python'
    if 'uv.lock' in listing: pm, install, py, src = 'uv', 'uv sync', 'uv run python', 'uv.lock'
    elif '[tool.poetry]' in text: pm, install, py, src = 'poetry', 'poetry install', 'poetry run python', 'pyproject.toml [tool.poetry]'
    elif 'requirements.txt' in listing: pm, install, src = 'pip', 'python3 -m venv .venv && .venv/bin/pip install -r requirements.txt', 'requirements.txt'
    elif 'pyproject.toml' in listing or 'setup.py' in listing: pm, install, src = 'pip', 'python3 -m venv .venv && .venv/bin/pip install -e .', 'pyproject.toml'
    else: pm, install, py, src = 'none', '', 'python3', ''
    pytest = 'pytest' in text or 'pytest.ini' in listing or any(p.endswith('conftest.py') for p in listing)
    tests = any(re.search(r'(^|/)test_[^/]*\.py$|_test\.py$', p) for p in listing)
    test = (_command(f'{py} -m pytest -q', 'pytest in the project files') if pytest else
            _command(f'{py} -m unittest discover', 'test_*.py files') if tests else None)
    start = None
    if 'manage.py' in listing: start = _command(f'{py} manage.py runserver', 'manage.py')
    elif 'fastapi' in text and 'main.py' in listing: start = _command(f'{py} -m uvicorn main:app', 'fastapi in the dependencies, main.py')
    elif 'flask' in text and 'app.py' in listing: start = _command(f'{py} -m flask --app app run', 'flask in the dependencies, app.py')
    return pm, {'install': _command(install, src) if install else None, 'build': None, 'test': test, 'start': start}

def _jvm(root, listing):
    if 'pom.xml' in listing:
        mvn = './mvnw' if 'mvnw' in listing else 'mvn'
        return 'maven', {'install': _command(f'{mvn} -q -DskipTests dependency:go-offline', 'pom.xml'), 'build': _command(f'{mvn} -q -DskipTests package', 'pom.xml'),
                         'test': _command(f'{mvn} -q test', 'pom.xml'), 'start': None}
    gradle = './gradlew' if 'gradlew' in listing else 'gradle'
    return 'gradle', {'install': _command(f'{gradle} dependencies -q', 'build.gradle'), 'build': _command(f'{gradle} build -x test', 'build.gradle'),
                      'test': _command(f'{gradle} test', 'build.gradle'), 'start': None}

def profile(root):
    """What the code is and how to run it, read from its files. Every command says which file suggested it."""
    root = Path(root);listing = files_of(root)
    top = set(listing);sizes = {}
    for p in listing:
        lang = LANGUAGES.get(Path(p).suffix.lower())
        if not lang: continue
        try: size = (root / p).lstat().st_size
        except OSError: size = 0
        entry = sizes.setdefault(lang, {'name': lang, 'files': 0, 'bytes': 0});entry['files'] += 1;entry['bytes'] += size
    languages = sorted(sizes.values(), key=lambda x: -x['bytes'])
    manifests = [m for m in MANIFESTS if m in top] + sorted(p for p in listing if p.endswith(('.csproj', '.sln')) and '/' not in p)
    stacks = []  # (stack, package manager, commands) in the order they were found
    if 'package.json' in top: stacks.append(('Node.js', *_node(root, top)))
    if top & {'pyproject.toml', 'requirements.txt', 'setup.py', 'Pipfile'} or any(l['name'] == 'Python' for l in languages[:2]):
        stacks.append(('Python', *_python(root, top)))
    if top & {'pom.xml', 'build.gradle', 'build.gradle.kts'}: stacks.append(('JVM', *_jvm(root, top)))
    if 'go.mod' in top: stacks.append(('Go', 'go', {'install': _command('go mod download', 'go.mod'), 'build': _command('go build ./...', 'go.mod'), 'test': _command('go test ./...', 'go.mod'), 'start': None}))
    if 'Cargo.toml' in top: stacks.append(('Rust', 'cargo', {'install': _command('cargo fetch', 'Cargo.toml'), 'build': _command('cargo build', 'Cargo.toml'), 'test': _command('cargo test', 'Cargo.toml'), 'start': _command('cargo run', 'Cargo.toml')}))
    if any(m.endswith(('.csproj', '.sln')) for m in manifests): stacks.append(('.NET', 'dotnet', {'install': _command('dotnet restore', 'the .sln/.csproj file'), 'build': _command('dotnet build', 'the .sln/.csproj file'), 'test': _command('dotnet test', 'the .sln/.csproj file'), 'start': None}))
    # The primary stack is the one whose language holds the most code; the others are listed as notes.
    rank = {'Node.js': ('JavaScript', 'TypeScript'), 'Python': ('Python',), 'JVM': ('Java', 'Kotlin', 'Scala'), 'Go': ('Go',), 'Rust': ('Rust',), '.NET': ('C#',)}
    weight = lambda s: sum(l['bytes'] for l in languages if l['name'] in rank[s[0]])
    stacks.sort(key=weight, reverse=True)
    primary = stacks[0] if stacks else ('Unknown', '', {'install': None, 'build': None, 'test': None, 'start': None})
    notes = [f'Also found a {s[0]} project ({s[1]}); its commands are not used unless you enter them.' for s in stacks[1:]]
    if not primary[2].get('test'): notes.append('No test command was found. Enter one to run the baseline tests.')
    ci = sorted({p for p in listing for g in CI_FILES if fnmatch.fnmatch(p, g)})
    globs = sorted({g for l in languages[:3] for g in TEST_GLOBS.get(l['name'], [])})
    readme = next((p for p in listing if '/' not in p and p.lower().startswith('readme')), '')
    return {'languages': languages[:8], 'stack': primary[0], 'package_manager': primary[1], 'manifests': manifests,
            'commands': {k: v or {'command': '', 'source': ''} for k, v in primary[2].items()},
            'test_globs': globs, 'ci_files': ci, 'readme': readme, 'notes': notes}

# ---------------------------------------------------------------- baseline run

SECRET_ENV = re.compile(r'(ANTHROPIC|AZURE_OPENAI|OPENAI|SECRET|TOKEN|PASSWORD|API_KEY|PRIVATE_KEY|CLAUDE)', re.I)
# Tests may talk to servers they start on this machine; nothing else is reachable (macOS sandbox profile).
OFFLINE_PROFILE = ('(version 1)(allow default)(deny network-outbound (remote ip "*:*"))'
                   '(allow network-outbound (remote ip "localhost:*"))(allow network-outbound (remote unix-socket))')

def run_env():
    """The environment the repository's own commands run in: no keys, tokens or secrets from this workspace."""
    return {k: v for k, v in os.environ.items() if not SECRET_ENV.search(k)} | {'CI': '1'}

def offline_prefix():
    """How to run a command with no network on this machine, or [] when that cannot be enforced here."""
    if sys.platform == 'darwin' and shutil.which('sandbox-exec'): return ['sandbox-exec', '-p', OFFLINE_PROFILE]
    if sys.platform.startswith('linux') and shutil.which('unshare'):
        probe = subprocess.run(['unshare', '-rn', 'true'], capture_output=True)
        if probe.returncode == 0: return ['unshare', '-rn']
    return []

def _run(command, cwd, timeout, offline):
    start = time.monotonic();prefix = offline_prefix() if offline else []
    try:
        proc = subprocess.run([*prefix, '/bin/sh', '-c', command] if prefix else command, shell=not prefix, cwd=cwd,
                              capture_output=True, text=True, timeout=timeout, env=run_env())
        output, code = (proc.stdout or '') + (proc.stderr or ''), proc.returncode
    except subprocess.TimeoutExpired as exc:
        output, code = ((exc.stdout or b'').decode(errors='replace') if isinstance(exc.stdout, bytes) else exc.stdout or '') + f'\nTimed out after {timeout}s.', -1
    return {'exit': code, 'seconds': round(time.monotonic() - start, 1), 'tail': output[-4000:], 'output': output}

def run_baseline(pid, commands, runs=BASELINE_RUNS):
    """Install once with the network, then run the test command `runs` times without it where this machine allows.
    Returns the baseline facts: known failures fail every run, flaky tests fail in some runs only."""
    from factory.gates import failed_tests
    repo = repo_path(pid);install = (commands.get('install') or {}).get('command', '').strip()
    test = (commands.get('test') or {}).get('command', '').strip()
    if not test: raise ValueError('Confirm a test command before running the baseline tests.')
    result = {'ran_at': db.now(), 'network_isolated': bool(offline_prefix()), 'install': None, 'runs': []}
    if install:
        step = _run(install, repo, INSTALL_TIMEOUT, offline=False);step.pop('output')
        result['install'] = step
        if step['exit'] != 0:
            result.update(status='install_failed', green=False, known_failures=[], flaky=[]);return result
    failing = []
    for _ in range(runs):
        step = _run(test, repo, TEST_TIMEOUT, offline=True)
        names = sorted({f['name'] for f in failed_tests(step.pop('output'))})
        step['failed_tests'] = names;result['runs'].append(step);failing.append(set(names))
    exits = {r['exit'] for r in result['runs']}
    always = set.intersection(*failing) if failing else set()
    result['known_failures'] = sorted(always)
    result['flaky'] = sorted(set.union(*failing) - always) if failing else []
    result['green'] = exits == {0}
    result['status'] = 'green' if result['green'] else 'flaky' if len(exits) > 1 or result['flaky'] else 'red'
    return result

# ---------------------------------------------------------------- analysis

def analysis_inputs(conn, pid):
    """What the analysis reads: where the code is, its profile and a bounded listing (the agent opens files itself;
    a backend with no file tools gets excerpts of the files that say most, see ai.codebase_excerpts)."""
    rec = record(conn, pid)
    if not rec: raise ValueError('Import a codebase first.')
    p = db.project(conn, pid);repo = repo_path(pid)
    facts = rec.get('facts') or facts_of(pid, rec)
    return {'repo': str(repo), 'profile': rec.get('profile') or {}, 'listing': files_of(repo, limit=3000), 'facts': brief_facts(facts),
            'system_name': p['system_name'], 'description': p['description'],
            'existing_requirements': [r['id'] + ': ' + r['description'] for r in p['urs']['user_requirements'] + p['urs']['non_functional_requirements']]}

def facts_of(pid, rec):
    """The exact facts about the imported code (codefacts.py), read from the imported commit's files."""
    from . import codefacts
    return codefacts.read(repo_path(pid), (rec.get('profile') or {}).get('package_manager', ''))

def brief_facts(f):
    """The facts as the analysis agent reads them: enough to explain the code, small enough to fit beside it."""
    return {'stack': [f"{i['name']} {i['version']}".strip() + f" ({i['kind']}, {i['path']}:{i['line']})" for i in f['stack']['items']],
            'other_dependencies': f['stack']['dependency_count'], 'conventions': [f"{i['name']} ({i['path']})" for i in f['conventions']['items']],
            'lint_command': f['conventions']['lint_command'], 'test_homes': f['conventions']['test_homes'], 'test_names': f['conventions']['test_names'],
            'instructions': f['instructions'], 'routes': [f"{r['method']} {r['path']} ({r['file']}:{r['line']})" for r in f['interfaces']['routes'][:150]],
            'route_count': f['interfaces']['route_count'], 'data': [f"{d['kind']} {d['name']} ({d['file']}:{d['line']})" for d in f['data']['items'][:80]],
            'env': [e['name'] for e in f['env']], 'protected': [p['path'] for p in f['protected']][:40]}

def _checked_refs(repo, refs, limit=4):
    """The references that hold: a file in the repository with that line. Others are dropped, never kept as fact."""
    out = []
    for ref in (refs or [])[:limit]:
        try: line = max(1, int(ref.get('line') or 1))
        except (TypeError, ValueError): continue
        found = _lines(repo, ref.get('path', ''), line)
        # A line past the end of the file does not hold (_lines would show the last lines instead).
        if found and line <= found[1]: out.append({'path': ref['path'], 'line': line, 'note': ref.get('note', '')})
    return out

def _lines(repo, path, line, around=3):
    """The cited lines of a file in the repository, or None when the citation does not hold."""
    try:
        target = (Path(repo) / path).resolve()
        if not str(target).startswith(str(Path(repo).resolve()) + os.sep) or not target.is_file(): return None
        text = target.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError: return None
    if not text: return None
    line = min(max(1, int(line or 1)), len(text))
    start, end = max(1, line - around), min(len(text), line + around)
    return start, end, '\n'.join(f'{n:>5}  {text[n - 1]}' for n in range(start, end + 1))

def map_markdown(a):
    """The code map as Markdown: what agents read as evidence and what the page shows."""
    out = ['# Existing system: code map', '', a.get('summary', '')]
    sections = [('Modules', 'modules', lambda x: f"- `{x['path']}`: {x['purpose']}"),
                ('Entry points', 'entry_points', lambda x: f"- `{x['path']}`: {x['description']}"),
                ('Interfaces', 'interfaces', lambda x: f"- {x['kind']} `{x['name']}` ({x['location']}): {x['description']}"),
                ('Data', 'data_entities', lambda x: f"- {x['name']} ({x['location']}): {', '.join(x.get('fields') or [])}"),
                ('Integrations', 'integrations', lambda x: f"- {x['name']} ({x['location']}): {x['description']}"),
                ('Risks', 'risks', lambda x: f"- {x['title']} ({x['location']}): {x['detail']}")]
    if a.get('architecture'): out += ['', '## Architecture', a['architecture']]
    if a.get('auth'): out += ['', '## Authentication and access', a['auth']]
    for title, key, fmt in sections:
        if a.get(key): out += ['', '## ' + title, *[fmt(x) for x in a[key]]]
    return '\n'.join(out).strip()

def store_analysis(conn, pid, inputs, result):
    """Keep the code map as evidence agents retrieve, and stage the proposed as-is requirements with their citations
    checked against the code: a citation that does not hold is dropped, and a requirement left with none is marked as
    an assumption. Nothing reaches the URS until the user adds it (add_requirements)."""
    rec = record(conn, pid) or {};repo = inputs['repo']
    # An earlier analysis leaves agents' context, but its citations stay: baseline requirements may still cite them.
    conn.execute("UPDATE sources SET included=0 WHERE project_id=? AND kind='codebase'", (pid,))
    text = map_markdown(result)
    parts = [(sec.split('\n', 1)[0].lstrip('# ').strip() or 'Overview', sec) for sec in re.split(r'\n(?=## )', text)]
    map_source = db.add_source(conn, pid, 'Codebase map', 'codebase', text, parts)
    cited = db.add_source(conn, pid, 'Codebase citations', 'codebase', 'Lines of the imported code that as-is requirements cite.', [('citations', '')])
    proposed = []
    for req in result.get('requirements') or []:
        evidence = []
        for ref in (req.get('evidence') or [])[:4]:
            found = _lines(repo, ref.get('path', ''), ref.get('line', 1))
            if not found: continue
            start, end, snippet = found;eid = db.uid()
            body = f"{ref['path']} lines {start}-{end}" + (f" ({ref['note']})" if ref.get('note') else '') + '\n' + snippet
            conn.execute('INSERT INTO evidence VALUES(?,?,?,?,?)', (eid, pid, cited, f"{ref['path']}:{start}-{end}", body))
            conn.execute('INSERT INTO evidence_fts VALUES(?,?,?)', (eid, pid, body))
            evidence.append({'id': eid, 'path': ref['path'], 'start': start, 'end': end})
        proposed.append({'kind': 'NFR' if req.get('kind') == 'NFR' else 'UR', 'description': req.get('description', '').strip(),
                         'acceptance_criteria': req.get('acceptance_criteria', '').strip(), 'category': req.get('category', ''),
                         'evidence': evidence, 'assumption': not evidence})
    analysis = {k: result.get(k) for k in ('summary', 'intent', 'purpose', 'process', 'architecture', 'auth', 'modules', 'entry_points',
                                           'interfaces', 'data_entities', 'integrations', 'risks', 'unclear')}
    # Every reference the agent gave for intent, architecture and conventions is checked against the code like the
    # requirements' evidence: a convention left with fewer than two that hold is kept, but marked unverified.
    analysis['intent_evidence'] = _checked_refs(repo, result.get('intent_evidence'))
    analysis['architecture_evidence'] = _checked_refs(repo, result.get('architecture_evidence'))
    analysis['conventions'] = [{'rule': c.get('rule', '').strip(), 'evidence': (refs := _checked_refs(repo, c.get('evidence'))), 'verified': len(refs) >= 2}
                               for c in result.get('conventions') or [] if c.get('rule', '').strip()]
    analysis.update(status='done', at=db.now(), map_source_id=map_source, base_commit=rec.get('base_commit', ''),
                    proposed=[r for r in proposed if r['description']], added_revision=0)
    rec['analysis'] = analysis;save(conn, pid, rec)
    return {'requirements': len(analysis['proposed']), 'uncited': sum(r['assumption'] for r in analysis['proposed'])}

def add_requirements(conn, pid, exclude=()):
    """Add the proposed as-is requirements to the URS as baseline requirements: one approved revision, the user's
    click being the review. Baseline requirements from an earlier analysis are replaced; others are kept."""
    from .models import URS
    rec = record(conn, pid);analysis = (rec or {}).get('analysis') or {}
    if not analysis.get('proposed'): raise ValueError('Analyze the codebase first; there are no proposed requirements to add.')
    chosen = [r for i, r in enumerate(analysis['proposed']) if i not in set(exclude)]
    if not chosen: raise ValueError('Choose at least one requirement to add.')
    p = db.project(conn, pid);urs = URS.model_validate(p['urs']).model_dump()
    def req(r): return {'id': '', 'description': r['description'], 'category': r.get('category', ''), 'measurable_criteria': '',
                        'acceptance_criteria': r['acceptance_criteria'], 'evidence_ids': [e['id'] for e in r['evidence']],
                        'assumption': r['assumption'], 'baseline': True}
    for key, kind in (('user_requirements', 'UR'), ('non_functional_requirements', 'NFR')):
        urs[key] = [r for r in urs[key] if not r.get('baseline')] + [req(r) for r in chosen if r['kind'] == kind]
    if not urs['purpose_and_scope'].strip() and analysis.get('purpose'): urs['purpose_and_scope'] = analysis['purpose']
    if not urs['basic_business_process_description'].strip() and analysis.get('process'):
        urs['basic_business_process_description'] = analysis['process']
    saved = db.save_revision(conn, pid, p['revision'], urs, f'Baseline requirements from the codebase analysis ({len(chosen)})', approve=True)
    from . import contract
    contract.rebuild(conn, pid)
    analysis['added_revision'] = saved['revision'];rec['analysis'] = analysis;save(conn, pid, rec)
    return saved

def merge_uploaded(current, uploaded, counters):
    """An uploaded URS on a project with baseline requirements adds to them instead of replacing them. An uploaded
    requirement whose number a baseline requirement already holds gets the next free number and keeps the document's
    own as document_id. Returns the merged lists and the new counters."""
    out = {};counters = list(counters)
    for n, (key, prefix) in enumerate((('user_requirements', 'UR'), ('non_functional_requirements', 'NFR'))):
        base = [r for r in current[key] if r.get('baseline')];taken = {r['id'] for r in base}
        top = max([int(i.split('-')[1]) for i in taken | {r['id'] for r in uploaded[key]} if re.fullmatch(prefix + r'-\d+', i)] or [0])
        counters[n] = max(counters[n], top)
        added = []
        for r in uploaded[key]:
            r = dict(r)
            if r['id'] in taken:
                counters[n] += 1;r['document_id'] = r['id'];r['id'] = f'{prefix}-{counters[n]:03d}'
            taken.add(r['id']);added.append(r)
        out[key] = base + added
    return out, counters

def existing_system(conn, pid):
    """The imported code, as every agent's context reads it (ai.context): what exists and how to treat it."""
    rec = record(conn, pid)
    if not rec: return ''
    prof = rec.get('profile') or {};cmds = prof.get('commands') or {};a = rec.get('analysis') or {}
    lines = ['This project changes an existing codebase; it does not build a new one. Requirements marked baseline '
             'describe behaviour the code already has: keep it unless a requirement changes it. Do not ask about anything '
             'the code already settles (stack, layout, data store, auth); ask about compatibility and migration instead.',
             f"Imported from {rec.get('origin')} {rec.get('location')} at commit {rec.get('base_commit', '')[:12]} on {rec.get('branch')}.",
             f"Stack: {prof.get('stack', 'unknown')}" + (f" ({prof.get('package_manager')})" if prof.get('package_manager') else '') +
             '; languages: ' + ', '.join(l['name'] for l in prof.get('languages') or []) + '.']
    for k in ('install', 'build', 'test', 'start'):
        if (cmds.get(k) or {}).get('command'): lines.append(f"{k.title()} command: {cmds[k]['command']}")
    base = rec.get('baseline') or {}
    if base.get('status'): lines.append(f"Existing tests: {base['status']}" + (f"; known failures: {', '.join(base.get('known_failures')[:20])}" if base.get('known_failures') else ''))
    from . import contract
    if (rec.get('contract') or {}).get('clauses'): lines.append(contract.markdown(rec['contract'])[:12000])
    if a.get('status') == 'done': lines.append(map_markdown(a)[:6000])
    return '\n'.join(lines)

# ---------------------------------------------------------------- change mode

RUNNER = Path(__file__).resolve().parent / 'suite_runner.py'
# Installed dependencies a worktree shares with the repository by a symbolic link (the baseline installed them there).
SHARED_DIRS = {'node_modules', '.venv', 'venv', '.bundle'}
SHARED_LIST = 'sdlc-shared-dirs'  # in the repository's .git folder; factory/worktree.py links what it lists
INSTALL_MARKER = '.sdlc-installed'  # in a worktree that installed its own dependencies (suite_runner.py)
# What declares the dependencies: when a worktree's copies differ from the repository's, its own install runs.
DEPENDENCY_FILES = ['package.json', 'package-lock.json', 'pnpm-lock.yaml', 'yarn.lock', 'bun.lockb', 'requirements.txt',
                    'requirements-dev.txt', 'pyproject.toml', 'poetry.lock', 'uv.lock', 'Pipfile', 'Pipfile.lock', 'setup.py',
                    'setup.cfg', 'Cargo.toml', 'Cargo.lock', 'go.mod', 'go.sum', 'Gemfile', 'Gemfile.lock', 'composer.json',
                    'composer.lock', 'pom.xml', 'build.gradle', 'build.gradle.kts']

def _slug(text): return re.sub(r'[^a-z0-9]+', '-', (text or '').lower()).strip('-')[:40] or 'change'

def _has_ref(repo, ref): return bool(_git(['rev-parse', '--verify', '--quiet', ref], cwd=repo, check=False))

def prepare_work(pid, rec, system_name):
    """Check out the branch the factory builds on, made from the imported commit the first time. The imported branch
    stays where it was. Tracked files the baseline run changed (an install rewriting a lockfile) are put back; the
    installed dependencies, ignored by git, stay. Returns the record with work_branch set."""
    repo = repo_path(pid)
    branch = rec.get('work_branch') or 'sdlc/' + _slug(system_name)
    if _git(['status', '--porcelain', '--untracked-files=no'], cwd=repo, check=False):
        _git(['reset', '-q', '--hard'], cwd=repo)
    if _git(['rev-parse', '--abbrev-ref', 'HEAD'], cwd=repo, check=False) != branch:
        if _has_ref(repo, 'refs/heads/' + branch): _git(['checkout', '-q', branch], cwd=repo)
        else: _git(['checkout', '-q', '-b', branch, rec['base_commit']], cwd=repo)
    share_dependencies(repo)
    return {**rec, 'work_branch': branch}

def share_dependencies(repo):
    """List the installed dependency folders for factory/worktree.py to link into each task's worktree, and keep
    those links out of every commit (.git/info/exclude is shared by all worktrees)."""
    repo = Path(repo)
    listing = _git(['ls-files', '--others', '--ignored', '--exclude-standard', '--directory'], cwd=repo, check=False)
    shared = sorted(p.rstrip('/') for p in listing.splitlines() if p.endswith('/') and Path(p.rstrip('/')).name in SHARED_DIRS)
    git_dir = repo / '.git'
    (git_dir / SHARED_LIST).write_text('\n'.join(shared) + ('\n' if shared else ''))
    exclude = git_dir / 'info' / 'exclude';exclude.parent.mkdir(exist_ok=True)
    present = exclude.read_text().splitlines() if exclude.exists() else []
    missing = [f'/{p}' for p in shared if f'/{p}' not in present]
    # Also what running the code leaves behind, so a repository with no .gitignore never commits it (local to this clone).
    missing += [m for m in ('/' + INSTALL_MARKER, '__pycache__/', '*.py[co]', '.pytest_cache/', '.mypy_cache/', '.DS_Store')
                if m not in present and m not in missing]
    if missing: exclude.write_text('\n'.join([*present, '# installed dependencies linked into the factory worktrees', *missing]) + '\n')
    return shared

def suite_command(pid, rec):
    """The project's own test command as the factory's regression gate, or None when it cannot be one: no test
    command, no baseline, or a red baseline whose failing tests could not be told apart (every task would fail)."""
    from .code_factory import factory_data_dir
    test = (((rec.get('profile') or {}).get('commands') or {}).get('test') or {}).get('command', '').strip()
    base = rec.get('baseline') or {}
    if not test or not base or base.get('status') == 'install_failed': return None
    allowed = sorted(set(base.get('known_failures') or []) | set(base.get('flaky') or []))
    if not base.get('green') and not allowed: return None
    path = factory_data_dir(pid) / 'suite.json';path.parent.mkdir(parents=True, exist_ok=True)
    install = (((rec.get('profile') or {}).get('commands') or {}).get('install') or {}).get('command', '').strip()
    path.write_text(json.dumps({'allowed': allowed, 'install': install, 'repo': str(repo_path(pid))}))
    import shlex
    return ' '.join(shlex.quote(part) for part in (sys.executable, str(RUNNER), str(path), test))

def factory_context(rec, suite):
    """What every factory agent is told about the code it changes (code_factory.project_context)."""
    prof = rec.get('profile') or {};cmds = prof.get('commands') or {};base = rec.get('baseline') or {}
    test = (cmds.get('test') or {}).get('command', '')
    lines = [f"EXISTING CODEBASE. This repository is an existing {prof.get('stack', '')} codebase "
             f"({', '.join(l['name'] for l in prof.get('languages') or [])}), imported at commit {rec.get('base_commit', '')[:12]}. "
             'Change it in place: read the code around what you change first, and follow its layout, naming, style, libraries '
             'and test framework. Put new tests beside the existing ones, in the same framework. Do not restructure, reformat or '
             'rename code the task does not need to change, do not edit CI configuration or lockfiles by hand, and add a '
             'dependency only when the task cannot be done without it (a new dependency goes to a person for review).',
             'The dependencies are installed' + (f" (`{cmds['install']['command']}`)" if (cmds.get('install') or {}).get('command') else '') +
             '. Tests run with no network access, and without any keys or tokens in the environment. A dependency you add '
             '(declared in the manifest, with its lockfile updated the way the project\'s package manager does it) is '
             'installed for your task before its tests run.']
    if suite:
        lines.append(f'The project\'s whole test suite (`{test}`) runs after every task, again when it merges and at each integration '
                     'check: a change that breaks existing behaviour does not merge.' +
                     (f" These tests already failed before any change and are not yours to fix unless the task says so: {', '.join((base.get('known_failures') or [])[:20])}."
                      if base.get('known_failures') else ''))
    else:
        lines.append(f'Name the command that runs your task\'s tests; the project\'s own test command is `{test}`.' if test else
                     'The project has no test command: name the command that runs your task\'s tests.')
    from . import contract
    if (rec.get('contract') or {}).get('clauses'): lines.append(contract.markdown(rec['contract'], include_proposed=False)[:12000])
    a = rec.get('analysis') or {}
    if a.get('status') == 'done': lines.append('Map of the code (from the analysis):\n' + map_markdown(a)[:6000])
    return '\n\n'.join(lines)

def reset_work(pid, rec):
    """A new build plan replaces the old one: the factory's records and the work branch are set aside (renamed,
    kept), the factory's own refs are dropped, and the next run starts again from the imported commit. The
    repository, the installed dependencies and the import stay."""
    from datetime import datetime
    from .code_factory import factory_data_dir
    repo = repo_path(pid);stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    data = factory_data_dir(pid)
    if data.exists(): data.rename(data.parent / f'factory-data-previous-{stamp}')
    _git(['worktree', 'prune'], cwd=repo, check=False)
    branch = rec.get('work_branch')
    if branch and _has_ref(repo, 'refs/heads/' + branch):
        _git(['reset', '-q', '--hard'], cwd=repo, check=False)
        _git(['checkout', '-q', '--detach', rec['base_commit']], cwd=repo)
        _git(['branch', '-m', branch, f'{branch}-previous-{stamp}'], cwd=repo)
    for ref in _git(['for-each-ref', '--format=%(refname)', 'refs/heads/factory/', 'refs/heads/factory-integration'], cwd=repo, check=False).splitlines():
        _git(['update-ref', '-d', ref], cwd=repo, check=False)

def _delivered_head(repo, rec):
    """What the factory has merged: the integration ref, else the work branch, else nothing."""
    if _has_ref(repo, 'refs/heads/factory-integration'): return 'factory-integration'
    branch = rec.get('work_branch')
    return branch if branch and _has_ref(repo, 'refs/heads/' + branch) else ''

def delivery(pid, rec):
    """The changes built so far, against the imported commit: commits, files, and where they were delivered."""
    repo = repo_path(pid);base = rec.get('base_commit', '');head = _delivered_head(repo, rec) if repo.exists() else ''
    view = {'branch': rec.get('work_branch', ''), 'base_commit': base, 'head_commit': '', 'commits': [], 'files': [],
            'insertions': 0, 'deletions': 0, 'can_deliver_local': False, 'delivered': rec.get('delivered')}
    if not head or not base: return view
    view['head_commit'] = _git(['rev-parse', head], cwd=repo)
    for line in _git(['log', '--reverse', '--format=%H%x09%s', f'{base}..{head}'], cwd=repo).splitlines():
        sha, _, subject = line.partition('\t');view['commits'].append({'sha': sha, 'subject': subject})
    for line in _git(['diff', '--numstat', base, head], cwd=repo).splitlines():
        added, removed, path = line.split('\t', 2)
        a, r = (int(added), int(removed)) if added != '-' else (0, 0)
        view['files'].append({'path': path, 'added': a, 'removed': r});view['insertions'] += a;view['deletions'] += r
    source = Path(rec.get('location') or '')
    view['can_deliver_local'] = bool(view['commits']) and rec.get('origin') == 'local' and source.is_absolute() and (source / '.git').exists()
    return view

def patch(pid, rec):
    """Every built commit as one patch file (git format-patch), applied with `git am` on the imported branch."""
    repo = repo_path(pid);head = _delivered_head(repo, rec)
    if not head or not _git(['rev-list', f"{rec['base_commit']}..{head}"], cwd=repo): raise LookupError('Nothing has been built yet.')
    return _git(['format-patch', '--stdout', '--binary', f"{rec['base_commit']}..{head}"], cwd=repo)

def deliver_local(conn, pid):
    """Add the built work as a branch of the repository it was imported from. Only a branch is added (git fetch, no
    checkout): the folder's checked-out branch and files are untouched, and an existing branch is only ever moved
    forward. Returns the record."""
    rec = record(conn, pid)
    if not rec: raise ValueError('Import a codebase first.')
    view = delivery(pid, rec)
    if not view['can_deliver_local']:
        raise ValueError('Only a codebase imported from a git repository on this machine gets a branch added there, once '
                         'something is built. Download the patch instead.')
    source = Path(rec['location']);branch = rec['work_branch']
    proc = subprocess.run(['git', 'fetch', '--no-tags', str(repo_path(pid)), f"{view['head_commit']}:refs/heads/{branch}"],
                          cwd=source, capture_output=True, text=True, timeout=300, env={**os.environ, **GIT_ENV, 'GIT_ALLOW_PROTOCOL': 'file'})
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()[-600:]
        if 'non-fast-forward' in detail or 'rejected' in detail:
            raise ValueError(f'{source} already has a branch {branch} with other commits on it; it was left alone. Rename or '
                             'delete that branch there, or download the patch.')
        if 'checked out' in detail or 'refusing to fetch' in detail:
            raise ValueError(f'{branch} is checked out in {source}, so it was left alone. Switch that folder to another branch first.')
        raise RuntimeError('Adding the branch failed: ' + detail)
    rec['delivered'] = {'kind': 'local', 'branch': branch, 'commit': view['head_commit'], 'path': str(source), 'at': db.now()}
    return save(conn, pid, rec)

def existing_constraints(rec):
    """The constraints of an imported project that never picked any: the code already settles them."""
    from .models import Constraints
    prof = rec.get('profile') or {};a = rec.get('analysis') or {}
    stack = f"{prof.get('stack', 'The existing')} ({', '.join(l['name'] for l in (prof.get('languages') or [])[:4])}): the existing codebase's own stack, libraries and package manager. Keep them."
    return Constraints(preset='custom', modules={}, stack=stack,
                       architecture='The existing codebase\'s architecture and layout (see the code map). Changes fit into it.',
                       coding_standards='Follow the existing code\'s conventions, style and test framework.',
                       other='This project changes an existing codebase; its baseline requirements describe what it already does.'
                             + (' ' + a.get('summary', '') if a.get('summary') else ''))
