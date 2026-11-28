"""Item 2: weather and unannounced lineups are gated out of the training features by default."""

from datetime import datetime

import pytest

from db.models.matches import Match
from db.models.player_lineups import PlayerLineup
from db.models.teams import Team
from db.models.weather_snapshots import WeatherSnapshot
from features.feature_builder import DatasetBuilder

KICKOFF = datetime(2025, 4, 1, 4, 0)


@pytest.fixture()
def seeded(db_session):
    db_session.add_all([Team(id=1, name="A", short_name="A"), Team(id=2, name="B", short_name="B")])
    db_session.add(Match(
        id=1, season=2025, round_number=1, home_team_id=1, away_team_id=2, match_time=KICKOFF,
        home_score=90, away_score=80, result="home", is_final=False, external_id="1",
    ))
    db_session.add(WeatherSnapshot(match_id=1, temperature_c=12.0, wind_speed_kmh=30.0))
    for team in (1, 2):  # historical lineup, provenance unknown (announced_at NULL)
        db_session.add(PlayerLineup(match_id=1, team_id=team, availability_index=0.6, key_players_absent=3))
    db_session.commit()
    return db_session


def test_weather_columns_absent_by_default(seeded):
    df = DatasetBuilder(seeded).build()
    assert not [c for c in df.columns if c.startswith("weather_")]


def test_weather_columns_present_when_flag_on(seeded):
    df = DatasetBuilder(seeded, include_weather=True).build()
    assert df.loc[0, "weather_temp_c"] == 12.0


def test_unannounced_lineup_ignored_by_default(seeded):
    row = DatasetBuilder(seeded).build().iloc[0]
    assert row["home_availability_index"] == 1.0  # default, not the 0.6 from the NULL-announced row


def test_unannounced_lineup_used_when_flag_on(seeded):
    row = DatasetBuilder(seeded, include_unannounced_lineups=True).build().iloc[0]
    assert row["home_availability_index"] == 0.6


def test_announced_lineup_after_kickoff_is_excluded(seeded):
    seeded.query(PlayerLineup).update({"announced_at": datetime(2025, 4, 1, 5, 0)})
    seeded.commit()
    assert DatasetBuilder(seeded).build().iloc[0]["home_availability_index"] == 1.0


def test_announced_lineup_before_kickoff_is_used(seeded):
    seeded.query(PlayerLineup).update({"announced_at": datetime(2025, 3, 31, 4, 0)})
    seeded.commit()
    assert DatasetBuilder(seeded).build().iloc[0]["home_availability_index"] == 0.6
