"""Routes for evaluating a build (evaluation.py) and for the benchmark (benchmark.py)."""
import json
from typing import Literal
from fastapi import APIRouter
from . import db, evaluation, benchmark
from .markdown_api import MarkdownResponse, _download
from .models import BenchmarkInput

router = APIRouter(prefix='/api')
BASELINE = db.ROOT / 'benchmark' / 'baseline'


@router.get('/benchmarks/baseline')
def baseline():
    """The shared baseline every prototype builds: the spec and its fixed API, ready to post to /api/benchmarks."""
    spec = json.loads((BASELINE / 'spec.json').read_text())
    return {'label': 'Baseline: ' + spec['system_name'], 'spec': spec, 'api_contract': (BASELINE / 'api.md').read_text()}


@router.post('/benchmarks')
def start_benchmark(value: BenchmarkInput):
    """Take a spec through the whole flow with no person in the loop, timing every step."""
    with db.connect() as c:
        bid = benchmark.start(c, value)
        return benchmark.report(c, bid)


@router.get('/benchmarks')
def list_benchmarks():
    with db.connect() as c:
        return benchmark.listing(c)


@router.get('/benchmarks/{bid}')
def get_benchmark(bid: str):
    with db.connect() as c:
        return benchmark.report(c, bid)


@router.get('/benchmarks/{bid}/report.md', response_class=MarkdownResponse)
def benchmark_md(bid: str):
    with db.connect() as c:
        return _download(benchmark.markdown(benchmark.report(c, bid)), 'BENCHMARK.md')


@router.get('/projects/{pid}/evaluation')
def get_evaluation(pid: str):
    """The latest requirement tests and scorecard (each with its newest job, to show one running or failed), and the
    benchmark that created the project, if one did."""
    with db.connect() as c:
        db.project(c, pid)
        return {**evaluation.latest(c, pid), 'benchmark': benchmark.for_project(c, pid), 'built': bool(evaluation.merged_commit(pid))}


@router.post('/projects/{pid}/evaluation/{kind}')
def start_evaluation(pid: str, kind: Literal['requirement-tests', 'scorecard']):
    with db.connect() as c:
        return {'id': evaluation.enqueue(c, pid, kind.replace('-', '_'))}


@router.get('/projects/{pid}/evaluation.md', response_class=MarkdownResponse)
def evaluation_md(pid: str):
    with db.connect() as c:
        return _download(evaluation.markdown(c, pid), 'EVALUATION.md')
