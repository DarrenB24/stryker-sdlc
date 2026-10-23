"""The guided flow: functional spec (URS) -> grill-down <-> user stories <-> build, with the
constraints / architecture spec feeding all three.

- Constraints are settled choices (stack, storage, auth, compliance...). Grill-down does not re-ask
  them, user stories respect them, and every coding agent gets them as shared project context.
  Preset 'node-web' also starts the Code Factory from the runnable templates/node-web scaffold.
- Grill-down asks rounds of questions grounded in the URS and the constraints. Answering the last
  open question of a round starts the next one, until the model has nothing that would change what
  gets built, or MAX_GRILL_ROUNDS is reached. Each answer becomes a binding user decision (the
  decision register), which stories and build tasks read. Story drafting can send open issues back
  as more grill-down questions.
- Stories and build tasks are accepted automatically: on this path the user steers by answering
  questions and editing in place, not by approving each artifact.
"""
import hashlib, json
from . import db, service, ontology
from .models import Constraints, FlowState

# Each round asks the frontier of the design tree, as the grill-me / grilling Claude Code skills do: every question
# whose prerequisites are answered, highest impact first. The caps keep the grill-down short (a sensible default the
# stories record as an assumption beats a question); "That's enough" ends it sooner.
MAX_GRILL_ROUNDS = 3
GRILL_QUESTIONS_PER_ROUND = 5
ORIGIN = 'grill'

PRESETS = {
    'node-web': Constraints(
        preset='node-web',
        stack='Node.js 22+ using only built-in modules (node:http, node:fs, node:test). No npm packages and no build step.',
        frontend='Single-page web app in plain HTML, CSS and ES modules, served by the Node server. Each feature is its own module that renders its view, calls the JSON API and updates in place without a page reload.',
        data_storage='JSON file store (data/db.json) behind lib/store.js collections; tests use a fresh in-memory store.',
        auth='No sign-in in this prototype. Where a requirement needs attribution, the user enters their name and it is stored with the record.',
        deployment='Runs locally with `npm start` on PORT (default 3000), bound to 127.0.0.1.',
        compliance='',
        coding_standards='Every feature ships its API routes, UI and node:test tests together. Validate input on the server and return 400 with {error} for bad input. No placeholder or hard-coded sample data in the UI: it shows what the API returns.',
        other='',
        architecture='''The scaffold's shell loads one module per feature; each feature adds a route module, a UI module and its tests.

```mermaid
flowchart TB
  browser["Browser: public/app.js shell"] --> features["public/features: one UI module per feature"]
  features -->|"fetch /api/..."| server["server.js (node:http)"]
  server --> router["lib/router.js"]
  router --> routes["routes: one API module per feature"]
  routes --> store["lib/store.js collections"]
  store --> file[("data/db.json")]
```'''),
    'custom': Constraints(preset='custom'),
}

FIELD_LABELS = {'architecture': 'Architecture', 'stack': 'Technology stack', 'frontend': 'Frontend', 'data_storage': 'Data storage', 'auth': 'Authentication',
                'deployment': 'Deployment', 'compliance': 'Compliance / regulatory', 'coding_standards': 'Coding standards', 'other': 'Other constraints'}

