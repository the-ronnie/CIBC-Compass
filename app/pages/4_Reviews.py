"""Review queues page — APP-06 (owner: Divyansh).

Three queues for the people who oversee the system:
  * Contradictions  — the customer's words and their money disagree (L3-07); both sides side by side
  * Hardship cases  — everyone the radar rates possible or clear, and what the system recommends
  * Identity matches — candidate pairs between 0.80 and 0.95 match probability (L1-09, waiting on Layer 1)

This page only reads. The decision on a case is made, with a reason, on the Case Queue page.
Rows are scoped and masked by masking.protect() before anything is shown (APP-08/09), and only
structured values and evidence ids appear: never free text from a call or a note.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd
import streamlit as st
from common import current_user, get_connection, not_ready_notice, require_page_access, role_switcher
from masking import mask_columns, protect

from app import decisions as dec
from app import reviews_data as rd

role = role_switcher()
require_page_access(role, "Reviews")
user = current_user()

st.title("🔍 Review queues")
st.caption("Who needs a second look. Decisions are made on the Case Queue page, with a reason.")

con = get_connection()
raw = rd.load_hardship_cases(con, role=role, user=user)
identity_queue = None
if con is not None and rd.table_exists(con, "gold", "identity_review_queue"):
    identity_queue = con.execute("SELECT * FROM gold.identity_review_queue LIMIT 500").df()
if con is not None:
    con.close()

t_conflict, t_hardship, t_identity = st.tabs(["Contradictions", "Hardship cases", "Identity matches"])

visible = None
if raw is not None:
    visible = protect(raw, role, user)

TEXT_KINDS, MONEY_KINDS = ("call:", "note:", "contact:", "case:"), ("income:", "deposit:")


def _split_evidence(ids):
    ids = [] if ids is None else list(ids)
    return [i for i in ids if str(i).startswith(TEXT_KINDS)], [i for i in ids if str(i).startswith(MONEY_KINDS)]


def _scope_note(df):
    if df is None:
        return
    if user["agent_id"] or user["team_id"]:
        st.caption(f"Cases visible to this role · acting as {user['agent_id']} ({user['team_id']})")


# ---------------------------------------------------------------------------
with t_conflict:
    st.subheader("What they said does not match what their money shows")
    if visible is None:
        not_ready_notice("Contradiction review", "features.hardship_radar and gold.nba_recommendations have been built")
    else:
        _scope_note(visible)
        conflicts = visible[visible["signal_conflict"]]
        summary = rd.conflict_summary(visible)
        c = st.columns(3)
        c[0].metric("Cases with a contradiction", f"{summary['conflicts']:,}")
        c[1].metric("Still waiting for a person", f"{summary['undecided_conflicts']:,}")
        c[2].metric("Types", ", ".join(f"{n:,} {t.replace('_', ' ')}" for t, n in summary["by_type"].items()) or "none")
        if conflicts.empty:
            st.info("No contradictions in the cases visible to this role.")
        else:
            kinds = ["all"] + sorted(conflicts["conflict_type"].dropna().unique())
            kind = st.radio("Type", kinds, horizontal=True, format_func=lambda k: k.replace("_", " "), key="conflict_kind")
            only_open = st.toggle("Only cases nobody has decided yet", value=True, key="conflict_open")
            shown = conflicts if kind == "all" else conflicts[conflicts["conflict_type"] == kind]
            if only_open:
                shown = shown[shown["decision"].isna()]
            if shown.empty:
                st.info("Nothing matches those filters.")
            else:
                cols = [c for c in ("case_id", "conflict_type", "hardship_level", "action_name", "approver_level", "decision") if c in shown.columns]
                table = shown[cols].head(500).reset_index(drop=True)
                event = st.dataframe(
                    table, hide_index=True, use_container_width=True, on_select="rerun", selection_mode="single-row",
                    key=f"conflict_table_{kind}_{only_open}",
                )
                sel = event.selection.rows
                if not sel or sel[0] >= len(table):
                    st.caption("Select a case to see both sides.")
                else:
                    row = shown.iloc[sel[0]]
                    st.divider()
                    st.markdown(f"### Case {row['case_id']}")
                    st.warning(rd.CONFLICT_TEXT.get(row["conflict_type"], "The two signals disagree."))
                    said_ids, money_ids = _split_evidence(row["evidence_ids"])
                    left, right = st.columns(2)
                    with left:
                        st.markdown("**What they said**")
                        for line in rd.describe_said(row):
                            st.markdown(f"- {line}")
                        for line in rd.describe_evidence(said_ids):
                            st.caption(f"Evidence: {line}")
                    with right:
                        st.markdown("**What their money shows**")
                        for line in rd.describe_money(row):
                            st.markdown(f"- {line}")
                        for line in rd.describe_evidence(money_ids):
                            st.caption(f"Evidence: {line}")
                    st.markdown(
                        f"**The system recommends:** {row.get('action')} — {dec.ACTIONS.get(row.get('action'), '')}"
                        + (f" · needs {str(row['approver_level']).replace('_', ' ')} approval" if pd.notna(row.get("approver_level")) else "")
                    )
                    if pd.notna(row.get("reason_summary")):
                        st.caption(str(row["reason_summary"]))
                    if pd.notna(row.get("decision")):
                        st.info(f"Already decided: **{row['decision']}** by {row['decided_by']}.")
                    else:
                        st.page_link("pages/3_Case_Queue.py", label="Open the Case Queue to decide this case", icon="📋")

# ---------------------------------------------------------------------------
with t_hardship:
    st.subheader("Customers who may be in financial hardship")
    if visible is None:
        not_ready_notice("Hardship review", "features.hardship_radar and gold.nba_recommendations have been built")
    else:
        _scope_note(visible)
        if visible.empty:
            st.info("No hardship cases in the cases visible to this role.")
        else:
            levels = visible["hardship_level"].value_counts()
            c = st.columns(4)
            c[0].metric("Clear", f"{int(levels.get('clear', 0)):,}")
            c[1].metric("Possible", f"{int(levels.get('possible', 0)):,}")
            c[2].metric("Offered a programme (A4)", f"{int((visible['action'] == 'A4').sum()):,}" if "action" in visible else "n/a")
            c[3].metric("Sent to a specialist", f"{int((visible['route_to'] == 'hardship_specialist').sum()):,}" if "route_to" in visible else "n/a")
            level = st.radio("Level", ["all", "clear", "possible"], horizontal=True, key="hardship_level_filter")
            shown = visible if level == "all" else visible[visible["hardship_level"] == level]
            cols = [c for c in (
                "case_id", "hardship_level", "hardship_reason", "action_name", "approver_level", "route_to",
                "signal_conflict", "decision",
            ) if c in shown.columns]
            st.dataframe(shown[cols].head(500), hide_index=True, use_container_width=True)
            st.caption("Hardship (possible or clear) means an eligible programme is offered first, or a specialist reviews the case.")

# ---------------------------------------------------------------------------
with t_identity:
    st.subheader("Identity pairs that need a person")
    st.write(
        "When two records might be the same customer, but the match probability is between 0.80 and 0.95, "
        "a person decides. Below 0.80 they are not linked; at 0.95 and above they are linked automatically."
    )
    if identity_queue is None:
        not_ready_notice("Identity match review", "L1-09 has built gold.identity_review_queue")
    elif identity_queue.empty:
        st.info("No pairs are waiting for review.")
    else:
        st.caption(f"{len(identity_queue):,} pairs waiting (first 500 shown). Personal details are masked for roles that don't see them.")
        st.dataframe(mask_columns(identity_queue, role), hide_index=True, use_container_width=True)
        st.info("Accept / reject, which writes match_method = 'manual' to gold.identity_links, comes once Layer 1 fixes the queue's columns.")
