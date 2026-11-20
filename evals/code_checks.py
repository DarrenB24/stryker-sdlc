"""Chunk B: does the built code carry the implementation spec (and so the URS)?

Static checks read the repo's files; B1 runs the repo's own test suite and B7 drives the running app through
the rubric's scenarios (probe.py). The repo is copied to a temp directory first, so nothing the app writes
lands in the output being scored.
"""
from __future__ import annotations

import json, re, shutil, subprocess, tempfile
from pathlib import Path

from . import probe, spec_checks
from .report import check, scope_hits

SOURCE_SUFFIXES = {'.js', '.mjs', '.cjs', '.ts', '.py', '.html'}
SKIP_DIRS = {'node_modules', '.git', 'data', 'worktrees'}
# Server-side registrations only: a browser client's api.get('/api/...') call is not a route.
ROUTE_RE = re.compile(r"""^(?!\s*//).*?\b(?:router|app|server)\.(get|post|put|patch|delete)\(\s*['"`]([^'"`$]+)['"`]""", re.I | re.M)
# A route added to the router's table by hand rather than through router.get(...), e.g. to keep '/api/recipes/search'
# from being shadowed by '/api/recipes/:id': {method: 'GET', regex: ..., pattern: '/api/recipes/:id', ...}.
TABLE_RE = re.compile(r"""method:\s*['"`](GET|POST|PUT|PATCH|DELETE)['"`][^}]*?\bpattern:\s*['"`]([^'"`$]+)['"`]""", re.I | re.S)
# The azure-functions scaffold's handlers: @http('POST', 'ncrs/{ncrNumber}/close', ...) serves POST /api/ncrs/{ncrNumber}/close.
AZURE_RE = re.compile(r"""^\s*@http\(\s*['"](GET|POST|PUT|PATCH|DELETE)['"]\s*,\s*['"]([^'"]*)['"]""", re.I | re.M)
ID_RE = re.compile(r'\b(?:TR|FR|UR|NFR|US|ST|TASK|AC|EP)-\d{3}\b')


def source_files(repo: Path) -> list[Path]:
    return sorted(p for p in repo.rglob('*') if p.is_file() and p.suffix in SOURCE_SUFFIXES
                  and not SKIP_DIRS.intersection(p.relative_to(repo).parts))


def is_test(path: Path, repo: Path) -> bool:
    rel = path.relative_to(repo).as_posix()
    return rel.startswith(('tests/', 'test/')) or '.test.' in rel or '.spec.' in rel or '/__tests__/' in rel


def route_table(repo: Path) -> list[str]:
    """'METHOD /path' for every route registered in non-test code, sorted."""
    routes = set()
    for p in source_files(repo):
        if not is_test(p, repo):
            text = p.read_text(errors='ignore')
            routes |= {f'{m.upper()} {path}' for m, path in ROUTE_RE.findall(text) + TABLE_RE.findall(text)}
            routes |= {f"{m.upper()} /api/{path.strip('/')}".rstrip('/') for m, path in AZURE_RE.findall(text)}
    return sorted(routes)


def _python_suite(workdir: Path):
    """The azure-functions scaffold's suite (unittest, standard library only), as the factory's merge gate runs it."""
    proc = subprocess.run(['python3', '-m', 'unittest', 'discover', '-s', 'tests', '-t', '.'], cwd=workdir,
                          capture_output=True, text=True, timeout=600)
    ran = re.search(r'^Ran (\d+) tests?', proc.stderr, re.M)
    total = int(ran.group(1)) if ran else 0
    bad = re.search(r'^FAILED \((.*)\)$', proc.stderr, re.M)
    failed = sum(int(n) for n in re.findall(r'(?:failures|errors)=(\d+)', bad.group(1))) if bad else 0
    failures = [line.strip() for line in proc.stderr.splitlines() if line.startswith(('FAIL:', 'ERROR:'))]
    if total == 0:
        failures = [f'unittest ran no tests (exit {proc.returncode}): {proc.stderr.strip()[-300:]}']
    return check('B1', "The build's own test suite passes", total - failed, total, failures)


def test_suite(repo: Path, spec, rubric, workdir: Path):
    """The repo's own tests pass. Node projects run `node --test`; the azure-functions scaffold runs unittest;
    anything else is skipped."""
    if (workdir / 'function_app.py').exists() and (workdir / 'tests').is_dir():
        return _python_suite(workdir)
    if not (workdir / 'package.json').exists() or not shutil.which('node'):
        return check('B1', "The build's own test suite passes", 0, 0, [], status='skipped')
    proc = subprocess.run(['node', '--test'], cwd=workdir, capture_output=True, text=True, timeout=600)
    counts = {k: int(v) for k, v in re.findall(r'^# (pass|fail|cancelled) (\d+)$', proc.stdout, re.M)}
    passed, total = counts.get('pass', 0), sum(counts.values())
    failures = [line.strip() for line in proc.stdout.splitlines() if line.startswith('not ok')]
    if total == 0:
        failures = [f'node --test ran no tests (exit {proc.returncode})']
    return check('B1', "The build's own test suite passes", passed, total, failures)


def spec_to_tests(repo: Path, spec, rubric, workdir: Path):
    """Each spec item verified by test is cited (by ID) in at least one test file."""
    cited = set()
    for p in source_files(repo):
        if is_test(p, repo):
            cited |= set(ID_RE.findall(p.read_text(errors='ignore')))
    items = [it for it in spec_checks._items(spec) if (it.get('verification_method') or 'test') == 'test']
    missing = [f"{it['id']} ({it.get('title', '')}) is verified by test but no test cites it" for it in items if it['id'] not in cited]
    return check('B2', 'Every test-verified spec item has a test that cites it', len(items) - len(missing), len(items), missing)


