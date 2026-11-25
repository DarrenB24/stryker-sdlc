from typing import Literal, Any
from pydantic import AliasChoices, BaseModel, Field, ConfigDict

class Model(BaseModel):
    model_config = ConfigDict(extra='forbid')

class ProjectInput(Model):
    system_name: str = Field(min_length=1, max_length=200)
    system_version: str = '1.0'
    work_id: str = ''
    author: str = ''
    description: str = ''

class Requirement(Model):
    id: str = ''
    description: str = ''
    category: str = ''
    measurable_criteria: str = ''
    acceptance_criteria: str = ''
    evidence_ids: list[str] = Field(default_factory=list)
    assumption: bool = False
    # An as-is requirement of an imported codebase (codebase.add_requirements): behaviour the code already has.
    baseline: bool = False
    # The uploaded document's own number when it had to be renumbered around baseline requirements.
    document_id: str = ''

class Standard(Model):
    title: str = ''
    applicability: str = ''
    confirmed: bool = False
    evidence_ids: list[str] = Field(default_factory=list)

class Definition(Model):
    term: str = ''
    acronym: str = ''
    definition: str = ''

class Reference(Model):
    # Accept the legacy/model shorthand while always serializing the canonical field.
    document_number: str = Field(default='',validation_alias=AliasChoices('document_number','document_id'))
    title: str = ''
    source_id: str = ''

class Approver(Model):
    role: Literal['Business Analyst','Business Process Owner','Quality Reviewer'] = 'Business Process Owner'
    name: str = ''
    job_title: str = ''

class History(Model):
    version: str
    date: str
    rationale: str
    author: str

class Attachment(Model):
    source_id: str = ''
    title: str = ''

class URS(Model):
    schema_version: str = '1.0'
    template_revision: str = 'AA'
    document_version: str = '1.0'
    system_name: str = ''
    system_version: str = '1.0'
    work_id: str = ''
    author: str = ''
    purpose_and_scope: str = ''
    basic_business_process_description: str = ''
    process_steps: list[str] = Field(default_factory=list)
    standards: list[Standard] = Field(default_factory=list)
    standards_not_applicable_reason: str = ''
    user_requirements: list[Requirement] = Field(default_factory=list)
    non_functional_requirements: list[Requirement] = Field(default_factory=list)
    definitions: list[Definition] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)
    attachments: list[Attachment] = Field(default_factory=list)
    approvals: list[Approver] = Field(default_factory=lambda:[Approver(role='Business Analyst'),Approver(),Approver(),Approver(),Approver(role='Quality Reviewer')])
    version_history: list[History] = Field(default_factory=list)


class EditURS(Model):
    base_revision: int
    urs: URS
    rationale: str = 'Manual edit'
    approve: bool = False

class NoteInput(Model):
    title: str = Field(min_length=1)
    text: str = Field(min_length=1)

class QuestionOption(Model):
    label: str
    description: str = ''

class Question(Model):
    id: str = ''
    topic: str
    question: str
    rationale: str = ''
    # Multiple choice when the gap has a sensible closed set of answers (e.g. a retention period, a
    # timeout); left empty for genuinely open questions (e.g. "what problem should this solve?"), which
    # stay free-text only. A free-text answer is always accepted either way - options are a shortcut,
    # never a restriction (see QUESTION_RULES in ai.py and result_questions() in worker.py).
    options: list[QuestionOption] = Field(default_factory=list)
    recommended: str = ''
    impact: Literal['low','medium','high'] = 'medium'

class AnswerInput(Model):
    question_id: str
    status: Literal['answered','deferred','not_applicable'] = 'answered'
    answer: str = ''
    # False while more questions in the same popup batch remain; the last answer then redrafts once
    # with every batched question id in include_question_ids.
    redraft: bool = True
    include_question_ids: list[str] = Field(default_factory=list)

class AnswerRedraftInput(Model):
    question_ids: list[str] = Field(min_length=1)

class Finding(Model):
    id: str = ''
    severity: Literal['error','warning'] = 'warning'
    target: str
    message: str
    evidence_ids: list[str] = Field(default_factory=list)

class FindingView(Finding):
    # fixable_by 'user' marks findings the AI is told never to resolve (confirmations, document numbers, metadata).
    fixable_by: Literal['ai','user'] = 'ai'
    key: str = ''
    waived: bool = False
    waiver_reason: str = ''
    waived_at: str = ''
    waived_revision: int = 0

class WaiveInput(Model):
    reason: str = Field('', max_length=2000)

class Analysis(Model):
    findings: list[Finding] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)

class EvidenceFact(Model):
    evidence_id: str
    quote: str
    interpretation: str

class Extraction(Model):
    facts: list[EvidenceFact] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)

class DraftResult(Model):
    urs: URS
    explanation: str
    findings: list[Finding] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)

class ChatAnswer(Model):
    answer: str
    citations: list[str] = Field(default_factory=list)

class ChatContext(Model):
    page: str = ''
    section: str = ''
    requirement_id: str = ''

class PatchOperation(Model):
    op: Literal['add','replace','remove']
    path: str
    value_json: str = ''
    reason: str = ''
    evidence_ids: list[str] = Field(default_factory=list)

class TargetedEditResult(Model):
    answer: str
    patches: list[PatchOperation] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)

class ChatInput(Model):
    message: str = Field(min_length=1, max_length=8000)
    target: Literal['ask','urs','techspec','design','backlog','code','qa','documentation','handoff'] = 'ask'
    context: ChatContext = Field(default_factory=ChatContext)

class SourceInclusion(Model):
    included: bool

# The technical specification is the first downstream stage: it derives technical requirements (TR-###)
# from the frozen URS so later stages build on explicit technical steps instead of guessing them.
STAGES = ['techspec','design','backlog','code','qa','documentation','handoff']
# Decision ontology vocabulary (see ontology.py). Tuples keep one source for the enums used in schemas.
CONCERNS = ('scope','users_roles','process','data','integration','security','audit_compliance','performance','reliability','operations','usability','architecture','verification','delivery')
VERIFICATION_METHODS = ('test','inspection','analysis','demonstration')
DECISION_KINDS = ('existence','ban','property','executive')
DECISION_STATUSES = ('idea','tentative','decided','approved','challenged','rejected','superseded','obsolesced')
RELATION_TYPES = ('constrains','forbids','enables','subsumes','conflicts_with','overrides','supersedes','comprises','alternative_to','related_to','traces_to','does_not_comply_with')

