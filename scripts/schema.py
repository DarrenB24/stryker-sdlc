import json
from workspace.api import app
from workspace.db import data_dir
(data_dir()/'openapi.json').write_text(json.dumps(app.openapi(),indent=2))
