import json, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from workspace.api import app
from workspace.db import data_dir
(data_dir()/'openapi.json').write_text(json.dumps(app.openapi(),indent=2))
