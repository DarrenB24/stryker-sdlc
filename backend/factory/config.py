import json, os
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parent / 'configs' / 'default.json'

class ConfigError(RuntimeError):
    """An open decision from the build plan hasn't been set yet.

    Thresholds such as coverage/mutation minimums are owned by QA, not by
    this codebase or by a prompt. Rather than silently defaulting them,
    reading an unset value raises so the gap surfaces before a task runs.
    """

class Config:
    def __init__(self, data: dict, path: Path):
        self.data = data
        self.path = path

    @property
    def version(self) -> str:
        return self.data['config_version']

    @property
    def project_context(self) -> str:
        """Project-wide facts every role works from: the runtime environment,
        the accepted design and the binding decisions. Set by the caller
        (workspace/code_factory.py); empty when the factory runs standalone."""
        return (self.data.get('project_context') or '').strip()

    @property
    def platform_provides(self) -> str:
        """What the platform the app runs on does with no app code (sign-in, token checks): the checker records a
        criterion only it can meet for a person to confirm, rather than failing the task. Empty standalone."""
        return (self.data.get('platform_provides') or '').strip()

    def role(self, name: str) -> dict:
        try:
            return self.data['roles'][name]
        except KeyError:
            raise ConfigError(f"No role '{name}' in {self.path}. Add it to the roles config before use.")

    def limit(self, name: str):
        value = self.data.get('limits', {}).get(name)
        if value is None:
            raise ConfigError(
                f"Limit '{name}' is not set in {self.path}. This is an open decision "
                f"from the build plan (see 'Open decisions needed before Phase 1') — "
                f"set it explicitly rather than assuming a value.")
        return value

    def target_repo_path(self) -> Path:
        """The local filesystem path to the codebase the factory operates on.
        Only 'local_path' is supported so far — a GitHub-link target was
        deferred (build plan discussion, Sep 24, 2026) and isn't implemented."""
        target = self.data.get('target_repo', {})
        kind = target.get('kind')
        if kind != 'local_path':
            raise ConfigError(
                f"target_repo.kind is '{kind}' in {self.path}; only 'local_path' is supported for now.")
        path = target.get('path')
        if not path:
            raise ConfigError(
                f"target_repo.path is not set in {self.path}. Set it to the local checkout the factory "
                f"should operate on before running any task against a real repo.")
        return Path(path)

    def safety_class_policy(self, safety_class: str) -> dict:
        try:
            policy = self.data['safety_class_policy'][safety_class]
        except KeyError:
            raise ConfigError(f"No safety_class_policy entry for class '{safety_class}' in {self.path}.")
        return policy

    def require_threshold(self, safety_class: str, key: str):
        value = self.safety_class_policy(safety_class).get(key)
        if value is None:
            raise ConfigError(
                f"'{key}' for safety class '{safety_class}' is not set in {self.path}. "
                f"This threshold is owned by QA (see build plan, 'Rigor by safety class') — "
                f"get it from QA/RA before running a task of this class, don't assume a number.")
        return value

def load(path: str | Path | None = None) -> Config:
    resolved = Path(path or os.getenv('FACTORY_CONFIG_PATH', DEFAULT_PATH)).resolve()
    data = json.loads(resolved.read_text())
    required_top_level = {'config_version', 'roles', 'limits', 'safety_class_policy', 'sandbox',
                          'starting_policy', 'target_repo'}
    missing = required_top_level - data.keys()
    if missing:
        raise ConfigError(f"{resolved} is missing required keys: {sorted(missing)}")
    return Config(data, resolved)
