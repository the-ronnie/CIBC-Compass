"""Planner — L2-05. LLM turns a metric question into a JSON plan; the compiler turns the plan into SQL.

The plan is validated by `compiler.compile_plan` (unknown metric / dimension / date -> PlanError),
so a bad plan can never become bad SQL. `understood_as` is shown to the user as editable chips.
"""

from __future__ import annotations

from insight import llm_util
from insight.compiler import SNAPSHOT_DEFAULT, metric_catalogue


def plan_metric(question: str, metric_hint: str | None = None) -> dict:
    try:
        out = llm_util.ask_json(
            "planner",
            "planner",
            1,
            {"question": question, "snapshot_date": SNAPSHOT_DEFAULT, "metric_hint": metric_hint, "catalogue": metric_catalogue()},
            tier="frontier",
            max_tokens=2000,
        )
    except Exception:  # LLM unavailable (quota / outage): deterministic planner for the common shapes
        from insight.planner_rules import plan_metric_rules

        rules = plan_metric_rules(question)
        if rules is None:
            raise
        return rules
    return {k: v for k, v in out.items() if v not in (None, [], {}, "")} | ({"metric": out.get("metric")} if "metric" in out else {})


def plan_drivers(question: str) -> dict:
    return llm_util.ask_json(
        "drivers_planner", "drivers_planner", 1,
        {"question": question, "snapshot_date": SNAPSHOT_DEFAULT, "catalogue": metric_catalogue()},
        tier="frontier", max_tokens=2000,
    )
