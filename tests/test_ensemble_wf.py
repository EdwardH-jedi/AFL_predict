"""Item 4: ensemble calibrators and weights are fit only on folds strictly before the test fold."""

import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression

from backtesting.ensemble_wf import ensemble_walk_forward, paired_vs_baseline, results_table
from models.base_model import BaseModel


class _Logit(BaseModel):
    def __init__(self, name: str, col: str) -> None:
        self.name, self._col = name, col

    def fit(self, X, y):
        self._m = LogisticRegression().fit(X[[self._col]], y)

    def predict_proba(self, X):
        p = self._m.predict_proba(X[[self._col]])[:, 1]
        return pd.DataFrame({"match_id": X["match_id"].to_numpy(), "home_win_prob": p, "away_win_prob": 1 - p})


class _Broken(_Logit):
    def fit(self, X, y):
        raise RuntimeError("boom")


FACTORIES = {"a": lambda: _Logit("a", "x1"), "b": lambda: _Logit("b", "x2")}


def _frame(seed: int = 0, seasons=range(2018, 2024), per_season: int = 120) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for s in seasons:
        x1, x2 = rng.normal(size=per_season), rng.normal(size=per_season)
        y = (rng.random(per_season) < 1 / (1 + np.exp(-(x1 + 0.5 * x2)))).astype(int)
        t = pd.date_range(f"{s}-03-20", periods=per_season, freq="D")
        bm = np.where(rng.random(per_season) < 0.5, 1 / (1 + np.exp(-x1)), np.nan)
        rows.append(pd.DataFrame({
            "match_id": np.arange(per_season) + s * 1000, "season": s, "match_time": t,
            "x1": x1, "x2": x2, "home_win": y, "bm_home_implied_prob": bm,
        }))
    return pd.concat(rows, ignore_index=True)


def _ens(result, season):
    p = result.predictions
    return p[(p["model"] == "ensemble") & (p["season"] == season)].set_index("match_id")["p"]


def test_calibration_uses_only_strictly_earlier_seasons():
    r = ensemble_walk_forward(_frame(), FACTORIES, min_train_seasons=2, min_cal_rows=100)
    assert r.warmup_seasons == [2020]  # first test season has no prior OOS history
    for season, used in r.calibration_seasons.items():
        assert used and max(used) < season


def test_ensemble_forecast_is_blind_to_test_and_later_labels():
    base = _frame()
    r1 = ensemble_walk_forward(base, FACTORIES)
    flipped = base.copy()
    later = flipped["season"] >= 2022  # corrupt labels of test season 2022 and everything after
    flipped.loc[later, "home_win"] = 1 - flipped.loc[later, "home_win"]
    r2 = ensemble_walk_forward(flipped, FACTORIES)
    pd.testing.assert_series_equal(_ens(r1, 2022), _ens(r2, 2022))
    assert not _ens(r1, 2023).equals(_ens(r2, 2023))  # sanity: later seasons DO see 2022 labels


def test_component_failure_raises_instead_of_being_skipped():
    with pytest.raises(RuntimeError, match="boom"):
        ensemble_walk_forward(_frame(), {"a": lambda: _Logit("a", "x1"), "b": lambda: _Broken("b", "x2")})


def test_results_and_paired_comparison_use_identical_eligible_matches():
    r = ensemble_walk_forward(_frame(), FACTORIES)
    table = results_table(r.predictions)
    assert {"a", "b", "ensemble", "bookmaker"} <= set(table["model"])
    book = table[table["model"] == "bookmaker"]
    assert (book["n_all"] == book["n_elig"]).all()  # bookmaker is only ever scored where it quoted
    cmp = paired_vs_baseline(r.predictions, "ensemble", "bookmaker")
    assert cmp["n"] > 0 and cmp["brier_lo"] <= cmp["brier_diff"] <= cmp["brier_hi"]
