"""Read the three things an evaluation needs: the URS, the implementation spec and the built repo.

They come either from files (a fixture, or the stryker_sdlc2 sample's urs.md) or straight from a workspace
database, so a fresh run can be scored without exporting anything first.
"""
from __future__ import annotations

import json, re, sqlite3
from pathlib import Path

# Stages whose drafts are lists of StageItem, newest pipeline first. The guided flow writes 'stories' and
# 'code'; the Full SDLC path writes 'techspec'; older builds wrote 'implementation_spec'.
SPEC_STAGES = ('implementation_spec', 'techspec', 'stories', 'code')


def requirements_from_urs(urs: dict) -> list[dict]:
    """[{id, kind, text}] for every UR and NFR, in document order."""
    out = []
    for kind, key in (('UR', 'user_requirements'), ('NFR', 'non_functional_requirements')):
        for r in urs.get(key) or []:
            text = ' '.join(filter(None, [r.get('description'), r.get('measurable_criteria'), r.get('acceptance_criteria')]))
            out.append({'id': r['id'], 'kind': kind, 'text': text})
    return out


def parse_urs_markdown(text: str) -> dict:
    """The requirement tables of a URS in the stryker_sdlc2 Markdown layout (samples/*/urs.md)."""
    urs = {'user_requirements': [], 'non_functional_requirements': []}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if not cells or not re.fullmatch(r'(UR|NFR)-\d+', cells[0]):
            continue
        if cells[0].startswith('UR-'):
            urs['user_requirements'].append({'id': cells[0], 'description': cells[1]})
        else:
            urs['non_functional_requirements'].append({'id': cells[0], 'category': cells[1], 'description': cells[2],
                                                       'measurable_criteria': cells[3] if len(cells) > 3 else ''})
    return urs


def load_urs(path: Path) -> dict:
    text = path.read_text()
    return json.loads(text) if path.suffix == '.json' else parse_urs_markdown(text)


def load_from_db(db: Path, project: str, stage: str | None = None) -> tuple[dict, dict, str]:
    """(urs, spec draft, stage) for a project in a workspace.sqlite3. Takes the newest version of the first
    stage in SPEC_STAGES that has one, unless a stage is named; stale drafts count, since an evaluation
    usually runs after the user has moved on."""
    conn = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    row = conn.execute('SELECT urs FROM projects WHERE id=?', (project,)).fetchone()
    if not row:
        raise SystemExit(f'No project {project} in {db}')
    urs = json.loads(row['urs'])
    for name in ([stage] if stage else SPEC_STAGES):
        art = conn.execute('SELECT draft FROM artifacts WHERE project_id=? AND stage=? ORDER BY version DESC LIMIT 1',
                           (project, name)).fetchone()
        if art:
            return urs, json.loads(art['draft']), name
    raise SystemExit(f'Project {project} has no {stage or "/".join(SPEC_STAGES)} artifact')


def default_repo(db: Path, project: str) -> Path:
    return db.parent / 'code-factory' / project / 'repo'
