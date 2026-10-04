"""Customer 360 page — APP-03 (owner: Divyansh).

One screen for one customer: who they are across all five source systems and how sure we are, what they
have consented to, what they hold, what the system recommends, and what they said against what their
money shows. Built from the identity tables (Layer 1) and the recommendations (Layer 4).

A person can open a customer only if one of that customer's open cases is in their own queue; the page says
the same thing whether a customer does not exist or is not theirs (see app/customer360_data.py).
Personal details are masked per role by masking.mask_columns before anything is shown (APP-08/09).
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

from app import customer360_data as c3
from app import decisions as dec
from app import reviews_data as rd

role = role_switcher()
require_page_access(role, "Customer360")
user = current_user()

ui.page_header(
    "Customer360",
    ui.who_label(role, load_roles()["roles"], user),
    how_to=[
        "Type a case ID (CS-2026-…), a CRM customer ID, a golden ID or an account key, or pick one of your cases.",
        "Read the contact rules at the top before any contact: they come from the golden customer record.",
        "Use the tabs for the profile and consents, every source record and how sure the match is, products, "
        "open cases with the hardship evidence, and related people (linked, never merged).",
        "You can open a customer only if one of their open cases is in your own queue (your team's, for a team lead).",
    ],
)

con = get_connection()
if not c3.ready(con):
    if con is not None:
        con.close()
    not_ready_notice("Customer 360", "L1-06 has published gold.identity_links (run `make match`)")
    st.stop()

incoming = st.session_state.pop("c360_open", None)  # set by the "Open customer" button on the Case Queue
if incoming:
    st.session_state["c360_search"] = incoming

query = st.text_input(
    "Find a customer",
    key="c360_search",
    placeholder="Case ID (CS-2026-…), CRM customer ID, golden ID, or an account key",
    help="You can open customers who have a case in your own queue.",
)

if not query.strip():
    mine = dec.load_queue(con, role=role, user=user)
    if len(mine):
        names = dict(zip(mine["case_id"], mine["action_name"])) if "action_name" in mine else {}
        choice = st.selectbox(
            "…or pick one of your cases",
            [""] + mine["case_id"].head(50).tolist(),
            format_func=lambda c: "Choose a case" if not c else f"{c} · {names.get(c, '')}".rstrip(" ·"),
        )
        query = choice
    else:
        st.info("Pick who you're acting as in the sidebar, or search for a customer above.")

golden_id = c3.resolve_query(con, query) if query.strip() else None
cases = c3.visible_cases(con, golden_id, role, user) if golden_id else pd.DataFrame()

if not query.strip():
    con.close()
    st.stop()
if cases.empty:
    con.close()
    # Deliberately the same words whether the customer doesn't exist or just isn't in this person's queue.
    st.warning("No customer found that you can open. You can open customers who have a case in your own queue.")
    st.stop()

# ---------------------------------------------------------------------------
ident = c3.identity(con, golden_id)
summary = c3.summarise_identity(ident)
prof = c3.profile(con, golden_id, role)
accts = c3.accounts(con, golden_id)
rels = c3.relationships(con, golden_id)
radar = c3.hardship(con, cases["case_id"].tolist())
con.close()

_first = prof.iloc[0] if len(prof) else {}
_name = c3.display_name(_first.get("first_name"), _first.get("last_name")) if len(prof) else ""
if _name and "[masked]" not in _name:  # the name only for roles that may see it
    st.subheader(_name)
    st.caption(f"Golden ID {golden_id} · " + c3.confidence_label(summary))
else:
    st.subheader(f"Customer {golden_id}")
    st.caption(c3.confidence_label(summary))
m = st.columns(4)
m[0].metric("Source records", f"{summary['records']:,}")
m[1].metric("Systems", f"{summary['systems']:,}", help="CRM, cards, lending, core banking")
m[2].metric("Weakest link", "exact" if summary["min_probability"] in (None, 1.0) else f"{summary['min_probability']:.0%}")
m[3].metric("Open cases", f"{len(cases):,}")
if summary["split"]:
    st.warning("Part of this customer's cluster failed validation and was split, so some records are kept apart.")

# What an agent must check before making contact comes first.
newest = prof.iloc[0].to_dict() if len(prof) else {}
rules = c3.contact_rules(newest) if newest else []
if rules:
    st.markdown("#### Before you contact this customer")
    for r in rules:
        (st.error if r.startswith("STOP") else st.warning)(r)

def _fmt(value) -> str:
    """Dates as 2026-09-28, everything else as text, so a table column never mixes types."""
    return value.strftime("%Y-%m-%d") if hasattr(value, "strftime") else str(value)


t_profile, t_ident, t_products, t_cases, t_related = st.tabs(
    ["Profile and consents", "Where we know them from", "Products", "Cases and hardship", "Related people"]
)

# ---------------------------------------------------------------------------
with t_profile:
    if prof.empty:
        not_ready_notice("The customer profile", "L1-10 has built gold.c360_customer (make gold)")
    else:
        n_crm = c3.crm_record_count(prof)
        if n_crm > 1:
            st.caption(f"This person has {n_crm} CRM records (a duplicate that was merged); "
                       + ("the golden record keeps the newest value of each field." if len(prof) == 1 else "the newest is shown."))
        left, right = st.columns(2)
        with left:
            st.markdown("**Details**")
            rows = [
                ("Name", c3.display_name(newest.get("first_name"), newest.get("last_name"))),
                ("Date of birth", newest.get("date_of_birth")),
                ("Phone", newest.get("primary_phone_e164")),
                ("Email", newest.get("email")),
                ("City", ", ".join(str(newest[k]) for k in ("city", "province_code") if newest.get(k) is not None)),
                ("Customer since", newest.get("customer_since_date")),
                ("Segment", newest.get("segment")),
            ]
            st.table(pd.DataFrame([(k, _fmt(v)) for k, v in rows if v not in (None, "")], columns=["field", "value"]).set_index("field"))
        with right:
            st.markdown("**Contact rules and consents**")

            def _yn(v):
                return "—" if v is None or (isinstance(v, float) and pd.isna(v)) else ("yes" if str(v).lower() in ("true", "1") else "no")

            consent_rows = [
                ("Call", "consent_call"), ("Autodialer", "consent_autodialer"), ("Text message", "consent_sms"),
                ("Email", "consent_email"), ("Push", "consent_push"), ("Letter", "consent_letter"),
                ("Voicemail allowed", "voicemail_permitted"), ("Contact at work", "contact_at_work_permitted"),
                ("Sunday contact", "sunday_contact_permitted"), ("Internal do-not-call", "internal_do_not_call_flag"),
                ("Cease communication", "cease_communication_flag"),
            ]
            st.table(pd.DataFrame([(label, _yn(newest.get(col))) for label, col in consent_rows if col in newest],
                                  columns=["rule", "consented / set"]).set_index("rule"))
            window = [newest.get(k) for k in ("permitted_call_start_local", "permitted_call_end_local")]
            if all(w is not None and not pd.isna(w) for w in window):
                st.caption(f"Permitted call window (customer's local time): {window[0]} to {window[1]}"
                           + (f" · time zone {newest['time_zone']}" if newest.get("time_zone") else ""))
            if newest.get("preferred_channel"):
                st.caption(f"Preferred channel: {newest['preferred_channel']}"
                           + (f" · language: {newest['preferred_language']}" if newest.get("preferred_language") else ""))
            st.caption(f"Source: {newest.get('profile_source', 'curated.customers')}.")

# ---------------------------------------------------------------------------
with t_ident:
    st.markdown("**Every record that is this person**")
    st.caption("Linked by exact keys that agree on date of birth and name, or by a probabilistic match above the "
               "auto-link threshold. Joint holders and relatives are linked, never merged (see Related people).")
    show = ident.rename(columns={
        "source_system": "system", "source_key": "key", "match_method": "method",
        "match_probability": "probability", "linked_by": "how it was linked", "in_crm_extract": "in CRM extract",
    })[["system", "key", "method", "probability", "how it was linked", "in CRM extract"]]
    st.dataframe(show, hide_index=True, use_container_width=True,
                 column_config={"probability": st.column_config.NumberColumn(format="%.2f")})
    st.caption("Source: gold.identity_links (clustering pass " + ", ".join(sorted(ident["link_pass"].unique())) + ")."
               if "link_pass" in ident else "Source: gold.identity_links.")

# ---------------------------------------------------------------------------
with t_products:
    if accts.empty:
        st.info("No cards, loans or deposit accounts are linked to this customer.")
    else:
        counts = accts["kind"].value_counts()
        st.write(" · ".join(f"**{n}** {k}{'s' if n != 1 else ''}" for k, n in counts.items()))
        st.dataframe(accts, hide_index=True, use_container_width=True)
        st.caption("Source: curated.card_accounts, curated.loan_accounts, curated.deposit_accounts, "
                   "joined through the identity links.")

# ---------------------------------------------------------------------------
with t_cases:
    visible = protect(cases, role, user)
    for _, case in visible.iterrows():
        label = f"Case {case['case_id']} · {case.get('action')} — {dec.ACTIONS.get(case.get('action'), '')}"
        with st.expander(label, expanded=len(visible) == 1):
            st.write(case.get("reason_summary") or "")
            bits = []
            if pd.notna(case.get("channel")):
                bits.append(f"via {case['channel']}")
            if pd.notna(case.get("approver_level")):
                bits.append(f"needs {str(case['approver_level']).replace('_', ' ')} approval")
            if pd.notna(case.get("route_to")):
                bits.append(f"routed to {str(case['route_to']).replace('_', ' ')}")
            if bits:
                st.caption(" · ".join(bits))
            if pd.notna(case.get("decision")):
                st.info(f"Decided: **{case['decision']}** by {case['decided_by']}.")
            else:
                ui.open_case_in_queue(case["case_id"], key=f"c360_decide_{case['case_id']}")
            r = radar[radar["case_id"] == case["case_id"]]
            if len(r):
                r = r.iloc[0]
                if r["hardship_level"] in ("possible", "clear") or r["signal_conflict"]:
                    st.markdown(f"**Hardship: {r['hardship_level']}**")
                    if r["signal_conflict"]:
                        st.warning(rd.CONFLICT_TEXT.get(r["conflict_type"], "The two signals disagree."))
                    l, rr = st.columns(2)
                    with l:
                        st.markdown("What they said")
                        for line in rd.describe_said(r):
                            st.markdown(f"- {line}")
                        said = [i for i in (list(r["evidence_ids"]) if r["evidence_ids"] is not None else [])
                                if str(i).startswith(("call:", "note:", "contact:", "case:"))]
                        for line in rd.describe_evidence(said):
                            st.caption(f"Evidence: {line}")
                    with rr:
                        st.markdown("What their money shows")
                        for line in rd.describe_money(r):
                            st.markdown(f"- {line}")

# ---------------------------------------------------------------------------
with t_related:
    if rels.empty:
        st.info("No joint holders, co-borrowers or likely relatives are linked to this customer.")
    else:
        st.caption("These are other people. They are linked to this customer, not merged with them; only keys "
                   "are shown, never their personal details.")
        nice = rels.assign(relationship=rels["relationship"].str.replace("_", " "))
        counts = nice["relationship"].value_counts()
        st.write(" · ".join(f"**{n}** {k}" for k, n in counts.items()))
        st.dataframe(
            nice.rename(columns={"related_source_system": "system", "related_source_key": "key",
                                 "other_golden_id": "their golden ID"}),
            hide_index=True, use_container_width=True,
        )
