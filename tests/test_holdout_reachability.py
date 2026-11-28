"""2026 rows (incl. imported odds) exist in the DB/parquet but are unreachable from training/tuning
code without --final-eval."""

from datetime import datetime

import pytest

from backtesting import elo_tuner, xgb_tuner
from db.models.matches import Match
from db.models.odds_snapshots import OddsSnapshot
from db.models.teams import Team
from features.feature_builder import DatasetBuilder
from features.holdout import HOLDOUT_SEASON, HoldoutViolation
from orchestration.jobs import run_backtest, train_models


@pytest.fixture()
def seeded(db_session):
    db_session.add_all([Team(id=1, name="A", short_name="A"), Team(id=2, name="B", short_name="B")])
    for i, season in enumerate([2025, HOLDOUT_SEASON], start=1):
        kick = datetime(season, 4, 1, 4, 0)
        db_session.add(Match(id=i, season=season, round_number=1, home_team_id=1, away_team_id=2, match_time=kick,
                             home_score=90, away_score=80, result="home", is_final=False, external_id=str(i)))
        db_session.add(OddsSnapshot(match_id=i, bookmaker="aussportsbetting", home_odds=1.8, away_odds=2.1,
                                    home_implied_prob=0.54, away_implied_prob=0.46, overround=1.03,
                                    snapshot_time=datetime(season, 4, 1, 3, 59), snapshot_type="closing"))
    db_session.commit()
    return db_session


def test_holdout_odds_are_in_db_but_not_in_training_builds(seeded):
    assert seeded.query(OddsSnapshot).filter(OddsSnapshot.match_id == 2).count() == 1  # imported
    live = DatasetBuilder(seeded).build()
    assert HOLDOUT_SEASON in set(live["season"]) and live.loc[live.season == HOLDOUT_SEASON, "bm_home_odds"].notna().all()
    assert HOLDOUT_SEASON not in set(DatasetBuilder(seeded).build(for_training=True)["season"])
    with pytest.raises(HoldoutViolation):
        DatasetBuilder(seeded).build(season=HOLDOUT_SEASON, for_training=True)


def test_every_parquet_loader_drops_holdout_without_final_eval(seeded, tmp_path, monkeypatch):
    feat = tmp_path / "features"
    feat.mkdir()
    DatasetBuilder(seeded).build().to_parquet(feat / "features_x.parquet")  # live build includes 2026
    for mod in (run_backtest, train_models, elo_tuner, xgb_tuner):
        monkeypatch.setattr(mod, "FEATURES_DIR", feat)
        load = mod._load_latest_features if hasattr(mod, "_load_latest_features") else mod._load_features
        assert HOLDOUT_SEASON not in set(load()["season"]), mod.__name__
        assert HOLDOUT_SEASON in set(load(final_eval=True)["season"]), mod.__name__
