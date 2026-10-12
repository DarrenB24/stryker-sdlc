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
    target: Literal['ask','urs','implementation_spec'] = 'ask'
    context: ChatContext = Field(default_factory=ChatContext)

class SourceInclusion(Model):
    included: bool

# The generated pipeline: a grill-me questioning stage clarifies the mostly-good URS, then a parallel
# concern-analyst fan-out turns it into the implementation specification (technical requirements,
# user stories and architecture, within the project constraints). The Code Factory (backend/factory)
# then builds the codebase straight from that spec via the Claude CLI - there is no separate epic plan.
STAGES = ['questioning','implementation_spec']
# Decision ontology vocabulary (see ontology.py). Tuples keep one source for the enums used in schemas.
CONCERNS = ('scope','users_roles','process','data','integration','security','audit_compliance','performance','reliability','operations','usability','interface','architecture','verification','delivery')
VERIFICATION_METHODS = ('test','inspection','analysis','demonstration')
DECISION_KINDS = ('existence','ban','property','executive')
DECISION_STATUSES = ('idea','tentative','decided','approved','challenged','rejected','superseded','obsolesced')
RELATION_TYPES = ('constrains','forbids','enables','subsumes','conflicts_with','overrides','supersedes','comprises','alternative_to','related_to','traces_to','does_not_comply_with')
# Structured implementation contract: the data model, the app's own HTTP API and its screens, each
# traced to the technical requirements it realises. Analysts reference their own TRs by local id
# ('L1', 'L2', ...); the merge remaps them to TR-### and issues stable OP-### / SCR-### ids.
class EntityField(Model):
    name: str
    type: str = 'string'
    required: bool = True
    description: str = ''

class Entity(Model):
    name: str
    description: str = ''
    fields: list[EntityField] = Field(default_factory=list)
    technical_requirement_ids: list[str] = Field(default_factory=list)

class ApiOperation(Model):
    id: str = ''  # 'OP-###', assigned at merge
    method: Literal['GET','POST','PUT','PATCH','DELETE'] = 'GET'
    path: str
    summary: str = ''
    request: str = ''
    response: str = ''
    errors: list[str] = Field(default_factory=list)
    entity: str = ''
    roles: list[str] = Field(default_factory=list)
    technical_requirement_ids: list[str] = Field(default_factory=list)

class Screen(Model):
    id: str = ''  # 'SCR-###', assigned at merge
    name: str
    route: str = ''
    purpose: str = ''
    roles: list[str] = Field(default_factory=list)
    elements: list[str] = Field(default_factory=list)
    operations: list[str] = Field(default_factory=list)  # 'METHOD /path' strings
    states: list[str] = Field(default_factory=list)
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

class StageDraft(Model):
    title: str
    summary: str
    sections: list[Definition] = Field(default_factory=list)
    items: list[StageItem] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    open_issues: list[str] = Field(default_factory=list)
    diagram: str = ''
    terraform: str = ''
    entities: list[Entity] = Field(default_factory=list)
    operations: list[ApiOperation] = Field(default_factory=list)
    screens: list[Screen] = Field(default_factory=list)

class StageEdit(Model):
    base_version: int
    draft: StageDraft

class Constraints(Model):
    """The swappable tech stack + architecture constraints every generating stage builds within.

    Structured fields cover what every stack needs; notes carries stack-specific detail no field
    captures. One document per project, versioned on edit. Toy demos use React/Next/Postgres; a real
    deployment swaps in the Azure stack without touching the pipeline."""
    build_preset: str = 'node-web'  # which runnable scaffold the Code Factory builds into ('node-web' | 'custom')
    rigor: str = 'lite'  # how many analysts run the spec: 'lite' (functional/integration/architecture/interface) | 'full' (adds security & quality)
    frontend: str = ''
    backend: str = ''
    database: str = ''
    hosting: str = ''
    auth: str = ''
    language: str = ''
    api_style: str = ''
    testing: str = ''
    key_libraries: str = ''
    infrastructure: str = ''
    conventions: str = ''
    notes: str = ''

class ConstraintsEdit(Model):
    base_version: int
    constraints: Constraints

class ConstraintsView(Model):
    version: int
    constraints: Constraints
    updated_at: str = ''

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
    # The architecture analyst fills these with the concrete system/infrastructure architecture, within
    # the project constraints; other analysts leave them empty.
    diagram: str = ''
    terraform: str = ''
    # Functional analyst: entities; integration analyst: operations; interface analyst: screens.
    entities: list[Entity] = Field(default_factory=list)
    operations: list[ApiOperation] = Field(default_factory=list)
    screens: list[Screen] = Field(default_factory=list)

class ReopenRequest(Model):
    """A later stage asking to reopen an earlier one. When iterative programming or the spec finds that
    an upstream artifact (or the URS itself) is underspecified or wrong, it raises one of these; the
    orchestrator applies a scoped, bounded re-run of the target rather than guessing on."""
    target_stage: str = ''              # 'urs', 'questioning' or 'implementation_spec'
    target_ids: list[str] = Field(default_factory=list)  # URS requirement IDs or stage item IDs
    reason: str = ''
    proposed_resolution: str = ''

class StageResult(Model):
    draft: StageDraft
    proposed_decisions: list[DecisionProposal] = Field(default_factory=list)
    applied_decisions: list[str] = Field(default_factory=list)
    reopen_requests: list[ReopenRequest] = Field(default_factory=list)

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


class HumanAnswerInput(Model):
    answer: str = Field(min_length=1, max_length=4000)

class RunInput(Model):
    kind: Literal['draft','review','questions','stage']
    stage: str = ''

class OrchestrationInput(Model):
    kind: Literal['spec','review','refine','delivery'] = 'delivery'
    stages: list[str] = Field(default_factory=list)
    include_spec: bool = True
    repair_attempts: int = Field(1, ge=0, le=2)
    # Refine only: URS requirement IDs with no technical requirement yet, or TR IDs to repair.
    focus: list[str] = Field(default_factory=list)

class ScheduleInput(Model):
    not_before: str = ''
    priority: int | None = None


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
    # 'decisions', 'questions' or 'spec' (pages where the user acts).
    action: Literal['','ai','issues','decisions','questions','spec'] = ''
    action_label: str = ''
    needs_you: list[str] = Field(default_factory=list)
    # 'urs': belongs on the Draft URS page (content quality, acceptance criteria) - a bad URS shouldn't
    # look "almost ready" on the Implementation spec page. 'spec': whether the spec itself is good.
    scope: Literal['urs','spec'] = 'spec'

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
    constraints: ConstraintsView | None = None
