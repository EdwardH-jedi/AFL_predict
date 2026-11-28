"""
backtesting/nested_tuning.py
-----------------------------
Nested (per-outer-fold) hyperparameter tuning for the ensemble walk-forward.

For outer test season T the tuner is called with the training frame (seasons < T) ONLY and tunes
inside it with an inner expanding walk-forward, so no label from T (or later) can influence a
hyperparameter. Early stopping is not used while tuning (the old tuners early-stopped on the
evaluation fold).

  Elo:     grid search (same grid as backtesting.elo_tuner), inner-fold Brier.
  XGBoost: Optuna TPE, <= MAX_TRIALS trials, device configurable (cuda), inner-fold Brier. Tuned on the
           odds-free variant, which is what the ensemble uses.

Defaults are used (and logged) when the training frame has too few seasons for an inner fold.
"""

from __future__ import annotations

from collections.abc import Callable
from itertools import product

import numpy as np
import pandas as pd
from loguru import logger
from sklearn.metrics import brier_score_loss

from backtesting.elo_tuner import HA_VALUES, K_VALUES, REGRESSION_VALUES
from backtesting.splits import expanding_window_splits
from models.base_model import BaseModel
from models.elo_baseline import EloBaseline
from models.odds_free import logistic_noodds, xgboost_noodds
from models.poisson_model import PoissonModel

MAX_TRIALS = 100
_ELO_DEFAULT = {"k_factor": 24.0, "home_advantage": 50.0, "season_regression": 0.70}
_XGB_DEFAULT = {"max_depth": 3, "learning_rate": 0.1, "n_estimators": 200, "subsample": 0.8, "colsample_bytree": 0.8}


def _inner_splits(train: pd.DataFrame, max_folds: int | None = None):
    n = train["season"].nunique()
    if n < 2:
        return []
    splits = expanding_window_splits(train, min_train_seasons=min(2, n - 1))
    return splits[-max_folds:] if max_folds else splits


def _score(make_model: Callable[[], BaseModel], splits) -> float:
    """n-weighted mean inner-fold Brier (lower is better); inf if nothing could be scored."""
    tot, n_tot = 0.0, 0
    for tr, te in splits:
        m = make_model()
        m.fit(tr.drop(columns=["home_win"]), tr["home_win"].astype(int))
        p = m.predict_proba(te.drop(columns=["home_win"]))["home_win_prob"].to_numpy()
        y = te["home_win"].astype(int).to_numpy()
        ok = ~np.isnan(p)
        if ok.sum() >= 5:
            tot += brier_score_loss(y[ok], p[ok]) * ok.sum()
            n_tot += int(ok.sum())
    return tot / n_tot if n_tot else float("inf")


def tune_elo(train: pd.DataFrame) -> dict:
    splits = _inner_splits(train)
    if not splits:
        return dict(_ELO_DEFAULT)
    best = min(
        ((_score(lambda k=k, h=h, r=r: EloBaseline(k_factor=k, home_advantage=h, season_regression=r), splits),
         {"k_factor": k, "home_advantage": h, "season_regression": r})
        for k, h, r in product(K_VALUES, HA_VALUES, REGRESSION_VALUES)
        ),
        key=lambda t: t[0],
    )
    return best[1] if np.isfinite(best[0]) else dict(_ELO_DEFAULT)


def tune_xgb(train: pd.DataFrame, n_trials: int = MAX_TRIALS, device: str = "cuda", seed: int = 0,
             max_inner_folds: int = 5) -> dict:
    import optuna

    splits = _inner_splits(train, max_inner_folds)
    if not splits:
        return dict(_XGB_DEFAULT)
    optuna.logging.set_verbosity(optuna.logging.WARNING)

    def objective(trial: optuna.Trial) -> float:
        params = {
            "max_depth": trial.suggest_int("max_depth", 2, 6),
            "learning_rate": trial.suggest_float("learning_rate", 0.01, 0.2, log=True),
            "n_estimators": trial.suggest_int("n_estimators", 100, 600, step=50),
            "subsample": trial.suggest_float("subsample", 0.6, 1.0),
            "colsample_bytree": trial.suggest_float("colsample_bytree", 0.5, 1.0),
        }
        return _score(lambda: xgboost_noodds(early_stopping_rounds=0, device=device, **params), splits)

    study = optuna.create_study(direction="minimize", sampler=optuna.samplers.TPESampler(seed=seed))
    study.optimize(objective, n_trials=min(n_trials, MAX_TRIALS))
    return dict(study.best_params)


class NestedTuner:
    """
    Callable `train_df -> {component name: factory}` for ensemble_walk_forward. Components are the
    odds-free logistic and XGBoost (default), Poisson and Elo. `params[max_train_season]` records
    what was tuned from seasons <= that season (reported in the gate output).
    """

    def __init__(self, n_trials: int = MAX_TRIALS, device: str = "cuda", seed: int = 0) -> None:
        self.n_trials, self.device, self.seed = min(n_trials, MAX_TRIALS), device, seed
        self.params: dict[int, dict] = {}

    def __call__(self, train: pd.DataFrame) -> dict[str, Callable[[], BaseModel]]:
        settled = train[train["home_win"].notna()]
        elo = tune_elo(settled)
        xgb = tune_xgb(settled, self.n_trials, self.device, self.seed)
        self.params[int(settled["season"].max())] = {"elo_baseline": elo, "xgboost_noodds": xgb}
        logger.info(f"nested tuning (seasons <= {int(settled['season'].max())}): elo={elo} xgb={xgb}")
        return {
            "logistic_noodds": logistic_noodds,
            "xgboost_noodds": lambda: xgboost_noodds(early_stopping_rounds=0, device=self.device, **xgb),
            "poisson": PoissonModel,
            "elo_baseline": lambda: EloBaseline(**elo),
        }
