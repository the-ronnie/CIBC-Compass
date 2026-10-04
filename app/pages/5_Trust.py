"""Trust page — APP-07 (owner: Divyansh).

What a model-risk reviewer, an auditor or a judge needs to trust the system:
how people use it, whether the guardrails hold, how the models perform and
where they might be unfair, what the features are, how Layer 2 scores on the
benchmark, and what the AI calls cost.

Every section reads its source through app/trust_data.py and fills in by
itself when the owner commits the file or builds the table. Until then it
says what it is waiting for. Nothing here is row-level customer data.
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

from app import trust_data as td

role = role_switcher()
require_page_access(role, "Trust")
is_auditor = bool(load_roles()["roles"][role].get("sees_protected_attributes"))

ui.page_header(
    "Trust",
    ui.who_label(role, load_roles()["roles"], current_user()),
    purpose="How the system behaves, how it was checked, and what it costs. Aggregates only: no customer rows.",
    how_to=[
        "Human review and Guardrails: how often people change the system's mind, and the counts that must stay at zero.",
        "Models and Fairness: model cards, evaluation against the incumbent, and the fairness check (auditor only).",
        "Features: the feature catalogue, the agent-notes classifier and drift since training.",
        "Benchmark, Data and identity, AI usage: the question benchmark, the data contract and gate runs, data quality, "
        "the identity match report, and every AI call with its cost.",
    ],
)

con = get_connection()

tabs = st.tabs(["Human review", "Guardrails", "Models", "Fairness", "Features", "Benchmark", "Data and identity", "AI usage"])
t_review, t_guard, t_models, t_fair, t_features, t_bench, t_data, t_llm = tabs


def _pct(x):
    return "n/a" if x is None else f"{x:.1%}"


# ---------------------------------------------------------------------------
with t_review:
    st.subheader("A person reviews every action")
    st.write(
        "Each recommendation is approved, modified or overridden by an agent, specialist or team lead, "
        "with a reason, before it affects a customer. The reasons are in the audit log and are not shown here."
    )
    hr = td.human_review(con)
    if hr is None or not hr["decisions"]:
        not_ready_notice("Human review statistics", "someone records the first decision on the Case Queue page")
    else:
        c = st.columns(4)
        c[0].metric("Decisions recorded", f"{hr['decisions']:,}")
        c[1].metric("Override rate", _pct(hr["override_rate"]))
        c[2].metric("Modify rate", _pct(hr["modify_rate"]))
        c[3].metric(
            "Queue reviewed",
            _pct(hr["reviewed_share"]),
            help=None if hr["recommendations"] is None else f"of {hr['recommendations']:,} recommendations",
        )
        left, right = st.columns(2)
        with left:
            st.markdown("**Decisions by approval level needed**")
            if len(hr["by_required_level"]):
                st.dataframe(
                    hr["by_required_level"].pivot_table(
                        index="required_level", columns="decision", values="n", fill_value=0
                    ),
                    use_container_width=True,
                )
        with right:
            st.markdown("**What people override to**")
            if len(hr["overrides"]):
                st.dataframe(
                    hr["overrides"].rename(columns={"recommended_action": "system said", "final_action": "person chose", "n": "cases"}),
                    use_container_width=True,
                    hide_index=True,
                )
            else:
                st.caption("No overrides yet.")
        with st.expander("Most recent decisions (no reasons, no customer ids)"):
            st.dataframe(hr["recent"], use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
with t_guard:
    st.subheader("Guardrails must hold")
    snap = td.latest_monitoring(con)
    if snap is None:
        not_ready_notice("The monitoring snapshot", "`python -m decisioning.monitoring` has run (L4-11)")
    else:
        st.caption(f"Snapshot computed {snap.get('computed_at')}")
        for chk in td.guardrail_checks(snap):
            (st.success if chk["ok"] else st.error)(
                f"{'OK' if chk['ok'] else 'BREACH'} · {chk['label']}: **{chk['count']:,}** (must be 0)"
            )
        g = snap.get("guardrails") or {}
        if g.get("existing_cases_already_over_cap"):
            st.caption(
                f"{g['existing_cases_already_over_cap']:,} cases were already over the contact cap before today's "
                "recommendations; the system recommends no further contact on them."
            )
        h = snap.get("hardship") or {}
        c = st.columns(3)
        c[0].metric("Hardship programme offers", f"{h.get('hardship_programme_offers', 0):,}")
        c[1].metric("Sent to a hardship specialist", f"{h.get('hardship_specialist_reviews', 0):,}")
        c[2].metric("Signal conflicts for human review", f"{h.get('contradictions_for_review', 0):,}")
        d1, d2 = st.columns(2)
        with d1:
            st.markdown("**Recommendations by action**")
            st.dataframe(pd.Series(snap.get("recommendations") or {}, name="cases").to_frame(), use_container_width=True)
        with d2:
            st.markdown("**Who has to approve**")
            st.dataframe(pd.Series(snap.get("approver_levels") or {}, name="cases").to_frame(), use_container_width=True)

# ---------------------------------------------------------------------------
with t_models:
    st.subheader("Model cards")
    cards = td.model_cards()
    if cards:
        choice = st.selectbox("Card", list(cards), key="model_card")
        st.markdown(cards[choice])
    else:
        not_ready_notice("Model cards", "L4-10 has written governance/model_cards/")
    st.subheader("Evaluation against the incumbent")
    ev = td.read_text("docs/model_evaluation.md")
    if ev:
        with st.expander("Hold-out evaluation, policy value and business value", expanded=True):
            st.markdown(ev)
    else:
        not_ready_notice("The evaluation", "L4-08 has written docs/model_evaluation.md")

# ---------------------------------------------------------------------------
with t_fair:
    st.subheader("Fairness")
    if not is_auditor:
        st.info(
            "The fairness report compares outcomes across protected groups, so it is visible to the "
            "**Auditor / model risk** role only. Protected attributes are never model inputs or rule inputs."
        )
    else:
        report = td.read_text("governance/fairness_report.md")
        if report:
            st.markdown(report)
        else:
            not_ready_notice("The fairness report", "L4-09 has written governance/fairness_report.md")

# ---------------------------------------------------------------------------
with t_features:
    st.subheader("Feature catalogue")
    cat = td.feature_catalogue(con)
    if cat is None:
        not_ready_notice("The feature catalogue", "`python -m features.catalogue` has run (L3-10)")
    else:
        kinds = ["all"] + sorted(cat["type"].dropna().unique().tolist())
        kind = st.radio("Type", kinds, horizontal=True, key="feature_kind")
        shown = cat if kind == "all" else cat[cat["type"] == kind]
        st.caption(f"{len(shown):,} features · one definition each, used for both training and live scoring")
        st.dataframe(shown, use_container_width=True, hide_index=True)
        text = cat[cat["type"] == "text"]
        if len(text) and text["accuracy_vs_human_labels"].notna().any():
            st.markdown("**Text features: measured against human labels**")
            for _, r in text.drop_duplicates("feature_group").iterrows():
                st.markdown(f"- `{r['feature_group']}` · {r['extractor_or_prompt']}: {r['accuracy_vs_human_labels']}")
    st.subheader("Text features: agent notes")
    note_report = td.read_text("docs/note_classifier_eval.md")
    if note_report:
        st.caption("A small classifier over 760,594 agent notes, measured on the 500 public human labels with "
                   "cross-validation. It feeds the hardship radar and writes no note text.")
        with st.expander("Measured accuracy, confusion matrix and caveats", expanded=False):
            st.markdown(note_report)
    else:
        not_ready_notice("The notes classifier evaluation", "`python -m features.text.notes` has run (L3-06)")
    st.subheader("Drift")
    dr = td.drift(con)
    if dr is None:
        not_ready_notice("Drift (PSI)", "`python -m features.drift` has run (L3-09)")
    else:
        counts = dr["status"].value_counts()
        st.caption("PSI of today's open book against the training data: stable below 0.10, watch below 0.25, shifted above.")
        st.write(" · ".join(f"**{n}** {s}" for s, n in counts.items()))
        st.dataframe(dr.head(15), use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
with t_bench:
    st.subheader("Benchmark (Layer 2)")
    b = td.benchmark_summary()
    if b is None:
        not_ready_notice("The benchmark score", "benchmark/score_dev.py has written benchmark/dev_scores.json (L2-12)")
    else:
        c = st.columns(3)
        c[0].metric("Dev score (own approximation)", f"{b['mean_score']:.1%}")
        c[1].metric("Dev questions", b["dev_questions"])
        c[2].metric("Leave-one-out", "yes" if b.get("leave_one_out") else "no")
        st.warning(
            f"**{b.get('own_approximation_of_rubric', 'Own approximation of the rubric')}.** "
            "The score covers the 'dev' questions whose answers were released, with each question's own gold "
            "answer left out of what the system can see. The hidden test questions are scored by the organisers."
        )
        l, r = st.columns(2)
        with l:
            st.markdown("**By question type**")
            st.dataframe(
                pd.DataFrame(b["by_route"]).T.rename(columns={"mean": "score", "n": "questions"}),
                use_container_width=True,
            )
        with r:
            st.markdown("**By difficulty**")
            st.dataframe(pd.Series(b["by_difficulty"], name="score").to_frame(), use_container_width=True)
        if b.get("weakest"):
            st.markdown("**Weakest answers**")
            st.dataframe(pd.DataFrame(b["weakest"]), use_container_width=True, hide_index=True)

# ---------------------------------------------------------------------------
with t_data:
    st.subheader("Data contract")
    contract = td.contract_yaml()
    if contract:
        st.code(contract, language="yaml")
    else:
        not_ready_notice("The data contract", "GOV-01 has committed governance/data_contract_c360.yaml")
    st.subheader("Contract gate runs")
    gate = td.contract_gate(con)
    if gate is None:
        not_ready_notice("Contract gate runs", "L1-11 has written ops.contract_runs (run `make gold`)")
    else:
        last = gate["latest"]
        rules = gate["rules"]
        passed = int((rules["result"] == "pass").sum()) if rules is not None else None
        g = st.columns(4)
        g[0].metric("Latest build", last["decision_label"])
        g[1].metric("Rules passed", f"{passed} of {len(rules)}" if rules is not None else "—")
        g[2].metric("Rows checked", f"{int(last['rows_checked']):,}" if last["rows_checked"] is not None else "—")
        g[3].metric("Contract version", str(last["contract_version"] or "—"))
        if last["is_demo"]:
            st.caption("The newest run is a demonstration: a build broken on purpose to show the gate blocking it.")
        if last["decision"] in ("published", "published_after_approval"):
            st.success(f"The newest Customer 360 build passed the contract and is live ({last['run_ts']}).")
        elif last["decision"] == "blocked_pending_approval":
            st.warning("The newest build changed the schema and is waiting for a person to approve it. The previous version is still live.")
        else:
            st.error("The newest build failed the contract and was blocked. The previous version is still live: "
                     + (", ".join(last["failed_rules"]) or "no rule listed"))
        if last["explanation"]:
            st.markdown("**Why it was stopped, in plain words**")
            st.write(last["explanation"])
            if last["explanation_source"]:
                st.caption(f"Written by: {last['explanation_source']} (it saw column names and types only, never customer data).")
        if rules is not None:
            st.markdown("**Each rule on the newest build**")
            st.dataframe(rules, use_container_width=True, hide_index=True)
        with st.expander(f"Run history ({len(gate['history'])} runs, {gate['demo_runs']} of them demonstrations)"):
            st.dataframe(gate["history"], use_container_width=True, hide_index=True)
    st.subheader("Data quality report")
    dq = td.read_text("governance/dq_report.md")
    if dq:
        st.markdown(dq)
    else:
        not_ready_notice("The data quality report", "GOV-02 has written governance/dq_report.md")
    st.subheader("Identity matching report")
    match = td.read_text("governance/identity_match_report.md")
    if match:
        st.markdown(match)
    else:
        not_ready_notice("The identity match report", "L1-12 has written governance/identity_match_report.md")

# ---------------------------------------------------------------------------
with t_llm:
    st.subheader("AI usage and cost")
    usage = td.llm_usage(con)
    if usage is None or usage.empty:
        not_ready_notice("The AI call log", "at least one call has gone through llm/gateway.py")
    else:
        total = float(usage["cost_usd"].sum())
        c = st.columns(3)
        c[0].metric("Calls", f"{int(usage['calls'].sum()):,}")
        c[1].metric("Estimated cost", f"${total:,.4f}", help="Estimated from token counts; the free tier bills nothing")
        c[2].metric("Average latency", f"{(usage['avg_latency_ms'] * usage['calls']).sum() / usage['calls'].sum() / 1000:.1f}s")
        st.dataframe(usage, use_container_width=True, hide_index=True)
        st.caption(
            "Every call goes through llm/gateway.py: personal data is masked before it leaves the machine, "
            "the call is logged here with its prompt version, and a budget cap stops spending."
        )

if con is not None:
    con.close()
