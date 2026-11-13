"""What an imported codebase is, read exactly from its files: no model involved, every fact with the file and line it
came from. The codebase contract (contract.py) is built on these, and the brownfield evals (evals/brownfield.py) read
them again at the delivered head to see what a change removed.

- stack: frameworks, libraries that shape the code (ORM, test runner, bundler), runtimes and their versions, from the
  manifests (package.json, pyproject.toml, requirements*.txt, go.mod, Cargo.toml, pom.xml, build.gradle, *.csproj)
  and version files (.nvmrc, .python-version, ...)
- conventions: the lint, format and type-check configuration the team keeps, where the tests live and how they are
  named, and the lint command when the project declares one
- instructions: the team's own written rules for contributors and agents (CONTRIBUTING, CLAUDE.md, AGENTS.md, ...),
  kept verbatim
- interfaces: HTTP routes (Express-style routers, Fastify, NestJS, Flask, FastAPI, Django, Spring, Gin/Echo/chi,
  net/http, axum, actix, ASP.NET), CLI entry points
- data: tables and models (SQL, Prisma, Django, SQLAlchemy, Mongoose, TypeORM/JPA, store collections)
- env: the environment variables the code reads
- protected: files a change must not edit by hand (CI, lockfiles, applied migrations, environment files)

Extraction is by pattern, so it can miss an unusual style; it never invents. A route built at runtime from variables is
not found, and the contract says what was not looked for.
"""
from __future__ import annotations

import json, re, tomllib
from pathlib import Path

SKIP_DIRS = {'.git', 'node_modules', '.venv', 'venv', 'env', '__pycache__', '.mypy_cache', '.pytest_cache', '.tox', 'dist',
             'build', 'target', 'bin', 'obj', '.next', '.nuxt', '.gradle', '.idea', '.vscode', 'coverage', '.terraform', 'vendor'}
CODE = {'.js', '.mjs', '.cjs', '.jsx', '.ts', '.tsx', '.py', '.go', '.rs', '.java', '.kt', '.cs', '.rb', '.php', '.sql', '.prisma'}
MAX_BYTES = 512 * 1024
LIMIT = 400  # per list: a contract with thousands of routes is unreadable anyway; the count says how many there were

# dependency name -> (display name, kind). Only what shapes how code is written; the rest are counted, not listed.
KNOWN = {
    # JavaScript / TypeScript
    'react': ('React', 'framework'), 'next': ('Next.js', 'framework'), 'vue': ('Vue', 'framework'), 'nuxt': ('Nuxt', 'framework'),
    'svelte': ('Svelte', 'framework'), '@sveltejs/kit': ('SvelteKit', 'framework'), '@angular/core': ('Angular', 'framework'),
    'express': ('Express', 'framework'), 'fastify': ('Fastify', 'framework'), 'koa': ('Koa', 'framework'),
    '@nestjs/core': ('NestJS', 'framework'), '@hapi/hapi': ('hapi', 'framework'), 'hono': ('Hono', 'framework'),
    'typescript': ('TypeScript', 'language'), 'vite': ('Vite', 'build'), 'webpack': ('webpack', 'build'), 'esbuild': ('esbuild', 'build'),
    'jest': ('Jest', 'test'), 'vitest': ('Vitest', 'test'), 'mocha': ('Mocha', 'test'), '@playwright/test': ('Playwright', 'test'),
    'cypress': ('Cypress', 'test'), '@testing-library/react': ('Testing Library', 'test'),
    'prisma': ('Prisma', 'data'), '@prisma/client': ('Prisma client', 'data'), 'sequelize': ('Sequelize', 'data'),
    'typeorm': ('TypeORM', 'data'), 'mongoose': ('Mongoose', 'data'), 'knex': ('Knex', 'data'), 'drizzle-orm': ('Drizzle', 'data'),
    'pg': ('node-postgres', 'data'), 'mysql2': ('mysql2', 'data'), 'better-sqlite3': ('better-sqlite3', 'data'),
    'tailwindcss': ('Tailwind CSS', 'ui'), '@mui/material': ('MUI', 'ui'), 'redux': ('Redux', 'state'), '@reduxjs/toolkit': ('Redux Toolkit', 'state'),
    'zod': ('Zod', 'validation'), 'eslint': ('ESLint', 'lint'), 'prettier': ('Prettier', 'lint'), '@biomejs/biome': ('Biome', 'lint'),
    # Python
    'django': ('Django', 'framework'), 'flask': ('Flask', 'framework'), 'fastapi': ('FastAPI', 'framework'), 'starlette': ('Starlette', 'framework'),
    'sqlalchemy': ('SQLAlchemy', 'data'), 'alembic': ('Alembic', 'data'), 'django-rest-framework': ('Django REST framework', 'framework'),
    'djangorestframework': ('Django REST framework', 'framework'), 'pydantic': ('Pydantic', 'validation'), 'celery': ('Celery', 'jobs'),
    'pytest': ('pytest', 'test'), 'ruff': ('Ruff', 'lint'), 'black': ('Black', 'lint'), 'mypy': ('mypy', 'lint'), 'flake8': ('flake8', 'lint'),
    'psycopg2': ('psycopg2', 'data'), 'psycopg2-binary': ('psycopg2', 'data'), 'psycopg': ('psycopg', 'data'), 'pymongo': ('PyMongo', 'data'),
    # Go
    'github.com/gin-gonic/gin': ('Gin', 'framework'), 'github.com/labstack/echo/v4': ('Echo', 'framework'), 'github.com/gofiber/fiber/v2': ('Fiber', 'framework'),
    'github.com/go-chi/chi/v5': ('chi', 'framework'), 'gorm.io/gorm': ('GORM', 'data'), 'github.com/stretchr/testify': ('testify', 'test'),
    # Rust
    'actix-web': ('actix-web', 'framework'), 'axum': ('axum', 'framework'), 'rocket': ('Rocket', 'framework'), 'tokio': ('Tokio', 'runtime'),
    'diesel': ('Diesel', 'data'), 'sqlx': ('SQLx', 'data'), 'serde': ('serde', 'library'),
    # JVM
    'org.springframework.boot': ('Spring Boot', 'framework'), 'junit-jupiter': ('JUnit 5', 'test'), 'junit': ('JUnit', 'test'),
    'hibernate-core': ('Hibernate', 'data'), 'spring-boot-starter-web': ('Spring Web', 'framework'), 'spring-boot-starter-data-jpa': ('Spring Data JPA', 'data'),
    # .NET
    'Microsoft.AspNetCore.App': ('ASP.NET Core', 'framework'), 'Microsoft.EntityFrameworkCore': ('Entity Framework Core', 'data'),
    'xunit': ('xUnit', 'test'), 'NUnit': ('NUnit', 'test'), 'MSTest.TestFramework': ('MSTest', 'test'),
}


