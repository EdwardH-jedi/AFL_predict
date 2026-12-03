"""Export AFL Predict data for the stadium dashboard page.

Usage:
  python3 build_data.py <afl_predict.db> <wf_predictions.parquet> <gate_results.md> <out.json> [optuna_trials]

Inputs (all read-only copies of the user's files):
  - afl_predict.db          matches, AusSportsBetting closing odds, live predictions, paper bets, runs
  - wf_predictions.parquet  per-match walk-forward predictions from reproduce_walkforward.py
                            (the repo's own evaluation.gate.run_gate, holdout 2026 locked)
  - gate_results.md         the gate report Edward ran on his PC (authoritative PASS/FAIL)
Regenerate after the feature rewrite: rerun reproduce_walkforward.py on the new parquet, then this.
"""
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

db_path, wf_path, gate_path, out_path = sys.argv[1:5]
TRIALS = int(sys.argv[5]) if len(sys.argv) > 5 else 100  # Optuna trials used by reproduce_walkforward.py
SYD = ZoneInfo("Australia/Sydney")
HOLDOUT = 2026
con = sqlite3.connect(db_path)
q = lambda s: pd.read_sql_query(s, con)  # noqa: E731

teams = q("select id, name from teams")
tname = dict(zip(teams.id, teams.name))
m = q("""select id, season, round_number, round_label, home_team_id, away_team_id, match_time, venue,
         home_score, away_score, result from matches order by match_time""")

# Bookmaker = AusSportsBetting closing price only (the gate's market baseline); de-vigged implied prob.
odds = q("""select match_id, home_implied_prob p, provenance from odds_snapshots
            where bookmaker='aussportsbetting' and home_implied_prob is not null""")
odds["book"] = odds.provenance.str.extract(r"book=(\w+)")[0]
odds = odds.drop_duplicates("match_id", keep="last").set_index("match_id")

wf = pd.read_parquet(wf_path)
wide = wf.pivot_table(index="match_id", columns="model", values="p", aggfunc="first")
MODELS = [c for c in ["ensemble", "elo_baseline", "xgboost_noodds", "logistic_noodds", "poisson"] if c in wide.columns]

# Live 2026: latest prediction stored BEFORE kickoff, per model; logistic 0.5/0.5 rows are placeholders.
live = q("""select p.match_id, mr.model_name model, p.home_win_prob p, p.created_at, m.match_time
            from predictions p join model_runs mr on mr.id = p.model_run_id join matches m on m.id = p.match_id
            where m.season = 2026 and p.created_at < m.match_time""")
live = live[~((live.model == "logistic_baseline") & (live.p == 0.5))]
live = live.sort_values("created_at").drop_duplicates(["match_id", "model"], keep="last")
live_w = live.pivot(index="match_id", columns="model", values="p")


def r3(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else round(float(x), 3)


def local(ts):
    dt = datetime.fromisoformat(str(ts)).replace(tzinfo=timezone.utc).astimezone(SYD)
    return dt.strftime("%Y-%m-%d %H:%M")


rows = []
for r in m.itertuples():
    res = None
    if r.home_score is not None and not pd.isna(r.home_score):
        res = "H" if r.home_score > r.away_score else "A" if r.home_score < r.away_score else "D"
    o = odds.loc[r.id] if r.id in odds.index else None
    rec = {
        "id": int(r.id), "s": int(r.season), "rn": int(r.round_number) if r.round_number is not None else None,
        "rl": r.round_label, "t": local(r.match_time) if r.match_time else None, "v": r.venue,
        "h": tname.get(r.home_team_id), "a": tname.get(r.away_team_id),
        "hs": None if res is None else int(r.home_score), "as": None if res is None else int(r.away_score),
        "res": res, "bm": None if o is None else r3(o.p), "book": None if o is None else o.book,
    }
    if r.season < HOLDOUT and r.id in wide.index:
        rec["wf"] = {k: r3(wide.at[r.id, k]) for k in MODELS}
    if r.season == HOLDOUT and r.id in live_w.index:
        rec["live"] = {k: r3(live_w.at[r.id, k]) for k in live_w.columns if not pd.isna(live_w.at[r.id, k])}
    rows.append(rec)

# Season metrics: from walk-forward predictions; bookmaker scored on its own eligible set,
# models on all matches they forecast and on the market-eligible subset (fair vs bookmaker).
wf = wf.merge(odds[["p"]].rename(columns={"p": "bm"}), left_on="match_id", right_index=True, how="left")
draw_ids = set(m.loc[m.home_score == m.away_score, "id"])


def score(df, pcol):
    d = df.dropna(subset=[pcol])
    if d.empty:
        return None
    y, p = d.y.to_numpy(float), d[pcol].to_numpy(float).clip(1e-7, 1 - 1e-7)
    pick = d[~d.match_id.isin(draw_ids) & (d[pcol] != 0.5)]
    hits = int(((pick[pcol] > 0.5) == (pick.y == 1)).sum())
    return {"n": int(len(d)), "nh": int(len(pick)), "hit": hits,
            "brier": round(float(np.mean((p - y) ** 2)), 4),
            "ll": round(float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))), 4)}


