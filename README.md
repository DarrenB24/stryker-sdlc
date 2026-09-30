# Local SDLC Workspace

A persistent, single-user requirements workbench with guided discovery, evidence links, a project-aware AI assistant, reviewed AI proposals, immutable baselines, and local Word/PDF/JSON exports. Later SDLC stages produce generic, project-specific drafts with requirement traceability. A technical specification derived by parallel analysts connects the user requirements to the build, and a shared decision register keeps agents that run in parallel consistent. Research, design and integration contracts are in [docs/agent-orchestration.md](docs/agent-orchestration.md).

## Start

Prerequisites: Node.js 22.12+ (Node 24 is tested), pnpm, Python 3.12+, and LibreOffice. On this machine the project virtual environment, node dependencies, LibreOffice and diagram browser are installed.

```sh
pnpm setup
# Edit .env and add your Azure OpenAI endpoint, API key and deployment names.
pnpm dev
```

Open http://127.0.0.1:5173. The command starts Vite, FastAPI on port 8000, and one background worker. Stop them together with Ctrl-C. Both servers bind only to 127.0.0.1. No account or sign-in is required.

Without complete Azure OpenAI configuration, all manual editing, document upload, question capture, baseline review and export functions remain available. The fictional demonstration is deterministic sample data, not a substitute for a live AI response. Nothing silently switches to fake AI responses.

On first launch select **Explore a fictional project**, or **Create your first project**. All demonstration identities and content are fictional; formal approver names remain empty.

## Working through a project

1. Create a project with the system name/version, work ID and author.
2. Start in **Draft URS**. Describe the system in the conversational drafting box, dictate instructions through Azure transcription, upload source files, or paste meeting transcripts and notes. Text-based PDF, DOCX, TXT and Markdown are extracted locally with page/paragraph references. PNG/JPEG files remain available as attachments. The upload area accepts multiple files and drag-and-drop; each confirmed source can be included in or excluded from the next AI request. Maximum upload size is 25 MB; OCR is not included.
3. Generate the first draft from the prompt and confirmed project context. The result is a proposed URS revision under **Review & export**. Review shows semantic additions, modifications, and removals; each change is accepted or rejected individually, and model output never overwrites the working document directly. Dictated prompt text is returned to the drafting box for correction before it is sent to the model.
4. Record or upload interview answers as additional context when needed. Correct and confirm each transcript before it becomes reusable evidence. Retained audio can be deleted after transcription while keeping the corrected transcript. Both dictation and audio evidence require an Azure OpenAI transcription deployment.
5. Edit individual requirements or any other URS section in **Requirements** and save explicitly. Use **Request edits with AI** or **Ask AI** for focused changes at any time. Opening AI from a section or requirement supplies that item as context, and follow-up prompts return a validated targeted change set instead of regenerating the whole URS. Chat history is saved with the project; generated changes remain reviewable proposals or artifacts. New requirement IDs are issued by the application and stay stable after edits and reordering.
6. Run **Check gaps** for AI consistency review. Rule-based completeness checks always run locally. Resolve blocking findings; use an explicit rationale for inapplicable standards.
7. **Freeze reviewed version** to preserve a baseline. This means selected for downstream drafting, not formally signed. Word/PDF signature and signing-date fields remain empty.
8. Open **Technical spec** and generate it. Four analysts work in parallel on the frozen URS, one per concern group: functional and data, integrations, security and compliance, and quality and operations. They derive technical requirements (`TR-###`) traced to UR/NFR parents. A requirement no user stated but the system needs is marked *derived* and carries a rationale. Code merges their work, keeps TR IDs stable and reports lost steps: requirements with no technical requirement yet. Choices only you can make appear beside the document, together with at most five clarification questions. Answers become binding decisions. Use **Review with critics** and **Refine with my answers** until the readiness gates pass, then accept the specification.
9. Generate, edit and accept Design, Backlog, Implementation tasks, QA, Documentation, and Support handoff in the order that fits the project, or run them together from **Agent runs**. In a run, stages in the same level run at the same time on one frozen snapshot of the URS, technical specification and decision register. A code-only gate after each level checks the results and pauses only while a one-way or high-impact decision needs you on **Decisions**. Each stage can also start from the frozen URS alone and uses accepted earlier drafts when they are available. These are planning documents: no external Jira/repository writes, code execution or actual test execution occurs. All QA results remain **Not run**. Implementation tasks carry dependencies, write scopes and checks. Their task manifest is the contract for an external coordinator and tester.
10. **Technical spec**, **Implementation tasks**, **QA**, **Documentation** and **Support handoff** open in the same live document editor as Draft URS: the stage agent on the left, and on the right an editable Word page in that stage's controlled form. Edit the summary, narrative sections, item table and assumptions in place, then **Save** to record a new stage revision. Requirement traceability is recomputed from the requirement IDs each row cites. Switch to **Structured editor** for field-by-field editing of the same draft, including TR links, rationale, dependencies, write scope and checks. Design and Backlog keep the plain form editor.
11. Export the current saved draft or a preserved baseline to Word, PDF or JSON. Download completed files from **Review & export**. Stages with a controlled form export the saved stage draft to Word, PDF or JSON from the toolbar's export menu.

