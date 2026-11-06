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

The record lives in projects.codebase (JSON). Building on an imported codebase comes later: until then the build,
the factory and the preview refuse an imported project (guard()), because they assume a repository they created.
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

def guard(conn, pid, action='Building'):
    """Building, the factory and the preview assume a repository the factory created; an imported one is refused."""
    if record(conn, pid):
        raise ValueError(f'{action} on an imported codebase is not available yet. This project can import, profile '
                         'and analyze its code and agree changes to it; building them comes in the next phase.')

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
    return {'repo': str(repo), 'profile': rec.get('profile') or {}, 'listing': files_of(repo, limit=3000),
            'system_name': p['system_name'], 'description': p['description'],
            'existing_requirements': [r['id'] + ': ' + r['description'] for r in p['urs']['user_requirements'] + p['urs']['non_functional_requirements']]}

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
    analysis = {k: result.get(k) for k in ('summary', 'purpose', 'process', 'architecture', 'auth', 'modules', 'entry_points',
                                           'interfaces', 'data_entities', 'integrations', 'risks')}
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
    if a.get('status') == 'done': lines.append(map_markdown(a)[:8000])
    return '\n'.join(lines)
