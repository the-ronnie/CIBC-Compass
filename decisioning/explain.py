"""L4-05 — plain-English explanations for every recommendation.

Model reasons: exact TreeSHAP contributions from `shap.TreeExplainer` (identical
to LightGBM's `pred_contrib=True`, 3x faster) → the top 3 features
by absolute contribution → the feature's `reason` template from
features/registry.yaml, filled with the stored value, plus whether it pushed
the cure probability up or down. Same shape as model_scores.top_reason_*.

Nothing here invents facts: every sentence is a registry template filled with
a stored feature value or a rule's reason text.
"""

from __future__ import annotations

import json
import math
import re
import warnings

import numpy as np
import pandas as pd

from features.registry import load_registry

warnings.filterwarnings("ignore", message="LightGBM binary classifier")

_TEMPLATES = {f.name: f.reason for g in load_registry() for f in g.features}
_LABELS = {
    "returned_pad": "a returned pre-authorised debit",
    "missed_payment": "a missed payment",
    "overlimit": "being over the credit limit",
    "manual": "a manual referral",
    "personal_loan": "personal loan",
    "auto_loan": "auto loan",
    "loc": "line of credit",
}


def _fmt_value(name: str, value) -> dict:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return {"value": "unknown", "value_pct": "an unknown share"}
    if isinstance(value, str):
        return {"value": _LABELS.get(value, value.replace("_", " ")), "value_pct": value}
    v = float(value)
    as_int = f"{v:,.0f}"
    return {"value": as_int if abs(v) >= 10 or v == int(v) else f"{v:,.2f}", "value_pct": f"{v * 100:.0f}%"}


def reason_sentence(name: str, value, contribution: float) -> str:
    tmpl = _TEMPLATES.get(name, name.replace("_", " ") + " = {value}")
    text = tmpl.format(**_fmt_value(name, value))
    direction = "raises" if contribution > 0 else "lowers"
    return f"{text} — {direction} the chance of curing on its own"


_EXPLAINERS: dict[int, object] = {}


def _explainer(booster):
    import shap

    key = id(booster)
    if key not in _EXPLAINERS:
        _EXPLAINERS[key] = shap.TreeExplainer(booster)
    return _EXPLAINERS[key]


def top_reasons(booster, X: pd.DataFrame, raw: pd.DataFrame, k: int = 3, num_iteration=None) -> list[list[dict]]:
    """For each row: the k largest |contribution| features as reason dicts."""
    contrib = _explainer(booster).shap_values(X)
    contrib = np.asarray(contrib[1] if isinstance(contrib, list) else contrib)
    names = list(X.columns)
    values = raw[names].to_numpy(dtype=object)
    order = np.argsort(-np.abs(contrib), axis=1)[:, :k]
    out = []
    for i in range(contrib.shape[0]):
        row = []
        for j in order[i]:
            name, value, c = names[j], values[i, j], float(contrib[i, j])
            missing = value is None or (isinstance(value, float) and math.isnan(value)) or value is pd.NA
            row.append(
                {
                    "code": name,
                    "contribution": round(c, 4),
                    "value": None if missing else value,
                    "text": reason_sentence(name, None if missing else value, c),
                }
            )
        out.append(row)
    return out


# --- LLM polish with fact-check (L4-05) -------------------------------------

POLISH_PROMPT, POLISH_VERSION = "explanation_polish", 1
_NUM = re.compile(r"\$?-?\d[\d,]*(?:\.\d+)?%?")
_BANNED = re.compile(
    r"\b(gender|male|female|woman|man|married|divorced|widow\w*|husband|wife|pregnan\w*|religio\w*|ethnic\w*|"
    r"race|citizen\w*|immigra\w*|newcomer|disab\w*|age[ds]?|old|young|elderly|senior citizen)\b",
    re.IGNORECASE,
)


def _norm_numbers(text: str) -> set[str]:
    return {n.replace(",", "").replace("$", "").lstrip("-").rstrip("%").rstrip(".") for n in _NUM.findall(text or "")}


def polish_facts(rec: dict) -> dict:
    """The only facts the LLM may use: stored reasons, rules and decision text."""
    reasons = rec.get("top_reasons_json")
    reasons = json.loads(reasons) if isinstance(reasons, str) else (reasons or [])
    guards = rec.get("guardrails_json")
    guards = json.loads(guards) if isinstance(guards, str) else (guards or [])
    prog = rec.get("programme_json")
    prog = json.loads(prog) if isinstance(prog, str) and prog else None
    return {
        "recommended_action": rec.get("action_name"),
        "channel": rec.get("channel"),
        "time_slot": rec.get("time_slot"),
        "why": rec.get("action_why"),
        "model_reasons": [r["text"] for r in reasons],
        "rules_applied": [g["text"] for g in guards],
        "programme": None if not prog else f"{prog['name']} ({prog['program_id']}, {prog['policy_section']})",
        "runner_up": rec.get("runner_up_why"),
    }


def fact_check(text: str, facts: dict) -> tuple[bool, str]:
    """Reject the polished text if it adds any number, a protected-ground word
    that the facts don't contain, or isn't two short sentences."""
    blob = json.dumps(facts, ensure_ascii=False)
    extra = _norm_numbers(text) - _norm_numbers(blob)
    if extra:
        return False, f"numbers not in the facts: {sorted(extra)}"
    for m in _BANNED.finditer(text):
        if m.group(0).lower() not in blob.lower():
            return False, f"protected-ground word not in the facts: {m.group(0)}"
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]
    if not 1 <= len(sentences) <= 3 or len(text.split()) > 80:
        return False, "not two short sentences"
    return True, "ok"


def polish(rec: dict, use_llm: bool = True) -> dict:
    """Two-sentence explanation for the agent. LLM text only if it passes the
    fact-check; otherwise the template (rec['reason_summary']). Never raises."""
    facts = polish_facts(rec)
    template = rec.get("reason_summary") or facts["why"]
    if not use_llm:
        return {"text": template, "source": "template", "check": "llm disabled"}
    try:
        from insight.llm_util import ask_text

        text = ask_text("nba_explanation", POLISH_PROMPT, POLISH_VERSION, {"facts": facts}, tier="light", max_tokens=1024)
    except Exception as e:  # quota, network, no key: the template is always available
        return {"text": template, "source": "template", "check": f"llm unavailable: {str(e)[:120]}"}
    ok, why = fact_check(text, facts)
    if not ok:
        return {"text": template, "source": "template", "check": f"rejected: {why}", "rejected_text": text}
    return {"text": text.strip(), "source": "llm", "check": "passed fact-check"}