# What a coding agent needs to know about templates/node-web. Kept beside the presets so task planning
# (ai.py build_tasks) and the factory agents (code_factory.project_context) describe the same layout.
NODE_WEB_CONTRACT = '''The repository already contains a runnable zero-dependency Node.js web app scaffold. Build features into it; do not replace or restructure it.
- server.js, lib/router.js, lib/store.js, public/index.html, public/app.js, public/lib/ui.js and public/styles.css are shared infrastructure: never edit them in a feature task.
- A feature is a vertical slice of three new files, all loaded automatically:
  1. routes/<feature>.js: `export default function register(router, store)`. Register JSON endpoints with router.get/post/put/patch/delete('/api/<feature>/:id', handler). A handler receives req {params, query, body} and res {status(code), json(value), error(code, message)}, or simply returns the JSON value. `throw new HttpError(400, 'message')` and `requireFields(req.body, ['name'])` come from '../lib/router.js'. Persist data with `store.collection('<name>')`, which provides all(filter), get(id), insert(record) (adds id, createdAt and updatedAt), update(id, patch) and remove(id).
  2. public/features/<feature>.js: `export default { id: '<feature>', title: 'Tab title', order: <number>, async mount(element, ctx) {...} }`. The shell shows one tab per feature. ctx provides api.get/post/put/patch/del(path) (they reject with the server's error message), toast(message, 'success'|'error'), events.on/emit(name) to refresh other features, html`` and navigate(featureId). html`` returns an HTML string and escapes interpolated values, except other html`` results; interpolate arrays of html`` results directly, without .join(''). Import helpers from '../lib/ui.js': html, raw, api, formData(form), formatDate(iso), events. Render real forms, lists and actions that call the API, show validation errors, and update the view in place. Use the CSS classes documented in public/styles.css (card, grid, row, stack, field, table, badge, btn primary). Do not touch the DOM at import time, so `node --test` can import the module; export pure helpers (validation, formatting, rendering to an HTML string) and test them.
  3. tests/<feature>.test.js: node:test with node:assert/strict. API tests do `import { createApp } from '../server.js'`, then `const app = await createApp()` (a fresh in-memory store) and `const res = await app.inject('POST', '/api/<feature>', body)`, which returns {status, body}.
- Run all tests with `node --test`; run one feature's tests with `node --test tests/<feature>.test.js`. Run the app with `npm start`.'''


def constraints_of(project: dict) -> Constraints | None:
    raw = project.get('constraints')
    return Constraints.model_validate(raw) if raw else None


def effective_constraints(project: dict) -> Constraints:
    """Saved constraints, or the default preset when the user skipped the page."""
    return constraints_of(project) or PRESETS['node-web']


def save_constraints(conn, pid: str, value: Constraints) -> dict:
    db.project(conn, pid)
    conn.execute('UPDATE projects SET constraints=?,updated_at=? WHERE id=?', (db.dump(value.model_dump()), db.now(), pid))
    set_flow(conn, pid, constraints_saved_at=db.now())
    return db.project(conn, pid)


def constraints_hash(c: Constraints | None) -> str:
    return hashlib.sha256(json.dumps(c.model_dump(), sort_keys=True).encode()).hexdigest()[:16] if c else ''


def constraints_text(c: Constraints) -> str:
    lines = [f'- {FIELD_LABELS[k]}: {v.strip()}' for k, v in c.model_dump().items() if k in FIELD_LABELS and str(v).strip()]
    return '\n'.join(lines)


def scaffold_contract(c: Constraints) -> str:
    return NODE_WEB_CONTRACT if c.preset == 'node-web' else ''


def flow_state(project: dict) -> FlowState:
    return FlowState.model_validate(project.get('flow') or {})


def flow_view(project: dict) -> FlowState:
    """The flow state for the pages: grill_stale when the functional spec or the constraints changed after the
    latest grill-down pass was asked."""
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


def accepted_stories(conn, pid: str):
    return conn.execute("SELECT * FROM artifacts WHERE project_id=? AND stage='backlog' AND status='accepted' AND stale=0 "
                        'ORDER BY version DESC LIMIT 1', (pid,)).fetchone()


def _context_payload(conn, pid: str) -> dict:
    from . import ai
    p = db.project(conn, pid)
    c = effective_constraints(p)
    payload = {'urs': p['urs'], 'base_revision': p['revision'], 'constraints': c.model_dump(),
               'decisions': [d for d in ontology.snapshot(conn, pid) if d['status'] in ontology.BINDING]}
    payload.update(ai.context(conn, pid, p['urs']))
    stories = accepted_stories(conn, pid)
    if stories:
        draft = db.decode(stories['draft'])
        payload['user_stories'] = [{'id': i['id'], 'title': i['title'], 'acceptance_criteria': i.get('acceptance_criteria', '')} for i in draft.get('items', [])]
    return payload


