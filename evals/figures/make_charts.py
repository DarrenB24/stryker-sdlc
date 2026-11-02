"""Bar charts of the Nov 1 batch (commit 0b02281) against the 0.95 pass line, one for Part A and one for Part B.
Writes part-a.svg and part-b.svg next to this file; render_png.mjs turns them into PNGs for the report."""
from pathlib import Path
from statistics import mean

OUT = Path(__file__).parent
STATUS = {  # status palette (good / warning / critical), each shown with a label as well as a color
    'pass': ('#0ca30c', None, 'Meets 0.95, all gates pass'),
    'gate': ('#fab219', '#a86f00', 'Meets 0.95, a gate failed'),
    'low': ('#d03b3b', None, 'Below 0.95'),
}
INK, MUTED, GRID, SURFACE = '#0b0b0b', '#52514e', '#e4e3df', '#fcfcfb'

PART_A = [  # URS, requirements, spec score, failed gates, scored checks short of full marks
    ('Taskboard', 5, 1.000, [], []),
    ('Recipe Box', 5, 1.000, [], []),
    ('Gather', 6, 1.000, [], []),
    ('Ledger', 6, 1.000, [], []),
    ('Roomly', 6, 0.938, [], ['A2 9/12']),
    ('Scoops', 11, 0.992, [], ['A2 31/32']),
    ('LabLoan', 24, 0.948, [], ['A2 49/57', 'A9 27/29']),
]
PART_B = [
    ('Taskboard', 5, 1.000, ['B2', 'B3'], []),
    ('Recipe Box', 5, 1.000, [], []),
    ('Gather', 6, 1.000, ['B2', 'B3'], []),
    ('Ledger', 6, 1.000, ['B2', 'B3'], []),
    ('Roomly', 6, 1.000, [], []),
    ('Scoops', 11, 0.582, ['B2', 'B3'], ['B7 14/17', 'Delivered 8/10']),
    ('LabLoan', 24, 0.874, ['B2', 'B3'], ['B7 20/21', 'Delivered 18/19']),
]


def status(score, gates):
    return 'low' if score < 0.95 else 'gate' if gates else 'pass'


def chart(rows, title, subtitle, label):
    W, H = 960, 600
    left, right, top, bottom = 70, 150, 132, 150
    pw, ph = W - left - right, H - top - bottom
    y = lambda v: top + ph * (1 - v)
    slot = pw / len(rows)
    bw = min(64, slot * 0.56)
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
         f'font-family="-apple-system, Helvetica Neue, Arial, sans-serif">',
         f'<rect width="{W}" height="{H}" fill="{SURFACE}"/>',
         f'<text x="{left}" y="34" font-size="20" font-weight="600" fill="{INK}">{title}</text>',
         f'<text x="{left}" y="58" font-size="14" fill="{MUTED}">{subtitle}</text>']
    # legend: swatch + words, so the state never rests on color alone
    lx = left
    for key in ('pass', 'gate', 'low'):
        fill, stroke, text = STATUS[key]
        s.append(f'<rect x="{lx}" y="78" width="14" height="14" rx="3" fill="{fill}"'
                 + (f' stroke="{stroke}" stroke-width="1"' if stroke else '') + '/>')
        s.append(f'<text x="{lx + 20}" y="90" font-size="13" fill="{INK}">{text}</text>')
        lx += 20 + len(text) * 7.2 + 28
    # recessive grid and y axis
    for v in (0, 0.25, 0.5, 0.75, 1.0):
        s.append(f'<line x1="{left}" x2="{W - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{GRID}" stroke-width="1"/>')
        s.append(f'<text x="{left - 10}" y="{y(v) + 4:.1f}" font-size="12" fill="{MUTED}" text-anchor="end">{v:.2f}</text>')
    s.append(f'<text x="18" y="{top + ph / 2:.0f}" font-size="13" fill="{MUTED}" text-anchor="middle" '
             f'transform="rotate(-90 18 {top + ph / 2:.0f})">{label}</text>')
    # pass line and batch mean, drawn behind the bars so they never cross a value
    avg = mean(r[2] for r in rows)
    for v, dash in ((0.95, '7 5'), (avg, '2 4')):
        s.append(f'<line x1="{left}" x2="{W - right}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{INK}" stroke-width="1.5" stroke-dasharray="{dash}"/>')
    # bars: 4px rounded top, anchored square to the baseline
    for i, (name, reqs, score, gates, short) in enumerate(rows):
        fill, stroke, _ = STATUS[status(score, gates)]
        cx = left + slot * (i + 0.5)
        x0, x1, yt, yb = cx - bw / 2, cx + bw / 2, y(score), y(0)
        r = 4
        s.append(f'<path d="M{x0:.1f},{yb:.1f} V{yt + r:.1f} Q{x0:.1f},{yt:.1f} {x0 + r:.1f},{yt:.1f} H{x1 - r:.1f} '
                 f'Q{x1:.1f},{yt:.1f} {x1:.1f},{yt + r:.1f} V{yb:.1f} Z" fill="{fill}"'
                 + (f' stroke="{stroke}" stroke-width="1"' if stroke else '') + '/>')
        # value inside the bar's top, clear of the reference lines; 3 decimals below 1 so 0.948 never reads as 0.95
        value = f'{score:.2f}' if score >= 1 else f'{score:.3f}'
        s.append(f'<text x="{cx:.1f}" y="{yt + 22:.1f}" font-size="14" font-weight="600" '
                 f'fill="{INK if status(score, gates) == "gate" else "#ffffff"}" text-anchor="middle">{value}</text>')
        s.append(f'<text x="{cx:.1f}" y="{yb + 22:.1f}" font-size="14" fill="{INK}" text-anchor="middle">{name}</text>')
        s.append(f'<text x="{cx:.1f}" y="{yb + 40:.1f}" font-size="12" fill="{MUTED}" text-anchor="middle">{reqs} reqs</text>')
        notes = short + (['Gates failed:', ', '.join(gates)] if gates else [])
        for k, note in enumerate(notes):
            s.append(f'<text x="{cx:.1f}" y="{yb + 62 + 16 * k:.1f}" font-size="11.5" fill="{MUTED}" text-anchor="middle">{note}</text>')
    # their labels in the right margin, pushed apart when the two lines are close
    labels = sorted([(y(0.95), 'Pass line 0.95'), (y(avg), f'Batch mean {avg:.3f}')])
    if labels[1][0] - labels[0][0] < 18:
        mid = (labels[0][0] + labels[1][0]) / 2
        labels = [(mid - 9, labels[0][1]), (mid + 9, labels[1][1])]
    for ly, text in labels:
        s.append(f'<text x="{W - right + 10}" y="{ly + 4:.1f}" font-size="12.5" fill="{INK}">{text}</text>')
    s.append('</svg>')
    return '\n'.join(s)


(OUT / 'part-a.svg').write_text(chart(
    PART_A, 'Part A: spec score per URS', '7 fresh runs, Nov 1 2026, commit 0b02281. Spec score = (A1 + A2 + A7 + A9) ÷ 4.',
    'Spec score'))
(OUT / 'part-b.svg').write_text(chart(
    PART_B, 'Part B: code score per URS', '7 fresh runs, Nov 1 2026, commit 0b02281. Code score = weighted checks × (requirements delivered)².',
    'Code score'))
