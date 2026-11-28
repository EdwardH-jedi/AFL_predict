"""
evaluation/odds_coverage.py
----------------------------
Per-season bookmaker-odds coverage over settled matches (the denominator is every
settled match, so zero-coverage seasons show up as 0, not as missing).

CLI: python -m evaluation.odds_coverage [--first-season 2012]
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from config.settings import get_settings


def odds_coverage_by_season(df: pd.DataFrame, first_season: int = 2012) -> pd.DataFrame:
    """Columns: season, n_settled, n_with_odds, coverage (fraction; NaN when n_settled == 0)."""
    settled = df[df["home_win"].notna()]
    has_odds = settled["bm_home_implied_prob"].notna() if "bm_home_implied_prob" in settled else pd.Series(False, index=settled.index)
    g = pd.DataFrame({"season": settled["season"].astype(int), "odds": has_odds}).groupby("season")["odds"]
    out = pd.DataFrame({"n_settled": g.size(), "n_with_odds": g.sum().astype(int)})
    last = int(max(df["season"].max(), first_season))  # include unsettled-only seasons
    out = out.reindex(range(first_season, last + 1), fill_value=0).rename_axis("season").reset_index()
    out["coverage"] = (out["n_with_odds"] / out["n_settled"]).where(out["n_settled"] > 0)
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Bookmaker-odds coverage per season.")
    p.add_argument("--first-season", type=int, default=2012)
    args = p.parse_args()
    files = sorted((Path(get_settings().raw_snapshots_dir) / "features").glob("features*.parquet"),
                   key=lambda f: f.stat().st_mtime)
    if not files:
        raise SystemExit("odds_coverage: no features parquet found. Run build_features first.")
    print(odds_coverage_by_season(pd.read_parquet(files[-1]), args.first_season).to_string(index=False))


if __name__ == "__main__":
    main()