def start_grill(conn, pid: str, restart: bool = False) -> str:
    """Queue the next grill-down round. restart=True starts over at round 1 (for example after the
    URS or the constraints changed); answered questions stay answered and are never asked again."""
    project = db.project(conn, pid)
    state = flow_state(project)
    # Past the last round, asking for more questions starts a new pass rather than 'round 7 of at most 6'.
    round_ = 1 if restart or state.grill_round >= MAX_GRILL_ROUNDS else state.grill_round + 1
    set_flow(conn, pid, grill_round=round_, grill_done=False, grill_urs_revision=project['revision'],
             grill_constraints_hash=constraints_hash(effective_constraints(project)))
    payload = {**_context_payload(conn, pid), 'round': round_, 'max_rounds': MAX_GRILL_ROUNDS}
    return db.enqueue(conn, pid, 'grill', payload, dedup_key='grill')


def store_grill(conn, pid: str, payload: dict, result: dict) -> dict:
    """Insert the round's questions; the grill-down ends when the model says it is done or asks
    nothing new."""
    added = add_questions(conn, pid, result.get('questions', []), GRILL_QUESTIONS_PER_ROUND)
    # A last round that still asked something closes once those are answered (after_answer).
    done = bool(result.get('done')) or not added
    set_flow(conn, pid, grill_done=done)
    return {'questions': added, 'done': done, 'summary': result.get('summary', '')}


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


def after_answer(conn, pid: str, question: dict) -> str:
    """Called once a grill question is answered: when it was the last open one, start the next round
    (or close the grill-down after the last round). Returns the queued job id, if any."""
    if question.get('origin') != ORIGIN or open_grill_questions(conn, pid):
        return ''
    state = flow_state(db.project(conn, pid))
    if state.grill_done or state.grill_round >= MAX_GRILL_ROUNDS:
        set_flow(conn, pid, grill_done=True)
        return ''
    try:
        return start_grill(conn, pid)
    except ValueError:
        return ''  # a round is already running


def accept_recommended(conn, pid: str) -> dict:
    """One click for a round: answer every open grill question that has a recommended option with it, each recorded
    as if it had been picked (source, binding decision), then start the next round once. A question without a
    recommendation stays open for the user."""
    rows = [dict(r) for r in conn.execute("SELECT * FROM questions WHERE project_id=? AND origin=? AND status='open' ORDER BY rowid",
                                          (pid, ORIGIN))]
    answered = []
    for q in rows:
        if not (q.get('recommended') or '').strip():
            continue
        text = ontology.option_text(db.decode(q['options']) or [], q['recommended'])
        conn.execute("UPDATE questions SET status='answered', answer=? WHERE id=?", (text, q['id']))
        db.add_source(conn, pid, 'Interview: ' + q['topic'], 'answer', q['question'] + '\n' + text)
        ontology.decide_from_answer(conn, pid, q, text, 'answered')
        answered.append(q)
    next_round = ''
    if answered:
        set_flow(conn, pid, grill_answered_at=db.now())
        next_round = after_answer(conn, pid, answered[-1])
    return {'answered': len(answered), 'left': len(rows) - len(answered), 'next_round': bool(next_round), 'job_id': next_round}


def finish_grill(conn, pid: str) -> FlowState:
    """The user has heard enough questions: defer what is still open and move on."""
    conn.execute("UPDATE questions SET status='deferred' WHERE project_id=? AND origin=? AND status='open'", (pid, ORIGIN))
    return set_flow(conn, pid, grill_done=True)


