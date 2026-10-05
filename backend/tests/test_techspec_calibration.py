"""Technical specification fan-in, tested on a regulated scenario: calibration management.

Fictional system: manufacturing test equipment must be calibrated on schedule. Failed calibrations need
a quality engineer's signed impact assessment, equipment comes from the ERP, records are kept 10 years.
That gives each analyst real work: the functional analyst models the core records and screens, the
integration analyst the ERP sync, the security and compliance analyst e-signatures and the audit trail,
and the quality and operations analyst retention and the due-list performance target.

What this exercises, with no Azure and no database:
  1. Canned analyst outputs validate against TechnicalAnalysis (the schema the model must return).
  2. Each analyst passes every registered 'analysis' verifier (Simran's and the new ones) with no
     blocking failure, so the repair loop would not fire.
  3. The real merge_requirements returns a ref for every TR, duplicates included.
  4. merge_structures builds one model with every analyst's contribution and only real TR IDs.
  5. A planted disagreement (ImpactAssessment.decision: enum vs string) is reported, not hidden.
  6. The merged draft passes the 'techspec' verifiers and validates as a StageDraft.
  7. A refinement where only the security analyst re-runs keeps everyone else's model.
  8. Bad analyst output (an HTTP route, an invented ref) produces blocking failures, so it would be repaired.
"""
import copy
import pytest
# Match how your other backend tests import the package; one of these two layouts should work.
try:
    from backend.workspace import techspec_structures as ts, verifiers
    from backend.workspace.models import TechnicalAnalysis, StageDraft, CONCERNS
    from backend.workspace.orchestrator import merge_requirements
except ImportError:
    from workspace import techspec_structures as ts, verifiers
    from workspace.models import TechnicalAnalysis, StageDraft, CONCERNS
    from workspace.orchestrator import merge_requirements

URS={
 'system_name':'Calibration Management System',
 'user_requirements':[
  {'id':'UR-001','description':'A metrology technician can record a calibration result for an equipment asset, including as-found and as-left readings and a pass or fail result.'},
  {'id':'UR-002','description':'When a calibration fails, a quality engineer must approve or reject the impact assessment with an electronic signature.'},
  {'id':'UR-003','description':'Users can see which equipment is due for calibration within the next 30 days.'},
  {'id':'UR-004','description':'Equipment master data comes from the ERP system.'},
 ],
 'non_functional_requirements':[
  {'id':'NFR-001','category':'Data retention','description':'Calibration records are retained for at least 10 years.','measurable_criteria':'10 years'},
  {'id':'NFR-002','category':'Performance','description':'The due list loads quickly for the whole site.','measurable_criteria':'Within 3 seconds for up to 5,000 assets'},
 ],
}
URS_IDS={r['id'] for r in URS['user_requirements']+URS['non_functional_requirements']}
ROLE_CONCERNS={'functional':['users_roles','process','data'],'integration':['integration'],'security_compliance':['security','audit_compliance'],'quality_operations':['performance','reliability','operations','usability']}

def tr(ref,title,statement,concern,parents,criteria,rationale='',method='test'):
    return {'ref':ref,'title':title,'statement':statement,'concern':concern,'parent_ids':parents,'acceptance_criteria':criteria,'rationale':rationale,'verification_method':method}

def field(name,type='string',**kw):return {'name':name,'type':type,**kw}

