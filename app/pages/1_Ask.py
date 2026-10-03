"""Ask page — APP-05 / L2-13 (owners: Deepraj + Divyansh).

Plain-English questions over the golden C360 and portfolio data. Every answer shows:
  * the answer text and result table (masked by role through app/masking.py),
  * "understood as" chips from the plan, editable as JSON and re-runnable (same compiler and guard),
  * "How I got this": the SQL or the cited sources, tables, as-of date and caveats,
  * refusals with a reason and a safe alternative.
Calls `insight.answer.ask()` — the same code path the benchmark runner uses.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import json

import streamlit as st
from common import current_user, require_page_access, role_switcher
from masking import mask_columns, protect

role = role_switcher()
require_page_access(role, "Ask")
user = current_user()

st.title("💬 Ask")
st.caption("Plain-English questions over the golden C360 — every answer shows its SQL or sources, and anything out of scope is refused.")

EXAMPLES = [
    "What was the promise-kept rate for promises due in August 2026?",
    "What is the average days past due of open cases by queue?",
    "How long does the 3-month reduced payment programme last, and what share of the payment is reduced?",
    "What was the right-party contact rate on outbound calls in September 2026, by local hour of day?",
    "Which postal areas (FSAs) should we stop offering hardship plans to because they default more?",
]


def _show_table(df):
    """Mask by role before anything is rendered (APP-08). Case-level frames are also row-scoped."""
    safe = protect(df, role, user) if "case_id" in df.columns else mask_columns(df, role)
    st.dataframe(safe, use_container_width=True, hide_index=True)


def _render(ans):
    if ans.refused:
        st.warning(f"**Not answered** · `{ans.refusal_code}`\n\n{ans.reason}")
        if ans.alternative:
            st.info(f"**You could ask instead:** {ans.alternative}")
        return
    st.markdown(ans.answer.split("\n\n", 1)[0] if ans.result is not None else ans.answer)
    if ans.result is not None and len(ans.result):
        _show_table(ans.result)
    if ans.understood_as:
        st.markdown("**Understood as** " + " ".join(f"`{u}`" for u in ans.understood_as))
    with st.expander("How I got this", expanded=False):
        if ans.sql:
            st.code(ans.sql, language="sql")
        if ans.sources:
            st.markdown("**Sources:** " + ", ".join(ans.sources))
        cols = st.columns(3)
        cols[0].markdown(f"**Route:** `{ans.route}`")
        cols[1].markdown(f"**Tables:** {', '.join(ans.tables) or '—'}")
        cols[2].markdown(f"**As of:** {ans.as_of}")
        if ans.caveats:
            st.markdown("**Caveats**")
            for c in ans.caveats:
                st.markdown(f"- {c}")
        st.caption(f"{ans.latency_ms / 1000:.1f}s · logged to ops.audit_log")
    if ans.plan and ans.plan.get("metric"):
        with st.expander("Edit what I understood (re-run)"):
            edited = st.text_area("Plan (JSON)", json.dumps(ans.plan, indent=2), height=220, key=f"plan_{hash(ans.question)}")
            if st.button("Re-run with this plan"):
                try:
                    from insight.answer import ask_with_plan

                    st.session_state["ask_result"] = ask_with_plan(ans.question, json.loads(edited), role, user)
                    st.rerun()
                except json.JSONDecodeError as e:
                    st.error(f"Not valid JSON: {e}")


with st.form("ask_form", clear_on_submit=False):
    question = st.text_input("Ask a question about the portfolio, a policy, or a case (e.g. CS-2026-614370)", key="ask_q")
    submitted = st.form_submit_button("Ask")

example = st.selectbox("…or try an example", ["—"] + EXAMPLES, key="ask_example")
if example != "—" and st.button("Ask this example"):
    question, submitted = example, True

if submitted and question.strip():
    try:
        from insight.answer import ask
        from insight import store
    except Exception as e:  # insight store / deps not built on this machine yet
        st.info(f"**Ask isn't ready on this machine.** Run `make l2store` and set the LLM key in `.env`. ({e})")
        st.stop()
    if not store.STORE_PATH.exists():
        st.info("**Ask isn't ready yet.** Run `make l2store` to build the Layer 2 query store (a few minutes, one time).")
        st.stop()
    with st.spinner("Routing, planning, running…"):
        st.session_state["ask_result"] = ask(question, role, user)

result = st.session_state.get("ask_result")
if result is not None:
    st.divider()
    st.markdown(f"**Q:** {result.question}")
    _render(result)
    if not result.refused and result.route in ("metric", "sql"):
        st.caption("Refine:")
        fcols = st.columns(3)
        for i, (label, suffix) in enumerate([("by queue", " by queue"), ("by product", " by product"), ("last month only", " (August 2026 only)")]):
            if fcols[i].button(label, key=f"fu_{i}"):
                with st.spinner("Re-running…"):
                    from insight.answer import ask

                    st.session_state["ask_result"] = ask(result.question.rstrip("?. ") + suffix, role, user)
                st.rerun()
