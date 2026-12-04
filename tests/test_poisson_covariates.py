"""Poisson score model must use strength covariates (not a constant) and keep a sane spread."""
import numpy as np
import pandas as pd

from models.poisson_model import PoissonModel


def _frame(n: int = 600, seed: int = 0) -> tuple[pd.DataFrame, pd.Series]:
    rng = np.random.default_rng(seed)
    elo_diff = rng.normal(0, 120, n)
    margin = 0.12 * elo_diff + rng.normal(0, 36, n)  # AFL-like overdispersed margins
    home = np.clip(85 + margin / 2 + rng.normal(0, 5, n), 20, None).round()
    away = np.clip(85 - margin / 2 + rng.normal(0, 5, n), 20, None).round()
    X = pd.DataFrame({
        "match_id": np.arange(n), "elo_diff": elo_diff,
        "home_avg_margin_l10": 0.05 * elo_diff + rng.normal(0, 10, n),
        "away_avg_margin_l10": -0.05 * elo_diff + rng.normal(0, 10, n),
        "is_final": 0, "home_score": home, "away_score": away,
    })
    return X, pd.Series((home > away).astype(int))


def test_poisson_uses_covariates_and_is_not_constant():
    X, y = _frame()
    m = PoissonModel()
    m.fit(X, y)
    assert m._mode == "score" and "elo_diff" in m._glm_features
    p = m.predict_proba(X.drop(columns=["home_score", "away_score"]))["home_win_prob"].to_numpy()
    assert p.max() - p.min() > 0.4  # strength moves the forecast
    assert np.corrcoef(p, X["elo_diff"])[0, 1] > 0.9


def test_poisson_margin_sd_keeps_forecasts_moderate():
    X, y = _frame()
    m = PoissonModel()
    m.fit(X, y)
    assert 25 < m._margin_sd < 50
    p = m.predict_proba(X.drop(columns=["home_score", "away_score"]))["home_win_prob"].to_numpy()
    # pure Poisson variance would push ~all forecasts to the 0.01/0.99 clip
    assert ((p > 0.98) | (p < 0.02)).mean() < 0.05
    brier = np.mean((p - y.to_numpy()) ** 2)
    assert brier < 0.24


def test_poisson_predict_fills_missing_covariates():
    X, y = _frame()
    m = PoissonModel()
    m.fit(X, y)
    Xt = X.drop(columns=["home_score", "away_score", "home_avg_margin_l10"]).head(5).copy()
    Xt.loc[Xt.index[0], "elo_diff"] = np.nan
    p = m.predict_proba(Xt)["home_win_prob"]
    assert p.notna().all()
