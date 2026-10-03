"""Drivers tool — L2-10. Explains WHY a rate metric changed between two periods.

For a dimension (queue, product, province, site...) the change in the overall rate splits exactly into
    rate effect  = sum_g avg_weight_g * (rate_b_g - rate_a_g)     groups got better or worse
    mix effect   = sum_g (weight_b_g - weight_a_g) * avg_rate_g   the portfolio shifted between groups
with weights = each group's share of the denominator and averages over the two periods, so
    rate effect + mix effect == overall_b - overall_a   (checked in tests/test_drivers.py).
Roll rate is split first by product (its natural dimension); other metrics try every dimension the
semantic layer defines and rank dimensions by how much of the change they explain.
"""

from __future__ import annotations

import pandas as pd

from insight import guard
from insight.compiler import PlanError, compile_plan, load_metrics


def decompose(a: pd.DataFrame, b: pd.DataFrame, dim: str, rate: str, weight: str) -> pd.DataFrame:
    """Per-group rate and mix effects. `a`/`b` hold columns [dim, rate, weight] for each period."""
    m = a[[dim, rate, weight]].merge(b[[dim, rate, weight]], on=dim, how="outer", suffixes=("_a", "_b"))
    wa, wb = m[f"{weight}_a"].fillna(0), m[f"{weight}_b"].fillna(0)
    ra, rb = m[f"{rate}_a"], m[f"{rate}_b"]
    # a group absent in one period carries zero weight there; use the other period's rate on both sides
    ra, rb = ra.fillna(rb), rb.fillna(ra)
    sa, sb = wa / wa.sum(), wb / wb.sum()
    out = pd.DataFrame({
        dim: m[dim], "rate_a": ra, "rate_b": rb, "share_a": sa, "share_b": sb,
        "rate_effect": (sa + sb) / 2 * (rb - ra),
        "mix_effect": (sb - sa) * (ra + rb) / 2,
    })
    out["total_effect"] = out["rate_effect"] + out["mix_effect"]
    return out.sort_values("total_effect", key=lambda s: s.abs(), ascending=False).reset_index(drop=True)


def overall(df: pd.DataFrame, rate: str, weight: str) -> float:
    return float((df[rate] * df[weight]).sum() / df[weight].sum())


def explain_change(con, role: str, metric: str, period_a: dict, period_b: dict, dims: list[str] | None = None,
                   filters: dict | None = None) -> dict:
    """period_x: {"start","end"} for window metrics, or {"params": {...}} (roll rate month-end pairs).
    Returns {"overall_a","overall_b","change","dims": {dim: {"rate_effect","mix_effect","table"}}, "ranking": [...]}"""
    spec = load_metrics()["metrics"][metric]
    special = spec.get("special")
    if special not in (None, "roll_rate"):
        raise PlanError(f"Drivers are only available for rate metrics with groups; {spec['name']} is not.")
    if special == "roll_rate":
        dims = ["product"]
        rate_col, weight_col = "roll_rate_pct", "accounts"
    else:
        rate_col, weight_col = spec["measure_alias"], spec["count_alias"]
        skip = {"month", "day", "hour", "contact_hour_local", "prior_broken", *spec.get("driver_exclude_dims", [])}
        dims = [d for d in (dims or spec["dims"]) if d not in skip]

    def run(period: dict, dim: str) -> pd.DataFrame:
        plan = {"metric": metric, "group_by": [dim], "filters": filters or {}, **period}
        df, _ = guard.run(con, compile_plan(plan).sql, role)
        if special == "roll_rate":
            df = df.rename(columns={"product_type": "product"})
        return df

    result = {"dims": {}, "ranking": []}
    for dim in dims:
        try:
            a, b = run(period_a, dim), run(period_b, dim)
        except Exception:
            continue
        if a.empty or b.empty or dim not in a.columns:
            continue
        a, b = a.dropna(subset=[rate_col]), b.dropna(subset=[rate_col])
        t = decompose(a, b, dim, rate_col, weight_col)
        result["dims"][dim] = {"rate_effect": float(t["rate_effect"].sum()), "mix_effect": float(t["mix_effect"].sum()), "table": t}
        result["overall_a"], result["overall_b"] = overall(a, rate_col, weight_col), overall(b, rate_col, weight_col)
    if result["dims"]:
        result["change"] = result["overall_b"] - result["overall_a"]
        # a dimension "explains" the change when its largest single group effect is large relative to the change
        result["ranking"] = sorted(
            result["dims"], key=lambda d: float(result["dims"][d]["table"]["total_effect"].abs().max()), reverse=True)
    return result
