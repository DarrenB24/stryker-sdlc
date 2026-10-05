"""Offline reproduction of a Code Factory run for the fictional "cereal2" project.

Runs the real factory pipeline (scheduler -> task worker -> gates -> checker -> merge
queue -> integration check) against an empty git repo, exactly as
workspace/code_factory.run() does for a manifest-backed project, but with a scripted
model in place of Azure. The scripted replies copy patterns seen in live runs: the
checker always finds some nitpick, the scaffold task writes a root package.json, and a
dependent task relies on code an earlier task merged. One task has a real defect on its
first attempt, which a checker must still catch.

    .venv/bin/python scripts/factory_cereal2.py                 # review_policy from default.json
    .venv/bin/python scripts/factory_cereal2.py --mode strict   # every finding blocks
    .venv/bin/python scripts/factory_cereal2.py --mode functional
    .venv/bin/python scripts/factory_cereal2.py --live azure    # Azure deployment from .env (paid)
    .venv/bin/python scripts/factory_cereal2.py --live claude --model sonnet  # Claude Code CLI (paid)

Scripted runs make no network calls. --live sends the cereal2 tasks to a real model for every
role, then parses every file in the merged result and reports token use.
Output goes to a temporary directory unless --out is given.
"""
import argparse, asyncio, json, os, re, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

# Fictional manifest, shaped like orchestrator.task_manifest() output.
MANIFEST = [
    {'id': 'TASK-001', 'title': 'Scaffold the Express backend',
     'description': 'Create the Node/Express service: root package.json with a start script and an app '
                    'module at backend/src/app.js exporting the Express app with JSON body parsing.',
     'requirement_ids': ['UR-001'], 'write_scope': ['/package.json', '/backend/'], 'depends_on': []},
    {'id': 'TASK-002', 'title': 'Cereal catalog endpoint',
     'description': 'GET /api/cereals returns the catalog as a JSON array of {id, name, price}. Mount it on '
                    'the app from backend/src/app.js.',
     'requirement_ids': ['UR-002'], 'write_scope': ['/backend/src/routes/cereals.js', '/backend/src/app.js'],
     'depends_on': ['TASK-001']},
    {'id': 'TASK-003', 'title': 'Place a subscription order',
     'description': 'POST /api/orders accepts {cerealId, quantity}. Reject quantity < 1 with HTTP 400. '
                    'Return the created order with HTTP 201. Mount it on the app from backend/src/app.js.',
     'requirement_ids': ['UR-003'], 'write_scope': ['/backend/src/routes/orders.js', '/backend/src/app.js'],
     'depends_on': ['TASK-002']},
    {'id': 'TASK-004', 'title': 'Catalog page',
     'description': 'A static frontend/index.html page that fetches /api/cereals and lists each cereal.',
     'requirement_ids': ['UR-004'], 'write_scope': ['/frontend/'], 'depends_on': []},
]

APP_JS = """const express = require('express');
const app = express();
app.use(express.json());
module.exports = app;
"""

FILES = {
    'TASK-001': {
        'package.json': json.dumps({'name': 'cereal2', 'version': '0.1.0', 'main': 'backend/src/server.js',
                                    'scripts': {'start': 'node backend/src/server.js'},
                                    'dependencies': {'express': '^4.21.0'}}, indent=2) + '\n',
        'backend/src/app.js': APP_JS,
        'backend/src/server.js': "const app = require('./app');\napp.listen(process.env.PORT || 3000);\n",
    },
    'TASK-002': {
        'backend/src/routes/cereals.js': """const app = require('../app');
const CEREALS = [{ id: 1, name: 'Oat Rings', price: 4.5 }, { id: 2, name: 'Honey Flakes', price: 5.25 }];
app.get('/api/cereals', (req, res) => res.json(CEREALS));
module.exports = { CEREALS };
""",
    },
    'TASK-003': {
        'backend/src/routes/orders.js': """const app = require('../app');
let nextId = 1;
app.post('/api/orders', (req, res) => {
  const { cerealId, quantity } = req.body;
  if (!Number.isInteger(quantity) || quantity < 1) return res.status(400).json({ error: 'quantity must be >= 1' });
  res.status(201).json({ id: nextId++, cerealId, quantity });
});
""",
    },
    'TASK-004': {
        'frontend/index.html': """<!doctype html>
<html><body><h1>Cereals</h1><ul id="list"></ul>
<script>
fetch('/api/cereals').then(r => r.json()).then(items => {
  document.getElementById('list').innerHTML = items.map(c => `<li>${c.name} - $${c.price}</li>`).join('');
});
</script></body></html>
""",
    },
}

