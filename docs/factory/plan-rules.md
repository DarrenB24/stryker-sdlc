# CLAUDE.md: Coding Factory work

> **Original plan (24 Sep 2026), kept for reference.** The factory that was built in `backend/factory/` differs from it: it runs inside the app, isolates each task in a git worktree, and either owns the tool loop itself (`agent.py`, Azure OpenAI) or delegates to the Claude Code CLI (`provider.py`). It has no Docker sandbox, model proxy, MCP server, factory CLI or benchmark. `backend/factory/TODO.md` tracks its open items. The "build plan" that TODO.md and `config.py` cite (Phases 0–9, safety classes, cohorts) is not this plan: it is the one the factory was first built from, and it was never committed.

> This page was the plan's `CLAUDE.md`. It was moved here so Claude Code does not load rules for a factory that was not built.

> Merge this into the repo-root `CLAUDE.md` (or keep it as `backend/factory/CLAUDE.md`).
> The full phased plan is in `IMPLEMENTATION_PLAN.md` at the repo root for now (P0 moves it to
> `docs/factory/IMPLEMENTATION_PLAN.md`). Read it before starting any phase.

## What we are building

A **coding factory**: a separate service (`backend/factory/`) that takes a frozen release of user stories
exported from the URS Workbench, an application description, and a Git repository, and returns reviewed,
tested branches plus a traceability matrix, an escalation list, and a run report.

The factory **does not implement its own agent loop**. Each agent is an existing CLI coding harness
(primary: **Claude Code headless**, `claude -p --bare --output-format stream-json`, running Claude models
through our model proxy), run inside a Docker sandbox, given tools through our own MCP server
(`factory-tools`), and wrapped by a thin adapter (`backend/factory/harness/claude_code.py`). The workbench
keeps using Azure OpenAI for URS drafting; the factory never reads the workbench's `AZURE_OPENAI_*` settings. The orchestrator, gates, ledger, and traceability are our own deterministic Python code.

## Non-negotiable rules

1. **Two trust zones, never merged.**
   - `backend/workspace/` (existing workbench) stays tool-free: one structured model call per step, the app
     enforces the rules. Do not give it shell, Git, or MCP tools. Do not import `backend/factory/` from it,
     except the thin client in `backend/workspace/factory_client.py`.
   - `backend/factory/` talks to the workbench only through artefacts: `release.yaml` in, `factory_result.json` out.
2. **Agents never hold secrets.** Sandboxes get a per-run, short-lived proxy token (as `ANTHROPIC_AUTH_TOKEN`,
   with `ANTHROPIC_BASE_URL` pointing at the proxy), never the model provider's key or a Git token. All model traffic goes through `backend/factory/proxy/`, which meters tokens.
3. **Agents never push.** Only the control plane pushes, and only to branches matching `factory/*`.
   Nothing ever writes to `main` or the target branch.
4. **Rules are enforced in code, not prompts.** Protected paths, budgets, tool allowlists, and test integrity
   are checked by `gates/` and `sandbox/`, never trusted to the harness or the prompt. Agents edit files with the
   harness's own edit tool, which the MCP server never sees, so protected paths are enforced by **read-only
   mounts** in the sandbox plus the `scope`/`test_integrity` gates, not by MCP policy alone. Claude Code's own
   permission rules and hooks are useful extra layers and trace sources, but never the barrier. Never run the
   harness with `bypassPermissions`, and always use `--bare` so the target repo's `CLAUDE.md`, hooks, and MCP
   config are not loaded.
5. **No silent fallbacks, no fake AI.** If the model provider or the harness is unavailable, the run fails loudly.
   Fake harnesses exist **only** in tests (`backend/tests/factory/fakes/`).
6. **No automatic paid retries beyond the per-story budget.** Over-budget always needs a human click,
   matching the workbench's existing job policy.
7. **Every artefact is a Pydantic model** in `backend/factory/schemas/`. No station passes free text to another.
8. **Every factory commit carries provenance trailers** (`Story-Id`, `Urs-Ids`, `Factory-Run`, `Station`,
   `Model`, `Prompt-Sha`). The commit helper adds them; never hand-write commit messages in agent code.