# Technology-neutral on purpose: the design stage owns tables, endpoints, frameworks and products,
# and turns this model into them. These types are what the model may say about a value.
FIELD_TYPES = ('string','text','integer','decimal','boolean','date','datetime','duration','enum','reference','file')
CARDINALITIES = ('one_to_one','one_to_many','many_to_many')
OPERATION_KINDS = ('query','command','event')

class EntityField(Model):
    name: str
    type: Literal[FIELD_TYPES] = 'string'
    required: bool = False
    unique: bool = False
    description: str = ''
    enum_values: list[str] = Field(default_factory=list)
    references: str = ''  # entity name when type is 'reference'
    concern: Literal[CONCERNS] = 'data'
    # In an analyst's output: its own TR refs or existing TR-### IDs. After the merge: TR IDs.
    technical_requirement_ids: list[str] = Field(default_factory=list)

class Entity(Model):
    name: str
    description: str = ''
    fields: list[EntityField] = Field(default_factory=list)
    concern: Literal[CONCERNS] = 'data'
    technical_requirement_ids: list[str] = Field(default_factory=list)

class Relationship(Model):
    # one_to_many: one from_entity record relates to many to_entity records.
    from_entity: str
    to_entity: str
    cardinality: Literal[CARDINALITIES]
    required: bool = False
    description: str = ''
    concern: Literal[CONCERNS] = 'data'
    technical_requirement_ids: list[str] = Field(default_factory=list)

class OperationParam(Model):
    name: str
    type: Literal[FIELD_TYPES] = 'string'
    entity: str = ''
    required: bool = True
    many: bool = False
    description: str = ''

class OperationError(Model):
    condition: str
    response: str

class Operation(Model):
    name: str
    kind: Literal[OPERATION_KINDS] = 'query'
    actor: str = ''  # a users_roles role, or the external system for integration operations
    description: str = ''
    inputs: list[OperationParam] = Field(default_factory=list)
    outputs: list[OperationParam] = Field(default_factory=list)
    errors: list[OperationError] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)
    concern: Literal[CONCERNS] = 'process'
    technical_requirement_ids: list[str] = Field(default_factory=list)

class ScreenAction(Model):
    label: str
    operation: str = ''

class AnalystScreen(Model):
    """A screen as the technical-spec analysts propose it."""
    name: str
    purpose: str = ''
    actor: str = ''
    shows: list[str] = Field(default_factory=list)  # Entity or Entity.field
    actions: list[ScreenAction] = Field(default_factory=list)
    concern: Literal[CONCERNS] = 'process'
    technical_requirement_ids: list[str] = Field(default_factory=list)

class SpecScreen(Model):
    """A page of the app as the functional spec lays it out: the UI perspective the build follows. Layout, navigation
    and states are lines of text rather than nested objects to keep the functional spec's schema within Azure's strict
    structured-output limit of 100 properties."""
    id: str = ''  # the page's route: the built app shows it at #/<id>
    name: str
    purpose: str = ''
    actor: str = ''
    # Regions top to bottom, one per line: "Form: New task — Title (required, up to 200 characters), Due date (optional) [Add task]"
    layout: list[str] = Field(default_factory=list)
    actions: list[ScreenAction] = Field(default_factory=list)
    navigation: list[str] = Field(default_factory=list)  # "Select a row → Event detail"
    states: list[str] = Field(default_factory=list)  # "Empty: …", "Loading: …", "Error: …", "After saving: …"
    serves: list[str] = Field(default_factory=list)  # the FR ids the screen delivers

class Screen(AnalystScreen):
    """A stored screen: what either writer produced."""
    id: str = ''
    layout: list[str] = Field(default_factory=list)
    navigation: list[str] = Field(default_factory=list)
    states: list[str] = Field(default_factory=list)
    serves: list[str] = Field(default_factory=list)

class StageItem(Model):
    id: str
    title: str
    description: str
    requirement_ids: list[str] = Field(default_factory=list)
    technical_requirement_ids: list[str] = Field(default_factory=list)
    acceptance_criteria: str = ''
    expected_result: str = ''
    execution_status: Literal['Not run'] = 'Not run'
    concern: str = ''
    derived: bool = False
    rationale: str = ''
    verification_method: Literal['',*VERIFICATION_METHODS] = ''
    # Task contract for the external coordinator and tester: dependency DAG, files/resources the task
    # may change (parallel tasks need disjoint scopes) and the checks that decide whether it is done.
    depends_on: list[str] = Field(default_factory=list)
    write_scope: list[str] = Field(default_factory=list)
    checks: list[str] = Field(default_factory=list)

class StageDocument(Model):
    title: str
    summary: str
    sections: list[Definition] = Field(default_factory=list)
    items: list[StageItem] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    open_issues: list[str] = Field(default_factory=list)
    diagram: str = ''
    terraform: str = ''

class StageDraft(StageDocument):
    # The technical specification's logical model; integrate_techspec merges it from the analysts.
    data_model: list[Entity] = Field(default_factory=list)
    relationships: list[Relationship] = Field(default_factory=list)
    operations: list[Operation] = Field(default_factory=list)
    screens: list[Screen] = Field(default_factory=list)
    # The app's own look (VisualDesign), which flow.store_interface saves with the screens; specdocs writes it out as theme.css.
    design: dict | None = None

class StageEdit(Model):
    base_version: int
    draft: StageDraft

class DecisionOption(Model):
    label: str
    description: str = ''

class DecisionProposal(Model):
    key: str
    concern: Literal[CONCERNS]
    kind: Literal[DECISION_KINDS] = 'executive'
    question: str
    statement: str
    options: list[DecisionOption] = Field(default_factory=list)
    rationale: str = ''
    reversibility: Literal['one_way','two_way'] = 'two_way'
    impact: Literal['low','medium','high'] = 'medium'
    gxp_impact: bool = False
    requirement_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)

