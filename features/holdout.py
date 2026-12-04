"""
features/holdout.py
--------------------
Locked-holdout guard. The holdout season (settings.holdout_season, default 2026)
may only reach training/tuning/backtest code when the operator passes --final-eval.
"""

from __future__ import annotations

import argparse

import pandas as pd
from loguru import logger

from config.settings import get_settings

HOLDOUT_SEASON: int = get_settings().holdout_season


class HoldoutViolation(RuntimeError):
    """Training/tuning code asked for the locked holdout season without --final-eval."""


def add_final_eval_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--final-eval", action="store_true", dest="final_eval",
        help=f"Unlock the {HOLDOUT_SEASON} holdout season. One-shot final evaluation only.",
    )


def enforce_holdout(
    df: pd.DataFrame, final_eval: bool = False, requested_season: int | None = None
) -> pd.DataFrame:
    """
    Raise if the holdout season is explicitly requested without final_eval; otherwise
    drop holdout rows (a feature parquet built for live serving contains them).
    """
    if final_eval:
        return df
    if requested_season == HOLDOUT_SEASON:
        raise HoldoutViolation(
            f"Season {HOLDOUT_SEASON} is a locked holdout; pass --final-eval to use it."
        )
    if "season" not in df.columns:
        return df
    keep = df["season"] != HOLDOUT_SEASON
    if not keep.all():
        logger.info(f"holdout: dropped {int((~keep).sum())} rows of locked season {HOLDOUT_SEASON}.")
    return df[keep].copy()


# Columns built from odds snapshots of different sources/books. See
# settings.feature_include_odds_movement for why they are gated.
ODDS_ARTIFACT_COLUMNS: tuple[str, ...] = (
    "bm_home_odds_open",
    "bm_away_odds_open",
    "bm_home_odds_drift",
    "bm_away_odds_drift",
    "bm_line_move",
    "bm_overround",
)


# Absolute levels that move with the era (league scoring, rating spread). Models use the
# relative versions (elo_diff, *_avg_margin_l10); the levels stay in the built frame for display
# and persistence but are dropped from training/tuning/backtest/gate frames.
ERA_LEVEL_COLUMNS: tuple[str, ...] = (
    "home_elo_pre",
    "away_elo_pre",
    "home_avg_pts_for_l10",
    "away_avg_pts_for_l10",
    "home_avg_pts_against_l10",
    "away_avg_pts_against_l10",
)


def gated_columns(
    columns,
    *,
    include_weather: bool | None = None,
    include_odds_movement: bool | None = None,
) -> list[str]:
    """Return the columns the feature policy keeps out of training/tuning/backtest/gate frames."""
    cfg = get_settings()
    if include_weather is None:
        include_weather = cfg.feature_include_weather
    if include_odds_movement is None:
        include_odds_movement = cfg.feature_include_odds_movement
    gated: list[str] = []
    for col in columns:
        if not include_weather and col.startswith("weather_"):
            gated.append(col)
        elif not include_odds_movement and col in ODDS_ARTIFACT_COLUMNS:
            gated.append(col)
    return gated


def drop_gated_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Drop gated columns (weather, cross-source odds artifacts); a stale parquet may still carry them."""
    gated = gated_columns(df.columns)
    if gated:
        logger.info(f"feature policy: dropped {len(gated)} gated columns from loaded frame: {gated}")
    return df.drop(columns=gated)


def drop_burn_in(df: pd.DataFrame) -> pd.DataFrame:
    """Drop warm-up seasons: their history-based features are still filling in."""
    last = get_settings().feature_burn_in_last_season
    if "season" not in df.columns:
        return df
    keep = df["season"] > last
    if not keep.all():
        logger.info(f"burn-in: dropped {int((~keep).sum())} rows of warm-up seasons <= {last}.")
    return df[keep].copy()


def drop_era_level_columns(df: pd.DataFrame) -> pd.DataFrame:
    present = [c for c in ERA_LEVEL_COLUMNS if c in df.columns]
    return df.drop(columns=present) if present else df


def training_frame(
    df: pd.DataFrame, final_eval: bool = False, requested_season: int | None = None
) -> pd.DataFrame:
    """Single entry point for training/tuning/backtest loaders: holdout guard, warm-up seasons,
    gated columns and era-level columns."""
    df = enforce_holdout(df, final_eval, requested_season)
    return drop_era_level_columns(drop_gated_columns(drop_burn_in(df)))
