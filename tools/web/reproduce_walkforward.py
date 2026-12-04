"""Reproduce the gate's ensemble walk-forward (holdout 2026 locked) and save per-match predictions.

Usage (from the repo root):
  python tools/web/reproduce_walkforward.py <features.parquet> <out.parquet> [n_trials=100] [device=cpu|cuda]
Runs the repo's own run_gate() exactly as `python -m evaluation.gate` does (never --final-eval).
On CPU set OMP_NUM_THREADS=1, otherwise XGBoost threads oversubscribe and it runs far slower.
"""
import json
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root
from db.session import db_session  # noqa: E402
from evaluation.gate import run_gate  # noqa: E402
from features.holdout import training_frame  # noqa: E402

feat, out = sys.argv[1], sys.argv[2]
df = training_frame(pd.read_parquet(feat), final_eval=False)
t = time.time()
with db_session() as db:
    checks, art = run_gate(df, db, final_eval=False, n_trials=int(sys.argv[3]) if len(sys.argv) > 3 else 100,
                           device=sys.argv[4] if len(sys.argv) > 4 else "cpu")
wf = art["wf"]
wf.predictions.to_parquet(out)
meta = {
    "checks": [{"name": c.name, "ok": bool(c.ok), "informational": bool(c.informational), "detail": c.detail} for c in checks],
    "weights": {str(k): v for k, v in wf.weights.items()},
    "warmup_seasons": wf.warmup_seasons,
    "auc": art.get("auc"),
    "seconds": round(time.time() - t, 1),
}
json.dump(meta, open(out.replace(".parquet", "_meta.json"), "w"), default=str, indent=1)
for c in checks:
    print("PASS" if c.ok else "FAIL", c.name, c.detail)
