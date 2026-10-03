"""Compass Collections 360 — Streamlit entry point. APP-01.

`make app` (== `streamlit run app/Home.py`) must always start, even before
any pipeline has run — this page and every page under app/pages/ degrade to
a "not built yet" notice instead of crashing when their backing DuckDB
tables don't exist.
"""

import streamlit as st
from common import get_connection, load_roles, role_switcher

st.set_page_config(page_title="Compass Collections 360", page_icon="🧭", layout="wide")

role = role_switcher()
roles = load_roles()["roles"]

st.title("🧭 Compass Collections 360")
st.caption("Hardship-aware next best action for collections agents — Team Richie Rich")

st.markdown(f"**Viewing as:** {roles[role]['label']} — {roles[role]['description']}")

con = get_connection()
if con is None:
    st.warning(
        "No `data/compass.duckdb` found yet. Run `make all` (or at least `make ingest`) "
        "to build it, then reload this page."
    )
else:
    tables = con.execute(
        "SELECT table_schema, count(*) AS n FROM information_schema.tables "
        "GROUP BY table_schema ORDER BY table_schema"
    ).fetchall()
    con.close()
    st.markdown("### What's built so far")
    for schema, n in tables:
        st.write(f"- `{schema}` — {n} table(s)")

st.markdown("### Pages available to this role")
for page in roles[role]["app_pages"]:
    st.write(f"- {page}")

st.divider()
st.caption(
    "Golden thread: messy source rows → one golden_id with match confidence → "
    "plain-English question answered with SQL shown → features (structured + text) → "
    "NBA with plain-English reasons and hardship flag → agent approves / modifies / "
    "overrides → logged."
)