def _read(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_BYTES:
            return ''
        return path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''


def _line_of(text: str, needle: str) -> int:
    for n, line in enumerate(text.splitlines(), 1):
        if needle in line:
            return n
    return 1


def files(root: Path) -> list[str]:
    """The files that are the codebase: what git tracks in a repository (never ignored or untracked files such as local
    data, a developer's .env or build output), otherwise every file outside vendored and generated folders."""
    if (root / '.git').exists():
        import subprocess
        proc = subprocess.run(['git', 'ls-files', '-z'], cwd=root, capture_output=True, text=True)
        if proc.returncode == 0:
            return sorted(p for p in proc.stdout.split('\0') if p and (root / p).is_file() and not (root / p).is_symlink())
    out = []
    for p in sorted(root.rglob('*')):
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]) or not p.is_file() or p.is_symlink():
            continue
        out.append(rel.as_posix())
    return out


def is_test(path: str) -> bool:
    name = path.rsplit('/', 1)[-1].lower()
    return bool(re.search(r'(^|[._-])(tests?|spec)([._-]|$)', name) or re.search(r'(^|/)(tests?|__tests__|spec)/', path.lower())
                or name.endswith('_test.go') or re.search(r'tests?\.(java|kt|cs)$', name))


# ---------------------------------------------------------------- stack

def _fact(key, name, kind, version, path, line, **extra):
    return {'key': key, 'name': name, 'kind': kind, 'version': version or '', 'path': path, 'line': line, **extra}


def _node_stack(root: Path, listing: set[str]) -> tuple[list, int]:
    out, count = [], 0
    for manifest in sorted(p for p in listing if p.endswith('package.json') and p.count('/') <= 2):
        text = _read(root / manifest)
        try:
            pkg = json.loads(text or '{}')
        except ValueError:
            continue
        deps = {**(pkg.get('dependencies') or {}), **(pkg.get('devDependencies') or {}), **(pkg.get('peerDependencies') or {})}
        count += len(deps)
        for name, version in deps.items():
            if name in KNOWN:
                display, kind = KNOWN[name]
                out.append(_fact(f'dep:{name}', display, kind, str(version), manifest, _line_of(text, f'"{name}"'), package=name))
        if (pkg.get('engines') or {}).get('node'):
            out.append(_fact('runtime:node', 'Node.js', 'runtime', pkg['engines']['node'], manifest, _line_of(text, '"node"')))
        if pkg.get('type') == 'module':
            out.append(_fact('module:esm', 'ES modules (import/export)', 'language', '', manifest, _line_of(text, '"type"')))
        test = (pkg.get('scripts') or {}).get('test', '')
        if re.search(r'\bnode\s+--test\b', test):
            out.append(_fact('test:node', 'node:test (built in)', 'test', '', manifest, _line_of(text, '"test"')))
    for name in ('.nvmrc', '.node-version'):
        if name in listing:
            out.append(_fact('runtime:node-file', 'Node.js', 'runtime', _read(root / name).strip()[:20], name, 1))
    return out, count


