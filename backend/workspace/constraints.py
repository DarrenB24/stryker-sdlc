"""Constraints as external, modular files: constraints/<slot>/<module>.md (or SDLC_CONSTRAINTS_DIR).

Each slot (stack, frontend, data storage, ...) is a folder of interchangeable modules. A project picks one module
per slot, or none for an optional slot, and stores only that selection; the text is read from the files whenever it
is used, so editing a module reaches every project that picked it (and marks their grill-down stale, since the
composed constraints hash changes). A module is Markdown with a small header:

    ---
    title: Node.js, built-in modules only
    summary: One line shown on the Constraints page.
    scaffold: node-web        (stack modules only: the template the Code Factory starts from)
    ---
    The text every agent reads for this slot.

Adding a stack, auth scheme or compliance regime is adding a file; nothing in the app is edited.
"""
import os, re
from pathlib import Path
from . import db
from .models import Constraints

SLOTS = ['stack', 'frontend', 'data_storage', 'auth', 'deployment', 'compliance', 'coding_standards', 'architecture', 'other']
OPTIONAL = {'compliance', 'other'}
# The runnable Node web app: what a project uses until it picks its own.
DEFAULT_SELECTION = {'stack': 'node-builtin', 'frontend': 'vanilla-modules', 'data_storage': 'json-file', 'auth': 'name-attribution',
                     'deployment': 'local', 'compliance': '', 'coding_standards': 'vertical-slices', 'architecture': 'node-web', 'other': ''}


def root() -> Path:
    return Path(os.getenv('SDLC_CONSTRAINTS_DIR', str(db.ROOT / 'constraints'))).resolve()


def _parse(path: Path) -> dict:
    text = path.read_text()
    head, body = {}, text
    m = re.match(r'---\n(.*?)\n---\n?(.*)', text, re.S)
    if m:
        for line in m.group(1).splitlines():
            if ':' in line:
                key, value = line.split(':', 1)
                head[key.strip()] = value.strip()
        body = m.group(2)
    return {'id': path.stem, 'title': head.get('title', path.stem), 'summary': head.get('summary', ''),
            'scaffold': head.get('scaffold', ''), 'text': body.strip(), 'path': str(path)}


def catalog() -> dict:
    """{slot: [module]} for every slot, modules sorted by id. A slot with no folder has no modules."""
    base = root()
    return {slot: [_parse(p) for p in sorted((base / slot).glob('*.md'))] if (base / slot).is_dir() else [] for slot in SLOTS}


def validate(selection: dict) -> dict:
    """The selection with every slot present. Unknown slots or modules are refused; a required slot left empty
    falls back to the default module so the agents are never missing a stack."""
    mods = catalog()
    bad = [s for s in selection if s not in SLOTS]
    if bad:
        raise ValueError(f'Unknown constraint slot: {", ".join(bad)}')
    out = {}
    for slot in SLOTS:
        choice = (selection.get(slot) if slot in selection else DEFAULT_SELECTION.get(slot)) or ''
        if not choice and slot not in OPTIONAL:
            choice = DEFAULT_SELECTION.get(slot, '')
        if choice and choice not in {m['id'] for m in mods[slot]}:
            raise ValueError(f'No {slot} module named {choice} in {root() / slot}')
        out[slot] = choice
    return out


def compose(selection: dict) -> Constraints:
    """The Constraints the agents read, built from the selected module files."""
    selection = validate(selection)
    mods = {slot: {m['id']: m for m in found} for slot, found in catalog().items()}
    fields = {slot: mods[slot][choice]['text'] if choice else '' for slot, choice in selection.items()}
    stack = mods['stack'].get(selection['stack'], {})
    return Constraints(preset='node-web' if stack.get('scaffold') == 'node-web' else 'custom', modules=selection, **fields)
