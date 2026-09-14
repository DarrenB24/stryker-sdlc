from . import db, service
from .models import ProjectInput

def create_demo(c):
    p=service.create_project(c,ProjectInput(system_name='Operations Request Hub',system_version='1.0',work_id='DEMO-001',author='Demo Analyst',description='Fictional demonstration: operations requests arrive by email. Staff route them manually and requesters cannot see progress.'))
    pid=p['id']
    sid=db.add_source(c,pid,'Fictional discovery interview','note','Requesters submit a request and view its status. Operations managers assign an approver and may reassign a request when someone is unavailable. Only operations managers can reassign. A submitted request must appear in the assigned approver queue. The status page must load within 2 seconds for 95% of requests with 50 concurrent users. This is a fictional training system; no external regulations apply to this demonstration. There is no email integration in version 1.')
    eid=c.execute('SELECT id FROM evidence WHERE source_id=?',(sid,)).fetchone()['id']
    u=p['urs'];u.update(purpose_and_scope='Provide a single place to submit, route, and track operations requests. Version 1 includes manual assignment and reassignment by operations managers. Email integration is excluded.',basic_business_process_description='A requester submits a request. An operations manager assigns an approver. The approver reviews the request and records a decision. The requester views progress and the outcome.',process_steps=['Submit request','Assign approver','Review request','Record decision','View outcome'],standards_not_applicable_reason='Fictional training project; the demonstration has no external regulatory applicability.')
    u['user_requirements']=[{'id':'','description':desc,'category':'','measurable_criteria':'','acceptance_criteria':criteria,'evidence_ids':[eid],'assumption':False} for desc,criteria in [
    ('The system shall display each submitted request in its assigned approver’s queue.','Submit a request and verify it is visible in the designated approver’s queue.'),
    ('The system shall allow only an operations manager to reassign a request.','An operations manager can reassign; a requester cannot.'),
    ('The system shall allow a requester to view the status of their submitted requests.','The requester sees the recorded status after each process transition.')]]
    u['non_functional_requirements']=[{'id':'','description':'The request status page shall meet the agreed response-time target.','category':'Performance','measurable_criteria':'At least 95% of page loads complete within 2 seconds under 50 concurrent users.','acceptance_criteria':'Measure page-load duration during a controlled load test.','evidence_ids':[eid],'assumption':False}]
    u['definitions']=[{'term':'Requester','acronym':'','definition':'A person submitting an operations request.'}]
    u['references']=[{'document_number':'DEMO-INTERVIEW-001','title':'Fictional discovery interview','source_id':sid}]
    return db.save_revision(c,pid,p['revision'],u,'Loaded fictional demonstration data')
