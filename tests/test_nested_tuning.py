"""Items 4 and 5: nested per-fold tuning sees only earlier seasons; odds-free models ignore bm_*."""

import numpy as np
import pandas as pd

from backtesting import nested_tuning
from backtesting.ensemble_wf import ensemble_walk_forward
from backtesting.nested_tuning import MAX_TRIALS, NestedTuner, tune_xgb
from models.odds_free import logistic_noodds, xgboost_noodds
from tests.test_ensemble_wf import FACTORIES, _frame


def _feat_frame(n_seasons=4, per=80, seed=0) -> pd.DataFrame:
    df = _frame(seed=seed, seasons=range(2018, 2018 + n_seasons), per_season=per)
    df["elo_diff"], df["home_win_rate_l5"] = df["x1"], df["x2"]
    df["bm_home_implied_prob"] = np.where(df["home_win"] == 1, 0.9, 0.1)  # an oracle "market" column
    return df


def test_tuners_only_receive_seasons_before_each_test_season(monkeypatch):
    seen = []
    monkeypatch.setattr(nested_tuning, "tune_elo", lambda tr: seen.append(("elo", tr["season"].max())) or {"k_factor": 24.0, "home_advantage": 50.0, "season_regression": 0.7})
    monkeypatch.setattr(nested_tuning, "tune_xgb", lambda tr, *a, **k: seen.append(("xgb", tr["season"].max())) or {"max_depth": 2})

    tuner = NestedTuner(n_trials=3, device="cpu")
    folds = []

    def provider(train):
        folds.append(int(train["season"].max()))
        tuner(train)
        return FACTORIES  # real tuner exercised for its calls; stub components keep the test fast

    r = ensemble_walk_forward(_frame(), provider)
    test_seasons = sorted(r.predictions["season"].unique())
    assert [s for _, s in seen[::2]] == folds and len(seen) == 2 * len(folds)
    assert all(max_train < t for max_train, t in zip(folds, test_seasons, strict=True))


def test_real_optuna_tuning_runs_and_respects_trial_cap():
    best = tune_xgb(_feat_frame(), n_trials=3, device="cpu")
    assert {"max_depth", "learning_rate", "n_estimators", "subsample", "colsample_bytree"} <= set(best)
    assert NestedTuner(n_trials=10_000).n_trials == MAX_TRIALS == 100


def test_odds_free_models_are_blind_to_bookmaker_columns():
    df = _feat_frame()
    tr, te = df[df.season < 2021], df[df.season == 2021]
    for make in (logistic_noodds, lambda: xgboost_noodds(n_estimators=30)):
        m = make()
        m.fit(tr.drop(columns=["home_win"]), tr["home_win"])
        a = m.predict_proba(te.drop(columns=["home_win"]))["home_win_prob"]
        te2 = te.assign(bm_home_implied_prob=1 - te["bm_home_implied_prob"])
        b = m.predict_proba(te2.drop(columns=["home_win"]))["home_win_prob"]
        np.testing.assert_allclose(a, b)
        assert m.name.endswith("_noodds")


def test_tune_elo_survives_tied_scores(monkeypatch):
    monkeypatch.setattr(nested_tuning, "_score", lambda *a, **k: 0.25)  # every grid point ties
    out = nested_tuning.tune_elo(_feat_frame())
    assert {"k_factor", "home_advantage", "season_regression"} == set(out)
