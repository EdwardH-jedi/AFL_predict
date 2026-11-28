"""
evaluation/gate.py  —  `make gate`
-----------------------------------
Validity gate for the ensemble walk-forward backtest. Prints PASS/FAIL per check and exits
non-zero if any check fails (FAIL is a legitimate outcome; thresholds are fixed constants below
and must not be tuned after seeing results).

  (a) feature-timestamp leakage audit        audit_feature_timestamps()
  (b) adversarial validation, train vs test  adversarial_validation()   PASS iff AUC <= ADV_AUC_MAX
  (c) ensemble vs Elo and vs bookmaker       paired bootstrap 95% CI on per-match Brier / log-loss
                                             PASS iff the CI of (ensemble - baseline) lies entirely
                                             below 0 for BOTH metrics, on >= MIN_ELIGIBLE matches.

Comparisons use only market-eligible matches (a real bookmaker quote exists) so every model and both
baselines are scored on the identical match set. Missing odds are never imputed.

CLI: python -m evaluation.gate [--final-eval] [--features PATH] [--out docs/gate_results.md]
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from loguru import logger
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sqlalchemy.orm import Session

from backtesting.ensemble_wf import (
    ensemble_walk_forward,
    paired_vs_baseline,
    results_table,
)
from backtesting.nested_tuning import MAX_TRIALS, NestedTuner
from config.settings import get_settings
from db.models.matches import Match
from db.models.odds_snapshots import OddsSnapshot
from db.models.player_lineups import PlayerLineup
from evaluation.odds_coverage import odds_coverage_by_season
from features.extractors.player_availability import PlayerAvailabilityExtractor
from features.holdout import HOLDOUT_SEASON, training_frame
from models.base_model import BaseModel

# --- Pre-registered thresholds (do not tune after seeing results) -----------------------------
ADV_AUC_MAX = 0.60          # adversarial AUC above this => train/test are distinguishable
MIN_ELIGIBLE = 200          # fewer market-eligible matches than this => cannot establish anything
UNVERIFIED_TS_TYPES = {"historical_consensus", "closing"}  # snapshot_time assumed (kickoff-2h / kickoff-1min), not observed

_ADV_EXCLUDE = {  # identifiers, time proxies, targets and post-match columns are not features
    "match_id", "season", "round_number", "home_team_id", "away_team_id", "match_time",
    "is_final", "home_win", "home_score", "away_score",
}


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    info: list[str] = field(default_factory=list)  # reported separately, never counted as verified
    informational: bool = False  # printed PASS/FAIL by the same rule but does not decide the gate verdict


# ---------------------------------------------------------------------------
# (a) feature-timestamp leakage audit
# ---------------------------------------------------------------------------

def audit_feature_timestamps(
    db: Session,
    df: pd.DataFrame,
    *,
    include_weather: bool | None = None,
    include_unannounced_lineups: bool | None = None,
    final_eval: bool = False,
) -> list[Check]:
    cfg = get_settings()
    include_weather = cfg.feature_include_weather if include_weather is None else include_weather
    include_unannounced_lineups = (
        cfg.feature_include_unannounced_lineups if include_unannounced_lineups is None else include_unannounced_lineups
    )
    checks: list[Check] = []

    gated = [] if include_weather else [c for c in df.columns if c.startswith("weather_")]
    checks.append(Check("gated_columns_absent", not gated,
                        f"{len(gated)} gated weather columns present" if gated else "no gated columns present"))

    held = 0 if final_eval or "season" not in df else int((df["season"] == HOLDOUT_SEASON).sum())
    checks.append(Check("holdout_locked", held == 0, f"{held} rows from locked season {HOLDOUT_SEASON}"))

    checks.append(_audit_odds(db, df))
    checks.append(_audit_lineups(db, include_unannounced_lineups))
    return checks


def _audit_odds(db: Session, df: pd.DataFrame) -> Check:
    """Every odds value in the feature frame must trace to a snapshot taken strictly before kickoff."""
    if "bm_home_odds" not in df.columns or df["bm_home_odds"].notna().sum() == 0:
        return Check("odds_pre_match", True, "no odds features present (0 verified, 0 unverified, 0 violations)")
    rows = df.loc[df["bm_home_odds"].notna(), ["match_id", "bm_home_odds"]]
    snaps = pd.read_sql(
        db.query(OddsSnapshot.match_id, OddsSnapshot.home_odds, OddsSnapshot.snapshot_time,
                 OddsSnapshot.snapshot_type, Match.match_time)
        .join(Match, Match.id == OddsSnapshot.match_id).statement,
        db.get_bind(),
    )
    for col in ("snapshot_time", "match_time"):
        snaps[col] = pd.to_datetime(snaps[col], utc=True, format="mixed")  # naive == UTC by convention
    m = rows.merge(snaps, on="match_id", how="left")
    m = m[np.isclose(m["home_odds"].astype(float), m["bm_home_odds"].astype(float), atol=1e-6)
          & (m["snapshot_time"] < m["match_time"])]
    m["synthetic"] = m["snapshot_type"].isin(UNVERIFIED_TS_TYPES)
    per_match = m.groupby("match_id")["synthetic"].min()  # verified if ANY real-timestamp snapshot matches
    n_ver, n_unv = int((~per_match).sum()), int(per_match.sum())
    n_viol = len(rows) - len(per_match)
    detail = (f"{n_viol} of {len(rows)} odds rows not traceable to a pre-kickoff snapshot; "
              f"{n_ver} verified, {n_unv} unverified-timestamp")
    info = [f"{n_unv} odds rows rely on assumed snapshot timestamps (closing = kickoff-1min, or kickoff-2h) - unverified"] if n_unv else []
    return Check("odds_pre_match", n_viol == 0, detail, info)


def _audit_lineups(db: Session, include_unannounced: bool) -> Check:
    """Lineups with no announcement time, or announced at/after kickoff, must never reach the features."""
    q = (db.query(PlayerLineup, Match.match_time).join(Match, Match.id == PlayerLineup.match_id)
         .filter((PlayerLineup.announced_at.is_(None)) | (PlayerLineup.announced_at >= Match.match_time)))
    suspect = q.all()
    if include_unannounced:
        n = sum(1 for lu, _ in suspect if lu.announced_at is None)
        return Check("lineups_announced", n == 0,
                     f"flag admits {n} lineups with announced_at NULL (pre-match availability unverifiable)")
    extractor = PlayerAvailabilityExtractor(db, include_unannounced=False)
    leaked = 0
    for lu, kickoff in suspect:
        got = extractor._get_lineup(lu.match_id, lu.team_id, kickoff)
        if got is not None and (got.announced_at is None or (kickoff is not None and got.announced_at >= kickoff)):
            leaked += 1
    return Check("lineups_announced", leaked == 0,
                 f"{leaked} of {len(suspect)} unverifiable/post-kickoff lineups reach the features")


# ---------------------------------------------------------------------------
# (b) adversarial validation
# ---------------------------------------------------------------------------

def adversarial_validation(df: pd.DataFrame, seed: int = 0) -> tuple[float, int, int, int, list[str]]:
    """
    Cross-validated AUC of a classifier separating earlier-season rows (label 0) from the latest
    season's rows (label 1). Returns (auc, test_season, n_train, n_test, top_drift_features); AUC is
    NaN if too little data. top_drift_features ranks columns by univariate AUC distance from 0.5.
    """
    settled = df[df["home_win"].notna()]
    seasons = sorted(settled["season"].dropna().unique())
    if len(seasons) < 2:
        return (np.nan, 0, 0, 0, [])
    test_season = int(seasons[-1])
    X_all = settled.drop(columns=[c for c in settled.columns if c in _ADV_EXCLUDE])
    X_all = X_all.select_dtypes(include=["number", "bool"]).astype(float)
    is_test = (settled["season"] == test_season).to_numpy()
    n_test, n_train = int(is_test.sum()), int((~is_test).sum())
    if n_test < 50 or n_train < 50 or X_all.shape[1] == 0:
        return (np.nan, test_season, n_train, n_test, [])
    clf = HistGradientBoostingClassifier(max_iter=100, max_depth=3, random_state=seed)
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    p = cross_val_predict(clf, X_all, is_test.astype(int), cv=cv, method="predict_proba")[:, 1]
    drift = {}
    for col in X_all.columns:
        ok = X_all[col].notna().to_numpy()
        if ok.sum() >= 50 and len(set(is_test[ok])) == 2:
            drift[col] = abs(roc_auc_score(is_test[ok], X_all[col].to_numpy()[ok]) - 0.5) + 0.5
    top = [f"{c} ({a:.2f})" for c, a in sorted(drift.items(), key=lambda kv: -kv[1])[:3]]
    return (float(roc_auc_score(is_test.astype(int), p)), test_season, n_train, n_test, top)


# ---------------------------------------------------------------------------
# (c) ensemble vs baselines
# ---------------------------------------------------------------------------

def bookmaker_eras(db: Session) -> dict[int, str]:
    """match_id -> source-book era parsed from odds_snapshots.provenance ('book=pinnacle|bet365')."""
    out: dict[int, str] = {}
    for mid, prov in db.query(OddsSnapshot.match_id, OddsSnapshot.provenance).filter(
        OddsSnapshot.provenance.isnot(None)
    ):
        m = re.search(r"book=(\w+)", prov)
        if m:
            out[mid] = m.group(1)
    return out


def _comparison_check(name: str, c: dict) -> Check:
    ok = c["n"] >= MIN_ELIGIBLE and c["brier_hi"] < 0 and c["logloss_hi"] < 0
    detail = (f"n={c['n']} (need >= {MIN_ELIGIBLE}); "
              f"dBrier {c['brier_diff']:+.4f} [{c['brier_lo']:+.4f}, {c['brier_hi']:+.4f}]; "
              f"dLogLoss {c['logloss_diff']:+.4f} [{c['logloss_lo']:+.4f}, {c['logloss_hi']:+.4f}] "
              "(negative = ensemble better; PASS needs both CIs < 0)")
    return Check(name, bool(ok), detail)


# ---------------------------------------------------------------------------
# Orchestration + report
# ---------------------------------------------------------------------------

def run_gate(
    df: pd.DataFrame,
    db: Session,
    *,
    final_eval: bool = False,
    factories: dict[str, Callable[[], BaseModel]] | Callable | None = None,
    n_trials: int = MAX_TRIALS,
    device: str = "cuda",
) -> tuple[list[Check], dict]:
    """Run all checks. Returns (checks, artefacts) where artefacts feeds render_report()."""
    checks = audit_feature_timestamps(db, df, final_eval=final_eval)

    auc, adv_season, n_tr, n_te, drifted = adversarial_validation(df)
    checks.append(Check(
        "adversarial_validation", bool(auc <= ADV_AUC_MAX) if not np.isnan(auc) else False,
        f"AUC {auc:.3f} (train<{adv_season}: {n_tr} rows vs {adv_season}: {n_te} rows; PASS needs <= {ADV_AUC_MAX}); "
        f"most separable single features (univariate AUC): {', '.join(drifted)}"
        if not np.isnan(auc) else "insufficient data for adversarial validation",
    ))

    tuner = None if factories is not None else NestedTuner(n_trials=n_trials, device=device)
    wf = ensemble_walk_forward(df, factories if factories is not None else tuner)
    art: dict = {"wf": wf, "tuned": tuner.params if tuner else {}, "auc": auc, "coverage": odds_coverage_by_season(df), "comparisons": []}
    if wf.predictions.empty or not wf.predictions["p"].notna().any():
        for n in ("ensemble_vs_elo", "ensemble_vs_bookmaker"):
            checks.append(Check(n, False, "no walk-forward ensemble predictions (insufficient seasons)"))
        return checks, art
    have = set(wf.predictions["model"].unique())
    for baseline, name in (("elo_baseline", "ensemble_vs_elo"), ("bookmaker", "ensemble_vs_bookmaker")):
        if baseline not in have:
            checks.append(Check(name, False, f"baseline {baseline!r} was not part of the walk-forward run"))
            continue
        comp = paired_vs_baseline(wf.predictions, "ensemble", baseline)
        checks.append(_comparison_check(name, comp) if comp["n"] > 0
                      else Check(name, False, "no market-eligible matches with both forecasts"))
        art["comparisons"].append(comp)
    # per source-book era (same rule, informational: does not decide the verdict)
    art["era_comparisons"] = []
    eras = bookmaker_eras(db)
    for era in sorted(set(eras.values())):
        ids = {m for m, e in eras.items() if e == era}
        for baseline, short in (("elo_baseline", "elo"), ("bookmaker", "bookmaker")):
            if baseline not in have:
                continue
            comp = {**paired_vs_baseline(wf.predictions, "ensemble", baseline, match_ids=ids), "era": era}
            art["era_comparisons"].append(comp)
            name = f"ensemble_vs_{short}[{era}]"
            c = _comparison_check(name, comp) if comp["n"] > 0 else Check(name, False, "no eligible matches in this era")
            c.informational = True
            checks.append(c)
    # informational: every other component vs both baselines
    for model in [m for m in wf.predictions["model"].unique() if m not in ("ensemble", "bookmaker", "elo_baseline")]:
        for baseline in sorted({"elo_baseline", "bookmaker"} & have):
            art["comparisons"].append(paired_vs_baseline(wf.predictions, model, baseline))
    return checks, art


def _md(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    fmt = lambda v: "" if pd.isna(v) else (f"{v:.4f}" if isinstance(v, float) else str(v))  # noqa: E731
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    lines += ["| " + " | ".join(fmt(v) for v in row) + " |" for row in df.itertuples(index=False)]
    return "\n".join(lines)


def render_report(checks: list[Check], art: dict, df: pd.DataFrame, source: str, final_eval: bool) -> str:
    wf = art["wf"]
    sha = _git_sha()
    out = [
        "# Validity gate results", "",
        f"- Generated: {datetime.now(tz=UTC).isoformat(timespec='seconds')}  |  commit `{sha}`",
        f"- Features: `{source}` — {len(df)} rows, seasons {int(df['season'].min())}–{int(df['season'].max())}",
        f"- Holdout {HOLDOUT_SEASON}: {'UNLOCKED (--final-eval)' if final_eval else 'locked (excluded)'}",
        f"- Thresholds (fixed in advance): adversarial AUC <= {ADV_AUC_MAX}; >= {MIN_ELIGIBLE} market-eligible "
        "matches; ensemble must beat each baseline with the paired-bootstrap 95% CI entirely below 0 on Brier AND log-loss.",
        "", "## Checks", "", "| check | result | detail |", "|---|---|---|",
    ]
    out += [f"| {c.name}{' (info)' if c.informational else ''} | **{'PASS' if c.ok else 'FAIL'}** | {c.detail} |" for c in checks]
    info = [line for c in checks for line in c.info]
    if info:
        out += ["", "Unverified (reported separately, not counted as verified):", *[f"- {i}" for i in info]]
    out += ["", "## Bookmaker-odds coverage by season (settled matches)", "", _md(art["coverage"])]
    if not wf.predictions.empty:
        per_season = results_table(wf.predictions)
        pooled = results_table(wf.predictions.assign(season=0)).assign(season="all")
        out += [
            "", "## Per model, per season (lower is better)", "",
            "`*_all`: every settled match the model forecast. `*_elig`: only matches with a real bookmaker "
            "quote — the only fair basis for comparing against the bookmaker.", "",
            _md(pd.concat([per_season.astype({"season": object}), pooled], ignore_index=True)),
        ]
        if wf.warmup_seasons:
            out += ["", f"Ensemble warm-up (no prior out-of-sample history, no ensemble forecast): {wf.warmup_seasons}"]
        if wf.weights:
            wdf = pd.DataFrame(wf.weights).T.rename_axis("season").reset_index()
            out += ["", "## Ensemble weights fitted per test season (prior seasons only)", "", _md(wdf)]
    if art.get("tuned"):
        out += ["", "## Nested hyperparameters (tuned on seasons <= the listed season only)", ""]
        out += [f"- <= {s}: `{v}`" for s, v in sorted(art["tuned"].items())]
    if art.get("era_comparisons"):
        out += ["", "## Ensemble vs baselines per source-book era (informational; same PASS rule)", "",
                "Source book per the workbook: pinnacle before 2018-04-01, bet365 after (recorded per row in "
                "`odds_snapshots.provenance`).", "", _md(pd.DataFrame(art["era_comparisons"]))]
    if art["comparisons"]:
        out += ["", "## Paired bootstrap vs baselines (market-eligible matches, negative = model better)", "",
                _md(pd.DataFrame(art["comparisons"]))]
    return "\n".join(out) + "\n"


def _git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception:  # noqa: BLE001 — provenance is best-effort
        return "unknown"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Validity gate for the ensemble walk-forward backtest.")
    p.add_argument("--final-eval", action="store_true", dest="final_eval", help="Unlock the holdout season.")
    p.add_argument("--features", type=Path, default=None, help="Feature parquet (default: latest).")
    p.add_argument("--out", type=Path, default=Path("docs/gate_results.md"))
    p.add_argument("--trials", type=int, default=MAX_TRIALS, help=f"Optuna trials per fold (max {MAX_TRIALS}).")
    p.add_argument("--device", default="cuda", help="XGBoost device (cuda|cpu).")
    args = p.parse_args(argv)

    path = args.features
    if path is None:
        feat_dir = Path(get_settings().raw_snapshots_dir) / "features"
        files = sorted(feat_dir.glob("features*.parquet"), key=lambda f: f.stat().st_mtime)
        path = files[-1] if files else None
    if path is None or not Path(path).exists():
        print("GATE ERROR: no feature parquet found. Run `make build-features` against a populated DB first; "
              "the gate does not run on empty data.")
        return 2
    df = training_frame(pd.read_parquet(path), args.final_eval)
    if df.empty or not df["home_win"].notna().any():
        print("GATE ERROR: feature parquet has no settled matches.")
        return 2

    from db.session import db_session
    try:
        with db_session() as db:
            checks, art = run_gate(df, db, final_eval=args.final_eval, n_trials=args.trials, device=args.device)
    except Exception as exc:  # noqa: BLE001 — a gate that cannot verify must fail closed
        logger.exception("gate crashed")
        print(f"GATE ERROR: {type(exc).__name__}: {exc}")
        return 2

    print("\n=== make gate ===")
    for c in checks:
        print(f"[{'PASS' if c.ok else 'FAIL'}]{' (info)' if c.informational else ''} {c.name}: {c.detail}")
        for line in c.info:
            print(f"        (unverified) {line}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_report(checks, art, df, str(path), args.final_eval), encoding="utf-8")
    print(f"\nResults table written to {args.out}")
    failed = [c.name for c in checks if not c.ok and not c.informational]
    print("GATE: PASS" if not failed else f"GATE: FAIL ({', '.join(failed)})")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
