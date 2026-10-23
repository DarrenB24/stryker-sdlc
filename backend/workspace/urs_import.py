"""Import an uploaded URS verbatim. The URS is the customer's document: this splits it into the structured URS by its
sections and copies every requirement as written, keeping the document's own UR-### / NFR-### numbers. No model
reads or rewrites it (adapted from simran/whiteboard's service.parse_urs_document).

Understands the layouts URS documents come in: numbered or Markdown headings; requirement lines ("UR-001. The
system shall ..." optionally followed by "Acceptance: ..." or "Measurable criteria: ..."); requirement tables, as
Markdown (| UR-001 | ... |) or as Word table rows (extracted as "UR-001 | ... | Must"); "Term: definition" lines or a
definitions table; and "System name: ..." lines or Markdown front matter for the cover metadata.
"""
import re

REQ_ID = re.compile(r'^(UR|NFR)\s*-?\s*(\d+)$', re.I)
SECTIONS = [('purpose', ('purpose', 'scope')), ('process_desc', ('business process', 'process description')), ('steps', ('process step',)),
            ('nfr', ('non-functional', 'non functional', 'nonfunctional')), ('ur', ('user requirement',)), ('def', ('definition',)),
            ('std', ('regulation', 'standard')), ('skip', ('reference', 'version history', 'attachment', 'approval'))]
META = {'system name': 'system_name', 'system_name': 'system_name', 'system version': 'system_version', 'system_version': 'system_version',
        'author': 'author', 'owner': 'author'}


def _section(line: str):
    """The section a heading line opens, or None when the line is not a recognised heading."""
    h = re.sub(r'^\s*#+\s*|^\s*\d+[.)]\s*', '', line).strip().lower().rstrip(':')
    if 'specification' in h or len(h.split()) > 6:
        return None  # the document title, or a sentence
    for name, words in SECTIONS:
        if any(w in h for w in words) and not (name == 'purpose' and 'process' in h):
            return name
    return None


def _cells(line: str):
    """A table row's cells: Markdown (| a | b |) or a Word row extracted as 'a | b'. None for an ordinary line."""
    if '|' not in line:
        return None
    cells = [c.strip() for c in line.strip().strip('|').split('|')]
    if all(re.fullmatch(r':?-{2,}:?', c) or not c for c in cells):
        return []  # Markdown separator row
    return cells


def _req(kind, number, description, category='', measurable=''):
    return {'id': f'{kind.upper()}-{int(number):03d}', 'description': description.strip(), 'category': category.strip(),
            'measurable_criteria': measurable.strip(), 'acceptance_criteria': '', 'evidence_ids': [], 'assumption': False}


def parse(text: str) -> dict:
    lines = [l.strip() for l in (text or '').replace('\r', '').split('\n')]
    meta, out = {}, {'purpose': [], 'process_desc': [], 'steps': [], 'ur': [], 'nfr': [], 'def': [], 'std': []}
    # Markdown front matter (--- key: value ---), as the stryker_sdlc2 samples carry.
    if lines and lines[0] == '---' and '---' in lines[1:]:
        end = lines.index('---', 1)
        for l in lines[1:end]:
            k, _, v = l.partition(':')
            if k.strip().lower() in META and v.strip().strip("'\""):
                meta[META[k.strip().lower()]] = v.strip().strip("'\"")
        lines = lines[end + 1:]
    section, current = None, None
    for line in lines:
        if not line:
            continue
        m = re.match(r'(system name|system version|author)\s*:\s*(.+)$', line, re.I)
        if m and not out['ur'] and not out['nfr']:
            meta[META[m.group(1).lower()]] = m.group(2).strip()
            continue
        cells = _cells(line)
        if cells == []:
            continue
        first = cells[0] if cells else ''
        if not cells and not re.match(r'^(UR|NFR)\s*-?\s*\d+\b', line, re.I):
            heading = (line.startswith('#') or bool(re.match(r'^\d+[.)]\s+\S', line)) or len(line.split()) <= 6) and _section(line)
            if heading:
                section, current = heading, None
                continue
            if line.startswith('#') or re.match(r'^\d+[.)]\s+[A-Z]', line) and len(line.split()) <= 6:
                section, current = None, None  # an unrecognised heading ends the known section
                continue
        if cells:
            rid = REQ_ID.match(first.replace(' ', ''))
            if rid and rid.group(1).upper() == 'UR':
                # | UR ID | Description | Priority | or, as URS.md writes it, | ID | Requirement | Acceptance criteria |
                current = _req('UR', rid.group(2), cells[1] if len(cells) > 1 else '')
                if len(cells) > 2 and not re.fullmatch(r'(must|should|could|won\'t|high|medium|low|-)?', cells[2], re.I):
                    current['acceptance_criteria'] = cells[2]
                out['ur'].append(current)
            elif rid:
                # | NFR ID | Category | Description | Measurable criteria | (Acceptance criteria, in URS.md) |
                category, description, measurable = (cells + ['', '', ''])[1:4] if len(cells) >= 4 else ('', (cells + [''])[1], '')
                current = _req('NFR', rid.group(2), description, category, measurable)
                if len(cells) > 4 and cells[4] != '-':
                    current['acceptance_criteria'] = cells[4]
                out['nfr'].append(current)
            elif section == 'def' and len(cells) >= 2 and first.lower() not in ('term', ''):
                out['def'].append({'term': first, 'acronym': cells[1] if len(cells) > 2 else '', 'definition': cells[-1]})
            continue  # header rows and other tables
        ur = re.match(r'^UR\s*-?\s*(\d+)\s*[.):—-]*\s*(.+)$', line, re.I)
        nfr = re.match(r'^NFR\s*-?\s*(\d+)\s*(?:\(([^)]*)\))?\s*[.):—-]*\s*(.+)$', line, re.I)
        accept = re.match(r'^acceptance( criteria)?\s*[:.]\s*(.+)$', line, re.I)
        measure = re.match(r'^measurable( criteria)?\s*[:.]\s*(.+)$', line, re.I)
        if nfr:
            current = _req('NFR', nfr.group(1), nfr.group(3), nfr.group(2) or '')
            out['nfr'].append(current)
        elif ur:
            current = _req('UR', ur.group(1), ur.group(2))
            out['ur'].append(current)
        elif accept and current is not None:
            current['acceptance_criteria'] = accept.group(2).strip()
        elif measure and current is not None:
            current['measurable_criteria'] = measure.group(2).strip()
        elif section in ('ur', 'nfr') and current is not None:
            current['description'] = (current['description'] + ' ' + line).strip()
        elif section == 'def':
            d = re.match(r'^(?:[-*•]\s*)?([^:]{1,60}?)\s*:\s*(.+)$', line)
            if d:
                out['def'].append({'term': d.group(1).strip(), 'acronym': '', 'definition': d.group(2).strip()})
        elif section == 'steps':
            out['steps'].append(re.sub(r'^(\d+[.)]|[-*•])\s*', '', line))
        elif section == 'process_desc':
            # A numbered list inside the business process is its steps.
            step = re.match(r'^(\d+[.)]|[-*•])\s+(.+)$', line)
            (out['steps'].append(step.group(2)) if step else out['process_desc'].append(line))
        elif section in ('purpose', 'std'):
            out[section].append(line)
    return {**meta, 'purpose_and_scope': '\n\n'.join(out['purpose']), 'basic_business_process_description': '\n\n'.join(out['process_desc']),
            'process_steps': out['steps'], 'user_requirements': out['ur'], 'non_functional_requirements': out['nfr'],
            'definitions': out['def'], 'standards_text': '\n'.join(out['std'])}
