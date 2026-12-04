# AFL Predict

A paper-trading research system that predicts Australian Football League match outcomes, compares them against bookmaker odds, and tracks whether the model would have made money — built as a personal quant-research project. It never places bets; it produces analytics, recommendations, and Discord alerts only.

![demo](docs/demo.png)

Screen to capture here: the quant dashboard (`static/quant-dashboard/index.html`) with a real `predictions.json` loaded — the game cards with per-model win probabilities (XGBoost / Poisson / Elo), Kelly stake sizes, and the KPI row are the single most convincing view of the whole pipeline working end to end.

## Tech stack

Python 3.11 with FastAPI, SQLAlchemy + Alembic (SQLite for dev, PostgreSQL in production), and pandas/scikit-learn/XGBoost/statsmodels for modelling. The dashboard is a static React (JSX, no build step) app served either by FastAPI or a stdlib HTTP server; a separate Vite/React/TypeScript scaffold under `frontend/` is an in-progress replacement. Tests use pytest; linting is ruff.

## Architecture

The design goal is to make backtest results trustworthy, which drives three decisions visible in the code. First, leakage prevention is structural, not aspirational: every feature extractor implements a single-pass, chronologically-ordered contract (`features/extractors/base.py`) so features for a match can only use information available before kickoff, and train/test splits are strictly temporal by season — `backtesting/splits.py` raises a `LeakageError` if any training row postdates a test row. Second, predictions are an ensemble anchored to the bookmaker baseline (weights in `config/settings.py`: bookmaker 0.30, XGBoost 0.35, Poisson 0.25, Elo 0.10), which trades some upside for calibration — the market prior keeps the model honest where its own signal is thin. Third, the daily pipeline (`orchestration/daily_pipeline.py`) distinguishes hard dependencies (ingestion, feature build — failure skips downstream jobs) from soft ones (notifications, summaries — failure degrades gracefully), with retry only on network-bound jobs. Real-money risk is fenced off by configuration: `PAPER_TRADE_ONLY` defaults to true, Kelly stakes are hard-capped at 5%, and a live-readiness gate (`evaluation/live_readiness.py`) requires 100+ settled paper bets, bounded drawdown, and calibration error under 6% before a live trial is even suggested — and even then the switch is a manual operator decision. The system runs split across two machines (a 24/7 collector node and an on-demand GPU predictor node) sharing one PostgreSQL database, selected via a `NODE_ROLE` environment variable.

## Running locally

```bash
# Python 3.11
python -m venv .venv
source .venv/bin/activate          # Windows: .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cp .env.example .env               # defaults work; API keys optional
alembic upgrade head               # build the SQLite schema (unverified)
make serve                         # FastAPI on :8000
make test                          # pytest suite
```

For an offline dashboard preview without the backend:

```bash
python generate_predictions_json.py   # needs a feature CSV export (unverified)
python serve.py                       # dashboard on http://localhost:8080
```

All `make` targets above map directly to commands in the `Makefile`. The two steps marked (unverified) were not executed as part of writing this document.

## Known limitations / next steps

Odds coverage depends on a free-tier external API (500 requests/month), and TAB availability on that tier is still unconfirmed (`TAB_BOOKMAKER_CONFIRMED` gate). The Vite/TypeScript frontend is a scaffold, not yet wired to replace the static dashboard. Model performance has not been validated against enough settled bets to pass the system's own live-readiness gate.