class ClarificationQuestion(Model):
    topic: str
    question: str
    rationale: str = ''
    options: list[DecisionOption] = Field(default_factory=list)
    recommended: str = ''
    impact: Literal['low','medium','high'] = 'medium'
    targets: list[str] = Field(default_factory=list)

class TechnicalRequirement(Model):
    id: str = ''
    ref: str = ''  # local handle that model elements cite before TR IDs exist
    title: str
    statement: str
    parent_ids: list[str] = Field(default_factory=list)
    concern: Literal[CONCERNS]
    derived: bool = False
    rationale: str = ''
    verification_method: Literal[VERIFICATION_METHODS] = 'test'
    acceptance_criteria: str = ''
    decision_keys: list[str] = Field(default_factory=list)

class TechnicalAnalysis(Model):
    summary: str
    technical_requirements: list[TechnicalRequirement] = Field(default_factory=list)
    decisions: list[DecisionProposal] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    data_model: list[Entity] = Field(default_factory=list)
    relationships: list[Relationship] = Field(default_factory=list)
    operations: list[Operation] = Field(default_factory=list)
    screens: list[AnalystScreen] = Field(default_factory=list)

class StageResult(Model):
    # Run-stage agents (design, backlog, QA, ...) never write the techspec structures, and leaving them out
    # keeps this schema within Azure's strict structured-output limit of 100 properties.
    draft: StageDocument
    proposed_decisions: list[DecisionProposal] = Field(default_factory=list)
    applied_decisions: list[str] = Field(default_factory=list)

class CritiqueFinding(Model):
    target: str
    quote: str = ''
    problem: str
    severity: Literal['low','medium','high'] = 'medium'
    suggestion: str = ''
    question: str = ''
    topic: str = ''
    options: list[DecisionOption] = Field(default_factory=list)
    recommended: str = ''

class Critique(Model):
    findings: list[CritiqueFinding] = Field(default_factory=list)

class BacklogLayerInput(Model):
    layer: Literal['stories','tasks']
    draft: StageDraft

class BuildSettings(Model):
    """The Settings page's build settings (build_settings.py)."""
    parallel: int = Field(8, ge=1, le=12)  # coding tasks at once
    coding_model: str = Field('', max_length=60)  # a Claude model or alias ('sonnet', 'opus', 'haiku'); '' = the CLI's default
    # The per-task and integration checkers, which judge work rather than write it; '' = the coding model
    checker_model: str = Field('haiku', max_length=60)
    spec_model: str = Field('', max_length=60)
    repair_rounds: int = Field(2, ge=0, le=2)  # fixes inside one attempt before it counts as failed
    max_retries: int = Field(3, ge=1, le=3)  # attempts before a task asks you
    # An unattended run answers a task's escalated question with the option the factory recommends and builds on
    answer_escalations: bool = False
    # 'parallel': the plan's tasks are built by coding agents at once; 'single': the whole app is one task, one agent
    build_shape: Literal['parallel', 'single'] = 'parallel'

class HumanAnswerInput(Model):
    answer: str = Field('', max_length=4000)
    choice: str = Field('', max_length=200)  # the label of the option picked from the task's question
    # Files the task may now also edit (repo-relative paths), for an answer that widens what it owns.
    add_files: list[str] = Field(default_factory=list, max_length=20)

class RunInput(Model):
    kind: Literal['draft','review','questions','stage']
    stage: str = ''

class OrchestrationInput(Model):
    kind: Literal['techspec','review','refine','delivery'] = 'delivery'
    stages: list[str] = Field(default_factory=list)
    include_techspec: bool = True
    repair_attempts: int = Field(1, ge=0, le=2)
    # Refine only: URS requirement IDs with no technical requirement yet, or TR IDs to repair.
    focus: list[str] = Field(default_factory=list)

class ScheduleInput(Model):
    not_before: str = ''
    priority: int | None = None

class GateRelease(Model):
    note: str = Field(min_length=1, max_length=2000)

class DecisionCreate(Model):
    key: str = Field(min_length=1, max_length=120)
    concern: Literal[CONCERNS]
    question: str = Field(min_length=1)
    statement: str = ''
    kind: Literal[DECISION_KINDS] = 'executive'
    rationale: str = ''
    reversibility: Literal['one_way','two_way'] = 'two_way'
    impact: Literal['low','medium','high'] = 'medium'
    gxp_impact: bool = False
    authority: Literal['user','regulation'] = 'user'
    requirement_ids: list[str] = Field(default_factory=list)

class DecisionAction(Model):
    action: Literal['accept','choose','reject','reopen','approve']
    statement: str = ''
    note: str = ''

class ExternalVerdict(Model):
    verifier: str = Field(min_length=1, max_length=120)
    status: Literal['pass','warn','fail','error']
    severity: Literal['info','minor','major','critical'] = 'major'
    blocking: bool = False
    message: str = Field(min_length=1, max_length=4000)
    target: str = ''
    locations: list[str] = Field(default_factory=list)
    # Routing for failures: task_defect retries the coding task with this feedback; spec_gap becomes a
    # clarification for the user instead of another retry; test_defect goes to the tester's owner;
    # env_error (harness, flaky) is re-run without charging an attempt; integration_conflict is
    # serialized by the coordinator.
    category: Literal['task_defect','spec_gap','test_defect','env_error','integration_conflict','other'] = 'task_defect'
    attempt: int = 0

class ExperimentVariant(Model):
    key: str = Field(min_length=1, max_length=40)
    weight: int = Field(50, ge=0, le=100)
    description: str = ''
    prompt_addendum: str = Field('', max_length=4000)
    deployment: str = ''

class ExperimentInput(Model):
    name: str = Field(min_length=1, max_length=200)
    target: str = Field(min_length=1, max_length=80)
    variants: list[ExperimentVariant] = Field(min_length=2, max_length=4)

class ExperimentStatus(Model):
    status: Literal['active','paused','concluded']

