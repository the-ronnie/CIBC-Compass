"""L4-05 — plain-English explanations for every recommendation.

Model reasons: LightGBM's exact TreeSHAP contributions (`pred_contrib=True`,
same numbers the `shap` package returns for tree models) → the top 3 features
by absolute contribution → the feature's `reason` template from
features/registry.yaml, filled with the stored value, plus whether it pushed
the cure probability up or down. Same shape as model_scores.top_reason_*.

Nothing here invents facts: every sentence is a registry template filled with
a stored feature value or a rule's reason text.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from features.registry import load_registry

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


def top_reasons(booster, X: pd.DataFrame, raw: pd.DataFrame, k: int = 3, num_iteration=None) -> list[list[dict]]:
    """For each row: the k largest |contribution| features as reason dicts."""
    contrib = booster.predict(X, pred_contrib=True, num_iteration=num_iteration)
    contrib = np.asarray(contrib)[:, :-1]  # last column is the bias term
    names = list(X.columns)
    out = []
    for i in range(contrib.shape[0]):
        order = np.argsort(-np.abs(contrib[i]))[:k]
        row = []
        for j in order:
            name = names[j]
            value = raw.iloc[i][name]
            row.append(
                {
                    "code": name,
                    "contribution": round(float(contrib[i, j]), 4),
                    "value": None if value is None or (isinstance(value, float) and math.isnan(value)) else value,
                    "text": reason_sentence(name, value, float(contrib[i, j])),
                }
            )
        out.append(row)
    return out
