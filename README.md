# Local SDLC Workspace

A persistent, single-user requirements workbench with guided discovery, evidence links, a project-aware AI assistant, reviewed AI proposals, immutable baselines, and local Word, PDF, JSON and Markdown exports. Later SDLC stages produce generic, project-specific drafts with requirement traceability. A technical specification derived by parallel analysts connects the user requirements to the build, and a shared decision register keeps agents that run in parallel consistent. Research, design and integration contracts are in [docs/agent-orchestration.md](docs/agent-orchestration.md).

## Start

Prerequisites: Node.js 22.12+ (Node 24 is tested), pnpm, Python 3.12+, and LibreOffice. `pnpm run setup` creates the Python virtual environment, installs the Node dependencies and downloads the headless browser used for diagrams and the browser tests.

```sh
pnpm run setup      # `pnpm setup` is a built-in pnpm command, so `run` is needed
claude auth login   # once, if `claude auth status` does not say "loggedIn": true
pnpm dev
```

Open http://127.0.0.1:5173. The command starts Vite, FastAPI on port 8000, and one background worker. Stop them together with Ctrl-C. Both servers bind only to 127.0.0.1. The app itself has no account or sign-in.

### Windows

`pnpm run setup` runs a bash script, so on Windows set up by hand once (in PowerShell or cmd), then use the same `pnpm` commands:

```bat
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\python -m pip install --no-deps -e .
pnpm install --frozen-lockfile
copy .env.example .env
pnpm dev
```

The scripts find `.venv\Scripts\python.exe` themselves (`scripts/py.mjs`), and the worker's single-instance lock uses `msvcrt` instead of `fcntl`. Claude Code's sandbox runs on macOS and Linux only, so on Windows the coder's test command keeps its allowlist and deny rules but runs unsandboxed. The Windows setup comes from Danny Huang's `huangdan/prototype`; it has not yet been tested end to end on Windows.

