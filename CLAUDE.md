# CLAUDE.md — AFL_predict project guide

Paper-trading AFL betting research system. **Analytics and alerts only — no
automatic bet placement.** The dashboard surfaces model performance,
recommendations and bankroll state; it never executes wagers.

## Layout (top level)

```text
api/                 FastAPI service: /dashboard/*, /api/dashboard/*, /discord/*
collectors/          raw data ingestion (AFL fixtures, TAB odds, weather, Discord)
config/              environment-driven settings (.env)
db/                  SQLAlchemy models + Alembic migrations
features/            feature engineering (ELO, form, rest, venue, H2H, travel, weather)
models/              prediction + calibration models (logistic, XGBoost, Poisson, Elo)
evaluation/          metrics, live-readiness gate, CLV tracker
orchestration/       daily pipeline jobs (ingest → features → train → recommend → settle → notify)
backtesting/         walk-forward backtests, tuner scripts
static/dashboard.html        legacy Chart.js dashboard (live)
static/quant-dashboard/      Quant dashboard from the Claude Design handoff
tests/               pytest suite
generate_predictions_json.py CSV → predictions.json converter (this file)
serve.py             stdlib HTTP server for standalone dashboard preview
```

## Data flow: pipeline → predictions.json → dashboard

```
┌─────────────────────────────────────────────────────────────────────────┐
│ collectors/  raw fixtures, odds, weather, player availability           │
└──────────┬──────────────────────────────────────────────────────────────┘
           │
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ features/feature_builder.py                                             │
│   DatasetBuilder runs each extractor, produces a flat feature DataFrame │
│   (one row per match) and persists it to parquet + the                  │
│   match_features DB table.                                              │
└──────────┬──────────────────────────────────────────────────────────────┘
           │                                            (optional CSV export)
           │  data/processed/features_latest_2026.csv  ←────────────────┐
           ▼                                                            │
┌─────────────────────────────────────────────────────────────────────────┐
│ models/                                                                  │
│   logistic_baseline, xgboost_model, poisson_model, elo_baseline,         │
│   bookmaker_baseline, calibrated_model (Isotonic / Platt).               │
│   Ensembled by config.settings.ensemble_weight_* in                       │
│   orchestration/jobs/generate_recommendations.py.                         │
└──────────┬──────────────────────────────────────────────────────────────┘
           │
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ orchestration/jobs/generate_recommendations.py                          │
│   Writes Prediction + Recommendation rows to the DB and emits the daily │
│   storage/daily_summaries/YYYY-MM-DD.json artifact.                     │
│   (Discord notification: orchestration/jobs/notify_bets.py)             │
└──────────┬──────────────────────────────────────────────────────────────┘
           │
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ python generate_predictions_json.py                                     │
│   Reads the feature CSV and emits static/quant-dashboard/predictions.json│
│   in the shape the dashboard expects:                                   │
│   { generated_at, season, round, games[], summary, performance }.       │
└──────────┬──────────────────────────────────────────────────────────────┘
           │
           ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ static/quant-dashboard/                                                  │
│   index.html boots, data.jsx ships dummy data immediately, then fetches  │
│   ./predictions.json and overlays game cards + KPI numbers when present. │
│   If the file is missing it logs and stays on the bundled dummy dataset. │
│   When served behind FastAPI, live-data.jsx ALSO overlays from           │
│   /dashboard/* endpoints (whichever resolves later wins for re-render).  │
└─────────────────────────────────────────────────────────────────────────┘
```

## Two ways to run the dashboard

### A — full stack (FastAPI + DB; preferred when developing the system)

```bash
make serve   # uvicorn api.main:app --reload --port 8000
# open http://localhost:8000/static/quant-dashboard/index.html
```

`live-data.jsx` queries `/dashboard/performance`, `/dashboard/bankroll`,
`/dashboard/recommendations`, `/dashboard/freshness`, `/dashboard/readiness`,
`/dashboard/clv`, and `/discord/status`. The status banner under the topbar
reports what was overlaid.

### B — standalone preview (no FastAPI, just a JSON file)

```bash
python generate_predictions_json.py            # writes static/quant-dashboard/predictions.json
python serve.py                                 # serves on http://localhost:8080
# open http://localhost:8080/
```

`data.jsx` fetches `./predictions.json`. Missing file → dummy fallback.
This is the mode the design handoff was wired for; it gives an offline
preview of the latest model output without standing up the backend.

## predictions.json schema (contract between Python and the dashboard)

