"""
features/extractors/h2h.py
----------------------------
Head-to-head (H2H) feature extractor.

Some AFL matchups are historically lopsided regardless of current form —
the H2H record captures rivalry dynamics that ELO and rolling form miss.

Features produced (per match, from the home team's perspective):
  - h2h_home_win_rate: home team's time-decayed win rate against this opponent
                       (draw = half a win), shrunk toward 0.5
  - h2h_avg_margin:    home team's time-decayed average points margin against this opponent,
                       shrunk toward 0

Stationarity:
  Meetings are counted in both directions (either team at home) and weighted by a fixed
  half-life, with shrinkage toward a prior. A count- or all-history-based rate would grow with
  calendar time (missing early, extreme early, pulled to the mean later) and act as a season
  clock; see features/extractors/decay.py. Values are always emitted, never None.

Leakage policy:
  Only completed matches with match_time strictly before the current match contribute: the
  features are emitted before the current match is added, over the chronologically sorted list.
"""

from __future__ import annotations

from loguru import logger

from db.models.matches import Match
from features.extractors.base import BaseExtractor
from features.extractors.decay import DecayedTally

HALF_LIFE_DAYS = 730.0   # two years: pairs meet ~1-2 times a season
PRIOR_STRENGTH = 2.0     # pseudo-meetings pulling the rate to 0.5 and the margin to 0


class H2HExtractor(BaseExtractor):
    """
    Head-to-head feature extractor.

    One decayed tally per unordered team pair, stored from the perspective of the team with the
    lower id; the home team's view is the stored one or its complement.
    """

    def extract(self, matches: list[Match]) -> dict[int, dict]:
        tallies: dict[tuple[int, int], DecayedTally] = {}
        result: dict[int, dict] = {}

        for match in matches:
            home, away = match.home_team_id, match.away_team_id
            key = (min(home, away), max(home, away))
            tally = tallies.get(key)

            if tally is None:
                result[match.id] = {"h2h_home_win_rate": 0.5, "h2h_avg_margin": 0.0}
            else:
                now = tally.as_of(match.match_time)
                rate = now.rate(0.5, PRIOR_STRENGTH)
                margin = now.avg_margin(PRIOR_STRENGTH)
                if home != key[0]:  # stored view is the away team's
                    rate, margin = 1.0 - rate, -margin
                result[match.id] = {
                    "h2h_home_win_rate": round(rate, 4),
                    "h2h_avg_margin": round(margin, 2),
                }

            if not match.result or match.home_score is None or match.away_score is None:
                continue

            home_margin = match.home_score - match.away_score
            home_won = 1.0 if home_margin > 0 else 0.5 if home_margin == 0 else 0.0
            if home == key[0]:
                won, margin = home_won, float(home_margin)
            else:
                won, margin = 1.0 - home_won, float(-home_margin)
            if tally is None:
                tally = tallies[key] = DecayedTally(HALF_LIFE_DAYS)
            tally.add(match.match_time, won, margin)

        logger.debug(f"H2HExtractor: computed H2H features for {len(result)} matches.")
        return result
