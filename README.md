# Local SDLC Workspace

A persistent, single-user requirements workbench with guided discovery, evidence links, a project-aware AI assistant, reviewed AI proposals, immutable baselines, and local Word, PDF, JSON and Markdown exports. Later SDLC stages produce generic, project-specific drafts with requirement traceability. A technical specification derived by parallel analysts connects the user requirements to the build, and a shared decision register keeps agents that run in parallel consistent. Research, design and integration contracts are in [docs/agent-orchestration.md](docs/agent-orchestration.md). The grill-down, the signed contract and the change proposals the code sends back are in [docs/iterative-contract.md](docs/iterative-contract.md).

## Start

Prerequisites: Node.js 22.12+ (Node 24 is tested), pnpm, Python 3.12+, and LibreOffice. On this machine the project virtual environment, node dependencies, LibreOffice and diagram browser are installed.

```sh
pnpm setup
claude auth login   # once, if `claude auth status` does not say "loggedIn": true
pnpm dev
```

Open http://127.0.0.1:5173. The command starts Vite, FastAPI on port 8000, and one background worker. Stop them together with Ctrl-C. Both servers bind only to 127.0.0.1. The app itself has no account or sign-in.

### Windows

`pnpm setup` is a bash script, so on Windows set up by hand once (in PowerShell or cmd), then use the same `pnpm` commands:

```bat
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\python -m pip install --no-deps -e .
pnpm install --frozen-lockfile
copy .env.example .env
pnpm dev
```

The scripts find `.venv\Scripts\python.exe` themselves (`scripts/py.mjs`), and the worker's single-instance lock uses `msvcrt` instead of `fcntl`. Claude Code's sandbox runs on macOS and Linux only, so on Windows the coder's test command keeps its allowlist and deny rules but runs unsandboxed. The Windows setup comes from Danny Huang's `huangdan/prototype`; it has not been run on Windows on this branch yet.