FUNCTIONAL={
 'summary':'Equipment, calibration records and impact assessments, the operations technicians and quality engineers perform, and their screens.',
 'technical_requirements':[
  tr('record_calibration','Record calibration','When a metrology technician submits a calibration, the system shall store the as-found readings, as-left readings, result and calibration date against the equipment asset.','process',['UR-001'],'Given an active asset, when a technician submits readings and a result, then a calibration record linked to that asset exists with those values.'),
  tr('store_calibration_data','Calibration data','The system shall store each equipment asset with a unique asset number and a calibration interval in days.','data',['UR-001','UR-003'],'Given two assets with the same asset number, when the second is saved, then the system rejects it.'),
  tr('open_impact_assessment','Impact assessment on failure','When a calibration result is fail, the system shall create an impact assessment for that calibration record.','process',['UR-002'],'Given a submitted calibration with result fail, then exactly one impact assessment exists for it with status open.'),
  tr('review_impact_assessment','Review impact assessment','When a quality engineer records a decision on an open impact assessment, the system shall store the decision and close the assessment.','process',['UR-002'],'Given an open assessment, when a quality engineer approves it, then its decision is approved and its status is closed.'),
  tr('due_list','Calibration due list','The system shall list every active equipment asset whose next calibration due date falls within the next 30 days.','process',['UR-003'],'Given assets due in 10, 30 and 31 days, when the due list is opened, then it shows the first two only.'),
  tr('retain_calibration_records','Retain calibration records','The system shall retain each calibration record and its impact assessment for 10 years after the calibration date.','data',['NFR-001'],'Given a record 9 years old, when deletion is attempted, then the system refuses it.',method='inspection'),
 ],
 'data_model':[
  {'name':'Equipment','description':'A piece of manufacturing test equipment that needs periodic calibration.','technical_requirement_ids':['store_calibration_data'],'fields':[
    field('asset_number',required=True,unique=True,technical_requirement_ids=['store_calibration_data']),
    field('description','text'),
    field('location'),
    field('calibration_interval_days','integer',required=True,technical_requirement_ids=['store_calibration_data']),
    field('next_due_date','date',technical_requirement_ids=['due_list']),
    field('status','enum',enum_values=['active','out_of_service','retired'],required=True)]},
  {'name':'CalibrationRecord','description':'One calibration of one asset.','technical_requirement_ids':['record_calibration','retain_calibration_records'],'fields':[
    field('equipment','reference',references='Equipment',required=True),
    field('performed_on','date',required=True),
    field('performed_by',required=True),
    field('as_found_readings','text',required=True),
    field('as_left_readings','text',required=True),
    field('result','enum',enum_values=['pass','fail'],required=True),
    field('certificate','file')]},
  {'name':'ImpactAssessment','description':'Quality review of a failed calibration.','technical_requirement_ids':['open_impact_assessment','review_impact_assessment'],'fields':[
    field('calibration_record','reference',references='CalibrationRecord',required=True),
    field('assessment','text'),
    field('decision','enum',enum_values=['approved','rejected']),
    field('status','enum',enum_values=['open','closed'],required=True)]},
 ],
 'relationships':[
  {'from_entity':'Equipment','to_entity':'CalibrationRecord','cardinality':'one_to_many','required':True,'technical_requirement_ids':['record_calibration']},
  {'from_entity':'CalibrationRecord','to_entity':'ImpactAssessment','cardinality':'one_to_one','technical_requirement_ids':['open_impact_assessment']},
 ],
 'operations':[
  {'name':'record_calibration','kind':'command','actor':'Metrology Technician','entities':['Equipment','CalibrationRecord','ImpactAssessment'],
   'inputs':[field('equipment','reference',entity='Equipment'),field('performed_on','date'),field('as_found_readings','text'),field('as_left_readings','text'),field('result','enum'),field('certificate','file',required=False)],
   'outputs':[field('calibration_record','reference',entity='CalibrationRecord')],
   'errors':[{'condition':'The asset is retired','response':'Rejected; retired equipment cannot be calibrated'},{'condition':'As-left readings missing','response':'Rejected with the missing field named'}],
   'technical_requirement_ids':['record_calibration','open_impact_assessment']},
  {'name':'list_equipment_due','kind':'query','actor':'Metrology Technician','entities':['Equipment'],
   'inputs':[field('window_days','integer')],'outputs':[field('equipment','reference',entity='Equipment',many=True)],
   'technical_requirement_ids':['due_list']},
  {'name':'review_impact_assessment','kind':'command','actor':'Quality Engineer','entities':['ImpactAssessment'],
   'inputs':[field('impact_assessment','reference',entity='ImpactAssessment'),field('decision','enum'),field('assessment','text')],
   'outputs':[field('impact_assessment','reference',entity='ImpactAssessment')],
   'errors':[{'condition':'The assessment is already closed','response':'Rejected; a closed assessment cannot be changed'}],
   'technical_requirement_ids':['review_impact_assessment']},
 ],
 'screens':[
  {'name':'Calibration due list','purpose':'See what needs calibrating soon','actor':'Metrology Technician','shows':['Equipment.asset_number','Equipment.location','Equipment.next_due_date'],
   'actions':[{'label':'Record calibration','operation':'record_calibration'}],'technical_requirement_ids':['due_list']},
  {'name':'Record calibration','purpose':'Enter readings and result for one asset','actor':'Metrology Technician','shows':['Equipment.asset_number','CalibrationRecord'],
   'actions':[{'label':'Submit','operation':'record_calibration'}],'technical_requirement_ids':['record_calibration']},
  {'name':'Impact assessment review','purpose':'Approve or reject a failed calibration','actor':'Quality Engineer','shows':['CalibrationRecord.result','ImpactAssessment'],
   'actions':[{'label':'Approve','operation':'review_impact_assessment'},{'label':'Reject','operation':'review_impact_assessment'}],'technical_requirement_ids':['review_impact_assessment']},
 ],
}

