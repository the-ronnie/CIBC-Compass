"""Customer 360 page — APP-03 (owner: Divyansh).

Golden record, source IDs with match method and confidence, lineage,
consents and contact window, products, hardship level with evidence links.
Needs gold.c360_customer (L1-10) and gold.identity_links (L1-06).
"""

import streamlit as st
from common import get_connection, not_ready_notice, require_page_access, role_switcher, table_exists

role = role_switcher()
require_page_access(role, "Customer360")

st.title("👤 Customer 360")

con = get_connection()
ready = con is not None and table_exists(con, "gold", "identity_links")
if con:
    con.close()

if not ready:
    not_ready_notice("Customer 360", "L1-06 gold.identity_links has been published")
else:
    golden_id = st.text_input("golden_id")
    if golden_id:
        st.info("Wire-up pending: render gold.c360_customer + gold.identity_links for this golden_id.")