### Editing the controlled URS in Microsoft Word

Open **Review & export** and choose **Edit in Word**. The application creates one editable `URS-working-copy.docx` for the project and opens it in Microsoft Word. Edit the cover fields, approver names and titles, narrative sections, standards, requirement tables, definitions, references, or version history, then save the file in Word. Return to the application and choose **Sync changes from Word**. The saved Word content becomes a new immutable URS revision, existing requirement IDs and internal traceability are retained, and downstream drafts are marked for review.

Synchronization is explicit so a partially edited or unsaved Word document cannot silently replace the application record. The application detects saved file changes every few seconds and pauses AI actions until they are synchronized. After synchronization, all new AI prompts use the Word-edited revision. Keep the ten controlled section headings and table headers intact; the sync operation rejects a structurally damaged document. Signature and signing-date cells are never imported because signing remains external.

Changing requirements or source evidence marks downstream work stale. Editing an accepted stage creates a new draft and marks dependent stages stale. Old baselines and artifact versions remain available; stale proposals cannot overwrite a newer revision.

## Architecture

- `frontend/`: React, TypeScript, Vite, Lucide icons and Mermaid previews. Generated `schema.d.ts` comes from FastAPI's OpenAPI schema.
- `backend/workspace/`: FastAPI routes, Pydantic models, SQLite transactions, FTS evidence retrieval, Azure OpenAI generation, persistent job worker and URS document renderer. Parallel agents are split across five modules:
  - `orchestrator.py`: run DAGs, levels and gates, readiness and the task manifest.
  - `scheduler.py`: task states, claims, leases and hooks for an external scheduler.
  - `ontology.py`: the decision register and deterministic arbitration.
  - `verifiers.py`: code checks and requirement lint.
  - `experiments.py`: A/B variants.
- `templates/`: original logo extracted from the supplied PDF and a reconstructed Word template. The deterministic template builder preserves the header, ten URS sections, approval statements, table columns and confidentiality footer. Only the URS form was supplied. The Technical spec, Implementation tasks, QA, Documentation and Support handoff forms in `STAGE_TEMPLATES` reuse its page furniture with placeholder document numbers. `STAGE_TEMPLATES` lives in `backend/workspace/exporter.py` and is mirrored by `stageTemplates` in `frontend/src/main.tsx`. Replace the numbers and table columns when the real controlled forms arrive.
- `data/`: local database, uploads, recordings, exports, generated schema and worker state. It is excluded from Git, as are `.env` and the virtual environment.

The SQLite job queue is drained by a worker with a bounded number of threads (`SDLC_WORKER_CONCURRENCY`, default 3). Tasks declare dependencies and concurrency keys, and each result is written together with its completion in one transaction. Failed requests preserve prior content and expose a manual retry. A rate-limited request (HTTP 429, which Azure never processed) is deferred automatically, and other model tasks pause for the same period. The worker never automatically repeats a model call that completed, and it marks interrupted requests after restart. Verifier failures trigger at most the number of repair attempts shown in the run plan before a run starts. Model name and API key are read only on the server. The model sees bounded, relevant evidence and structured task data; source text cannot grant tool permissions. No arbitrary execution tools are exposed to the model.

