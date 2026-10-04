"""Compass Collections 360 — the Overview page and the app's entry point. APP-01 (owner: Divyansh).

`make app` (== `streamlit run app/Home.py`) must always start, even before any pipeline has run: this page
and every page under app/pages/ degrade to a "not built yet" notice instead of crashing when their backing
DuckDB tables don't exist.

What someone needs on arrival: what the system does, what is waiting for them, every part of the app with a
way into it (the parts their role cannot open are shown locked, with who can), how a recommendation is made,
and the safeguards that always hold. Figures come from app/overview_data.py, scoped to the person.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import html

import pandas as pd
import streamlit as st
import ui
from common import current_user, get_connection, load_roles, role_switcher

from app import overview_data as ov

role = role_switcher()
roles = load_roles()["roles"]
user = current_user()

as_of = ov.snapshot_date()
ui.page_header(
    "Home",
    ui.who_label(role, roles, user),
    purpose="The right next step for every collections case. Hardship is found first, every action comes with a "
            "plain-English reason, and a person approves it.",
    chips=[f"Data as of {as_of}"] if as_of else None,
)

con = get_connection()
if con is None:
    st.info(
        "The database isn't built yet. Run `make all` (or at least `make ingest`), then reload this page. "
        "Everything below still shows where each part of the app lives."
    )
try:
    tiles = ov.kpis(con, role, user)
    stats = ov.feature_stats(con, role, user)
    status = (
        con.execute(
            "SELECT table_schema, count(*) FROM information_schema.tables GROUP BY 1 ORDER BY 1"
        ).fetchall()
        if con is not None
        else []
    )
finally:
    if con is not None:
        con.close()

# --- the figures that matter to this person ---------------------------------------------------------------
for col, k in zip(st.columns(len(tiles)), tiles):
    col.metric(k["label"], k["value"], help=k["help"])

# --- every part of the app ----------------------------------------------------------------------------------
ui.section_heading(
    "What you can do here",
    "Every part of the app. Open the ones your role uses; a locked card shows who it is for.",
)
cards = [ui.page(k) for k in ("CaseQueue", "Customer360", "Reviews", "Ask", "Trust")]
rows = [cards[:3], cards[3:]]
for row in rows:
    cols = st.columns(3)
    for col, p in zip(cols, row):
        with col:
            ui.feature_card(
                p,
                is_allowed=ui.allowed(p.key, role, roles),
                stat=stats.get(p.key),
                who_can=ui.roles_with_access(p.key, roles),
            )
    if len(row) < 3:
        with cols[2]:
            with st.container(border=True):
                cfg = roles[role]
                st.markdown(f":material/badge: **Your role: {cfg['label']}**")
                decide = cfg.get("can_approve_up_to")
                st.markdown(
                    f'<p class="cc-card-purpose">{html.escape(cfg["description"])}</p><ul class="cc-card-list">'
                    f'<li>{ov.roles_table({role: cfg})[0]["Cases they see"]}</li>'
                    f'<li>Personal data: {"visible" if cfg.get("sees_direct_pii") else "masked"}</li>'
                    f'<li>{"Can decide actions, up to " + decide.replace("_", " ") if decide else "Reads only: cannot decide actions"}</li>'
                    "</ul>",
                    unsafe_allow_html=True,
                )
                st.caption("Change role in the sidebar to see the app as someone else.")

# --- how a recommendation is made ---------------------------------------------------------------------------
ui.section_heading("How a recommendation is made", "Four steps from messy source records to a decision a person owns.")
STEPS = [
    ("One customer",
     "Records from the CRM, cards, lending and core banking are matched into one golden ID. "
     "Pairs the matcher is unsure about go to a person.",
     [("Customer360", "See it in Customer 360"), ("Trust", "See the match report")]),
    ("Signals",
     "Payments, income, calls and agent notes become features. The hardship radar rates each case "
     "none, possible or clear, and keeps the evidence.",
     [("Reviews", "See hardship and contradictions"), ("Trust", "See the feature catalogue")]),
    ("Recommendation",
     "Policy rules run first: cease requests, insolvency, disputes, consent and contact caps. "
     "Models then rank the allowed actions and explain the choice.",
     [("CaseQueue", "See the recommendations"), ("Trust", "See the model cards")]),
    ("A person decides",
     "Approve, modify or override, always with a reason. Hardship goes to a programme or a specialist. "
     "Every decision is logged.",
     [("CaseQueue", "Decide a case"), ("Trust", "See how decisions are going")]),
]
for i, (col, (title, body, links)) in enumerate(zip(st.columns(4), STEPS), 1):
    with col:
        with st.container(border=True):
            st.markdown(
                f'<div><span class="cc-step-num">{i}</span><span class="cc-step-title">{title}</span></div>'
                f'<p class="cc-step-body">{body}</p>',
                unsafe_allow_html=True,
            )
            link = next(((k, label) for k, label in links if ui.allowed(k, role, roles)), None)
            if link:
                ui.nav_link(ui.page(link[0]).path, link[1], ":material/arrow_forward:")

# --- safeguards ---------------------------------------------------------------------------------------------
ui.section_heading("Safeguards that always hold", "Checked in code and by tests, not left to the person using the app.")
ui.chips([
    "Hardship goes to a programme or a specialist first",
    "No protected attribute in any model or feature",
    "Consent, permitted hours and the 7-day contact cap",
    "Personal data masked by role",
    "A person approves every action, with a reason",
    "Every decision logged",
    "A data build that breaks the contract is blocked",
])

with st.expander("Who sees what"):
    st.dataframe(pd.DataFrame(ov.roles_table(roles)), hide_index=True, use_container_width=True)
    st.caption("From config/roles.yaml. Agents and team leads only ever see cases in their own or their team's queue.")

if status:
    with st.expander("System status"):
        st.write("Tables built in the local database, by schema:")
        st.dataframe(pd.DataFrame(status, columns=["schema", "tables"]), hide_index=True)

ui.footer(
    "Synthetic data from the Maple Bank collections release: no real customers. Demo build with no login; "
    "choose a role in the sidebar. Team Richie Rich."
)