9. **Instrumentation first.** Any new station must write trace events and ledger entries from its first commit.
10. **Frozen benchmark data is read-only.** Never edit files under `benchmark/releases/*/frozen/` or
    `benchmark/hidden_tests/`. If a change seems necessary, stop and ask the human.

## Stack and conventions (match the existing app)

- Python 3.12+ (matches `pyproject.toml`), FastAPI, Pydantic v2, SQLite in WAL mode (`data/factory.db`, separate from the workbench DB).
- Frontend: React 19 + Vite. Today the UI is a single `frontend/src/main.tsx` with no router; P5 introduces
  `frontend/src/pages/` (`BuildStage.tsx`, `RunReport.tsx`, ...) behind a minimal view switch.
- Imports: `backend/` is not a package. `pyproject.toml` sets `pythonpath = ["backend"]` and `scripts/dev.mjs` sets
  `PYTHONPATH=backend`, so code imports `workspace.*` and `factory.*`, and CLIs run as `python -m factory.cli`.
- `pnpm dev` (`scripts/dev.mjs`) must also start the factory API (port 8100) and the factory scheduler.
- Tests: `pytest` with fake harness output, under `backend/tests/factory/` next to the existing
  `backend/tests/test_workflow.py`. Real-harness and real-model tests are marked `@pytest.mark.live` and skipped by
  default (marker registered in `pyproject.toml`). Puppeteer e2e uses `scripts/fixture_factory.py`.
- Models: `FACTORY_MODEL_STRONG` defaults to `claude-opus-5` and `FACTORY_MODEL_CHEAP` to `claude-sonnet-5`. The
  model provider is the **Anthropic API directly**; `ANTHROPIC_API_KEY` is read only by the proxy and never enters a
  sandbox. Changing models or provider changes the experiment, so it is a human decision, never a code default.
- Flags: use only the Claude Code flags and environment variables recorded in ADR 0001 for the pinned version;
  check `claude --help` rather than assuming.
- Tooling to install: Docker Desktop and the pinned Claude Code CLI (P0); `ruff` and `pyyaml` via `pyproject.toml` (P1).
  Use the project virtual environment (`.venv/bin/python`).
- Config via environment variables, loaded in `backend/factory/config.py`. Never hard-code endpoints.
- Harness binary versions are **pinned** in `backend/factory/harness/versions.toml`. Do not upgrade without
  re-running `pytest -m live -k harness_contract`.

## How to work on this (for Claude Code)

- Work **one phase at a time** from the plan. Start each phase in plan mode: restate the goal, list the files
  you will touch, and list the tests you will write. Wait for approval before editing.
- Write the tests for a task before the implementation where practical. Each phase lists its tests.
- After each task, run `.venv/bin/python -m pytest backend/tests/factory -q` and `.venv/bin/ruff check backend/factory`.
  Keep both green. For phases that touch `backend/workspace/` (P4.5, P5, P12), also run `pnpm test`.
- Commit per task: `factory(<phase>): <what>`, for example `factory(P4): add run_tests MCP tool`.
- Update `docs/factory/PROGRESS.md` at the end of each phase with what was done, deviations from the plan,
  and open questions.
- If the plan is wrong or ambiguous, write the problem in `PROGRESS.md` and ask. Do not improvise
  architecture changes that affect the trust zones, schemas, or measurement plan.
- Never run the factory against the benchmark repository outside a sandbox container.

## Useful commands

```bash
pnpm dev                                   # workbench + factory
pnpm test                                  # existing workbench tests
.venv/bin/python -m pytest backend/tests/factory -q          # factory unit + integration (fake harness)
.venv/bin/python -m pytest -m live -k harness_contract       # real harness against the tiny fixture repo
PYTHONPATH=backend .venv/bin/python -m factory.cli profile --repo <url> --branch main
PYTHONPATH=backend .venv/bin/python -m factory.cli run --release benchmark/releases/REL-001/frozen/release.yaml --pattern central
PYTHONPATH=backend .venv/bin/python -m factory.cli replay --run RUN-... --story US-014
```