```jsonc
{
  "generated_at": "2026-05-11T08:00:00",
  "season": 2026,
  "round": 12,
  "games": [
    {
      "home_team": "Collingwood",
      "away_team": "Carlton",
      "game_date": "2026-05-11",
      "venue": "MCG",
      "model_prediction": "Collingwood",
      "home_win_prob": 0.67,
      "confidence": "HIGH",           // LOW | MED | HIGH (banded from prob)
      "bet_recommended": true,
      "bet_amount": 4.50,             // AUD, paper
      "tab_odds": 1.85,
      "xgboost_prob": 0.65,
      "poisson_prob": 0.70,
      "elo_prob": 0.66
    }
  ],
  "summary": {
    "total_bets_today": 2,
    "total_amount": 9.00,
    "paper_trade": true
  },
  "performance": {
    "total_predictions": 45,
    "correct": 26,
    "accuracy": 0.578,
    "total_pnl": -3.50,
    "current_streak": 3
  }
}
```

The Python generator is tolerant to missing CSV columns — fields it cannot
resolve are emitted as `null` or zero so the dashboard still renders.

## Operational notes

- **Paper trading only.** `notify_bets.py` posts Discord messages, never
  places wagers. `tab_tracking.py` records manually-placed bets for audit;
  it does not interact with any sportsbook account.
- **Live readiness** lives in `evaluation/live_readiness.py`. Even when the
  report returns `ready`, transition to live is a manual operator decision.
- **Secrets** (Discord, odds API) stay in `.env`. Never commit credentials.
- **Daily pipeline:** `make pipeline` or `python -m orchestration.daily_pipeline`.

## Useful Make targets

| Target | Purpose |
|---|---|
| `make serve` | Start FastAPI on :8000 |
| `make pipeline` | Run the full daily pipeline manually |
| `make daily-summary` | Write today's `storage/daily_summaries/{date}.json` |
| `make readiness` | Evaluate the live-readiness gate |
| `make clv` | Print CLV summary across settled bets |
| `make notify` | Send today's value picks to the Discord webhook |
| `make gate` | Validity gate (leakage audit, adversarial AUC, ensemble vs Elo/bookmaker) -> `docs/gate_results.md`; `ARGS=--final-eval` unlocks the 2026 holdout |
| `make odds-coverage` | Bookmaker-odds coverage per season |
| `make test` | Run pytest |
| `make lint` | `ruff check .` |

## Two-machine operation (RX 6600 + RTX 5080)

The system runs across two Windows machines sharing one PostgreSQL DB:

| Machine | NODE_ROLE | Duty |
|---|---|---|
| RX 6600 desktop | `collector` | **24/7**: PostgreSQL host, FastAPI :8000, daily ingestion (fixtures/odds/weather) |
| RTX 5080 main | `predictor` | On-demand: feature build, inference, recommendations, Discord notify, weekly CUDA training |

`orchestration/daily_pipeline.py` filters its job list by `NODE_ROLE` (.env).
**Canonical schedule, failure modes, and setup-script caveats: `ops/orchestration_24_7.md`**
(install steps: `ops/machine_workflows.md`). When schedules in docs/scripts
disagree, `ops/orchestration_24_7.md` wins.

## 하네스: AFL Predict 역할 감사

**목표:** 데이터 → 피처 → 모델 → 리스크 → 리뷰의 일일 체인을 역할별 감사 잡으로 점검한다.

**에이전트:** 2026-12-04부터 역할 에이전트 5종(data-steward, feature-engineer,
model-engineer, risk-manager, quant-reviewer)은 폐지하고 리뷰 기능을
`backtest-judge` 하나로 합쳤다. 구현은 Opus 메인 세션이 한다 (AI workflow 블록 참고).

**실행 규칙:**
- 데이터/피처/모델/스테이킹/평가 변경은 Opus가 구현하고 `backtest-judge`가 판정한다.
- 단순 질문/조회는 에이전트 없이 직접 응답해도 무방.
- 파이프라인 역할 감사 잡 `orchestration/jobs/roles/*.py`는 그대로 돈다 (일일 자동 감사). 그 산출물은 `backtest-judge`의 참고 증거다.

