"""Workspace-wide build settings chosen on the Settings page (after DarrenB24/stryker_sdlc2's settings panel): how
many coding agents run at once, which Claude models write the specs and the code, and two token savers, the repair
rounds inside an attempt and the attempts before a task asks you. Saved in the data directory; anything not saved
falls back to the environment (SDLC_FACTORY_PARALLEL, SDLC_FACTORY_MODEL, SDLC_FACTORY_CHECKER_MODEL, SDLC_AI_MODEL)
and then the factory's own defaults. A build reads them when its run starts (code_factory.run), the workspace AI on every call."""
import json, os
from .db import data_dir
from .models import BuildSettings

def _file():
    return data_dir() / 'build-settings.json'

def _saved() -> dict:
    try:
        return json.loads(_file().read_text())
    except (OSError, ValueError):
        return {}

def load() -> BuildSettings:
    env = {'parallel': os.getenv('SDLC_FACTORY_PARALLEL', '').strip(), 'coding_model': os.getenv('SDLC_FACTORY_MODEL', '').strip(),
           'checker_model': os.getenv('SDLC_FACTORY_CHECKER_MODEL', '').strip(), 'spec_model': os.getenv('SDLC_AI_MODEL', '').strip(),
           'answer_escalations': os.getenv('SDLC_ANSWER_ESCALATIONS', '').strip(), 'build_shape': os.getenv('SDLC_BUILD_SHAPE', '').strip()}
    defaults = {k: v for k, v in env.items() if v}
    return BuildSettings.model_validate({**defaults, **_saved()})

def save(values: BuildSettings) -> BuildSettings:
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(values.model_dump(), indent=2) + '\n')
    return load()

def spec_model() -> str:
    """The model the workspace AI asks the Claude CLI for; '' for the CLI's default."""
    return load().spec_model
