"""The guided flow: URS (uploaded) -> grill-down -> functional spec -> build, with the constraints feeding all three.

- The URS is the customer's document: it is uploaded and imported verbatim (service.import_urs), never drafted here.
- Constraints are settled choices (stack, storage, auth, compliance...), picked per project from the module files in
  constraints/ (constraints.py). Grill-down does not re-ask them, the functional spec respects them, and every coding
  agent gets them as shared project context. A stack module with `scaffold: <name>` also starts the Code Factory
  from the runnable templates/<name> scaffold (node-web, or azure-functions for the Azure set).
- Grill-down interviews the user once over the URS and the constraints: up to MAX_GRILL_QUESTIONS questions, each
  with options and a recommended answer, shown together and answered in any order. Each answer becomes a binding
  user decision (the decision register). "Ask more questions" runs another pass; nothing is ever asked twice.
- The functional spec is what grill-down produces: what the system will do to meet the URS, as features and
  functional requirements with Given/When/Then acceptance criteria, plus the data model, API operations and screens
  (for a platform architecture, its components: see start_interface).
  Questions it cannot settle go back to grill-down. Writing it settles the grill-down: open questions with a
  recommendation take it, the rest are skipped.
- The functional spec and build tasks are accepted automatically: on this path the user steers by answering
  questions and editing in place, not by approving each artifact.
"""
import hashlib, json, re
from . import db, service, ontology, constraints
from .models import Constraints, FlowState

MAX_GRILL_QUESTIONS = 12
# Follow-up questions the functional spec writer may raise per URS revision, across all its rewrites, so the
# grill-down and the spec converge instead of trading three new questions on every rewrite.
SPEC_QUESTION_BUDGET = 3
ORIGIN = 'grill'
# The functional spec is stored as the 'backlog' stage, which the build plan (stage 'code') reads as its upstream.
SPEC_STAGE = 'backlog'

FIELD_LABELS = {'architecture': 'Architecture', 'stack': 'Technology stack', 'frontend': 'Frontend', 'data_storage': 'Data storage', 'auth': 'Authentication',
                'deployment': 'Deployment', 'compliance': 'Compliance / regulatory', 'coding_standards': 'Coding standards', 'other': 'Other constraints'}