**변경 이력:**
| 날짜 | 변경 내용 | 대상 | 사유 |
|------|----------|------|------|
| 2026-07-04 | 하네스 컨텍스트 등록 (에이전트 5종은 기존재) + 듀얼 머신 운영 섹션 추가 | CLAUDE.md, ops/orchestration_24_7.md | 하네스 드리프트 해소, RX6600 24h 운영 기준 수립 |
| 2026-12-04 | 역할 에이전트 5종 폐지, 리뷰 기능을 backtest-judge로 통합 | CLAUDE.md, .claude/agents/backtest-judge.md | AI_WORKFLOW.md §8.3: 모델 비평가는 하나 |

<!-- ai-workflow:start -->
## AI workflow (AI_WORKFLOW.md v1, profile §8.3)

Full adaptation notes: `docs/ai-workflow-adaptation.md`. Roles: Opus implements,
Codex (`codex exec`) reviews diffs, Gemini (`agy`) researches and takes
`lane: gemini` tasks only. Lanes are fixed in todo.md; never re-route. Judges see
only the task line, the diff, screenshots and refs. Verdicts go to
`.court/verdicts/` (gitignored). Edward approves every merge to main.
The court (judges) runs on the MacBook. The MacBook has no AFL data or GPU, so
gate, ablation and training runs happen on the RTX 5080 PC and their output
(`docs/gate_results.md`) is handed to the judges.

## Checks
Run from the repo root (Python 3.11 venv). On Windows use the `python -m` forms;
`make` may not be installed.
- `python -m pytest tests/ -q` — whole suite, ~15 s, no DB or network needed
  (CI env: `APP_ENV=development API_SECRET_KEY=ci-test-secret DB_URL=sqlite:///:memory: MPLBACKEND=Agg`)
- `python -m ruff check . --ignore E501` — blocking lint, same as CI
- `python -m ruff check . --exit-zero --statistics` — E501 debt report, non-blocking
- `python -m evaluation.gate --device cuda` — validity gate → `docs/gate_results.md`.
  Needs the features parquet in `storage/`; RTX 5080 PC only. Never pass
  `--final-eval` without Edward.
- `python tools/experiments/feature_ablation.py <features.parquet> --device cuda` — feature-group ablation, PC only
- `python -m orchestration.jobs.train_models` — training, PC only

## Screens
- Quant dashboard, standalone: `python generate_predictions_json.py && python serve.py`,
  screenshot `http://localhost:8080/` with Playwright at 1440×900 and 390×844.
- Quant dashboard, full stack: `python -m uvicorn api.main:app --port 8000`,
  then `http://localhost:8000/static/quant-dashboard/index.html`.
- Public results page: `tools/web/build_page.py` (see `tools/web/README.md`).

## Recordings
- None required today. When the AFL-ground dashboard gets animation (match
  records building up), record the load and one round update with Playwright
  video for `judge-3-motion`.

## Screen rubric
1. Every number on screen traces to `predictions.json` or a `/dashboard/*`
   endpoint; dummy data is labelled as dummy.
2. Accuracy / Brier / log loss panels show the baseline (Elo, bookmaker) next to
   the model; no accuracy number without its sample size.
3. Paper-trading status is visible; nothing reads as a live-bet instruction.
4. Probabilities shown as %, consistent decimals; team names match the AFL list.
5. Readable at 390 px wide; no horizontal scroll.

## Design refs
- `~/Desktop/Design-Reference-Library` via `ref-curator` (3–5 refs) for the
  planned AFL-ground dashboard. Existing handoff: `static/quant-dashboard/`.

## High-risk paths
- `db/migrations/**`, `db/models/**`, `alembic.ini` — Postgres/SQLite schema
- `features/holdout.py`, anything that unlocks the 2026 holdout, `--final-eval`
- `evaluation/gate.py` thresholds (changing the judge's own bar)
- `config/settings.py` secrets handling, `.env*`, Discord/odds API keys
- any code that could place a real bet or contact a sportsbook account
- deleting `data/`, `storage/` or model artifacts; git history rewrites

## Extra judges
- `backtest-judge` (`.claude/agents/backtest-judge.md`) — the **one** model
  critic (absorbed the old role agents). Mandatory on any task touching
  `features/`, `backtesting/`, `models/`, `evaluation/`,
  `orchestration/jobs/train_models.py`, `generate_recommendations.py`, staking,
  splits, training, calibration or ensemble weights (risk mid or higher).
  Leakage → ESCALATE; worse metric than the previous gate → FIX.
- Codex j2 brief must include: "Look for future leakage: features for match t
  using data at or after t's kickoff, unshifted rolling windows, fits on the test
  fold, random splits."
<!-- ai-workflow:end -->
