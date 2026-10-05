"""How strictly a task's findings are judged (configs/default.json -> review_policy.mode).

- 'strict': every finding fails the task, whatever its kind — the original build-plan
  behavior, and the default when review_policy is absent.
- 'functional': only findings that mean the code doesn't work or doesn't do what the
  task explicitly asked for fail the task. Everything else (style, extra hardening,
  minor scope additions, a new dependency in a project the tasks are building from
  scratch) is recorded as advisory and travels with the verdict, but doesn't block a
  merge. Deterministic failures (build, tests, syntax, out-of-scope writes) always block.

A finding's severity comes from, in order: what the code that produced it set (gates,
scope checks), what the checker model said, and finally its kind.
"""

MODES = ('strict', 'functional')
BLOCKING_KINDS = {'gap', 'contract_violation'}

def mode(config) -> str:
    value = (config.data.get('review_policy') or {}).get('mode', 'strict')
    if value not in MODES:
        raise ValueError(f"review_policy.mode must be one of {MODES}, not {value!r}")
    return value

def functional(config) -> bool:
    return mode(config) == 'functional'

def classify(config, finding: dict) -> dict:
    """Returns a copy of the finding with severity set to 'blocking' or 'advisory'."""
    f = dict(finding)
    if not functional(config):
        f['severity'] = 'blocking'
    elif f.get('severity') not in ('blocking', 'advisory'):
        f['severity'] = 'blocking' if f.get('kind', 'gap') in BLOCKING_KINDS else 'advisory'
    return f

def blocking(findings) -> list:
    return [f for f in findings if f.get('severity', 'blocking') == 'blocking']

def checker_instructions(config) -> str:
    """Appended to the per-task and integration checker prompts."""
    if not functional(config):
        return (" Give every finding a \"severity\": \"blocking\"; any finding at all fails the task, "
                "so report only real defects.")
    return (" Give every finding a \"severity\" of \"blocking\" or \"advisory\". The bar is FUNCTIONAL, "
            "WORKING code that does what the task explicitly asks — not perfect code. Use \"blocking\" "
            "ONLY when the code would not run or load, a behavior the task text explicitly requires is "
            "missing or wrong, or an interface the task had to preserve is broken. Everything else is "
            "\"advisory\": style, naming, extra hardening or validation the task didn't ask for, missing "
            "nice-to-haves, small additions beyond scope, test-file quality, or anything you are unsure "
            "about. Advisory findings are recorded for a human to read later and do not fail the task.")
