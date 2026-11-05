"""Method 2 charts from evals/RUNLOG.md: tokens and agent-minutes per URS requirement for the Nov 1 batch, each
against its limit (500k tokens, 5 agent-minutes). Writes tokens-per-req.svg and agent-min-per-req.svg next to this
file; `node render_png.mjs tokens-per-req agent-min-per-req` turns them into PNGs."""
import re
from pathlib import Path

OUT = Path(__file__).parent
RUNLOG = OUT.parent / 'RUNLOG.md'
BATCH = '2026-11-01'
REQS = {'Taskboard': 5, 'Recipe Box': 5, 'Gather': 6, 'Ledger': 6, 'Roomly': 6, 'Scoops': 11, 'LabLoan': 24}
NOTES = {'Recipe Box': ['Lid closed', 'mid-build'], 'Scoops': ['2 hand answers,', '1 task escalated']}
GOOD, OVER = '#0ca30c', '#d03b3b'
INK, MUTED, GRID, SURFACE = '#0b0b0b', '#52514e', '#e4e3df', '#fcfcfb'


def runs():
    """One row per app of the batch: (app, requirements, tokens in + out, agent-minutes)."""
    out = []
    for line in RUNLOG.read_text().splitlines():
        if not line.startswith(f'| {BATCH} |'):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        app, agent_min, tokens = cells[1], float(re.match(r'[\d.]+', cells[6]).group()), cells[7]
        tin, tout = re.match(r'([\d.]+)M / ([\d.]+)k', tokens).groups()
        out.append((app, REQS[app], float(tin) * 1e6 + float(tout) * 1e3, agent_min))
    return sorted(out, key=lambda r: (r[1], list(REQS).index(r[0])))


def chart(rows, title, subtitle, label, values, limit, top_value, ticks, fmt, limit_text):
    W, H = 960, 560
    left, right, top, bottom = 80, 150, 112, 130
    pw, ph = W - left - right, H - top - bottom
    y = lambda v: top + ph * (1 - v / top_value)
    slot = pw / len(rows)
    bw = min(64, slot * 0.56)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
         f'font-family="-apple-system, Helvetica Neue, Arial, sans-serif">',
         f'<rect width="{W}" height="{H}" fill="{SURFACE}"/>',
         f'<text x="{left}" y="34" font-size="20" font-weight="600" fill="{INK}">{title}</text>',
         f'<text x="{left}" y="58" font-size="14" fill="{MUTED}">{subtitle}</text>']
    lx = left
    for fill, text in ((GOOD, f'Within the limit ({limit_text})'), (OVER, 'Over the limit')):
        s.append(f'<rect x="{lx}" y="74" width="14" height="14" rx="3" fill="{fill}"/>')
        s.append(f'<text x="{lx + 20}" y="86" font-size="13" fill="{INK}">{text}</text>')
        lx += 20 + len(text) * 7.2 + 28
    for v in ticks:
        s.append(f'<line x1="{left}" x2="{W - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{GRID}" stroke-width="1"/>')
        s.append(f'<text x="{left - 10}" y="{y(v) + 4:.1f}" font-size="12" fill="{MUTED}" text-anchor="end">{fmt(v)}</text>')
    s.append(f'<text x="20" y="{top + ph / 2:.0f}" font-size="13" fill="{MUTED}" text-anchor="middle" '
             f'transform="rotate(-90 20 {top + ph / 2:.0f})">{label}</text>')
    # the limit, behind the bars, labelled in the right margin
    s.append(f'<line x1="{left}" x2="{W - right}" y1="{y(limit):.1f}" y2="{y(limit):.1f}" stroke="{INK}" stroke-width="1.5" stroke-dasharray="7 5"/>')
    s.append(f'<text x="{W - right + 10}" y="{y(limit) + 4:.1f}" font-size="12.5" fill="{INK}">Limit {limit_text}</text>')
    for i, (row, value) in enumerate(zip(rows, values)):
        app, reqs = row[0], row[1]
        fill = GOOD if value <= limit else OVER
        cx = left + slot * (i + 0.5)
        x0, x1, yt, yb, r = cx - bw / 2, cx + bw / 2, y(value), y(0), 4
        s.append(f'<path d="M{x0:.1f},{yb:.1f} V{yt + r:.1f} Q{x0:.1f},{yt:.1f} {x0 + r:.1f},{yt:.1f} H{x1 - r:.1f} '
                 f'Q{x1:.1f},{yt:.1f} {x1:.1f},{yt + r:.1f} V{yb:.1f} Z" fill="{fill}"/>')
        s.append(f'<text x="{cx:.1f}" y="{yt + 22:.1f}" font-size="14" font-weight="600" fill="#ffffff" text-anchor="middle">{fmt(value)}</text>')
        s.append(f'<text x="{cx:.1f}" y="{yb + 22:.1f}" font-size="14" fill="{INK}" text-anchor="middle">{app}</text>')
        s.append(f'<text x="{cx:.1f}" y="{yb + 40:.1f}" font-size="12" fill="{MUTED}" text-anchor="middle">{reqs} reqs</text>')
        for k, note in enumerate(NOTES.get(app, [])):
            s.append(f'<text x="{cx:.1f}" y="{yb + 62 + 16 * k:.1f}" font-size="11.5" fill="{MUTED}" text-anchor="middle">{note}</text>')
    s.append('</svg>')
    return '\n'.join(s)


rows = runs()
sub = 'Nov 1 2026 batch, factory parallel 4, sonnet. Ordered by URS size. Source: evals/RUNLOG.md.'
(OUT / 'tokens-per-req.svg').write_text(chart(
    rows, 'Tokens per URS requirement', sub, 'Tokens per requirement (in + out)',
    [r[2] / r[1] for r in rows], 500_000, 1_000_000, (0, 250_000, 500_000, 750_000, 1_000_000),
    lambda v: f'{v / 1000:.0f}k', '500k'))
(OUT / 'agent-min-per-req.svg').write_text(chart(
    rows, 'Agent-minutes per URS requirement', sub, 'Coding agent-minutes per requirement',
    [r[3] / r[1] for r in rows], 5, 10, (0, 2.5, 5, 7.5, 10), lambda v: f'{v:.1f}', '5 min'))
for app, reqs, tokens, minutes in rows:
    print(f'{app:10} {reqs:>2} reqs  {tokens / reqs / 1000:6.0f}k tokens/req  {minutes / reqs:4.1f} agent-min/req')