def spec_to_code(repo: Path, spec, rubric, workdir: Path):
    """Each spec item is cited somewhere in the repo's source, tests or README (the factory comments TR IDs). The
    spec documents the build commits under docs/ are left out: they would cite every item by construction."""
    cited = set()
    for p in repo.rglob('*'):
        rel = p.relative_to(repo).parts
        if p.is_file() and not SKIP_DIRS.intersection(rel) and rel[0] != 'docs' and p.suffix in SOURCE_SUFFIXES | {'.md'}:
            cited |= set(ID_RE.findall(p.read_text(errors='ignore')))
    items = spec_checks._items(spec)
    missing = [f"{it['id']} ({it.get('title', '')}) is not cited anywhere in the repo" for it in items if it['id'] not in cited]
    return check('B3', 'Every spec item is cited in the repo', len(items) - len(missing), len(items), missing)


def capabilities(repo: Path, spec, rubric, workdir: Path):
    """The rubric's required routes exist (each is a regex over 'METHOD /path')."""
    routes = route_table(repo)
    caps = rubric.get('code', {}).get('capabilities', {})
    missing = [f"{name}: no route matches /{c['route']}/" for name, c in caps.items()
               if not any(re.search(c['route'], r) for r in routes)]
    return check('B4', 'Every URS capability has a route', len(caps) - len(missing), len(caps), missing, routes=routes,
                 missing_names=[m.split(':')[0] for m in missing])


def anchors(repo: Path, spec, rubric, workdir: Path):
    """Measurable URS obligations (limits, hashing, refusals) appear in non-test source."""
    text = '\n'.join(p.read_text(errors='ignore') for p in source_files(repo) if not is_test(p, repo))
    found = rubric.get('code', {}).get('anchors', {})
    missing = [f'{name}: not found in source' for name, a in found.items() if not re.search(a['pattern'], text)]
    return check('B5', "The URS's measurable obligations appear in the source", len(found) - len(missing), len(found), missing,
                 missing_names=[m.split(':')[0] for m in missing])


SCAFFOLDS = Path(__file__).resolve().parents[1] / 'templates'


def _from_scaffold(rel: str, text: str) -> bool:
    """A file the starter app ships unchanged: the build did not write it, so its words are not scope creep
    (Taskboard, Nov 13: lib/accounts.js, the scaffold's shared sign-in helpers, tripped "user accounts")."""
    return any((t / rel).is_file() and (t / rel).read_text(errors='ignore') == text for t in SCAFFOLDS.iterdir() if t.is_dir())


def scope_creep(repo: Path, spec, rubric, workdir: Path):
    terms = rubric.get('out_of_scope', {})
    texts = [(rel, text) for p in source_files(repo) if not is_test(p, repo)
             for rel, text in [(p.relative_to(repo).as_posix(), p.read_text(errors='ignore'))] if not _from_scaffold(rel, text)]
    hits = scope_hits(terms, texts)
    return check('B6', 'The code stays inside the URS scope', len(terms) - len({t for t, _ in hits}), len(terms),
                 [f'{where} mentions out-of-scope "{t}"' for t, where in hits])


def behaviour(repo: Path, spec, rubric, workdir: Path, adapter: dict | None = None):
    if not adapter or not shutil.which(adapter['start']['cmd'][0]):
        return check('B7', 'The running app does what the URS asks (black-box scenarios)', 0, 0, [], status='skipped')
    results = probe.run(workdir, rubric, adapter)
    failures = [f"{r['requirement']} {r['id']}: {r['detail']}" for r in results if r['status'] != 'pass']
    return check('B7', 'The running app does what the URS asks (black-box scenarios)',
                 sum(r['status'] == 'pass' for r in results), len(results), failures, scenarios=results,
                 controls=probe.controls(workdir, rubric, adapter, results))


def follows_screens(repo: Path, spec, rubric, workdir: Path):
    """The node-web build is laid out by the spec's screens: public/screens.json lists them, and every feature
    module mounts on one of them."""
    name = "B8 The built app is laid out by the spec's screens"
    want = [s['id'] for s in spec.get('screens') or [] if s.get('id')]
    listing = repo / 'public' / 'screens.json'
    if not want or not (repo / 'public' / 'features').is_dir():
        return check('B8', name[3:], 0, 0, [], status='skipped')
    failures = []
    built = [s.get('id') for s in json.loads(listing.read_text())] if listing.exists() else []
    if built != want:
        failures.append(f'public/screens.json lists {built}, the spec has {want}')
    features = sorted((repo / 'public' / 'features').glob('*.js'))
    for f in features:
        m = re.search(r"""\bscreen:\s*['"`]([\w-]+)['"`]""", f.read_text(errors='ignore'))
        if not m or m.group(1) not in want:
            failures.append(f"public/features/{f.name} mounts on {m.group(1) if m else 'no screen'}, not one of the spec's")
    return check('B8', name[3:], 1 + len(features) - len(failures), 1 + len(features), failures)


STATIC = [spec_to_tests, spec_to_code, capabilities, anchors, scope_creep, follows_screens]


def run(repo: Path, spec: dict, rubric: dict, adapter: dict | None, execute: bool = True) -> list[dict]:
    with tempfile.TemporaryDirectory(prefix='scoops-eval-') as tmp:
        workdir = Path(tmp) / 'repo'
        shutil.copytree(repo, workdir, ignore=shutil.ignore_patterns('.git', 'node_modules', 'worktrees'))
        results = [test_suite(repo, spec, rubric, workdir) if execute else
                   check('B1', "The build's own test suite passes", 0, 0, [], status='skipped')]
        results += [c(repo, spec, rubric, workdir) for c in STATIC]
        results.append(behaviour(repo, spec, rubric, workdir, adapter if execute else None))
    return results
