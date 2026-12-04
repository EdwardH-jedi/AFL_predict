"""Item 3: season 2026 is a locked holdout — training/tuning paths must opt in via final_eval."""

from datetime import datetime

import pandas as pd
import pytest

from config.settings import get_settings
from db.models.matches import Match
from db.models.teams import Team
from features.feature_builder import DatasetBuilder
from features.holdout import HOLDOUT_SEASON, HoldoutViolation, enforce_holdout


def _frame() -> pd.DataFrame:
    return pd.DataFrame({"match_id": [1, 2, 3], "season": [2024, 2025, HOLDOUT_SEASON]})


def test_default_holdout_is_2026():
    assert HOLDOUT_SEASON == get_settings().holdout_season == 2026


def test_explicit_holdout_request_raises_without_final_eval():
    with pytest.raises(HoldoutViolation):
        enforce_holdout(_frame(), final_eval=False, requested_season=HOLDOUT_SEASON)


def test_holdout_rows_are_dropped_not_leaked_when_not_requested():
    out = enforce_holdout(_frame(), final_eval=False)
    assert HOLDOUT_SEASON not in set(out["season"])
    assert len(out) == 2


def test_final_eval_passes_everything_through():
    out = enforce_holdout(_frame(), final_eval=True, requested_season=HOLDOUT_SEASON)
    assert HOLDOUT_SEASON in set(out["season"])
    assert len(out) == 3


@pytest.fixture()
def seeded(db_session):
    db_session.add_all([Team(id=1, name="A", short_name="A"), Team(id=2, name="B", short_name="B")])
    for i, season in enumerate([2025, HOLDOUT_SEASON], start=1):
        db_session.add(Match(
            id=i, season=season, round_number=1, home_team_id=1, away_team_id=2,
            match_time=datetime(season, 4, 1, 4, 0), home_score=90, away_score=80,
            result="home", is_final=False, external_id=str(i),
        ))
    db_session.commit()
    return db_session


def test_builder_training_request_for_holdout_raises(seeded):
    with pytest.raises(HoldoutViolation):
        DatasetBuilder(seeded).build(season=HOLDOUT_SEASON, for_training=True)


def test_builder_training_without_season_excludes_holdout(seeded):
    df = DatasetBuilder(seeded).build(for_training=True)
    assert set(df["season"]) == {2025}


def test_builder_training_with_final_eval_allows_holdout(seeded):
    df = DatasetBuilder(seeded).build(season=HOLDOUT_SEASON, for_training=True, final_eval=True)
    assert set(df["season"]) == {HOLDOUT_SEASON}


def test_live_build_still_serves_holdout_season(seeded):
    # The daily inference build must keep working: it is not a training request.
    df = DatasetBuilder(seeded).build(season=HOLDOUT_SEASON)
    assert set(df["season"]) == {HOLDOUT_SEASON}
