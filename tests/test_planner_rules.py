"""Rule-based fallback planner (used when the LLM is unavailable): plans compile, windows and dims are right."""
import pytest

from insight.compiler import compile_plan
from insight.planner_rules import plan_metric_rules


@pytest.mark.parametrize(
    "q,metric,group,start,end",
    [
        ("What was the promise-kept rate for promises due in August 2026?", "promise_kept_rate", None, "2026-08-01", "2026-08-31"),
        ("What is the average days past due of open cases by queue?", "average_dpd", ["queue"], None, None),
        ("What was the right-party contact rate on outbound calls in September 2026, by local hour of day?", "rpc_rate", ["contact_hour_local"], "2026-09-01", "2026-09-28"),
        ("What is the hardship rate of cases opened in 2026, by primary product?", "hardship_rate", ["product"], "2026-01-01", "2026-09-28"),
        ("How many card and loan accounts were charged off in the 12 months to 28 September 2026, by product?", "write_off_rate", ["product"], "2025-09-28", "2026-09-28"),
        ("How many outbound contact attempts did open cases receive, on average, by current bucket?", "contact_attempts_per_case", ["bucket"], None, None),
    ],
)
def test_common_shapes(q, metric, group, start, end):
    p = plan_metric_rules(q)
    assert p["metric"] == metric and p.get("group_by") == group and p.get("start") == start and p.get("end") == end
    assert compile_plan(p).sql  # and it compiles


def test_roll_rate_dates_and_bucket():
    p = plan_metric_rules("Of accounts that were 1-30 days past due at the end of March 2026, what share had rolled to a worse bucket by the end of June 2026, by product?")
    assert p["params"] == {"from_bucket": "1-30", "start_month_end": "2026-03-31", "end_month_end": "2026-06-30"}


def test_champion_vs_challengers_uses_randomised_cases():
    p = plan_metric_rules("Among randomised cases, compare the promise-kept rate of the champion strategy with challenger_A and challenger_B.")
    assert p["group_by"] == ["test_cell"] and p["filters"]["randomised"] is True


def test_unplaceable_question_returns_none():
    assert plan_metric_rules("What colour is the logo?") is None


def test_rule_planner_note_does_not_trigger_the_cannot_cover_fallthrough():
    """Regression: the note 'LLM planner unavailable' once matched the 'plan cannot cover the question' check,
    sending every metric question to the SQL writer (and refusing it) when the LLM was down."""
    import re

    p = plan_metric_rules("What is the average days past due of open cases by queue?")
    note = p["understood_as"]
    pattern = (r"dimension .{0,40}(?:not available|unavailable)|cannot (?:be )?(?:cover|compile|answer)|can't (?:cover|answer)|"
               r"not supported|not a dimension|not available in")
    assert not re.search(pattern, note, re.I)
