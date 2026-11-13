"""Requirement 2.3: every answer binds what comes after it. No spec item may state what an answered question or a
binding decision ruled out. Deterministic: no model reads the spec.

A binding is a decision with status decided or approved, or an answered grill-down question that did not become one
(an answer that did is checked through its decision). Its options are what was put to the user. The one chosen is
binding, and the others were ruled out, so they are where a contradiction shows. Two signals, both read only in spec
sentences that share a topic word with the binding (its question and decision key):

  a quantity  a number with a unit (24 h, 4 business hours, 2 s, 99.9 %, 200 characters) that a ruled-out option
              names and no binding on the same topic chose;
  a label     the full label of a ruled-out option (three words or more, not "Other ...") that no binding on the same
              topic chose, in a sentence that does not also state the chosen one.

"No binding chose it" is what lets a later decision refine or override an earlier one (Test1, Oct 16: the escalation
limit was answered "1 business day", decided "24h", then settled as "4 business hours", and the spec says 4 business
hours). Those earlier bindings were never marked superseded, so they are reported as conflicts, a finding about the
decision register rather than the spec.

A binding whose options give neither signal (a free-text answer, options without numbers or long labels) cannot be
checked this way and is counted as unchecked. A contradiction worded differently from every option is not caught.
"""
from __future__ import annotations

import json, re

from .report import item_text

BINDING = ('decided', 'approved')
UNITS = {
    'ms': 'ms', 'millisecond': 'ms', 'milliseconds': 'ms',
    's': 's', 'sec': 's', 'secs': 's', 'second': 's', 'seconds': 's',
    'min': 'min', 'mins': 'min', 'minute': 'min', 'minutes': 'min',
    'h': 'h', 'hr': 'h', 'hrs': 'h', 'hour': 'h', 'hours': 'h',
    'd': 'd', 'day': 'd', 'days': 'd', 'wk': 'w', 'week': 'w', 'weeks': 'w',
    'month': 'mo', 'months': 'mo', 'year': 'y', 'years': 'y', '%': '%', 'percent': '%',
    'character': 'chars', 'characters': 'chars', 'chars': 'chars',
    'kb': 'kb', 'mb': 'mb', 'gb': 'gb', 'attempt': 'attempts', 'attempts': 'attempts',
    'star': 'stars', 'stars': 'stars', 'item': 'items', 'items': 'items', 'user': 'users', 'users': 'users',
}
# "4 business hours", "1 working day": the qualifier is read through to the unit.
_QUANTITY = re.compile(r'(\d+(?:[.,]\d+)?)\s*(?:(?:business|working|calendar)\s+)?(%|[a-z]+)', re.I)
_STOP = set('which should would where there their about other these those shall apply value values option options '
            'system users first after before every during within without whose what when'.split())


def quantities(text: str) -> set[tuple[str, str]]:
    """(number, unit) for every number followed by a unit this module knows: '24h' -> ('24', 'h')."""
    return {(n.replace(',', ''), UNITS[u.lower()]) for n, u in _QUANTITY.findall(str(text or '')) if u.lower() in UNITS}


def stems(text: str) -> set[str]:
    """The topic words of a text, cut to five letters so 'limit' meets 'limits' and 'escalation' meets 'escalated'."""
    words = re.findall(r'[a-z]{5,}', str(text or '').lower().replace('_', ' '))
    return {w[:5] for w in words if w not in _STOP}


def _norm(text) -> str:
    return ' '.join(re.sub(r'[^\w%./]+', ' ', str(text or '').lower()).split())


def _label(o) -> str:
    return str(o.get('label', '') if isinstance(o, dict) else o)


def _option_text(o) -> str:
    return f"{_label(o)} {o.get('description', '')}" if isinstance(o, dict) else str(o)


def _decode(text, default):
    if not isinstance(text, str):
        return text if text is not None else default
    try:
        return json.loads(text) if text else default
    except json.JSONDecodeError:
        return default