# First attempt at TASK-003 ignores the quantity rule and returns 200: a real defect.
BUGGY_ORDERS = """const app = require('../app');
let nextId = 1;
app.post('/api/orders', (req, res) => {
  const { cerealId, quantity } = req.body;
  res.json({ id: nextId++, cerealId, quantity });
});
"""

# What a live checker tends to return even for working code.
NITPICKS = {
    'TASK-001': [{'criterion': 'Error handling', 'observed': 'No global error-handling middleware is registered.',
                  'location': 'backend/src/app.js', 'kind': 'quality', 'severity': 'advisory'}],
    'TASK-002': [{'criterion': 'Only the list endpoint was requested',
                  'observed': 'CEREALS is also exported from the route module.',
                  'location': 'backend/src/routes/cereals.js', 'kind': 'scope_creep', 'severity': 'advisory'}],
    'TASK-003': [{'criterion': 'Input validation', 'observed': 'cerealId is not checked against the catalog.',
                  'location': 'backend/src/routes/orders.js', 'kind': 'quality', 'severity': 'advisory'}],
    'TASK-004': [{'criterion': 'Accessibility', 'observed': 'The list has no aria-live region for loaded content.',
                  'location': 'frontend/index.html', 'kind': 'quality', 'severity': 'advisory'}],
}


def _task_id(text):
    m = re.search(r'TASK-\d{3}', text)
    return m.group(0) if m else ''


