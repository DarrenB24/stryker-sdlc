"""Generate an implementation spec in DarrenB24/stryker_sdlc2's format from a project here, for comparing it with
our functional spec on the same evaluator (evals/README.md, "Comparing spec formats").

It runs Darren's own two steps exactly as his app does (backend/sdlc/implspec.py): the story map prompt, then the
details prompt, each a read-only `claude -p` call inside a scratch repository holding his inputs, with his pydantic
schemas enforced. The inputs come from the project, so both formats start from the same place:
  specs/urs.md                      the URS the project imported (its uploaded source)
  specs/clarifications.md           the project's answered grill-down questions
  .sdlc/architecture.effective.json the project's constraint modules

  .venv/bin/python scripts/darren_implspec.py --sdlc2 ../stryker_sdlc2 --db data/workspace.sqlite3 \\
      --project <id> --out evals/fixtures/<name>-darren

Writes impl-spec.json (his ImplSpec), story-map.json, urs.json (the project's URS, for the evaluator) and
validation.json (his own validator's issues). Uses the Claude CLI on your login (paid usage: two long calls).
"""
from __future__ import annotations

import argparse, json, sqlite3, subprocess, sys, tempfile
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[1]


def project_inputs(db: Path, pid: str) -> tuple[dict, str, str, dict]:
    """(urs json, urs document text, clarifications.md, architecture dict) for a workspace project."""
    sys.path.insert(0, str(ROOT / 'backend'))
    conn = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    project = dict(conn.execute('SELECT * FROM projects WHERE id=?', (pid,)).fetchone())
    urs = json.loads(project['urs'])
    source = conn.execute("SELECT text FROM sources WHERE project_id=? AND kind='urs' ORDER BY created_at DESC LIMIT 1", (pid,)).fetchone()
    questions = conn.execute("SELECT topic, question, answer FROM questions WHERE project_id=? AND status='answered' ORDER BY rowid", (pid,)).fetchall()
    lines = ['# Clarifications', '', 'Answers the product owner gave in the grill-down. They refine the URS.', '']
    for n, q in enumerate(questions, 1):
        lines += [f'## CL-{n:03d} {q["topic"]}', '', f'**Q:** {q["question"]}', '', f'**A:** {q["answer"]}', '']
    project['constraints'] = json.loads(project['constraints']) if project.get('constraints') else None
    project['flow'] = json.loads(project['flow']) if project.get('flow') else {}
    from workspace import flow
    c = flow.effective_constraints(project).model_dump()
    architecture = {'source': 'constraint modules picked in the project', 'modules': c.pop('modules'), **c,
                    'commands': {'frontend_dir': 'public', 'test': 'node --test', 'start': 'npm start'}}
    return urs, source['text'] if source else '', '\n'.join(lines), architecture


def claude(prompt: str, schema: dict, cwd: Path, model: str) -> dict:
    """One read-only structured call, as stryker_sdlc2's claude_cli runner makes it."""
    cmd = ['claude', '-p', prompt, '--output-format', 'json', '--json-schema', json.dumps(schema), '--model', model,
           '--max-turns', '40', '--tools', 'Read,Glob,Grep', '--allowedTools', 'Read', 'Glob', 'Grep',
           '--setting-sources', '', '--strict-mcp-config', '--disable-slash-commands']
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=1800)
    try:
        result = json.loads(proc.stdout)
    except ValueError:
        raise SystemExit(f'claude returned no JSON (exit {proc.returncode}): {proc.stderr[-1500:] or proc.stdout[-1500:]}')
    if result.get('is_error') or not result.get('structured_output'):
        raise SystemExit(f'claude failed: {json.dumps(result)[:1500]}')
    return result['structured_output']


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--sdlc2', required=True, type=Path, help='a stryker_sdlc2 checkout (backend/sdlc and prompts/)')
    ap.add_argument('--db', required=True, type=Path)
    ap.add_argument('--project', required=True)
    ap.add_argument('--out', required=True, type=Path)
    ap.add_argument('--model', default='sonnet')
    a = ap.parse_args(argv)

    urs, urs_text, clarifications, architecture = project_inputs(a.db, a.project)
    sys.path.insert(0, str(a.sdlc2 / 'backend'))
    from sdlc.models.artifacts import ImplSpec, ImplSpecDetails, ImplSpecMeta, StoryMap
    render = lambda name: Template((a.sdlc2 / 'prompts' / f'{name}.md').read_text()).substitute(existing='')
    a.out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='darren-implspec-') as tmp:
        repo = Path(tmp)
        (repo / 'specs').mkdir()
        (repo / '.sdlc' / 'impl').mkdir(parents=True)
        (repo / 'specs' / 'urs.md').write_text(urs_text)
        (repo / 'specs' / 'clarifications.md').write_text(clarifications)
        (repo / '.sdlc' / 'architecture.effective.json').write_text(json.dumps(architecture, indent=2))
        print('Step 1: story map…', flush=True)
        story_map = StoryMap.model_validate(claude(render('impl_storymap'), StoryMap.model_json_schema(), repo, a.model))
        (repo / '.sdlc' / 'impl' / 'story-map.json').write_text(story_map.model_dump_json(indent=2))
        (a.out / 'story-map.json').write_text(story_map.model_dump_json(indent=2) + '\n')
        print(f'  {len(story_map.stories)} stories. Step 2: details…', flush=True)
        details = ImplSpecDetails.model_validate(claude(render('impl_details'), ImplSpecDetails.model_json_schema(), repo, a.model))
    spec = ImplSpec(meta=ImplSpecMeta(version='1.0'), stories=story_map.stories, **details.model_dump())
    (a.out / 'impl-spec.json').write_text(spec.model_dump_json(indent=2) + '\n')
    (a.out / 'urs.json').write_text(json.dumps(urs, indent=1, ensure_ascii=False) + '\n')
    (a.out / 'clarifications.md').write_text(clarifications)
    # Darren's own validator, when his URS parser accepts the document.
    try:
        from sdlc.artifacts.urs import parse_urs
        from sdlc.implspec import validate
        issues = [i.model_dump() if hasattr(i, 'model_dump') else str(i) for i in validate(spec, parse_urs(urs_text))]
    except Exception as e:  # noqa: BLE001 - his validator is optional here
        issues = [f'validator not run: {e}']
    (a.out / 'validation.json').write_text(json.dumps(issues, indent=1, default=str) + '\n')
    print(f'Wrote {a.out}: {len(spec.stories)} stories, {len(spec.endpoints)} endpoints, {len(spec.screens)} screens, '
          f'{len(spec.entities)} entities; {len(issues)} validator issue(s).')


if __name__ == '__main__':
    main()
