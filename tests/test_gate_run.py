"""Gate orchestration: fails closed without data; produces PASS/FAIL checks and a results table."""

from types import SimpleNamespace

import numpy as np
import pandas as pd

from evaluation import gate
from tests.test_ensemble_wf import FACTORIES, _frame, _Logit

GATE_FACTORIES = {**FACTORIES, "elo_baseline": lambda: _Logit("elo_baseline", "x2")}


def test_gate_exits_2_and_writes_nothing_when_there_is_no_data(tmp_path, monkeypatch):
    monkeypatch.setattr(gate, "get_settings", lambda: SimpleNamespace(raw_snapshots_dir=str(tmp_path)))
    out = tmp_path / "gate.md"
    assert gate.main(["--out", str(out)]) == 2
    assert not out.exists()


def test_run_gate_reports_every_check_and_renders_results_table(db_session):
    df = _frame()
    df["bm_home_odds"] = np.where(df["bm_home_implied_prob"].notna(), 1 / df["bm_home_implied_prob"], np.nan)
    checks, art = gate.run_gate(df, db_session, factories=GATE_FACTORIES)
    names = {c.name for c in checks}
    assert {"gated_columns_absent", "holdout_locked", "odds_pre_match", "lineups_announced",
            "adversarial_validation", "ensemble_vs_elo", "ensemble_vs_bookmaker"} <= names
    report = gate.render_report(checks, art, df, "synthetic", final_eval=False)
    assert "**PASS**" in report or "**FAIL**" in report
    assert "## Per model, per season" in report and "| ensemble |" in report
    # odds in this frame are not in the DB -> the audit must refuse to call them verified
    assert not {c.name: c for c in checks}["odds_pre_match"].ok


def test_insufficient_eligible_matches_cannot_pass():
    comp = {"n": gate.MIN_ELIGIBLE - 1, "brier_diff": -0.1, "brier_lo": -0.2, "brier_hi": -0.05,
            "logloss_diff": -0.1, "logloss_lo": -0.2, "logloss_hi": -0.05}
    assert not gate._comparison_check("x", comp).ok
    assert gate._comparison_check("x", {**comp, "n": gate.MIN_ELIGIBLE}).ok
    assert not gate._comparison_check("x", {**comp, "brier_hi": 0.001}).ok  # CI straddles zero


def test_missing_baseline_fails_closed_instead_of_crashing(db_session):
    checks, _ = gate.run_gate(_frame(), db_session, factories=FACTORIES)  # no elo_baseline component
    elo = {c.name: c for c in checks}["ensemble_vs_elo"]
    assert not elo.ok and "not part of" in elo.detail


def test_per_era_comparison_is_reported_but_does_not_decide_the_verdict(db_session):
    from db.models.odds_snapshots import OddsSnapshot

    df = _frame()
    for mid, season in zip(df["match_id"], df["season"], strict=True):
        db_session.add(OddsSnapshot(
            match_id=int(mid), bookmaker="aussportsbetting", home_odds=2.0, away_odds=2.0,
            home_implied_prob=0.5, away_implied_prob=0.5, overround=1.0,
            snapshot_time=pd.Timestamp(f"{season}-03-01"), snapshot_type="closing",
            provenance=f"x:book={'pinnacle' if season < 2022 else 'bet365'}"))
    db_session.commit()
    checks, art = gate.run_gate(df, db_session, factories=GATE_FACTORIES)
    era = {c.name: c for c in checks if "[" in c.name}
    assert {"ensemble_vs_bookmaker[pinnacle]", "ensemble_vs_bookmaker[bet365]"} <= set(era)
    assert all(c.informational for c in era.values())
    assert {e["era"] for e in art["era_comparisons"]} == {"pinnacle", "bet365"}
    assert "per source-book era" in gate.render_report(checks, art, df, "synthetic", final_eval=False)
