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


def drop_gated_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Drop weather_* columns when the weather flag is off (a stale parquet may still carry them)."""
    if get_settings().feature_include_weather:
        return df
    gated = [c for c in df.columns if c.startswith("weather_")]
    if gated:
        logger.info(f"feature policy: dropped {len(gated)} gated weather columns from loaded frame.")
    return df.drop(columns=gated)


def training_frame(
    df: pd.DataFrame, final_eval: bool = False, requested_season: int | None = None
) -> pd.DataFrame:
    """Single entry point for training/tuning/backtest loaders: holdout guard + gated columns."""
    return drop_gated_columns(enforce_holdout(df, final_eval, requested_season))
