"""Case queue page — APP-02 (case v0) + APP-04 (full queue), owner: Divyansh.

Today's NBA queue sorted by value; Approve / modify / override with a
mandatory reason, writing to ops.decision_log; approver-level enforcement
from config/roles.yaml `approver_levels` / hardship_programs.approver_level.
v0 can build against gold.nba_recommendations as soon as L4-02 lands; this
page targets that table directly so it needs no change when L4-06 replaces
the v0 scores with the full model.
"""

import streamlit as st
from common import get_connection, load_roles, not_ready_notice, require_page_access, role_switcher, table_exists

role = role_switcher()
require_page_access(role, "CaseQueue")

st.title("📋 Case queue")

con = get_connection()
ready = con is not None and table_exists(con, "gold", "nba_recommendations")

if not ready:
    if con:
        con.close()
    not_ready_notice("The case queue", "L4-02 gold.nba_recommendations (v0) exists")
else:
    df = con.execute(
        "SELECT * FROM gold.nba_recommendations ORDER BY value DESC LIMIT 100"
    ).df()
    con.close()
    st.dataframe(df, use_container_width=True)

    roles = load_roles()["roles"]
    approver_level = roles[role].get("can_approve_up_to")
    if approver_level is None:
        st.caption("This role can view the queue but cannot approve/modify/override actions.")
    else:
        st.info(
            f"Approve / modify / override UI pending (writes to ops.decision_log; "
            f"this role may approve up to '{approver_level}')."
        )