# What a coding agent needs to know about templates/node-web. Kept beside the presets so task planning
# (ai.py build_tasks) and the factory agents (code_factory.project_context) describe the same layout.
NODE_WEB_CONTRACT = '''The repository already contains a runnable zero-dependency Node.js web app scaffold. Build features into it; do not replace or restructure it.
- server.js, lib/router.js, lib/store.js, lib/accounts.js, public/index.html, public/app.js, public/lib/ui.js, public/styles.css, public/theme.css and public/screens.json are shared infrastructure: never edit them in a feature task. theme.css is this app's own look (colours, type, corners, density), chosen with its screens; styles.css is the component kit drawn in it.
- A feature is a vertical slice of three new files, all loaded automatically:
  1. routes/<feature>.js: `export default function register(router, store)`. Register JSON endpoints with router.get/post/put/patch/delete under the resource they act on, named for the data, not the task: '/api/expenses', '/api/expenses/:id', '/api/expenses/:id/approve' (never '/api/record-expense'); several features may add routes under one resource. A handler receives req {params, query, body, headers, cookies} and res {status(code), json(value), error(code, message), header(name, value)}, or simply returns the JSON value; res.header('Set-Cookie', ...) sets a cookie (call it once per cookie) and req.cookies holds the request's cookies. `throw new HttpError(400, 'message')` and `requireFields(req.body, ['name'])` come from '../lib/router.js'; requireFields treats undefined, null and whitespace-only as missing and throws 400 with exactly 'Missing required field: name' (or 'Missing required fields: a, b'). Persist data with `store.collection('<name>')`, which provides all(filter), get(id), insert(record) (adds id, createdAt and updatedAt), update(id, patch) and remove(id).
  2. public/features/<feature>.js: `export default { id: '<feature>', screen: '<screen id>', title: 'Section title', order: <number>, async mount(element, ctx) {...} }`. The shell shows one page per screen of the functional spec (its Screens section; the ids are in public/screens.json) and mounts every feature that names that screen as a section of the page, in order, so a page can combine several features (a create form above the list it adds to). A module mounts on exactly one screen: if your task builds regions on two screens, write one module per screen (public/features/<feature>-<screen id>.js), each with its own screen key. Build the regions of the layout your task's screen lists, in that order, with the fields, buttons, empty states and messages it gives; leave the regions other tasks build to them. ctx provides api.get/post/put/patch/del(path) (they reject with the server's error message), toast(message, 'success'|'error'), events.on/emit(name) to refresh the other sections on the page after a change, html`` and navigate(screenId). html`` returns an HTML string and escapes interpolated values, except other html`` results; interpolate arrays of html`` results directly, without .join(''). Import helpers from '../lib/ui.js': html, raw, api, formData(form), formatDate(iso), events. Render real forms, lists and actions that call the API, show validation errors, and update the view in place. Make each section look like a finished product, not a form dump: a card with a clear heading and a one-line hint, the main action as a primary button and the rest as ghost buttons, statuses as coloured badges, counts and totals as stat tiles, a record's details as a key-value list, related fields side by side in a row, lists as a table or list with an empty state that says what to do, and nothing shown raw (no JSON, no ISO timestamps, no ids a user doesn't need). Build from the kit documented at the top of public/styles.css (card, section-head, stats/stat, kv, split, toolbar, row, stack, field, table, list, badge, chip, progress, timeline, board/column, btn primary/ghost/danger). For a look only your section needs (a board, a calendar grid, a bar chart, a status timeline), also export `css` from the module, a CSS string the shell applies inside your section only; use the theme's variables there (var(--accent), var(--accent-soft), var(--surface), var(--bg), var(--text), var(--muted), var(--line), var(--radius), var(--radius-sm), var(--pad), var(--gap), var(--font-head)), never fixed colours or fonts, and never style body, the header or other sections. Do not touch the DOM at import time, so `node --test` can import the module; export pure helpers (validation, formatting, rendering to an HTML string) and test them.
  3. tests/<feature>.test.js: node:test with node:assert/strict. API tests do `import { createApp } from '../server.js'`, then `const app = await createApp()` (a fresh in-memory store) and `const res = await app.inject('POST', '/api/<feature>', body, headers)`, which returns {status, headers, body}; pass headers such as {cookie: 'sid=...'} to act as a signed-in user.
- lib/accounts.js is the app's one way to handle sign-in, sessions and the audit trail: hashPassword(password) and verifyPassword(password, user.passwordHash) for passwords (users live in store.collection('users')); startSession(store, userId) returns {token, cookie} (set it with res.header('Set-Cookie', cookie)), sessionUser(store, req) returns the signed-in user or undefined, endSession(store, req) signs out; audit(store, {actorId, entityType, entityId, action, before, after}) records a change in store.collection('audit'). Import them from '../lib/accounts.js' and never write your own hashing, session or audit storage, so every feature reads what every other one writes.
- A record is identified by the id the store gives it, everywhere: route parameters ('/api/trays/:id', '/api/loads/:id/release'), references from other records (a load's trayIds hold trays' ids), an audit entry's entityId, and lookups. A human-facing code the spec names (a tray ID such as TR-00001, an order number) is an ordinary field: find a record by it with a query ('/api/trays?code=TR-00001'), never use it as a route parameter or a reference.
- createApp() and `npm start` must work with no environment variables set, since the scaffold's own tests call createApp() bare: configuration a feature needs (a first admin's credentials, a secret) is optional at startup, so when it is missing skip what depends on it and log a warning, never throw.
- Run all tests with `node --test`; run one feature's tests with `node --test tests/<feature>.test.js`. Run the app with `npm start`.'''