REQ_RE = re.compile(r'^\s*([A-Za-z0-9_.\-\[\]]+?)\s*(\[.*?\])?\s*([<>=!~^].*)?$')


def _py_name(spec: str) -> tuple[str, str]:
    spec = spec.split(';', 1)[0].strip()
    m = re.match(r'^([A-Za-z0-9_.\-]+)(?:\[[^\]]*\])?\s*(.*)$', spec)
    return (m.group(1).lower().replace('_', '-'), m.group(2).strip()) if m else ('', '')


def _python_stack(root: Path, listing: set[str]) -> tuple[list, int]:
    out, count = [], 0
    for req in sorted(p for p in listing if re.search(r'(^|/)requirements[^/]*\.txt$', p) and p.count('/') <= 1):
        text = _read(root / req)
        for n, line in enumerate(text.splitlines(), 1):
            line = line.split('#', 1)[0].strip()
            if not line or line.startswith('-'):
                continue
            name, version = _py_name(line)
            count += 1
            if name in KNOWN:
                out.append(_fact(f'dep:{name}', *KNOWN[name], version, req, n, package=name))
    if 'pyproject.toml' in listing:
        text = _read(root / 'pyproject.toml')
        try:
            data = tomllib.loads(text)
        except (tomllib.TOMLDecodeError, ValueError):
            data = {}
        project = data.get('project') or {}
        specs = list(project.get('dependencies') or []) + [d for g in (project.get('optional-dependencies') or {}).values() for d in g]
        specs += [d for g in (data.get('dependency-groups') or {}).values() for d in g if isinstance(d, str)]
        poetry = ((data.get('tool') or {}).get('poetry') or {})
        for group in [poetry.get('dependencies') or {}, poetry.get('dev-dependencies') or {},
                      *[(g.get('dependencies') or {}) for g in (poetry.get('group') or {}).values()]]:
            specs += [f'{k}{v if isinstance(v, str) and v[:1] in "<>=!~^" else ""}' for k, v in group.items() if k != 'python']
        for spec in specs:
            name, version = _py_name(spec)
            count += 1
            if name in KNOWN:
                out.append(_fact(f'dep:{name}', *KNOWN[name], version, 'pyproject.toml', _line_of(text, name), package=name))
        python = project.get('requires-python') or (poetry.get('dependencies') or {}).get('python')
        if python:
            out.append(_fact('runtime:python', 'Python', 'runtime', str(python), 'pyproject.toml', _line_of(text, 'python')))
    if '.python-version' in listing:
        out.append(_fact('runtime:python-file', 'Python', 'runtime', _read(root / '.python-version').strip()[:20], '.python-version', 1))
    return out, count


def _go_stack(root: Path, listing: set[str]) -> tuple[list, int]:
    if 'go.mod' not in listing:
        return [], 0
    text, out, count, block = _read(root / 'go.mod'), [], 0, False
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split('//')[0].strip()
        if line.startswith('go ') and not block:
            out.append(_fact('runtime:go', 'Go', 'runtime', line.split()[1], 'go.mod', n))
        if line.startswith('require ('):
            block = True
            continue
        if block and line == ')':
            block = False
            continue
        if block or line.startswith('require '):
            parts = line.removeprefix('require ').split()
            if len(parts) >= 2:
                count += 1
                if parts[0] in KNOWN:
                    out.append(_fact(f'dep:{parts[0]}', *KNOWN[parts[0]], parts[1], 'go.mod', n, package=parts[0]))
    return out, count


def _rust_stack(root: Path, listing: set[str]) -> tuple[list, int]:
    if 'Cargo.toml' not in listing:
        return [], 0
    text = _read(root / 'Cargo.toml')
    try:
        data = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, ValueError):
        return [], 0
    out, count = [], 0
    for key in ('dependencies', 'dev-dependencies'):
        for name, spec in (data.get(key) or {}).items():
            count += 1
            if name in KNOWN:
                version = spec if isinstance(spec, str) else (spec or {}).get('version', '')
                out.append(_fact(f'dep:{name}', *KNOWN[name], version, 'Cargo.toml', _line_of(text, name), package=name))
    edition = (data.get('package') or {}).get('edition')
    if edition:
        out.append(_fact('runtime:rust-edition', 'Rust edition', 'runtime', str(edition), 'Cargo.toml', _line_of(text, 'edition')))
    return out, count


