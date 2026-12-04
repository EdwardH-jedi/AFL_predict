"""
models/odds_free.py
--------------------
Odds-free variants of the feature models. The wrapper strips every bookmaker column (bm_*)
before delegating, so the model cannot learn the market and a comparison against the
bookmaker measures information the market does not already contain.
"""

from __future__ import annotations

import pandas as pd

from models.base_model import BaseModel
from models.logistic_baseline import LogisticBaseline
from models.xgboost_model import XGBoostModel


def _strip(X: pd.DataFrame | None) -> pd.DataFrame | None:
    return None if X is None else X.drop(columns=[c for c in X.columns if c.startswith("bm_")])


class OddsFree(BaseModel):
    def __init__(self, inner: BaseModel, name: str) -> None:
        self._inner = inner
        self.name = name
        self.version = inner.version

    def fit(self, X: pd.DataFrame, y: pd.Series, X_val=None, y_val=None) -> None:
        if X_val is not None:
            self._inner.fit(_strip(X), y, X_val=_strip(X_val), y_val=y_val)
        else:
            self._inner.fit(_strip(X), y)

    def predict_proba(self, X: pd.DataFrame) -> pd.DataFrame:
        return self._inner.predict_proba(_strip(X))

    def metadata(self) -> dict:
        return {**self._inner.metadata(), "name": self.name, "odds_free": True}


def logistic_noodds(**kw) -> OddsFree:
    return OddsFree(LogisticBaseline(**kw), "logistic_noodds")


def xgboost_noodds(**kw) -> OddsFree:
    return OddsFree(XGBoostModel(**kw), "xgboost_noodds")