# What a coding agent needs to know about templates/azure-functions, the Azure set's scaffold: the same handlers run on
# Azure (function_app.py) and on an in-memory stand-in for the platform (runtime/local.py), so tests need no Azure.
AZURE_FUNCTIONS_CONTRACT = """The repository already contains a runnable Azure Functions scaffold (Python 3.11, v2 programming model) with an in-memory stand-in for the Azure platform. Build features into it; do not replace or restructure it.
- function_app.py, runtime/ (core.py, local.py, serve.py, azure.py), infra/main.bicep, infra/deploy.sh, host.json, requirements.txt and tests/test_scaffold.py are shared infrastructure: never edit them in a feature task. Write code for Python 3.11 using only the standard library; never import an Azure SDK.
- A feature is a slice of new files, all loaded automatically:
  1. app/<feature>.py: the rules (validation, state changes, what to store, send and post), as plain functions that take the values they need and ctx. raise HttpError(400, 'message naming the field and the rule') for bad input and HttpError(403, ...) for an action outside the caller's role or site.
  2. functions/<feature>.py: the handlers, registered with `from runtime import http, queue, timer, HttpError, Response, require_fields`. `@http('POST', 'ncrs', roles=['Submitter'])` registers POST /api/ncrs (routes are Azure route templates under /api: 'ncrs/{id}/acknowledge'; name them for the resource, never the task); the handler is fn(req, ctx) and returns a dict or list (200), Response(201, body), Response(200, text, content_type='text/csv'), or None (204). A caller who is not signed in gets 401 and one with none of the roles gets 403 before the handler runs; anonymous=True opens an endpoint. req has method, params (route values), query, body (parsed JSON), headers and user. `@queue('ncr-submitted', max_delivery=5)` subscribes fn(message, ctx) to a Service Bus queue: raising retries the message and after max_delivery attempts it is dead-lettered and an alert fires; ctx.message_id and ctx.delivery_count describe it, and a handler must be idempotent (a redelivered message changes nothing twice). `@timer('0 0 * * * *')` runs fn(ctx) on an NCRONTAB schedule in UTC. Function names are '<module>_<function>' and must be unique across the app. `require_fields(req.body, ['site'])` raises 400 with exactly 'Missing required field: site' (or 'Missing required fields: a, b').
  3. infra/<feature>.bicep, only when the feature adds a queue or Cosmos container: it declares exactly the parameters serviceBusNamespaceName, cosmosAccountName, databaseName and storageAccountName, refers to the namespace and account as `existing`, and adds queues with maxDeliveryCount and requiresDuplicateDetection: true, and containers under databaseName partitioned by /siteId (or the key the data model gives).
  4. tests/test_<feature>.py: unittest. `from runtime.local import LocalPlatform`; `p = LocalPlatform()` loads every feature with fresh in-memory services (LocalPlatform(settings={...}, now=datetime(..., tzinfo=timezone.utc)) sets app settings and the clock). `res = p.http('POST', '/api/ncrs', body, user={'id': 'u1', 'name': 'Ana', 'email': 'ana@example.com', 'roles': ['Submitter']})` returns res.status, res.body (parsed JSON), res.text and res.headers. p.drain() delivers every queued message that is due, with retries and dead-lettering; p.deliver('<queue>', body, message_id='m1') delivers one from outside (another system, or a redelivery); p.advance(hours=4) moves the clock; p.tick('<module>_<function>') runs a timer. p.cards ([{'to', 'card'}] posted to Teams), p.emails, p.alerts, p.dead_letters['<queue>'] and p.records('<container>') show what happened. p.sent('<queue>') lists every message sent to a queue, consumed or not, and p.pending('<queue>') only those not yet taken.
  Every feature's tests run with every other feature loaded, including ones built later: a message your feature sends may be consumed and a card posted by another feature's handler. Assert only on your own feature's effects: check what you sent with p.sent(...), not p.pending(...); find your cards, emails and records by your own record's id or number ("no card for this NCR"), never by asserting a list is empty or has an exact length.
- ctx (in every handler): ctx.user (id, name, email, roles and has(*roles); a system calling with its own identity has app roles too), ctx.records('<container>') for Cosmos DB with create(item) (generates id when missing; 409 when it exists), get(id), all(**equal_fields), update(id, patch, etag=None) (412 when the _etag changed), upsert(item) and delete(id), every write setting createdAt, updatedAt and _etag; ctx.send('<queue>', body, message_id='', at=None) (a message_id already sent to the queue is dropped; at schedules it); ctx.notify('<channel>' or 'user:<email>', adaptive_card_dict); ctx.email(to, subject, text); ctx.files('<container>').put(name, data, content_type) returning {url, sha256, size}; ctx.alert(message, **fields) for the operations team; ctx.log(...); ctx.now() (UTC, timezone-aware); ctx.setting(name) and ctx.secret(name).
- The app must load and its tests pass with no settings or secrets configured: configuration a feature needs (a channel name, a secret) is optional, so when it is missing skip what depends on it and log, never raise at import.
- Run all tests with `python3 -m unittest discover -s tests -t .`; run one feature's tests with `python3 -m unittest tests/test_<feature>.py`. `python3 -m runtime.serve` serves the API on port 7071 with the in-memory platform."""

SCAFFOLD_CONTRACTS = {'node-web': NODE_WEB_CONTRACT, 'azure-functions': AZURE_FUNCTIONS_CONTRACT}

