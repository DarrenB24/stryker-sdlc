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

class Screen(Model):
    name: str
    purpose: str = ''
    actor: str = ''
    shows: list[str] = Field(default_factory=list)  # Entity or Entity.field
    actions: list[ScreenAction] = Field(default_factory=list)
    concern: Literal[CONCERNS] = 'process'
    technical_requirement_ids: list[str] = Field(default_factory=list)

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
    screens: list[Screen] = Field(default_factory=list)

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

class HumanAnswerInput(Model):
    answer: str = Field(min_length=1, max_length=4000)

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
    re-ask, that user stories respect and that every coding agent builds within. preset 'node-web'
    also starts the Code Factory from the runnable templates/node-web scaffold."""
    preset: Literal['node-web','custom'] = 'node-web'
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
    grill_stale: bool = False  # set by flow.flow_view for the page, not stored

class GrillQuestion(Question):
    # Topics of answered questions this one builds on: its prerequisites in the design tree (the grill-me skill's frontier).
    depends_on: list[str] = Field(default_factory=list)

class StoriesDraft(StageDraft):
    # What the story writer could not settle goes back to grill-down as questions with options and a recommended answer.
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

class StoriesInput(Model):
    instruction: str = Field('', max_length=4000)

class BuildInput(Model):
    replan: bool = False

# Evaluation of a build (evaluation.py): black-box requirement tests and the rubric scorecard.
class RequirementTest(Model):
    requirement_id: str
    code: str  # a complete node:test file that reads the running app's address from process.env.BASE_URL

class NotTestable(Model):
    requirement_id: str
    reason: str

class RequirementTests(Model):
    tests: list[RequirementTest] = Field(default_factory=list)
    not_testable: list[NotTestable] = Field(default_factory=list)

class CriterionScore(Model):
    id: str
    score: int  # 0-5 on the rubric's scale; clamped by evaluation.score_side, not by the schema
    evidence: str = ''
    improvement: str = ''

class ScorecardResult(Model):
    criteria: list[CriterionScore] = Field(default_factory=list)
    summary: str = ''

class BenchmarkInput(Model):
    """The fixed input every prototype is benchmarked on (benchmark/README.md): a functional spec in the URS's own
    shape, optionally the API the build must serve, and how to run the steps that need a person."""
    label: str = Field('', max_length=200)
    spec: URS
    api_contract: str = Field('', max_length=40000)
    preset: Literal['node-web','custom'] = 'node-web'
    grill: Literal['recommended','skip'] = 'recommended'  # answer every grill-down question with its recommended option
    evaluate: bool = True  # run the requirement tests and the scorecard after the build

class ConstraintsView(Model):
    constraints: Constraints | None
    effective: Constraints
    presets: dict[str, Constraints]
    hash: str = ''  # of the saved constraints: PUT /constraints?base_hash= refuses to overwrite a newer save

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

# The contract over the guided flow (contract.py, docs/iterative-contract.md): what the flow agreed is signed; agents
# then use their own judgment inside it, and anything that would change it comes back as a change proposal.
SPEC_TARGETS = ('urs','stories','constraints','techspec','design','code')

class ChangeTriage(Model):
    """Whether feedback from the code can be settled inside the signed contract or changes it."""
    classification: Literal['inside_contract','contract_change']
    reasoning: str
    answer: str
    target_doc: Literal[SPEC_TARGETS] = 'urs'
    target_ids: list[str] = Field(default_factory=list)
    proposed_change: str = ''

class ContractSignInput(Model):
    note: str = Field(min_length=1, max_length=2000)

class ContractView(Model):
    model_config = ConfigDict(extra='ignore', json_schema_serialization_defaults_required=True)
    id: str
    version: int
    urs_revision: int
    constraints_version: int
    content: str
    hash: str
    note: str
    status: str
    signed_at: str

class ContractChangeView(Model):
    model_config = ConfigDict(extra='forbid', json_schema_serialization_defaults_required=True)
    section: str
    removed: list[str] = Field(default_factory=list)
    added: list[str] = Field(default_factory=list)

class ContractStateView(Model):
    model_config = ConfigDict(extra='forbid', json_schema_serialization_defaults_required=True)
    contract: ContractView | None = None
    # Signed, and nothing it covers changed since: only then do agents decide on their own inside it.
    current: bool = False
    drift: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    # When out of date: what signing again would change, section by section.
    changes: list[ContractChangeView] = Field(default_factory=list)

class ChangeProposalView(Model):
    model_config = ConfigDict(extra='ignore', json_schema_serialization_defaults_required=True)
    id: str
    source: str
    source_ref: str
    title: str
    detail: str
    target_doc: str = ''
    target_ids: list[str] = Field(default_factory=list)
    classification: str = ''
    reasoning: str = ''
    proposed_change: str = ''
    answer: str = ''
    status: str
    resolution: str = ''
    created_at: str
    resolved_at: str = ''

class ChangeResolveInput(Model):
    # accept: update the spec (URS, stories, constraints or a stage) and tell the code how to proceed;
    # keep_spec: the code must follow the contract as written; answer: guidance only, no spec change.
    action: Literal['accept','keep_spec','answer']
    note: str = Field(default='', max_length=4000)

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
    contract: ContractStateView | None = None
    change_proposals: list[ChangeProposalView] = Field(default_factory=list)
