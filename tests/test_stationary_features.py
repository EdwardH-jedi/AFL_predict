"""History-based features must not act as a season clock (adversarial gate) and must stay leak-free."""

from datetime import datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from features.extractors.decay import DecayedTally
from features.extractors.form import FormExtractor
from features.extractors.h2h import H2HExtractor
from features.extractors.venue_performance import VenuePerformanceExtractor
from features.holdout import ERA_LEVEL_COLUMNS, training_frame

T0 = datetime(2010, 4, 1, 4, 0)


def _m(mid, home, away, days, hs=None, as_=None, venue="MCG"):
    result = None if hs is None else ("home" if hs > as_ else "away" if hs < as_ else "draw")
    return SimpleNamespace(
        id=mid, home_team_id=home, away_team_id=away, match_time=T0 + timedelta(days=days),
        home_score=hs, away_score=as_, result=result, venue=venue, season=2010, round_number=1,
    )


def test_decayed_tally_halves_after_one_half_life():
    t = DecayedTally(half_life_days=10)
    t.add(T0, 1.0, 20.0)
    later = t.as_of(T0 + timedelta(days=10))
    assert later.weight == pytest.approx(0.5)
    assert later.wins == pytest.approx(0.5)
    assert t.weight == pytest.approx(1.0)  # as_of does not mutate


def test_h2h_first_meeting_is_prior_not_missing():
    out = H2HExtractor().extract([_m(1, 1, 2, 0)])
    assert out[1] == {"h2h_home_win_rate": 0.5, "h2h_avg_margin": 0.0}


def test_h2h_counts_both_directions_from_home_view():
    out = H2HExtractor().extract([_m(1, 1, 2, 0, 100, 60), _m(2, 2, 1, 30)])
    # team 1 beat team 2 by 40; at the reverse fixture team 2 is home, so its view is negative
    assert out[2]["h2h_home_win_rate"] < 0.5
    assert out[2]["h2h_avg_margin"] < 0


def test_h2h_uses_only_earlier_matches():
    out = H2HExtractor().extract([_m(1, 1, 2, 0, 100, 60)])
    assert out[1]["h2h_home_win_rate"] == 0.5  # its own result is not visible to itself


def test_venue_rate_shrinks_and_never_missing():
    games = [_m(i, 1, 2, i * 7, 100, 50) for i in range(1, 4)] + [_m(99, 1, 3, 40)]
    out = VenuePerformanceExtractor().extract(games)
    assert out[1]["home_venue_win_rate"] == 0.5
    assert 0.5 < out[99]["home_venue_win_rate"] < 1.0  # 3 wins shrunk toward 0.5
    assert out[99]["away_venue_win_rate"] == 0.5        # team 3 never played there


def test_form_emits_margin():
    out = FormExtractor().extract([_m(1, 1, 2, 0, 100, 60), _m(2, 1, 2, 7)])
    assert out[2]["home_avg_margin_l10"] == 40.0
    assert out[2]["away_avg_margin_l10"] == -40.0


def test_training_frame_drops_burn_in_seasons_and_era_levels():
    df = pd.DataFrame({
        "season": [2012, 2013, 2025],
        "elo_diff": [1.0, 2.0, 3.0],
        **{c: [1.0, 2.0, 3.0] for c in ERA_LEVEL_COLUMNS},
    })
    out = training_frame(df)
    assert list(out["season"]) == [2013, 2025]
    assert not set(ERA_LEVEL_COLUMNS) & set(out.columns)
    assert "elo_diff" in out.columns
