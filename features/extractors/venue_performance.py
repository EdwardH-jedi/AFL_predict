"""
features/extractors/venue_performance.py
------------------------------------------
Venue-specific win-rate extractor.

Some teams perform markedly better or worse at specific grounds independent
of their general ELO rating — e.g. Geelong at Kardinia Park, Hawthorn at
the MCG, interstate teams visiting Perth. This extractor captures that
venue-specific signal.

Features produced:
  - home_venue_win_rate:  home team's time-decayed win rate at this venue, shrunk toward 0.5
  - away_venue_win_rate:  away team's time-decayed win rate at this venue (their wins regardless
                          of which side they were listed on), shrunk toward 0.5
  - venue_home_advantage: home_venue_win_rate - away_venue_win_rate
                          positive = home team historically does better at this ground

Stationarity:
  Games are weighted by a fixed half-life and the rate is shrunk toward 0.5, so the feature does
  not drift with how many seasons of history exist (an all-history rate is missing early and
  shrinks toward the mean later — a season clock). See features/extractors/decay.py.

Leakage policy:
  Only completed matches processed strictly before the current match in the
  sorted chronological pass contribute to venue statistics.
"""

from __future__ import annotations

from loguru import logger

from db.models.matches import Match
from features.extractors.base import BaseExtractor
from features.extractors.decay import DecayedTally

HALF_LIFE_DAYS = 365.0   # one year: a home ground sees ~11 games a season, an away ground ~1
PRIOR_STRENGTH = 5.0     # pseudo-games pulling the rate to 0.5

_NULL = {"home_venue_win_rate": None, "away_venue_win_rate": None, "venue_home_advantage": None}


class VenuePerformanceExtractor(BaseExtractor):
    """
    Venue-specific win-rate feature extractor.

    Tracks each (team_id, venue) pair's decayed win tally and emits shrunk win rates
    for both the home and away teams at the current match venue.
    """

    def extract(self, matches: list[Match]) -> dict[int, dict]:
        tallies: dict[tuple[int, str], DecayedTally] = {}
        result: dict[int, dict] = {}

        def rate_at(team_id: int, venue: str, when) -> float:
            tally = tallies.get((team_id, venue))
            if tally is None:
                return 0.5
            return tally.as_of(when).rate(0.5, PRIOR_STRENGTH)

        for match in matches:
            venue = match.venue
            if not venue:
                result[match.id] = dict(_NULL)
                continue

            home_vwr = rate_at(match.home_team_id, venue, match.match_time)
            away_vwr = rate_at(match.away_team_id, venue, match.match_time)
            result[match.id] = {
                "home_venue_win_rate": round(home_vwr, 4),
                "away_venue_win_rate": round(away_vwr, 4),
                "venue_home_advantage": round(home_vwr - away_vwr, 4),
            }

            # Update only for completed matches
            if not match.result:
                continue
            home_won = 1.0 if match.result == "home" else 0.0 if match.result == "away" else 0.5
            for team_id, won in ((match.home_team_id, home_won), (match.away_team_id, 1.0 - home_won)):
                key = (team_id, venue)
                if key not in tallies:
                    tallies[key] = DecayedTally(HALF_LIFE_DAYS)
                tallies[key].add(match.match_time, won, 0.0)

        logger.debug(
            f"VenuePerformanceExtractor: computed venue features for {len(result)} matches."
        )
        return result
