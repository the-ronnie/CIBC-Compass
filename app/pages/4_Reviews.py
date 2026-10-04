"""Review queues page — APP-06 (owner: Divyansh).

Three queues for the people who oversee the system:
  * Contradictions  — the customer's words and their money disagree (L3-07); both sides side by side
  * Hardship cases  — everyone the radar rates possible or clear, and what the system recommends
  * Identity matches — candidate pairs a person must decide: 0.80 to 0.95 match probability, or a high score with a date of birth that is only close (L1-09)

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
import ui
from common import current_user, get_connection, load_roles, not_ready_notice, require_page_access, role_switcher
from masking import protect

from app import decisions as dec
from app import identity_review as ir
from app import reviews_data as rd
from app.decisions import DecisionError

role = role_switcher()
require_page_access(role, "Reviews")
user = current_user()

ui.page_header(
    "Reviews",
    ui.who_label(role, load_roles()["roles"], user),
    how_to=[
        "Contradictions: what the customer said disagrees with what their money shows. Select a case to see both sides "
        "and the evidence, then decide it on the case queue.",
        "Hardship cases: everyone the radar rates possible or clear, the programme offered, and who must approve it.",
        "Identity matches: two records that may be one customer. A team lead merges them or keeps them apart, with a "
        "reason; other roles can look but not decide.",
    ],
)

con = get_connection()
raw = rd.load_hardship_cases(con, role=role, user=user)
if con is not None:
    con.close()

t_conflict, t_hardship, t_identity = st.tabs(["Contradictions", "Hardship cases", "Identity matches"])

visible = None
if raw is not None:
    visible = protect(raw, role, user)

TEXT_KINDS, MONEY_KINDS = ("call:", "note:", "contact:", "case:"), ("income:", "deposit:")
COLUMN_LABELS = {
    "case_id": "Case",
    "conflict_type": "Contradiction",
    "hardship_level": st.column_config.TextColumn("Hardship", help="none, possible or clear (hardship radar)"),
    "hardship_reason": "Reason",
    "action_name": "Recommended action",
    "approver_level": "Approval needed",
    "route_to": "Routed to",
    "signal_conflict": st.column_config.CheckboxColumn("Conflict"),
    "decision": "Decision",
}


def _readable(df):
    """Display copy with plain words instead of codes; the rows and their order are unchanged."""
    out = df.copy()
    if "conflict_type" in out:
        out["conflict_type"] = out["conflict_type"].map(rd.conflict_label)
    for col in ("hardship_reason", "approver_level", "route_to"):
        if col in out:
            out[col] = out[col].map(lambda v: v.replace("_", " ") if isinstance(v, str) else v)
    return out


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
        c = st.columns(4)
        c[0].metric("Cases with a contradiction", f"{summary['conflicts']:,}")
        c[1].metric("Still waiting for a person", f"{summary['undecided_conflicts']:,}")
        for col, kind in zip(c[2:], rd.CONFLICT_SHORT):
            col.metric(rd.conflict_label(kind), f"{int(summary['by_type'].get(kind, 0)):,}", help=rd.CONFLICT_TEXT[kind])
        if conflicts.empty:
            st.info("No contradictions in the cases visible to this role.")
        else:
            kinds = ["all"] + sorted(conflicts["conflict_type"].dropna().unique())
            kind = st.radio("Type", kinds, horizontal=True, format_func=lambda k: "All" if k == "all" else rd.conflict_label(k), key="conflict_kind")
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
                    _readable(table), hide_index=True, use_container_width=True, on_select="rerun", selection_mode="single-row",
                    key=f"conflict_table_{kind}_{only_open}", column_config=COLUMN_LABELS,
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
                        ui.nav_link("pages/3_Case_Queue.py", "Open the case queue to decide this case", ":material/checklist:")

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
            level = st.radio("Level", ["all", "clear", "possible"], horizontal=True, key="hardship_level_filter", format_func=str.capitalize)
            shown = visible if level == "all" else visible[visible["hardship_level"] == level]
            cols = [c for c in (
                "case_id", "hardship_level", "hardship_reason", "action_name", "approver_level", "route_to",
                "signal_conflict", "decision",
            ) if c in shown.columns]
            st.dataframe(_readable(shown[cols].head(500)), hide_index=True, use_container_width=True, column_config=COLUMN_LABELS)
            st.caption("Hardship (possible or clear) means an eligible programme is offered first, or a specialist reviews the case.")

# ---------------------------------------------------------------------------
with t_identity:
    st.subheader("Identity pairs that need a person")
    flash = st.session_state.pop("flash_identity", None)
    if flash:
        st.success(flash)
    st.write(
        "Two records that might be the same customer, but the matcher is not sure enough to merge them on its own "
        "(a match probability between 0.80 and 0.95, or higher where the date of birth is only close), or a link that the "
        "clustering refused because the records conflict. A person decides. Below 0.80 records are not linked; "
        "at 0.95 and above, with agreeing dates of birth, they are linked automatically."
    )
    icon = get_connection()
    try:
        if not ir.ready(icon):
            not_ready_notice("Identity match review", "L1-09 has built gold.identity_review_queue (run `make match`)")
        else:
            by = ir.counts(icon)
            pending = int(by.loc[by["status"] == "pending", "pairs"].sum())
            m = st.columns(3)
            m[0].metric("Waiting for a person", f"{pending:,}")
            m[1].metric("Accepted (merged)", f"{int(by.loc[by['status'] == 'accepted', 'pairs'].sum()):,}")
            m[2].metric("Rejected (kept apart)", f"{int(by.loc[by['status'] == 'rejected', 'pairs'].sum()):,}")
            f1, f2 = st.columns(2)
            status = f1.radio("Show", ["pending", "all"], horizontal=True, key="idq_status")
            reason_filter = f2.selectbox(
                "Why it was queued", ["all"] + sorted(by["queue_reason"].unique()), key="idq_reason",
                format_func=lambda r: r.replace("_", " "),
            )
            queue = ir.load_queue(
                icon, status=None if status == "all" else "pending", queue_reason=None if reason_filter == "all" else reason_filter
            )
            if queue.empty:
                st.info("No pairs match those filters.")
            else:
                show = queue.assign(**{"how sure": queue["match_probability"]})[[
                    "pair_id", "queue_reason", "how sure", "left_source_system", "right_source_system", "status", "decided_by"]]
                event = st.dataframe(
                    show.rename(columns={"queue_reason": "why queued", "left_source_system": "record A from",
                                         "right_source_system": "record B from"}),
                    hide_index=True, use_container_width=True, on_select="rerun", selection_mode="single-row",
                    key=f"idq_table_{status}_{reason_filter}",
                    column_config={"how sure": st.column_config.NumberColumn(format="%.2f")},
                )
                picked = event.selection.rows
                if not picked or picked[0] >= len(queue):
                    st.caption("Select a pair to compare the two records.")
                else:
                    pair_id = queue.iloc[picked[0]]["pair_id"]
                    pair = ir.get_pair(icon, pair_id)
                    st.divider()
                    st.markdown(f"### Pair {str(pair_id)[:10]}…")
                    st.info(ir.REASON_TEXT.get(pair["queue_reason"], "A person has to decide this pair."))
                    left, right = st.columns([3, 2])
                    with left:
                        st.markdown("**The two records**")
                        st.dataframe(ir.side_by_side(pair, role).set_index("field"), use_container_width=True)
                        st.caption(f"A: {pair['left_source_system']} {pair['left_source_key']} · "
                                   f"B: {pair['right_source_system']} {pair['right_source_key']}. "
                                   "Personal values are masked for roles that may not see them.")
                    with right:
                        st.markdown("**What the matcher found**")
                        lines = ir.describe_evidence(ir.evidence(pair))
                        for line in lines or ["No per-field evidence was recorded for this pair."]:
                            st.markdown(f"- {line}")
                        if pair["match_probability"] is not None and str(pair["match_probability"]) != "nan":
                            st.caption(f"Match probability {float(pair['match_probability']):.2f}")

                    if pair["status"] != "pending":
                        st.success(f"Already **{pair['status']}** by {pair['decided_by']}"
                                   + (f": {pair['decision_reason']}" if pair.get("decision_reason") else "") + ".")
                    elif not ir.can_decide(role):
                        st.caption("This role can look at identity pairs but cannot decide them.")
                    else:
                        choice = st.radio(
                            "Your decision",
                            ["accepted", "rejected"],
                            format_func=lambda c: "Same person: merge them" if c == "accepted" else "Different people: keep them apart",
                            horizontal=True, key=f"idc_{pair_id}",
                        )
                        if choice == "accepted":
                            st.warning("Merging puts the two records under one customer everywhere (golden ID, Customer 360). "
                                       "Tables built from it update on the next rebuild; every later rebuild keeps this merge.")
                        else:
                            st.caption("Keeping them apart means no rebuild will ever merge these two records.")
                        reason = st.text_area("Reason (required: recorded with the decision)", key=f"idr_{pair_id}",
                                              placeholder="What tells you whether these are the same person?")
                        ok = len(reason.strip()) >= ir.MIN_REASON_CHARS
                        if not ok:
                            st.caption(f"• a reason of at least {ir.MIN_REASON_CHARS} characters is required")
                        if st.button("Record decision", type="primary", disabled=not ok, key=f"idgo_{pair_id}"):
                            icon.close()  # the write below needs the file to itself
                            icon = None
                            try:
                                done = ir.decide_pair(user, role, pair_id, choice, reason)
                            except DecisionError as e:
                                st.error("Not saved: " + " · ".join(e.problems))
                            except ValueError as e:
                                st.error(f"Not saved: {e}")
                            else:
                                st.session_state["flash_identity"] = (
                                    f"Recorded: {done['decision']}"
                                    + (f" (merged into customer {done['golden_id']})" if done.get("golden_id") else " (kept apart)")
                                    + ". Logged to ops.identity_review_decisions."
                                )
                                st.rerun()
    finally:
        if icon is not None:
            icon.close()
