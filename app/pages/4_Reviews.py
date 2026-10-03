"""Review queues page — APP-06 (owner: Divyansh).

Three queues: identity-match pairs (0.80-0.95, L1-09), hardship cases, and
contradiction flags (L3-07). Accept/reject on identity pairs writes
match_method='manual' back to gold.identity_links.
"""

import streamlit as st
from common import get_connection, not_ready_notice, require_page_access, role_switcher, table_exists

role = role_switcher()
require_page_access(role, "Reviews")

st.title("🔍 Review queues")

con = get_connection()
has_identity_queue = con is not None and table_exists(con, "gold", "identity_review_queue")
if con:
    con.close()

tab_identity, tab_hardship = st.tabs(["Identity match review", "Hardship / contradiction flags"])

with tab_identity:
    if not has_identity_queue:
        not_ready_notice("Identity match review", "L1-09 gold.identity_review_queue has been built")
    else:
        st.info("Wire-up pending: side-by-side evidence + accept/reject writing match_method='manual'.")

with tab_hardship:
    not_ready_notice("Hardship / contradiction review", "L3-07 features.hardship_radar has been built")