def scripted_backend_class():
    from factory.provider import ToolCallingBackend, ToolCall

    class ScriptedBackend(ToolCallingBackend):
        """Deterministic stand-in for Azure. Each role is recognized from its system prompt."""
        def __init__(self, model, system):
            super().__init__(model or 'scripted', system)
            self.turn = 0
            self.prompt = ''
            self.results = []

        def add_user(self, text):
            self.prompt = text

        def add_tool_results(self, results):
            self.results = results

        def _role(self):
            for prefix, role in (('You are a task worker planning', 'planner'), ('Implement exactly', 'implementer'),
                                 ('You write tests', 'test_author'), ('You check one backlog task', 'checker'),
                                 ('You review an integration checkpoint', 'integration')):
                if self.system.startswith(prefix):
                    return role
            raise ValueError('unrecognized role prompt: ' + self.system[:60])

        def _reply(self, payload):
            return '```json\n' + json.dumps(payload) + '\n```', [], {}

        async def step(self, tools):
            self.turn += 1
            role, tid = self._role(), _task_id(self.prompt)
            call = lambda name, **args: ('', [ToolCall(id=f'c{self.turn}', name=name, args=args)], {})
            if role == 'planner':
                if self.turn == 1:
                    return call('list_files', path='.')
                return self._reply({'approach': f'Implement {tid}', 'files_to_change': list(FILES[tid]),
                                    'contracts': 'Express app exported from backend/src/app.js; routes register on it.',
                                    'needs_change_request': False, 'change_request_reason': ''})
            if role == 'implementer':
                needs_app = tid in ('TASK-002', 'TASK-003')
                if needs_app and self.turn == 1:
                    return call('read_file', path='backend/src/app.js')
                writes = list(FILES[tid].items())
                if tid == 'TASK-003' and 'This is a retry' not in self.prompt:
                    writes = [('backend/src/routes/orders.js', BUGGY_ORDERS)]
                app_missing = needs_app and self.results and self.results[0][2]
                if app_missing:
                    # The app module from TASK-001 isn't in this worktree; a model mounts on
                    # a module it cannot see and says so.
                    path, content = writes[0]
                    writes = [(path, '// NOTE: backend/src/app.js was not found in this checkout\n' + content)]
                index = self.turn - (2 if needs_app else 1)
                if index < len(writes):
                    path, content = writes[index]
                    return call('write_file', path=path, content=content)
                return f'Implemented {tid}.', [], {}
            if role == 'test_author':
                if self.turn == 1:
                    return call('write_file', path=f'tests/{tid.lower()}.test.js',
                                content=f"// tests for {tid}\nconst assert = require('assert');\nassert.ok(true);\n")
                return 'Wrote tests.', [], {}
            if role == 'checker':
                findings = list(NITPICKS.get(tid, []))
                diff = self.prompt
                if 'was not found in this checkout' in diff:
                    findings.append({'criterion': 'Route must be mounted on the app from backend/src/app.js',
                                     'observed': 'backend/src/app.js does not exist at this task\'s base commit, '
                                                 'so the route requires a missing module and never loads.',
                                     'location': 'backend/src/app.js', 'kind': 'gap', 'severity': 'blocking'})
                if tid == 'TASK-003' and 'status(400)' not in diff:
                    findings.append({'criterion': 'Reject quantity < 1 with HTTP 400; return 201',
                                     'observed': 'No quantity validation; responds 200 for every request.',
                                     'location': 'backend/src/routes/orders.js', 'kind': 'gap',
                                     'severity': 'blocking'})
                return self._reply({'findings': findings})
            # integration checker
            return self._reply({'findings': [{'criterion': 'Consistent error format',
                                              'observed': 'Routes do not share one error response shape.',
                                              'location': 'backend/src/routes/', 'kind': 'quality',
                                              'severity': 'advisory'}]})

    return ScriptedBackend


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--mode', choices=['strict', 'functional'], help='review_policy.mode override')
    parser.add_argument('--out', help='directory for the repo and factory data (default: a temp dir)')
    parser.add_argument('--live', choices=['azure', 'claude'], help='use a real model instead of the scripted one')
    parser.add_argument('--model', help="model for --live claude (e.g. 'sonnet'); default: the CLI's own default")
    args = parser.parse_args()

    if args.live == 'claude':
        from factory import provider
        print('Claude Code CLI:', provider.claude_cli_path())
    if args.live == 'azure':
        from workspace import ai
        try:
            ai.client()
        except RuntimeError as e:
            sys.exit(f'--live needs Azure OpenAI configuration: {e}')

    out = Path(args.out or tempfile.mkdtemp(prefix='cereal2-factory-')).resolve()
    out.mkdir(parents=True, exist_ok=True)
    os.environ['FACTORY_DATA_DIR'] = str(out / 'factory-data')

    from factory import db as fdb, config as fconfig, provider, scheduler
    from workspace import code_factory

    repo = out / 'repo'
    head = code_factory.scaffold_and_commit(repo, 'cereal2')
    fdb.init()

    tasks, edges, units, task_units = [], [], {}, {}
    for item in MANIFEST:
        tid = 'mf-' + item['id']
        tasks.append({'id': tid, 'source_item_id': item['id'],
                      'backlog_text': item['title'] + ' (' + item['id'] + ')\n' + item['description'],
                      'req_ids': item['requirement_ids']})
        edges += [(tid, 'mf-' + d) for d in item['depends_on']]
        task_units[tid] = []
        for path in item['write_scope']:
            uid = 'path:' + path
            units.setdefault(uid, {'id': uid, 'name': path, 'file_globs': [code_factory._scope_to_glob(path)]})
            task_units[tid].append(uid)
    code_factory._prepare_from_manifest(tasks, edges, list(units.values()), task_units)

    data = json.loads(fconfig.DEFAULT_PATH.read_text())
    data['target_repo'] = {'kind': 'local_path', 'path': str(repo)}
    data['limits'].update(max_parallel=2, cohort_size=1)  # same overrides as code_factory.run()
    if not args.live:
        provider.register_backend('scripted', scripted_backend_class())
        for role in data['roles'].values():
            role['provider'] = 'scripted'
    elif args.live == 'claude':
        for name, role in data['roles'].items():
            role.update(provider=provider.CLAUDE_CLI_ROLE_PROVIDERS[name], model=args.model)
    if args.mode:
        data.setdefault('review_policy', {})['mode'] = args.mode
    cfg = fconfig.Config(data, fconfig.DEFAULT_PATH)

    asyncio.run(scheduler.run_ready_tasks(cfg, repo, head, max_parallel=2))

    mode = data.get('review_policy', {}).get('mode', '(not configured)')
    model = {'azure': 'Azure (live)', 'claude': f"Claude Code CLI (live, model={args.model or 'default'})"}.get(args.live, 'scripted')
    print(f'cereal2 factory run  ·  {model}  ·  review_policy.mode = {mode}  ·  data: {out}\n')
    with fdb.connect() as conn:
        merged = {r['task_id'] for r in conn.execute('SELECT task_id FROM merges')}
        for t in conn.execute('SELECT * FROM tasks ORDER BY id'):
            verdicts = conn.execute('SELECT * FROM verdicts WHERE task_id=? ORDER BY attempt', (t['id'],)).fetchall()
            label = t['backlog_text'].split('\n')[0]
            print(f"{t['id']:<13} {t['status']:<12} attempts={len(verdicts)}  merged={'yes' if t['id'] in merged else 'no'}  {label}")
            for v in verdicts:
                findings = json.loads(v['findings'])
                gates = json.loads(v['gate_results'])
                failed_gates = [k for k, val in gates.items() if val == 'fail']
                print(f"    attempt {v['attempt']}: {v['result']}" + (f"  (failed gates: {', '.join(failed_gates)})" if failed_gates else ''))
                for f in findings:
                    sev = f.get('severity', '-')
                    print(f"      [{sev:<8}] {f['kind']:<18} {f['criterion']}: {f['observed'][:90]}")
        checks = conn.execute('SELECT result, findings FROM integration_checks').fetchall()
        paused = conn.execute('SELECT merges_paused FROM baseline WHERE id=1').fetchone()
        print(f"\nintegration checks: {[c['result'] for c in checks]}  merges paused: {bool(paused and paused['merges_paused'])}")
    log = subprocess.run(['git', 'log', '--oneline', 'factory-integration'], cwd=repo, capture_output=True, text=True)
    print('integration branch:\n  ' + ('\n  '.join(log.stdout.split('\n')).strip() or '(no merges)'))
    if args.live and log.returncode == 0:
        report_result(repo, head)


