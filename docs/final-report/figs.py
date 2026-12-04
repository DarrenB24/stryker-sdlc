"""Report figures from data.json (needs matplotlib). Run from this folder: python3 figs.py"""
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
matplotlib.rcParams['text.usetex'] = False
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

HERE = Path(__file__).parent
D = json.loads((HERE / 'data.json').read_text())
ROWS, TOT = D['rows'], D['totals']
TYPES = ['single', 'parallel', 'alone', 'with-spec']
COL = {'single': '#8FB3D9', 'parallel': '#156082', 'alone': '#8C8C8C', 'with-spec': '#E5AE00'}
MARK = {'single': 'o', 'parallel': 's', 'alone': 'D', 'with-spec': '^'}
INK, MUTED, GRID = '#1F1F1F', '#5A5A5A', '#E3E6EA'
plt.rcParams.update({'font.family': 'Arial', 'font.size': 10, 'axes.edgecolor': '#9AA1A9', 'axes.labelcolor': INK,
                     'xtick.color': MUTED, 'ytick.color': MUTED, 'axes.spines.top': False, 'axes.spines.right': False,
                     'legend.frameon': False, 'savefig.dpi': 220})


def label(t):
    return TOT[t]['label']


def save(fig, name):
    fig.savefig(HERE / 'figs' / f'{name}.png', bbox_inches='tight', facecolor='white')
    plt.close(fig)
    print('wrote', name)


def scenarios():
    fig, ax = plt.subplots(figsize=(7.2, 7.4))
    h = 0.19
    names = [f"{r['name']}\n{r['req']} req." for r in ROWS]
    for j, t in enumerate(TYPES):
        for i, r in enumerate(ROWS):
            c = r[t]; pct = 100 * c['pass'] / c['n']; y = i + (j - 1.5) * h
            ax.barh(y, max(pct, 0.8), h * 0.92, color=COL[t], label=label(t) if i == 0 else None)
            ax.text(max(pct, 0.8) + 1.2, y, f"{c['pass']}/{c['n']}", va='center', fontsize=7.2, color=INK)
    ax.set_yticks(range(len(ROWS)), names, fontsize=9)
    ax.invert_yaxis()
    ax.set_xlim(0, 112); ax.set_xticks([0, 25, 50, 75, 100], ['0%', '25%', '50%', '75%', '100%'])
    ax.xaxis.grid(True, color=GRID); ax.set_axisbelow(True)
    ax.axhline(5.5, color='#9AA1A9', lw=0.8, ls='--')
    ax.set_xlabel('Black-box scenarios passed (% of the URS’s scenarios; label = passed/total)')
    ax.legend(loc='upper center', bbox_to_anchor=(0.45, 1.07), ncol=4, fontsize=8.5, handlelength=1.2, columnspacing=1.2)
    save(fig, 'f-scenarios')


def by_size():
    fig, ax = plt.subplots(figsize=(6.8, 3.0))
    groups = [('small_pass', 'Small URSs (6 of them, 5–11 req.)'), ('big_pass', 'Large URSs (4 of them, 15–24 req.)')]
    h = 0.19
    for j, t in enumerate(TYPES):
        for i, (k, _) in enumerate(groups):
            p, n = TOT[t][k]; y = i + (j - 1.5) * h
            ax.barh(y, 100 * p / n, h * 0.92, color=COL[t], label=label(t) if i == 0 else None)
            ax.text(100 * p / n + 1, y, f'{p}/{n} ({100 * p / n:.0f}%)', va='center', fontsize=8)
    ax.set_yticks([0, 1], [g[1] for g in groups]); ax.invert_yaxis()
    ax.set_xlim(0, 118); ax.set_xticks([0, 25, 50, 75, 100], ['0%', '25%', '50%', '75%', '100%'])
    ax.xaxis.grid(True, color=GRID); ax.set_axisbelow(True)
    ax.set_xlabel('Scenarios passed, summed over the URSs in each group')
    ax.legend(loc='lower center', bbox_to_anchor=(0.45, 1.0), ncol=4, fontsize=8, handlelength=1.2, columnspacing=1.0)
    save(fig, 'f-size')


def cost_per_build():
    fig, ax = plt.subplots(figsize=(6.8, 3.6))
    for t in TYPES:
        xs = [r['req'] for r in ROWS]; ys = [r[t]['cost'] for r in ROWS]
        ax.scatter(xs, ys, s=34, marker=MARK[t], color=COL[t], label=label(t), zorder=3, edgecolor='white', linewidth=0.6)
    ax.set_yscale('log')
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f'${v:g}'))
    ax.set_xlabel('URS size (requirements)'); ax.set_ylabel('Model cost per build (USD, log scale)')
    ax.yaxis.grid(True, color=GRID, which='major'); ax.set_axisbelow(True)
    ax.set_xticks([5, 6, 11, 15, 16, 20, 24])
    ax.legend(loc='upper left', fontsize=8.5)
    save(fig, 'f-cost')


