"""Make a project whose accepted functional spec is a stryker_sdlc2 ImplSpec, so our Code Factory builds from it.

For comparing spec formats on the same build (evals/README.md, "Comparing spec formats"): the new project copies the
source project's uploaded URS, constraint modules and answered grill-down questions (recorded as the same binding
decisions), so the only difference between the two builds is the spec. The ImplSpec becomes the functional spec
without dropping anything: each story is an item (its narrative, traces and AC-### criteria), and the overview,
endpoints, entities, permissions, screens, UI foundation, error handling and NFR approaches become spec sections,
which the build planner reads and docs/FUNCTIONAL_SPEC.md carries.

  SDLC_DATA_DIR=<data> .venv/bin/python scripts/import_impl_spec.py --from-project <id> --spec impl-spec.json
Prints the new project's id; start its build from the app (Build) or POST /api/projects/<id>/build.
"""
from __future__ import annotations

import argparse, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from workspace import db, flow, ontology, service  # noqa: E402
from workspace.models import ProjectInput  # noqa: E402


def _table(rows: list[list], head: list[str]) -> str:
    cell = lambda v: ' '.join(str(v if v not in (None, '') else '-').split()).replace('|', '\\|')
    return '\n'.join(['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)] + ['| ' + ' | '.join(cell(v) for v in r) + ' |' for r in rows])


def to_stage_draft(spec: dict) -> dict:
    items = []
    for st in spec['stories']:
        criteria = [f"{ac['id']} ({ac.get('test_level', '')}): Given {ac['given']}, when {ac['when']}, then {ac['then']}" for ac in st['acceptance_criteria']]
        items.append({'id': st['id'], 'title': 'US: ' + st['title'],
                      'description': f"As a {st['as_a']}, I want {st['i_want']} so that {st['so_that']}. Priority {st.get('priority', '')}, size {st.get('size', '')}."
                                     + (f" Creates {', '.join(st['creates_entities'])}." if st.get('creates_entities') else '')
                                     + (f" Uses {', '.join(st['uses_entities'])}." if st.get('uses_entities') else ''),
                      'requirement_ids': st['traces_to'], 'acceptance_criteria': '\n'.join(criteria), 'verification_method': 'test',
                      'depends_on': st.get('depends_on', [])})
    sections = [{'term': 'Overview', 'definition': spec.get('overview', '')}]
    if spec.get('endpoints'):
        sections.append({'term': 'API endpoints', 'definition': _table(
            [[e['id'], e['method'], e['path'], ', '.join(e.get('auth_roles', [])), e.get('summary', ''), e.get('request_schema', ''),
              '; '.join(f"{r['status']} {r['description']} {r.get('body', '')}" for r in e.get('responses', [])), ', '.join(e.get('stories', []))]
             for e in spec['endpoints']], ['ID', 'Method', 'Path', 'Roles', 'Summary', 'Request', 'Responses', 'Stories'])})
    if spec.get('entities'):
        sections.append({'term': 'Entities', 'definition': '\n\n'.join(
            f"**{e['id']}** {e.get('description', '')}\n" + _table([[f['name'], f['type'], 'yes' if f.get('required') else 'no', f.get('constraints', '')] for f in e['fields']],
                                                                    ['Field', 'Type', 'Required', 'Constraints'])
            + (f"\nRelations: {', '.join(e['relations'])}" if e.get('relations') else '') for e in spec['entities'])})
    if spec.get('permissions'):
        sections.append({'term': 'Permissions', 'definition': _table([[p['role'], p['action'], 'allowed' if p['allowed'] else 'denied'] for p in spec['permissions']],
                                                                     ['Role', 'Action', 'Allowed'])})
    if spec.get('screens'):
        sections.append({'term': 'Screens', 'definition': '\n\n'.join(
            f"**{s['id']} {s['name']}** ({s.get('route', '')}, {s.get('layout', '')}; roles {', '.join(s.get('roles', []))}; stories {', '.join(s.get('stories', []))})\n"
            + '\n'.join(f"- {k}: {'; '.join(s[k])}" for k in ('components', 'fields', 'columns', 'actions', 'states', 'error_messages') if s.get(k))
            + (f"\n- empty state: {s['empty_state']}" if s.get('empty_state') else '') for s in spec['screens'])})
    if spec.get('ui_foundation'):
        sections.append({'term': 'UI foundation', 'definition': json.dumps(spec['ui_foundation'], indent=1)})
    for term in ('error_handling', 'component_diagram'):
        if spec.get(term):
            sections.append({'term': term.replace('_', ' ').capitalize(), 'definition': spec[term]})
    if spec.get('nfr_approach'):
        sections.append({'term': 'NFR approach', 'definition': _table([[n['nfr_id'], n['approach'], n['verification']] for n in spec['nfr_approach']], ['NFR', 'Approach', 'Verification'])})
    return {'title': 'Implementation spec (stryker_sdlc2 format)', 'summary': spec.get('overview', '')[:600], 'sections': sections, 'items': items,
            'assumptions': [a['text'] for a in spec.get('assumptions', [])] + [f"Out of scope: {o}" for o in spec.get('out_of_scope', [])],
            'open_issues': [q['text'] for q in spec.get('open_questions', [])]}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--from-project', required=True)
    ap.add_argument('--spec', required=True, type=Path)
    ap.add_argument('--name', default='')
    a = ap.parse_args(argv)
    spec = json.loads(a.spec.read_text())
    with db.connect() as c:
        src = db.project(c, a.from_project)
        p = service.create_project(c, ProjectInput(system_name=a.name or src['system_name'] + ' (Darren spec)'))
        pid = p['id']
        urs_source = c.execute("SELECT title,text FROM sources WHERE project_id=? AND kind='urs' ORDER BY created_at DESC LIMIT 1", (a.from_project,)).fetchone()
        service.import_urs(c, pid, urs_source['text'], urs_source['title'].replace('URS: ', ''))
        db.add_source(c, pid, urs_source['title'], 'urs', urs_source['text'])
        flow.save_constraints(c, pid, src['constraints']['modules'])
        for q in c.execute("SELECT * FROM questions WHERE project_id=? AND origin=? AND status='answered' ORDER BY rowid", (a.from_project, flow.ORIGIN)).fetchall():
            q = dict(q)
            q['id'] = db.uid()
            c.execute('INSERT INTO questions(id,project_id,topic,question,rationale,options,recommended,impact,decision_key,targets,origin,depends_on,status,answer) '
                      'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (q['id'], pid, q['topic'], q['question'], q['rationale'], q['options'], q['recommended'], q['impact'],
                                                         q['decision_key'], q['targets'], q['origin'], q['depends_on'], 'answered', q['answer']))
            ontology.decide_from_answer(c, pid, q, q['answer'], 'answered')
        flow.set_flow(c, pid, grill_round=1, grill_done=True, grill_urs_revision=db.project(c, pid)['revision'],
                      grill_constraints_hash=flow.constraints_hash(flow.effective_constraints(db.project(c, pid))))
        payload = service.stage_inputs(c, pid, flow.SPEC_STAGE)
        aid, stale = service.store_artifact(c, pid, payload, to_stage_draft(spec))
        flow.accept(c, pid, aid)
    print(pid)


if __name__ == '__main__':
    main()
