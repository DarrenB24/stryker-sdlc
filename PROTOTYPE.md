# huangdan/prototype

Danny Huang's demo branch of the Stryker SDLC workspace. It starts from Simran's `simran/whiteboard`
(`0d18c86`, Oct 8, 2026) and adds three things:

1. **A redesigned interface in Stryker's colours** (black, gold `#FFB500`, teal `#4C7D7A`, warm greys), in light and dark.
2. **A structured implementation spec** that coding agents can build from, not just prose.
3. **Claude instead of Azure**: questioning and the spec can run on your Claude Code login.

It is a separate line for demos, not a proposal to merge into `main`.

## The new interface

`frontend/src/app/` replaces the single 148 KB component with one file per page:

| Page | What it does |
|---|---|
| Overview | The next step to take, the four-step pipeline, counts, open questions, readiness checks and recent activity |
| Requirements | Import a URS `.docx` word for word, or edit the UR and NFR tables, process, definitions, issues and sources. The assistant proposes edits for you to accept |
| Tech stack | Build target and analysis depth as choices, then the stack fields in groups |
| Implementation spec | Tabs for summary, requirements by concern, data model, API, screens, architecture (diagram and Terraform), a URS-to-code traceability matrix, and analyst questions |
| Code Factory | Progress, tasks in build order with findings, questions the factory needs answered, retry and skip |
| Decisions, Agent runs, Settings | The decision register, run graphs with stop, resume and cancel, and connection status with retries |

Every page has a real URL, so the back button and links work. Each button shows its own progress instead of
freezing the whole screen. Every greyed-out AI action says why. The original interface is still at
`/classic.html`; use it for Word round-trip editing and dictation.

## The structured spec

The analysts now produce a contract next to the `TR-###` requirements:

- **Entities** (the data model): fields with types, written by the functional analyst.
- **API operations** (`OP-###`): method, path, request, response, errors and roles, written by the integration analyst.
- **Screens** (`SCR-###`): route, roles, elements, the operations each screen calls, and empty, loading and error states, written by the interface analyst.

Each entry traces to the TRs it realises. OP and SCR numbers stay the same across versions. Acceptance criteria
must be `Given … When … Then …` lines, and the analysts repair their output until they are. The Code Factory
builds in dependency order (data, then API, then screens). Each task carries the part of the contract it must
build, and the shared context carries the architecture diagram. See `docs/agent-orchestration.md`.

## Run the demo on Windows

Prerequisites: Python 3.12+, Node 22.12+, and the Claude Code CLI signed in (`claude`, then `/login`).

```bat
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\python -m pip install --no-deps -e .
corepack pnpm@9.15.9 install --frozen-lockfile
copy .env.example .env
```

Add these lines to `.env` (add `CLAUDE_CLI_PATH=<path to claude.exe>` if `claude` is not on PATH):

```
SDLC_AI_BACKEND=claude-cli
SDLC_FACTORY_BACKEND=claude-cli
```

Then double-click `.windows\start.cmd` (or run `node .windows\dev.mjs`) and open http://127.0.0.1:5173.
On macOS or Linux, use `pnpm setup` and `pnpm dev`.

The Windows launcher starts the same three processes as `scripts/dev.mjs` (API, worker, Vite). The worker's
single-instance lock uses `fcntl`, which Windows lacks, so `.windows/shims/fcntl.py` stands in for that one call.

## Tests

```bat
set PYTHONPATH=.windows\shims;backend
.venv\Scripts\python -m pytest backend/tests -q
```

On Windows, 196 tests pass. 29 fail exactly as they do on untouched `simran/whiteboard`: shell-path, Word-launch
and file-encoding issues that are specific to Windows. `backend/tests/test_structured_spec.py` covers the new
contract, the Given/When/Then check, lite-rigor routing, the factory's contract slices and the Claude backend.
No test calls a real model or the real CLI.

## Known limits

- If a build task fails, the tasks that depend on it wait. Retry it, or skip it from the Code Factory page.
- `scripts/e2e.mjs` targets the old interface.
- Settings shows the Claude backend as connected when the CLI is installed, even if it is not signed in. The first AI request then fails with "Not logged in".
