"""Shared helpers for every Streamlit page — APP-01.

Every page imports `load_roles()` and `get_current_role()` so the role
switcher, page visibility and PII-masking rules all read from the same
config/roles.yaml instead of being re-implemented per page.
"""

from __future__ import annotations

import os
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st
import yaml
from dbutil import DatabaseBusy, connect_read_only
from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[1]
def _resolve(path: str) -> str:
    """Relative paths in .env mean "relative to the repo root", not to whatever
    directory the process happened to be started from."""
    p = Path(path)
    return str(p if p.is_absolute() else REPO_ROOT / p)


DUCKDB_PATH = _resolve(os.environ.get("DUCKDB_PATH", "data/compass.duckdb"))


def load_roles() -> dict:
    with open(REPO_ROOT / "config" / "roles.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_settings() -> dict:
    with open(REPO_ROOT / "config" / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def role_switcher() -> str:
    """Sidebar role selector, shared across every page. Returns the selected
    role key (e.g. "agent"); the choice is kept in st.session_state so it
    survives navigation between pages."""
    roles = load_roles()["roles"]
    labels = {key: cfg["label"] for key, cfg in roles.items()}

    if "role" not in st.session_state:
        st.session_state["role"] = os.environ.get("APP_DEFAULT_ROLE", "agent")

    with st.sidebar:
        st.markdown("### Role")
        selected_label = st.selectbox(
            "Viewing as",
            options=list(labels.values()),
            index=list(labels.keys()).index(st.session_state["role"])
            if st.session_state["role"] in labels
            else 0,
        )
        st.session_state["role"] = next(k for k, v in labels.items() if v == selected_label)
        st.caption(roles[st.session_state["role"]]["description"])
        _acting_as_picker(st.session_state["role"])

    return st.session_state["role"]


@st.cache_data(show_spinner=False)
def _load_agents() -> pd.DataFrame:
    """Roster of real agent ids from the released agents.csv (no auth in this
    demo, so the sidebar lets you act as any of them). Empty if the dataset
    isn't on this machine."""
    path = (
        REPO_ROOT
        / os.environ.get("MAPLE_DATA_DIR", "data/maple_data")
        / "maple_collections_release"
        / "data"
        / "agents.csv"
    )
    cols = ["agent_id", "team_id", "role", "vulnerable_customer_certified"]
    if not path.exists():
        return pd.DataFrame(columns=cols)
    df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
    return df[df["status"] == "active"][cols].reset_index(drop=True)


# agents.csv role -> approval ceiling (hardship_programs.approver_level values)
_APPROVER_LEVEL = {
    "agent": "agent",
    "senior_agent": "agent",
    "hardship_specialist": "hardship_specialist",
    "team_lead": "team_lead",
}
# which agents.csv roles each app persona can act as
_PERSONA_ROSTER = {
    "agent": ["agent", "senior_agent", "hardship_specialist"],
    "team_lead": ["team_lead"],
}


def _acting_as_picker(role: str) -> None:
    """Agents and team leads only see their own cases / their team's cases
    (APP-08), so they need an identity to be scoped to."""
    if role not in _PERSONA_ROSTER:
        return
    agents = _load_agents()
    roster = agents[agents["role"].isin(_PERSONA_ROSTER[role])]
    if roster.empty:
        st.warning("No agent roster found (dataset not on this machine) — row scoping will show nothing.")
        st.session_state.pop("acting_as", None)
        return
    labels = {
        r.agent_id: f"{r.agent_id} · {r.team_id} · {r.role}" for r in roster.itertuples(index=False)
    }
    ids = list(labels)
    # Streamlit forgets a widget's own state when you move to another page, so the choice is kept in a
    # plain session key and used as the starting point. Without this, "Acting as" fell back to the first
    # person on the roster after every page change and a customer opened from the queue showed as "not yours".
    remembered = st.session_state.get("acting_as")
    chosen = st.selectbox(
        "Acting as", options=ids, index=ids.index(remembered) if remembered in ids else 0,
        format_func=labels.get, key=f"acting_as_{role}",
    )
    st.session_state["acting_as"] = chosen
    st.caption(
        "Demo only: there is no login, so you choose who you act as. A real deployment would take this "
        "from the bank's sign-on, and the audit log would record that identity."
    )


def current_user() -> dict:
    """{'role', 'agent_id', 'team_id', 'approver_level', 'vulnerable_certified'} for
    the signed-in persona; ids are None for roles with portfolio scope."""
    role = st.session_state.get("role", "agent")
    user = {"role": role, "agent_id": None, "team_id": None, "approver_level": None, "vulnerable_certified": False}
    acting_as = st.session_state.get("acting_as")
    if role in _PERSONA_ROSTER and acting_as:
        row = _load_agents().query("agent_id == @acting_as")
        if not row.empty:
            r = row.iloc[0]
            user.update(
                agent_id=r["agent_id"],
                team_id=r["team_id"],
                approver_level=_APPROVER_LEVEL.get(r["role"]),
                vulnerable_certified=str(r["vulnerable_customer_certified"]).lower() == "true",
            )
    return user


def require_page_access(role: str, page_name: str) -> None:
    """Stop rendering the page with a clear message if `role` isn't allowed
    to see `page_name` (per config/roles.yaml `app_pages`)."""
    roles = load_roles()["roles"]
    allowed = roles.get(role, {}).get("app_pages", [])
    if page_name not in allowed:
        st.warning(
            f"The **{roles[role]['label']}** role doesn't have access to this page. "
            f"Pages available: {', '.join(allowed)}."
        )
        st.stop()


def get_connection() -> duckdb.DuckDBPyConnection | None:
    """Read-only connection to the shared DuckDB file, or None if it hasn't
    been built yet (`make all` not run). Pages should handle None gracefully
    and show a "run the pipeline" notice instead of crashing.

    While another process is writing to the file (a scoring or feature job) this waits several
    seconds, then tells the person what is happening and stops the page cleanly."""
    if not Path(DUCKDB_PATH).exists():
        return None
    try:
        return connect_read_only(DUCKDB_PATH, attempts=12)
    except DatabaseBusy as e:
        st.warning(str(e))
        st.stop()


def table_exists(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables "
        "WHERE table_schema = ? AND table_name = ?",
        [schema, table],
    ).fetchone()
    return bool(row and row[0])


def not_ready_notice(what: str, needs: str) -> None:
    """Standard placeholder for a page whose backing table/pipeline isn't
    built yet. Keeps every page runnable from hour one (`make app` must
    always start), per the repo's walking-skeleton approach.

    `needs` should read naturally after "This page will populate once ", e.g.
    "L1-06 gold.identity_links has been published" — don't append anything
    else to it (callers already supply a full clause)."""
    st.info(f"**{what} isn't ready yet.** This page will populate once {needs}.")