def _jvm_stack(root: Path, listing: set[str]) -> tuple[list, int]:
    out, count = [], 0
    if 'pom.xml' in listing:
        text = _read(root / 'pom.xml')
        for m in re.finditer(r'<(?:dependency|parent)>.*?<groupId>([^<]+)</groupId>\s*<artifactId>([^<]+)</artifactId>(?:\s*<version>([^<]+)</version>)?', text, re.S):
            count += 1
            group, artifact, version = m.group(1).strip(), m.group(2).strip(), (m.group(3) or '').strip()
            hit = KNOWN.get(artifact) or (KNOWN.get(group) if group == 'org.springframework.boot' and 'parent' in text[max(0, m.start() - 10):m.start() + 10] else None)
            if hit:
                out.append(_fact(f'dep:{artifact}', *hit, version, 'pom.xml', text[:m.start()].count('\n') + 1, package=f'{group}:{artifact}'))
        java = re.search(r'<(?:java\.version|maven\.compiler\.release|maven\.compiler\.source)>([^<]+)<', text)
        if java:
            out.append(_fact('runtime:java', 'Java', 'runtime', java.group(1), 'pom.xml', text[:java.start()].count('\n') + 1))
    for gradle in ('build.gradle', 'build.gradle.kts'):
        if gradle in listing:
            text = _read(root / gradle)
            for m in re.finditer(r'''(?:implementation|api|testImplementation|runtimeOnly)\s*\(?\s*['"]([^:'"]+):([^:'"]+)(?::([^'"]+))?['"]''', text):
                count += 1
                if m.group(2) in KNOWN:
                    out.append(_fact(f'dep:{m.group(2)}', *KNOWN[m.group(2)], m.group(3) or '', gradle, text[:m.start()].count('\n') + 1, package=f'{m.group(1)}:{m.group(2)}'))
            boot = re.search(r'''org\.springframework\.boot['"]?\)?\s*version\s*['"]([^'"]+)''', text)
            if boot:
                out.append(_fact('dep:org.springframework.boot', 'Spring Boot', 'framework', boot.group(1), gradle, text[:boot.start()].count('\n') + 1))
    return out, count


def _dotnet_stack(root: Path, listing: set[str]) -> tuple[list, int]:
    out, count = [], 0
    for proj in sorted(p for p in listing if p.endswith('.csproj')):
        text = _read(root / proj)
        tf = re.search(r'<TargetFrameworks?>([^<]+)<', text)
        if tf:
            out.append(_fact('runtime:dotnet', '.NET', 'runtime', tf.group(1), proj, text[:tf.start()].count('\n') + 1))
        if 'Microsoft.NET.Sdk.Web' in text:
            out.append(_fact('dep:Microsoft.AspNetCore.App', 'ASP.NET Core', 'framework', '', proj, _line_of(text, 'Microsoft.NET.Sdk.Web')))
        for m in re.finditer(r'<PackageReference\s+Include="([^"]+)"(?:\s+Version="([^"]+)")?', text):
            count += 1
            name = m.group(1)
            hit = KNOWN.get(name) or next((v for k, v in KNOWN.items() if name.startswith(k + '.')), None)
            if hit:
                out.append(_fact(f'dep:{name}', *hit, m.group(2) or '', proj, text[:m.start()].count('\n') + 1, package=name))
    return out, count


def stack(root: Path, listing: set[str]) -> dict:
    facts, total = [], 0
    for reader in (_node_stack, _python_stack, _go_stack, _rust_stack, _jvm_stack, _dotnet_stack):
        found, count = reader(root, listing)
        facts += found
        total += count
    seen, unique = set(), []
    for f in facts:
        if (f['key'], f['path']) not in seen:
            seen.add((f['key'], f['path']))
            unique.append(f)
    return {'items': unique, 'dependency_count': total}


# ---------------------------------------------------------------- conventions and instructions

