"""Case queue page — APP-02 (case v0) + APP-04 (full queue), owner: Divyansh.

Today's NBA queue sorted by value; Approve / modify / override with a
mandatory reason, writing to ops.decision_log; approver-level enforcement
from config/roles.yaml `approver_levels` / hardship_programs.approver_level.
v0 can build against gold.nba_recommendations as soon as L4-02 lands; this
page targets that table directly so it needs no change when L4-06 replaces
the v0 scores with the full model.

APP-08: rows are scoped to the signed-in agent / team and columns are
masked per role by app/masking.protect() BEFORE anything is displayed. The
row limit is applied after scoping, never before — otherwise an agent would
only ever see whichever of the portfolio's top-N cases happen to be theirs.
"""

import streamlit as st
from common import (
    current_user,
    get_connection,
    load_roles,
    not_ready_notice,
    require_page_access,
    role_switcher,
    table_exists,
)
from masking import protect

MAX_ROWS_SHOWN = 200

role = role_switcher()
require_page_access(role, "CaseQueue")
user = current_user()

st.title("📋 Case queue")

con = get_connection()
ready = con is not None and table_exists(con, "gold", "nba_recommendations")

if not ready:
    if con:
        con.close()
    not_ready_notice("The case queue", "L4-02 gold.nba_recommendations (v0) exists")
else:
    nba_cols = {r[0] for r in con.execute("DESCRIBE gold.nba_recommendations").fetchall()}
    extra = ""
    if table_exists(con, "gold", "collections_cases"):
        # Recommendations don't carry the assignment; take it from the case.
        missing = [c for c in ("assigned_agent_id", "assigned_team") if c not in nba_cols]
        extra = "".join(f", c.{c}" for c in missing)
    join = "LEFT JOIN gold.collections_cases c USING (case_id)" if extra else ""
    df = con.execute(f"SELECT n.*{extra} FROM gold.nba_recommendations n {join} ORDER BY n.value DESC").df()
    con.close()

    visible = protect(df, role, user)

    if len(visible) == 0 and len(df) > 0:
        st.info(
            "No cases are assigned to you in the current queue."
            if user["agent_id"] or user["team_id"]
            else "Pick who you're acting as in the sidebar to see a queue."
        )
    else:
        st.caption(
            f"Showing {min(len(visible), MAX_ROWS_SHOWN):,} of {len(visible):,} cases visible to this role"
            + (f" · acting as {user['agent_id']} ({user['team_id']})" if user["agent_id"] else "")
        )
        st.dataframe(visible.head(MAX_ROWS_SHOWN), use_container_width=True)

    roles = load_roles()["roles"]
    ceiling = user["approver_level"] or roles[role].get("can_approve_up_to")
    if roles[role].get("can_approve_up_to") is None:
        st.caption("This role can view the queue but cannot approve/modify/override actions.")
    else:
        st.info(
            f"Approve / modify / override UI pending (writes to ops.decision_log; "
            f"you may approve up to '{ceiling}')."
        )