INTEGRATION={
 'summary':'Equipment master data is synchronised from the ERP; the system keeps working on the last sync when the ERP is down.',
 'technical_requirements':[
  tr('import_equipment','Import equipment from ERP','When the ERP publishes a new or changed equipment asset, the system shall create or update the matching Equipment record by ERP asset ID.','integration',['UR-004'],'Given an asset changed in the ERP, when the sync runs, then the Equipment record shows the new values and the sync time.'),
  tr('erp_unavailable','ERP unavailable','If the ERP is unavailable, then the system shall keep the last synchronised equipment data and show the time of the last successful sync.','integration',['UR-004'],'Given the ERP is unreachable, when a user opens the due list, then it loads from stored data and shows the last sync time.'),
 ],
 'data_model':[
  {'name':'Equipment','concern':'integration','technical_requirement_ids':['import_equipment'],'fields':[
    field('erp_asset_id',unique=True,required=True,concern='integration',technical_requirement_ids=['import_equipment']),
    field('last_synced_at','datetime',concern='integration',technical_requirement_ids=['erp_unavailable'])]},
 ],
 'operations':[
  {'name':'sync_equipment_from_erp','kind':'command','actor':'ERP system','concern':'integration','entities':['Equipment'],
   'inputs':[field('erp_asset_id'),field('description','text'),field('location')],
   'outputs':[field('equipment','reference',entity='Equipment')],
   'errors':[{'condition':'Unknown location code','response':'Asset stored with the code as given and flagged for review'}],
   'technical_requirement_ids':['import_equipment','erp_unavailable']},
 ],
}

