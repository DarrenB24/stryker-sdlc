"""The spec documents the agents share: the constraints and architecture as Markdown (docs/ARCHITECTURE.md) and the
functional spec (docs/FUNCTIONAL_SPEC.md), committed into the factory repository so every agent, and anyone who opens
the repo, reads the same spec. No task's write scope covers these paths, so an agent cannot change them; a task that
needs the spec changed raises a change request on the Build page instead."""
import json, re
from . import db
from .models import Constraints


def _flow():
    from . import flow
    return flow


def cell(text):
    """One Markdown table cell: a single line, with pipes escaped."""
    return ' '.join(str(text or '').split()).replace('|', '\\|') or '-'


def sanitize_markdown(content):
    """Quote the labels in every Mermaid block an AI wrote, as the design stage does, so the diagram parses."""
    from .ai import sanitize_mermaid
    return re.sub(r'```mermaid\n(.*?)```', lambda m: '```mermaid\n' + sanitize_mermaid(m.group(1)).rstrip('\n') + '\n```', content, flags=re.S)


def constraints_markdown(c: Constraints | None):
    """The constraints / architecture spec as Markdown (docs/ARCHITECTURE.md): each settled choice, then the diagram."""
    if not c:
        return ''
    flow = _flow()
    picked = ', '.join(f'{slot} = {name}' for slot, name in c.modules.items() if name)
    lines = ['# Constraints & architecture', '', f'Modules: {picked}.' if picked else 'Saved before constraints became modules.', '']
    for key, label in flow.FIELD_LABELS.items():
        value = str(getattr(c, key, '') or '').strip()
        if value and key != 'architecture':
            lines += [f'## {label}', '', value, '']
    lines += ['## Architecture', '', c.architecture.strip() or '-', '']
    return '\n'.join(lines)


def agent_context(conn, pid):
    """The CONSTRAINTS entry in every agent's project data: the settled stack, rules and architecture."""
    c = _flow().constraints_of(db.project(conn, pid))
    return {'constraints_and_architecture': constraints_markdown(c)} if c else {}


def repo_documents(conn, pid):
    """The Markdown committed into the factory repository."""
    from .markdown_api import functional_spec_markdown
    docs = {}
    c = _flow().constraints_of(db.project(conn, pid))
    if c:
        docs['docs/ARCHITECTURE.md'] = constraints_markdown(c)
    spec = functional_spec_markdown(conn, pid)
    if spec:
        docs['docs/FUNCTIONAL_SPEC.md'] = spec
    if c and c.preset == 'node-web':
        # The node-web shell shows one page per spec screen (public/app.js), in the spec's order.
        row = conn.execute("SELECT draft FROM artifacts WHERE project_id=? AND stage='backlog' AND status!='rejected' "
                           'ORDER BY version DESC LIMIT 1', (pid,)).fetchone()
        screens = [s for s in (db.decode(row['draft']).get('screens') or []) if s.get('id')] if row else []
        if screens:
            docs['public/screens.json'] = json.dumps([{'id': s['id'], 'title': s['name'], 'purpose': s.get('purpose', '')}
                                                      for s in screens], indent=2, ensure_ascii=False) + '\n'
        # The app's own look, chosen with the screens (theme.py).
        design = db.decode(row['draft']).get('design') if row else None
        if design:
            from .theme import theme_css
            docs['public/theme.css'] = theme_css(design)
    return docs


def continue_factory(conn, pid):
    """Start the factory on its pending tasks, unless a run is already queued or running (it picks them up)."""
    from . import code_factory
    if not code_factory.readiness(conn, pid)['ready']:
        return ''
    try:
        return db.enqueue(conn, pid, 'code_factory', {'pid': pid}, dedup_key=f'code-factory:{pid}')
    except ValueError:
        return ''
