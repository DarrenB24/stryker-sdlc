# Final report (D5)

`StrykerIT_CodingFactory_FinalReport.docx` (and its PDF) is the brief's D5: findings, measured results, risk register,
governance proposal and recommendation, from the final batch in `evals/runs/2026-11-13` (scored Nov 24–25).

Every number is regenerated from the run data, so edit the scripts, not the .docx, and rebuild:

| Step | Command (from this folder) | What it does |
|---|---|---|
| 1 | `python3 data.py` | Reads each build's evaluator report (re-score overrides first) and the usage rows from `evals/RUNLOG.md` and `evals/BASELINES.md`; writes `data.json` |
| 2 | `python3 figs.py` | Draws the charts in `figs/f-*.png` (needs `matplotlib`) |
| 3 | `NODE_PATH=<dir>/node_modules node build.cjs` | Writes the .docx from `content.cjs` (needs the `docx` npm package) |
| 4 | `soffice --headless --convert-to pdf StrykerIT_CodingFactory_FinalReport.docx` | Optional PDF copy |

- `content.cjs` holds the text. `{fig:id}` and `{tab:id}` become numbered references.
- `figs/d-*.png` are diagrams reused from the DR2 deck. `figs/f-*.png` are drawn by `figs.py`.
- The model comparison in Section 5.6 (Haiku, Sonnet, Opus on Taskboard, two rounds each) uses the values from Rohit's
  results slide. Its per-run data is not in the repository.
