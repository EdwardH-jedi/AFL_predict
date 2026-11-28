"""
orchestration/jobs/import_aussportsbetting_odds.py
----------------------------------------------------
Import historical closing H2H odds from a MANUALLY downloaded AusSportsBetting AFL workbook
(default data/external/afl_odds.xlsx) into odds_snapshots.

  bookmaker      = "aussportsbetting"
  snapshot_type  = "closing"
  provenance     = source file + sha256 + which columns were read + timestamp caveat
  snapshot_time  = kickoff - 1 minute. The workbook carries no price timestamp, so this is an
                   ASSUMED closing time; `make gate` therefore reports these rows as unverified.

Odds are read from the "Home/Away Odds Close" columns only. Close exists from 2013; 2009-2012 rows have
only the single "Home/Away Odds" columns, which are IGNORED (those matches stay NULL, never a fallback).
If the workbook has no Close columns the import refuses. Rows with missing / <= 1.0 odds stay NULL.
provenance also records the source book per row (book=pinnacle before 2018-04-01, else bet365). Matches are paired by team and
date (+-1 day, local vs UTC). Idempotent.

CLI: python -m orchestration.jobs.import_aussportsbetting_odds [--path PATH] [--dry-run]
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from loguru import logger
from sqlalchemy.orm import Session

from collectors.team_normalizer import get_unknown_aliases, normalize
from db.models.matches import Match
from db.models.odds_snapshots import OddsSnapshot
from db.models.teams import Team

DEFAULT_PATH = Path("data/external/afl_odds.xlsx")
BOOKMAKER = "aussportsbetting"
SNAPSHOT_TYPE = "closing"
_PRE_KICKOFF = timedelta(minutes=1)
# Per the workbook owner: the source book is Pinnacle until April 2018, bet365 after. The exact day is
# not documented; 2018-04-01 is used, so any March-2018 row is labelled pinnacle. Adjust here if known.
ERA_SWITCH = date(2018, 4, 1)


def book_era(d) -> str:
    return "pinnacle" if d.date() < ERA_SWITCH else "bet365"


@dataclass
class ImportResult:
    inserted: int = 0
    skipped_existing: int = 0
    skipped_bad_odds: int = 0
    unmatched: int = 0


def read_workbook(path: Path) -> tuple[pd.DataFrame, str]:
    """Return (frame[date, home, away, home_odds, away_odds], provenance prefix)."""
    raw = pd.read_excel(path, header=None, engine="openpyxl")
    hdr = next((i for i in range(min(15, len(raw)))
                if {"Date", "Home Team", "Away Team"} <= set(raw.iloc[i].astype(str))), None)
    if hdr is None:
        raise ValueError(f"{path}: no header row with Date / Home Team / Away Team in the first 15 rows.")
    df = raw.iloc[hdr + 1:].copy()
    df.columns = [str(c).strip() for c in raw.iloc[hdr]]
    if "Home Odds Close" not in df.columns or "Away Odds Close" not in df.columns:
        raise ValueError(f"{path}: no 'Home/Away Odds Close' columns; found {list(df.columns)}. "
                         "Refusing to guess which column is the closing price.")
    out = pd.DataFrame({
        "date": pd.to_datetime(df["Date"], errors="coerce"),
        "home": df["Home Team"].astype(str), "away": df["Away Team"].astype(str),
        "home_odds": pd.to_numeric(df["Home Odds Close"], errors="coerce"),
        "away_odds": pd.to_numeric(df["Away Odds Close"], errors="coerce"),
    }).dropna(subset=["date"])
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]
    prov = (f"aussportsbetting_xlsx:{Path(path).name}:sha256={digest}:cols=Home Odds Close/Away Odds Close:"
            "single-price cols ignored:ts=assumed(kickoff-1min)")
    return out.reset_index(drop=True), prov


def import_odds(db: Session, rows: pd.DataFrame, provenance: str, dry_run: bool = False) -> ImportResult:
    res = ImportResult()
    team_id = {t.name: t.id for t in db.query(Team).all()}
    by_pair: dict[tuple[int, int], list[Match]] = {}
    for m in db.query(Match).filter(Match.match_time.isnot(None)).all():
        by_pair.setdefault((m.home_team_id, m.away_team_id), []).append(m)
    have = {r.match_id for r in db.query(OddsSnapshot.match_id)
            .filter(OddsSnapshot.bookmaker == BOOKMAKER, OddsSnapshot.snapshot_type == SNAPSHOT_TYPE)}

    for r in rows.itertuples(index=False):
        hid, aid = team_id.get(normalize(r.home)), team_id.get(normalize(r.away))
        cands = [m for m in by_pair.get((hid, aid), [])
                 if abs((m.match_time.date() - r.date.date()).days) <= 1] if hid and aid else []
        if len(cands) != 1:  # none, or ambiguous
            res.unmatched += 1
            continue
        m = cands[0]
        if m.id in have:
            res.skipped_existing += 1
            continue
        if not (pd.notna(r.home_odds) and pd.notna(r.away_odds) and r.home_odds > 1.0 and r.away_odds > 1.0):
            res.skipped_bad_odds += 1
            continue
        ph, pa = 1.0 / r.home_odds, 1.0 / r.away_odds
        over = ph + pa
        if not dry_run:
            db.add(OddsSnapshot(
                match_id=m.id, bookmaker=BOOKMAKER, home_odds=float(r.home_odds), away_odds=float(r.away_odds),
                home_implied_prob=round(ph / over, 6), away_implied_prob=round(pa / over, 6),
                overround=round(over, 6), snapshot_time=m.match_time - _PRE_KICKOFF,
                snapshot_type=SNAPSHOT_TYPE, provenance=f"{provenance}:book={book_era(r.date)}",
            ))
        have.add(m.id)
        res.inserted += 1
    if not dry_run:
        db.flush()
    unknown = get_unknown_aliases()
    if unknown:
        logger.warning(f"import_odds: unknown team names (add to ALIASES): {sorted(unknown)}")
    return res


def run(path: Path = DEFAULT_PATH, dry_run: bool = False) -> ImportResult:
    from db.session import db_session

    if not Path(path).exists():
        raise FileNotFoundError(f"{path} not found. Download the AusSportsBetting AFL workbook there first.")
    rows, prov = read_workbook(Path(path))
    with db_session() as db:
        res = import_odds(db, rows, prov, dry_run)
    logger.info(f"import_aussportsbetting_odds: {res} (file rows={len(rows)}, dry_run={dry_run})")
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Import AusSportsBetting closing odds.")
    ap.add_argument("--path", type=Path, default=DEFAULT_PATH)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    try:
        print(run(a.path, a.dry_run))
    except Exception:
        logger.exception("import_aussportsbetting_odds failed")
        sys.exit(1)