class ExportInput(Model):
    format: Literal['json','docx','pdf']
    artifact_id: str = ''

class WordWorkingCopyInput(Model):
    base_revision: int

class WordWorkingCopyView(Model):
    exists: bool = False
    modified: bool = False
    base_revision: int = 0
    filename: str = ''
    updated_at: str = ''

class StageWordWorkingCopyView(Model):
    exists: bool = False
    modified: bool = False
    artifact_id: str = ''
    stage: str = ''
    base_version: int = 0
    filename: str = ''
    updated_at: str = ''

class DecisionInput(Model):
    action: Literal['accept','reject']

class TranscriptConfirm(Model):
    text: str = Field(min_length=1)

class JobView(Model):
    model_config = ConfigDict(extra="ignore")
    id: str
    project_id: str
    kind: str
    status: str
    progress: str
    result: dict
    error: str
    created_at: str
    dedup_key: str = ''

class Constraints(Model):
    """The constraints / architecture spec of the guided flow: settled choices that grill-down must not
    re-ask, that the functional spec respects and that every coding agent builds within. Composed from the module
    files a project selected (constraints.py); preset is the scaffold the stack module names (templates/<preset>), which
    the Code Factory starts from, or 'custom' for an empty repository."""
    preset: Literal['node-web','azure-functions','custom'] = 'node-web'
    modules: dict[str,str] = Field(default_factory=dict)  # slot -> module id, as the project selected them
    stack: str = ''
    frontend: str = ''
    data_storage: str = ''
    auth: str = ''
    deployment: str = ''
    compliance: str = ''
    coding_standards: str = ''
    other: str = ''
    # The architecture diagram: Markdown with a ```mermaid flowchart of the components, data stores and integrations.
    architecture: str = ''

class FlowState(Model):
    model_config = ConfigDict(extra='ignore')
    grill_round: int = 0
    grill_done: bool = False
    # What the latest grill-down pass was asked from, so the page can offer to grill again after either changes.
    grill_urs_revision: int = 0
    grill_constraints_hash: str = ''
    grill_answered_at: str = ''  # the last grill-down answer, so stories written before it can be updated
    constraints_saved_at: str = ''  # so the Stories and Build pages can say the constraints changed after them
    # Follow-up questions the functional spec writer raised for this URS revision (flow.SPEC_QUESTION_BUDGET caps them).
    spec_questions: int = 0
    spec_questions_urs_revision: int = 0
    # The interface agent's last pass: the spec version it laid out, its summary and the FRs it added.
    interface_version: int = 0
    interface_summary: str = ''
    interface_added: list[str] = Field(default_factory=list)
    grill_stale: bool = False  # set by flow.flow_view for the page, not stored

class GrillQuestion(Question):
    # Topics of answered questions this one builds on: its prerequisites in the design tree (the grill-me skill's frontier).
    depends_on: list[str] = Field(default_factory=list)
    targets: list[str] = Field(default_factory=list)  # the UR/NFR IDs the answer affects

class InterfaceRequirement(Model):
    """UI behaviour the functional spec left out, added as an FR under the feature it belongs to."""
    feature: str = ''  # the FEATURE item's id (FEAT-##) or title
    title: str
    description: str = ''
    acceptance_criteria: str = ''
    requirement_ids: list[str] = Field(default_factory=list)

class VisualDesign(Model):
    """The look the interface agent picks for one app, rendered into the built app's public/theme.css (theme.py).
    Free text where the renderer can check it (colours), a short word list where it maps to CSS (type, corners)."""
    direction: str = ''  # one sentence: the mood and why it suits these users
    accent: str = ''  # hex colours
    background: str = ''
    surface: str = ''
    text: str = ''
    type: str = ''  # system | humanist | geometric | editorial | technical | rounded
    corners: str = ''  # sharp | soft | round
    density: str = ''  # compact | comfortable | airy
    navigation: str = ''  # top | side

class ScreenStates(Model):
    id: str
    states: list[str] = Field(default_factory=list)

class ScreenStatesFix(Model):
    """The state lines a follow-up call adds to screens that left one out (ai.fill_missing_states)."""
    screens: list[ScreenStates] = Field(default_factory=list)

class CriterionAdd(Model):
    fr: str
    criterion: str

class CriterionTrim(Model):
    fr: str
    criterion: str  # the line exactly as the FR has it
    replacement: str = ''  # the line loosened to what the source allows; '' removes it
    reason: str = ''

class OperationErrorTrim(Model):
    operation: str
    condition: str  # the error's condition exactly as the operation has it

class SpecTrimFix(Model):
    """Restrictions a follow-up call takes out of a functional spec because no requirement, answer or decision asks for
    them (ai.trim_unsourced_rules)."""
    criteria: list[CriterionTrim] = Field(default_factory=list)
    operation_errors: list[OperationErrorTrim] = Field(default_factory=list)

class TaskDetail(Model):
    """One task's full description, written from the plan's outline (ai.detail_tasks)."""
    description: str

class SpecSpecificsFix(Model):
    """The criteria a follow-up call adds to FRs that leave out a specific of a requirement they cite (ai.fill_missing_specifics)."""
    criteria: list[CriterionAdd] = Field(default_factory=list)

class InterfaceDraft(Model):
    """The interface agent's pass over an accepted functional spec: the screens, any UI behaviour the FRs missed, and
    UI questions for grill-down (flow.store_interface)."""
    summary: str = ''
    design: VisualDesign = Field(default_factory=VisualDesign)
    screens: list[SpecScreen] = Field(default_factory=list)
    requirements: list[InterfaceRequirement] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)

class FunctionalSpecDraft(StageDraft):
    screens: list[SpecScreen] = Field(default_factory=list)
    # What the spec writer could not settle goes back to grill-down as questions with options and a recommended answer.
    questions: list[Question] = Field(default_factory=list)

class GrillResult(Model):
    summary: str = ''
    questions: list[GrillQuestion] = Field(default_factory=list)
    done: bool = False

class ChangeRequestInput(Model):
    """A change to the built app, in the user's words (code_factory.request_change)."""
    request: str = Field(min_length=1, max_length=4000)