CONFIGS = [  # (glob-ish name test, key, display)
    (lambda p: re.match(r'^(\.eslintrc(\.\w+)?|eslint\.config\.\w+)$', p), 'lint:eslint', 'ESLint configuration'),
    (lambda p: re.match(r'^(\.prettierrc(\.\w+)?|prettier\.config\.\w+)$', p), 'format:prettier', 'Prettier configuration'),
    (lambda p: p in ('biome.json', 'biome.jsonc'), 'lint:biome', 'Biome configuration'),
    (lambda p: p == 'tsconfig.json', 'types:typescript', 'TypeScript compiler settings'),
    (lambda p: p == '.editorconfig', 'format:editorconfig', 'EditorConfig'),
    (lambda p: p in ('ruff.toml', '.ruff.toml'), 'lint:ruff', 'Ruff configuration'),
    (lambda p: p == '.flake8', 'lint:flake8', 'flake8 configuration'),
    (lambda p: p in ('mypy.ini', '.mypy.ini'), 'types:mypy', 'mypy configuration'),
    (lambda p: p in ('.golangci.yml', '.golangci.yaml'), 'lint:golangci', 'golangci-lint configuration'),
    (lambda p: p in ('rustfmt.toml', '.rustfmt.toml'), 'format:rustfmt', 'rustfmt configuration'),
    (lambda p: p in ('.stylelintrc', '.stylelintrc.json'), 'lint:stylelint', 'Stylelint configuration'),
    (lambda p: p == '.pre-commit-config.yaml', 'hooks:pre-commit', 'pre-commit hooks'),
]
PYPROJECT_TOOLS = {'ruff': ('lint:ruff', 'Ruff settings'), 'black': ('format:black', 'Black settings'), 'mypy': ('types:mypy', 'mypy settings'),
                   'isort': ('format:isort', 'isort settings'), 'pytest': ('test:pytest-config', 'pytest settings')}
INSTRUCTION_FILES = ['CLAUDE.md', 'AGENTS.md', 'CONTRIBUTING.md', '.github/CONTRIBUTING.md', 'docs/CONTRIBUTING.md',
                     '.github/copilot-instructions.md', '.cursorrules', 'ARCHITECTURE.md', 'docs/ARCHITECTURE.md', 'STYLEGUIDE.md']


def conventions(root: Path, listing: list[str], pm: str = '') -> dict:
    items = []
    top = [p for p in listing if '/' not in p]
    for name in top:
        for test, key, display in CONFIGS:
            if test(name):
                extra = {}
                if key == 'types:typescript':
                    text = _read(root / name)
                    extra['strict'] = bool(re.search(r'"strict"\s*:\s*true', text))
                items.append({'key': key, 'name': display, 'path': name, 'line': 1, **extra})
    if 'pyproject.toml' in top:
        text = _read(root / 'pyproject.toml')
        for tool, (key, display) in PYPROJECT_TOOLS.items():
            if re.search(rf'^\[tool\.{tool}(\]|\.)', text, re.M) and not any(i['key'] == key for i in items):
                items.append({'key': key, 'name': display, 'path': 'pyproject.toml', 'line': _line_of(text, f'[tool.{tool}')})
    if 'setup.cfg' in top and '[flake8]' in _read(root / 'setup.cfg'):
        items.append({'key': 'lint:flake8', 'name': 'flake8 settings', 'path': 'setup.cfg', 'line': _line_of(_read(root / 'setup.cfg'), '[flake8]')})
    lint = ''
    if 'package.json' in top:
        try:
            scripts = json.loads(_read(root / 'package.json') or '{}').get('scripts') or {}
        except ValueError:
            scripts = {}
        if 'lint' in scripts:
            lint = f"{pm or 'npm'} run lint"
    elif any(i['key'] == 'lint:ruff' for i in items):
        lint = 'ruff check .'
    tests = [p for p in listing if is_test(p) and Path(p).suffix in CODE]
    homes: dict[str, int] = {}
    for p in tests:
        home = p.split('/', 1)[0] + '/' if '/' in p else '(repository root)'
        homes[home] = homes.get(home, 0) + 1
    names: dict[str, int] = {}
    for p in tests:
        name = p.rsplit('/', 1)[-1]
        pattern = re.sub(r'^[^.]+', '*', name) if re.search(r'\.(test|spec)\.', name) else (
            'test_*.py' if name.startswith('test_') and name.endswith('.py') else '*_test.py' if name.endswith('_test.py') else
            '*_test.go' if name.endswith('_test.go') else '*Test' + Path(name).suffix if re.search(r'Tests?\.\w+$', name) else '')
        if pattern:
            names[pattern] = names.get(pattern, 0) + 1
    return {'items': items, 'lint_command': lint, 'test_files': len(tests),
            'test_homes': sorted(homes.items(), key=lambda kv: -kv[1])[:5], 'test_names': sorted(names.items(), key=lambda kv: -kv[1])[:4]}