# What the platform a scaffold runs on does with no feature code, for the checker: a criterion only the platform can
# meet (sign-in, token validation, group membership) is recorded for a person to confirm at deployment, not failed.
PLATFORM_PROVIDES = {'azure-functions': (
    'App Service authentication with Microsoft Entra ID signs people and systems in, validates their tokens (refusing '
    'expired or invalid ones) and maps Entra group membership to app roles before a request reaches the code, so '
    'adding or removing someone from a group changes their roles at their next token. The runtime then refuses a '
    'caller with no principal (401) or none of an endpoint\'s roles (403). Service Bus duplicate detection, Key Vault '
    'secret storage and the Azure resources themselves (infra/*.bicep, deployed by infra/deploy.sh) are also the '
    'platform\'s. Feature code meets an identity criterion by declaring roles on @http(...) and checking ctx.user; '
    'what only Entra or App Service can do is not built in any task.')}


def platform_provides(c: Constraints) -> str:
    return PLATFORM_PROVIDES.get(c.preset, '')

def constraints_of(project: dict) -> Constraints | None:
    """The project's saved constraints, composed from the module files it selected. A project saved before the
    constraints became modules still carries its own text, which is used as it is."""
    raw = project.get('constraints')
    existing = project.get('codebase')
    if existing and existing.get('status') != 'imported':
        existing = None
    if not raw:
        # An imported codebase settles its own stack and architecture (codebase.existing_constraints).
        from . import codebase
        return codebase.existing_constraints(existing) if existing else None
    chosen = constraints.compose(raw['modules']) if raw.get('modules') else Constraints.model_validate(raw)
    # Constraints picked for an imported codebase add to it; they never start the factory from a scaffold.
    return chosen.model_copy(update={'preset': 'custom'}) if existing else chosen


def effective_constraints(project: dict) -> Constraints:
    """Saved constraints, or the default modules when the user skipped the page."""
    return constraints_of(project) or constraints.compose(constraints.DEFAULT_SELECTION)


def save_constraints(conn, pid: str, selection: dict) -> dict:
    db.project(conn, pid)
    chosen = constraints.validate(selection)
    conn.execute('UPDATE projects SET constraints=?,updated_at=? WHERE id=?', (db.dump({'modules': chosen}), db.now(), pid))
    set_flow(conn, pid, constraints_saved_at=db.now())
    return db.project(conn, pid)


def ensure_constraints(conn, pid: str):
    """Save the default modules for a project that never visited the Constraints page, so later steps agree on them."""
    if not constraints_of(db.project(conn, pid)):
        save_constraints(conn, pid, constraints.DEFAULT_SELECTION)


def constraints_hash(c: Constraints | None) -> str:
    return hashlib.sha256(json.dumps(c.model_dump(), sort_keys=True).encode()).hexdigest()[:16] if c else ''


def constraints_text(c: Constraints) -> str:
    lines = [f'- {FIELD_LABELS[k]}: {v.strip()}' for k, v in c.model_dump().items() if k in FIELD_LABELS and str(v).strip()]
    return '\n'.join(lines)


def scaffold_contract(c: Constraints) -> str:
    return SCAFFOLD_CONTRACTS.get(c.preset, '')


def flow_state(project: dict) -> FlowState:
    return FlowState.model_validate(project.get('flow') or {})


def flow_view(project: dict) -> FlowState:
    """The flow state for the pages: grill_stale when the URS or the constraints changed after the latest
    grill-down pass was asked."""
    state = flow_state(project)
    stale = bool(state.grill_urs_revision) and (state.grill_urs_revision != project['revision']
                                                or state.grill_constraints_hash != constraints_hash(effective_constraints(project)))
    return state.model_copy(update={'grill_stale': stale})


def set_flow(conn, pid: str, **changes) -> FlowState:
    state = flow_state(db.project(conn, pid)).model_copy(update=changes)
    conn.execute('UPDATE projects SET flow=? WHERE id=?', (db.dump(state.model_dump()), pid))
    return state


def open_grill_questions(conn, pid: str) -> list:
    return conn.execute("SELECT id FROM questions WHERE project_id=? AND origin=? AND status='open'", (pid, ORIGIN)).fetchall()


def accepted_spec(conn, pid: str):
    return conn.execute("SELECT * FROM artifacts WHERE project_id=? AND stage=? AND status='accepted' AND stale=0 "
                        'ORDER BY version DESC LIMIT 1', (pid, SPEC_STAGE)).fetchone()


