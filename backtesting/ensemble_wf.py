"""
backtesting/ensemble_wf.py
---------------------------
Walk-forward backtest of the calibrated, weighted ensemble.

For each test season T (expanding window, as in backtesting.splits):
  1. Every component is fitted on seasons < T only and predicts T  -> out-of-sample (OOS) raw preds.
  2. Isotonic calibrators (same models production calibrates) and ensemble weights are fitted
     ONLY on the OOS preds of seasons strictly before T, then applied to T.
Early test seasons with too little prior OOS history are "warm-up": no ensemble forecast is made
(NaN, listed in result.warmup_seasons) rather than falling back to in-sample fitting.

Component failures raise; they are never skipped silently.
Rows where any component forecast is NaN (e.g. Poisson scaled mode without odds) get a NaN
ensemble forecast and are excluded from scoring.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from loguru import logger
from scipy.optimize import minimize
from scipy.special import softmax
from sklearn.isotonic import IsotonicRegression

from backtesting.bootstrap import paired_bootstrap_diff
from backtesting.splits import _assert_no_leakage, expanding_window_splits
from models.base_model import BaseModel

_EPS = 1e-7
# Mirrors orchestration.jobs.generate_recommendations._CALIBRATED_MODELS
DEFAULT_CALIBRATED = frozenset({"logistic_baseline", "xgboost"})


@dataclass
class EnsembleWFResult:
    # long format: match_id, season, match_time, y, market_eligible, model, p
    predictions: pd.DataFrame
    weights: dict[int, dict[str, float]] = field(default_factory=dict)
    calibration_seasons: dict[int, list[int]] = field(default_factory=dict)
    warmup_seasons: list[int] = field(default_factory=list)


def default_component_factories() -> dict[str, Callable[[], BaseModel]]:
    """Production components with tuned params when available (same defaults as run_backtest)."""
    from pathlib import Path

    from config.settings import get_settings
    from models.elo_baseline import EloBaseline
    from models.logistic_baseline import LogisticBaseline
    from models.poisson_model import PoissonModel
    from models.xgboost_model import XGBoostModel
    from orchestration.jobs.run_backtest import _load_json_params

    art = Path(get_settings().model_artifacts_dir)
    elo = _load_json_params(art / "elo_best_params.json",
                            {"k_factor": 24.0, "home_advantage": 50.0, "season_regression": 0.70})
    xgb = _load_json_params(art / "xgb_best_params.json",
                            {"max_depth": 3, "learning_rate": 0.1, "n_estimators": 200, "subsample": 0.8})
    return {
        "logistic_baseline": LogisticBaseline,
        "xgboost": lambda: XGBoostModel(max_depth=int(xgb["max_depth"]), learning_rate=xgb["learning_rate"],
                                        n_estimators=int(xgb["n_estimators"]), subsample=xgb["subsample"]),
        "poisson": PoissonModel,
        "elo_baseline": lambda: EloBaseline(k_factor=elo["k_factor"], home_advantage=elo["home_advantage"],
                                            season_regression=elo["season_regression"]),
    }


def ensemble_walk_forward(
    df: pd.DataFrame,
    factories: dict[str, Callable[[], BaseModel]],
    min_train_seasons: int = 2,
    min_cal_rows: int = 100,
    calibrated: frozenset[str] | set[str] = DEFAULT_CALIBRATED,
) -> EnsembleWFResult:
    settled = df[df["home_win"].notna()].sort_values("match_time", kind="stable").reset_index(drop=True)
    splits = expanding_window_splits(settled, min_train_seasons=min_train_seasons)
    names = list(factories)
    oos: list[pd.DataFrame] = []  # raw OOS preds per test season, chronological
    result = EnsembleWFResult(predictions=pd.DataFrame())
    out_rows: list[pd.DataFrame] = []

    for train, test in splits:
        season = int(test["season"].iloc[0])
        raw = pd.DataFrame({
            "match_id": test["match_id"].to_numpy(), "season": season,
            "match_time": test["match_time"].to_numpy(), "y": test["home_win"].astype(int).to_numpy(),
        })
        for name in names:
            model = factories[name]()
            model.fit(train.drop(columns=["home_win"]), train["home_win"].astype(int))  # raises on failure
            pred = model.predict_proba(test.drop(columns=["home_win"]))
            raw[name] = pred.set_index("match_id")["home_win_prob"].reindex(raw["match_id"]).to_numpy()

        prior = pd.concat(oos) if oos else pd.DataFrame()
        usable = prior.dropna(subset=names) if len(prior) else prior
        ens = np.full(len(raw), np.nan)
        if len(usable) >= min_cal_rows:
            _assert_no_leakage(usable, raw, f"{season} calibration")  # prior OOS strictly before test
            cals = {
                n: IsotonicRegression(out_of_bounds="clip").fit(usable[n], usable["y"]) if n in calibrated else None
                for n in names
            }
            w = _fit_weights(
                np.column_stack([_apply(cals[n], usable[n].to_numpy()) for n in names]), usable["y"].to_numpy()
            )
            P = np.column_stack([_apply(cals[n], raw[n].to_numpy()) for n in names])
            ens = np.clip(P @ w, _EPS, 1 - _EPS)  # a NaN component leaves a NaN row
            result.weights[season] = dict(zip(names, map(float, w), strict=True))
            result.calibration_seasons[season] = sorted(int(s) for s in usable["season"].unique())
        else:
            result.warmup_seasons.append(season)
            logger.warning(f"ensemble_wf: season {season} is warm-up ({len(usable)} prior OOS rows < {min_cal_rows}).")

        oos.append(raw[["match_id", "season", "match_time", "y", *names]].copy())  # raw only, never the ensemble
        raw["ensemble"] = ens
        raw["bookmaker"] = test["bm_home_implied_prob"].to_numpy() if "bm_home_implied_prob" in test else np.nan
        raw["market_eligible"] = raw["bookmaker"].notna()
        out_rows.append(raw.melt(
            id_vars=["match_id", "season", "match_time", "y", "market_eligible"],
            value_vars=[*names, "ensemble", "bookmaker"], var_name="model", value_name="p",
        ))

    if out_rows:
        result.predictions = pd.concat(out_rows, ignore_index=True)
    return result


def _apply(cal: IsotonicRegression | None, p: np.ndarray) -> np.ndarray:
    if cal is None:
        return p
    out = np.full(len(p), np.nan)
    ok = ~np.isnan(p)
    out[ok] = cal.predict(p[ok])
    return out


def _fit_weights(P: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Simplex weights minimising Brier on the prior OOS predictions."""
    res = minimize(lambda z: float(np.mean((P @ softmax(z) - y) ** 2)), np.zeros(P.shape[1]), method="BFGS")
    return softmax(res.x)