def instructions(root: Path, listing: set[str]) -> list[dict]:
    out = [{'path': p, 'text': _read(root / p)[:6000]} for p in INSTRUCTION_FILES if p in listing]
    out += [{'path': p, 'text': _read(root / p)[:3000]} for p in sorted(listing) if p.startswith('.cursor/rules/')][:5]
    adrs = sorted(p for p in listing if re.match(r'^(docs/)?(adr|adrs|decisions)/.*\.md$', p, re.I))
    if adrs:
        out.append({'path': adrs[0].rsplit('/', 1)[0] + '/', 'text': 'Architecture decision records:\n' + '\n'.join(f'- {a}' for a in adrs[:40])})
    return [i for i in out if i['text'].strip()]


# ---------------------------------------------------------------- interfaces, data, env

ROUTE_PATTERNS = [
    # Express / Koa routers, Fastify, the node-web scaffold, Hono: app.get('/x', ...)
    ('js', re.compile(r'''\b(?:app|router|server|api|fastify|route|r|routes)\.(get|post|put|patch|delete|all)\(\s*['"`](/[^'"`\s]*)['"`]''', re.I)),
    ('nest', re.compile(r'''@(Get|Post|Put|Patch|Delete)\(\s*(?:['"`]([^'"`]*)['"`])?\s*\)''')),
    ('py', re.compile(r'''@\w+\.(get|post|put|patch|delete)\(\s*['"]([^'"]+)['"]''')),
    ('flask', re.compile(r'''@\w+\.route\(\s*['"]([^'"]+)['"](?:[^)]*?methods\s*=\s*[\[(]([^\])]*)[\])])?''')),
    ('django', re.compile(r'''\b(?:re_)?path\(\s*r?['"]([^'"]*)['"]''')),
    ('spring', re.compile(r'''@(Get|Post|Put|Patch|Delete|Request)Mapping\(\s*(?:value\s*=\s*|path\s*=\s*)?\{?\s*"([^"]*)"''')),
    ('go', re.compile(r'''\.(GET|POST|PUT|PATCH|DELETE|Get|Post|Put|Patch|Delete)\(\s*"(/[^"]*)"''')),
    ('gohttp', re.compile(r'''\bHandleFunc\(\s*"([^"]+)"''')),
    ('axum', re.compile(r'''\.route\(\s*"([^"]+)"\s*,\s*(get|post|put|patch|delete)''')),
    ('actix', re.compile(r'''#\[(get|post|put|patch|delete)\(\s*"([^"]+)"''')),
    ('aspnet', re.compile(r'''\[Http(Get|Post|Put|Patch|Delete)(?:\(\s*"([^"]*)"\s*\))?\]''')),
]
ENTITY_PATTERNS = [
    ('table', re.compile(r'''CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`"\[]?(?:\w+[`"\]]?\.[`"\[]?)?(\w+)''', re.I)),
    ('prisma model', re.compile(r'^model\s+(\w+)\s*\{', re.M)),
    ('Django model', re.compile(r'^class\s+(\w+)\((?:[\w.]*\.)?Model\)', re.M)),
    ('SQLAlchemy table', re.compile(r'''__tablename__\s*=\s*['"](\w+)['"]''')),
    ('Mongoose model', re.compile(r'''\bmodel\(\s*['"](\w+)['"]\s*,''')),
    ('entity', re.compile(r'@Entity(?:\([^)]*\))?\s*(?:@\w+(?:\([^)]*\))?\s*)*(?:export\s+)?(?:public\s+)?class\s+(\w+)')),
    ('store collection', re.compile(r'''\.collection\(\s*['"]([\w-]+)['"]''')),
]
ENV_PATTERNS = [re.compile(p) for p in (
    r'''process\.env\.([A-Z_][A-Z0-9_]*)''', r'''process\.env\[\s*['"]([A-Z_][A-Z0-9_]*)['"]''', r'''import\.meta\.env\.([A-Z_][A-Z0-9_]*)''',
    r'''os\.environ(?:\.get)?\s*[\[(]\s*['"]([A-Z_][A-Z0-9_]*)['"]''', r'''os\.getenv\(\s*['"]([A-Z_][A-Z0-9_]*)['"]''',
    r'''System\.getenv\(\s*"([A-Z_][A-Z0-9_]*)"''', r'''os\.(?:Getenv|LookupEnv)\(\s*"([A-Z_][A-Z0-9_]*)"''', r'''env::var\(\s*"([A-Z_][A-Z0-9_]*)"''',
    r'''GetEnvironmentVariable\(\s*"([A-Z_][A-Z0-9_]*)"''', r'''ENV\[\s*['"]([A-Z_][A-Z0-9_]*)['"]''')]