def _context_payload(conn, pid: str) -> dict:
    from . import ai
    p = db.project(conn, pid)
    c = effective_constraints(p)
    payload = {'urs': p['urs'], 'base_revision': p['revision'], 'constraints': c.model_dump(),
               'decisions': [d for d in ontology.snapshot(conn, pid) if d['status'] in ontology.BINDING]}
    payload.update(ai.context(conn, pid, p['urs']))
    spec = accepted_spec(conn, pid)
    if spec:
        draft = db.decode(spec['draft'])
        payload['functional_spec'] = [{'id': i['id'], 'title': i['title'], 'acceptance_criteria': i.get('acceptance_criteria', '')} for i in draft.get('items', [])]
    return payload


def start_grill(conn, pid: str) -> str:
    """Queue a grill-down pass. Answered questions stay answered and are never asked again, so a second pass
    ("Ask more questions") only asks what is still unsettled."""
    project = db.project(conn, pid)
    if not project['urs'].get('user_requirements'):
        raise ValueError('Upload the URS first; the grill-down questions it.')
    state = flow_state(project)
    set_flow(conn, pid, grill_round=state.grill_round + 1, grill_done=False, grill_urs_revision=project['revision'],
             grill_constraints_hash=constraints_hash(effective_constraints(project)))
    payload = {**_context_payload(conn, pid), 'limit': MAX_GRILL_QUESTIONS}
    return db.enqueue(conn, pid, 'grill', payload, dedup_key='grill')


def store_grill(conn, pid: str, payload: dict, result: dict) -> dict:
    """Insert the pass's questions. The pass is done once stored: the user answers them in any order."""
    added = add_questions(conn, pid, result.get('questions', []), MAX_GRILL_QUESTIONS)
    set_flow(conn, pid, grill_done=True)
    return {'questions': added, 'done': True, 'summary': result.get('summary', '')}


def add_questions(conn, pid: str, questions: list, limit: int, targets=None) -> int:
    """Grill questions carry their topic as the decision key, so an answer becomes a binding decision."""
    asked = {r['topic'] for r in conn.execute('SELECT topic FROM questions WHERE project_id=?', (pid,))}
    decided = {d['key'] for d in ontology.snapshot(conn, pid) if d['status'] in ontology.BINDING}
    added = 0
    for q in questions:
        if added >= limit:
            break
        topic = (q.get('topic') or '').strip()
        if not topic or topic in asked or topic in decided or not q.get('question', '').strip():
            continue
        conn.execute('INSERT OR IGNORE INTO questions(id,project_id,topic,question,rationale,options,recommended,impact,decision_key,targets,origin,depends_on) '
                     'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                     (db.uid(), pid, topic, q['question'], q.get('rationale', ''), db.dump(q.get('options', [])), q.get('recommended', ''),
                      q.get('impact', 'medium'), topic, db.dump(targets or q.get('targets', [])), ORIGIN, db.dump(q.get('depends_on', []))))
        asked.add(topic)
        added += 1
    return added


def accept_recommended(conn, pid: str) -> dict:
    """One click: answer every open grill question that has a recommended option with it, each recorded as if it
    had been picked (source, binding decision). A question without a recommendation stays open for the user."""
    rows = [dict(r) for r in conn.execute("SELECT * FROM questions WHERE project_id=? AND origin=? AND status='open' ORDER BY rowid",
                                          (pid, ORIGIN))]
    answered = 0
    for q in rows:
        if not (q.get('recommended') or '').strip():
            continue
        text = ontology.option_text(db.decode(q['options']) or [], q['recommended'])
        conn.execute("UPDATE questions SET status='answered', answer=? WHERE id=?", (text, q['id']))
        db.add_source(conn, pid, 'Interview: ' + q['topic'], 'answer', q['question'] + '\n' + text)
        ontology.decide_from_answer(conn, pid, q, text, 'answered')
        answered += 1
    if answered:
        set_flow(conn, pid, grill_answered_at=db.now())
    return {'answered': answered, 'left': len(rows) - answered}


def finish_grill(conn, pid: str) -> FlowState:
    """Settle the grill-down: open questions take their recommended answer, the rest are skipped."""
    accept_recommended(conn, pid)
    conn.execute("UPDATE questions SET status='deferred' WHERE project_id=? AND origin=? AND status='open'", (pid, ORIGIN))
    return set_flow(conn, pid, grill_done=True)


