"""A model with no forecast for some matches (bookmaker without a quote) is scored on the rest, not crashed."""

import numpy as np
import pandas as pd
import pytest

from evaluation.evaluator import Evaluator


def test_matches_without_forecast_are_excluded_not_imputed():
    preds = pd.DataFrame({
        "match_id": [1, 2, 3, 4],
        "home_win_prob": [0.8, np.nan, 0.3, 0.6],
        "away_win_prob": [0.2, np.nan, 0.7, 0.4],
    })
    actuals = pd.Series([1, 0, 0, np.nan])
    result = Evaluator().evaluate("bookmaker_baseline", preds, actuals)
    assert result.n_samples == 2  # match 2 has no quote, match 4 is unplayed
    assert result.brier_score == pytest.approx(((0.8 - 1) ** 2 + 0.3 ** 2) / 2, abs=1e-5)
    assert result.accuracy == 1.0
