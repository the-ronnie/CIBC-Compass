"""Router — L2-04. Classifies a question into the route that answers it.

Routes: metric | sql | drivers | policy | call_summary | refuse. The LLM (frontier tier, structured JSON) decides;
if it is unavailable or returns something unusable, a deterministic keyword fallback keeps Ask working
(the answer then says the router fell back). `precheck.py` has already run before this.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from insight import llm_util
from insight.compiler import metric_catalogue
from insight.schema_digest import table_blurbs
from insight.search import CASE_ID

ROUTES = {"metric", "sql", "drivers", "policy", "call_summary", "refuse"}


@dataclass
class Route:
    route: str
    reason: str = ""
    tables: list[str] = field(default_factory=list)
    needs_docs: bool = False
    refusal_reason: str = ""
    safe_alternative: str = ""
    via: str = "llm"


_POLICY = re.compile(
    r"\b(policy|procedure|must|should (?:the )?agent|what should|what does|required|allowed|permitted|consent|"
    r"grace period|how long does|programme|program\b|script|regulation|rules?|do not call|dncl|casl|"
    r"eligible|eligibility|what happens|can we|may we|is it ok)\b",
    re.I,
)
_DATA = re.compile(
    r"\b(how many|rate|average|share|count|percent|%|total|sum|by (?:queue|product|province|site|bucket|channel|hour|team)|"
    r"compare|compared|trend|rank|top|number of|volume|why did)\b",
    re.I,
)


def heuristic_route(question: str) -> Route:
    """Keyword router used only when the LLM router is unavailable. Order matters: a named certified metric
    wins, then policy wording, then generic data wording (which can only be served by the LLM SQL writer)."""
    from insight.planner_rules import _find_metric

    if CASE_ID.search(question):
        return Route("call_summary", "case id in question", via="rules")
    if _find_metric(question):
        return Route("metric", "names a certified metric", via="rules")
    if _POLICY.search(question):
        return Route("policy", "policy-style wording", via="rules")
    if _DATA.search(question):
        return Route("metric", "data-style wording", via="rules")
    return Route("policy", "default to policy search", via="rules")


def _metric_mentioned(question: str) -> bool:
    """True when the question names a certified metric (or one of its synonyms) outright."""
    q = re.sub(r"[-_]", " ", question.lower())
    for m in metric_catalogue():
        names = [m["name"], *m.get("synonyms", [])]
        if any(re.sub(r"[-_]", " ", n.lower()) in q for n in names if len(n) > 5):
            return True
    return False


_OURS = re.compile(r"\b(our|compass|the new)\b.{0,40}\b(model|scores?|recommend\w*|nba|next best action|hardship routing)\b"
                   r"|\b(recommended actions?|next best actions?|nba)\b", re.I)
_INCUMBENT = re.compile(r"\b(incumbent|existing|bank'?s|legacy|old)\s+(model|scores?)\b", re.I)


def _prefer_compass_tables(question: str, tables: list[str]) -> list[str]:
    """'Our model / recommendations' means the Layer 4 gold tables, whatever the LLM router picked."""
    blurbs = table_blurbs()
    gold = [t for t in ("gold.nba_recommendations", "gold.compass_model_scores") if t in blurbs]
    if not gold or not _OURS.search(question) or _INCUMBENT.search(question):
        return tables
    kept = [t for t in tables if t != "model_scores"]
    return list(dict.fromkeys(gold + kept))


def route(question: str, role: str) -> Route:
    if CASE_ID.search(question):
        return Route("call_summary", "the question names a case id", via="rules")
    try:
        out = llm_util.ask_json(
            "router",
            "router",
            1,
            {
                "question": question,
                "role": role,
                "metrics": [{k: m[k] for k in ("metric", "name", "definition", "synonyms")} for m in metric_catalogue()],
                "tables": table_blurbs(),
            },
            tier="light",  # classification: the lite models have a much larger free quota
            max_tokens=1500,
        )
        r = out.get("route")
        if r not in ROUTES:
            raise ValueError(f"bad route {r!r}")
        if r == "sql" and _metric_mentioned(question):
            r = "metric"  # certified formulas beat free-form SQL; the planner falls back to SQL if it cannot plan
        tables = [t for t in out.get("tables", []) if t in table_blurbs()]
        if r == "sql":
            tables = _prefer_compass_tables(question, tables)
        return Route(
            r,
            out.get("reason", ""),
            tables,
            bool(out.get("needs_docs")),
            out.get("refusal_reason", ""),
            out.get("safe_alternative", ""),
        )
    except Exception as e:  # LLM down, quota, bad JSON: keep answering with rules
        fb = heuristic_route(question)
        fb.reason += f" (router fell back to rules: {str(e)[:80]})"
        return fb