class GrillInput(Model):
    restart: bool = False

class FunctionalSpecInput(Model):
    instruction: str = Field('', max_length=4000)

class BuildInput(Model):
    replan: bool = False

class ConstraintModule(Model):
    id: str
    title: str
    summary: str = ''
    scaffold: str = ''
    designer: str = ''  # architecture modules: the design agent ('interface' or 'platform') the spec is laid out by
    text: str = ''
    path: str = ''

class ConstraintSet(Model):
    """A whole selection picked as one block (constraints/sets/<id>.md)."""
    id: str
    title: str
    summary: str = ''
    text: str = ''
    modules: dict[str,str] = Field(default_factory=dict)

class ConstraintsSelection(Model):
    modules: dict[str,str] = Field(default_factory=dict)  # slot -> module id; '' leaves an optional slot empty

class ConstraintsView(Model):
    selection: dict[str,str]  # what the project picked, or the defaults until it saves
    saved: bool
    effective: Constraints
    catalog: dict[str, list[ConstraintModule]]
    slots: list[str]
    optional: list[str]
    folder: str  # where the module files live
    hash: str = ''  # of the composed constraints: PUT /constraints?base_hash= refuses to overwrite a newer save
    sets: list[ConstraintSet] = Field(default_factory=list)
    designer: str = 'interface'  # the design agent the selection's architecture module picks

class ProjectView(Model):
    model_config = ConfigDict(extra="ignore")
    id: str
    revision: int
    system_name: str
    description: str
    urs: URS
    created_at: str
    updated_at: str
    urs_approved_revision: int = 0
    constraints: Constraints | None = None
    flow: FlowState = Field(default_factory=FlowState)
    codebase: 'CodebaseView | None' = None

class RecordView(Model):
    model_config = ConfigDict(extra='ignore')
    id: str

class SourceView(RecordView):
    title: str
    kind: str
    text: str
    confirmed: bool
    included: bool
    has_file: bool = False

class EvidenceView(RecordView):
    source_id: str
    locator: str
    text: str

class QuestionView(RecordView):
    topic: str
    question: str
    rationale: str
    status: Literal['open','answered','deferred','not_applicable']
    answer: str
    options: list[DecisionOption] = Field(default_factory=list)
    recommended: str = ''
    decision_key: str = ''
    impact: str = ''
    targets: list[str] = Field(default_factory=list)
    origin: str = ''
    depends_on: list[str] = Field(default_factory=list)

class ChatMessageView(RecordView):
    role: Literal['user','assistant']
    content: str
    base_revision: int
    status: str
    result_kind: str
    result_id: str
    citations: list[str]
    error: str
    created_at: str
    target: str = ''
    context: ChatContext = Field(default_factory=ChatContext)

class SemanticChange(Model):
    id: str
    kind: Literal['added','modified','removed']
    path: list[str]
    label: str
    before: Any = None
    after: Any = None
    status: Literal['pending','accepted','rejected'] = 'pending'

class ProposalView(RecordView):
    base_revision: int
    urs: URS
    explanation: str
    status: str
    changes: list[SemanticChange] = Field(default_factory=list)

class ArtifactView(RecordView):
    stage: str
    version: int
    baseline_id: str
    revision: int = 0  # the URS revision of the baseline the draft was generated from
    upstream: list[str]
    draft: StageDraft
    status: str
    stale: bool
    reviewed: bool = True
    created_at: str = ''  # the guided flow compares it with when the constraints or grill-down answers last changed

class RevisionSummary(Model):
    revision: int
    rationale: str
    created_at: str

class DecisionRelation(Model):
    type: Literal[RELATION_TYPES]
    target: str
    note: str = ''

class DecisionView(RecordView):
    ref: str
    key: str
    concern: str
    kind: str
    question: str
    statement: str
    options: list[DecisionOption] = Field(default_factory=list)
    rationale: str
    status: Literal[DECISION_STATUSES]
    authority: str
    reversibility: str
    impact: str
    gxp_impact: bool
    escalated: bool
    blocking: bool = False
    requirement_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    relations: list[DecisionRelation] = Field(default_factory=list)
    sources: list[dict] = Field(default_factory=list)
    run_id: str
    created_at: str
    updated_at: str
    decided_at: str = ''

class DecisionEventView(RecordView):
    decision_id: str
    actor: str
    event: str
    from_status: str
    to_status: str
    note: str
    created_at: str

class VerdictView(RecordView):
    job_id: str
    run_id: str
    artifact_id: str = ''
    category: str = ''
    verifier: str
    target: str
    status: Literal['pass','warn','fail','error']
    severity: str
    blocking: bool
    message: str
    locations: list[str] = Field(default_factory=list)
    source: str
    created_at: str

class TaskView(Model):
    model_config = ConfigDict(extra='ignore')
    id: str
    kind: str
    node: str
    status: str
    progress: str
    error: str
    depends_on: list[str] = Field(default_factory=list)
    concurrency_key: str = ''
    priority: int = 0
    not_before: str = ''
    attempts: int = 0
    variant: str = ''
    experiment_id: str = ''
    started_at: str = ''
    finished_at: str = ''
    created_at: str
    result: dict = Field(default_factory=dict)
    usage: dict = Field(default_factory=dict)
    verdicts: list[VerdictView] = Field(default_factory=list)

class RunView(Model):
    model_config = ConfigDict(extra='ignore')
    id: str
    kind: str
    status: str
    config: dict = Field(default_factory=dict)
    summary: dict = Field(default_factory=dict)
    created_at: str
    updated_at: str
    tasks: list[TaskView] = Field(default_factory=list)

class PlanLevel(Model):
    level: int
    nodes: list[str]

class PlanView(Model):
    kind: str
    levels: list[PlanLevel]
    tasks: int
    model_calls: int
    max_model_calls: int
    run_id: str = ''
    notes: list[str] = Field(default_factory=list)

