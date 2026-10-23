"""Read the three things an evaluation needs: the URS, the implementation spec and the built repo.

They come either from files (a fixture, or the stryker_sdlc2 sample's urs.md) or straight from a workspace
database, so a fresh run can be scored without exporting anything first.
"""
from __future__ import annotations

import json, re, sqlite3
from pathlib import Path

# Stages whose drafts are lists of StageItem, newest pipeline first. simran/guided-rework stores its functional spec
# (FEATURE / FR items) as 'backlog'; the Full SDLC path writes 'techspec'; older builds wrote 'implementation_spec'.
SPEC_STAGES = ('implementation_spec', 'backlog', 'techspec', 'stories', 'code')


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
    try:
        return load_from_conn(conn, project, stage)
    except LookupError as e:
        raise SystemExit(f'{e} in {db}')
    finally:
        conn.close()


def spec_stages(conn, project: str) -> list[str]:
    """The SPEC_STAGES this project has a draft for, in preference order."""
    have = {r[0] for r in conn.execute('SELECT DISTINCT stage FROM artifacts WHERE project_id=?', (project,))}
    return [s for s in SPEC_STAGES if s in have]


def load_from_conn(conn, project: str, stage: str | None = None) -> tuple[dict, dict, str]:
    row = conn.execute('SELECT urs FROM projects WHERE id=?', (project,)).fetchone()
    if not row:
        raise LookupError(f'No project {project}')
    urs = json.loads(row[0])
    for name in ([stage] if stage else SPEC_STAGES):
        art = conn.execute('SELECT draft FROM artifacts WHERE project_id=? AND stage=? ORDER BY version DESC LIMIT 1',
                           (project, name)).fetchone()
        if art:
            return urs, json.loads(art[0]), name
    raise LookupError(f'Project {project} has no {stage or "/".join(SPEC_STAGES)} artifact')


def default_repo(db: Path, project: str) -> Path:
    return db.parent / 'code-factory' / project / 'repo'


def is_impl_spec(spec: dict) -> bool:
    """DarrenB24/stryker_sdlc2's ImplSpec (stories with acceptance criteria, endpoints, nfr_approach), not a StageDocument."""
    return 'stories' in spec and 'items' not in spec


def normalize_spec(spec: dict) -> dict:
    """Any supported spec format as a StageDocument-shaped {'items': [...]} the checks read.

    stryker_sdlc2's ImplSpec maps as: each story is an item (id US-###, its title and as_a / i_want / so_that,
    traces_to as requirement_ids, its Given/When/Then criteria as acceptance_criteria, verified by test), with the
    method, path and summary of every endpoint that lists the story appended to its text, since the spec ties
    them to it. Each nfr_approach entry is an item for its NFR (approach as description, verification as
    criteria). Screens, entities and permissions are left out: they cite stories, not requirements."""
    if not is_impl_spec(spec):
        return spec
    endpoints = {}
    for ep in spec.get('endpoints') or []:
        for sid in ep.get('stories') or []:
            endpoints.setdefault(sid, []).append(f"{ep.get('method', '')} {ep.get('path', '')}: {ep.get('summary', '')}")
    items = []
    for st in spec.get('stories') or []:
        acs = [f"{ac.get('id', '')}: Given {ac.get('given', '')}, when {ac.get('when', '')}, then {ac.get('then', '')}"
               for ac in st.get('acceptance_criteria') or []]
        items.append({'id': st['id'], 'title': st.get('title', ''),
                      'description': ' '.join(filter(None, [f"As a {st.get('as_a', '')}, I want {st.get('i_want', '')} so that {st.get('so_that', '')}.",
                                                            *endpoints.get(st['id'], [])])),
                      'requirement_ids': st.get('traces_to') or [], 'acceptance_criteria': '\n'.join(acs),
                      'verification_method': 'test', 'depends_on': st.get('depends_on') or []})
    for n in spec.get('nfr_approach') or []:
        items.append({'id': 'APPROACH-' + n['nfr_id'], 'title': f"Approach for {n['nfr_id']}", 'description': n.get('approach', ''),
                      'requirement_ids': [n['nfr_id']], 'acceptance_criteria': n.get('verification', ''), 'verification_method': 'test'})
    return {'title': 'Implementation spec (stryker_sdlc2 format)', 'summary': spec.get('overview', ''), 'items': items}


def spec_file(folder: Path) -> Path:
    """A fixture's spec: implementation_spec.json (a StageDocument) or impl-spec.json (stryker_sdlc2's ImplSpec)."""
    return next((p for p in (folder / 'implementation_spec.json', folder / 'impl-spec.json') if p.exists()), folder / 'implementation_spec.json')