Under `pnpm dev`, when `.env` has no `AZURE_OPENAI_API_KEY` (or sets `SDLC_AI_BACKEND=claude-cli`), the AI and the Code Factory run on your own Claude login through the Claude Code CLI, so no API keys are needed (see [Running on your Claude login](#running-on-your-claude-login)). To use Azure OpenAI instead, add its endpoint, API key and deployment names to `.env`.

Without a working AI provider (a signed-in Claude CLI or complete Azure OpenAI configuration), all manual editing, document upload, question capture, baseline review and export functions remain available. The fictional demonstration is deterministic sample data, not a substitute for a live AI response. Nothing silently switches to fake AI responses.

On first launch the **How to use** page walks through every stage of the pipeline in order; it stays in the sidebar. Select **Explore a fictional project**, or **Create your first project**. Every drafting box offers **Try an example** prompts, and an empty box sends the stage's default example (see `frontend/src/prompts.tsx`). To try the whole flow without a live AI, run `pnpm demo` and open http://127.0.0.1:5180. All demonstration identities and content are fictional; formal approver names remain empty.

## Guided flow

The sidebar's main line takes a project from the customer's URS to a running app: **URS → Constraints → Grill-down → Functional spec → Build plan → Build**, followed by **Trace** and **Evals**. Nothing on this path waits for an approval click: you steer by answering questions and editing in place. **Overview** always names the next step, and every page has its own address (`#/p/<project>/<page>`), so the browser's back button, a reload or a shared link return to it.

1. **URS (upload only).** The URS is the customer's approved document, not something drafted here. Upload it as Word, PDF, Markdown or text; `urs_import.py` imports it exactly as written, keeping its own `UR-###` / `NFR-###` numbers, acceptance and measurable criteria, definitions and process steps. Requirements can be lines (`UR-001. The system shall …` followed by `Acceptance: …`) or a table (Markdown or Word). The imported revision is approved, shown read-only, and downloadable as `URS.md`. To change it, upload a new version: grill-down answers stay, and the functional spec is marked out of date.
2. **Constraints (modules).** Each constraint slot (stack, frontend, data storage, auth, deployment, compliance, coding standards, architecture, other) is a folder of Markdown modules in [`constraints/`](constraints/) (or `SDLC_CONSTRAINTS_DIR`). A project picks one module per slot and stores only the pick, so a team adds an option by adding a file, and editing a file updates every project that picked it (and marks its grill-down out of date). A stack module with `scaffold: node-web` or `scaffold: azure-functions` in its header makes the Code Factory start from the runnable scaffold in `templates/node-web` or `templates/azure-functions`; any other stack starts from an empty repository. Skipping the page uses the Node web app modules. The chosen modules and the architecture diagram are committed to the build as `docs/ARCHITECTURE.md`.
   - **Sets** (`constraints/sets/<set>.md`) pick every slot at once and are the big cards at the top of the page: **Node.js web app** (the default) and **Azure event-driven platform** (Azure Functions, Service Bus, Cosmos DB, Entra ID, Teams cards, Bicep). Pick a set, then adjust any slot under it. A set's header names a module per slot.
   - **The architecture module decides the kind of system.** `designer: platform` in its header swaps the interface agent, which lays out web screens, for the platform agent, which lays out triggers, functions, what they read and write, and failure handling (stored in the spec's screens, shown as platform components). Its `prompt.<blank>:` lines fill the blanks of the functional-spec and build-plan prompts that differ by kind of system (`constraints.PROMPT_BLANKS`); a blank it leaves out keeps the web app's wording.
3. **Grill-down.** One interview pass over the URS (the `simran/whiteboard` questioning flow): up to twelve questions, each with 2–4 options and a recommended answer, shown together and answered in any order with one click or your own text. It checks the URS, the constraints and earlier answers first and never asks the same thing twice.
   - **Each answer** becomes a binding decision in the decision register. **Accept all recommended** answers every open question in one click.
   - **Ask more questions** runs another pass for whatever is still unsettled. Changing the URS or the constraints offers to ask again.
4. **Functional spec.** What the grill-down produces: what the system will do to meet the URS. Features (`FEAT-##`) and functional requirements (`FR-###`, numbered by code) with Given/When/Then acceptance criteria, each traced to its URs, plus the data model, the API operations and the screens. Writing it settles the grill-down: open questions take their recommended answer. It is accepted as it is written; edit, add or delete a requirement in place, or ask the AI to rewrite it. A detail the writer would otherwise guess comes back to grill-down as a question. Download it as `FUNCTIONAL_SPEC.md`; the build also commits it as `docs/FUNCTIONAL_SPEC.md`, which no task may change.
5. **Build.** One click plans implementation tasks from the functional spec. On the scaffold, each task is a vertical feature slice with an API route, a UI module and tests, in files no other task touches. Parallel coding agents then build them: each task is implemented, tested by a blind test author, checked, and merged. On the Node scaffold, the whole suite (`node --test`) is every task's test gate and runs again when the task merges and at each integration check, so a feature that breaks another feature's tests does not merge.
   - **Contract first:** a task that depends on another starts as soon as that task's plan has frozen the interface it builds on, not when it merges. The two are written at the same time. The dependent then waits, shown as *waiting for … to merge*, and is checked on top of the merged code. A waiting task doesn't use one of the parallel slots.
   - **Repair rounds:** when a check fails, the attempt isn't thrown away. The checker decides whether the code or the test is wrong. The coder fixes code faults in the same worktree and can run the tests itself, in Claude Code's sandbox (no network, writes only inside its worktree); the blind test author rewrites a wrong test. Up to two rounds run before the attempt counts as failed, and a retry reuses the frozen plan. A task that fails the same way twice in a row goes to a human instead of trying a third time.
   - **Checks a test run can't see:** a removed, skipped or weakened test (including another feature's), an unimplemented placeholder left in the code, a committed secret, and changes to the spec documents (`docs/CONTRACT.md`, `docs/FUNCTIONAL_SPEC.md`, `docs/ARCHITECTURE.md`), CI workflows or agent instructions all block a task. Under the default review policy (`functional`), a TODO note or a new third-party dependency is shown as advisory; under `strict` it blocks too.
   - **Merge failures retry:** when a task's tests fail together with work merged meanwhile, it goes back as a failed attempt with that output, starting from the latest merged code. Every merged commit carries `Task:`, `Attempt:`, `Requirements:` and `Implementer:` trailers.
   - **Traceability and run report:** the Build page downloads `TRACE.md` and `trace.csv`, which trace each requirement through its functional requirement and task to the merged commit, the tests it added and the checker's verdict, listing the gaps. `RUN-REPORT.md` gives each task's attempts, repair rounds, agent calls and tokens. It also shows how long the build took and how many agents worked at once on average, tokens per agent role, how many input tokens were cached prompt reads, and which model and Claude Code version ran, and lists the merged tasks with advisory notes under **Needs a look**. `GET /api/projects/<id>/run-report` returns the same as JSON, described by [`schemas/run-report.schema.json`](schemas/run-report.schema.json) (regenerated by `npm run types`). `python -m evals.metrics … --log evals/RUNLOG.md --human-minutes N` adds a run to the cross-run log, with its cached tokens and any hands-on human minutes.

   - **Request a change:** once something has merged, describe a change on the Build page. It is recorded as your decision and built into the existing app as one more task, with tests, without planning everything again; a later spec rewrite or re-plan keeps it because it is a binding decision.

   **Live preview** starts the merged app in the page; you can also open it in a new tab or in VS Code. Stopping it stops everything it started, and a preview still running after the workspace restarted is found again and shown. **Run again** reuses the plan. **Re-plan & rebuild** plans again from the current functional spec, starting from a fresh scaffold; the previous run is kept beside it.

The full controlled SDLC (Technical spec, Design, Backlog, Implementation tasks, QA, Documentation, Support handoff, Decisions and Agent runs) stays available under **Full SDLC** in the sidebar.

### Starting from an existing codebase

Choose **Existing codebase** in the New project dialog to change an app that already exists. A **Codebase** step comes before the URS (`backend/workspace/codebase.py`, `frontend/src/codebase.tsx`).

1. **Import.** A git URL (cloned with your own git credentials; https, ssh or git only, and a token in the URL is never stored), an absolute folder path on this machine, or a zip. The code is copied into the project's own repository; the original is never changed. From a git folder only committed work comes across; a plain folder or a zip becomes one commit. Vendored and generated folders (`node_modules`, `.venv`, `dist`, …) are left out, and imports over `SDLC_CODEBASE_MAX_MB` (200) or `SDLC_CODEBASE_MAX_FILES` (20000) are refused.
2. **Confirm the commands.** The install, build, test and start commands are read from the code's own files (Node, Python, Maven/Gradle, Go, Rust, .NET), each with the file that suggested it. Nothing of the repository's runs until you confirm or correct them.
3. **Run the baseline.** Installs once with the network, then runs the test command three times without it where the machine can enforce that (macOS `sandbox-exec`, Linux `unshare`; local connections stay allowed). Known failures and flaky tests are recorded; a failing suite is not refused. The commands run without this workspace's keys, tokens or secrets.
4. **Analyze.** The AI reads the code (on a Claude login, a read-only agent with Read/Glob/Grep in the repository; on Azure, excerpts of the files that say most) and maps its modules, interfaces, data, integrations and risks. It proposes as-is requirements, each citing the lines it was read from; a citation that does not hold is dropped and its requirement marked as an assumption. The code map becomes evidence every agent reads, with the rule that the code is a baseline to change.
5. **Add to the URS.** Untick any proposed requirement that is wrong and add the rest: they become approved **Baseline** requirements. A URS uploaded afterwards adds the changes after them; an uploaded requirement whose number a baseline requirement holds gets the next free number and shows its document number.

5b. **Confirm the codebase contract.** What the agents treat as settled, clause by clause, each saying where it came from: **read from the files** exactly (`backend/workspace/codefacts.py`: frameworks and versions from the manifests, lint and format settings, where tests live, HTTP routes, data models, environment variables and protected files, each with its file and line; comments and untracked files are ignored), **from the baseline tests**, **the team's own docs** quoted verbatim (`CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`, …), or the **AI reading** (intent, architecture, conventions), whose references are checked against the code and marked when none held. Open questions the code cannot answer come to you. Sections: what the code is for, stack, conventions, what must keep working, and changes. The first, second and fourth must be confirmed before anything is built or planned; edit or remove any clause, or add your own. A new analysis or baseline keeps what you confirmed or wrote, and anything new comes back as proposed (`backend/workspace/contract.py`). The contract shows on every later page and every agent reads it.
6. **Constraints and the rest of the flow.** The code settles the stack and the architecture, so the Constraints page can be skipped (**Start the grill-down**); modules saved there add rules and never replace the code with a starter app. Grill-down and the functional spec run as usual.
7. **Build the changes.** The build needs the baseline. The build planner sees the real files and plans tasks only for the changes (an FR serving only baseline requirements gets no task), with write scopes on existing paths. The Code Factory builds on a branch of its own, `sdlc/<system name>`, made from the imported commit; the imported branch never moves. The project's own test command is every task's regression gate, at each merge and integration check, run offline and without workspace secrets through `backend/workspace/suite_runner.py`: tests that already failed at the baseline may fail again, nothing else may. (A baseline whose install failed, or a red baseline whose failing tests can't be named from the output, isn't used as the gate; each task names its own test command.) Each task's worktree links the dependencies the baseline installed (`node_modules`, `.venv`), and those links are never committed. A task that changes the dependency files (a manifest or lockfile) gets its own install in its worktree, with the network, before its tests; the shared install is left as it is. **Re-plan & rebuild** sets the earlier work aside on a `…-previous-<time>` branch and starts again from the imported commit; the import stays. The live preview runs the confirmed start command, which has to listen on `PORT`.
7b. **Or describe a change.** For a change that needs no new spec, use **Describe a change** on the Build page: an agent reads the code and plans the smallest change within the contract (files to change and why, new files, acceptance criteria, which clauses it keeps or changes, risks, questions). The plan is checked against the repository before you see it: a file that does not exist is dropped, a protected file or a clause the contract does not have is flagged. Answer its questions or revise the wording; **Approve and build** adds it to the contract and builds it as one task allowed to touch only the files the plan names (`backend/workspace/codechanges.py`).
8. **Take the changes back.** The Build page lists the commits and changed files against the imported commit. **Download the patch** (`git am`) works for any import. For a git repository on this machine, **Add the branch to your repository** fetches the branch into it: the folder's checked-out branch and files are not touched, and a branch there with other work on it is left alone. **Push the branch** sends it to the codebase's git host (the URL a git import came from, or the `origin` of the local repository a folder came from) with your own git credentials, after you confirm: only the work branch, never force-pushed, so a branch on the host with other work on it is left alone. Then **Open a pull request**: with the GitHub CLI (`gh`) signed in, the workspace opens it into the imported branch with a description written from the URS changes, the merged tasks and the test gate; otherwise the button opens the host's own new-pull-request form (GitHub, GitLab, Bitbucket, Azure DevOps). With `gh`, **Check review comments** lists the pull request's comments and inline review comments; **Build this change** turns one into a change request built into the branch, and pushing again updates the pull request (`backend/workspace/hosting.py`).

### Full SDLC

1. Create a project with the system name/version, work ID and author.
2. The Full SDLC documents use the uploaded URS. The URS drafting studio is no longer on the main line but still works: describe the system in the conversational drafting box, dictate instructions through Azure transcription, upload source files, or paste meeting transcripts and notes. Text-based PDF, DOCX, TXT and Markdown are extracted locally with page/paragraph references. PNG/JPEG files remain available as attachments. The upload area accepts multiple files and drag-and-drop; each confirmed source can be included in or excluded from the next AI request. Maximum upload size is 25 MB; OCR is not included.
3. Generate the first draft from the prompt and confirmed project context. The result opens in the editable document workspace. Review and edit it there, then use **Save & approve** or choose **Save as draft** from the adjacent menu. Dictated prompt text is returned to the drafting box for correction before it is sent to the model.
4. Record or upload interview answers as additional context when needed. Correct and confirm each transcript before it becomes reusable evidence. Retained audio can be deleted after transcription while keeping the corrected transcript. Both dictation and audio evidence require an Azure OpenAI transcription deployment.
5. Edit individual requirements or any other URS section directly in the document workspace or its **Structured editor** view. Reopen the collapsed drafting chat for focused AI changes at any time. Chat history is saved with the project, and new requirement IDs are issued by the application and stay stable after edits and reordering.
6. For an AI consistency review, start a **Spec review panel** run on **Agent runs**: independent critics rank findings and ask at most five questions. Rule-based completeness checks always run locally.
7. Approve the reviewed URS to make that revision the input for downstream drafting. Word/PDF signature and signing-date fields remain empty.
8. Open **Technical spec** and generate it. Four analysts work in parallel on a frozen snapshot of the approved URS, one per concern group: functional and data, integrations, security and compliance, and quality and operations. They derive technical requirements (`TR-###`) traced to UR/NFR parents. A requirement no user stated but the system needs is marked *derived* and carries a rationale. Code merges their work, keeps TR IDs stable and reports lost steps: requirements with no technical requirement yet. Choices only you can make appear beside the document, together with at most five clarification questions. Answers become binding decisions. Use **Review with critics** and **Refine with my answers** until the readiness gates pass, then accept the specification.
9. Generate and edit Design, Backlog, Implementation tasks, QA, Documentation, and Support handoff in the order that fits the project, or run them together from **Agent runs**. In a run, stages in the same level run at the same time on one frozen snapshot of the URS, technical specification and decision register. A code-only gate after each level checks the results and pauses only while a one-way or high-impact decision raised by that run needs you on **Decisions**, and only when a later level depends on it. A single-stage Generate never pauses; open decisions stay listed on readiness. Every failing readiness gate on **Overview** has a way forward: an AI fix (for example, a refine focused on the lost steps) or a link to where you decide. Accepted earlier work is used when available. These stages produce documents only: Jira output is exported for synchronization, but they make no external Jira or repository writes and run no code or tests, so all QA results remain **Not run**. Code is built by the **Build** stage of the guided flow. Implementation tasks carry dependencies, write scopes and checks, and their task manifest is what the Code Factory reads.
10. **Technical spec**, **Implementation tasks**, **QA**, **Documentation**, and **Support handoff** use a live document editor with an editable controlled-form preview and a structured editor for the same saved draft. The structured editor also covers TR links, rationale, dependencies, write scope and checks.
11. Export the current saved URS to Word, PDF or JSON from the document toolbar and download completed files from the same menu. **Markdown** downloads `URS.md` straight away and needs no LibreOffice. Stages with a controlled form export their saved draft to Word, PDF or JSON the same way. The functional spec downloads as `FUNCTIONAL_SPEC.md` from **Functional spec**.

### Editing the controlled URS in Microsoft Word

Open the export menu in the URS document toolbar and choose **Edit in Word**. The application creates one editable `URS-working-copy.docx` for the project and opens it in Microsoft Word. Edit the cover fields, approver names and titles, narrative sections, standards, requirement tables, definitions, references, or version history, then save the file in Word. Return to the same menu and choose **Sync Word changes**. The saved Word content becomes a new immutable URS revision, existing requirement IDs and internal traceability are retained, and downstream drafts are marked for review.

Synchronization is explicit so a partially edited or unsaved Word document cannot silently replace the application record. The application detects saved file changes every few seconds and pauses AI actions until they are synchronized. After synchronization, all new AI prompts use the Word-edited revision. Keep the ten controlled section headings and table headers intact; the sync operation rejects a structurally damaged document. Signature and signing-date cells are never imported because signing remains external.

Changing requirements or source evidence marks downstream work stale. Editing an accepted stage creates a new draft and marks dependent stages stale. Old baselines and artifact versions remain available; stale proposals cannot overwrite a newer revision.

## Architecture

- `frontend/`: React, TypeScript, Vite, Lucide icons and Mermaid previews. Generated `schema.d.ts` comes from FastAPI's OpenAPI schema.
- `backend/workspace/`: FastAPI routes, Pydantic models, SQLite transactions, FTS evidence retrieval, AI generation (Claude CLI or Azure OpenAI), persistent job worker and URS document renderer. The Full SDLC's parallel agents are split across five modules:
  - `orchestrator.py`: run DAGs, levels and gates, readiness and the task manifest.
  - `scheduler.py`: task states, claims, leases and hooks for an external scheduler.
  - `ontology.py`: the decision register and deterministic arbitration.
  - `verifiers.py`: code checks and requirement lint.
  - `experiments.py`: A/B variants.

  Other modules include:
  - `flow.py`: the guided flow (one-pass grill-down, the auto-accepted functional spec and build plan). `constraints.py` reads the constraint module files; `urs_import.py` imports an uploaded URS verbatim. `preview.py` runs the built app for the live preview.
  - `specdocs.py`: the Markdown the agents share (`docs/ARCHITECTURE.md`, `docs/FUNCTIONAL_SPEC.md`), committed into the build's repository.
  - `markdown_api.py`: the URS and the functional spec as Markdown downloads (`URS.md`, `FUNCTIONAL_SPEC.md`), plus `ARCHITECTURE.md`, the trace and the run report.
  - `code_factory.py`: starts and reports on a build; `codebase.py`: the existing-codebase import, baseline and branch; `trace.py`: the trace and run report.
- `backend/factory/`: the Code Factory itself: the scheduler, task workers, git worktrees, merge queue, gates, integration checks and recovery. Its limits are in `backend/factory/configs/default.json`.
- `evals/`: the evaluator that scores a built app against a URS (`evals/EVALUATOR.md`), the sample URSs and rubrics (`evals/samples/`, `evals/golden/`), and the run data and logs (`evals/runs/`, `evals/RUNLOG.md`, `evals/BASELINES.md`).
- `constraints/`: the constraint modules and sets. `docs/`: design notes and the final report. `backend/tests/`: the regression tests run by `pnpm test`.
- `templates/node-web/` and `templates/azure-functions/`: the runnable starter apps the Code Factory builds into, chosen by the stack module's `scaffold:`. `scripts/fixture_factory.py` and `scripts/fixture_app/` are the demo's scripted factory agents and the feature slices they write (`SDLC_FACTORY_BACKEND=fixture`).
- `templates/` also holds the original logo extracted from the supplied PDF and a reconstructed Word template. The deterministic template builder preserves the header, ten URS sections, approval statements, table columns and confidentiality footer. Only the URS form was supplied. The Technical spec, Implementation tasks, QA, Documentation and Support handoff forms in `STAGE_TEMPLATES` reuse its page furniture with placeholder document numbers. `STAGE_TEMPLATES` lives in `backend/workspace/exporter.py` and is mirrored by `stageTemplates` in `frontend/src/main.tsx`. Replace the numbers and table columns when the real controlled forms arrive.
- `data/`: local database, uploads, recordings, exports, generated schema and worker state. It is excluded from Git, as are `.env` and the virtual environment.

The SQLite job queue is drained by a worker with a bounded number of threads (`SDLC_WORKER_CONCURRENCY`, default 3). Tasks declare dependencies and concurrency keys, and each result is written together with its completion in one transaction. Failed requests preserve prior content and expose a manual retry. A rate-limited request (HTTP 429, which Azure never processed) is deferred automatically, and other model tasks pause for the same period. The worker never automatically repeats a model call that completed, and it marks interrupted requests after restart. Verifier failures trigger at most the number of repair attempts shown in the run plan before a run starts. Model name and API key are read only on the server. The model sees bounded, relevant evidence and structured task data; source text cannot grant tool permissions. The workspace's model calls get no execution tools; what the Code Factory's agents may run is described under [Running on your Claude login](#running-on-your-claude-login).

Document generation uses python-docx and local LibreOffice conversion. The renderer preserves the supplied controlled form's A4 page size, odd-page document-control header, cover layout, ten numbered sections, approval statements and five approval tables, formal table columns, and confidentiality footer. The contents page is recomputed from rendered section locations until pagination stabilizes, and the Word/PDF files use the same populated document. This avoids dependence on the bundled LibreOffice Python/UNO runtime, which proved unreliable in development. It also corrects the stale page numbers in the supplied reference. Re-export from the app after edits to regenerate pagination; the generated contents entries are static rather than Word TOC fields.

Process diagrams are rendered locally with Mermaid CLI and its pinned headless browser. User process labels are escaped and rendered with Mermaid's strict security settings. Non-image attachments appear by title in the document and remain available as original files in the source library; PNG/JPEG attachments are embedded.

Editing in Microsoft Word and synchronizing back covers the URS and the stage documents with a controlled form. Formal electronic signatures, authentication, multiple users, cloud deployment, OCR, and live SDLC integrations are outside this prototype. External signing details must be completed by the actual approvers. A regulations checklist is not a regulatory determination.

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

- **What runs on Claude:** the workspace AI (URS drafting, the grill-down, the technical analysts, every stage) through `claude -p` with no tools (codebase analysis gets read-only `Read`, `Glob` and `Grep`), and the Code Factory roles through `claude -p` with only the file tools each role needs, inside its worktree; the coder may also run its task's test command, in Claude Code's sandbox, and no other shell command. Skills, MCP servers and your settings are not loaded, and Anthropic API keys in the environment are not passed on, so every call bills your Claude login. `pnpm dev` runs both on Sonnet, except the factory's checker roles, which use Haiku. Change them with `SDLC_AI_MODEL`, `SDLC_FACTORY_MODEL` and `SDLC_FACTORY_CHECKER_MODEL`, or under **Build settings** on the **Setup & activity** page, whose saved values take precedence.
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
pnpm test:e2e:flow                # Guided flow journey: URS → grill-down → functional spec → build → uses the built app in the preview
pnpm test:e2e:codebase            # Existing codebase journey: import a git folder → baseline → analysis → baseline URS → change URS → spec → build on a branch → branch added back
pnpm types                        # Regenerate frontend API types
node scripts/demo.mjs             # Demo on :5180 with deterministic AI and scripted factory agents that build a real app; no paid calls
SDLC_FACTORY_BACKEND=claude-cli node scripts/demo.mjs  # Same demo, but real Claude Code agents build the app
.venv/bin/python scripts/verify_exports.py  # Real Word/PDF/JSON + long-table pagination
SDLC_LIVE_TEST=1 pnpm test          # Optional paid Azure OpenAI smoke test
```

The browser journeys use ports 8021/5190, 8031/5195 and 8041/5196, or the next free ones when another service holds them (`SDLC_E2E_API_PORT` / `SDLC_E2E_WEB_PORT` pick others). They use `PUPPETEER_EXECUTABLE_PATH` when set, else the headless Chrome from `pnpm run setup` (macOS and Linux), else an installed Chrome or Chromium; on Windows, set `PUPPETEER_EXECUTABLE_PATH`. Export verification creates only fictional outputs under `data/export-verification`. It needs the same local rendering permissions as running the application. The live test requires a configured Azure endpoint, key, and text deployment; it is deliberately skipped otherwise. Tests use temporary isolated databases and never overwrite user projects.

OpenAPI is available at http://127.0.0.1:8000/docs while running. REST resources cover projects, sources, answers, project chat, URS revisions, proposals, baselines, artifacts, jobs and exports. Mutations use base revisions/versions to reject stale edits. The initial SQLite schema is created automatically; additive schema changes are checked at startup.

The prototype is intended for a small local project corpus. FTS selects a bounded evidence context for model requests; source records and full excerpts remain available in the UI. A larger corpus should add evaluated retrieval before extending this limit.

