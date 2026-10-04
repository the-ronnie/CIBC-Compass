"""Compiler + answer-check tests (L2-05 / L2-07): pure functions, no database, no LLM."""
import pandas as pd
import pytest

from insight import guard
from insight.answer import numbers_match_rows
from insight.compiler import PlanError, compile_plan, load_metrics, metric_catalogue


def test_every_certified_metric_has_a_compilable_default_plan():
    plans = {
        "roll_rate": {"params": {"start_month_end": "2026-03-31", "end_month_end": "2026-06-30"}},
        "write_off_rate": {"start": "2025-09-28", "end": "2026-09-28"},
    }
    for mid in load_metrics()["metrics"]:
        c = compile_plan({"metric": mid, **plans.get(mid, {})})
        assert c.sql.upper().startswith(("SELECT", "WITH")), mid
        assert guard.check(c.sql, "analyst").ok, f"guard rejects compiled SQL for {mid}"


def test_catalogue_covers_the_fifteen_certified_metrics():
    ids = {m["metric"] for m in metric_catalogue()}
    assert {"cure_rate", "roll_rate", "promise_kept_rate", "broken_promise_rate", "rpc_rate", "ptp_rate",
            "cost_per_contact", "cost_per_rpc", "collected_amount", "hardship_rate", "delinquency_rate",
            "write_off_rate", "average_dpd", "contact_attempts_per_case", "payroll_delay_share"} <= ids


def test_rate_metrics_exclude_unresolved_promises_and_use_channel_v2():
    kept = compile_plan({"metric": "promise_kept_rate"}).sql
    assert "'kept', 'partially_kept', 'broken'" in kept
    rpc = compile_plan({"metric": "rpc_rate", "group_by": ["contact_hour_local"]}).sql
    assert "coalesce(h.channel_v2, h.channel)" in rpc and "outbound" in rpc


def test_cure_rate_reports_the_unfiltered_figure_too():
    c = compile_plan({"metric": "cure_rate", "start": "2026-07-01", "end": "2026-07-31"})
    assert "insolvency_hold_flag" in c.sql and c.alt_sql and "insolvency_hold_flag" not in c.alt_sql


@pytest.mark.parametrize(
    "plan",
    [
        {"metric": "nope"},
        {"metric": "cure_rate", "group_by": ["gender"]},
        {"metric": "cure_rate", "start": "July 2026"},
        {"metric": "cure_rate", "filters": {"product": "x'; DROP TABLE t; --"}},
        {"metric": "cure_rate", "order_by": "case_open_date"},
        {"metric": "roll_rate", "params": {"from_bucket": "7-9", "start_month_end": "2026-03-31", "end_month_end": "2026-06-30"}},
    ],
)
def test_bad_plans_raise_plan_error(plan):
    with pytest.raises(PlanError):
        compile_plan(plan)


def test_numbers_must_exist_in_rows():
    df = pd.DataFrame({"queue": ["early_stage", "late_stage"], "avg_dpd": [14.5, 126.2], "open_cases": [30922, 11017]})
    assert numbers_match_rows("Late stage averages 126.2 days past due over 11,017 cases.", df)
    assert not numbers_match_rows("Late stage averages 130 days past due.", df)
    assert numbers_match_rows("As of 2026-09-28 there are 2 queues.", df)


@pytest.mark.parametrize(
    "text",
    [
        "As of 28 Sep 2026 mortgage is highest at 58.3% and auto_loan lowest at 12.92%.",
        "As of September 28, 2026 mortgage is highest at 58.3%.",
        "Between 15 and 22 September 2026 there were 4544 cases.",
    ],
)
def test_calendar_dates_in_a_summary_are_not_data_values(text):
    df = pd.DataFrame({"product": ["auto_loan", "mortgage"], "rate": [12.92, 58.3], "cases": [4544, 681]})
    assert numbers_match_rows(text, df)


def test_string_filters_are_case_insensitive():
    sql = compile_plan({"metric": "cost_per_contact", "filters": {"channel": "SMS"}}).sql
    assert "lower(CAST(coalesce(h.channel_v2, h.channel) AS VARCHAR)) = lower('SMS')" in sql


def test_cure_rate_by_queue_warns_it_is_a_current_value():
    c = compile_plan({"metric": "cure_rate", "group_by": ["queue"]})
    assert any("CURRENT queue" in x for x in c.caveats)


def test_bucket_labels_are_not_negative_numbers():
    df = pd.DataFrame({"current_bucket": ["1-30", "31-60"], "open_cases": [33639, 25389]})
    assert numbers_match_rows("The 1-30 bucket has 33,639 open cases and 31-60 has 25,389.", df)
    assert not numbers_match_rows("The 1-30 bucket has 40,000 open cases.", df)


def test_our_model_wording_selects_compass_tables(monkeypatch):
    from insight import router

    monkeypatch.setattr(router, "table_blurbs", lambda: {"model_scores": "x", "gold.nba_recommendations": "y", "gold.compass_model_scores": "z", "collections_cases": "c"})
    t = router._prefer_compass_tables("What is the average predicted cure probability by bucket in our model scores?", ["model_scores", "collections_cases"])
    assert "gold.compass_model_scores" in t and "model_scores" not in t
    t2 = router._prefer_compass_tables("What are the incumbent model scores by bucket?", ["model_scores"])
    assert t2 == ["model_scores"]


def test_document_and_incident_ids_are_not_data_values():
    df = pd.DataFrame({"day": ["2026-09-23", "2026-09-24"], "calls": [6088, 6252]})
    assert numbers_match_rows("Calls fell to 6,088 and 6,252 because of incident INC-0923 (see IR-2026-0923, POL-COLL-004).", df)
    assert not numbers_match_rows("Calls fell to 3,044 (IR-2026-0923).", df)