SECURITY={
 'summary':'Electronic signatures on impact assessments, role-based approval and an append-only audit trail.',
 'technical_requirements':[
  tr('esign_impact','Electronic signature on decision','When a quality engineer approves or rejects an impact assessment, the system shall record the signer, the date and time, and the meaning of the signature with the decision.','audit_compliance',['UR-002'],'Given an approval, then the assessment shows the signer name, timestamp and the meaning approved.'),
  tr('approve_role','Approval restricted to quality engineers','If a user without the quality engineer role attempts to decide an impact assessment, then the system shall reject the attempt.','security',['UR-002'],'Given a technician, when they submit a decision, then the system rejects it and the assessment stays open.'),
  tr('audit_trail','Audit trail of record changes','When a calibration record or impact assessment is created or changed, the system shall append an audit entry with the actor, timestamp, previous value and new value.','audit_compliance',[],'Given a record edit, then one audit entry exists with both values and the earlier entries are unchanged.',
     rationale='Calibration records and approvals are electronic records; 21 CFR 11.10(e) requires an audit trail that does not obscure earlier values.'),
 ],
 'data_model':[
  {'name':'ImpactAssessment','concern':'audit_compliance','technical_requirement_ids':['esign_impact'],'fields':[
    field('signed_by',concern='audit_compliance',technical_requirement_ids=['esign_impact']),
    field('signed_at','datetime',concern='audit_compliance',technical_requirement_ids=['esign_impact']),
    field('signature_meaning','enum',enum_values=['approved','rejected'],concern='audit_compliance',technical_requirement_ids=['esign_impact']),
    # Planted disagreement: the functional analyst made decision an enum.
    field('decision','string',concern='audit_compliance')]},
  {'name':'AuditEntry','description':'One append-only change record.','concern':'audit_compliance','technical_requirement_ids':['audit_trail'],'fields':[
    field('record_type','enum',enum_values=['CalibrationRecord','ImpactAssessment'],required=True,concern='audit_compliance'),
    field('record_id',required=True,concern='audit_compliance'),
    field('action','enum',enum_values=['created','changed'],required=True,concern='audit_compliance'),
    field('actor',required=True,concern='audit_compliance'),
    field('occurred_at','datetime',required=True,concern='audit_compliance'),
    field('previous_value','text',concern='audit_compliance'),
    field('new_value','text',concern='audit_compliance')]},
 ],
 'operations':[
  {'name':'list_audit_trail','kind':'query','actor':'Quality Engineer','concern':'audit_compliance','entities':['AuditEntry'],
   'inputs':[field('record_id')],'outputs':[field('entries','reference',entity='AuditEntry',many=True)],'technical_requirement_ids':['audit_trail']},
 ],
}

QUALITY={
 'summary':'Due-list response time and archiving for the 10-year retention period.',
 'technical_requirements':[
  tr('due_list_performance','Due list response time','While up to 5,000 equipment assets are stored, the system shall return the due list within 3 seconds.','performance',['NFR-002'],'Given 5,000 assets, when the due list is requested 20 times, then every response arrives within 3 seconds.',method='analysis'),
  tr('archive_records','Archive retained records','When a calibration record is older than 2 years, the system shall move it to archive storage while keeping it retrievable until its retention period ends.','reliability',['NFR-001'],'Given a 3-year-old record, then it is marked archived and still opens from the asset history.'),
 ],
 'data_model':[
  {'name':'CalibrationRecord','concern':'reliability','technical_requirement_ids':['archive_records'],'fields':[
    field('archived_at','datetime',concern='reliability',technical_requirement_ids=['archive_records'])]},
 ],
}

def analyst(role,body):
    """What _analyst stores: the model output validated and dumped through TechnicalAnalysis."""
    return {'role':role,'analysis':TechnicalAnalysis.model_validate(body).model_dump()}

def analyses():
    return [analyst('functional',FUNCTIONAL),analyst('integration',INTEGRATION),analyst('security_compliance',SECURITY),analyst('quality_operations',QUALITY)]

def issue_ids(items,start=1):
    """Same numbering issue_tr_ids gives a first specification: new items in list order."""
    for n,item in enumerate(items,start):item['id']=f'TR-{n:03d}'
    return items

def build(runs=None,previous=None,rerun=(),full=True,start=1,carried=()):
    """Run the fan-in like _integrate_techspec: merge TRs, issue IDs, merge the model, verify."""
    runs=runs or analyses()
    merged,dropped,refs=merge_requirements(runs,URS_IDS)
    order={c:i for i,c in enumerate(CONCERNS)}
    items=sorted(list(carried)+issue_ids(merged,start),key=lambda i:(order.get(i['concern'],99),int(i['id'][3:])))
    model,notes=ts.merge_structures(runs,refs,{i['id'] for i in items},previous=previous,rerun_concerns=rerun,full=full)
    draft={'title':'Technical Requirements Specification','summary':'','items':items,**model}
    return draft,notes,refs,dropped

