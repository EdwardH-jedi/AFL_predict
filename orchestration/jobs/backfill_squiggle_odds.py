"""
orchestration/jobs/backfill_squiggle_odds.py
---------------------------------------------
One-shot job: backfill historical bookmaker consensus odds from the Squiggle
tips API (source=5, "Punters" — punters.com.au bookmaker aggregator).

Why Punters?
  Punters.com.au aggregates real bookmaker H2H prices into a single consensus
  implied probability. The Squiggle tips API exposes this as `hconfidence`
  (home team win % as seen by the market pre-match).  This is the closest
  proxy to bookmaker implied probability available for historical AFL seasons.

Coverage: whatever Squiggle returns for source 5 from 2012 on — NOT assumed.
Games with no Punters tip get NO snapshot (odds stay NULL and the match is
excluded from market-comparison metrics). The Squiggle *model* is never used
as a stand-in for a bookmaker price. Run `make odds-coverage` for the real
per-season coverage.

Provenance caveat: Squiggle exposes no price timestamp, so snapshot_time is
synthetic (kickoff - 2h) and rows are tagged snapshot_type="historical_consensus".
The `make gate` timestamp audit reports these separately as unverified.

Idempotency: safe to re-run — skips any match that already has a
squiggle_punters snapshot.

CLI usage:
    python -m orchestration.jobs.backfill_squiggle_odds
    python -m orchestration.jobs.backfill_squiggle_odds --seasons 2023 2024 2025
    python -m orchestration.jobs.backfill_squiggle_odds --dry-run
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, date, timedelta

import httpx
from loguru import logger

from db.models.matches import Match
from db.models.odds_snapshots import OddsSnapshot
from db.session import db_session

_SQUIGGLE_URL = "https://api.squiggle.com.au/"
_USER_AGENT = "AFL-predict-research/0.1 (personal research; non-commercial)"

# Punters = bookmaker-consensus source on Squiggle (source id 5). No fallback source.
_PUNTERS_SOURCE_ID = 5

_BOOKMAKER_KEY = "squiggle_punters"
_BACKFILL_SEASONS = list(range(2012, date.today().year + 1))  # 2012 onward

# Pre-match snapshot offset: store snapshot as 2 hours before match_time
# so BookmakerExtractor (which requires snapshot_time < match_time) picks it up.
_PRE_MATCH_OFFSET = timedelta(hours=2)

# Polite delay between Squiggle API calls
_REQUEST_DELAY = 1.2


def run(seasons: list[int] | None = None, dry_run: bool = False) -> None:
    raise RuntimeError(
        "backfill_squiggle_odds is disabled: Squiggle 'Punters' confidence is not bookmaker odds. "
        "Use `make import-odds` (AusSportsBetting workbook) instead."
    )
    target_seasons = seasons or _BACKFILL_SEASONS
    logger.info(
        f"==> backfill_squiggle_odds: starting "
        f"(seasons={target_seasons}, dry_run={dry_run})"
    )

    with db_session() as db:
        # Build external_id → match lookup for all target seasons up front
        matches_by_ext_id: dict[str, Match] = {
            m.external_id: m
            for m in db.query(Match).filter(Match.season.in_(target_seasons)).all()
        }
        logger.info(
            f"backfill_squiggle_odds: {len(matches_by_ext_id)} DB matches "
            f"across seasons {target_seasons[0]}–{target_seasons[-1]}"
        )

        # Which match IDs already have a squiggle_punters snapshot?
        existing_ids: set[int] = {
            row.match_id
            for row in db.query(OddsSnapshot.match_id)
            .filter(OddsSnapshot.bookmaker == _BOOKMAKER_KEY)
            .all()
        }
        logger.info(
            f"backfill_squiggle_odds: {len(existing_ids)} matches already have "
            f"a {_BOOKMAKER_KEY!r} snapshot — will skip."
        )

        total_inserted = 0
        total_skipped = 0
        total_no_match = 0

        for season in target_seasons:
            inserted, skipped, no_match = _process_season(
                db, season, matches_by_ext_id, existing_ids, dry_run
            )
            total_inserted += inserted
            total_skipped += skipped
            total_no_match += no_match
            time.sleep(_REQUEST_DELAY)

    logger.info(
        f"==> backfill_squiggle_odds: done — "
        f"{total_inserted} inserted, {total_skipped} already existed, "
        f"{total_no_match} games not in DB."
    )


def _process_season(
    db,
    season: int,
    matches_by_ext_id: dict[str, Match],
    existing_ids: set[int],
    dry_run: bool,
) -> tuple[int, int, int]:
    """Fetch tips for one season and insert snapshots. Returns (inserted, skipped, no_match)."""
    tips = _fetch_tips(season)
    if not tips:
        logger.warning(f"backfill_squiggle_odds: no tips returned for {season}")
        return 0, 0, 0

    tips_by_game: dict[int, dict] = {tip["gameid"]: tip for tip in tips}  # Punters only

    inserted = skipped = no_match = 0

    for gid, tip in tips_by_game.items():
        hconf = tip.get("hconfidence")
        if not hconf:
            logger.debug(f"backfill_squiggle_odds: gameid={gid} no hconfidence — skip")
            no_match += 1
            continue

        match = matches_by_ext_id.get(str(gid))
        if match is None:
            logger.debug(f"backfill_squiggle_odds: gameid={gid} not in DB — skip")
            no_match += 1
            continue

        if match.id in existing_ids:
            skipped += 1
            continue

        if match.match_time is None:
            logger.debug(
                f"backfill_squiggle_odds: match_id={match.id} has no match_time — skip"
            )
            no_match += 1
            continue

        snapshot = _build_snapshot(match, float(hconf))
        if dry_run:
            logger.info(
                f"[DRY RUN] match_id={match.id} {season} R{tip.get('round')} "
                f"{tip.get('hteam')} vs {tip.get('ateam')} "
                f"home_prob={snapshot.home_implied_prob:.3f}"
            )
        else:
            db.add(snapshot)
            existing_ids.add(match.id)  # prevent double-insert within this run

        inserted += 1

    if not dry_run:
        db.flush()

    logger.info(
        f"backfill_squiggle_odds: {season} — "
        f"{inserted} inserted, {skipped} skipped, {no_match} no DB match "
        f"(from {len(tips_by_game)} unique games)"
    )
    return inserted, skipped, no_match


def _build_snapshot(match: Match, hconfidence: float) -> OddsSnapshot:
    """
    Build an OddsSnapshot from a Squiggle Punters hconfidence value.

    hconfidence is the home team win % as implied by bookmaker consensus.
    It is already overround-normalised (home + away = 100%).
    """
    home_prob = hconfidence / 100.0
    away_prob = 1.0 - home_prob

    # Back-calculate approximate decimal odds (no overround applied — Punters
    # already normalises). These are approximations used only for Kelly sizing.
    home_odds = round(1.0 / home_prob, 3) if home_prob > 0 else None
    away_odds = round(1.0 / away_prob, 3) if away_prob > 0 else None

    # Snapshot time: 2 hours before kickoff so BookmakerExtractor picks it up
    match_time = match.match_time
    if match_time.tzinfo is None:
        match_time = match_time.replace(tzinfo=UTC)
    snapshot_time = match_time - _PRE_MATCH_OFFSET

    return OddsSnapshot(
        match_id=match.id,
        bookmaker=_BOOKMAKER_KEY,
        home_odds=home_odds,
        away_odds=away_odds,
        home_implied_prob=round(home_prob, 6),
        away_implied_prob=round(away_prob, 6),
        overround=1.0,  # Punters normalises to 100%
        snapshot_time=snapshot_time,
        snapshot_type="historical_consensus",
    )


def _fetch_tips(season: int) -> list[dict]:
    """Fetch all Punters (bookmaker-consensus) tips for a season from Squiggle."""
    try:
        r = httpx.get(
            _SQUIGGLE_URL,
            params={"q": "tips", "year": season},
            headers={"User-Agent": _USER_AGENT},
            timeout=30,
            follow_redirects=True,
        )
        r.raise_for_status()
        tips = r.json().get("tips", [])
        return [t for t in tips if t.get("sourceid") == _PUNTERS_SOURCE_ID]
    except Exception as exc:
        logger.error(f"backfill_squiggle_odds: failed to fetch {season} tips: {exc}")
        return []


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Backfill historical AFL odds from Squiggle Punters tips.")
    p.add_argument("--seasons", nargs="+", type=int, help="Seasons to backfill (default: 2012–current)")
    p.add_argument("--dry-run", action="store_true", help="Log without writing to DB")
    return p.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    try:
        run(seasons=args.seasons, dry_run=args.dry_run)
    except Exception:
        logger.exception("backfill_squiggle_odds: unhandled error")
        sys.exit(1)
