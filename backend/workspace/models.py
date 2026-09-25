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

class Question(Model):
    id: str = ''
    topic: str
    question: str
    rationale: str = ''

class AnswerInput(Model):
    question_id: str
    status: Literal['answered','deferred','not_applicable'] = 'answered'
    answer: str = ''

class Finding(Model):
    id: str = ''
    severity: Literal['error','warning'] = 'warning'
    target: str
    message: str
    evidence_ids: list[str] = Field(default_factory=list)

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
    target: Literal['ask','urs','design','backlog','code','qa','documentation','handoff'] = 'ask'
    context: ChatContext = Field(default_factory=ChatContext)

class SourceInclusion(Model):
    included: bool

STAGES = ['design','backlog','code','qa','documentation','handoff']
class StageItem(Model):
    id: str
    title: str
    description: str
    requirement_ids: list[str] = Field(default_factory=list)
    acceptance_criteria: str = ''
    expected_result: str = ''
    execution_status: Literal['Not run'] = 'Not run'

class StageDraft(Model):
    title: str
    summary: str
    sections: list[Definition] = Field(default_factory=list)
    items: list[StageItem] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    open_issues: list[str] = Field(default_factory=list)
    diagram: str = ''
    terraform: str = ''

class StageEdit(Model):
    base_version: int
    draft: StageDraft

class BacklogLayerInput(Model):
    layer: Literal['stories','tasks']
    draft: StageDraft

class HumanAnswerInput(Model):
    answer: str = Field(min_length=1, max_length=4000)

class RunInput(Model):
    kind: Literal['draft','review','questions','stage']
    stage: str = ''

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
    upstream: list[str]
    draft: StageDraft
    status: str
    stale: bool
    reviewed: bool = True

class RevisionSummary(Model):
    revision: int
    rationale: str
    created_at: str

class ContextView(Model):
    sources: list[SourceView]
    evidence: list[EvidenceView]
    questions: list[QuestionView]
    findings: list[Finding]
    proposals: list[ProposalView]
    artifacts: list[ArtifactView]
    jobs: list[JobView]
    revisions: list[RevisionSummary]
    chat_messages: list[ChatMessageView]