def entity(draft,name):return next(e for e in draft['data_model'] if e['name']==name)
def field_names(e):return [f['name'] for f in e['fields']]

# 1-2 ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('role,body',[('functional',FUNCTIONAL),('integration',INTEGRATION),('security_compliance',SECURITY),('quality_operations',QUALITY)])
def test_each_analyst_output_is_valid_and_passes_its_checks(role,body):
    a=TechnicalAnalysis.model_validate(body).model_dump()
    found=verifiers.run('analysis',analysis=a,urs=URS,role_concerns=ROLE_CONCERNS[role],previous_ids=[])
    assert verifiers.blocking(found)==[],[v['message'] for v in verifiers.blocking(found)]

# 3 -------------------------------------------------------------------------------------------------
def test_every_tr_ref_maps_to_a_merged_item():
    runs=analyses();_,_,refs,dropped=build(runs)
    expected={(r['role'],t['ref']) for r in runs for t in r['analysis']['technical_requirements']}
    assert set(refs)==expected and dropped==[]

# 4 -------------------------------------------------------------------------------------------------
def test_merged_model_combines_all_four_analysts():
    draft,_,_,_=build()
    assert [e['name'] for e in draft['data_model']]==['Equipment','CalibrationRecord','ImpactAssessment','AuditEntry']
    assert {'erp_asset_id','last_synced_at'}<=set(field_names(entity(draft,'Equipment')))      # integration
    assert {'signed_by','signed_at','signature_meaning'}<=set(field_names(entity(draft,'ImpactAssessment')))  # security
    assert 'archived_at' in field_names(entity(draft,'CalibrationRecord'))                     # quality & operations
    assert [o['name'] for o in draft['operations']]==['record_calibration','list_equipment_due','review_impact_assessment','sync_equipment_from_erp','list_audit_trail']

def test_model_cites_only_issued_tr_ids():
    draft,notes,_,_=build();issued={i['id'] for i in draft['items']}
    cited=set()
    for e in draft['data_model']:
        cited|=set(e['technical_requirement_ids'])
        for f in e['fields']:cited|=set(f['technical_requirement_ids'])
    for k in ('relationships','operations','screens'):
        for x in draft[k]:cited|=set(x['technical_requirement_ids'])
    assert cited and cited<=issued
    assert not [n for n in notes if n['verifier']=='structures.unresolved_ref']

def test_e_signature_requirement_traces_from_ur_002_to_its_fields():
    draft,_,_,_=build()
    esign=next(i for i in draft['items'] if i['title']=='Electronic signature on decision')
    assert esign['requirement_ids']==['UR-002']
    signed_by=next(f for f in entity(draft,'ImpactAssessment')['fields'] if f['name']=='signed_by')
    assert signed_by['technical_requirement_ids']==[esign['id']]

def test_derived_audit_requirement_keeps_its_rationale():
    draft,_,_,_=build()
    audit=next(i for i in draft['items'] if i['title']=='Audit trail of record changes')
    assert audit['derived'] and '11.10(e)' in audit['rationale']
    assert entity(draft,'AuditEntry')['technical_requirement_ids']==[audit['id']]

# 5 -------------------------------------------------------------------------------------------------
def test_planted_type_disagreement_is_reported_and_first_version_kept():
    draft,notes,_,_=build()
    decision=next(f for f in entity(draft,'ImpactAssessment')['fields'] if f['name']=='decision')
    assert decision['type']=='enum' and decision['enum_values']==['approved','rejected']
    conflicts=[n for n in notes if n['verifier']=='structures.field_conflict']
    assert [n['target'] for n in conflicts]==['ImpactAssessment.decision'] and not conflicts[0]['blocking']

