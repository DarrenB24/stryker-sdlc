"""Routes for an imported codebase (codebase.py): import, profile commands, baseline tests, analysis, baseline URS."""
from pathlib import Path
from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import PlainTextResponse
from . import db, codebase, hosting, contract, codechanges
from .models import CodebaseView, CodebaseImportInput, CodebaseCommandsInput, AddBaselineInput, ProjectView, CodebaseDelivery, PullRequestInput, ReviewFeedback, ContractView, ContractClauseInput, ContractAddInput, CodeChangeView, CodeChangeInput, CodeChangeRevision

router = APIRouter(prefix='/api/projects/{pid}')
CHUNK = 1024 * 1024

def _start_import(c, pid, origin, location, archive=''):
    p = db.project(c, pid);rec = codebase.record(c, pid)
    if not rec and codebase.repo_path(pid).exists():
        raise ValueError('This project already has an app built from scratch. Create a new project to import a codebase.')
    if rec and rec.get('status') == 'importing':raise ValueError('An import is already running for this project.')
    if rec and rec.get('work_branch'):
        raise ValueError('Changes have been built into this codebase. Create a new project to import another one.')
    jid = db.enqueue(c, pid, 'codebase_import', {'origin': origin, 'location': location, 'archive': archive}, dedup_key=f'codebase:{pid}')
    codebase.save(c, pid, {'origin': origin, 'location': codebase.display_url(location) if origin == 'git' else location,
                           'status': 'importing', 'error': ''})
    return {'id': jid}

@router.get('/codebase', response_model=CodebaseView | None)
def get_codebase(pid: str):
    with db.connect() as c:return codebase.record(c, pid)

@router.post('/codebase')
def import_from(pid: str, value: CodebaseImportInput):
    """Import from a git URL or a folder on this machine. The URL or path is checked now; the copy runs as a job."""
    location = value.location.strip()
    if value.origin == 'git':codebase.safe_git_url(location)
    else:
        folder = Path(location).expanduser()
        if not folder.is_absolute() or not folder.is_dir():raise ValueError('Give the absolute path of a folder on this machine.')
    with db.connect() as c:return _start_import(c, pid, value.origin, location)

@router.post('/codebase/zip')
async def import_zip(pid: str, file: UploadFile = File(...)):
    name = Path(file.filename or 'code.zip').name
    if not name.lower().endswith('.zip'):raise HTTPException(400, 'Upload the codebase as a .zip file.')
    with db.connect() as c:db.project(c, pid)
    target = db.data_dir() / 'uploads' / pid / (db.uid() + '.zip');target.parent.mkdir(parents=True, exist_ok=True)
    size = 0;limit = codebase.MAX_MB * 1024 * 1024
    with open(target, 'wb') as out:
        while chunk := await file.read(CHUNK):
            size += len(chunk)
            if size > limit:
                out.close();target.unlink(missing_ok=True)
                raise HTTPException(413, f'The zip must be {codebase.MAX_MB:.0f} MB or smaller.')
            out.write(chunk)
    import zipfile
    if not zipfile.is_zipfile(target):
        target.unlink(missing_ok=True);raise HTTPException(400, 'That file is not a readable zip archive.')
    try:
        with db.connect() as c:return _start_import(c, pid, 'zip', name, str(target))
    except Exception:
        target.unlink(missing_ok=True);raise

@router.put('/codebase/commands', response_model=CodebaseView)
def confirm_commands(pid: str, value: CodebaseCommandsInput):
    """The user's confirmation (or correction) of how to install, build, test and start the code. Nothing of the
    repository's runs before this."""
    with db.connect() as c:
        rec = codebase.record(c, pid)
        if not rec or rec.get('status') != 'imported':raise ValueError('Import a codebase first.')
        commands = (rec.get('profile') or {}).setdefault('commands', {})
        for key in ('install', 'build', 'test', 'start'):
            entry = commands.get(key) or {'command': '', 'source': ''};text = getattr(value, key).strip()
            if text != entry.get('command', ''):entry = {'command': text, 'source': 'you' if text else ''}
            commands[key] = entry
        rec['profile_confirmed'] = True
        return codebase.save(c, pid, rec)

@router.post('/codebase/baseline')
def run_baseline(pid: str):
    with db.connect() as c:
        rec = codebase.record(c, pid)
        if not rec or rec.get('status') != 'imported':raise ValueError('Import a codebase first.')
        if not rec.get('profile_confirmed'):raise ValueError('Confirm the commands first: the baseline runs the repository\'s own code.')
        if not ((rec.get('profile') or {}).get('commands') or {}).get('test', {}).get('command'):
            raise ValueError('Enter a test command to run the baseline tests.')
        return {'id': db.enqueue(c, pid, 'codebase_baseline', {}, dedup_key=f'codebase-baseline:{pid}')}

@router.post('/codebase/analyze')
def analyze(pid: str):
    with db.connect() as c:
        rec = codebase.record(c, pid)
        if not rec or rec.get('status') != 'imported':raise ValueError('Import a codebase first.')
        return {'id': db.enqueue(c, pid, 'codebase_analyze', {}, dedup_key=f'codebase-analyze:{pid}')}

@router.post('/codebase/requirements', response_model=ProjectView)
def add_requirements(pid: str, value: AddBaselineInput):
    with db.connect() as c:return codebase.add_requirements(c, pid, value.exclude)