class ReadinessGate(Model):
    key: str
    label: str
    passed: bool
    blocking: bool
    detail: str
    ids: list[str] = Field(default_factory=list)
    # How to get past a failing gate: 'ai' (POST .../readiness/{key}/fix), 'issues' (Document issues),
    # 'decisions', 'questions' or 'techspec' (pages where the user acts).
    action: Literal['','ai','issues','decisions','questions','techspec'] = ''
    action_label: str = ''
    needs_you: list[str] = Field(default_factory=list)
    # 'urs': belongs on the Draft URS page (content quality, acceptance criteria) - a bad URS shouldn't
    # look "almost ready" on the Technical spec page. 'techspec': whether the spec itself is good.
    scope: Literal['urs','techspec'] = 'techspec'

class GateFixView(Model):
    kind: Literal['chat','run']
    id: str
    message: str
    page: str = ''

class ReadinessView(Model):
    ready: bool
    passed: int
    total: int
    gates: list[ReadinessGate]

class ExperimentView(Model):
    model_config = ConfigDict(extra='ignore')
    id: str
    name: str
    target: str
    status: str
    variants: list[ExperimentVariant]
    created_at: str
    results: dict = Field(default_factory=dict)

class ContextView(Model):
    sources: list[SourceView]
    evidence: list[EvidenceView]
    questions: list[QuestionView]
    findings: list[FindingView]
    waived_findings: list[FindingView] = Field(default_factory=list)
    proposals: list[ProposalView]
    artifacts: list[ArtifactView]
    jobs: list[JobView]
    revisions: list[RevisionSummary]
    chat_messages: list[ChatMessageView]
    decisions: list[DecisionView] = Field(default_factory=list)
    runs: list[RunView] = Field(default_factory=list)
    readiness: ReadinessView | None = None
    # Guided flow state, polled with the rest of the context so the flow pages stay current.
    flow: FlowState = Field(default_factory=FlowState)
    constraints: Constraints | None = None
    designer: str = 'interface'  # who lays out the spec's screens: the interface agent, or the platform agent (constraints.profile)


# The Code Factory's run report (trace.run_report, GET /run-report): tokens and time per task, per agent role and in
# total, and what needs a person. schemas/run-report.schema.json is generated from RunReport (scripts/schema.py).
class RunTokens(Model):
    calls: int = 0
    input_tokens: int = 0  # includes cached prompt reads and writes
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    agent_seconds: float = 0.0

class RunCall(Model):
    """One agent call of a task, in order: the Build page's agent log (after DarrenB24/stryker_sdlc2's)."""
    role: str
    at: str = ''
    models: list[str] = Field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    turns: int = 0
    seconds: float = 0.0
    repair: bool = False

class RunTask(RunTokens):
    task: str
    title: str
    outcome: str
    attempts: int = 0
    merge_retries: int = 0
    repairs: int = 0
    agent_calls: list[RunCall] = Field(default_factory=list)

class RunRole(RunTokens):
    role: str

class RunTotals(Model):
    tasks: int = 0
    merged: int = 0
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    repairs: int = 0
    retries: int = 0
    wall_minutes: float = 0.0
    agent_minutes: float = 0.0
    parallel: float | None = None  # agents working at once on average: agent time over wall clock
    checks_minutes: float = 0.0  # integration checks and other calls outside a task

class RunNote(Model):
    task: str
    title: str
    notes: list[str] = Field(default_factory=list)

class RunEscalation(Model):
    task: str
    title: str
    status: str
    reason: list[str] = Field(default_factory=list)

class RunReport(Model):
    started: bool
    tasks: list[RunTask] = Field(default_factory=list)
    totals: RunTotals = Field(default_factory=RunTotals)
    needs_a_look: list[RunNote] = Field(default_factory=list)
    escalations: list[RunEscalation] = Field(default_factory=list)
    by_role: list[RunRole] = Field(default_factory=list)
    models: list[str] = Field(default_factory=list)  # what actually answered, e.g. claude-sonnet-...
    cli_versions: list[str] = Field(default_factory=list)  # the Claude Code CLI version(s) the agents ran on
    efforts: list[str] = Field(default_factory=list)  # the effort level(s) the agents ran at ('default' when none was set)


# An imported codebase (codebase.py): where it came from, its profile, its own tests' baseline and the AI analysis.
class CodebaseCommand(Model):
    model_config = ConfigDict(extra='ignore')
    command: str = ''
    source: str = ''  # the file that suggested it, or 'you' once edited

class CodebaseCommands(Model):
    model_config = ConfigDict(extra='ignore')
    install: CodebaseCommand = Field(default_factory=CodebaseCommand)
    build: CodebaseCommand = Field(default_factory=CodebaseCommand)
    test: CodebaseCommand = Field(default_factory=CodebaseCommand)
    start: CodebaseCommand = Field(default_factory=CodebaseCommand)

class CodebaseLanguage(Model):
    model_config = ConfigDict(extra='ignore')
    name: str
    files: int = 0
    bytes: int = 0

class CodebaseProfile(Model):
    model_config = ConfigDict(extra='ignore')
    languages: list[CodebaseLanguage] = Field(default_factory=list)
    stack: str = ''
    package_manager: str = ''
    manifests: list[str] = Field(default_factory=list)
    commands: CodebaseCommands = Field(default_factory=CodebaseCommands)
    test_globs: list[str] = Field(default_factory=list)
    ci_files: list[str] = Field(default_factory=list)
    readme: str = ''
    notes: list[str] = Field(default_factory=list)

class CodebaseStep(Model):
    model_config = ConfigDict(extra='ignore')
    exit: int = 0
    seconds: float = 0.0
    tail: str = ''
    failed_tests: list[str] = Field(default_factory=list)

class CodebaseBaseline(Model):
    model_config = ConfigDict(extra='ignore')
    status: Literal['green','red','flaky','install_failed'] = 'red'
    green: bool = False
    ran_at: str = ''
    network_isolated: bool = False
    install: CodebaseStep | None = None
    runs: list[CodebaseStep] = Field(default_factory=list)
    known_failures: list[str] = Field(default_factory=list)
    flaky: list[str] = Field(default_factory=list)

class CodeRef(Model):
    path: str
    line: int = 1
    note: str = ''

