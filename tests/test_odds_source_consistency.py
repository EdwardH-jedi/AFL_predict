"""Odds features must not mix sources: consensus rows are ignored and movement stays within one book."""

from datetime import UTC, datetime, timedelta

import pandas as pd
import pytest

from db.models.matches import Match
from db.models.odds_snapshots import OddsSnapshot
from db.models.teams import Team
from features.extractors.bookmaker import BookmakerExtractor
from features.extractors.odds_movement import OddsMovementExtractor
from features.feature_builder import DatasetBuilder
from features.holdout import ODDS_ARTIFACT_COLUMNS, gated_columns

KICKOFF = datetime(2025, 4, 1, 4, 0, tzinfo=UTC)


def _snap(match_id, bookmaker, home, away, overround, before, snapshot_type):
    return OddsSnapshot(
        match_id=match_id, bookmaker=bookmaker,
        home_odds=home, away_odds=away,
        home_implied_prob=round(1 / home / overround, 4), away_implied_prob=round(1 / away / overround, 4),
        overround=overround, snapshot_time=KICKOFF - before, snapshot_type=snapshot_type,
    )


@pytest.fixture()
def match(db_session):
    db_session.add_all([Team(id=1, name="A", short_name="A"), Team(id=2, name="B", short_name="B")])
    m = Match(id=1, season=2025, round_number=1, home_team_id=1, away_team_id=2,
              match_time=KICKOFF, is_final=False, external_id="1")
    db_session.add(m)
    db_session.commit()
    return m


def test_consensus_only_match_has_no_bookmaker_price(db_session, match):
    db_session.add(_snap(1, "squiggle_punters", 1.6, 2.5, 1.0, timedelta(hours=2), "historical_consensus"))
    db_session.commit()
    row = BookmakerExtractor(db_session).extract([match])[1]
    assert row["bm_home_implied_prob"] is None
    assert row["bm_overround"] is None


def test_real_close_is_used_and_consensus_ignored(db_session, match):
    db_session.add_all([
        _snap(1, "squiggle_punters", 1.6, 2.5, 1.0, timedelta(hours=2), "historical_consensus"),
        _snap(1, "aussportsbetting", 1.55, 2.45, 1.04, timedelta(minutes=1), "closing"),
    ])
    db_session.commit()
    assert BookmakerExtractor(db_session).extract([match])[1]["bm_home_odds"] == pytest.approx(1.55)


def test_no_cross_source_drift(db_session, match):
    db_session.add_all([
        _snap(1, "squiggle_punters", 1.6, 2.5, 1.0, timedelta(hours=2), "historical_consensus"),
        _snap(1, "aussportsbetting", 1.55, 2.45, 1.04, timedelta(minutes=1), "closing"),
    ])
    db_session.commit()
    row = OddsMovementExtractor(db_session).extract([match])[1]
    assert row["bm_home_odds_drift"] is None  # single book -> movement unknown, never 0.0
    assert row["bm_away_odds_drift"] is None


def test_same_book_drift_still_computed(db_session, match):
    db_session.add_all([
        _snap(1, "tab", 2.0, 1.8, 1.05, timedelta(hours=24), "scheduled"),
        _snap(1, "tab", 1.8, 2.0, 1.05, timedelta(hours=1), "scheduled"),
    ])
    db_session.commit()
    row = OddsMovementExtractor(db_session).extract([match])[1]
    assert row["bm_home_odds_drift"] == pytest.approx(-0.1)


def test_odds_artifact_columns_gated_by_default():
    cols = ["elo_diff", "bm_home_implied_prob", *ODDS_ARTIFACT_COLUMNS]
    assert set(gated_columns(cols)) == set(ODDS_ARTIFACT_COLUMNS)
    assert gated_columns(cols, include_odds_movement=True) == []


def test_builder_omits_odds_artifact_columns_by_default(db_session, match):
    db_session.add(_snap(1, "aussportsbetting", 1.55, 2.45, 1.04, timedelta(minutes=1), "closing"))
    db_session.commit()
    cols = set(DatasetBuilder(db_session).build().columns)
    assert "bm_home_implied_prob" in cols
    assert not cols & set(ODDS_ARTIFACT_COLUMNS)
    assert set(ODDS_ARTIFACT_COLUMNS) <= set(DatasetBuilder(db_session, include_odds_movement=True).build().columns)


def test_gate_flags_planted_odds_artifact_column():
    df = pd.DataFrame({"match_id": [1], "season": [2025], "bm_away_odds_drift": [0.1]})
    assert gated_columns(df.columns) == ["bm_away_odds_drift"]
