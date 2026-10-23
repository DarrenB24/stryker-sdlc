"""Run a benchmark on a running workspace (pnpm dev, or node scripts/demo.mjs for the offline fixtures): post a spec to
POST /api/benchmarks, wait while it runs through every step on its own, then print each step's time and save the
report as BENCHMARK.md and BENCHMARK.json (benchmark/README.md describes both).

With no --spec, the shared baseline (benchmark/baseline/spec.json and api.md) is posted, so this prototype's run
compares step for step with any other prototype's run on the same input. On your Claude login every model call
counts toward your plan, and a full run makes dozens of them.

  node scripts/py.mjs scripts/benchmark.py                          # baseline, against http://127.0.0.1:8000
  node scripts/py.mjs scripts/benchmark.py --api http://127.0.0.1:8011 --out data/benchmarks
  node scripts/py.mjs scripts/benchmark.py --spec my-spec.json --api-contract my-api.md --no-evaluate"""
import argparse, json, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def call(api, path, body=None):
    request = urllib.request.Request(api.rstrip('/') + '/api' + path, method='POST' if body is not None else 'GET',
                                     data=json.dumps(body).encode() if body is not None else None, headers={'content-type': 'application/json'})
    with urllib.request.urlopen(request, timeout=60) as response:
        text = response.read().decode()
    return json.loads(text) if response.headers.get_content_type() == 'application/json' else text


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--api', default='http://127.0.0.1:8000', help="the workspace API's address")
    parser.add_argument('--spec', help='a functional spec as JSON in the URS shape (default: the baseline)')
    parser.add_argument('--api-contract', help='a Markdown file with the API the build must serve')
    parser.add_argument('--label', default='')
    parser.add_argument('--no-evaluate', action='store_true', help='stop after the build (no requirement tests or scorecard)')
    parser.add_argument('--out', default='.', help='folder for BENCHMARK.md and BENCHMARK.json')
    args = parser.parse_args()
    if args.spec:
        body = {'label': args.label, 'spec': json.loads(Path(args.spec).read_text()),
                'api_contract': Path(args.api_contract).read_text() if args.api_contract else ''}
    else:
        body = call(args.api, '/benchmarks/baseline')
        body['label'] = args.label or body['label']
    body['evaluate'] = not args.no_evaluate
    report = call(args.api, '/benchmarks', body)
    print(f"Benchmark {report['id']} started on project {report['project_id']} (input {report['spec_hash']}).")
    shown = 0
    while report['status'] == 'running':
        time.sleep(5)
        report = call(args.api, f"/benchmarks/{report['id']}")
        for step in [s for s in report['steps'] if s['status'] != 'running'][shown:]:
            print(f"  {step['label']:<45} {step['seconds'] or 0:>8.1f} s  {step['detail']}")
            shown += 1
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'BENCHMARK.json').write_text(json.dumps(report, indent=2))
    (out / 'BENCHMARK.md').write_text(call(args.api, f"/benchmarks/{report['id']}/report.md"))
    to_code = report['time_to_implementation_seconds']
    print(f"\n{report['status']}{': ' + report['error'] if report['error'] else ''}. Time to implementation: "
          f"{'-' if to_code is None else f'{to_code / 60:.1f} min'}. Saved {out / 'BENCHMARK.md'} and {out / 'BENCHMARK.json'}.")
    sys.exit(0 if report['status'] == 'completed' else 1)


if __name__ == '__main__':
    main()
