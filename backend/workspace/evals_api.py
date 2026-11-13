"""Routes for the Evals tab: score a project's spec and build (or a checked-in fixture) against a URS rubric with the
deterministic evaluator in evals/ (see evals/README.md). The last report per source is kept under data/evals/."""
import json, sys
from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from . import db

sys.path.insert(0, str(db.ROOT))
from evals import adapter_gen, brownfield, loaders, run as evals_run  # noqa: E402

EVALS = db.ROOT / 'evals'
router = APIRouter(prefix='/api/evals')

class EvalRunInput(BaseModel):
    source: Literal['project', 'fixture'] = 'project'
    project_id: str = ''
    fixture: str = ''
    rubric: str
    adapter: str = ''
    stage: str = ''
    static_only: bool = False

def _files(folder: str) -> dict:
    return {p.name: json.loads(p.read_text()) for p in sorted((EVALS / folder).glob('*.json'))}

def _fixtures() -> list[str]:
    return sorted(p.name for p in (EVALS / 'fixtures').iterdir() if p.is_dir()) if (EVALS / 'fixtures').exists() else []

def _pick(folder: str, name: str) -> dict:
    # Only names the listing offers, so a request can't read files outside evals/.
    files = _files(folder)
    if name not in files:
        raise HTTPException(404, f'No {folder[:-1]} named {name}')
    return files[name]

def _key(source: str, name: str) -> str:
    return f'{source}-{name}'

def _saved(key: str):
    path = db.data_dir() / 'evals' / f'{key}.json'
    return json.loads(path.read_text()) if path.exists() else None

@router.get('/options')
def options(project_id: str = ''):
    stages, repo, imported = [], False, False
    if project_id:
        from . import code_factory
        with db.connect() as c:
            imported = bool(db.project(c, project_id).get('codebase'))
            stages = loaders.spec_stages(c, project_id)
        repo = code_factory.repo_dir(project_id).exists()
    return {'rubrics': [{'file': f, 'sample': r.get('sample', f), 'description': r.get('description', ''),
                         'requirements': list(r.get('requirements', {}))} for f, r in _files('golden').items()],
            'adapters': [{'file': f, 'description': a.get('description', '')} for f, a in _files('adapters').items()],
            'fixtures': _fixtures(), 'stages': stages, 'repo': repo, 'imported': imported}

@router.get('/last')
def last(source: Literal['project', 'fixture'], name: str):
    return {'report': _saved(_key(source, name))}

@router.post('/run')
def run(value: EvalRunInput):
    rubric = _pick('golden', value.rubric)
    auto = value.adapter == 'auto'
    adapter = _pick('adapters', value.adapter) if value.adapter and not auto else None
    if value.source == 'project':
        from . import code_factory
        with db.connect() as c:
            db.project(c, value.project_id)
            urs, spec, stage = loaders.load_from_conn(c, value.project_id, value.stage or None)
        repo = code_factory.repo_dir(value.project_id)
        name, label = value.project_id, f'project {value.project_id} · {stage}'
    else:
        if value.fixture not in _fixtures():
            raise HTTPException(404, f'No fixture named {value.fixture}')
        folder = EVALS / 'fixtures' / value.fixture
        urs = loaders.load_urs(next(p for p in (folder / 'urs.json', folder / 'urs.md') if p.exists()))
        spec = json.loads(loaders.spec_file(folder).read_text())
        repo, name, label = folder / 'repo', value.fixture, f'fixture {value.fixture}'
    score = lambda a: evals_run.evaluate(urs, spec, repo if repo.exists() else None, rubric, a, execute=not value.static_only,
                                         inputs={'spec': label, 'repo': str(repo) if repo.exists() else 'none'})
    if auto and repo.exists() and not value.static_only:
        # The evaluator writes this build's adapter (evals/adapter_gen.py), kept per project and reused while the
        # build's commit is unchanged.
        adapter, report = adapter_gen.auto(repo, rubric, score, cache=db.data_dir() / 'evals' / 'adapters' / f'{_key(value.source, name)}.json')
        report['adapter'] = adapter
    else:
        report = score(adapter)
    report['settings'] = {'rubric': value.rubric, 'adapter': value.adapter, 'static_only': value.static_only}
    out = db.data_dir() / 'evals'
    out.mkdir(exist_ok=True)
    (out / f'{_key(value.source, name)}.json').write_text(json.dumps(report, indent=1))
    return {'report': report}

class BrownfieldInput(BaseModel):
    project_id: str
    static_only: bool = False

@router.post('/brownfield')
def run_brownfield(value: BrownfieldInput):
    """Chunk C for a project that started from an existing codebase: did the build change it safely (evals/brownfield.py)?
    Needs no rubric. The last report is kept beside the others."""
    from . import code_factory
    with db.connect() as c:
        db.project(c, value.project_id)
        try:
            urs, spec, plan, record = brownfield.load(c, value.project_id)
        except LookupError as exc:
            raise HTTPException(409, str(exc))
    repo = code_factory.repo_dir(value.project_id)
    report = brownfield.evaluate(urs, spec, plan, record, repo, execute=not value.static_only,
                                 added_dependencies=code_factory.added_dependencies(value.project_id))
    report['markdown'] = brownfield.render_markdown(report)
    out = db.data_dir() / 'evals'
    out.mkdir(exist_ok=True)
    (out / f'brownfield-{value.project_id}.json').write_text(json.dumps(report, indent=1))
    return {'report': report}

@router.get('/brownfield/last')
def last_brownfield(project_id: str):
    path = db.data_dir() / 'evals' / f'brownfield-{project_id}.json'
    return {'report': json.loads(path.read_text()) if path.exists() else None}
