"""
multi_agent_harness.py — a minimal agentic coding harness with an orchestrator
that fans work out to parallel sub-agents. Works with Anthropic or OpenAI.

    pip install anthropic openai
    export ANTHROPIC_API_KEY=...   # and/or OPENAI_API_KEY=...
    python multi_agent_harness.py --workspace ./myrepo \
        --task "Add input validation to the API handlers and write tests"

Per-role providers/models are set in ROLES below, so you can mix vendors
(e.g. an Anthropic orchestrator with OpenAI workers).

Kept verbatim as the starting-point reference named in the coding-factory
build plan (Sep 24, 2026). Not imported by the factory package: Phase 0
reuses its shapes (ToolCall, per-role backend, tool registry) but replaces
its prompt-based controls with enforcement in code, and its provider set
with the Azure OpenAI deployment already configured for this project
(see ../provider.py).
"""

import argparse
import asyncio
import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

WORKSPACE = Path(".").resolve()
MAX_PARALLEL = 4                     # cap on concurrent sub-agents
_sem = asyncio.Semaphore(MAX_PARALLEL)


# ─────────────────────────── Tools ───────────────────────────
# Each tool = JSON schema (what the model sees) + a Python function (what runs).

def _safe(path: str) -> Path:
    p = (WORKSPACE / path).resolve()
    if not p.is_relative_to(WORKSPACE):
        raise ValueError(f"path escapes workspace: {path}")
    return p

def read_file(path: str) -> str:
    return _safe(path).read_text()[:50_000]

def write_file(path: str, content: str) -> str:
    p = _safe(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return f"wrote {len(content)} chars to {path}"

def list_files(path: str = ".") -> str:
    root = _safe(path)
    files = [str(f.relative_to(WORKSPACE)) for f in root.rglob("*")
             if f.is_file() and ".git" not in f.parts]
    return "\n".join(sorted(files)[:500])

def run_command(command: str) -> str:
    # Permission gate: this is where a real harness asks the user or checks an allowlist.
    blocked = ("rm -rf /", "sudo ", "curl ", "wget ")
    if any(b in command for b in blocked):
        return "ERROR: command blocked by policy"
    r = subprocess.run(command, shell=True, cwd=WORKSPACE,
                       capture_output=True, text=True, timeout=120)
    return f"exit={r.returncode}\n{r.stdout[-8000:]}\n{r.stderr[-4000:]}"

TOOLS = {
    "read_file": (read_file, "Read a file in the workspace.",
                  {"type": "object", "properties": {"path": {"type": "string"}},
                   "required": ["path"]}),
    "write_file": (write_file, "Create or overwrite a file.",
                   {"type": "object", "properties": {"path": {"type": "string"},
                    "content": {"type": "string"}}, "required": ["path", "content"]}),
    "list_files": (list_files, "List files under a directory.",
                   {"type": "object", "properties": {"path": {"type": "string"}}}),
    "run_command": (run_command, "Run a shell command (tests, linters, grep).",
                    {"type": "object", "properties": {"command": {"type": "string"}},
                     "required": ["command"]}),
}

# The orchestrator's special tool: spawn sub-agents in parallel.
DELEGATE_SCHEMA = {
    "type": "object",
    "properties": {"assignments": {"type": "array", "items": {
        "type": "object",
        "properties": {"role": {"type": "string", "enum": ["explorer", "coder", "reviewer"]},
                       "task": {"type": "string"}},
        "required": ["role", "task"]}}},
    "required": ["assignments"],
}


# ─────────────────────────── Backends ───────────────────────────
# Each backend owns its own message history, because the two APIs format
# tool calls and tool results differently.

@dataclass
class ToolCall:
    id: str
    name: str
    args: dict

class AnthropicBackend:
    def __init__(self, model, system):
        from anthropic import AsyncAnthropic
        self.client, self.model, self.system = AsyncAnthropic(), model, system
        self.messages = []

    def add_user(self, text):
        self.messages.append({"role": "user", "content": text})

    async def step(self, tools):
        resp = await self.client.messages.create(
            model=self.model, max_tokens=8000, system=self.system,
            tools=[{"name": n, "description": d, "input_schema": s} for n, d, s in tools],
            messages=self.messages)
        self.messages.append({"role": "assistant", "content": resp.content})
        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [ToolCall(b.id, b.name, b.input) for b in resp.content if b.type == "tool_use"]
        return text, calls

    def add_tool_results(self, results):  # results: [(id, output, is_error)]
        self.messages.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": i, "content": out, "is_error": err}
            for i, out, err in results]})

