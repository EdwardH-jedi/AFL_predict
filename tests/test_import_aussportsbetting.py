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


def test_pre_2013_single_price_columns_are_never_used_and_era_is_recorded(db, tmp_path):
    head = HEAD + ["Home Odds", "Away Odds"]  # workbook also carries the single-price columns
    db.add_all([
        Match(id=10, season=2012, round_number=1, home_team_id=1, away_team_id=3,
              match_time=datetime(2012, 4, 7, 4, 0), is_final=False, external_id="10"),
        Match(id=11, season=2017, round_number=1, home_team_id=1, away_team_id=3,
              match_time=datetime(2017, 4, 7, 4, 0), is_final=False, external_id="11"),
        Match(id=12, season=2019, round_number=1, home_team_id=1, away_team_id=3,
              match_time=datetime(2019, 4, 6, 4, 0), is_final=False, external_id="12"),
        Match(id=13, season=2026, round_number=1, home_team_id=1, away_team_id=3,
              match_time=datetime(2026, 4, 4, 4, 0), is_final=False, external_id="13"),
    ])
    db.commit()
    rows = [["2012-04-07", "", "Collingwood", "Carlton", None, None, 1.60, 2.40],  # single price only
            ["2017-04-07", "", "Collingwood", "Carlton", 1.70, 2.20, 1.7, 2.2],
            ["2019-04-06", "", "Collingwood", "Carlton", 1.80, 2.10, 1.8, 2.1],
            ["2026-04-04", "", "Collingwood", "Carlton", 1.90, 2.00, 1.9, 2.0]]
    df, prov = read_workbook(_xlsx(tmp_path, rows, head=head))
    res = import_odds(db, df, prov)
    db.commit()
    assert (res.inserted, res.skipped_bad_odds) == (3, 1)
    snaps = {s.match_id: s for s in db.query(OddsSnapshot)}
    assert 10 not in snaps  # 2012: no Close odds -> NULL, single price not used as a fallback
    assert snaps[11].home_odds == 1.70 and "book=pinnacle" in snaps[11].provenance
    assert "book=bet365" in snaps[12].provenance
    assert 13 in snaps  # 2026 odds ARE imported (reachability is guarded downstream)
