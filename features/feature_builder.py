"""
features/feature_builder.py
-----------------------------
DatasetBuilder — orchestrates all feature extractors into a single DataFrame.

Each match produces one row with all feature columns. The builder:
  1. Loads matches from the DB (sorted chronologically).
  2. Runs each extractor in sequence, collecting per-match feature dicts.
  3. Merges results, resolving conflicts by giving later extractors priority.
  4. Attaches the target variable (home_win).
  5. Runs dataset-level validators (null rate checks).

Leakage policy: enforced by individual extractors. The builder adds a
final leakage check per row and logs any violations.

Usage:
    builder = DatasetBuilder(db)
    df = builder.build(season=2025)
"""

from __future__ import annotations

import pandas as pd
from loguru import logger
from sqlalchemy.orm import Session

from config.settings import get_settings
from db.models.matches import Match
from features.extractors.bookmaker import BookmakerExtractor
from features.extractors.elo import EloExtractor
from features.extractors.form import FormExtractor
from features.extractors.h2h import H2HExtractor
from features.extractors.odds_movement import OddsMovementExtractor
from features.extractors.player_availability import PlayerAvailabilityExtractor
from features.extractors.rest import RestDaysExtractor
from features.extractors.travel import TravelExtractor
from features.extractors.venue import VenueExtractor
from features.extractors.venue_performance import VenuePerformanceExtractor
from features.extractors.weather import WeatherExtractor
from features.holdout import ODDS_ARTIFACT_COLUMNS, enforce_holdout
from features.validators import check_leakage, check_null_rates, check_ranges


class DatasetBuilder:
    """
    Builds a flat feature DataFrame from match and odds data.

    Each row = one match. Columns = pre-match features + target variable.
    """

    def __init__(
        self,
        db: Session,
        form_window: int = 10,
        include_weather: bool | None = None,
        include_unannounced_lineups: bool | None = None,
        include_odds_movement: bool | None = None,
    ) -> None:
        cfg = get_settings()
        self._db = db
        self._form_window = form_window
        # Both default off (config flags): look-ahead weather and unverifiable lineups.
        self._include_weather = cfg.feature_include_weather if include_weather is None else include_weather
        self._include_unannounced = (
            cfg.feature_include_unannounced_lineups
            if include_unannounced_lineups is None else include_unannounced_lineups
        )
        # Off by default: cross-source odds open/drift/overround encode the data era (config flag).
        self._include_odds_movement = (
            cfg.feature_include_odds_movement if include_odds_movement is None else include_odds_movement
        )

    def build(
        self,
        season: int | None = None,
        *,
        for_training: bool = False,
        final_eval: bool = False,
    ) -> pd.DataFrame:
        """
        Build the full feature dataset.

        Args:
            season: If provided, restrict to a single season. All historical
                    data is still used to initialise ELO and form state — only
                    the output rows are filtered to the requested season.
            for_training: True for training/tuning/backtest callers. The locked
                    holdout season is then refused (explicit request) or dropped
                    unless final_eval is set. Live serving builds leave this False.
            final_eval: Unlock the holdout season for a one-shot final evaluation.

        Returns:
            DataFrame with one row per match and all feature columns.
        """
        logger.info(f"DatasetBuilder: building features (season filter={season})")
        if for_training:  # fail before doing any work
            enforce_holdout(pd.DataFrame(), final_eval, requested_season=season)

        # Load ALL matches chronologically to ensure ELO/form state is correct
        all_matches = self._load_matches_sorted()
        if not all_matches:
            logger.warning("DatasetBuilder: no matches found — returning empty DataFrame.")
            return pd.DataFrame()

        # --- Run extractors (each does a single pass over all_matches) ---
        extractors = [
            EloExtractor(),
            FormExtractor(window=self._form_window),  # now emits L3/L5/L10 + momentum
            H2HExtractor(),
            RestDaysExtractor(),
            TravelExtractor(),                        # stateless; no DB needed
            VenueExtractor(),
            VenuePerformanceExtractor(),
            BookmakerExtractor(self._db),             # requires DB
            PlayerAvailabilityExtractor(self._db, include_unannounced=self._include_unannounced),
        ]
        if self._include_odds_movement:  # cross-source odds artifacts; off by default
            extractors.append(OddsMovementExtractor(self._db))
        if self._include_weather:  # observed kickoff weather = look-ahead; off by default
            extractors.append(WeatherExtractor(self._db))

        # Start with an empty feature store per match_id
        features: dict[int, dict] = {m.id: {} for m in all_matches}

        for extractor in extractors:
            logger.debug(f"DatasetBuilder: running {extractor.name}")
            extracted = extractor.extract(all_matches)
            for match_id, row in extracted.items():
                features[match_id].update(row)

        if not self._include_odds_movement:
            for row in features.values():
                for col in ODDS_ARTIFACT_COLUMNS:
                    row.pop(col, None)

        # --- Merge with match metadata and target ---
        rows: list[dict] = []
        leakage_count = 0
        range_violation_count = 0

        for match in all_matches:
            # Apply season filter to OUTPUT rows only
            if season is not None and match.season != season:
                continue

            feat = features.get(match.id, {})
            row = {
                "match_id": match.id,
                "season": match.season,
                "round_number": match.round_number,
                "home_team_id": match.home_team_id,
                "away_team_id": match.away_team_id,
                "match_time": match.match_time,
                "is_final": match.is_final,
                "home_win": _target(match),
                # Score columns: populated for settled matches, None for upcoming.
                # Used by PoissonModel score-mode training only — not model features.
                "home_score": match.home_score,
                "away_score": match.away_score,
                **feat,
            }

            # --- Per-row validation ---
            leakage_issues = check_leakage(row, match.match_time)
            if leakage_issues:
                leakage_count += 1
                for issue in leakage_issues:
                    logger.error(f"DatasetBuilder leakage match_id={match.id}: {issue}")

            range_issues = check_ranges(row)
            if range_issues:
                range_violation_count += 1
                for issue in range_issues:
                    logger.warning(f"DatasetBuilder range match_id={match.id}: {issue}")

            rows.append(row)

        if leakage_count:
            logger.error(
                f"DatasetBuilder: {leakage_count} leakage violations detected — "
                "review extractor logic immediately."
            )

        # --- Dataset-level null rate check ---
        null_issues = check_null_rates(rows)
        for issue in null_issues:
            logger.warning(f"DatasetBuilder null rate: {issue}")

        df = pd.DataFrame(rows)
        if for_training:
            df = enforce_holdout(df, final_eval)
        logger.info(
            f"DatasetBuilder: built {len(df)} rows × {len(df.columns)} columns "
            f"(season={season})."
        )
        return df

    def _load_matches_sorted(self) -> list[Match]:
        """
        Load all matches sorted chronologically.

        Matches without match_time are placed at the end (NULLS LAST).
        """
        return (
            self._db.query(Match)
            .order_by(
                Match.match_time.asc().nulls_last(),
                Match.season.asc(),
                Match.round_number.asc(),
            )
            .all()
        )


# ---------------------------------------------------------------------------
# Backward-compatibility shim
# ---------------------------------------------------------------------------

class FeatureBuilder(DatasetBuilder):
    """
    Alias for DatasetBuilder retained for backward compatibility with
    orchestration/jobs/build_features.py. New code should use DatasetBuilder.
    """
    pass


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _target(match: Match) -> int | None:
    """Return 1 if home team won, 0 if away team won, None otherwise."""
    if match.result == "home":
        return 1
    if match.result == "away":
        return 0
    return None  # draw or not yet played
