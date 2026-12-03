"""
features/extractors/decay.py
-----------------------------
Time-decayed win/margin tallies with shrinkage toward a prior.

Cumulative "all history since the database starts" rates are a clock: early seasons have few
games (missing values, extreme rates), later seasons many (rates pulled toward the mean), so a
classifier can tell seasons apart from the feature distribution alone. A tally whose weight decays
with a fixed half-life reaches a steady state a few half-lives after the start, independent of how
many years of history exist, and shrinkage toward a prior removes the missing-value pattern.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

_SECONDS_PER_DAY = 86400.0


def _naive(when: datetime | None) -> datetime | None:
    """Compare instants consistently: drop tzinfo (all stored match times are UTC)."""
    return when.replace(tzinfo=None) if when is not None and when.tzinfo is not None else when


@dataclass
class DecayedTally:
    """Exponentially decayed counts of games, wins (draw = 0.5) and points margin."""

    half_life_days: float
    weight: float = 0.0
    wins: float = 0.0
    margin: float = 0.0
    last: datetime | None = None

    def _decay_to(self, when: datetime | None) -> None:
        when = _naive(when)
        if when is None:
            return
        if self.last is not None:
            days = max((when - self.last).total_seconds() / _SECONDS_PER_DAY, 0.0)
            factor = 0.5 ** (days / self.half_life_days)
            self.weight *= factor
            self.wins *= factor
            self.margin *= factor
        self.last = when

    def add(self, when: datetime | None, won: float, margin: float) -> None:
        """Record one completed game (won: 1 win, 0.5 draw, 0 loss)."""
        self._decay_to(when)
        self.weight += 1.0
        self.wins += won
        self.margin += margin

    def as_of(self, when: datetime | None) -> DecayedTally:
        """A decayed copy at `when`; the stored tally is left unchanged."""
        copy = DecayedTally(self.half_life_days, self.weight, self.wins, self.margin, self.last)
        copy._decay_to(when)
        return copy

    def rate(self, prior: float, strength: float) -> float:
        """Win rate shrunk toward `prior` with `strength` pseudo-games."""
        return (self.wins + strength * prior) / (self.weight + strength)

    def avg_margin(self, strength: float) -> float:
        """Average margin shrunk toward 0 with `strength` pseudo-games."""
        return self.margin / (self.weight + strength)
