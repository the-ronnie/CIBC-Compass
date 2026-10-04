"""Case queue page — APP-02 (case view) + APP-04 (queue) + L4-07 (human review), owner: Divyansh.

Today's recommendations from gold.nba_recommendations, best value first. A
person opens a case, reads why the system chose its action, and approves,
modifies or overrides it with a mandatory reason; the decision is appended to
ops.decision_log.

APP-08: rows are scoped to the signed-in agent / team and columns are masked
per role by masking.protect() BEFORE anything is shown. The row limit comes
after scoping, never before — otherwise an agent would only ever see whichever
of the portfolio's top-N cases happen to be theirs.

The rules (who may decide what, blocked actions, hardship) live in
app/decisions.py and are enforced again when the decision is saved; this page
only renders them and shows the person what is wrong while they fill the form.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import pandas as pd
import streamlit as st
import ui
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

from app import decisions as dec

MAX_ROWS_SHOWN = 500
LIST_COLUMNS = [
    "case_id", "action_name", "channel", "time_slot", "value_cad", "current_bucket", "total_overdue",
    "hardship_level", "signal_conflict", "approver_level", "route_to",
]
DECIDED_COLUMNS = ["decision", "decided_by"]
CHOICE_LABELS = {
    "approve": "Approve as recommended",
    "modify": "Modify — change the channel, call slot or programme",
    "override": "Override — choose a different action",
}

role = role_switcher()
require_page_access(role, "CaseQueue")
user = current_user()
roles = load_roles()["roles"]
can_decide = roles[role].get("can_approve_up_to") is not None

ui.page_header(
    "CaseQueue",
    ui.who_label(role, roles, user),
    how_to=[
        "Choose the standard queue, or the hardship and conflict queue (cases that need a programme, a specialist or a "
        "certified agent).",
        "Select a case in the table: you see the recommended action, channel and time slot, the reasons, and what policy "
        "blocked.",
        "Approve it, modify it (another action, channel, slot or programme) or override it. A reason is always required, "
        "and the form tells you if the case needs a higher approval level.",
        "Open the customer in Customer 360 from the case for the full picture.",
    ],
)

flash = st.session_state.pop("flash", None)
if flash:
    st.success(flash)

con = get_connection()
if con is None or not table_exists(con, "gold", "nba_recommendations"):
    if con:
        con.close()
    not_ready_notice("The case queue", "L4-06 has written gold.nba_recommendations (run `make score`)")
    st.stop()

show_decided = st.toggle("Include cases that already have a decision", value=False)
raw = dec.load_queue(con, include_decided=show_decided, role=role, user=user)
con.close()

visible = protect(raw, role, user)
if visible.empty:
    if raw.empty:
        st.info("Nothing to review: every case has a decision.")
    else:
        st.info(
            "No cases are assigned to you in the current queue."
            if user["agent_id"] or user["team_id"]
            else "Pick who you're acting as in the sidebar to see a queue."
        )
    st.stop()


def _col(df, name, default=None):
    return df[name] if name in df.columns else pd.Series(default, index=df.index)


vulnerable = (
    _col(visible, "hardship_level", "none").isin(["possible", "clear"])
    | _col(visible, "signal_conflict", False).fillna(False).astype(bool)
    | _col(visible, "route_to").isin(dec.SPECIALIST_ROUTES)
)
st.caption(
    f"{len(visible):,} cases visible to this role"
    + (f" · acting as {user['agent_id']} ({user['team_id']})" if user["agent_id"] else "")
)
incoming = st.session_state.pop("cq_open", None)  # set by "Decide this case" on Customer 360 and the review queues
if incoming:
    st.session_state["cq_find"] = incoming
find = st.text_input(
    "Find a case", key="cq_find", placeholder="Case ID, e.g. CS-2026-200285",
    help="Searches both queues. A single match opens straight away.",
).strip()
if find:
    queue = "search"
    queue_df = visible[visible["case_id"].astype(str).str.contains(find, case=False, regex=False)]
    if queue_df.empty:
        st.info(f"No case matching {find} among the cases visible to this role"
                + ("." if show_decided else " (cases that already have a decision are hidden: use the switch above)."))
        st.stop()
else:
    queue = st.radio(
        "Queue",
        ["standard", "vulnerable"],
        format_func=lambda q: (
            f"Standard queue ({int((~vulnerable).sum()):,})"
            if q == "standard"
            else f"Hardship and conflicts — vulnerable-customer queue ({int(vulnerable.sum()):,})"
        ),
        horizontal=True,
    )
    queue_df = visible[vulnerable if queue == "vulnerable" else ~vulnerable]
    if queue_df.empty:
        st.info("No cases in this queue.")
        st.stop()

shown = queue_df.head(MAX_ROWS_SHOWN)
if len(queue_df) > len(shown):
    st.caption(f"Showing the {len(shown):,} highest-value cases of {len(queue_df):,}.")
columns = [c for c in LIST_COLUMNS + (DECIDED_COLUMNS if show_decided else []) if c in shown.columns]
event = st.dataframe(
    shown[columns],
    hide_index=True,
    use_container_width=True,
    on_select="rerun",
    selection_mode="single-row",
    key=f"queue_table_{queue}_{show_decided}",
    column_config={
        "case_id": "Case",
        "action_name": "Recommended action",
        "channel": "Channel",
        "time_slot": st.column_config.TextColumn("Call slot", help="Customer's local time band, for calls"),
        "value_cad": st.column_config.NumberColumn("Value (CAD)", format="$%.2f",
                                                   help="Expected value of the action: cure uplift × overdue − channel cost"),
        "current_bucket": st.column_config.TextColumn("Days past due"),
        "total_overdue": st.column_config.NumberColumn("Overdue (CAD)", format="$%.2f"),
        "hardship_level": st.column_config.TextColumn("Hardship", help="none, possible or clear (hardship radar)"),
        "signal_conflict": st.column_config.CheckboxColumn("Conflict", help="What the customer said disagrees with their money"),
        "approver_level": st.column_config.TextColumn("Approval needed"),
        "route_to": st.column_config.TextColumn("Routed to"),
        "decision": "Decision",
        "decided_by": "Decided by",
    },
)
selected = event.selection.rows
if find and len(shown) == 1 and not selected:  # one match: open it without a click
    selected = [0]
if not selected or selected[0] >= len(shown):
    st.caption("Select a case above to review it.")
    st.stop()

row = shown.iloc[selected[0]]
rid = row["recommendation_id"]
rec = dec.clean(raw.loc[raw["recommendation_id"] == rid].iloc[0].to_dict())  # unmasked, used only to apply the rules
slots = list(dict.fromkeys([*dec.DEFAULT_SLOTS, *raw["time_slot"].dropna().tolist()]))

# ---------------------------------------------------------------------------
# the case
# ---------------------------------------------------------------------------
st.divider()
action = row["action"]
st.subheader(f"Case {row['case_id']}")
facts = [
    f"{row['current_bucket']} bucket" if "current_bucket" in row and pd.notna(row["current_bucket"]) else None,
    row.get("primary_product"),
    f"{int(row['current_dpd'])} days past due" if pd.notna(row.get("current_dpd")) else None,
    f"${row['total_overdue']:,.2f} overdue" if pd.notna(row.get("total_overdue")) else None,
]
st.caption(" · ".join(f for f in facts if f))

where = f"**{row['channel']}**" + (f" in the **{row['time_slot']}** slot" if pd.notna(row.get("time_slot")) else "")
st.markdown(f"### Recommended: {action} — {dec.ACTIONS[action]}")
st.markdown(f"Via {where} · expected value **${row['value_cad']:,.2f}**" if pd.notna(row.get("value_cad")) else f"Via {where}")
if pd.notna(row.get("incumbent_nba")):
    st.markdown(f"Today's rules engine would: **{str(row['incumbent_nba']).replace('_', ' ')}**")
st.write(row.get("reason_summary") or "")

if (row.get("hardship_level") or "none") in ("possible", "clear"):
    ev = row.get("hardship_evidence_ids")
    st.warning(
        f"**Financial hardship: {row['hardship_level']}.** "
        + (f"Reason on file: {str(row['hardship_reason']).replace('_', ' ')}. " if pd.notna(row.get("hardship_reason")) else "")
        + (f"Evidence: {ev}." if isinstance(ev, str) and ev else "")
    )
if pd.notna(row.get("signal_conflict")) and bool(row["signal_conflict"]):
    st.warning(
        "**The signals disagree.** What the customer said and what their income shows point different ways, "
        "so a person has to decide which to trust. Both are in the reasons below."
    )
if pd.notna(row.get("route_to")):
    st.info(f"Routed to: **{str(row['route_to']).replace('_', ' ')}**")

if st.button("Open customer 360", key=f"c360_{rid}", help="Who they are, what they have consented to, what they hold"):
    st.session_state["c360_open"] = row["case_id"]
    st.switch_page("pages/2_Customer360.py")

with st.expander("Why this action", expanded=True):
    if pd.notna(row.get("action_why")):
        st.write(row["action_why"])
    reasons = dec.parse_json(row.get("top_reasons_json"), [])
    if reasons:
        st.markdown("**What drove the score**")
        for r in reasons:
            st.markdown(f"- {r.get('text')}")
    fired = dec.parse_json(row.get("guardrails_json"), [])
    if fired:
        st.markdown("**Guardrails that applied**")
        for g in fired:
            st.markdown(f"- {g.get('text')}")
    if pd.notna(row.get("runner_up")):
        st.markdown(f"**Runner-up:** {row['runner_up']} — {dec.ACTIONS.get(row['runner_up'], '')}. {row.get('runner_up_why') or ''}")
    prog = dec.parse_json(row.get("programme_json"), None)
    if prog:
        st.markdown(
            f"**Programme:** {prog.get('name')} ({prog.get('policy_section')}) · approved by "
            f"{str(prog.get('approver_level')).replace('_', ' ')}"
            + (" · needs income evidence" if prog.get("requires_income_evidence") else "")
        )
    blocked = dec.parse_json(row.get("blocked_actions_json"), {})
    if blocked:
        st.caption("Blocked for this case: " + ", ".join(f"{a} ({c})" for a, c in blocked.items()))

# ---------------------------------------------------------------------------
# the decision
# ---------------------------------------------------------------------------
if pd.notna(row.get("decision")):
    st.info(
        f"**Already decided:** {row['decision']} by {row['decided_by']} → {row['final_action']}"
        + (f" ({row['decision_reason']})" if pd.notna(row.get("decision_reason")) else "")
    )
    st.stop()

if not can_decide:
    st.caption("This role can read the queue but cannot approve, modify or override actions.")
    st.stop()

ceiling = dec.user_ceiling(user, role)
need = dec.required_level(rec, action, dec.parse_json(rec.get("programme_json"), None))
need = dec.max_level(need, rec.get("approver_level") or "agent")
st.markdown(
    f"**Approval needed:** {need.replace('_', ' ')} · **you are acting as:** {str(ceiling).replace('_', ' ')}"
)
if dec.rank(ceiling) < dec.rank(need):
    st.warning(
        f"A {need.replace('_', ' ')} has to decide this one, so you can read it but not record a decision."
    )
    st.stop()

eligible = dec.programmes(rec)
early_exit = dec.early_exit(rec)
current_channel = rec.get("channel")
channel_choices = dec.channel_options(rec, action)  # None on a table that predates allowed_channels_json
can_modify_channel = bool(channel_choices) and len(channel_choices) > 1 and not early_exit
can_modify_slot = current_channel == "call" and not early_exit
can_modify_programme = action == "A4" and len(eligible) > 1 and not early_exit
overrides = [a for a in dec.allowed_actions(rec) if a != action]
if dec.hardship_locked(rec):
    overrides = [a for a in overrides if a in dec.HARDSHIP_LOCKED_ACTIONS]

can_modify = can_modify_channel or can_modify_slot or can_modify_programme
choices = ["approve"] + (["modify"] if can_modify else []) + (["override"] if overrides else [])
if early_exit:
    st.caption("Policy fixed this action (deceased, insolvency, open dispute or legal hold), so it can only be approved.")
choice = st.radio("Your decision", choices, format_func=CHOICE_LABELS.get, horizontal=True, key=f"choice_{rid}")


def _programme_picker(label: str, default: str | None, key: str):
    ids = list(eligible)
    return st.selectbox(
        label,
        ids,
        index=ids.index(default) if default in ids else 0,
        format_func=lambda i: f"{eligible[i]['name']} · approved by {eligible[i]['approver_level'].replace('_', ' ')}",
        key=key,
    )


def _slot_picker(default: str | None, key: str):
    picked = st.selectbox("Call time slot", slots, index=slots.index(default) if default in slots else 0, key=key)
    st.caption("Check the customer's permitted contact window before booking or moving a call.")
    return picked


final_action = final_channel = final_slot = final_programme = None
if choice == "modify":
    chosen_channel = current_channel
    if can_modify_channel:
        chosen_channel = st.selectbox(
            "Channel",
            channel_choices,
            index=channel_choices.index(current_channel) if current_channel in channel_choices else 0,
            key=f"chan_{rid}",
            help="Only channels this customer has consented to, and that no guardrail rules out.",
        )
        final_channel = chosen_channel
    if chosen_channel == "call":
        final_slot = _slot_picker(rec.get("time_slot"), f"slot_{rid}")
    if can_modify_programme:
        final_programme = _programme_picker("Hardship programme", rec.get("programme_id"), f"prog_{rid}")
elif choice == "override":
    final_action = st.selectbox(
        "Choose the action", overrides, format_func=lambda a: f"{a} — {dec.ACTIONS[a]}", key=f"override_{rid}"
    )
    options = dec.channel_options(rec, final_action)
    if options is None:
        st.caption(
            "This recommendation doesn't list the customer's consented channels: use only channels they have "
            "consented to (see the Customer 360 page)."
        )
    elif not options:
        st.warning("No consented channel is left for this action on this case.")
    else:
        if len(options) > 1:
            final_channel = st.selectbox(
                "Channel", options, key=f"ochan_{rid}_{final_action}",
                help="Only channels this customer has consented to, and that no guardrail rules out.",
            )
        else:
            final_channel = options[0]
            if final_channel not in dec.NO_CONTACT_CHANNELS:
                st.caption(f"Channel: {final_channel} (the only one this customer has consented to for this action)")
        if final_channel == "call":
            final_slot = _slot_picker(None, f"oslot_{rid}_{final_action}")
    if final_action == "A4":
        final_programme = _programme_picker("Hardship programme", None, f"oprog_{rid}")

reason = st.text_area(
    "Reason (required — recorded in the audit log)",
    key=f"reason_{rid}",
    placeholder="Why are you approving, changing or overriding this action?",
)

try:
    preview = dec.resolve(
        user, role, rec, choice, reason, final_action, final_slot, final_programme, tuple(slots),
        final_channel=final_channel,
    )
    problems = []
except dec.DecisionError as e:
    preview, problems = None, e.problems

for p in problems:
    (st.caption if p.startswith("a reason") else st.warning)(("• " if p.startswith("a reason") else "") + p)
if preview:
    st.info(
        f"Will record: **{choice}** → **{preview.final_action} — {dec.ACTIONS[preview.final_action]}**"
        + (f" · via {preview.final_channel}" if preview.final_channel and preview.final_channel not in dec.NO_CONTACT_CHANNELS else "")
        + (f" · slot {preview.final_time_slot}" if preview.final_time_slot else "")
        + (f" · programme {preview.final_programme_id}" if preview.final_programme_id else "")
    )

if st.button("Record decision", type="primary", disabled=preview is None, key=f"go_{rid}"):
    try:
        done = dec.record_decision(
            user, role, rid, choice, reason, final_action, final_slot, final_programme,
            final_channel=final_channel,
        )
    except dec.DecisionError as e:
        st.error("Not saved:\n\n" + "\n".join(f"- {p}" for p in e.problems))
    else:
        st.session_state["flash"] = (
            f"Recorded: {done['decision']} on case {done['case_id']} → {done['final_action']} "
            f"({dec.ACTIONS[done['final_action']]}). Logged to ops.decision_log."
        )
        st.rerun()