def collect(questions: list[dict], decisions: list[dict]) -> list[dict]:
    """The bindings: decided or approved decisions, and answered questions that did not become one of them."""
    out = []
    decided = [d for d in decisions if d.get('status') in BINDING]
    keys = {_norm(d.get('key')) for d in decided}
    for d in decided:
        out.append({'ref': d.get('ref') or d.get('key'), 'kind': 'decision', 'topic': f"{d.get('question') or ''} {d.get('key') or ''}",
                    'answer': d.get('statement') or '', 'options': _decode(d.get('options'), []), 'at': d.get('decided_at') or ''})
    for q in questions:
        if q.get('status') != 'answered' or not _norm(q.get('answer')):
            continue
        if {_norm(q.get('decision_key')), _norm(q.get('topic'))} & keys - {''} or \
                any(_norm(d.get('statement')) == _norm(q['answer']) and stems(d.get('key')) & stems(q.get('question')) for d in decided):
            continue  # its decision is the binding
        out.append({'ref': q.get('decision_key') or q.get('topic') or q.get('id'), 'kind': 'answer',
                    'topic': f"{q.get('question') or ''} {q.get('decision_key') or ''}", 'answer': q['answer'],
                    'options': _decode(q.get('options'), []), 'at': ''})
    for b in out:
        chosen = [o for o in b['options'] if _norm(_label(o)) == _norm(b['answer'])]
        b['chosen_text'] = ' '.join([b['answer'], *(_option_text(o) for o in chosen)])
        b['ruled_out'] = [o for o in b['options'] if o not in chosen]
        b['chosen_q'] = quantities(b['chosen_text'])
        b['stems'] = stems(b['topic'])
    return out


def _sentences(items: list[dict]) -> list[tuple[str, str]]:
    return [(it.get('id', ''), s.strip()) for it in items
            for s in re.split(r'(?<=[.!?;])\s+|\n+', item_text(it)) if s.strip()]


def check(questions: list[dict], decisions: list[dict], items: list[dict]) -> dict:
    """{'checked', 'contradicted': [message], 'unchecked': [ref], 'conflicts': [message]} for one spec."""
    bindings = collect(questions, decisions)
    sentences = [(iid, s, stems(s), quantities(s), _norm(s)) for iid, s in _sentences(items)]
    checked, contradicted, unchecked = 0, [], []
    for b in bindings:
        related = [o for o in bindings if o['stems'] & b['stems']]  # itself included
        chosen_q = set().union(*(o['chosen_q'] for o in related))
        chosen_labels = {_norm(_label(x)) for o in related for x in o['options'] if _norm(_label(x)) == _norm(o['answer'])}
        chosen_labels |= {_norm(o['answer']) for o in related}
        bad_q = set().union(*(quantities(_option_text(o)) for o in b['ruled_out'])) - chosen_q if b['ruled_out'] else set()
        bad_labels = {_norm(_label(o)) for o in b['ruled_out']
                      if len(_norm(_label(o)).split()) >= 3 and not _norm(_label(o)).startswith('other')} - chosen_labels
        if not bad_q and not bad_labels:
            unchecked.append(b['ref'])
            continue
        checked += 1
        own = _norm(b['answer'])
        found = []
        for iid, s, s_stems, s_q, s_norm in sentences:
            if not s_stems & b['stems']:
                continue
            hit = sorted(f'{n} {u}' for n, u in s_q & bad_q)
            hit += [f'"{lab}"' for lab in sorted(bad_labels) if re.search(r'\b' + re.escape(lab) + r'\b', s_norm)
                    and not (own and own in s_norm)]
            if hit:
                found.append(f'{iid} states {", ".join(hit)}: "{s[:120]}"')
        if found:
            contradicted.append(f'{b["kind"]} {b["ref"]} ("{b["answer"][:60]}") ruled that out, but ' + '; '.join(found[:3]))
    return {'checked': checked, 'contradicted': contradicted, 'unchecked': unchecked, 'conflicts': conflicts(bindings)}


def conflicts(bindings: list[dict]) -> list[str]:
    """Pairs of bindings on one topic (two topic words shared) that each chose a value in the same unit, and different
    values. The spec can follow only one; the register should mark the other superseded. A binding that chose no value
    ("separate targets per action") and one that later chose them refine each other and are not reported."""
    out = []
    for i, a in enumerate(bindings):
        for b in bindings[i + 1:]:
            if len(a['stems'] & b['stems']) < 2 or not a['chosen_q'] or not b['chosen_q']:
                continue
            units = {u for _, u in a['chosen_q']} & {u for _, u in b['chosen_q']}
            if any({n for n, u in a['chosen_q'] if u == unit}.isdisjoint({n for n, u in b['chosen_q'] if u == unit}) for unit in units):
                first, last = sorted((a, b), key=lambda x: x['at'] or '~')  # undated answers sort last
                later = f'; {last["ref"]} was decided later' if first['at'] and last['at'] else ''
                out.append(f'{a["kind"]} {a["ref"]} ("{a["answer"][:50]}") and {b["kind"]} {b["ref"]} ("{b["answer"][:50]}") '
                           f'settle the same thing differently{later}: mark the other superseded')
    return out
