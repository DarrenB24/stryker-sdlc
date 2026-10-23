"""Check that the app can run on your Claude login: the Claude Code CLI is installed and signed in, and every
structured output the workspace AI asks for comes back valid from one real call each (pnpm check:claude).

Each call counts toward your Claude plan's usage; the whole check is about a dozen short calls. --factory also makes
one tiny call through each kind of Code Factory agent (no tools, read-only, writer, test author) in a scratch folder.
Naming models (for example: StageDraft GrillResult) checks only those."""
import asyncio, os, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from workspace import ai, models  # noqa: E402  (importing workspace loads .env, so its SDLC_AI_MODEL counts)
os.environ.setdefault('SDLC_AI_MODEL', 'sonnet')  # the model pnpm dev uses when nothing sets one

# Every model ai.structured is called with (ai.generate, ai.generate_agent, ai.extract, the guided flow).
MODELS = ['DraftResult', 'Analysis', 'ChatAnswer', 'TargetedEditResult', 'StageDraft', 'Extraction', 'TechnicalAnalysis',
          'StageResult', 'Critique', 'GrillResult', 'ChangeTriage', 'Constraints', 'StoriesDraft', 'RequirementTests', 'ScorecardResult']
TASK = ('Return a small but valid example for a tiny to-do list web app. Keep every list to at most two items and every '
        'text field to one short sentence.')

def probe(name):
    started = time.monotonic()
    try:
        ai.claude_structured('You produce small example data that fits the requested schema.', TASK, {}, getattr(models, name))
        return name, True, time.monotonic() - started, ''
    except Exception as exc:  # report every failure, keep checking the rest
        return name, False, time.monotonic() - started, str(exc)[-600:]

TEST_COMMAND = 'node --test'

def factory_probe(kind):
    """One tiny run through a Code Factory backend kind: the JSON reply the checkers and the planner must give, or the
    file the writer and the test author must create. The writer also has to run the one test command it is allowed,
    as the implementer does, and see its result."""
    from factory.provider import CLAUDE_CLI_BACKENDS
    started = time.monotonic()
    writes = kind in ('claude-cli-writer', 'claude-cli-test-author')
    runs_tests = kind == 'claude-cli-writer'
    system = ('Create the file hello_test.txt containing the word hello, then reply done.' if writes
              else 'Reply with ONLY a fenced ```json code block containing {"ok": true}.')
    if runs_tests:
        system = (f'Create the file hello.test.js that fails with the message "probe-{kind}", run `{TEST_COMMAND}`, then '
                  'reply with the failure message the test run printed. That test command is the only shell command you '
                  'can run, as written or with test files or flags added after it; any other command is refused and no '
                  'one can approve it, so never ask for approval.')
    model = os.environ.get('SDLC_FACTORY_MODEL') or 'sonnet'
    try:
        with tempfile.TemporaryDirectory(prefix='check-claude-') as cwd:
            backend = CLAUDE_CLI_BACKENDS[kind](model, system)
            if runs_tests:
                backend.commands = [TEST_COMMAND]
            reply = asyncio.run(backend.run(cwd, 'Do it now.'))
            if runs_tests:
                ok = (Path(cwd) / 'hello.test.js').exists() and f'probe-{kind}' in reply
            else:
                ok = (Path(cwd) / 'hello_test.txt').exists() if writes else '```json' in reply
            return f'{kind} ({model})', ok, time.monotonic() - started, '' if ok else 'Unexpected reply: ' + reply[-300:]
    except Exception as exc:
        return f'{kind} ({model})', False, time.monotonic() - started, str(exc)[-600:]

def main():
    factory = '--factory' in sys.argv
    login = ai.claude_login()
    if not login['ok']:
        print('✗ ' + login['error'])
        return 1
    print(f'✓ Claude CLI {login["path"]} is signed in ({login["method"]}). Model: {os.environ["SDLC_AI_MODEL"]}.')
    names = [a for a in sys.argv[1:] if a != '--factory'] or MODELS
    failed = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for name, ok, seconds, error in pool.map(probe, names):
            failed += not ok
            print(f'{"✓" if ok else "✗"} {name:<20} {seconds:5.1f}s' + (f'\n    {error}' if error else ''))
        if factory:
            from factory.provider import CLAUDE_CLI_BACKENDS
            for kind, ok, seconds, error in pool.map(factory_probe, CLAUDE_CLI_BACKENDS):
                failed += not ok
                print(f'{"✓" if ok else "✗"} {kind:<34} {seconds:5.1f}s' + (f'\n    {error}' if error else ''))
    total = len(names) + (4 if factory else 0)
    print('Everything checked works on your Claude login.' if not failed else f'{failed} of {total} failed.')
    return 1 if failed else 0

if __name__ == '__main__':
    sys.exit(main())
