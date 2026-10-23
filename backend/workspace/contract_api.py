"""Routes for the contract (contract.py): signing what the guided flow agreed, the change proposals the code
sends back, and the arrow from the grill-down back to the functional spec. See docs/iterative-contract.md."""
from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from . import db, contract
from .models import ContractStateView, ContractView, ContractSignInput, ChangeProposalView, ChangeResolveInput

router=APIRouter(prefix='/api/projects/{pid}')

def _start_chat(c,pid,target,message,context):
    from .api import start_chat
    return start_chat(c,pid,target,message,context)

@router.get('/contract',response_model=ContractStateView)
def get_contract(pid:str):
    with db.connect() as c:db.project(c,pid);return contract.state(c,pid)

@router.get('/contract.md',response_class=PlainTextResponse)
def contract_markdown(pid:str,draft:bool=False):
    with db.connect() as c:db.project(c,pid);return contract.contract_markdown(c,pid,draft)

@router.get('/constraints.md',response_class=PlainTextResponse)
def constraints_markdown(pid:str):
    from . import flow
    with db.connect() as c:return contract.constraints_markdown(flow.effective_constraints(db.project(c,pid)))

@router.post('/contract/sign',response_model=ContractView)
def sign(pid:str,value:ContractSignInput):
    with db.connect() as c:db.project(c,pid);return contract.sign(c,pid,value.note)

@router.post('/grill/update-urs')
def grill_update_urs(pid:str):
    """The grill-down to functional spec arrow: the URS assistant proposes the edits the answers settle, for review."""
    with db.connect() as c:
        db.project(c,pid)
        return _start_chat(c,pid,'urs',contract.grill_brief(c,pid),{'page':'grill'})

@router.get('/change-proposals',response_model=list[ChangeProposalView])
def change_proposals(pid:str):
    with db.connect() as c:db.project(c,pid);return contract.change_proposals(c,pid)

@router.post('/change-proposals/sync')
def sync_change_proposals(pid:str):
    """File what the code factory is waiting on now, for items raised before a run filed them."""
    from . import code_factory
    with db.connect() as c:db.project(c,pid);return {'filed':contract.file_factory_items(c,pid,code_factory.list_human_items(pid))}

@router.post('/change-proposals/{cid}/resolve')
def resolve_change(pid:str,cid:str,value:ChangeResolveInput):
    with db.connect() as c:return contract.resolve(c,pid,cid,value.action,value.note,_start_chat)