# ---------------------------------------------------------------------------
# Scoring helpers (shared with the gate)
# ---------------------------------------------------------------------------

def per_match_losses(p: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    p = np.clip(np.asarray(p, dtype=float), _EPS, 1 - _EPS)
    y = np.asarray(y, dtype=float)
    return (p - y) ** 2, -(y * np.log(p) + (1 - y) * np.log(1 - p))


def results_table(preds: pd.DataFrame) -> pd.DataFrame:
    """Per (season, model): n / Brier / log-loss on all scored matches and on the market-eligible subset."""
    rows = []
    scored = preds[preds["p"].notna()]
    for (season, model), g in scored.groupby(["season", "model"]):
        row = {"season": int(season), "model": model}
        for tag, sub in (("all", g), ("elig", g[g["market_eligible"]])):
            b, ll = per_match_losses(sub["p"].to_numpy(), sub["y"].to_numpy())
            row.update({
                f"n_{tag}": len(sub),
                f"brier_{tag}": b.mean() if len(sub) else np.nan,
                f"logloss_{tag}": ll.mean() if len(sub) else np.nan,
            })
        rows.append(row)
    return pd.DataFrame(rows).sort_values(["season", "model"]).reset_index(drop=True)


def paired_vs_baseline(preds: pd.DataFrame, model: str, baseline: str, seed: int = 42) -> dict:
    """
    Paired bootstrap of (loss_model - loss_baseline) on matches where BOTH have a forecast AND the
    market quote exists, so every comparison uses the identical match set. Negative = model better.
    """
    elig = preds[preds["market_eligible"]]
    wide = elig.pivot(index="match_id", columns="model", values="p")
    y = elig.drop_duplicates("match_id").set_index("match_id")["y"].reindex(wide.index)
    pair = wide[[model, baseline]].dropna()
    yy = y.loc[pair.index].to_numpy()
    out: dict = {"model": model, "baseline": baseline, "n": len(pair)}
    ba, la = per_match_losses(pair[model].to_numpy(), yy)
    bb, lb = per_match_losses(pair[baseline].to_numpy(), yy)
    for metric, (a, b) in {"brier": (ba, bb), "logloss": (la, lb)}.items():
        mean, lo, hi = paired_bootstrap_diff(a, b, seed=seed)
        out.update({f"{metric}_diff": mean, f"{metric}_lo": lo, f"{metric}_hi": hi})
    return out