class OpenAIBackend:
    def __init__(self, model, system):
        from openai import AsyncOpenAI
        self.client, self.model = AsyncOpenAI(), model
        self.messages = [{"role": "system", "content": system}]

    def add_user(self, text):
        self.messages.append({"role": "user", "content": text})

    async def step(self, tools):
        resp = await self.client.chat.completions.create(
            model=self.model, messages=self.messages,
            tools=[{"type": "function", "function": {"name": n, "description": d,
                    "parameters": s}} for n, d, s in tools])
        msg = resp.choices[0].message
        self.messages.append(msg.model_dump(exclude_none=True))
        calls = [ToolCall(tc.id, tc.function.name, json.loads(tc.function.arguments or "{}"))
                 for tc in (msg.tool_calls or [])]
        return msg.content or "", calls

    def add_tool_results(self, results):
        for i, out, _ in results:
            self.messages.append({"role": "tool", "tool_call_id": i, "content": out})

BACKENDS = {"anthropic": AnthropicBackend, "openai": OpenAIBackend}


# ─────────────────────────── Roles ───────────────────────────
# Customize here: which provider/model, which tools, and what instructions each role gets.

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4.1")  # set to whatever model you use

ROLES = {
    "orchestrator": dict(
        provider="anthropic", model="claude-opus-5-5",
        tools=["list_files", "read_file", "delegate"],
        system=("You are the lead engineer. Understand the task, break it into "
                "independent sub-tasks, and call `delegate` to run sub-agents in parallel. "
                "Give coders DISJOINT sets of files so they never edit the same file. "
                "After coders finish, delegate a reviewer to run tests. Iterate until done, "
                "then reply with a final summary and no tool calls.")),
    "explorer": dict(
        provider="anthropic", model="claude-haiku-4-5-20251001",
        tools=["list_files", "read_file", "run_command"],
        system="Investigate the codebase read-only. Report concise, specific findings with file paths."),
    "coder": dict(
        provider="anthropic", model="claude-sonnet-5",
        tools=["list_files", "read_file", "write_file", "run_command"],
        system="Implement exactly the assigned change. Only edit files named in your task. Report what you changed."),
    "reviewer": dict(
        provider="openai", model=OPENAI_MODEL,   # a second vendor as an independent check
        tools=["list_files", "read_file", "run_command"],
        system="Review the changes and run the tests. Report failures and concrete fixes. Do not edit files."),
}


# ─────────────────────────── The agent loop ───────────────────────────

async def run_agent(role: str, task: str, max_turns: int = 30, depth: int = 0) -> str:
    cfg = ROLES[role]
    agent = BACKENDS[cfg["provider"]](cfg["model"], cfg["system"])
    tool_specs = [("delegate", "Run sub-agents in parallel; returns each one's report.",
                   DELEGATE_SCHEMA) if n == "delegate" else (n, TOOLS[n][1], TOOLS[n][2])
                  for n in cfg["tools"]]
    agent.add_user(task)
    tag = "  " * depth + f"[{role}]"

    for _ in range(max_turns):
        text, calls = await agent.step(tool_specs)
        if text:
            print(f"{tag} {text[:300]}")
        if not calls:                       # no tool calls → the agent is done
            return text

        async def execute(c: ToolCall):
            print(f"{tag} → {c.name}({json.dumps(c.args)[:120]})")
            try:
                if c.name not in cfg["tools"]:
                    raise PermissionError(f"{role} may not use {c.name}")
                if c.name == "delegate":
                    out = await delegate(c.args["assignments"], depth + 1)
                else:
                    out = await asyncio.to_thread(TOOLS[c.name][0], **c.args)
                return c.id, str(out), False
            except Exception as e:
                return c.id, f"ERROR: {e}", True    # errors go back to the model

        agent.add_tool_results(await asyncio.gather(*(execute(c) for c in calls)))

    return "Stopped: hit max_turns."

async def delegate(assignments, depth):
    async def one(a):
        async with _sem:
            report = await run_agent(a["role"], a["task"], depth=depth)
            return f"## {a['role']}: {a['task'][:80]}\n{report}"
    return "\n\n".join(await asyncio.gather(*(one(a) for a in assignments)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True)
    ap.add_argument("--workspace", default=".")
    args = ap.parse_args()
    WORKSPACE = Path(args.workspace).resolve()
    print(asyncio.run(run_agent("orchestrator", args.task)))
