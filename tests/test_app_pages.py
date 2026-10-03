"""Regression tests that run the real Streamlit pages headlessly (streamlit.testing.AppTest).

They need the released dataset's agents.csv for the identity picker, so they skip on a clone without it.
"""
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
AGENTS = REPO_ROOT / "data" / "maple_data" / "maple_collections_release" / "data" / "agents.csv"

pytestmark = pytest.mark.skipif(not AGENTS.exists(), reason="dataset (agents.csv) not on this machine")


@pytest.fixture(autouse=True)
def _paths(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(REPO_ROOT / "app"))
    monkeypatch.syspath_prepend(str(REPO_ROOT))
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "none.duckdb"))  # no database: pages show "not ready"


def _roster(role):
    import pandas as pd

    a = pd.read_csv(AGENTS, dtype=str, keep_default_na=False)
    a = a[(a["status"] == "active") & a["role"].isin({"agent": ["agent", "senior_agent", "hardship_specialist"], "team_lead": ["team_lead"]}[role])]
    return a["agent_id"].tolist()


def test_who_you_are_acting_as_survives_changing_page():
    """Regression: 'Acting as' used to fall back to the first agent on the roster after every page change.

    A real browser drops a widget's own state when you leave its page and keeps only plain session keys, so
    each page here starts as a fresh session carrying over just those keys (AppTest's own page switching keeps
    widget state, which hides the bug)."""
    from streamlit.testing.v1 import AppTest

    pick = _roster("agent")[7]
    assert pick != _roster("agent")[0]
    carried = {"role": "agent", "acting_as": pick}
    for page in ("pages/3_Case_Queue.py", "pages/2_Customer360.py", "pages/1_Ask.py", "pages/3_Case_Queue.py"):
        at = AppTest.from_file(str(REPO_ROOT / "app" / page), default_timeout=60)
        for key, value in carried.items():
            at.session_state[key] = value
        at.run()
        assert not at.exception, (page, [str(e.value)[:120] for e in at.exception])
        assert at.session_state["acting_as"] == pick, f"identity lost on {page}"
        carried = {"role": at.session_state["role"], "acting_as": at.session_state["acting_as"]}


def test_changing_persona_picks_a_valid_identity_for_the_new_role():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(REPO_ROOT / "app" / "Home.py"), default_timeout=60)
    at.session_state["role"] = "agent"
    at.session_state["acting_as_agent"] = _roster("agent")[3]
    at.run()
    at.session_state["role"] = "team_lead"
    at.run()
    assert at.session_state["acting_as"] in _roster("team_lead")


def test_every_page_renders_for_every_role_without_a_database():
    from streamlit.testing.v1 import AppTest
    import yaml

    roles = yaml.safe_load((REPO_ROOT / "config" / "roles.yaml").read_text(encoding="utf-8"))["roles"]
    for role in roles:
        at = AppTest.from_file(str(REPO_ROOT / "app" / "Home.py"), default_timeout=60)
        at.session_state["role"] = role
        at.run()
        for page in ("pages/1_Ask.py", "pages/2_Customer360.py", "pages/3_Case_Queue.py", "pages/4_Reviews.py", "pages/5_Trust.py"):
            at.switch_page(page)
            at.run()
            assert not at.exception, (role, page, [str(e.value)[:120] for e in at.exception])
