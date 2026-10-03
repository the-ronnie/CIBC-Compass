"""Ask page — APP-05 / L2-13 (owners: Deepraj + Divyansh).

Shows: the question, "understood as" chips from the plan, the SQL/source
panel, the answer, and caveats/refusal — once insight/answer.py (L2-07)
exists. Until then this is an honest placeholder, not a fake demo.
"""

import streamlit as st
from common import get_connection, not_ready_notice, require_page_access, role_switcher, table_exists

role = role_switcher()
require_page_access(role, "Ask")

st.title("💬 Ask")
st.caption("Plain-English questions over the golden C360 — every answer shows its SQL or sources.")

question = st.text_input("Ask a question about the portfolio or a customer")

con = get_connection()
answerable = con is not None and table_exists(con, "ops", "audit_log")
if con:
    con.close()

if not answerable:
    not_ready_notice("The Ask page", "insight/answer.py (L2-07) has run at least once")
elif question:
    st.info("Wire-up pending: insight/router.py -> planner.py -> compiler.py -> answer.py (L2-01..L2-07).")