def start_stories(conn, pid: str, instruction: str = '') -> str:
    payload = service.stage_inputs(conn, pid, 'backlog')
    payload['constraints'] = effective_constraints(db.project(conn, pid)).model_dump()
    if instruction.strip():
        payload['message'] = instruction.strip()
    return db.enqueue(conn, pid, 'stories', payload, dedup_key='stories')


def scrub_links(draft: dict, urs: dict, tr_ids: set) -> dict:
    """Drop requirement links the model invented, instead of failing the whole generation."""
    known = {r['id'] for r in urs['user_requirements'] + urs['non_functional_requirements']}
    for item in draft.get('items', []):
        item['requirement_ids'] = [i for i in item.get('requirement_ids', []) if i in known]
        item['technical_requirement_ids'] = [i for i in item.get('technical_requirement_ids', []) if i in tr_ids]
    return draft


def accept(conn, pid: str, aid: str):
    """Accept an artifact and supersede the stage's earlier versions, as the manual accept does."""
    row = conn.execute('SELECT stage FROM artifacts WHERE id=? AND project_id=?', (aid, pid)).fetchone()
    replaced = [r['id'] for r in conn.execute("SELECT id FROM artifacts WHERE project_id=? AND stage=? AND status='accepted' AND stale=0 AND id!=?",
                                              (pid, row['stage'], aid))]
    conn.execute('UPDATE artifacts SET stale=1 WHERE project_id=? AND stage=? AND id!=?', (pid, row['stage'], aid))
    service.mark_dependents_stale(conn, pid, replaced)
    conn.execute("UPDATE artifacts SET status='accepted',reviewed=1,stale=0 WHERE id=?", (aid,))


def store_stories(conn, pid: str, payload: dict, draft: dict) -> dict:
    """Store and accept the stories; the questions the drafting could not settle go back to grill-down."""
    asked = draft.pop('questions', None) or []
    tr_ids = service.upstream_tr_ids(conn, [u['id'] for u in payload['upstream']], 'backlog')
    draft = scrub_links(draft, payload['urs'], tr_ids)
    aid, stale = service.store_artifact(conn, pid, payload, draft)
    if not stale:
        accept(conn, pid, aid)
    # Structured questions carry options and a recommended answer; a bare open issue still becomes a free-text question.
    questions = [{**q, 'rationale': q.get('rationale') or 'Raised while writing the user stories.'} for q in asked] or \
        [{'topic': 'scope.' + _slug(issue), 'question': issue, 'rationale': 'Raised while writing the user stories.', 'impact': 'medium'}
         for issue in draft.get('open_issues', []) if issue.strip()]
    added = add_questions(conn, pid, questions, GRILL_QUESTIONS_PER_ROUND, targets=['stories'])
    if added:
        set_flow(conn, pid, grill_done=False)
    return {'artifact_id': aid, 'stale': stale, 'questions': added}


def _slug(text: str) -> str:
    words = ''.join(ch.lower() if ch.isalnum() else ' ' for ch in text).split()[:5]
    return '_'.join(words) + '_' + hashlib.sha1(text.encode()).hexdigest()[:6]


def build_inputs(conn, pid: str) -> dict:
    payload = service.stage_inputs(conn, pid, 'code')
    c = effective_constraints(db.project(conn, pid))
    payload['constraints'] = c.model_dump()
    payload['scaffold'] = scaffold_contract(c)
    return payload


def current_build_tasks(conn, pid: str):
    """An accepted, fresh task plan built on the currently accepted stories, so a rebuild can reuse it."""
    stories = accepted_stories(conn, pid)
    row = conn.execute("SELECT * FROM artifacts WHERE project_id=? AND stage='code' AND status='accepted' AND stale=0 ORDER BY version DESC LIMIT 1",
                       (pid,)).fetchone()
    if not stories or not row or stories['id'] not in (db.decode(row['upstream']) or []):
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
        raise ValueError('The user stories changed while the build plan was being written. Start the build again.')
    accept(conn, pid, aid)
    return aid