PROTECTED_RES = [
    (re.compile(r'^(\.github/workflows/|\.gitlab-ci\.yml$|azure-pipelines\.yml$|Jenkinsfile$|\.circleci/|bitbucket-pipelines\.yml$)'), 'CI configuration'),
    (re.compile(r'(^|/)(package-lock\.json|pnpm-lock\.yaml|yarn\.lock|bun\.lockb|poetry\.lock|uv\.lock|Pipfile\.lock|Cargo\.lock|go\.sum|composer\.lock|Gemfile\.lock)$'),
     'lockfile: changed only by the package manager'),
    (re.compile(r'(^|/)(migrations|alembic/versions|prisma/migrations|db/migrate)/.+'), 'applied migration: add a new one, never edit an existing one'),
    (re.compile(r'(^|/)\.env(\.[\w-]+)?$'), 'environment file: may hold secrets'),
]


SLASH_COMMENTS = {'.js', '.mjs', '.cjs', '.jsx', '.ts', '.tsx', '.go', '.rs', '.java', '.kt', '.cs', '.php', '.prisma'}


def _code(text: str, suffix: str) -> str:
    """The text with comments blanked out (same length, same line breaks), so an example in a comment is never read as
    a route, model or setting. Whole-line comments and /* */ blocks; a // or # after code on the same line is kept,
    since telling it from a URL or a string needs a parser."""
    blank = lambda m: re.sub(r'[^\n]', ' ', m.group(0))
    if suffix in SLASH_COMMENTS:
        text = re.sub(r'/\*.*?\*/', blank, text, flags=re.S)
        return re.sub(r'(?m)^[ \t]*//.*$', blank, text)
    if suffix == '.py':
        return re.sub(r'(?m)^[ \t]*#.*$', blank, text)
    if suffix == '.sql':
        return re.sub(r'(?m)--.*$', blank, re.sub(r'/\*.*?\*/', blank, text, flags=re.S))
    if suffix == '.rb':
        return re.sub(r'(?m)^[ \t]*#.*$', blank, text)
    return text


def _where(text: str, pos: int) -> int:
    return text.count('\n', 0, pos) + 1


def interfaces(root: Path, listing: list[str]) -> dict:
    routes, seen = [], set()
    for path in listing:
        suffix = Path(path).suffix
        if suffix not in CODE or suffix in ('.sql', '.prisma') or is_test(path):
            continue
        text = _code(_read(root / path), suffix)
        if not text:
            continue
        nest_prefix = ''
        if '@Controller' in text:
            m = re.search(r'''@Controller\(\s*['"`]([^'"`]*)['"`]''', text)
            nest_prefix = '/' + m.group(1).strip('/') if m and m.group(1) else ''
        spring_prefix, spring_class_at = '', -1
        if suffix in ('.java', '.kt'):
            m = re.search(r'''@RequestMapping\(\s*(?:value\s*=\s*|path\s*=\s*)?\{?\s*"([^"]*)"[^)]*\)\s*(?:@\w+(?:\([^)]*\))?\s*)*(?:public\s+|abstract\s+|open\s+|final\s+)*class\b''', text)
            if m:
                spring_prefix, spring_class_at = '/' + m.group(1).strip('/'), m.start()
        aspnet_prefix = ''
        if suffix == '.cs':
            m = re.search(r'''\[Route\(\s*"([^"]*)"\s*\)\]''', text)
            aspnet_prefix = '/' + m.group(1).strip('/') if m else ''
        for style, pattern in ROUTE_PATTERNS:
            if style == 'django' and not path.endswith('urls.py'):
                continue
            if style in ('js', 'nest') and suffix not in ('.js', '.mjs', '.cjs', '.ts', '.tsx', '.jsx'):
                continue
            if style in ('py', 'flask', 'django') and suffix != '.py':
                continue
            if style in ('go', 'gohttp') and suffix != '.go':
                continue
            if style in ('axum', 'actix') and suffix != '.rs':
                continue
            if style == 'spring' and suffix not in ('.java', '.kt'):
                continue
            if style == 'aspnet' and suffix != '.cs':
                continue
            for m in pattern.finditer(text):
                if style == 'flask':
                    methods = re.findall(r'[A-Za-z]+', m.group(2) or '') or ['GET']
                    pairs = [(meth.upper(), m.group(1)) for meth in methods]
                elif style == 'django':
                    pairs = [('ANY', '/' + m.group(1).lstrip('^').rstrip('$'))]
                elif style == 'gohttp':
                    pairs = [('ANY', m.group(1))]
                elif style == 'axum':
                    pairs = [(m.group(2).upper(), m.group(1))]
                elif style == 'nest':
                    pairs = [(m.group(1).upper(), (nest_prefix + '/' + (m.group(2) or '').strip('/')).rstrip('/') or '/')]
                elif style == 'aspnet':
                    pairs = [(m.group(1).upper(), (aspnet_prefix + '/' + (m.group(2) or '').strip('/')).rstrip('/') or '/')]
                elif style == 'spring':
                    if m.start() == spring_class_at:
                        continue  # the controller's own prefix, applied to its methods below
                    sub = '/' + (m.group(2) or '').strip('/')
                    pairs = [('ANY' if m.group(1) == 'Request' else m.group(1).upper(), (spring_prefix + sub).rstrip('/') or '/')]
                else:
                    pairs = [(m.group(1).upper(), m.group(2))]
                for method, route in pairs:
                    method = 'ANY' if method == 'ALL' else method
                    if (method, route) in seen:
                        continue
                    seen.add((method, route))
                    routes.append({'key': f'route:{method} {route}', 'method': method, 'path': route, 'file': path, 'line': _where(text, m.start())})
    cli = []
    if 'package.json' in listing:
        text = _read(root / 'package.json')
        try:
            bin_ = json.loads(text or '{}').get('bin')
        except ValueError:
            bin_ = None
        for name in ([bin_] if isinstance(bin_, str) else list((bin_ or {}).keys())):
            cli.append({'key': f'cli:{name}', 'name': name if isinstance(name, str) else 'bin', 'file': 'package.json', 'line': _line_of(text, '"bin"')})
    if 'pyproject.toml' in listing:
        text = _read(root / 'pyproject.toml')
        block = re.search(r'^\[project\.scripts\]\s*\n((?:[^\[\n].*\n?)*)', text, re.M)
        for m in re.finditer(r'^\s*([\w.-]+)\s*=', block.group(1) if block else '', re.M):
            cli.append({'key': f'cli:{m.group(1)}', 'name': m.group(1), 'file': 'pyproject.toml', 'line': _line_of(text, m.group(0).strip())})
    return {'routes': routes[:LIMIT], 'route_count': len(routes), 'cli': cli}


