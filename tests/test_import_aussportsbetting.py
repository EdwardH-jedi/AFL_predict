"""Item 2: AusSportsBetting closing-odds importer (provenance, NULLs, idempotency, fail-loud)."""

from datetime import datetime

import openpyxl
import pytest

from db.models.matches import Match
from db.models.odds_snapshots import OddsSnapshot
from db.models.teams import Team
from orchestration.jobs.import_aussportsbetting_odds import import_odds, read_workbook

HEAD = ["Date", "Kick-off (local)", "Home Team", "Away Team", "Home Odds Close", "Away Odds Close"]


def _xlsx(tmp_path, rows, head=HEAD):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["AFL Results and Odds (preamble row)"])
    ws.append(head)
    for r in rows:
        ws.append(r)
    path = tmp_path / "afl_odds.xlsx"
    wb.save(path)
    return path


@pytest.fixture()
def db(db_session):
    db_session.add_all([Team(id=1, name="Collingwood", short_name="COL"),
                        Team(id=2, name="Western Bulldogs", short_name="WB"),
                        Team(id=3, name="Carlton", short_name="CAR")])
    # kickoff 2024-03-16 02:30 UTC == 13:30 AEDT same date; second match crosses the UTC date line
    db_session.add(Match(id=1, season=2024, round_number=1, home_team_id=1, away_team_id=2,
                         match_time=datetime(2024, 3, 16, 2, 30), is_final=False, external_id="1"))
    db_session.add(Match(id=2, season=2024, round_number=1, home_team_id=3, away_team_id=1,
                         match_time=datetime(2024, 3, 16, 9, 30), is_final=False, external_id="2"))
    db_session.commit()
    return db_session


def test_import_stores_closing_odds_with_provenance_and_is_idempotent(db, tmp_path):
    rows = [["2024-03-16", "13:30", "Collingwood", "Footscray", 1.50, 2.80],   # alias -> Western Bulldogs
            ["2024-03-16", "20:30", "Carlton", "Collingwood", None, 1.90],      # missing odds -> stays NULL
            ["2024-03-17", "13:30", "Carlton", "Nowhere FC", 2.0, 1.8]]         # unknown team -> unmatched
    df, prov = read_workbook(_xlsx(tmp_path, rows))
    res = import_odds(db, df, prov)
    db.commit()
    assert (res.inserted, res.skipped_bad_odds, res.unmatched) == (1, 1, 1)
    snap = db.query(OddsSnapshot).one()
    assert (snap.match_id, snap.bookmaker, snap.snapshot_type) == (1, "aussportsbetting", "closing")
    assert snap.home_odds == 1.5 and abs(snap.home_implied_prob + snap.away_implied_prob - 1) < 1e-5
    assert snap.snapshot_time == datetime(2024, 3, 16, 2, 29)  # kickoff - 1 min, strictly pre-match
    assert "sha256=" in snap.provenance and "Odds Close" in snap.provenance and "assumed" in snap.provenance
    assert import_odds(db, df, prov).inserted == 0  # idempotent


def test_dry_run_writes_nothing(db, tmp_path):
    df, prov = read_workbook(_xlsx(tmp_path, [["2024-03-16", "13:30", "Collingwood", "Footscray", 1.5, 2.8]]))
    assert import_odds(db, df, prov, dry_run=True).inserted == 1
    assert db.query(OddsSnapshot).count() == 0


def test_refuses_workbook_without_close_columns(tmp_path):
    path = _xlsx(tmp_path, [["2024-03-16", "13:30", "Collingwood", "Carlton", 1.5, 2.8]],
                 head=["Date", "Kick-off (local)", "Home Team", "Away Team", "Home Odds", "Away Odds"])
    with pytest.raises(ValueError, match="Refusing to guess"):
        read_workbook(path)
