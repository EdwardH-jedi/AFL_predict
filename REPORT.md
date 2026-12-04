# REPORT — Repo audit for recruiter readiness

Date: 2026-08-12. Scope: full tracked tree (303 files) + all 10 commits of git history. No files were deleted, no git operations were performed. Deliverables: this file and `README.draft.md` only.

## ⚠️ Must fix before making public

No live credentials were found anywhere in the working tree or in git history — every match for key/token/password patterns is a documented placeholder (`your_odds_api_key_here`, `changeme-...`, `your_password_here`). The items below are hygiene and privacy issues, not leaked secrets.

1. **Real name and personal emails in git history (all 10 commits).** Author identities include `Soon Hyun Hwang <edwardhwang1223@gmail.com>` and `edwardh-jedi <shwa6649@sydney.edu.au>`. This is standard git metadata and many people publish it deliberately — but if you want it private, it cannot be removed without rewriting history (`git filter-repo --mailmap`) before the repo is ever pushed publicly. Decide before publishing; use GitHub's noreply email for future commits.
2. **Stray pip-output files committed at repo root: `=0.14`, `=0.44`, `=2.0`.** Artifacts of an unquoted `pip install pkg>=2.0` in PowerShell (the `>=` redirected output to a file). Harmless but they scream "accidental commit" on the repo landing page. Remove with `git rm`.
3. **`logs/daily_pipeline.log` is committed** and contains mojibake (broken Korean encoding), a PowerShell `NativeCommandError` dump, and local machine paths (`C:\Users\user\OneDrive\...`). `logs/` is also missing from `.gitignore` (recommend adding it — not added by me per the no-other-files rule). Remove the file with `git rm`.
4. **`reviews/` (15 files) is tracked despite being in `.gitignore`** (`.gitignore:38` — ignore rules don't untrack existing files). These are internal AI code-review transcripts (OpenAI Codex output) exposing absolute local paths and your iteration history. Fine if you're comfortable showcasing an AI-assisted workflow; otherwise `git rm -r --cached reviews/`.
5. **`settings.json` at repo root sets `"defaultMode": "bypassPermissions"`** — a Claude Code permission setting committed to the repo. Not a secret, but it's tooling config that doesn't belong in the project root and signals unreviewed autonomous-agent usage. Remove or move under (gitignored) `.claude/`.
6. **`"PRD — AFL Value Betting Research Sy.md"`** — a truncated-name duplicate of `PRD.md` at root. Remove one.

Checked and clean: no hardcoded API keys/tokens/connection strings in any tracked file or any historical version (patterns: generic key/secret/token/password assignments, `sk-`, `ghp_`, `AKIA`, `xox*`, JWTs, Discord webhook URLs, DB connection strings); no `.env` ever committed (`git ls-files` shows only `.env.example`; history shows no `.env`/`.pem`/`.key` ever added — your local `.env` exists but is untracked and ignored); no `node_modules`, no build artifacts, no large binaries (largest tracked file is 332 KB); no phone numbers. `ops/machine_workflows.md:223` contains `your_password_here@192.168.0.XXX` — placeholder, not a credential. Private-range IPs appear only as examples (`192.168.1.100`, `192.168.0.XXX`).

## Needs confirmation (blanks for you to fill)

Things I wanted in the README but could not verify from the code:

- **Any performance number.** Accuracy, ROI, P&L, CLV — the numbers in `CLAUDE.md`'s schema example (57.8% accuracy etc.) are documentation samples, and `storage/daily_summaries/*.json` are point-in-time artifacts, not a validated evaluation. A recruiter-facing README badly wants one honest backtest line ("expanding-window backtest over seasons X–Y: accuracy A%, log-loss B vs bookmaker baseline C"). Run `make backtest` and add it yourself.
- **Whether `alembic upgrade head` works on a fresh clone** — there's a test for it (`tests/test_alembic_fresh_db.py`) and a recent fix commit, but I didn't execute it. Marked "(unverified)" in the draft.
- **Whether `generate_predictions_json.py` runs without the DB** — it needs `data/processed/features_latest_2026.csv`, which is gitignored, so a fresh clone can't do the offline preview without running the pipeline first.
- **A dashboard screenshot** — `docs/demo.png` does not exist yet; the draft references it as a placeholder.
- **How much of the 2026 season the system has actually run** — daily summaries exist for April 8–18 plus role audits through July 4 (untracked), but I can't tell operational uptime from artifacts alone.

## Three biggest weaknesses

1. **The landing page undermines the work (≈2–3 hours).** The current `README.md` says the tree "should not be treated as merge-ready", and the root directory is cluttered with `=0.14`-style junk, internal docs, review transcripts, and two PRDs. Fix: adopt the draft README, delete items 2–6 above, add a screenshot, and move internal planning docs under `docs/` or out of the repo.
2. **No headline result (≈half a day).** The engineering exists to produce a defensible number — walk-forward backtests, bootstrap CIs, calibration diagnostics — but no result is surfaced anywhere a reviewer will look. Run the backtest, pick 2–3 honest metrics vs the bookmaker baseline, and put them in the README with the evaluation protocol stated.
3. **The demo isn't reachable from a fresh clone (≈half a day to a day).** Everything interesting is behind "run the pipeline with API keys first". Commit a small anonymised sample feature CSV (or a checked-in sample `predictions.json`) so `python serve.py` shows a populated dashboard within two minutes of cloning. Alternatively deploy the static dashboard with sample data to GitHub Pages.

## Recruiter first impression (blunt)

A recruiter giving this 60 seconds sees a repo whose own README says it isn't merge-ready, three files literally named `=0.14`, `=0.44`, `=2.0` at the top of the file listing, committed logs with broken encoding, and no screenshot, no demo, no numbers — and most will stop there, which is a shame, because five minutes deeper the substance is well above average for a personal project: structural leakage prevention with temporal splits that raise on violation, a bookmaker-anchored ensemble, hard/soft dependency orchestration with retry semantics, a live-readiness gate with quantified thresholds, Alembic migrations, a real pytest suite, and thoughtful ops docs for a two-machine deployment. The gap is entirely presentational: the engineering discipline inside the code is invisible from the outside, and right now the first impression is "abandoned experiment" when the truth is "serious research system that nobody tidied up for visitors." The fixes above total roughly two days of work.