With no Azure settings in `.env`, the AI and the Code Factory run on your own Claude login through the Claude Code CLI, so no API keys are needed (see [Running on your Claude login](#running-on-your-claude-login)). To use Azure OpenAI instead, add its endpoint, API key and deployment names to `.env`.

Without a working AI provider (a signed-in Claude CLI or complete Azure OpenAI configuration), all manual editing, document upload, question capture, baseline review and export functions remain available. The fictional demonstration is deterministic sample data, not a substitute for a live AI response. Nothing silently switches to fake AI responses.

On first launch select **Explore a fictional project**, or **Create your first project**. All demonstration identities and content are fictional; formal approver names remain empty.

## Guided flow

The sidebar's main line takes a project from requirements to a running app. Nothing on this path waits for an approval click: you steer by answering questions and editing in place. Signing the contract is optional. **Overview** always names the next step, and every page has its own address (`#/p/<project>/<page>`), so the browser's back button, a reload or a shared link return to it.

1. **Functional spec.** Draft the URS as described below. **Continue to grill-down** saves and approves the spec, including a previewed AI iteration, and starts the first round. Its export menu also downloads the saved spec as `URS.md`.
2. **Constraints.** This is the architecture spec: stack, frontend, storage, auth, deployment, compliance and coding standards, plus the **architecture diagram** (Markdown with a Mermaid flowchart, previewed as you type and downloadable as `ARCHITECTURE.md`). Grill-down does not ask about these choices, user stories respect them, and every coding agent builds within them. The recommended **Node web app** preset is applied automatically if you skip this page. That preset makes the Code Factory start from the runnable, zero-dependency scaffold in `templates/node-web`. With **Custom stack**, the factory starts from an empty repository.
3. **Grill-down.** The AI grills you the way the `grill-me` Claude Code skill does, grounded in the spec and the constraints. It maps what will be built as a design tree and asks in rounds.
   - **Each round** asks the frontier: the questions whose prerequisites are already answered, at most five, highest impact first, each with a recommended answer. A detail with a sensible default isn't asked; the stories record it as an assumption. Each question shows the earlier answers it builds on.
   - **Each answer** becomes a binding decision in the decision register.
   - **The next round** starts when you answer the last question of a round. **Accept all recommended** answers the whole round in one click. Rounds continue until nothing left would change the stories or the code, at most three rounds. **That's enough** skips the remaining questions.
   - **Update the functional spec** sends your answers to the URS assistant, which proposes the edits for you to review.
4. **User stories.** Epics and stories with Given/When/Then acceptance criteria are written from the spec, the constraints and your answers, and accepted as they are produced. Edit, add or delete a story in place, or ask the AI to rewrite the set. A detail the story writer would otherwise guess comes back to grill-down as a question. Download the stories with their acceptance criteria and requirement IDs as `STORIES.md`.
5. **Contract** (optional). Sign what the flow agreed: the spec, the constraints and architecture, the grill-down answers and the stories, rendered as `CONTRACT.md`.
   - **While the signed contract is current:** coding agents make reversible choices inside it on their own, and only changes to it reach you.
   - **Code feedback:** feedback from the code comes back here: factory change requests, escalations, a tester's spec gaps, and drift in the merged code, such as a dependency the constraints don't allow. Inside the contract, the agents settle it themselves. For a change to the contract, you accept it and it updates the functional spec, the stories or the constraints, or you send the code back to the contract as written.
   - **When it goes out of date:** if the spec, the constraints, the stories or a contract decision changes, the page lists what changed and what signing again would change, section by section. The new version records those changes at the top. See [docs/iterative-contract.md](docs/iterative-contract.md).
6. **Build.** One click plans implementation tasks from the stories. On the scaffold, each task is a vertical feature slice with an API route, a UI module and tests, in files no other task touches. Parallel coding agents then build them: each task is implemented, tested by a blind test author, checked, and merged. On the Node scaffold, the whole suite (`node --test`) is every task's test gate and runs again when the task merges and at each integration check, so a feature that breaks another feature's tests does not merge.
   - **Contract first:** a task that depends on another starts as soon as that task's plan has frozen the interface it builds on, not when it merges. The two are written at the same time. The dependent then waits, shown as *waiting for … to merge*, and is checked on top of the merged code. A waiting task doesn't use one of the parallel slots.
   - **Repair rounds:** when a check fails, the attempt isn't thrown away. The checker decides whether the code or the test is wrong. The coder fixes code faults in the same worktree and can run the tests itself, in Claude Code's sandbox (no network, writes only inside its worktree); the blind test author rewrites a wrong test. Up to two rounds run before the attempt counts as failed, and a retry reuses the frozen plan. A task that fails the same way twice in a row goes to a human instead of trying a third time.
   - **Checks a test run can't see:** a removed, skipped or weakened test (including another feature's), an unimplemented placeholder left in the code, a committed secret, and changes to the contract documents or agent instructions all block a task; a TODO note is shown as advisory.
   - **Merge failures retry:** when a task's tests fail together with work merged meanwhile, it goes back as a failed attempt with that output, starting from the latest merged code. Every merged commit carries `Task:`, `Attempt:`, `Requirements:` and `Implementer:` trailers.
   - **Traceability and run report:** the Build page downloads `TRACE.md` and `trace.csv`, which trace each requirement through its story and task to the merged commit, the tests it added and the checker's verdict, listing the gaps. `RUN-REPORT.md` gives each task's attempts, repair rounds, agent calls and tokens. It also shows how long the build took and how many agents worked at once on average, and lists the merged tasks with advisory notes under **Needs a look**.

   - **Control the run:** **Pause** stops new tasks from starting until you **Resume**; running ones finish. A task can be **held** out of the run and released: a running one stops before its next step, once the agent working now finishes, and keeps its plan. Each task shows which of its agents (planner, implementer, test author, checker) is working, and **Run one agent again** re-plans it, rewrites only the code against the last tests, rewrites only the tests for the last code, or checks the last code and tests again.
   - **Request a change:** once something has merged, describe a change on the Build page. It is recorded as your decision and built into the existing app as one more task, with tests, without planning everything again; a later story rewrite or re-plan keeps it because it is a binding decision.

   **Evaluation** shows below the build. **Write & run tests** writes one black-box test file per requirement from the spec and the API the build agreed, without reading the code, and runs them against a fresh copy of the merged app: each requirement is *hit*, *missed* (with the failing output) or *not tested*. **Score UI & backend** has an LLM judge score the source against the criteria in `benchmark/rubric.json`, each with evidence and what would raise it, weighted to a score out of 100 per side. Download both as `EVALUATION.md`.

   **Benchmark.** **Run the baseline benchmark** (welcome screen or **New project**) takes the shared baseline spec in `benchmark/baseline` through every step on its own, answering each grill-down question with its recommended option, then times each step on the Build page: from the spec going in to the last task merging, and each build task. Other prototypes run the same spec and its fixed API, and their apps can be scored by the same acceptance tests. See [benchmark/README.md](benchmark/README.md).

   **Live preview** starts the merged app in the page; you can also open it in a new tab or in VS Code. Stopping it stops everything it started, and a preview still running after the workspace restarted is found again and shown. **Run again** reuses the plan. **Re-plan & rebuild** plans again from the current stories, starting from a fresh scaffold; the previous run is kept beside it.

The full controlled SDLC (Technical spec, Design, Backlog, Implementation tasks, QA, Documentation, Support handoff, Decisions and Agent runs) stays available under **Full SDLC** in the sidebar.

### Full SDLC

1. Create a project with the system name/version, work ID and author.
2. Start in **Functional spec**. Describe the system in the conversational drafting box, dictate instructions through Azure transcription, upload source files, or paste meeting transcripts and notes. Text-based PDF, DOCX, TXT and Markdown are extracted locally with page/paragraph references. PNG/JPEG files remain available as attachments. The upload area accepts multiple files and drag-and-drop; each confirmed source can be included in or excluded from the next AI request. Maximum upload size is 25 MB; OCR is not included.
3. Generate the first draft from the prompt and confirmed project context. The result opens in the editable document workspace. Review and edit it there, then use **Save & approve** or choose **Save as draft** from the adjacent menu. Dictated prompt text is returned to the drafting box for correction before it is sent to the model.
4. Record or upload interview answers as additional context when needed. Correct and confirm each transcript before it becomes reusable evidence. Retained audio can be deleted after transcription while keeping the corrected transcript. Both dictation and audio evidence require an Azure OpenAI transcription deployment.
5. Edit individual requirements or any other URS section directly in the document workspace or its **Structured editor** view. Reopen the collapsed drafting chat for focused AI changes at any time. Chat history is saved with the project, and new requirement IDs are issued by the application and stay stable after edits and reordering.
6. For an AI consistency review, start a **Spec review panel** run on **Agent runs**: independent critics rank findings and ask at most five questions. Rule-based completeness checks always run locally. **Document issues** marks each finding *AI can fix* or *Needs you*. **Fix blocking issues with AI** sends the first kind to the URS chat as a reviewable iteration. Confirm or edit the second kind (cover metadata, standards, reference identifiers, assumptions), or waive one with a recorded reason; a waiver lasts until that text changes. Use an explicit rationale for inapplicable standards.
7. Approve the reviewed URS to make that revision the input for downstream drafting. Word/PDF signature and signing-date fields remain empty.
8. Open **Technical spec** and generate it. Four analysts work in parallel on a frozen snapshot of the approved URS, one per concern group: functional and data, integrations, security and compliance, and quality and operations. They derive technical requirements (`TR-###`) traced to UR/NFR parents. A requirement no user stated but the system needs is marked *derived* and carries a rationale. Code merges their work, keeps TR IDs stable and reports lost steps: requirements with no technical requirement yet. Choices only you can make appear beside the document, together with at most five clarification questions. Answers become binding decisions. Use **Review with critics** and **Refine with my answers** until the readiness gates pass, then accept the specification.
9. Generate and edit Design, Backlog, Implementation tasks, QA, Documentation, and Support handoff in the order that fits the project, or run them together from **Agent runs**. In a run, stages in the same level run at the same time on one frozen snapshot of the URS, technical specification and decision register. A code-only gate after each level checks the results and pauses only while a one-way or high-impact decision raised by that run needs you on **Decisions**, and only when a later level depends on it. A single-stage Generate never pauses; open decisions stay listed on readiness. Every failing readiness gate on **Overview** has a way forward: an AI fix (for example, a refine focused on the lost steps) or a link to where you decide. Accepted earlier work is used when available. These are planning documents: Jira output is exported for synchronization, but no external Jira/repository writes, code execution or actual test execution occurs. All QA results remain **Not run**. Implementation tasks carry dependencies, write scopes and checks. Their task manifest is the contract for an external coordinator and tester.
10. **Technical spec**, **Implementation tasks**, **QA**, **Documentation**, and **Support handoff** use a live document editor with an editable controlled-form preview and a structured editor for the same saved draft. The structured editor also covers TR links, rationale, dependencies, write scope and checks.
11. Export the current saved URS to Word, PDF or JSON from the document toolbar and download completed files from the same menu. **Markdown** downloads `URS.md` straight away and needs no LibreOffice. Stages with a controlled form export their saved draft to Word, PDF or JSON the same way. The user stories download as `STORIES.md` from **User stories**.

### Editing the controlled URS in Microsoft Word

Open the export menu in the URS document toolbar and choose **Edit in Word**. The application creates one editable `URS-working-copy.docx` for the project and opens it in Microsoft Word. Edit the cover fields, approver names and titles, narrative sections, standards, requirement tables, definitions, references, or version history, then save the file in Word. Return to the same menu and choose **Sync Word changes**. The saved Word content becomes a new immutable URS revision, existing requirement IDs and internal traceability are retained, and downstream drafts are marked for review.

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
  - `flow.py`: the guided flow (constraint presets, grill-down rounds, auto-accepted stories and build plans). `preview.py` runs the built app for the live preview.
  - `contract.py`: the optional signed contract over the flow, the agents' autonomy inside it and the change proposals that bring feedback from the code back to the spec (routes in `contract_api.py`).
  - `markdown_api.py`: the functional spec and the user stories as Markdown downloads (`URS.md`, `STORIES.md`), with or without a signed contract.
  - `evaluation.py`: requirement tests (hit or missed) and the rubric scorecard of a build. `benchmark.py`: a spec through the whole flow with no person in the loop, timing every step (routes for both in `evaluation_api.py`).
- `templates/node-web/`: the runnable starter app that the Code Factory builds into for the Node web app preset. `scripts/fixture_factory.py` and `scripts/fixture_app/` are the demo's scripted factory agents and the feature slices they write.
- `templates/`: original logo extracted from the supplied PDF and a reconstructed Word template. The deterministic template builder preserves the header, ten URS sections, approval statements, table columns and confidentiality footer. Only the URS form was supplied. The Technical spec, Implementation tasks, QA, Documentation and Support handoff forms in `STAGE_TEMPLATES` reuse its page furniture with placeholder document numbers. `STAGE_TEMPLATES` lives in `backend/workspace/exporter.py` and is mirrored by `stageTemplates` in `frontend/src/main.tsx`. Replace the numbers and table columns when the real controlled forms arrive.
- `data/`: local database, uploads, recordings, exports, generated schema and worker state. It is excluded from Git, as are `.env` and the virtual environment.

The SQLite job queue is drained by a worker with a bounded number of threads (`SDLC_WORKER_CONCURRENCY`, default 3). Tasks declare dependencies and concurrency keys, and each result is written together with its completion in one transaction. Failed requests preserve prior content and expose a manual retry. A rate-limited request (HTTP 429, which Azure never processed) is deferred automatically, and other model tasks pause for the same period. The worker never automatically repeats a model call that completed, and it marks interrupted requests after restart. Verifier failures trigger at most the number of repair attempts shown in the run plan before a run starts. Model name and API key are read only on the server. The model sees bounded, relevant evidence and structured task data; source text cannot grant tool permissions. No arbitrary execution tools are exposed to the model.

Document generation uses python-docx and local LibreOffice conversion. The renderer preserves the supplied controlled form's A4 page size, odd-page document-control header, cover layout, ten numbered sections, approval statements and five approval tables, formal table columns, and confidentiality footer. The contents page is recomputed from rendered section locations until pagination stabilizes, and the Word/PDF files use the same populated document. This avoids dependence on the bundled LibreOffice Python/UNO runtime, which failed to launch on this Mac. It also corrects the stale page numbers in the supplied reference. Re-export from the app after edits to regenerate pagination; the generated contents entries are static rather than Word TOC fields.

Process diagrams are rendered locally with Mermaid CLI and its pinned headless browser. User process labels are escaped and rendered with Mermaid's strict security settings. Non-image attachments appear by title in the document and remain available as original files in the source library; PNG/JPEG attachments are embedded.

Editing in Microsoft Word and synchronizing back covers the URS only; stage deliverables are edited in the application and exported read-only. Formal electronic signatures, authentication, multiple users, cloud deployment, OCR, and live SDLC integrations are outside this prototype. External signing details must be completed by the actual approvers. A regulations checklist is not a regulatory determination.

### Running on your Claude login

`pnpm dev` runs the whole app on your own Claude account, with no API keys, unless `.env` sets up Azure OpenAI:

```sh
pnpm dev            # Claude when .env has no AZURE_OPENAI_API_KEY (or SDLC_AI_BACKEND=claude-cli)
pnpm dev:claude     # always Claude
pnpm dev:azure      # always Azure OpenAI
pnpm check:claude   # sign-in check, then one real call per AI output format (about a dozen short calls)
pnpm check:claude --factory   # also one tiny run through each Code Factory agent kind
```

This needs the `claude` CLI installed and signed in with `claude auth login` (`claude` on `PATH`, or `CLAUDE_CLI_PATH` set). `pnpm dev` warns at startup when it is not, and **Setup & activity** shows the sign-in and a **Test Claude connection** action.

- **What runs on Claude:** the workspace AI (URS drafting, the grill-down, the technical analysts, every stage) through `claude -p` with no tools, and the Code Factory roles through `claude -p` with only the file tools each role needs, inside its worktree; the coder may also run its task's test command, in Claude Code's sandbox, and no other shell command. Skills, MCP servers and your settings are not loaded, and Anthropic API keys in the environment are not passed on, so every call bills your Claude login. Neither loads your settings or MCP servers. Both default to Sonnet; set `SDLC_AI_MODEL` or `SDLC_FACTORY_MODEL` to change the model.
- **What still needs Azure:** only voice transcription (dictation and audio interviews). Type or paste transcripts instead.
- **Speed:** expect roughly 30–60 seconds per grill-down round and a few minutes for a full URS draft.
- **Usage:** every call counts against your Claude plan.

## Configuration

Copy `.env.example` to `.env` (setup does this when missing). Never commit credentials.

- `AZURE_OPENAI_ENDPOINT`: Azure resource root, such as `https://your-resource.openai.azure.com`.
- `AZURE_OPENAI_API_KEY`: Azure resource API key; keep this value only in `.env` for local development.
- `AZURE_OPENAI_GPT_MODEL`: name of the Azure deployment used for drafting and reviews. The older `AZURE_OPENAI_TEXT_DEPLOYMENT` setting remains supported as a fallback.
- `AZURE_OPENAI_TRANSCRIPTION_DEPLOYMENT`: optional deployed transcription model name used for voice answers.
- `AZURE_OPENAI_API_VERSION`: transcription API version; defaults to `2024-02-01`. Text generation uses Azure's `/openai/v1/` API.
- `SDLC_AI_BACKEND=claude-cli`: run every workspace model call (grill-down, drafting, analysts, stage agents) through the Claude Code CLI instead of Azure OpenAI. `SDLC_AI_MODEL` picks its model, for example `sonnet`, and `CLAUDE_CLI_PATH` points at the executable if `claude` is not on `PATH`. Transcription stays on Azure.
- `SDLC_DATA_DIR`: defaults to `data`.
- `SOFFICE_PATH`: optional absolute path to LibreOffice's executable.
- `SDLC_WORKER_CONCURRENCY`: worker threads that run ready tasks in parallel; defaults to `3`. Keep it within your Azure deployment's requests-per-minute and tokens-per-minute quota.
- `SDLC_SCHEDULER_POLICY`: optional `module:function` that picks the next task from the ready candidates, for an external scheduler.
- `SDLC_VERIFIERS`: optional comma-separated modules that register extra code checks with `workspace.verifiers.register`.
- `SDLC_TASK_LEASE_SECONDS` and `SDLC_MAX_DEFERRALS`: the task lease length (default `900`) and the number of automatic 429 deferrals (default `6`).

The deployment name may differ from the underlying model name. Restart `pnpm dev` after changing configuration. **Setup & activity** shows connection readiness, worker status, detailed progress, failed jobs, and a **Test Azure connection** action that sends one short request (**Test Claude connection** when running on Claude). API calls send relevant project evidence to your Azure OpenAI resource only when explicitly started. The API uses `store=False` for Responses requests; this is not a claim about all provider retention policies.

For backup, stop the application and copy the entire `data` folder. Copying only the SQLite database omits uploaded evidence and exports. Never expose this local unauthenticated service to a public network.

## Verification

```sh
pnpm test                         # Deterministic API/workflow regression tests
pnpm build                        # TypeScript and production build
pnpm test:e2e                     # Isolated browser journey with deterministic AI (full SDLC)
pnpm test:e2e:flow                # Guided flow journey: spec → grill-down → stories → build → uses the built app in the preview
pnpm types                        # Regenerate frontend API types
node scripts/demo.mjs             # Demo on :5180 with deterministic AI and scripted factory agents that build a real app; no paid calls
node scripts/py.mjs scripts/benchmark.py   # Run the baseline benchmark against a running workspace (--api for another port)
node scripts/py.mjs scripts/requirement_tests.py --base-url http://127.0.0.1:3000  # Score any running prototype on the baseline's acceptance tests
SDLC_FACTORY_BACKEND=claude-cli node scripts/demo.mjs  # Same demo, but real Claude Code agents build the app
.venv/bin/python scripts/verify_exports.py  # Real Word/PDF/JSON + long-table pagination
SDLC_LIVE_TEST=1 pnpm test          # Optional paid Azure OpenAI smoke test
```

The browser journeys use ports 8021/5190 and 8031/5195, or the next free ones when another service holds them (`SDLC_E2E_API_PORT` / `SDLC_E2E_WEB_PORT` pick others). They use the headless Chrome from `pnpm setup`, else an installed Chrome or Chromium, or `PUPPETEER_EXECUTABLE_PATH`. Export verification creates only fictional outputs under `data/export-verification`. It needs the same local rendering permissions as running the application. The live test requires a configured Azure endpoint, key, and text deployment; it is deliberately skipped otherwise. Tests use temporary isolated databases and never overwrite user projects.

OpenAPI is available at http://127.0.0.1:8000/docs while running. REST resources cover projects, sources, answers, project chat, URS revisions, proposals, baselines, artifacts, jobs and exports. Mutations use base revisions/versions to reject stale edits. The initial SQLite schema is created automatically; additive schema changes are checked at startup.

The prototype is intended for a small local project corpus. FTS selects a bounded evidence context for model requests; source records and full excerpts remain available in the UI. A larger corpus should add evaluated retrieval before extending this limit.