def data(root: Path, listing: list[str]) -> dict:
    out, seen = [], set()
    for path in listing:
        if Path(path).suffix not in CODE or is_test(path):
            continue
        text = _code(_read(root / path), Path(path).suffix)
        for kind, pattern in ENTITY_PATTERNS:
            if kind == 'Django model' and not path.endswith('.py'):
                continue
            if kind == 'prisma model' and not path.endswith('.prisma'):
                continue
            for m in pattern.finditer(text):
                name = m.group(1)
                if (kind, name.lower()) in seen:
                    continue
                seen.add((kind, name.lower()))
                out.append({'key': f'data:{kind}:{name}', 'name': name, 'kind': kind, 'file': path, 'line': _where(text, m.start())})
    return {'items': out[:LIMIT], 'count': len(out)}


def env(root: Path, listing: list[str]) -> list[dict]:
    out, seen = [], set()
    for path in listing:
        if Path(path).suffix not in CODE or is_test(path):
            continue
        text = _code(_read(root / path), Path(path).suffix)
        for pattern in ENV_PATTERNS:
            for m in pattern.finditer(text):
                if m.group(1) not in seen:
                    seen.add(m.group(1))
                    out.append({'key': f'env:{m.group(1)}', 'name': m.group(1), 'file': path, 'line': _where(text, m.start())})
    for example in ('.env.example', '.env.sample', '.env.template'):
        if example in listing:
            for n, line in enumerate(_read(root / example).splitlines(), 1):
                m = re.match(r'^\s*(?:export\s+)?([A-Z_][A-Z0-9_]*)\s*=', line)
                if m and m.group(1) not in seen:
                    seen.add(m.group(1))
                    out.append({'key': f'env:{m.group(1)}', 'name': m.group(1), 'file': example, 'line': n})
    return sorted(out, key=lambda e: e['name'])[:LIMIT]


def protected(listing: list[str]) -> list[dict]:
    out = []
    for path in listing:
        for pattern, why in PROTECTED_RES:
            if pattern.search(path) and not path.endswith(('.example', '.sample', '.template')):
                out.append({'path': path, 'why': why})
                break
    return out[:LIMIT]


def read(root, package_manager: str = '') -> dict:
    """Every fact about the code at root. Pure: reads files, writes nothing."""
    root = Path(root)
    listing = files(root)
    present = set(listing)
    return {'stack': stack(root, present), 'conventions': conventions(root, listing, package_manager),
            'instructions': instructions(root, present), 'interfaces': interfaces(root, listing),
            'data': data(root, listing), 'env': env(root, listing), 'protected': protected(listing)}
