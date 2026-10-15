"""How strictly a task's findings are judged (configs/default.json -> review_policy).

mode:
- 'functional' (the default config): a finding fails the task when it means the code doesn't work, doesn't do what
  the task asks, or breaks the contract. Everything else is advisory: it travels with the verdict to the Build page
  and the run report's "Needs a look" for a person to read before release, but doesn't block a merge or reach a
  retry. Repair rounds fix blocking findings inside an attempt, so the bar stays at working code rather than at
  the checker's taste.
- 'strict': every finding fails the task, whatever its kind; also the behavior when review_policy is absent.

What decides a finding's severity is code wherever code can decide it:
- Deterministic gates set their own (build, tests, syntax, test weakening, placeholders, secrets, protected paths
  and out-of-scope writes always block).
- An acceptance criterion the checker finds missing blocks; one it finds untested is advisory (checker.py).
- A contract_violation always blocks: the checker model can say a finding breaks the contract, but it can't then
  wave it through as advisory.
- Otherwise the checker's severity, and when it gives none, gap blocks and the other kinds don't.

new_dependencies ('review' unless set):
- 'block': a task that adds a third-party dependency fails (workspace/code_factory.py sets this for the
  zero-dependency scaffold).
- 'review': an added dependency is advisory, and as-built drift files it against the contract once it merges.
Strict mode blocks either way.
"""

MODES = ('strict', 'functional')
BLOCKING_KINDS = {'gap', 'contract_violation'}
ALWAYS_BLOCKING_KINDS = {'contract_violation'}

def mode(config) -> str:
    value = (config.data.get('review_policy') or {}).get('mode', 'strict')
    if value not in MODES:
        raise ValueError(f"review_policy.mode must be one of {MODES}, not {value!r}")
    return value

def functional(config) -> bool:
    return mode(config) == 'functional'

def dependencies_block(config) -> bool:
    value = (config.data.get('review_policy') or {}).get('new_dependencies', 'review')
    if value not in ('block', 'review'):
        raise ValueError(f"review_policy.new_dependencies must be 'block' or 'review', not {value!r}")
    return value == 'block' or not functional(config)

def classify(config, finding: dict) -> dict:
    """Returns a copy of the finding with severity set to 'blocking' or 'advisory'."""
    f = dict(finding)
    if not functional(config) or f.get('kind') in ALWAYS_BLOCKING_KINDS:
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
            "about. Advisory findings are recorded for a human to read later and do not fail the task. "
            "Use kind \"contract_violation\" only for a real break of the frozen contract or the signed "
            "contract: it always fails the task.")