class CodebaseItem(Model):
    model_config = ConfigDict(extra='ignore')
    path: str = ''
    purpose: str = ''

class CodebaseEntry(Model):
    model_config = ConfigDict(extra='ignore')
    path: str = ''
    description: str = ''

class CodebaseInterface(Model):
    model_config = ConfigDict(extra='ignore')
    kind: Literal['http','ui','cli','event','job','library','other'] = 'other'
    name: str = ''
    location: str = ''
    description: str = ''

class CodebaseEntity(Model):
    model_config = ConfigDict(extra='ignore')
    name: str = ''
    location: str = ''
    fields: list[str] = Field(default_factory=list)

class CodebaseIntegration(Model):
    model_config = ConfigDict(extra='ignore')
    name: str = ''
    location: str = ''
    description: str = ''

class CodebaseRisk(Model):
    model_config = ConfigDict(extra='ignore')
    title: str = ''
    location: str = ''
    detail: str = ''

class AsIsRequirement(Model):
    kind: Literal['UR','NFR'] = 'UR'
    description: str
    acceptance_criteria: str = ''
    category: str = ''
    evidence: list[CodeRef] = Field(default_factory=list)

class ObservedConvention(Model):
    rule: str  # how the team writes code here, e.g. "Each feature's routes live in routes/<feature>.js with a default register export"
    evidence: list[CodeRef] = Field(default_factory=list)  # at least two places that follow it

class CodebaseAnalysisResult(Model):
    """What the analysis agent returns (ai.generate 'analyze_codebase')."""
    summary: str
    intent: str = ''  # what the developers are building, for whom, and where it is heading (from the README and docs)
    intent_evidence: list[CodeRef] = Field(default_factory=list)
    architecture_evidence: list[CodeRef] = Field(default_factory=list)
    conventions: list[ObservedConvention] = Field(default_factory=list)
    unclear: list[str] = Field(default_factory=list)  # what the code cannot answer and a person should
    purpose: str = ''
    process: str = ''
    architecture: str = ''
    auth: str = ''
    modules: list[CodebaseItem] = Field(default_factory=list)
    entry_points: list[CodebaseEntry] = Field(default_factory=list)
    interfaces: list[CodebaseInterface] = Field(default_factory=list)
    data_entities: list[CodebaseEntity] = Field(default_factory=list)
    integrations: list[CodebaseIntegration] = Field(default_factory=list)
    risks: list[CodebaseRisk] = Field(default_factory=list)
    requirements: list[AsIsRequirement] = Field(default_factory=list)

class CheckedConvention(Model):
    rule: str
    evidence: list[CodeRef] = Field(default_factory=list)
    verified: bool = False

class PlannedFile(Model):
    path: str
    why: str = ''

class ContractImpact(Model):
    clause: str  # the clause's title as written in the contract
    effect: Literal['keeps','changes'] = 'keeps'
    note: str = ''

class PlanQuestion(Model):
    question: str
    options: list[str] = Field(default_factory=list)
    recommended: str = ''

class ChangePlanResult(Model):
    """What the planning agent returns for a change (ai.plan_change); checked by codechanges.store_plan."""
    summary: str
    approach: str = ''
    files_to_change: list[PlannedFile] = Field(default_factory=list)
    new_files: list[PlannedFile] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    contract_impact: list[ContractImpact] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    questions: list[PlanQuestion] = Field(default_factory=list)

class CodebaseEvidence(Model):
    model_config = ConfigDict(extra='ignore')
    id: str
    path: str
    start: int
    end: int

class ProposedRequirement(Model):
    model_config = ConfigDict(extra='ignore')
    kind: Literal['UR','NFR'] = 'UR'
    description: str = ''
    acceptance_criteria: str = ''
    category: str = ''
    evidence: list[CodebaseEvidence] = Field(default_factory=list)
    assumption: bool = False

class CodebaseAnalysis(Model):
    model_config = ConfigDict(extra='ignore')
    status: str = ''
    at: str = ''
    base_commit: str = ''
    summary: str = ''
    intent: str = ''
    intent_evidence: list[CodeRef] = Field(default_factory=list)
    purpose: str = ''
    process: str = ''
    architecture: str = ''
    architecture_evidence: list[CodeRef] = Field(default_factory=list)
    conventions: list[CheckedConvention] = Field(default_factory=list)
    unclear: list[str] | None = None
    auth: str = ''
    modules: list[CodebaseItem] | None = None
    entry_points: list[CodebaseEntry] | None = None
    interfaces: list[CodebaseInterface] | None = None
    data_entities: list[CodebaseEntity] | None = None
    integrations: list[CodebaseIntegration] | None = None
    risks: list[CodebaseRisk] | None = None
    proposed: list[ProposedRequirement] = Field(default_factory=list)
    added_revision: int = 0
    map_source_id: str = ''

class CodebaseView(Model):
    model_config = ConfigDict(extra='ignore')
    origin: Literal['git','local','zip']
    location: str = ''
    status: Literal['importing','imported','failed'] = 'imported'
    error: str = ''
    branch: str = ''
    base_commit: str = ''
    files: int = 0
    bytes: int = 0
    warnings: list[str] = Field(default_factory=list)
    imported_at: str = ''
    profile: CodebaseProfile | None = None
    profile_confirmed: bool = False
    baseline: CodebaseBaseline | None = None
    analysis: CodebaseAnalysis | None = None
    facts: dict[str, Any] | None = None  # read exactly from the files (codefacts.py)
    contract: 'CodebaseContract | None' = None
    work_branch: str = ''  # the branch the Code Factory builds the changes on (codebase.prepare_work)
    delivered: 'CodebaseDelivered | None' = None
    remote: 'CodebaseRemote | None' = None

class ContractRef(Model):
    path: str
    line: int = 1
    note: str = ''

