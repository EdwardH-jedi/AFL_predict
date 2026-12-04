"""Feature-group ablation: adversarial AUC and walk-forward ensemble skill with groups removed.

Answers "does dropping venue / travel features fix adversarial validation without costing skill?"
using the gate's own code (adversarial_validation, NestedTuner, ensemble_walk_forward,
paired_vs_baseline). Holdout 2026 stays locked (training_frame, final_eval=False). No DB needed.

Usage (repo root):
  python tools/experiments/feature_ablation.py <features.parquet> [--trials 100] [--device cuda]
      [--variants baseline,no_venue,no_travel,no_venue_travel] [--out data/experiments/ablation.md]

Per variant it reports:
  adv_auc_all    gate definition: every numeric non-identifier column (mean of 3 seeds)
  adv_auc_model  only columns some model actually reads (logistic/XGBoost/Poisson features)
  ensemble vs Elo / bookmaker: dBrier, dLogLoss, 95% paired-bootstrap CIs (negative = better)
On CPU set OMP_NUM_THREADS=1 (XGBoost thread oversubscription).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root
from backtesting.ensemble_wf import ensemble_walk_forward, paired_vs_baseline  # noqa: E402
from backtesting.nested_tuning import NestedTuner  # noqa: E402
from evaluation.gate import adversarial_validation  # noqa: E402
from features.holdout import training_frame  # noqa: E402
from models import logistic_baseline, poisson_model, xgboost_model  # noqa: E402

VENUE = ["home_venue_win_rate", "away_venue_win_rate", "venue_home_advantage"]
TRAVEL = ["home_travel_km", "away_travel_km", "travel_km_diff",
          "home_interstate_travel", "away_interstate_travel"]
GROUPS = {
    "baseline": [],
    "no_venue": VENUE,
    "no_travel": TRAVEL,
    "no_venue_travel": VENUE + TRAVEL,
}
MODEL_COLS = set(logistic_baseline.FEATURE_COLS) | set(xgboost_model.FEATURE_COLS) | set(
    poisson_model.FEATURE_COLS_SCALED) | set(poisson_model.GLM_FEATURES)
KEEP_ALWAYS = {"match_id", "season", "round_number", "home_team_id", "away_team_id", "match_time",
               "home_win", "home_score", "away_score", "is_final"}


def adv(df: pd.DataFrame, seeds=(0, 1, 2)) -> tuple[float, list[str]]:
    runs = [adversarial_validation(df, seed=s) for s in seeds]
    return float(np.mean([r[0] for r in runs])), runs[0][4]


def run_variant(df: pd.DataFrame, name: str, trials: int, device: str) -> dict:
    drop = [c for c in GROUPS[name] if c in df.columns]
    d = df.drop(columns=drop)
    auc_all, top = adv(d)
    model_only = d[[c for c in d.columns if c in MODEL_COLS or c in KEEP_ALWAYS]]
    auc_model, top_model = adv(model_only)
    t = time.time()
    wf = ensemble_walk_forward(d, NestedTuner(n_trials=trials, device=device))
    out = {"variant": name, "dropped": drop, "adv_auc_all": auc_all, "adv_top_all": top,
           "adv_auc_model": auc_model, "adv_top_model": top_model,
           "weights_last": wf.weights[max(wf.weights)] if wf.weights else {},
           "wf_seconds": round(time.time() - t, 1)}
    for base in ("elo_baseline", "bookmaker"):
        out[base] = paired_vs_baseline(wf.predictions, "ensemble", base)
    if "poisson" in set(wf.predictions["model"]):
        out["poisson_vs_elo"] = paired_vs_baseline(wf.predictions, "poisson", "elo_baseline")
    return out


def fmt(c: dict, k: str) -> str:
    return f"{c[k + '_diff']:+.4f} [{c[k + '_lo']:+.4f}, {c[k + '_hi']:+.4f}]"


def _round(w: dict) -> dict:
    return {k: round(v, 3) for k, v in w.items()}


def report(rows: list[dict]) -> str:
    lines = ["| variant | adv AUC (gate, all cols) | adv AUC (model cols) | vs Elo dBrier "
             "| vs Elo dLogLoss | vs book dBrier | vs book dLogLoss | n |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        e, b = r["elo_baseline"], r["bookmaker"]
        lines.append(f"| {r['variant']} | {r['adv_auc_all']:.3f} | {r['adv_auc_model']:.3f} | "
                     f"{fmt(e, 'brier')} | {fmt(e, 'logloss')} | "
                     f"{fmt(b, 'brier')} | {fmt(b, 'logloss')} | {e['n']} |")
    lines.append("")
    for r in rows:
        lines.append(f"- **{r['variant']}**: top drift (all) {', '.join(r['adv_top_all'])}; "
                     f"top drift (model) {', '.join(r['adv_top_model'])}; "
                     f"last-fold weights {_round(r['weights_last'])}")
        if "poisson_vs_elo" in r:
            p = r["poisson_vs_elo"]
            lines.append(f"  - poisson vs Elo: dBrier {fmt(p, 'brier')}, "
                         f"dLogLoss {fmt(p, 'logloss')}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("features")
    ap.add_argument("--trials", type=int, default=100)
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--variants", default=",".join(GROUPS))
    ap.add_argument("--out", default="data/experiments/ablation.md")
    a = ap.parse_args(argv)
    df = training_frame(pd.read_parquet(a.features), final_eval=False)
    rows = []
    for v in a.variants.split(","):
        rows.append(run_variant(df, v, a.trials, a.device))
        print(f"done {v} ({rows[-1]['wf_seconds']}s)", flush=True)
    md = report(rows)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md + "\n", encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps(rows, default=str, indent=1), encoding="utf-8")
    print(md)
    print(f"\nwritten {out} and {out.with_suffix('.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
