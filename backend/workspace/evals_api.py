"""Routes for the Evals tab: score a project's spec and build (or a checked-in fixture) against a URS rubric with the
deterministic evaluator in evals/ (see evals/README.md). The last report per source is kept under data/evals/."""
import json, os, sys, threading
from typing import Literal
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from . import db

sys.path.insert(0, str(db.ROOT))
from evals import adapter_gen, brownfield, human, loaders, questions_check, run as evals_run  # noqa: E402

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

BASELINE_ORDER = ('single', 'alone', 'with-spec')

def baselines(project_id: str) -> list[dict]:
    """The Claude Code baselines built from this project's URS (evals/baseline.py records them), alone first, each with
    whether its repo is still there to preview."""
    saved = _saved(f'baselines-{project_id}') or {}
    rows = [dict(v, repo_ready=os.path.isdir(os.path.join(v.get('repo', ''), '.git'))) for v in saved.values()]
    return sorted(rows, key=lambda r: BASELINE_ORDER.index(r['key']) if r.get('key') in BASELINE_ORDER else len(BASELINE_ORDER))

@router.get('/baselines')
def list_baselines(project_id: str):
    with db.connect() as c:
        db.project(c, project_id)
    return {'baselines': [{k: v for k, v in r.items() if k != 'repo'} for r in baselines(project_id)]}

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


# Human review (evals/human.py): reviewers rate each criterion's items here instead of on a CSV sheet. Ratings are kept
# per source under data/evals/human-<source>-<name>.json as {"reviewers": {"1": "Ana"}, "ratings": {"H2": {"FR-001":
# {"1": "Y", "2": "N"}}}}; scoring, agreement and the proxy pairing are human.score's, so the tab and the command line
# give the same result.

class HumanRatingInput(BaseModel):
    source: Literal['project', 'fixture'] = 'project'
    name: str
    criterion: str
    item_id: str
    reviewer: int
    value: str = ''  # '' clears the rating

class HumanReviewerInput(BaseModel):
    source: Literal['project', 'fixture'] = 'project'
    name: str
    reviewer: int
    label: str = ''

# Ratings are read, changed and rewritten whole, so saves take this lock: two reviewers rating at once would otherwise
# each rewrite the file from what they read, and one's rating would be lost. The app runs as one process.
_human_lock = threading.Lock()

def _human_path(source: str, name: str):
    return db.data_dir() / 'evals' / f'human-{_key(source, name)}.json'

def _human_saved(source: str, name: str) -> dict:
    path = _human_path(source, name)
    saved = json.loads(path.read_text()) if path.exists() else {}
    return {'reviewers': saved.get('reviewers') or {}, 'ratings': saved.get('ratings') or {}}

def _human_source(source: str, name: str):
    """404 unless the project or fixture exists, so ratings are only kept for something there is to rate."""
    if source == 'project':
        with db.connect() as c:
            db.project(c, name)
    elif name not in _fixtures():
        raise HTTPException(404, f'No fixture named {name}')

def _human_run(source: str, name: str) -> dict:
    _human_source(source, name)
    if source == 'project':
        with db.connect() as c:
            run = human.load_conn(c, name)
    else:
        run = human.load_fixture(EVALS / 'fixtures' / name)
    run['report'] = _saved(_key(source, name))  # H4's proxy reads the last report's B7 scenarios
    return run

def _human_view(source: str, name: str) -> dict:
    run, saved = _human_run(source, name), _human_saved(source, name)
    ratings = human.ratings_from_cells(saved['ratings'])
    criteria = []
    for c in human.CRITERIA.values():
        criteria.append({'id': c.id, 'stage': c.stage, 'name': c.name, 'question': c.question, 'scale': c.scale,
                         'pass_mark': c.pass_mark, 'threshold': c.threshold, 'reviewers': c.reviewers, 'proxy_name': c.proxy_name,
                         'items': [{'id': it['id'], 'text': it['text'], 'context': it['context']} for it in c.items(run)],
                         'ratings': saved['ratings'].get(c.id, {}), 'result': human.score(c, run, ratings)})
    questions = None
    if source == 'project':
        # Q1-Q5 (requirement 1.2 and 2.3); Q4 is H1, scored from the ratings given here.
        h1 = {item: tuple(v >= 1 for v in r[:2]) for (cid, item), r in ratings.items() if cid == 'H1' and None not in r[:2]}
        with db.connect() as c:
            questions = questions_check.check(questions_check.load(c, name), h1 or None)
    return {'reviewers': saved['reviewers'], 'criteria': criteria, 'questions': questions,
            'thresholds': {'agreement': human.MIN_AGREEMENT, 'pairing': human.PAIRING_AGREEMENT, 'min_paired': human.MIN_PAIRED}}

def _human_write(source: str, name: str, saved: dict):
    path = _human_path(source, name)
    path.parent.mkdir(exist_ok=True)
    # Written beside the file and swapped in, so a save cut short leaves the last good file, not half a JSON one.
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(saved, indent=1))
    os.replace(tmp, path)

@router.get('/human')
def human_review(source: Literal['project', 'fixture'], name: str):
    return _human_view(source, name)

@router.put('/human/rating')
def rate(value: HumanRatingInput):
    c = human.CRITERIA.get(value.criterion)
    if not c:
        raise HTTPException(404, f'No criterion {value.criterion}')
    if not 1 <= value.reviewer <= c.reviewers:
        raise HTTPException(422, f'{c.id} has reviewers 1 to {c.reviewers}')
    cell = value.value.strip()
    if cell and human._rating(cell, c.scale) is None:
        raise HTTPException(422, 'Y or N' if c.scale == 'yesno' else 'A rating from 1 to 5')
    if value.item_id not in {it['id'] for it in c.items(_human_run(value.source, value.name))}:
        raise HTTPException(404, f'{c.id} has no item {value.item_id}')
    with _human_lock:
        saved = _human_saved(value.source, value.name)
        cells = saved['ratings'].setdefault(c.id, {}).setdefault(value.item_id, {})
        if cell:
            cells[str(value.reviewer)] = cell
        else:
            cells.pop(str(value.reviewer), None)
        _human_write(value.source, value.name, saved)
    return _human_view(value.source, value.name)

@router.put('/human/reviewer')
def name_reviewer(value: HumanReviewerInput):
    if not 1 <= value.reviewer <= max(c.reviewers for c in human.CRITERIA.values()):
        raise HTTPException(422, 'No such reviewer')
    _human_source(value.source, value.name)
    with _human_lock:
        saved = _human_saved(value.source, value.name)
        saved['reviewers'][str(value.reviewer)] = value.label.strip()[:60]
        _human_write(value.source, value.name, saved)
    return {'reviewers': saved['reviewers']}
