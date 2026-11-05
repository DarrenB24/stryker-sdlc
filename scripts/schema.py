import json, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from workspace.api import app
from workspace.db import data_dir
(data_dir()/'openapi.json').write_text(json.dumps(app.openapi(),indent=2))
# The run report's own schema, for tools that read report JSON outside the app (DarrenB24/stryker_sdlc2 keeps one too).
from workspace.models import RunReport
(Path(__file__).resolve().parents[1]/'schemas'/'run-report.schema.json').write_text(json.dumps(RunReport.model_json_schema(),indent=2)+'\n')
