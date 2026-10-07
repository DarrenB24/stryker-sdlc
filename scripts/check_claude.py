"""Check that the app can run on your Claude login: the Claude Code CLI is installed and signed in, and every
structured output the workspace AI asks for comes back valid from one real call each (pnpm check:claude).

Each call counts toward your Claude plan's usage; the whole check is about a dozen short calls."""
import os, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from workspace import ai, models  # noqa: E402  (importing workspace loads .env, so its SDLC_AI_MODEL counts)
os.environ.setdefault('SDLC_AI_MODEL', 'sonnet')  # the model pnpm dev uses when nothing sets one

# Every model ai.structured is called with (ai.generate, ai.generate_agent, ai.extract, the guided flow).
MODELS = ['DraftResult', 'Analysis', 'ChatAnswer', 'TargetedEditResult', 'StageDraft', 'Extraction', 'TechnicalAnalysis',
          'StageResult', 'Critique', 'GrillResult', 'ChangeTriage', 'Constraints', 'StoriesDraft']
TASK = ('Return a small but valid example for a tiny to-do list web app. Keep every list to at most two items and every '
        'text field to one short sentence.')

def probe(name):
    started = time.monotonic()
    try:
        ai.claude_structured('You produce small example data that fits the requested schema.', TASK, {}, getattr(models, name))
        return name, True, time.monotonic() - started, ''
    except Exception as exc:  # report every failure, keep checking the rest
        return name, False, time.monotonic() - started, str(exc)[-600:]

def main():
    login = ai.claude_login()
    if not login['ok']:
        print('✗ ' + login['error'])
        return 1
    print(f'✓ Claude CLI {login["path"]} is signed in ({login["method"]}). Model: {os.environ["SDLC_AI_MODEL"]}.')
    names = sys.argv[1:] or MODELS
    failed = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for name, ok, seconds, error in pool.map(probe, names):
            failed += not ok
            print(f'{"✓" if ok else "✗"} {name:<20} {seconds:5.1f}s' + (f'\n    {error}' if error else ''))
    print('All structured outputs work on your Claude login.' if not failed else f'{failed} of {len(names)} failed.')
    return 1 if failed else 0

if __name__ == '__main__':
    sys.exit(main())