def start_functional_spec(conn, pid: str, instruction: str = '') -> str:
    finish_grill(conn, pid)
    ensure_constraints(conn, pid)
    payload = service.stage_inputs(conn, pid, SPEC_STAGE)
    payload['constraints'] = effective_constraints(db.project(conn, pid)).model_dump()
    payload['question_budget'] = spec_question_budget(db.project(conn, pid))
    if instruction.strip():
        payload['message'] = instruction.strip()
    return db.enqueue(conn, pid, 'functional_spec', payload, dedup_key='functional_spec')


def spec_question_budget(project: dict) -> int:
    """Follow-up questions the spec writer may still raise for the current URS revision."""
    state = flow_state(project)
    asked = state.spec_questions if state.spec_questions_urs_revision == project['revision'] else 0
    return max(0, SPEC_QUESTION_BUDGET - asked)


def scrub_links(draft: dict, urs: dict, tr_ids: set) -> dict:
    """Drop requirement links the model invented, instead of failing the whole generation."""
    known = {r['id'] for r in urs['user_requirements'] + urs['non_functional_requirements']}
    for item in draft.get('items', []):
        item['requirement_ids'] = [i for i in item.get('requirement_ids', []) if i in known]
        item['technical_requirement_ids'] = [i for i in item.get('technical_requirement_ids', []) if i in tr_ids]
    return draft


def _title_key(text: str) -> str:
    return re.sub(r'[^a-z0-9]+', '-', re.sub(r'^[A-Z]+:\s*', '', str(text)).lower()).strip('-')


def number_spec(draft: dict) -> dict:
    """Issue the functional spec's IDs in document order: FEAT-## for features, FR-### for functional requirements.
    The model's own IDs are not trusted to be unique or stable; the FR ids a screen serves follow the renumbering,
    and a lone screen that names none serves every FR (a one-page app)."""
    feature = requirement = 0
    renamed = {}
    for item in draft.get('items', []):
        old = item.get('id', '')
        if item.get('title', '').startswith('FEATURE:'):
            feature += 1
            item['id'] = f'FEAT-{feature:02d}'
        else:
            requirement += 1
            item['id'] = f'FR-{requirement:03d}'
            if not re.match(r'^FR:\s', item.get('title', '')):
                item['title'] = 'FR: ' + re.sub(r'^[A-Z]+:\s*', '', item.get('title', ''))
        # A screen may name an FR by the writer's id or, since ids are issued here, by its title or a slug of it.
        title = re.sub(r'^[A-Z]+:\s*', '', item.get('title', ''))
        for key in (old, item.get('title', ''), title, _title_key(title)):
            if key:
                renamed.setdefault(_title_key(key), item['id'])
    for item in draft.get('items', []):
        # depends_on names other items by the writer's ids, which were just replaced.
        item['depends_on'] = list(dict.fromkeys(renamed[k] for k in map(_title_key, item.get('depends_on') or [])
                                                if k in renamed and renamed[k] != item['id']))
    screens = draft.get('screens') or []
    for screen in screens:
        screen['serves'] = list(dict.fromkeys(renamed[k] for k in map(_title_key, screen.get('serves') or [])
                                              if k in renamed and renamed[k].startswith('FR-')))
    if len(screens) == 1 and not screens[0]['serves']:
        screens[0]['serves'] = [i['id'] for i in draft.get('items', []) if i['id'].startswith('FR-')]
    return draft


def accept(conn, pid: str, aid: str):
    """Accept an artifact and supersede the stage's earlier versions, as the manual accept does."""
    row = conn.execute('SELECT stage FROM artifacts WHERE id=? AND project_id=?', (aid, pid)).fetchone()
    replaced = [r['id'] for r in conn.execute("SELECT id FROM artifacts WHERE project_id=? AND stage=? AND status='accepted' AND stale=0 AND id!=?",
                                              (pid, row['stage'], aid))]
    conn.execute('UPDATE artifacts SET stale=1 WHERE project_id=? AND stage=? AND id!=?', (pid, row['stage'], aid))
    service.mark_dependents_stale(conn, pid, replaced)
    conn.execute("UPDATE artifacts SET status='accepted',reviewed=1,stale=0 WHERE id=?", (aid,))


