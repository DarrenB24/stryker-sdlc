"""Add the fictional cereal2 project to the local workspace, ready for the Code Factory.

Creates a project with an approved URS baseline, an accepted Implementation spec and an accepted
Iterative programming plan (the same four work items as scripts/factory_cereal2.py), so the
Code Factory page can be tried without generating those stages through a model. Adds a new
project each time it runs; existing projects are not touched.

    .venv/bin/python scripts/seed_cereal2.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
sys.path.insert(0, str(ROOT / 'scripts'))

from factory_cereal2 import MANIFEST
from workspace import db, service
from workspace.models import ProjectInput, StageDraft


def main():
    db.init()
    with db.connect() as conn:
        p = service.create_project(conn, ProjectInput(
            system_name='cereal2', work_id='CEREAL-2', author='Fictional demo',
            description='Fictional cereal subscription service: browse a catalog and place orders.'))
        pid = p['id']
        baseline_id = db.uid()
        conn.execute('INSERT INTO baselines(id, project_id, revision, urs, rationale, created_at) VALUES(?,?,?,?,?,?)',
                     (baseline_id, pid, p['revision'], db.dump(p['urs']), 'Fictional seed baseline', db.now()))
        spec = StageDraft(
            title='cereal2 implementation spec', summary='Node/Express API in backend/ serving a static catalog page from frontend/.',
            assumptions=['Fictional demonstration data.'])
        tasks = StageDraft(
            title='cereal2 iterative programming plan', summary='Four epics that build cereal2 from an empty repository.',
            items=[{'id': t['id'], 'title': t['title'], 'description': t['description'],
                    'requirement_ids': t['requirement_ids'], 'depends_on': t['depends_on'],
                    'write_scope': t['write_scope']} for t in MANIFEST])
        spec_id = db.uid()
        for aid, stage, draft, upstream in ((spec_id, 'implementation_spec', spec, []), (db.uid(), 'iterative_programming', tasks, [spec_id])):
            conn.execute(
                'INSERT INTO artifacts(id,project_id,stage,version,baseline_id,upstream,draft,status,stale,created_at,reviewed) '
                'VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (aid, pid, stage, 1, baseline_id, db.dump(upstream), db.dump(draft.model_dump()), 'accepted', 0, db.now(), 1))
    print(f'Created cereal2 project {pid}. Open it in the app and go to Code Factory.')


if __name__ == '__main__':
    main()
