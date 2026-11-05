"""The run log row and the run report's schema file."""
import json
from pathlib import Path
from evals import metrics
from workspace.models import RunReport

ROOT = Path(__file__).resolve().parents[2]


def _run(cached=0):
    jobs = [{'kind': 'build', 'status': 'completed', 'created_at': '2026-11-05T10:00:00+00:00', 'started_at': '2026-11-05T10:00:00+00:00',
             'finished_at': '2026-11-05T11:00:00+00:00', 'usage': json.dumps({'input_tokens': 1_000_000, 'output_tokens': 20_000,
                                                                             'cache_read_tokens': cached}), 'error': ''}]
    fa = {'calls': 3, 'agent_min': 42.0, 'tokens_in': 9_000_000, 'tokens_out': 300_000, 'cached': 8_000_000, 'cost': 5.0}
    return {'name': 'Demo', 'jobs': jobs, 'tasks': [], 'factory': fa, 'first_task': None}


def test_a_log_row_says_how_much_input_was_cached_and_any_human_minutes():
    row = metrics.log_row(_run(cached=500_000), 'sonnet', 'nothing', None, human_minutes=12)
    cells = [c.strip() for c in row.strip('|').split('|')]
    assert cells[6] == '42 (+12 human)' and cells[7] == '10.00M / 320k (8.50M cached)'
    assert metrics.log_row(_run(), 's', 'c', None).split('|')[7].strip() == '42'


def test_the_run_report_schema_file_is_current():
    committed = json.loads((ROOT / 'schemas' / 'run-report.schema.json').read_text())
    assert committed == RunReport.model_json_schema(), 'run `npm run types` to regenerate schemas/run-report.schema.json'
