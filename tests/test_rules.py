"""L4-01 rules engine: early exits, guardrails and hardship eligibility."""
from decisioning.optimise import decide
from decisioning.rules import evaluate

PROGRAMMES = [
    {"program_id": "HP-CARD-MIN", "version": "2026.1", "program_name": "Reduced minimum payment",
     "product_types": '["card"]', "policy_section": "§4.2", "description": "x", "min_hardship_level": "possible",
     "max_dpd": 90, "excludes_insolvency": True, "excludes_broken_plan_90d": True,
     "requires_income_evidence": False, "approver_level": "agent"},
    {"program_id": "HP-CARD-FPP", "version": "2026.1", "program_name": "Fixed payment plan",
     "product_types": '["card"]', "policy_section": "§4.2", "description": "x", "min_hardship_level": "clear",
     "max_dpd": 150, "excludes_insolvency": True, "excludes_broken_plan_90d": True,
     "requires_income_evidence": True, "approver_level": "hardship_specialist"},
]


def ctx(**kw):
    base = {"case_id": "CS-1", "primary_product": "card", "current_dpd": 20, "total_overdue": 500.0,
            "consent_call": "true", "consent_sms": "true", "consent_email": "true", "consent_push": "false",
            "contact_cap_7d": 3, "contacts_last_7d": 0, "hardship_level": "none"}
    base.update(kw)
    return base


def test_open_dispute_exits_to_a6():
    r = evaluate(ctx(dispute_flag="true", dispute_status="open"), PROGRAMMES)
    assert r.early_exit == "A6" and r.allowed_actions() == ["A6"]


def test_resolved_dispute_does_not_exit():
    assert evaluate(ctx(dispute_flag="true", dispute_status="resolved_bank"), PROGRAMMES).early_exit is None


def test_insolvency_stops_all_contact():
    r = evaluate(ctx(insolvency_hold_flag="true"), PROGRAMMES)
    assert r.early_exit == "A0" and r.route_to == "insolvency_specialist"


def test_cease_communication_blocks_calls_texts_emails_but_not_letters():
    r = evaluate(ctx(cease_communication_flag="true"), PROGRAMMES)
    assert {"A1", "A2", "A5"} <= set(r.blocked)
    assert r.channels == ["letter"]


def test_national_dncl_does_not_block_collection_calls():
    # POL-COLL-001 §5.3: DNCL is for telemarketing only.
    r = evaluate(ctx(national_dncl_flag="true"), PROGRAMMES)
    assert "A2" not in r.blocked and "call" in r.channels


def test_internal_do_not_call_blocks_calls_only():
    r = evaluate(ctx(internal_do_not_call_flag="true"), PROGRAMMES)
    assert r.blocked.get("A2") == "R-NO-CALL" and "A1" not in r.blocked


def test_contact_cap_reached_blocks_outbound_contact():
    r = evaluate(ctx(contacts_last_7d=3), PROGRAMMES)
    assert all(r.blocked.get(a) == "R-CAP" for a in ("A1", "A2"))


def test_hardship_eligibility_respects_level_and_dpd():
    possible = evaluate(ctx(hardship_level="possible"), PROGRAMMES)
    assert [p["program_id"] for p in possible.programmes] == ["HP-CARD-MIN"]
    clear = evaluate(ctx(hardship_level="clear", current_dpd=120), PROGRAMMES)
    assert [p["program_id"] for p in clear.programmes] == ["HP-CARD-FPP"]
    none = evaluate(ctx(hardship_level="none"), PROGRAMMES)
    assert none.programmes == [] and none.blocked.get("A4") == "R-NO-PROGRAMME"


def test_hardship_forces_hardship_programme_with_reason():
    c = ctx(hardship_level="possible")
    d = decide(c, evaluate(c, PROGRAMMES), p_cure=0.9)
    assert d.action == "A4" and "HP-CARD-MIN" in d.why and d.runner_up


def test_hardship_without_programme_goes_to_a_person():
    c = ctx(hardship_level="clear", primary_product="mortgage")
    d = decide(c, evaluate(c, PROGRAMMES), p_cure=0.3)
    assert d.action == "A0" and d.route_to == "hardship_specialist"


def test_likely_self_cure_waits():
    c = ctx()
    assert decide(c, evaluate(c, PROGRAMMES), p_cure=0.95).action == "A0"


def test_vulnerability_routes_but_never_changes_the_action():
    a = ctx()
    b = ctx(vulnerability_flag="true")
    da = decide(a, evaluate(a, PROGRAMMES), p_cure=0.5)
    db = decide(b, evaluate(b, PROGRAMMES), p_cure=0.5)
    assert da.action == db.action and db.route_to == "vulnerable_certified_agent"


def test_at_the_cap_a_hardship_offer_goes_by_letter():
    c = ctx(contacts_last_7d=3, hardship_level="possible")
    d = decide(c, evaluate(c, PROGRAMMES), p_cure=0.4)
    assert d.action == "A4" and d.channel == "letter"


def test_broken_promise_does_not_block_hardship_but_broken_plan_does():
    assert evaluate(ctx(hardship_level="possible", ptp_broken_90d=2), PROGRAMMES).programmes
    assert not evaluate(ctx(hardship_level="possible", plan_behind=True), PROGRAMMES).programmes