@router.get('/codebase/delivery', response_model=CodebaseDelivery)
def get_delivery(pid: str):
    """What the factory has built into the imported code so far, against the commit it was imported at."""
    with db.connect() as c:
        rec = codebase.record(c, pid)
        if not rec or rec.get('status') != 'imported':raise LookupError('This project has no imported codebase.')
    return {**codebase.delivery(pid, rec), **hosting.state(pid, rec)}

@router.get('/codebase/delivery/patch', response_class=PlainTextResponse)
def download_patch(pid: str):
    with db.connect() as c:
        rec = codebase.record(c, pid)
        if not rec or rec.get('status') != 'imported':raise LookupError('This project has no imported codebase.')
    name = (rec.get('work_branch') or 'changes').replace('/', '-') + '.patch'
    return PlainTextResponse(codebase.patch(pid, rec), media_type='text/x-patch',
                             headers={'Content-Disposition': f'attachment; filename="{name}"'})

@router.post('/codebase/delivery/local', response_model=CodebaseView)
def deliver_local(pid: str):
    """Add the built work as a branch of the git repository on this machine it was imported from."""
    with db.connect() as c:return codebase.deliver_local(c, pid)

@router.post('/codebase/delivery/push', response_model=CodebaseView)
def push(pid: str):
    """Push the built work to the codebase's git host as the work branch, with the user's own git credentials."""
    with db.connect() as c:return hosting.push(c, pid)

@router.get('/codebase/delivery/pull-request/body', response_class=PlainTextResponse)
def pull_request_body(pid: str):
    with db.connect() as c:return hosting.pr_body(c, pid)

@router.post('/codebase/delivery/pull-request', response_model=CodebaseView)
def open_pull_request(pid: str, value: PullRequestInput):
    with db.connect() as c:return hosting.open_pull_request(c, pid, value.title, value.body)

@router.get('/codebase/delivery/pull-request/feedback', response_model=ReviewFeedback)
def review_feedback(pid: str):
    with db.connect() as c:return hosting.feedback(c, pid)

@router.post('/codebase/delivery/pull-request/feedback/{item_id}/change')
def address_feedback(pid: str, item_id: str):
    """One review comment becomes a change request, built into the branch; the next push updates the pull request."""
    with db.connect() as c:return hosting.address(c, pid, item_id)

def _contract_view(c, pid):
    rec = codebase.record(c, pid)
    if not rec or rec.get('status') != 'imported':raise LookupError('This project has no imported codebase.')
    current = rec.get('contract') or contract.rebuild(c, pid)
    return {'contract': current, 'sections': contract.sections(current), 'unconfirmed': contract.unconfirmed(current),
            'checks': contract.CHECKS, 'markdown': contract.markdown(current)}

@router.get('/codebase/contract', response_model=ContractView)
def get_contract(pid: str):
    """The codebase contract: what the code is, its stack and conventions, and what must keep working, clause by clause."""
    with db.connect() as c:return _contract_view(c, pid)

@router.post('/codebase/contract/sections/{section}/confirm', response_model=ContractView)
def confirm_contract_section(pid: str, section: str):
    with db.connect() as c:
        try:contract.confirm_section(c, pid, section)
        finally:c.commit()
        return _contract_view(c, pid)

@router.patch('/codebase/contract/clause', response_model=ContractView)
def update_contract_clause(pid: str, value: ContractClauseInput):
    """Edit a clause (it becomes yours, confirmed), answer an open question, or confirm, reopen or remove it."""
    with db.connect() as c:
        contract.update_clause(c, pid, value.id, value.text, value.status)
        return _contract_view(c, pid)

@router.post('/codebase/contract/clause', response_model=ContractView)
def add_contract_clause(pid: str, value: ContractAddInput):
    with db.connect() as c:
        contract.add_clause(c, pid, value.section, value.text, value.title)
        return _contract_view(c, pid)

@router.get('/codebase/changes', response_model=list[CodeChangeView])
def list_changes(pid: str):
    with db.connect() as c:return codechanges.view(c, pid)

def _change(c, pid, cid):
    return next(x for x in codechanges.view(c, pid) if x['id'] == cid)

@router.post('/codebase/changes', response_model=CodeChangeView)
def request_change(pid: str, value: CodeChangeInput):
    """Describe a change; an agent plans it on the real code, and nothing is built until it is approved."""
    with db.connect() as c:
        change = codechanges.request(c, pid, value.request)
        return _change(c, pid, change['id'])

@router.post('/codebase/changes/{cid}/revise', response_model=CodeChangeView)
def revise_change(pid: str, cid: str, value: CodeChangeRevision):
    with db.connect() as c:
        codechanges.revise(c, pid, cid, value.request, [a.model_dump() for a in value.answers])
        return _change(c, pid, cid)

@router.post('/codebase/changes/{cid}/approve', response_model=CodeChangeView)
def approve_change(pid: str, cid: str):
    """The plan becomes a contract clause and one Code Factory task scoped to the files it names."""
    with db.connect() as c:
        codechanges.approve(c, pid, cid)
        return _change(c, pid, cid)

@router.post('/codebase/changes/{cid}/discard', response_model=CodeChangeView)
def discard_change(pid: str, cid: str):
    with db.connect() as c:
        codechanges.discard(c, pid, cid)
        return _change(c, pid, cid)