# 6 -------------------------------------------------------------------------------------------------
def test_merged_draft_passes_techspec_checks_and_validates():
    draft,_,_,_=build()
    found=verifiers.run('techspec',draft=draft,urs=URS)
    fails=[v for v in found if v['status']=='fail']
    assert fails==[],[v['message'] for v in fails]
    assert not [v for v in found if v['verifier']=='structures.ur_unserved']
    StageDraft.model_validate(draft)

# 7 -------------------------------------------------------------------------------------------------
def test_refinement_of_security_keeps_everyone_elses_model():
    first,_,_,_=build()
    security=copy.deepcopy(SECURITY)
    # The user decided the signature meaning should also allow "reviewed"; only this analyst re-runs.
    security['data_model'][0]['fields'][2]['enum_values']=['approved','rejected','reviewed']
    security['data_model'][0]['fields'].pop()  # and the disagreeing decision field is gone
    carried=[i for i in first['items'] if i['concern'] not in ('security','audit_compliance')]
    second,notes,_,_=build(runs=[analyst('security_compliance',security)],previous=first,rerun={'security','audit_compliance'},full=False,
                           start=max(int(i['id'][3:]) for i in first['items'])+1,carried=carried)
    assert {'erp_asset_id','last_synced_at'}<=set(field_names(entity(second,'Equipment')))
    assert 'archived_at' in field_names(entity(second,'CalibrationRecord'))
    meaning=next(f for f in entity(second,'ImpactAssessment')['fields'] if f['name']=='signature_meaning')
    assert meaning['enum_values']==['approved','rejected','reviewed']
    assert not [n for n in notes if n['verifier']=='structures.field_conflict']
    # Carried operations keep their original TR IDs.
    assert next(o for o in second['operations'] if o['name']=='record_calibration')['technical_requirement_ids']==next(o for o in first['operations'] if o['name']=='record_calibration')['technical_requirement_ids']

# 8 -------------------------------------------------------------------------------------------------
def test_route_names_and_invented_refs_trigger_a_repair():
    bad=copy.deepcopy(FUNCTIONAL)
    bad['operations'][1]['name']='GET /equipment/due'
    bad['screens'][0]['technical_requirement_ids']=['due_soon_list']   # not one of this analyst's refs
    a=TechnicalAnalysis.model_validate(bad).model_dump()
    blocking={v['verifier'] for v in verifiers.blocking(verifiers.run('analysis',analysis=a,urs=URS,role_concerns=ROLE_CONCERNS['functional'],previous_ids=[]))}
    assert blocking=={'structures.technology','structures.refs'}

def test_dangling_names_surface_on_the_spec():
    draft,_,_,_=build()
    entity(draft,'Equipment')  # sanity
    draft['screens'][0]['shows'].append('Equipment.serial_number')
    draft['screens'][2]['actions'].append({'label':'Escalate','operation':'escalate_to_capa'})
    found={v['verifier'] for v in verifiers.run('techspec',draft=draft,urs=URS)}
    assert {'structures.unknown_field','structures.unknown_operation'}<=found

def test_restated_requirement_links_to_the_surviving_twin():
    """Two analysts state the same requirement; merge keeps one TR, and both analysts' links point at it.
    Fails if the old `continue` is still in merge_requirements after the step 3 edit."""
    integration=copy.deepcopy(INTEGRATION)
    restated=copy.deepcopy(FUNCTIONAL['technical_requirements'][4]);restated['ref']='erp_due_list';restated['concern']='integration'
    integration['technical_requirements'].append(restated)
    integration['operations'][0]['technical_requirement_ids'].append('erp_due_list')
    runs=[analyst('functional',FUNCTIONAL),analyst('integration',integration),analyst('security_compliance',SECURITY),analyst('quality_operations',QUALITY)]
    draft,notes,refs,_=build(runs)
    due=[i for i in draft['items'] if i['title']=='Calibration due list']
    assert len(due)==1
    sync=next(o for o in draft['operations'] if o['name']=='sync_equipment_from_erp')
    assert due[0]['id'] in sync['technical_requirement_ids']
    assert not [n for n in notes if n['verifier']=='structures.unresolved_ref']