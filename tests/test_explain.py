"""L4-05 explanation fact-check: the LLM may only restate stored facts."""
from decisioning.explain import fact_check, polish, reason_sentence

FACTS = {
    "recommended_action": "Offer a hardship programme",
    "why": "Hardship is clear; Reduced minimum payment (HP-CARD-MIN, POL-COLL-004 §4.2) fits this card case.",
    "model_reasons": ["Payroll changed by -48% versus the previous three months — lowers the chance of curing on its own"],
    "rules_applied": [],
    "programme": "Reduced minimum payment (HP-CARD-MIN, POL-COLL-004 §4.2)",
    "runner_up": "Digital reminder with payment link was next, but policy puts 'Offer a hardship programme' first here.",
}


def test_faithful_text_passes():
    ok, why = fact_check(
        "Offer the reduced minimum payment programme (HP-CARD-MIN) because hardship is clear. "
        "Payroll fell by 48% versus the previous three months.", FACTS)
    assert ok, why


def test_invented_number_is_rejected():
    ok, why = fact_check("Offer the hardship programme. The customer can pay $250 next Friday.", FACTS)
    assert not ok and "250" in why


def test_protected_ground_word_is_rejected():
    ok, why = fact_check("Offer the hardship programme. As a single mother she needs help.", FACTS)
    ok2, _ = fact_check("Offer the hardship programme because the customer is elderly.", FACTS)
    assert not ok2


def test_template_fallback_without_llm():
    rec = {"reason_summary": "Recommended: Wait.", "action_name": "Wait", "action_why": "x"}
    out = polish(rec, use_llm=False)
    assert out["source"] == "template" and out["text"] == "Recommended: Wait."


def test_reason_sentence_states_direction():
    assert "raises" in reason_sentence("ptp_kept_12m", 2, 0.3)
    assert "lowers" in reason_sentence("ptp_kept_12m", 2, -0.3)
