"""Checks of app/decisions.py against the real data, for laptops that have it.

Both skip when the data is not there (a fresh clone has neither the dataset nor Aman's imported tables).
They exist because two assumptions in the decision rules were wrong until real data was tried: the call time
bands (a guessed '9-12' instead of the real '08-12') and a blanket 'hardship needs a specialist' rule that left
52% of the real cases undecidable by regular agents.
"""
from pathlib import Path

import duckdb
import pandas as pd
import pytest

from app import decisions as dec

REPO_ROOT = Path(__file__).resolve().parents[1]
CAPACITY = REPO_ROOT / "data" / "maple_data" / "maple_collections_release" / "data" / "channel_capacity.csv"
DB = REPO_ROOT / "data" / "compass.duckdb"


@pytest.mark.skipif(not CAPACITY.exists(), reason="dataset not on this machine")
def test_call_time_bands_are_the_real_ones():
    cap = pd.read_csv(CAPACITY, dtype=str, keep_default_na=False)
    real = set(cap.loc[cap["channel"] == "call", "time_band"])
    assert set(dec.DEFAULT_SLOTS) == real


def _real_recommendations(n=200):
    if not DB.exists():
        return None
    try:
        con = duckdb.connect(str(DB), read_only=True)
    except duckdb.IOException:
        return None  # another process has the database open
    try:
        has = con.execute("select count(*) from information_schema.tables "
                          "where table_schema = 'gold' and table_name = 'nba_recommendations'").fetchone()[0]
        return con.execute(f"select * from gold.nba_recommendations order by hash(recommendation_id) limit {n}").df() if has else None
    finally:
        con.close()


def test_the_owning_team_lead_can_approve_every_real_recommendation():
    recs = _real_recommendations()
    if recs is None or recs.empty:
        pytest.skip("no gold.nba_recommendations in data/compass.duckdb (import Aman's export)")
    problems = []
    for rec in recs.to_dict("records"):
        user = {"agent_id": "TL-X", "team_id": rec["assigned_team"], "approver_level": "team_lead", "vulnerable_certified": True}
        try:
            dec.resolve(user, "team_lead", rec, "approve", "reviewed and approved as recommended")
        except dec.DecisionError as e:
            problems.append((rec["recommendation_id"], e.problems))
    assert not problems, problems[:3]


def test_hardship_alone_never_locks_a_regular_agent_out():
    """The rule that was wrong: 42% of real cases are hardship, so a blanket specialist requirement left over half of
    them undecidable by agents. A hardship case the scorer tagged agent-level, with no routing and no conflict,
    must be approvable by the agent it is assigned to."""
    if not DB.exists():
        pytest.skip("no data/compass.duckdb (import Aman's export)")
    try:
        con = duckdb.connect(str(DB), read_only=True)
    except duckdb.IOException:
        pytest.skip("another process has the database open")
    try:
        has = con.execute("select count(*) from information_schema.tables "
                          "where table_schema = 'gold' and table_name = 'nba_recommendations'").fetchone()[0]
        if not has:
            pytest.skip("no gold.nba_recommendations (import Aman's export)")
        recs = con.execute(
            "select * from gold.nba_recommendations where hardship_level in ('possible', 'clear') "
            "and approver_level = 'agent' and route_to is null and not coalesce(signal_conflict, false) "
            "and early_exit is null and assigned_agent_id is not null order by hash(recommendation_id) limit 150").df()
    finally:
        con.close()
    assert len(recs) > 50, "expected plenty of agent-level hardship cases in the real data"
    blocked = []
    for rec in recs.to_dict("records"):
        user = {"agent_id": rec["assigned_agent_id"], "team_id": rec["assigned_team"], "approver_level": "agent",
                "vulnerable_certified": True}
        try:
            dec.resolve(user, "agent", rec, "approve", "reviewed and approved as recommended")
        except dec.DecisionError as e:
            blocked.append((rec["recommendation_id"], rec["action"], e.problems))
    assert not blocked, blocked[:3]
