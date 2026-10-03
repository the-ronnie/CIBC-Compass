"""Shared helpers for every Streamlit page — APP-01.

Every page imports `load_roles()` and `get_current_role()` so the role
switcher, page visibility and PII-masking rules all read from the same
config/roles.yaml instead of being re-implemented per page.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import duckdb
import streamlit as st
import yaml
from dotenv import load_dotenv

load_dotenv()

REPO_ROOT = Path(__file__).resolve().parents[1]
DUCKDB_PATH = os.environ.get("DUCKDB_PATH", "data/compass.duckdb")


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

    return st.session_state["role"]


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
    and show a "run the pipeline" notice instead of crashing."""
    if not Path(DUCKDB_PATH).exists():
        return None
    return duckdb.connect(DUCKDB_PATH, read_only=True)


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
