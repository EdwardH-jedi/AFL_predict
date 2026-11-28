"""Item 5a: feature-timestamp leakage audit — clean data passes, planted violations FAIL."""

from datetime import datetime, timedelta

import pandas as pd
import pytest

from db.models.matches import Match
from db.models.odds_snapshots import OddsSnapshot
from db.models.player_lineups import PlayerLineup
from db.models.teams import Team
from evaluation.gate import audit_feature_timestamps
from features.feature_builder import DatasetBuilder
from features.holdout import HOLDOUT_SEASON

KICKOFF = datetime(2025, 4, 1, 4, 0)


def _odds(match_id=1, when=KICKOFF - timedelta(hours=3), kind="scheduled", home=1.8) -> OddsSnapshot:
    return OddsSnapshot(
        match_id=match_id, bookmaker="TAB", home_odds=home, away_odds=2.1, home_implied_prob=0.54,
        away_implied_prob=0.46, overround=1.05, snapshot_time=when, snapshot_type=kind,
    )


@pytest.fixture()
def db(db_session):
    db_session.add_all([Team(id=1, name="A", short_name="A"), Team(id=2, name="B", short_name="B")])
    db_session.add(Match(
        id=1, season=2025, round_number=1, home_team_id=1, away_team_id=2, match_time=KICKOFF,
        home_score=90, away_score=80, result="home", is_final=False, external_id="1",
    ))
    db_session.commit()
    return db_session


def _by_name(checks):
    return {c.name: c for c in checks}


def test_clean_pre_match_odds_pass(db):
    db.add(_odds())
    db.commit()
    df = DatasetBuilder(db).build()
    checks = _by_name(audit_feature_timestamps(db, df))
    assert all(c.ok for c in checks.values()), {n: c.detail for n, c in checks.items() if not c.ok}


def test_planted_odds_taken_after_kickoff_fail(db):
    # The only snapshot was captured after kickoff, yet a (stale/leaky) feature row carries its price.
    db.add(_odds(when=KICKOFF + timedelta(hours=1), home=1.55))
    db.commit()
    df = pd.DataFrame({"match_id": [1], "season": [2025], "bm_home_odds": [1.55]})
    c = _by_name(audit_feature_timestamps(db, df))["odds_pre_match"]
    assert not c.ok and "1" in c.detail


def test_synthetic_timestamps_are_reported_separately_not_as_verified(db):
    db.add(_odds(when=KICKOFF - timedelta(hours=2), kind="historical_consensus"))
    db.commit()
    df = DatasetBuilder(db).build()
    c = _by_name(audit_feature_timestamps(db, df))["odds_pre_match"]
    assert c.ok  # nothing is provably post-kickoff...
    assert any("unverified" in line for line in c.info)  # ...but it is not claimed as verified
    assert "0 verified" in c.detail


def test_planted_unannounced_lineup_fails_when_admitted(db):
    db.add(PlayerLineup(match_id=1, team_id=1, availability_index=0.5))  # announced_at NULL
    db.commit()
    df = DatasetBuilder(db, include_unannounced_lineups=True).build()
    bad = _by_name(audit_feature_timestamps(db, df, include_unannounced_lineups=True))["lineups_announced"]
    ok = _by_name(audit_feature_timestamps(db, DatasetBuilder(db).build()))["lineups_announced"]
    assert not bad.ok
    assert ok.ok


def test_planted_post_kickoff_lineup_never_admitted(db):
    db.add(PlayerLineup(match_id=1, team_id=1, availability_index=0.5, announced_at=KICKOFF + timedelta(hours=1)))
    db.commit()
    assert _by_name(audit_feature_timestamps(db, DatasetBuilder(db).build()))["lineups_announced"].ok


def test_planted_weather_columns_fail_when_flag_off(db):
    df = pd.DataFrame({"match_id": [1], "season": [2025], "weather_temp_c": [12.0]})
    assert not _by_name(audit_feature_timestamps(db, df))["gated_columns_absent"].ok
    assert _by_name(audit_feature_timestamps(db, df, include_weather=True))["gated_columns_absent"].ok


def test_planted_holdout_rows_fail_without_final_eval(db):
    df = pd.DataFrame({"match_id": [1], "season": [HOLDOUT_SEASON]})
    assert not _by_name(audit_feature_timestamps(db, df))["holdout_locked"].ok
    assert _by_name(audit_feature_timestamps(db, df, final_eval=True))["holdout_locked"].ok
