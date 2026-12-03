"""Isotonic calibration must never output a certain (0 or 1) forecast, in production or walk-forward."""

import numpy as np
import pandas as pd

from backtesting.ensemble_wf import ensemble_walk_forward
from models.base_model import BaseModel
from models.calibrated_model import (
    CALIBRATION_CEIL,
    CALIBRATION_FLOOR,
    CalibratedModel,
    bounded_isotonic,
)


class _Column(BaseModel):
    """Raw forecast = a feature column; lets the test plant extreme, one-sided tails."""

    def __init__(self, name: str = "col", col: str = "x") -> None:
        self.name, self.version, self._col = name, "t", col

    def fit(self, X, y, **kwargs):
        pass

    def predict_proba(self, X):
        p = X[self._col].to_numpy(dtype=float)
        return pd.DataFrame({"match_id": X["match_id"].to_numpy(), "home_win_prob": p, "away_win_prob": 1 - p})


def _one_sided_tails(n: int = 400, seed: int = 0) -> tuple[pd.DataFrame, pd.Series]:
    """Every low forecast lost and every high forecast won: an unbounded isotonic fit maps them to 0 and 1."""
    rng = np.random.default_rng(seed)
    x = rng.uniform(0.05, 0.95, n)
    y = (rng.random(n) < x).astype(int)
    y[x < 0.15], y[x > 0.85] = 0, 1
    return pd.DataFrame({"match_id": np.arange(n), "x": x}), pd.Series(y)


def test_bounded_isotonic_never_reaches_zero_or_one():
    X, y = _one_sided_tails()
    out = bounded_isotonic().fit(X["x"], y).predict(np.array([0.0, 0.05, 0.5, 0.95, 1.0]))
    assert out.min() >= CALIBRATION_FLOOR and out.max() <= CALIBRATION_CEIL


def test_calibrated_model_output_is_bounded():
    X, y = _one_sided_tails()
    model = CalibratedModel(_Column())
    model.calibrate(X, y)
    p = model.predict_proba(X)["home_win_prob"]
    assert p.min() >= CALIBRATION_FLOOR and p.max() <= CALIBRATION_CEIL


def test_ensemble_walk_forward_forecasts_are_bounded():
    frames = []
    for i, season in enumerate(range(2018, 2023)):
        X, y = _one_sided_tails(seed=i)
        frames.append(X.assign(
            match_id=X["match_id"] + season * 1000, season=season, home_win=y,
            match_time=pd.date_range(f"{season}-03-20", periods=len(X), freq="h"),
            bm_home_implied_prob=X["x"],
        ))
    df = pd.concat(frames, ignore_index=True)
    r = ensemble_walk_forward(df, {"col": lambda: _Column()}, min_train_seasons=1, min_cal_rows=100,
                              calibrated={"col"})
    ens = r.predictions.query("model == 'ensemble'")["p"].dropna()
    assert len(ens) > 0
    assert ens.min() >= CALIBRATION_FLOOR and ens.max() <= CALIBRATION_CEIL
