"""Constraints as external, modular files: constraints/<slot>/<module>.md (or SDLC_CONSTRAINTS_DIR).

Each slot (stack, frontend, data storage, ...) is a folder of interchangeable modules. A project picks one module
per slot, or none for an optional slot, and stores only that selection; the text is read from the files whenever it
is used, so editing a module reaches every project that picked it (and marks their grill-down stale, since the
composed constraints hash changes). A module is Markdown with a small header:

    ---
    title: Node.js, built-in modules only
    summary: One line shown on the Constraints page.
    scaffold: node-web        (stack modules only: the template the Code Factory starts from, node-web or azure-functions)
    ---
    The text every agent reads for this slot.

Adding a stack, auth scheme or compliance regime is adding a file; nothing in the app is edited.

Two more things come from files:
- Sets (constraints/sets/<set>.md): a whole selection under one name, picked as one block on the Constraints page.
  The header names a module per slot (an empty value leaves an optional slot empty); the body says what it is for.
- The architecture module decides which design agent lays out the functional spec (`designer: interface`, the web
  screens, by default; `designer: platform` for triggers, functions and integrations) and fills the blanks of the
  guided-flow prompts that depend on the kind of system (`prompt.<blank>: text`, see PROMPT_BLANKS). A blank the
  module leaves out keeps the web app's wording, so the node-web prompts read as they always did.
"""
import os, re, typing
from pathlib import Path
from . import db
from .models import Constraints

SLOTS = ['stack', 'frontend', 'data_storage', 'auth', 'deployment', 'compliance', 'coding_standards', 'architecture', 'other']
OPTIONAL = {'compliance', 'other'}
# The runnable starters a stack module can name with `scaffold:` (templates/<name>); any other stack starts empty.
SCAFFOLDS = tuple(p for p in typing.get_args(Constraints.model_fields['preset'].annotation) if p != 'custom')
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
            'scaffold': head.get('scaffold', ''), 'designer': head.get('designer', ''), 'text': body.strip(), 'path': str(path)}


def _header(path: Path) -> dict:
    m = re.match(r'---\n(.*?)\n---', path.read_text(), re.S)
    pairs = [line.split(':', 1) for line in (m.group(1).splitlines() if m else []) if ':' in line]
    return {k.strip(): v.strip() for k, v in pairs}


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
    return Constraints(preset=stack.get('scaffold') if stack.get('scaffold') in SCAFFOLDS else 'custom', modules=selection, **fields)


DESIGNERS = ('interface', 'platform')
# The blanks of the guided-flow prompts (ai.py) that depend on the kind of system, with the web app's wording.
PROMPT_BLANKS = {
    'slice': 'its data, API and screen',
    'operations': 'the API the FRs need: name, kind, actor, inputs, outputs and error responses',
    'designer_next': 'an interface agent lays out the screens from this spec next',
    'task_parts': 'its API, UI and tests',
    'build_shape': ('Build the API from the spec\'s operations and the UI from its screens: the built app shows one page per spec screen, '
                    'laid out as the screen\'s layout lines say, and a task builds the regions of the screens its FRs appear on. Several tasks can '
                    'build parts of one screen; each names the screen id and the regions it builds. A UI module mounts on exactly one screen, so a '
                    'task that builds regions on two screens writes one module per screen (public/features/<feature>-<screen id>.js) and lists each '
                    'in its write_scope. A task\'s description is concrete instructions: the endpoints (method, path, request and response fields, '
                    'status codes, error cases), the stored records and their fields, and the UI (the screen id, then the regions it builds with '
                    'their fields, buttons, validation messages, empty and error states). The UI must call the API and update in place; no static '
                    'mock-ups or hard-coded sample data.'),
    'interface_terms': 'endpoints with request and response fields, stored records and their fields',
}


def sets() -> list[dict]:
    """The named selections in constraints/sets/, each checked against the module files. A set naming a module that
    does not exist is left out rather than offered broken."""
    out, mods = [], catalog()
    for path in sorted((root() / 'sets').glob('*.md')) if (root() / 'sets').is_dir() else []:
        meta, head = _parse(path), _header(path)
        selection = {slot: head.get(slot, '') for slot in SLOTS}
        if all(not choice or choice in {m['id'] for m in mods[slot]} for slot, choice in selection.items()) and \
                all(selection[slot] for slot in SLOTS if slot not in OPTIONAL):
            out.append({'id': meta['id'], 'title': meta['title'], 'summary': meta['summary'], 'text': meta['text'], 'modules': selection})
    return out


def profile(selection: dict | None) -> dict:
    """What the architecture module decides beyond its text: the design agent and the prompt blanks. A selection that
    names no known architecture module (a project saved before modules) gets the web app's."""
    blanks, designer = dict(PROMPT_BLANKS), 'interface'
    choice = (selection or {}).get('architecture') or ''
    path = root() / 'architecture' / f'{choice}.md'
    if choice and path.is_file():
        head = _header(path)
        designer = head.get('designer') if head.get('designer') in DESIGNERS else designer
        blanks.update({k[len('prompt.'):]: v for k, v in head.items() if k.startswith('prompt.') and k[len('prompt.'):] in PROMPT_BLANKS and v})
    return {'designer': designer, 'blanks': blanks}
