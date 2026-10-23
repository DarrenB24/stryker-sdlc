"""Score any running prototype on requirement tests: every *.test.mjs file in a folder runs against the app at
--base-url, one after another, and each requirement is hit when its file passes (workspace/evaluation.py run_tests).

The default folder is the shared baseline's acceptance tests (benchmark/baseline/acceptance), which test the fixed API
in benchmark/baseline/api.md, so a prototype built on any stack can be scored by the same tests. A folder of tests the
workspace wrote for a build (data/evaluation/<project>/requirement-tests) runs the same way. Start the app with an
empty data store first; the tests create the records they need.

  node scripts/py.mjs scripts/requirement_tests.py --base-url http://127.0.0.1:3000
  node scripts/py.mjs scripts/requirement_tests.py --tests data/evaluation/<project>/requirement-tests --base-url ... --json"""
import argparse, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from workspace import evaluation  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--base-url', required=True, help="the running app's address, for example http://127.0.0.1:3000")
    parser.add_argument('--tests', default=str(ROOT / 'benchmark' / 'baseline' / 'acceptance'), help='folder of <requirement>.test.mjs files')
    parser.add_argument('--json', action='store_true', help='print the results as JSON')
    args = parser.parse_args()
    folder = Path(args.tests)
    results = evaluation.run_tests(folder, args.base_url.rstrip('/') + '/')
    if not results:
        raise SystemExit(f'No *.test.mjs or *.test.js files in {folder}.')
    rows = {name.split('.test.')[0]: r for name, r in results.items()}
    hit = sum(r['ok'] for r in rows.values())
    if args.json:
        print(json.dumps({'base_url': args.base_url, 'tests': str(folder), 'hit': hit, 'total': len(rows),
                          'requirements': {rid: {k: r[k] for k in ('ok', 'passed', 'failed', 'output')} for rid, r in rows.items()}}, indent=2))
    else:
        for rid, r in rows.items():
            print(f"{'hit ' if r['ok'] else 'MISS'}  {rid:<10} {r['passed']} passed, {r['failed']} failed")
        print(f'\n{hit} of {len(rows)} requirements hit ({round(100 * hit / len(rows))}%).')
    sys.exit(0 if hit == len(rows) else 1)


if __name__ == '__main__':
    main()