def value():
    fig, ax = plt.subplots(figsize=(6.8, 3.4))
    for t in TYPES:
        x, y = TOT[t]['cost'], TOT[t]['pass']
        ax.scatter([x], [y], s=110, marker=MARK[t], color=COL[t], zorder=3, edgecolor='white', linewidth=0.8)
        dy = {'single': -9, 'parallel': 6, 'alone': -9, 'with-spec': 6}[t]
        ax.annotate(f"{label(t)}\n{y}/134 for \\${x:,.0f}  (\\${TOT[t]['cost_per_pass']:.2f} per passed scenario)",
                    (x, y), xytext=(10, dy), textcoords='offset points', fontsize=8, color=INK, va='center')
    ax.set_xscale('log'); ax.set_xlim(15, 2500); ax.set_ylim(40, 125)
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f'${v:,.0f}'))
    ax.set_xlabel('Total model cost for all 10 builds (USD, log scale)'); ax.set_ylabel('Scenarios passed (of 134)')
    ax.grid(True, color=GRID); ax.set_axisbelow(True)
    save(fig, 'f-value')


def tokens_per_req():
    fig, ax = plt.subplots(figsize=(6.8, 3.4))
    for t in TYPES:
        xs = [r['req'] for r in ROWS]; ys = [r[t]['tok_m'] * 1000 / r['req'] for r in ROWS]
        ax.scatter(xs, ys, s=34, marker=MARK[t], color=COL[t], label=label(t), zorder=3, edgecolor='white', linewidth=0.6)
    ax.axhline(500, color='#B03A2E', ls='--', lw=1)
    ax.text(24.6, 520, 'R4 limit: 500k tokens per requirement', ha='right', va='bottom', fontsize=8, color='#B03A2E')
    ax.set_yscale('log')
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f'{v / 1000:g}M' if v >= 1000 else f'{v:g}k'))
    ax.set_xlabel('URS size (requirements)'); ax.set_ylabel('Tokens per requirement (log)')
    ax.set_xticks([5, 6, 11, 15, 16, 20, 24]); ax.yaxis.grid(True, color=GRID); ax.set_axisbelow(True)
    ax.set_yticks([200, 500, 1000, 2000, 5000]); ax.minorticks_off()
    ax.legend(loc='lower center', bbox_to_anchor=(0.5, 1.0), fontsize=8, ncol=4, handletextpad=0.3, columnspacing=1.0)
    save(fig, 'f-tokens')


# Rohit's model comparison: Taskboard URS, two rounds per model, nothing else changed (values from his results slide;
# the per-run data is not in the repository)
MODELS = [  # name, cost mean, (lo, hi), minutes mean, (lo, hi), times asked a person per round
    ('Haiku', 0.70, (0.53, 0.87), 29, (20, 38), (3, 1)),
    ('Sonnet', 6.17, (3.93, 8.41), 11, (7, 15), (3, 0)),
    ('Opus', 15.37, (15.03, 15.71), 23, (21, 24), (0, 0)),
]


def models():
    fig, axes = plt.subplots(1, 3, figsize=(7.0, 2.7))
    names = [m[0] for m in MODELS]
    cols = ['#8FB3D9', '#156082', '#0B3B52']
    panels = [('Cost per build (USD)', [m[1] for m in MODELS], [m[2] for m in MODELS], lambda v: f'${v:.2f}'),
              ('Time per build (min)', [m[3] for m in MODELS], [m[4] for m in MODELS], lambda v: f'{v:g} min'),
              ('Times it asked a person', [sum(m[5]) / 2 for m in MODELS], [(min(m[5]), max(m[5])) for m in MODELS], lambda v: f'{v:g}')]
    for ax, (title, vals, rng, fmt) in zip(axes, panels):
        err = [[v - lo for v, (lo, hi) in zip(vals, rng)], [hi - v for v, (lo, hi) in zip(vals, rng)]]
        ax.bar(names, vals, color=cols, width=0.6, yerr=err, capsize=3, error_kw={'ecolor': '#5A5A5A', 'elinewidth': 0.9})
        top = max(hi for lo, hi in rng)
        for i, v in enumerate(vals):
            ax.text(i, rng[i][1] + top * 0.04, fmt(v), ha='center', va='bottom', fontsize=8, color=INK)
        ax.set_ylim(0, top * 1.22)
        ax.set_title(title, fontsize=9.5, color=INK, loc='left')
        ax.yaxis.grid(True, color=GRID); ax.set_axisbelow(True)
        ax.tick_params(axis='y', labelsize=8)
    fig.tight_layout(w_pad=1.6)
    save(fig, 'f-models')


if __name__ == '__main__':
    (HERE / 'figs').mkdir(exist_ok=True)
    scenarios(); by_size(); cost_per_build(); value(); tokens_per_req(); models()