class ContractClause(Model):
    """One clause of a codebase contract (contract.py): what it says, where it came from, its review state."""
    model_config = ConfigDict(extra='ignore')
    id: str
    section: Literal['intent','stack','conventions','preserve','changes']
    title: str
    text: str
    source: Literal['files','baseline','docs','analysis','urs','you']
    refs: list[ContractRef] = Field(default_factory=list)
    check: str = 'review'
    status: Literal['proposed','confirmed','removed'] = 'proposed'
    edited: bool = False
    verified: bool | None = None  # for an analysis clause: did a reference to the code hold?
    open_question: bool = False
    question: str = ''
    answer: str = ''
    generated_text: str = ''  # what the code says now, when it differs from an edited clause

class CodebaseContract(Model):
    version: int = 0
    base_commit: str = ''
    updated_at: str = ''
    clauses: list[ContractClause] = Field(default_factory=list)

class ContractSectionView(Model):
    key: str
    title: str
    required: bool
    total: int
    confirmed: int
    done: bool

class ContractView(Model):
    contract: CodebaseContract
    sections: list[ContractSectionView]
    unconfirmed: list[str]
    checks: dict[str, str]
    markdown: str

class ContractClauseInput(Model):
    id: str
    text: str | None = Field(default=None, max_length=8000)
    status: Literal['proposed','confirmed','removed'] | None = None

class ContractAddInput(Model):
    section: Literal['intent','stack','conventions','preserve']
    text: str = Field(min_length=4, max_length=8000)
    title: str = Field(default='', max_length=200)

class CheckedImpact(Model):
    clause: str = ''  # the contract clause's id, '' when the plan named something the contract does not have
    title: str = ''
    effect: Literal['keeps','changes'] = 'keeps'
    note: str = ''
    known: bool = False

class CheckedPlan(Model):
    summary: str = ''
    approach: str = ''
    files_to_change: list[PlannedFile] = Field(default_factory=list)
    new_files: list[PlannedFile] = Field(default_factory=list)
    acceptance_criteria: list[str] = Field(default_factory=list)
    contract_impact: list[CheckedImpact] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    questions: list[PlanQuestion] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)  # what the check against the repository and the contract changed or found
    planned_at: str = ''

class PlanAnswer(Model):
    question: str = ''
    answer: str

class ChangeTaskState(Model):
    status: str | None = None
    phase: str | None = None
    retries: int | None = None
    blocking: list[str] | None = None

class WaitingOption(Model):
    label: str
    description: str = ''

class WaitingQuestion(Model):
    """The multiple-choice question the factory wrote for a stuck task (factory/escalation.py)."""
    model_config = ConfigDict(extra='ignore')
    question: str
    options: list[WaitingOption] = Field(default_factory=list)
    recommended: str = ''
    evidence: list[str] = Field(default_factory=list)

class ChangeWaiting(Model):
    model_config = ConfigDict(extra='ignore')
    kind: str
    title: str = ''
    reason: str = ''
    question: WaitingQuestion | None = None

class CodeChangeView(Model):
    """A change to an imported codebase (codechanges.py), from request to plan to build."""
    model_config = ConfigDict(extra='ignore')
    id: str
    request: str
    answers: list[PlanAnswer] = Field(default_factory=list)
    status: Literal['planning','planned','failed','approved','queued','discarded']
    state: str  # status, or once queued the factory task's: building, built, needs_you, failed, cancelled
    round: int = 1
    plan: CheckedPlan | None = None
    error: str = ''
    created_at: str = ''
    task_id: str = ''
    task: ChangeTaskState | None = None
    waiting: ChangeWaiting | None = None  # when needs_you: what the task waits on (code_factory.list_human_items)

class CodeChangeInput(Model):
    request: str = Field(min_length=1, max_length=8000)

class CodeChangeRevision(Model):
    request: str | None = Field(default=None, max_length=8000)
    answers: list[PlanAnswer] = Field(default_factory=list)

class CodebasePullRequest(Model):
    url: str = ''
    number: int = 0
    opened_at: str = ''
    addressed: list[str] = Field(default_factory=list)  # review comment ids already turned into change requests

class CodebaseRemote(Model):
    """The work branch as pushed to the codebase's git host (hosting.py)."""
    url: str = ''  # never with credentials
    host: str = ''
    slug: str = ''
    branch: str = ''
    base: str = ''
    commit: str = ''
    pushed_at: str = ''
    compare_url: str = ''
    pull_request: CodebasePullRequest | None = None

class CodebaseDelivered(Model):
    kind: Literal['local'] = 'local'
    branch: str
    commit: str
    path: str
    at: str

class CodebaseCommit(Model):
    sha: str
    subject: str

class CodebaseChangedFile(Model):
    path: str
    added: int = 0
    removed: int = 0

class CodebaseDelivery(Model):
    """The changes built into an imported codebase, against the commit it was imported at."""
    branch: str = ''
    base_commit: str = ''
    head_commit: str = ''
    commits: list[CodebaseCommit] = Field(default_factory=list)
    files: list[CodebaseChangedFile] = Field(default_factory=list)
    insertions: int = 0
    deletions: int = 0
    can_deliver_local: bool = False
    delivered: CodebaseDelivered | None = None
    remote_url: str = ''
    host: str = ''
    can_push: bool = False
    gh_available: bool = False
    remote: CodebaseRemote | None = None

class PullRequestInput(Model):
    title: str = Field(default='', max_length=300)
    body: str = Field(default='', max_length=60000)

class ReviewComment(Model):
    id: str
    author: str = ''
    body: str
    path: str = ''
    line: int = 0
    at: str = ''
    state: str = ''
    addressed: bool = False

class ReviewFeedback(Model):
    state: str = ''
    items: list[ReviewComment] = Field(default_factory=list)

class CodebaseImportInput(Model):
    origin: Literal['git','local']
    location: str = Field(min_length=1, max_length=2000)

class CodebaseCommandsInput(Model):
    install: str = Field('', max_length=2000)
    build: str = Field('', max_length=2000)
    test: str = Field('', max_length=2000)
    start: str = Field('', max_length=2000)

class AddBaselineInput(Model):
    exclude: list[int] = Field(default_factory=list)  # positions in the analysis's proposed list to leave out

CodebaseView.model_rebuild()
ContractView.model_rebuild()
CodebaseDelivery.model_rebuild()
ProjectView.model_rebuild()
