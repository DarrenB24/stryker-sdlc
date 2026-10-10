# huangdan/prototype

Danny Huang's demo branch of the Stryker SDLC workspace.

It starts from Simran's `simran/whiteboard` at `0d18c86` (Oct 8, 2026): URS import, Questioning, the Implementation spec built by parallel analysts, and the Code Factory building it on a runnable Node scaffold. This branch adds what's needed to run and demo it on Windows. It is a separate line for demos, not a proposal to merge into `main`.

## Run the demo on Windows

Prerequisites: Python 3.12+, Node 22.12+, and the Claude Code CLI signed in (for the Code Factory).

```bat
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.lock
.venv\Scripts\python -m pip install --no-deps -e .
corepack pnpm@9.15.9 install --frozen-lockfile
copy .env.example .env
```

In `.env`, add `SDLC_FACTORY_BACKEND=claude-cli` and, if `claude` is not on PATH, `CLAUDE_CLI_PATH=<path to claude.exe>`. Then double-click `.windows\start.cmd`, or run `node .windows\dev.mjs`, and open http://127.0.0.1:5173.

On macOS or Linux, use the usual `pnpm setup` and `pnpm dev` instead.

## What the Windows launcher changes

Nothing in the app's code. `.windows/dev.mjs` starts the same three processes as `scripts/dev.mjs` (FastAPI on :8000, the job worker, Vite on :5173) with Windows paths. The worker locks `data/worker.lock` with `fcntl`, which Windows lacks, so `.windows/shims/fcntl.py` provides that one call on the worker's path only.

## What works without Azure OpenAI keys

- Works: creating projects, importing a URS `.docx` word for word (try `Scoops-URS.docx`), editing the URS and tech stack, Decisions, Agent runs, the fictional demo project, and the Code Factory on your Claude login.
- Needs Azure keys in `.env`: Question me, generating the Implementation spec, and the AI chat.
- macOS only: Edit in Word. Word/PDF export needs LibreOffice (`SOFFICE_PATH`).

## Planned next

- A redesigned, modular UI with real page URLs and a consistent design system.
- A structured technical spec (data model, API operations, screens, Given/When/Then criteria) that the Code Factory builds from.
- Spec generation through the Claude CLI when Azure isn't configured.