Document generation uses python-docx and local LibreOffice conversion. The renderer preserves the supplied controlled form's A4 page size, odd-page document-control header, cover layout, ten numbered sections, approval statements and five approval tables, formal table columns, and confidentiality footer. The contents page is recomputed from rendered section locations until pagination stabilizes, and the Word/PDF files use the same populated document. This avoids dependence on the bundled LibreOffice Python/UNO runtime, which failed to launch on this Mac. It also corrects the stale page numbers in the supplied reference. Re-export from the app after edits to regenerate pagination; the generated contents entries are static rather than Word TOC fields.

Process diagrams are rendered locally with Mermaid CLI and its pinned headless browser. User process labels are escaped and rendered with Mermaid's strict security settings. Non-image attachments appear by title in the document and remain available as original files in the source library; PNG/JPEG attachments are embedded.

Editing in Microsoft Word and synchronizing back covers the URS only; stage deliverables are edited in the application and exported read-only. Formal electronic signatures, authentication, multiple users, cloud deployment, OCR, and live SDLC integrations are outside this prototype. External signing details must be completed by the actual approvers. A regulations checklist is not a regulatory determination.

## Configuration

Copy `.env.example` to `.env` (setup does this when missing). Never commit credentials.

- `AZURE_OPENAI_ENDPOINT`: Azure resource root, such as `https://your-resource.openai.azure.com`.
- `AZURE_OPENAI_API_KEY`: Azure resource API key; keep this value only in `.env` for local development.
- `AZURE_OPENAI_GPT_MODEL`: name of the Azure deployment used for drafting and reviews. The older `AZURE_OPENAI_TEXT_DEPLOYMENT` setting remains supported as a fallback.
- `AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT`: optional deployed transcription model name used for voice answers.
- `AZURE_OPENAI_API_VERSION`: transcription API version; defaults to `2024-02-01`. Text generation uses Azure's `/openai/v1/` API.
- `SDLC_DATA_DIR`: defaults to `data`.
- `SOFFICE_PATH`: optional absolute path to LibreOffice's executable.
- `SDLC_WORKER_CONCURRENCY`: worker threads that run ready tasks in parallel; defaults to `3`. Keep it within your Azure deployment's requests-per-minute and tokens-per-minute quota.
- `SDLC_SCHEDULER_POLICY`: optional `module:function` that picks the next task from the ready candidates, for an external scheduler.
- `SDLC_VERIFIERS`: optional comma-separated modules that register extra code checks with `workspace.verifiers.register`.
- `SDLC_TASK_LEASE_SECONDS` and `SDLC_MAX_DEFERRALS`: the task lease length (default `900`) and the number of automatic 429 deferrals (default `6`).

The deployment name may differ from the underlying model name. Restart `pnpm dev` after changing configuration. **Setup & activity** shows connection readiness, worker status, detailed progress, failed jobs, and a **Test Azure connection** action that sends one short request. API calls send relevant project evidence to your Azure OpenAI resource only when explicitly started. The API uses `store=False` for Responses requests; this is not a claim about all provider retention policies.

For backup, stop the application and copy the entire `data` folder. Copying only the SQLite database omits uploaded evidence and exports. Never expose this local unauthenticated service to a public network.

## Verification

```sh
pnpm test                         # Deterministic API/workflow regression tests
pnpm build                        # TypeScript and production build
pnpm test:e2e                     # Isolated browser journey with deterministic AI
pnpm types                        # Regenerate frontend API types
node scripts/demo.mjs             # Parallel-agent demo on :5180 with a deterministic worker; no Azure calls
.venv/bin/python scripts/verify_exports.py  # Real Word/PDF/JSON + long-table pagination
SDLC_LIVE_TEST=1 pnpm test          # Optional paid Azure OpenAI smoke test
```

Export verification creates only fictional outputs under `data/export-verification`. It needs the same local rendering permissions as running the application. The live test requires a configured Azure endpoint, key, and text deployment; it is deliberately skipped otherwise. Tests use temporary isolated databases and never overwrite user projects.

OpenAPI is available at http://127.0.0.1:8000/docs while running. REST resources cover projects, sources, answers, project chat, URS revisions, proposals, baselines, artifacts, jobs and exports. Mutations use base revisions/versions to reject stale edits. The initial SQLite schema is created automatically; additive schema changes are checked at startup.

The prototype is intended for a small local project corpus. FTS selects a bounded evidence context for model requests; source records and full excerpts remain available in the UI. A larger corpus should add evaluated retrieval before extending this limit.
