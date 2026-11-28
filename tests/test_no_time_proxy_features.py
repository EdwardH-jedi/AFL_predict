"""Item 3: no feature may be a calendar-time proxy (e.g. an all-history cumulative count)."""

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from db.models.matches import Match
from db.models.teams import Team
from features.feature_builder import DatasetBuilder

_NOT_FEATURES = {"match_id", "season", "round_number", "home_team_id", "away_team_id", "home_score", "away_score"}


def test_no_numeric_feature_trends_with_match_time(db_session):
    rng = np.random.default_rng(1)
    n_teams = 8
    db_session.add_all([Team(id=i + 1, name=f"T{i}", short_name=f"T{i}") for i in range(n_teams)])
    mid = 0
    for season in range(2012, 2024):
        for rnd in range(22):
            order = rng.permutation(n_teams)
            for k in range(0, n_teams, 2):
                mid += 1
                hs, as_ = int(rng.normal(90, 12)), int(rng.normal(85, 12))
                db_session.add(Match(
                    id=mid, season=season, round_number=rnd + 1, home_team_id=int(order[k]) + 1,
                    away_team_id=int(order[k + 1]) + 1, match_time=datetime(season, 3, 20) + timedelta(days=7 * rnd, hours=k),
                    home_score=hs, away_score=as_, result="home" if hs > as_ else "away", is_final=False,
                    external_id=str(mid),
                ))
    db_session.commit()
    df = DatasetBuilder(db_session).build()
    t = pd.to_datetime(df["match_time"]).astype("int64")
    num = df.select_dtypes("number").drop(columns=list(_NOT_FEATURES & set(df.columns)))
    rho = num.loc[:, num.nunique() > 1].apply(lambda c: abs(c.corr(t, method="spearman")))
    assert rho.max() < 0.3, rho.sort_values(ascending=False).head(3).to_dict()
