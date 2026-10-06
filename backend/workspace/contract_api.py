"""Routes for the iterative contract: grill-down, Constraints & architecture document, signing and the
change proposals the code sends back. See contract.py and docs/iterative-contract.md."""
from fastapi import APIRouter
from fastapi.responses import PlainTextResponse
from . import db, contract
from .models import (ContractStateView, ContractView, DocumentView, DocumentEdit, GrillNextInput, GrillAnswerInput, GrillRoundInput,
                     SectionAgreeInput, ContractSignInput, ChangeProposalView, ChangeResolveInput)

router=APIRouter(prefix='/api/projects/{pid}')

def _start_chat(c,pid,target,message,context):
    from .api import start_chat
    return start_chat(c,pid,target,message,context)

@router.get('/contract',response_model=ContractStateView)
def get_contract(pid:str):
    with db.connect() as c:db.project(c,pid);return contract.state(c,pid)

@router.get('/contract.md',response_class=PlainTextResponse)
def contract_markdown(pid:str):
    with db.connect() as c:db.project(c,pid);return contract.contract_markdown(c,pid)

@router.post('/contract/grill/next')
def grill_next(pid:str,value:GrillNextInput):
    with db.connect() as c:db.project(c,pid);return {'id':contract.request_turn(c,pid,value.section)}

@router.post('/contract/grill/turns/{tid}/answer')
def grill_answer(pid:str,tid:str,value:GrillAnswerInput):
    with db.connect() as c:return contract.answer_turn(c,pid,tid,value.status,value.answer)

@router.post('/contract/grill/answers')
def grill_round(pid:str,value:GrillRoundInput):
    """Answer a whole round at once; the next round is prepared from all of them."""
    with db.connect() as c:db.project(c,pid);return contract.answer_round(c,pid,[a.model_dump() for a in value.answers])

@router.post('/contract/sections/{section}/agree')
def agree_section(pid:str,section:str,value:SectionAgreeInput):
    with db.connect() as c:db.project(c,pid);return contract.agree_section(c,pid,section,value.summary)

@router.post('/contract/sections/{section}/reopen')
def reopen_section(pid:str,section:str):
    with db.connect() as c:db.project(c,pid);return {'id':contract.reopen_section(c,pid,section)}

@router.post('/contract/sections/{section}/apply')
def apply_section(pid:str,section:str):
    """The URS arrow: send what a section agreed to the URS assistant, which proposes the edits for review."""
    if section not in ('urs','stories'):raise LookupError('Only the URS and user stories sections update the URS.')
    with db.connect() as c:
        db.project(c,pid)
        return _start_chat(c,pid,'urs',contract.section_brief(c,pid,section),{'page':'contract','section':section})

@router.put('/contract/documents/constraints',response_model=DocumentView)
def save_constraints(pid:str,value:DocumentEdit):
    with db.connect() as c:db.project(c,pid);return contract.save_document(c,pid,'constraints',value.content,value.base_version,value.rationale)

@router.post('/contract/documents/constraints/{version}/agree',response_model=DocumentView)
def agree_constraints(pid:str,version:int):
    with db.connect() as c:db.project(c,pid);return contract.agree_document(c,pid,'constraints',version)

@router.get('/contract/documents/constraints.md',response_class=PlainTextResponse)
def constraints_markdown(pid:str):
    with db.connect() as c:
        db.project(c,pid);doc=contract.agreed_document(c,pid) or contract.latest_document(c,pid)
        if not doc:raise LookupError('No Constraints & architecture document yet')
        return doc['content']

@router.post('/contract/sign',response_model=ContractView)
def sign(pid:str,value:ContractSignInput):
    with db.connect() as c:db.project(c,pid);return contract.sign(c,pid,value.note)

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
