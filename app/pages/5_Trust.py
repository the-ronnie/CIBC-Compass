"""Trust page — APP-07 (owner: Divyansh).

Contract + last gate run, DQ report, match report, benchmark score, feature
catalogue, model card, fairness (auditor only), LLM call log and cost.
Build the skeleton any time; sections fill in as their source lands
(GOV-01, GOV-02, L1-12, L2-12, L3-10, L4-10). The LLM cost section is live
from hour one since llm/gateway.py (P0-05) already writes ops.llm_calls.
"""

import streamlit as st
from common import get_connection, load_roles, not_ready_notice, require_page_access, role_switcher, table_exists

role = role_switcher()
require_page_access(role, "Trust")

st.title("🛡️ Trust")

con = get_connection()

st.markdown("### LLM call log and cost")
if con is not None and table_exists(con, "ops", "llm_calls"):
    df = con.execute(
        "SELECT purpose, model, count(*) AS calls, sum(tokens_in) AS tokens_in, "
        "sum(tokens_out) AS tokens_out, sum(cost_usd) AS cost_usd, avg(latency_ms) AS avg_latency_ms "
        "FROM ops.llm_calls GROUP BY purpose, model ORDER BY cost_usd DESC"
    ).df()
    total_cost = con.execute("SELECT COALESCE(sum(cost_usd), 0.0) FROM ops.llm_calls").fetchone()[0]
    st.metric("Total logged LLM cost (USD)", f"${total_cost:.4f}")
    st.dataframe(df, use_container_width=True)
else:
    not_ready_notice("The LLM call log", "at least one llm.gateway.call() has run")

st.markdown("### Data contract + last gate run")
not_ready_notice("Contract gate status", "GOV-01 + L1-11 have run")

st.markdown("### Data quality report")
not_ready_notice("DQ report", "GOV-02 governance/dq_report.md has been generated")

st.markdown("### Identity match report")
not_ready_notice("Match report", "L1-12 governance/identity_match_report.md has been generated")

st.markdown("### Benchmark score")
not_ready_notice("Benchmark score", "L2-12 has scored at least one run")

st.markdown("### Feature catalogue")
not_ready_notice("Feature catalogue", "L3-10 has been built")

st.markdown("### Model card")
not_ready_notice("Model card", "L4-10 governance/model_cards/ has been written")

roles = load_roles()["roles"]
if roles[role].get("sees_protected_attributes"):
    st.markdown("### Fairness (auditor only)")
    not_ready_notice("Fairness report", "L4-09 has run")

if con is not None:
    con.close()
