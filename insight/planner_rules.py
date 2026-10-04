"""Deterministic fallback planner — used only when the LLM planner is unavailable (quota, outage).

Turns a metric question into the same JSON plan the LLM planner returns, using synonyms from the semantic
layer, "by <dimension>" phrases, month / year / quarter windows and a few keywords (randomised, today).
It covers the common shapes (metric + breakdown + period); anything it cannot place returns None, and
the caller then reports that the question could not be planned instead of guessing.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from insight.compiler import DIM_ALIASES, SNAPSHOT_DEFAULT, load_metrics

_MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
_MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
_SNAP = date.fromisoformat(SNAPSHOT_DEFAULT)

_PHRASE_DIMS = {
    "hour of day": "contact_hour_local", "local hour": "contact_hour_local", "hour": "contact_hour_local",
    "agent site": "site", "site": "site", "province": "province", "product": "product", "queue": "queue",
    "bucket": "bucket", "current bucket": "bucket", "channel": "channel", "day of week": "day_of_week",
    "test cell": "test_cell", "strategy": "strategy", "team": "team", "month": "month",
}


def _month_window(year: int, month: int) -> tuple[str, str]:
    last = calendar.monthrange(year, month)[1]
    end = min(date(year, month, last), _SNAP)
    return date(year, month, 1).isoformat(), end.isoformat()


def _window(q: str) -> tuple[str | None, str | None]:
    ql = q.lower()
    m = re.search(r"\b(\d+)\s+months?\s+to\s+(\d{1,2})\s+(\w+)\s+(\d{4})", ql)
    if m and m.group(3)[:3] in {k[:3] for k in _MONTHS}:
        end = date(int(m.group(4)), _MONTHS[m.group(3)[:3]], int(m.group(2)))
        n = int(m.group(1))
        start = date(end.year - n // 12, end.month, end.day) if n % 12 == 0 else end - timedelta(days=round(30.4375 * n))
        return start.isoformat(), end.isoformat()
    m = re.search(rf"\b({'|'.join(_MONTHS)})\w*\s*(?:-|to|through)\s*({'|'.join(_MONTHS)})\w*\s+(\d{{4}})", ql)
    if m:
        y = int(m.group(3))
        return _month_window(y, _MONTHS[m.group(1)])[0], _month_window(y, _MONTHS[m.group(2)])[1]
    m = re.search(rf"\b({'|'.join(_MONTHS)})\w*\s+(\d{{4}})", ql)
    if m:
        return _month_window(int(m.group(2)), _MONTHS[m.group(1)])
    m = re.search(r"\b(\d+)\s+months?\s+to\s+(\d{1,2})\s+(\w+)\s+(\d{4})", ql)
    if m and m.group(3)[:3] in {k[:3] for k in _MONTHS}:
        end = date(int(m.group(4)), _MONTHS[m.group(3)[:3]], int(m.group(2)))
        start = date(end.year - int(m.group(1)) // 12, end.month, end.day) if int(m.group(1)) % 12 == 0 else end - timedelta(days=30 * int(m.group(1)))
        return start.isoformat(), end.isoformat()
    m = re.search(r"\b(?:in|during|for|of)\s+(20\d{2})\b", ql)
    if m:
        y = int(m.group(1))
        return f"{y}-01-01", min(date(y, 12, 31), _SNAP).isoformat()
    m = re.search(r"\blast\s+(\d+)\s+months?\b", ql)
    if m:
        return (_SNAP - timedelta(days=30 * int(m.group(1)))).isoformat(), SNAPSHOT_DEFAULT
    return None, None


def _find_metric(q: str) -> str | None:
    ql = re.sub(r"[-_]", " ", q.lower())
    best, best_len = None, 0
    for mid, spec in load_metrics()["metrics"].items():
        for name in [spec["name"], mid.replace("_", " "), *spec.get("synonyms", [])]:
            n = re.sub(r"[-_]", " ", name.lower())
            if len(n) > 4 and n in ql and len(n) > best_len:
                best, best_len = mid, len(n)
    if best is None or best == "average_dpd":
        if re.search(r"share of .*accounts.*(?:past due|delinquen)|accounts .*(?:\d+|one) or more days past due", ql):
            return "delinquency_rate"
    return best


def plan_metric_rules(question: str) -> dict | None:
    mid = _find_metric(question)
    if not mid:
        return None
    spec = load_metrics()["metrics"][mid]
    ql = question.lower()
    plan: dict = {"metric": mid, "understood_as": "Interpreted by the rule-based planner because the LLM planner was not reachable."}

    by = re.findall(r"\bby\s+(?:the\s+|customer\s+|agent\s+)?([a-z ]+?)(?=\s+(?:for|in|during|last|today|among|between|from|and)\b|[?.,]|$)", ql)
    dims = []
    for phrase in by:
        phrase = phrase.strip()
        key = _PHRASE_DIMS.get(phrase) or DIM_ALIASES.get(phrase.replace(" ", "_"))
        if not key:  # longest known phrase contained in the text ("local hour of day" -> hour)
            for known in sorted(_PHRASE_DIMS, key=len, reverse=True):
                if re.search(rf"\b{re.escape(known)}\b", phrase):
                    key = _PHRASE_DIMS[known]
                    break
        if key and key not in dims:
            dims.append(key)
    if re.search(r"previously broken|prior(?:ly)? broken|number of broken", ql) and "prior_broken" in spec.get("dims", {}):
        dims.append("prior_broken")
    if dims:
        plan["group_by"] = dims
    start, end = _window(question)
    if re.search(r"\bchampion\b|\bchallenger", ql) and "test_cell" in spec.get("dims", {}):
        plan["group_by"] = ["test_cell"]
        plan["filters"] = {"randomised": True, "test_cell": ["champion", "challenger_A", "challenger_B"]}
    if spec.get("special") == "roll_rate":
        ends = [date(int(y), _MONTHS[m[:3]], calendar.monthrange(int(y), _MONTHS[m[:3]])[1])
                for m, y in re.findall(rf"end of ({'|'.join(_MONTHS)})\w*\s+(\d{{4}})", ql)]
        bucket = re.search(r"(\d+-\d+|\d+\+)\s*days", ql)
        if len(ends) >= 2:
            plan["params"] = {"from_bucket": bucket.group(1) if bucket else "1-30",
                              "start_month_end": ends[0].isoformat(), "end_month_end": ends[1].isoformat()}
        start = end = None
    if spec.get("special") == "delinquency":
        plan["params"] = {"domain": "loan" if "loan" in ql else "card"}
    elif start:
        plan["start"], plan["end"] = start, end
    if ("randomis" in ql or "randomiz" in ql) and "randomised" not in plan.get("filters", {}):
        plan["filters"] = {**plan.get("filters", {}), "randomised": True}
    return plan
