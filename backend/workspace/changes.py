import copy, json
from . import db
from .models import URS, Requirement

TEXT_FIELDS={
    'purpose_and_scope':'Purpose and scope',
    'basic_business_process_description':'Business process description',
    'standards_not_applicable_reason':'Standards not-applicable rationale',
}
LIST_FIELDS={
    'process_steps':'Business process steps',
    'standards':'Applicable regulations and standards',
    'definitions':'Definitions',
    'references':'References',
    'attachments':'Attachments',
}
REQUIREMENT_SECTIONS={'user_requirements':'User requirement','non_functional_requirements':'Non-functional requirement'}
REQUIREMENT_FIELDS=['description','category','measurable_criteria','acceptance_criteria','evidence_ids','assumption']

def semantic_changes(before,after):
    result=[]
    def add(kind,path,label,old=None,new=None):
        result.append({'id':db.uid(),'kind':kind,'path':path,'label':label,'before':old,'after':new,'status':'pending'})
    for field,label in {**TEXT_FIELDS,**LIST_FIELDS}.items():
        if before.get(field)!=after.get(field):add('modified',[field],label,before.get(field),after.get(field))
    for section,item_label in REQUIREMENT_SECTIONS.items():
        old_items={item['id']:item for item in before.get(section,[]) if item.get('id')}
        new_items={item['id']:item for item in after.get(section,[]) if item.get('id')}
        for requirement_id,item in old_items.items():
            if requirement_id not in new_items:add('removed',[section,requirement_id],f'{item_label} {requirement_id}',item,None)
        for item in after.get(section,[]):
            requirement_id=item.get('id','')
            if not requirement_id or requirement_id not in old_items:
                add('added',[section,'@new'],f'New {item_label.lower()}',None,item)
                continue
            old=old_items[requirement_id]
            for field in REQUIREMENT_FIELDS:
                if old.get(field)!=item.get(field):
                    add('modified',[section,requirement_id,field],f'{requirement_id} · {field.replace("_"," ")}',old.get(field),item.get(field))
    return result

def apply_reviewed_changes(base,changes):
    value=copy.deepcopy(base)
    for change in changes:
        if change.get('status')!='accepted':continue
        path=change['path']
        if len(path)==1:
            value[path[0]]=copy.deepcopy(change['after']);continue
        section,requirement_id=path[:2]
        if section not in REQUIREMENT_SECTIONS:raise ValueError('Unsupported proposal change path.')
        if requirement_id=='@new':
            item=copy.deepcopy(change['after']);item['id']='';value[section].append(item);continue
        index=next((i for i,item in enumerate(value[section]) if item['id']==requirement_id),None)
        if index is None:raise ValueError(f'{requirement_id} is no longer present in this revision.')
        if change['kind']=='removed':value[section].pop(index)
        elif len(path)==3:value[section][index][path[2]]=copy.deepcopy(change['after'])
        else:raise ValueError('Unsupported requirement change path.')
    return URS.model_validate(value).model_dump()

def apply_model_patches(base,patches):
    value=copy.deepcopy(base)
    for patch in patches:
        parts=[part for part in patch['path'].split('/') if part]
        if not parts:raise ValueError('AI returned an empty edit path.')
        parsed=None
        if patch['op']!='remove':
            try:parsed=json.loads(patch['value_json'])
            except json.JSONDecodeError as exc:raise ValueError('AI returned invalid JSON for a targeted edit.') from exc
        field=parts[0]
        if field in TEXT_FIELDS:
            if len(parts)!=1 or patch['op']!='replace' or not isinstance(parsed,str):raise ValueError('Invalid text-section edit.')
            value[field]=parsed;continue
        if field in LIST_FIELDS:
            if len(parts)==1 and patch['op']=='replace' and isinstance(parsed,list):value[field]=parsed;continue
            if len(parts)==2 and parts[1]=='-' and patch['op']=='add':value[field].append(parsed);continue
            raise ValueError('Invalid list-section edit.')
        if field not in REQUIREMENT_SECTIONS or len(parts)<2:raise ValueError('AI attempted to edit a protected or unknown URS field.')
        requirement_id=parts[1]
        if requirement_id=='-':
            if patch['op']!='add' or len(parts)!=2 or not isinstance(parsed,dict):raise ValueError('Invalid requirement addition.')
            item=Requirement.model_validate(parsed).model_dump();item['id']='';value[field].append(item);continue
        index=next((i for i,item in enumerate(value[field]) if item['id']==requirement_id),None)
        if index is None:raise ValueError(f'AI referenced unknown requirement {requirement_id}.')
        if len(parts)==2 and patch['op']=='remove':value[field].pop(index);continue
        if len(parts)==2 and patch['op']=='replace' and isinstance(parsed,dict):
            item=Requirement.model_validate(parsed).model_dump();item['id']=requirement_id;value[field][index]=item;continue
        if len(parts)==3 and parts[2] in REQUIREMENT_FIELDS and patch['op']=='replace':
            value[field][index][parts[2]]=parsed;continue
        raise ValueError('Invalid targeted requirement edit.')
    return URS.model_validate(value).model_dump()