def store_functional_spec(conn, pid: str, payload: dict, draft: dict) -> dict:
    """Store and accept the functional spec; the questions writing it could not settle go back to grill-down."""
    asked = draft.pop('questions', None) or []
    tr_ids = service.upstream_tr_ids(conn, [u['id'] for u in payload['upstream']], SPEC_STAGE)
    draft = number_spec(scrub_links(draft, payload['urs'], tr_ids))
    draft['screens'] = screen_routes(draft.get('screens') or [])
    aid, stale = service.store_artifact(conn, pid, payload, draft)
    if not stale:
        accept(conn, pid, aid)
        start_interface(conn, pid, aid, payload)
    # Structured questions carry options and a recommended answer; a bare open issue still becomes a free-text question.
    questions = [{**q, 'rationale': q.get('rationale') or 'Raised while writing the functional spec.'} for q in asked] or \
        [{'topic': 'scope.' + _slug(issue), 'question': issue, 'rationale': 'Raised while writing the functional spec.', 'impact': 'medium'}
         for issue in draft.get('open_issues', []) if issue.strip()]
    # An open question keeps the grill-down step unfinished by itself; answering it finishes it again.
    project = db.project(conn, pid)
    budget = spec_question_budget(project)
    added = add_questions(conn, pid, questions, budget, targets=['functional_spec'])
    set_flow(conn, pid, spec_questions=SPEC_QUESTION_BUDGET - budget + added, spec_questions_urs_revision=project['revision'])
    return {'artifact_id': aid, 'stale': stale, 'questions': added}


def screen_routes(screens: list[dict]) -> list[dict]:
    """Give every screen a unique route id (a lowercase slug of its name when the writer left it empty): the built app
    shows each screen at #/<id> and feature modules name it to mount there."""
    seen, out = set(), []
    for screen in screens:
        base = re.sub(r'[^a-z0-9]+', '-', (screen.get('id') or screen.get('name') or 'screen').lower()).strip('-') or 'screen'
        rid, n = base, 2
        while rid in seen:
            rid, n = f'{base}-{n}', n + 1
        seen.add(rid)
        out.append({**screen, 'id': rid})
    return out


INTERFACE_KIND = 'interface_spec'


def start_interface(conn, pid: str, aid: str, spec_payload: dict) -> str:
    """Queue the design agent's pass over a just-accepted functional spec: the interface agent (ai.INTERFACE_TASK), or
    the platform agent (ai.PLATFORM_TASK) when the architecture module says so. Both return screens in one shape; for
    the platform agent they are its components (triggers, functions, integrations), and the job kind stays the same."""
    row = conn.execute('SELECT version, draft FROM artifacts WHERE id=?', (aid,)).fetchone()
    draft = db.decode(row['draft'])
    payload = {k: v for k, v in spec_payload.items() if k not in ('message', 'upstream')}
    payload.update(artifact_id=aid, version=row['version'], question_budget=spec_question_budget(db.project(conn, pid)),
                   functional_spec={'items': [{k: i.get(k, '') for k in ('id', 'title', 'description', 'acceptance_criteria', 'requirement_ids')}
                                              for i in draft.get('items', [])],
                                    'data_model': draft.get('data_model', []), 'operations': draft.get('operations', [])})
    return db.enqueue(conn, pid, INTERFACE_KIND, payload, dedup_key=INTERFACE_KIND)


def interface_pending(conn, pid: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM jobs WHERE project_id=? AND kind=? AND status IN ('queued','running','blocked')",
                             (pid, INTERFACE_KIND)).fetchone())


