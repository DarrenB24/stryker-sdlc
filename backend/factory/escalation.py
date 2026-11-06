"""The question a stuck task asks the person it waits on: escalated after its retries, or a change request from its
planner. Before this the Build page showed the raw findings and a free-text box; now it shows a direct question with
2-4 lettered options, the one the agent recommends, and the evidence it rests on, the way grill-down asks (and as
DarrenB24/stryker_sdlc2's Escalations page does). The chosen option goes back as the task's human_note, which its
next attempt reads (task_worker._context_pack). Writing the question is best effort: without one the item keeps its
free-text answer."""
import json, sys
from pydantic import BaseModel, Field
from . import agent, db, jsonreply

class Option(BaseModel):
    label: str
    description: str = ''

class HumanQuestion(BaseModel):
    question: str
    options: list[Option] = Field(default_factory=list)
    recommended: str = ''  # one option's label
    evidence: list[str] = Field(default_factory=list)  # "routes/accounts.js:60 — the team must be 'Hardware'"

SYSTEM = (
    "A coding task in an automated build has stopped and needs one decision from a person who knows the product but "
    "has not read the code. You get the task text, why it stopped (the checker's blocking findings, the failing tests, "
    "or the planner's change request) and its requirement IDs. Work out the one decision that would unblock it and ask "
    "it plainly: question is one direct sentence in the product's terms (no stack traces, no file paths). Give 2-4 "
    "options, each a short label (2-6 words) and a one-line description of what the build will then do; cover the "
    "realistic answers, including, where it applies, that the test or criterion is wrong and should change. Set "
    "recommended to the label you would pick and say why in its description. evidence lists 1-4 concrete facts the "
    "decision rests on, each a location when you have one (file:line, a test name, a criterion) and what it shows. "
    'Reply with ONLY a fenced ```json code block containing {"question": "...", "options": [{"label": "...", '
    '"description": "..."}], "recommended": "...", "evidence": ["..."]}.'
)

def _stopped_because(conn, task_id: str, kind: str) -> str:
    if kind == 'change_request':
        row = conn.execute("SELECT reason FROM change_requests WHERE task_id=? AND status='open' ORDER BY created_at DESC",
                           (task_id,)).fetchone()
        return 'The planner raised a change request:\n' + (row['reason'] if row else '(no reason recorded)')
    row = conn.execute("SELECT findings FROM verdicts WHERE task_id=? AND kind='task' ORDER BY created_at DESC, rowid DESC",
                       (task_id,)).fetchone()
    findings = json.loads(row['findings']) if row and row['findings'] else []
    lines = [f"- {f.get('criterion', '')}: {f.get('observed', '')}" + (f" ({f['location']})" if f.get('location') else '')
             for f in findings if f.get('severity', 'blocking') == 'blocking']
    return 'It failed its checks on every attempt. The last attempt\'s blocking findings:\n' + ('\n'.join(lines)[:6000] or '(none recorded)')

async def write_question(run_id: str, config, task_id: str, kind: str) -> dict | None:
    """Ask the question and store it on the task; None when it could not be written (the free-text answer stays)."""
    try:
        with db.connect() as conn:
            task = conn.execute('SELECT backlog_text, req_ids FROM tasks WHERE id=?', (task_id,)).fetchone()
            prompt = (f"Task (verbatim):\n{task['backlog_text']}\n\n"
                      f"Requirement IDs: {', '.join(db.decode(task['req_ids']) or []) or 'none'}\n\n"
                      f"{_stopped_because(conn, task_id, kind)}\n\nAsk the person the one question that unblocks it.")
            conn.execute('INSERT INTO task_runs(run_id, task_id, started_at) VALUES(?,?,?)', (run_id, task_id, db.now()))
        reply = await agent.run_agent(run_id, 'escalation_writer', config, SYSTEM, prompt, {}, max_turns=2)
        question = HumanQuestion.model_validate(jsonreply.extract(reply))
        if len(question.options) < 2:
            return None
        if question.recommended not in {o.label for o in question.options}:
            question.recommended = ''
        data = question.model_dump()
        with db.connect() as conn:
            conn.execute('UPDATE tasks SET human_question=? WHERE id=?', (db.dump(data), task_id))
        return data
    except Exception as exc:  # a question is a convenience; the item still waits with its findings and a text box
        print(f'{task_id}: could not write its question for a person: {type(exc).__name__}: {exc}'[:500], file=sys.stderr)
        return None

def answer_text(question: dict | None, choice: str, note: str) -> str:
    """The human_note a chosen option becomes: the question, the choice and its meaning, then any note."""
    note = note.strip()
    option = next((o for o in (question or {}).get('options') or [] if o.get('label') == choice), None)
    if not option:
        return note
    text = f"Asked: {question['question']}\nChosen: {option['label']}" + (f" ({option['description']})" if option.get('description') else '')
    return text + (f"\nNote: {note}" if note else '')