season_stats = []
for s, g in wf.groupby("season"):
    one = g.drop_duplicates("match_id")[["match_id", "y", "bm", "market_eligible"]]
    entry = {"s": int(s), "bookmaker": score(one, "bm")}
    for mod in MODELS:
        gm = g[g.model == mod]
        entry[mod] = score(gm, "p")
        entry[mod + "_elig"] = score(gm[gm.market_eligible], "p")
    season_stats.append(entry)

# Pooled on market-eligible matches where ensemble, Elo and bookmaker all exist (identical set).
elig = wide.join(odds[["p"]].rename(columns={"p": "bm"}), how="inner")
elig = elig.dropna(subset=["ensemble", "elo_baseline", "bm"])
yv = wf.drop_duplicates("match_id").set_index("match_id").y
elig = elig.join(yv)
pooled = {}
for k, col in [("ensemble", "ensemble"), ("elo_baseline", "elo_baseline"), ("bookmaker", "bm")]:
    pooled[k] = score(elig.reset_index().rename(columns={"index": "match_id"}), col)


def reliability(col, bins=10):
    d = elig[[col, "y"]].dropna()
    edges = np.linspace(0, 1, bins + 1)
    idx = np.clip(np.digitize(d[col], edges) - 1, 0, bins - 1)
    out = []
    for b in range(bins):
        sel = d[idx == b]
        if len(sel) >= 5:
            out.append({"p": round(float(sel[col].mean()), 3), "o": round(float(sel.y.mean()), 3), "n": int(len(sel))})
    return out


calib = {k: reliability(c) for k, c in [("ensemble", "ensemble"), ("elo_baseline", "elo_baseline"), ("bookmaker", "bm")]}

# Gate report (Edward's PC run): checks table + per-season table.
gtxt = open(gate_path, encoding="utf-8").read()
checks = []
for line in gtxt.splitlines():
    mm = re.match(r"\| ([a-z_\[\]0-9]+)( \(info\))? \| \*\*(PASS|FAIL)\*\* \| (.*) \|$", line)
    if mm:
        checks.append({"name": mm.group(1), "info": bool(mm.group(2)), "ok": mm.group(3) == "PASS", "detail": mm.group(4)})
cis = []
for c in checks:
    mm = re.search(r"n=(\d+).*dBrier ([+-][\d.]+) \[([+-][\d.]+), ([+-][\d.]+)\]", c["detail"])
    if mm:
        cis.append({"name": c["name"], "n": int(mm.group(1)), "d": float(mm.group(2)), "lo": float(mm.group(3)), "hi": float(mm.group(4))})
gen = re.search(r"Generated: (\S+)", gtxt)

# Data health & system.
cov = q("""select m.season s, count(*) matches, sum(m.home_score is not null) results,
  (select count(distinct w.match_id) from weather_snapshots w join matches x on x.id=w.match_id where x.season=m.season) weather,
  (select count(distinct o.match_id) from odds_snapshots o join matches x on x.id=o.match_id
     where x.season=m.season and o.bookmaker='aussportsbetting') odds,
  (select count(distinct p.match_id) from player_stats p join matches x on x.id=p.match_id where x.season=m.season) players
  from matches m group by m.season order by m.season""").to_dict("records")
counts = {t: int(con.execute(f'select count(*) from "{t}"').fetchone()[0]) for t in
          ["matches", "odds_snapshots", "weather_snapshots", "player_stats", "predictions", "recommendations", "bet_outcomes", "model_runs"]}
jobs = q("""select job_name, status, max(started_at) last from pipeline_runs group by job_name order by last desc""").to_dict("records")
runs = q("""select model_name, brier_score, log_loss, accuracy, train_from_season, train_to_season, completed_at
            from model_runs where status='completed' and id in (select max(id) from model_runs where status='completed' group by model_name)""").to_dict("records")
bets = q("""select b.match_id, b.bet_side, b.recommended_odds, b.won, b.profit_loss_units, b.settled_at
            from bet_outcomes b order by b.settled_at""").to_dict("records")

out = {
    "generated": datetime.now(SYD).strftime("%Y-%m-%d %H:%M"),
    "gate_generated": gen.group(1) if gen else None,
    "models": MODELS, "matches": rows, "seasons": season_stats, "pooled": pooled, "calib": calib,
    "checks": checks, "cis": cis, "coverage": cov, "counts": counts, "jobs": jobs, "runs": runs, "bets": bets,
    "live_models": sorted(live_w.columns.tolist()),
    "trials": TRIALS,
}
json.dump(out, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"), default=str)
print("wrote", out_path, "matches", len(rows), "pooled", pooled)