def report_result(repo, head):
    """Check out what merged and check that every produced file at least parses."""
    from factory import db as fdb, gates, worktree
    wt = worktree.create(repo, 'cereal2-result', 'factory-integration')
    try:
        files = worktree.changed_files(wt.path, head)
        print(f'\nproduced {len(files)} files:\n  ' + '\n  '.join(files))
        status, errors = gates._syntax_errors(wt, head)
        print(f'syntax check of the merged result: {status}' + ''.join(f'\n  {e}' for e in errors))
    finally:
        worktree.remove(wt)
    with fdb.connect() as conn:
        totals = {}
        for r in conn.execute('SELECT agent_role, token_counts FROM provenance'):
            counts = json.loads(r['token_counts'] or '{}')
            t = totals.setdefault(r['agent_role'], [0, 0, 0, 0.0])
            t[0] += 1
            t[1] += counts.get('input_tokens') or 0
            t[2] += counts.get('output_tokens') or 0
            t[3] += counts.get('cost_usd') or 0
    print('\nmodel calls by role (calls, input tokens, output tokens, cost USD if reported):')
    for role, (calls, tin, tout, cost) in sorted(totals.items()):
        print(f'  {role:<20} {calls:>4} {tin:>9} {tout:>8}  {cost:.2f}')
    print(f"  {'total':<20} {sum(t[0] for t in totals.values()):>4} {'':>9} {'':>8}  {sum(t[3] for t in totals.values()):.2f}")


if __name__ == '__main__':
    main()
