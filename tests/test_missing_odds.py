"""Item 1: missing bookmaker odds stay NULL and are excluded, never imputed to 0.5."""

import numpy as np
import pandas as pd

from backtesting.metrics import compute_metrics
from evaluation.odds_coverage import odds_coverage_by_season
from models.bookmaker_baseline import BookmakerBaseline
from models.poisson_model import PoissonModel

X = pd.DataFrame({
    "match_id": [1, 2, 3],
    "bm_home_implied_prob": [0.7, np.nan, 0.4],
    "bm_away_implied_prob": [0.3, np.nan, 0.6],
})


def test_bookmaker_baseline_returns_nan_for_missing_odds():
    p = BookmakerBaseline().predict_proba(X)
    assert p["home_win_prob"].isna().tolist() == [False, True, False]
    assert p["away_win_prob"].isna().tolist() == [False, True, False]


def test_poisson_scaled_mode_does_not_invent_a_half():
    m = PoissonModel()
    m.fit(X, pd.Series([1, 0, 0]))  # no scores -> scaled mode
    assert np.isnan(m.predict_proba(X)["home_win_prob"].iloc[1])


def test_metrics_exclude_matches_without_a_forecast():
    preds = BookmakerBaseline().predict_proba(X)
    actuals = pd.Series([1, 0, 0], index=X["match_id"])
    wm = compute_metrics("bm", "2020", preds, actuals)
    assert wm.n_settled == 2
    assert np.isclose(wm.brier_score, ((0.7 - 1) ** 2 + (0.4 - 0) ** 2) / 2)


def test_coverage_counts_settled_matches_and_shows_empty_seasons():
    df = pd.DataFrame({
        "season": [2013, 2013, 2015], "home_win": [1, 0, None],
        "bm_home_implied_prob": [0.6, None, 0.5],
    })
    cov = odds_coverage_by_season(df, first_season=2012).set_index("season")
    assert cov.loc[2012, "n_settled"] == 0 and np.isnan(cov.loc[2012, "coverage"])
    assert cov.loc[2013, "coverage"] == 0.5
    assert cov.loc[2015, "n_settled"] == 0  # unsettled rows are not in the denominator