def store_interface(conn, pid: str, payload: dict, result: dict) -> dict:
    """Fold the interface agent's pass into the current spec, in place: its screens replace the spec's, the UI FRs it
    added join their features (then everything is renumbered), and its questions go to grill-down. When the spec was
    edited by hand meanwhile, the pass goes into the edited version; when a newer pass is queued (the spec was
    rewritten), this one is dropped for it."""
    if conn.execute("SELECT 1 FROM jobs WHERE project_id=? AND kind=? AND status='queued'", (pid, INTERFACE_KIND)).fetchone():
        return {'skipped': 'The functional spec was rewritten while the screens were being laid out; the newer pass applies.'}
    row = conn.execute("SELECT * FROM artifacts WHERE project_id=? AND stage=? ORDER BY version DESC LIMIT 1", (pid, SPEC_STAGE)).fetchone()
    if not row or row['status'] != 'accepted':
        return {'skipped': 'There is no accepted functional spec to lay out.'}
    draft = db.decode(row['draft'])
    items = draft.get('items', [])
    known = {r['id'] for r in payload['urs']['user_requirements'] + payload['urs']['non_functional_requirements']}
    added = []
    for req in result.get('requirements') or []:
        # After the last item of its feature (by id or title), or at the end when the feature is not found.
        start = next((n for n, it in enumerate(items) if it['title'].startswith('FEATURE:') and
                      _title_key(req.get('feature', '')) in (_title_key(it['id']), _title_key(it['title']))), None)
        at = len(items)
        if start is not None:
            at = next((n for n in range(start + 1, len(items)) if items[n]['title'].startswith('FEATURE:')), len(items))
        title = 'FR: ' + re.sub(r'^[A-Z]+:\s*', '', req['title'])
        # The screens that serve this feature's FRs serve the added one too, so the UI behaviour lands on a page.
        siblings = {_title_key(k) for it in (items[start + 1:at] if start is not None else []) for k in (it['id'], it['title'])}
        screens = result.get('screens') or draft.get('screens') or []
        hosts = [sc for sc in screens if siblings & {_title_key(x) for x in sc.get('serves') or []}] or screens[:1]
        for sc in hosts:
            sc['serves'] = list(sc.get('serves') or []) + [title]
        items.insert(at, {'id': '', 'title': title, 'description': req.get('description', ''), 'acceptance_criteria': req.get('acceptance_criteria', ''),
                          'requirement_ids': [r for r in req.get('requirement_ids', []) if r in known], 'concern': 'usability',
                          'verification_method': 'test'})
        added.append(title)
    draft['items'] = items
    draft['screens'] = screens if result.get('requirements') else (result.get('screens') or draft.get('screens') or [])
    draft['assumptions'] = (draft.get('assumptions') or []) + ['Interface: ' + a for a in result.get('assumptions') or [] if a.strip()]
    if any(str(v).strip() for v in (result.get('design') or {}).values()):
        draft['design'] = result['design']
    draft = number_spec(draft)
    draft['screens'] = screen_routes(draft['screens'])
    conn.execute('UPDATE artifacts SET draft=? WHERE id=?', (db.dump(draft), row['id']))
    added_ids = [i['id'] for i in draft['items'] if i['title'] in added]
    project = db.project(conn, pid)
    budget = spec_question_budget(project)
    questions = [{**q, 'rationale': q.get('rationale') or 'Raised while laying out the screens.'} for q in result.get('questions') or []]
    asked = add_questions(conn, pid, questions, budget, targets=['functional_spec'])
    set_flow(conn, pid, interface_version=row['version'], interface_summary=result.get('summary', ''), interface_added=added_ids,
             spec_questions=SPEC_QUESTION_BUDGET - budget + asked, spec_questions_urs_revision=project['revision'])
    return {'artifact_id': row['id'], 'screens': len(draft['screens']), 'added': added_ids, 'questions': asked}


def _slug(text: str) -> str:
    words = ''.join(ch.lower() if ch.isalnum() else ' ' for ch in text).split()[:5]
    return '_'.join(words) + '_' + hashlib.sha1(text.encode()).hexdigest()[:6]


def build_inputs(conn, pid: str) -> dict:
    payload = service.stage_inputs(conn, pid, 'code')
    project = db.project(conn, pid)
    c = effective_constraints(project)
    payload['constraints'] = c.model_dump()
    payload['scaffold'] = scaffold_contract(c)
    if project.get('codebase'):
        # The tasks change the imported code: the planner sees its real files to name in each write_scope.
        from . import codebase
        payload['existing_code'] = {'files': codebase.files_of(codebase.repo_path(pid), limit=2000),
                                    'test_command': ((project['codebase'].get('profile') or {}).get('commands') or {}).get('test', {}).get('command', '')}
    return payload


def current_build_tasks(conn, pid: str):
    """An accepted, fresh task plan built on the currently accepted functional spec, so a rebuild can reuse it."""
    spec = accepted_spec(conn, pid)
    row = conn.execute("SELECT * FROM artifacts WHERE project_id=? AND stage='code' AND status='accepted' AND stale=0 ORDER BY version DESC LIMIT 1",
                       (pid,)).fetchone()
    if not spec or not row or spec['id'] not in (db.decode(row['upstream']) or []):
        return None
    return row


def store_build_tasks(conn, pid: str, payload: dict, draft: dict) -> str:
    tr_ids = service.upstream_tr_ids(conn, [u['id'] for u in payload['upstream']], 'code')
    draft = scrub_links(draft, payload['urs'], tr_ids)
    known = {i['id'] for i in draft.get('items', [])}
    for item in draft.get('items', []):
        item['depends_on'] = [d for d in item.get('depends_on', []) if d in known and d != item['id']]
    aid, stale = service.store_artifact(conn, pid, payload, draft)
    if stale:
        raise ValueError('The functional spec changed while the build plan was being written. Start the build again.')
    accept(conn, pid, aid)
    return aid
