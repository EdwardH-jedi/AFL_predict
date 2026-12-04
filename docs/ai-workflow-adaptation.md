# AI workflow adaptation — EdwardH-jedi/AFL_predict
Profile used: 8.3 (AFL_predict)
Machine: cloud container (Linux), not Edward's MacBook or RTX 5080 PC   Tools found: claude ✓ (2.1.336), codex ✗, agy ✗
Tool availability above is for the cloud session that did this adaptation. **Re-check on the MacBook and the PC**
(`claude --version`, `codex --version`, `agy --version`) and update this line. Missing tools were not worked around.

Court (judges) runs on: **MacBook** (Edward, 2026-12-04). It has no AFL data and no GPU, so gate / ablation /
training run on the RTX 5080 PC and the judges read the committed `docs/gate_results.md`.

Adapted on 2026-12-04 on branch `chore/ai-workflow-adaptation`, stacked on `feat/era-features-calibration` (PR #9).

## Checks (verified by running once)
- `python -m pytest tests/ -q` → pass (411 passed, 1 skipped, 11 s; Python 3.13 here, CI uses 3.11; env `APP_ENV=development API_SECRET_KEY=ci-test-secret DB_URL=sqlite:///:memory: MPLBACKEND=Agg`)
- `python -m pytest tests/ -q -m "not slow"` → pass (410 passed, 1 skipped, 1 deselected)
- `python -m ruff check . --ignore E501` (CI blocking lint) → pass
- `python -m ruff check . --exit-zero --statistics` → 198 × E501 (non-blocking debt; ci.yml comment still says 37)
- `python -m evaluation.gate --device cuda` → not run (needs the features parquet in `storage/` and real data; AFL data sources are blocked from the cloud; GPU on the PC). Last committed result: `docs/gate_results.md` at `c3b125d`.
- `python tools/experiments/feature_ablation.py <parquet> --device cuda` → not run (same reason)
- `python -m orchestration.jobs.train_models` → not run (same reason)
- `make <target>` → works where `make` exists; on the Windows PC use the `python -m` forms from the Makefile.

## Screens / Recordings
- Screens: standalone quant dashboard (`python generate_predictions_json.py && python serve.py` → `http://localhost:8080/`),
  or full stack (`uvicorn api.main:app --port 8000` → `/static/quant-dashboard/index.html`). Playwright screenshots at
  1440×900 and 390×844 for `judge-3-screen`. Public results page: `tools/web/build_page.py`.
- Recordings: none today. Needed once the AFL-ground dashboard animates (match records building up): Playwright video of
  page load plus one round update, for `judge-3-motion`.

## Risk map for this repo
- low: `tests/**` (not changing assertions on leakage/holdout), docs, `tools/web/**` page builder, ruff/E501 cleanup,
  collector parsing fixes with tests, `ops/**` scripts that don't touch schedules on the 24/7 box.
- mid: `features/**`, `backtesting/**`, `models/**`, `orchestration/jobs/train_models.py`, ensemble weights in
  `config/settings.py`, calibration, `generate_recommendations.py`, staking/risk rules, `api/**` responses the dashboard
  shows, `static/quant-dashboard/**` and any dashboard UI, Discord message content. All model/feature/split/training
  work is mid at least and needs `backtest-judge`.
- high: `db/migrations/**`, `db/models/**`, `alembic.ini` (schema), `features/holdout.py` and anything that unlocks the 2026
  holdout or uses `--final-eval`, `evaluation/gate.py` thresholds, secrets (`.env*`, API keys, Discord webhook),
  anything that could place a real bet, deleting `data/`/`storage/`/model artifacts, git history rewrites.

## Lane rules for this repo
- gemini lane allowed for: data-loader / collector unit tests with fixture files, FastAPI endpoint scaffolding plus its
  tests, test fixtures, E501 line-wrapping in non-model files — risk low only, with a pytest or ruff command as the
  done-when.
- never gemini: anything in `features/`, `backtesting/`, `models/`, `evaluation/`, training, calibration, ensemble
  weights, staking, schema, holdout, secrets, dashboard UI.

## Extra judges
- backtest-judge — any task touching features, splits, training, calibration or ensemble weights — created ✓
  (`.claude/agents/backtest-judge.md`, model sonnet, Read/Grep/Glob/Bash)

## Deviations from AI_WORKFLOW.md
- **Current-focus branch.** The profile names `feat/valid-ensemble-backtest`. That branch is stale: its work
  (`3c59354`) is included in `feat/era-features-calibration` (PR #9, three more feature commits on top). This
  adaptation treats PR #9's branch as current.
- **Stack.** The profile says "local Postgres in Docker". The repo has no Docker files; it defaults to SQLite and runs
  Postgres natively on the RX 6600 collector box (`ops/orchestration_24_7.md`). The model set also includes logistic
  regression and a bookmaker-implied baseline, not only XGBoost + Poisson + Elo.
- **Baselines in backtest-judge.** The profile asks for ELO-only and naive home-team baselines. The repo's gate already
  compares against Elo and the bookmaker (stricter) with paired-bootstrap CIs; the judge keeps both and adds the naive
  home-team baseline and accuracy, computed read-only from walk-forward predictions when available (the gate does not
  emit them yet; adding them to the gate is product code and was not done).
- **"Worse than the previous commit."** Interpreted as "worse than the last committed `docs/gate_results.md`", since
  gate output carries its commit hash. `ensemble_vs_bookmaker` FAIL and adversarial AUC 0.654 are the known baseline,
  not new regressions.
- **`.claude/` was fully gitignored.** `.gitignore` now ignores `.claude/*` except `.claude/agents/backtest-judge.md`,
  so the judge is shared across machines while local settings and the five existing role agents stay local. `.court/`
  added to `.gitignore`.
- **Existing role harness retired.** `CLAUDE.md` had a 5-agent role harness (data-steward, feature-engineer,
  model-engineer, risk-manager, quant-reviewer) that delegated implementation to sub-agents. Edward chose to merge them:
  their review duties (leakage, calibration/CLV/bootstrap CIs, odds coverage, paper-trade and staking rules) are now
  checks 1–6 of `backtest-judge`; implementation goes to the Opus main session (§1.2). The nightly audit jobs in
  `orchestration/jobs/roles/*.py` are product code and keep running; their artifacts are supporting evidence for the
  judge. The old agent files were local only (gitignored), so delete them on each machine:
  `.claude/agents/{data-steward,feature-engineer,model-engineer,risk-manager,quant-reviewer}.md`.
- **Windows.** The training PC uses PowerShell, where `make` may be missing; checks are listed as `python -m ...`.

## Decisions (2026-12-04)
1. Role agents → merged into `backtest-judge` (Edward).
2. Naive home-team baseline + accuracy in `evaluation/gate.py` → yes, as a follow-up task, not in this PR (product
   code): `- [ ] T1 Add naive home-team baseline and accuracy rows to the validity gate (risk: mid, lane: opus) — done when: docs/gate_results.md shows ensemble vs home-baseline dBrier/dLogLoss with 95% CIs and accuracy for ensemble, Elo, bookmaker, home-baseline; tests/test_gate_run.py covers the new rows.`
   Until then the judge computes them ad hoc (claude's call, Edward delegated).
3. `feat/valid-ensemble-backtest` → delete the remote branch after PR #9 merges; every commit on it is already in
   PR #9's branch (checked with `git merge-base --is-ancestor`). Edward's PC still has it checked out locally; switch
   that clone to `main` after the merge (claude's call).
4. Court runs on the MacBook (Edward).
5. `.claude/agents/` in git → only `backtest-judge.md` is tracked; everything else under `.claude/` stays local
   (claude's call: the other agents are retired, and local settings must not be committed).

## Questions for Edward
None open.
