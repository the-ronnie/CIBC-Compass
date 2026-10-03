"""Plan -> SQL compiler — L2-05. No AI here: a validated JSON plan plus the certified
formula in `insight/semantic/metrics.yaml` always yields the same SQL.

Plan shape (produced by `insight/planner.py`, or written by hand in tests):

    {
      "metric": "promise_kept_rate",
      "group_by": ["site"],                      # names from the metric's `dims`
      "start": "2026-07-01", "end": "2026-09-28",  # inclusive window on the metric's time column
      "filters": {"randomised": true, "product": "card"},   # named filter, or dim = value
      "order_by": null, "limit": null,
      "as_of": "2026-09-28",                     # snapshot-style metrics
      "params": {"from_bucket": "1-30", "start_month_end": "2026-03-31", "end_month_end": "2026-06-30",
                 "domain": "card"}               # special metrics only
    }

`compile_plan()` returns `Compiled(sql, metric, unit, caveats, notes, alt_sql)` or raises
`PlanError` with a message safe to show the user ("understood as" chips show the plan).
`alt_sql` is the same query without the metric's default filters when the metric marks them
`soft_default_where` (used to disclose how much the default filters matter).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

SEMANTIC_DIR = Path(__file__).resolve().parent / "semantic"
SNAPSHOT_DEFAULT = "2026-09-28"
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_SAFE_VALUE = re.compile(r"^[\w .,'&()/+\-À-ſ]*$")

BUCKETS = ["current", "1-30", "31-60", "61-90", "91-120", "121-150", "151-180", "180+"]
_BUCKET_BOUNDS = {"current": (0, 0), "1-30": (1, 30), "31-60": (31, 60), "61-90": (61, 90),
                  "91-120": (91, 120), "121-150": (121, 150), "151-180": (151, 180), "180+": (181, 100000)}


class PlanError(ValueError):
    """The plan cannot be compiled; the message is meant for the user."""


@dataclass
class Compiled:
    sql: str
    metric: str
    unit: str
    caveats: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)   # "understood as" lines
    alt_sql: str | None = None
    alt_label: str = ""


@lru_cache(maxsize=1)
def load_metrics() -> dict:
    return yaml.safe_load((SEMANTIC_DIR / "metrics.yaml").read_text(encoding="utf-8"))


def metric_catalogue() -> list[dict]:
    """Compact description of every metric for the planner prompt."""
    cat = []
    for mid, m in load_metrics()["metrics"].items():
        cat.append({
            "metric": mid,
            "name": m["name"],
            "definition": m["definition"],
            "synonyms": m.get("synonyms", []),
            "unit": m["unit"],
            "dims": sorted(m.get("dims", {}).keys()) if not m.get("special") else _special_dims(m["special"]),
            "filters": sorted(m.get("filters", {}).keys()),
            "time_basis": m.get("time_label", "see params") if not m.get("special") else _special_time(m["special"]),
            "params": _special_params(m.get("special")),
        })
    return cat


def _special_dims(kind: str) -> list[str]:
    return {
        "attempts_per_case": ["bucket", "bucket_recomputed", "queue", "product", "province"],
        "delinquency": ["product", "bucket"],
        "roll_rate": ["product"],
        "write_off": ["product"],
    }[kind]


def _special_time(kind: str) -> str:
    return {
        "attempts_per_case": "contact date window optional (start/end); open cases only",
        "delinquency": "snapshot date (as_of)",
        "roll_rate": "two month-end snapshots (params.start_month_end, params.end_month_end)",
        "write_off": "charge-off date window (start/end)",
    }[kind]


def _special_params(kind: str | None) -> dict:
    return {
        None: {},
        "attempts_per_case": {},
        "delinquency": {"domain": "card | loan (default card)"},
        "roll_rate": {"from_bucket": "bucket at start e.g. '1-30'", "start_month_end": "YYYY-MM-DD",
                      "end_month_end": "YYYY-MM-DD"},
        "write_off": {},
    }[kind]


def _check_date(v: str, name: str) -> str:
    if not isinstance(v, str) or not _DATE.match(v):
        raise PlanError(f"'{name}' must be a date like 2026-09-28, got {v!r}.")
    return v


def _lit(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    s = str(v)
    if not _SAFE_VALUE.match(s):
        raise PlanError(f"Filter value {s!r} contains characters that are not allowed.")
    return "'" + s.replace("'", "''") + "'"


def compile_plan(plan: dict) -> Compiled:
    metrics = load_metrics()["metrics"]
    mid = plan.get("metric")
    if mid not in metrics:
        raise PlanError(f"Unknown metric {mid!r}. Certified metrics: {', '.join(metrics)}.")
    spec = metrics[mid]
    if spec.get("special"):
        return _SPECIAL[spec["special"]](spec, mid, plan)
    return _generic(spec, mid, plan)


# Spellings a planner may use for a dimension -> the dimension name in metrics.yaml.
DIM_ALIASES = {
    "agent_site": "site", "agent site": "site", "customer_province": "province", "province_code": "province",
    "hour_of_day": "contact_hour_local", "hour of day": "contact_hour_local", "local_hour": "contact_hour_local",
    "current_bucket": "bucket", "dpd_bucket": "bucket", "primary_product": "product", "product_type": "product",
    "product_code": "product", "prior_broken_ptp_count": "prior_broken", "previously_broken_promises": "prior_broken",
    "broken_promises": "prior_broken", "prior_broken_promises": "prior_broken", "contact_channel": "channel",
    "ptp_channel": "channel", "queue_name": "queue", "strategy_code": "strategy", "assigned_team": "team",
}


def _canon(spec: dict, name: str) -> str:
    dims = spec.get("dims", {})
    if name in dims:
        return name
    key = str(name).strip().lower().replace(" ", "_")
    if key in dims:
        return key
    alias = DIM_ALIASES.get(key) or DIM_ALIASES.get(str(name).strip().lower())
    return alias if alias in dims else name


def _resolve_dim(spec: dict, name: str) -> str:
    dims = spec.get("dims", {})
    name = _canon(spec, name)
    if name not in dims:
        raise PlanError(f"'{name}' is not a dimension of {spec['name']}. Available: {', '.join(sorted(dims))}.")
    expr = dims[name]
    if expr.startswith("@"):
        expr = load_metrics()["common_dims"][expr[1:]]
    return expr


def _window(spec: dict, plan: dict) -> list[str]:
    out = []
    col = spec["time_col"]
    ts = spec.get("time_type") == "timestamp"
    if plan.get("start"):
        out.append(f"{col} >= {'TIMESTAMP ' if ts else 'DATE '}'{_check_date(plan['start'], 'start')}'")
    if plan.get("end"):
        end = _check_date(plan["end"], "end")
        out.append(f"{col} < DATE '{end}' + INTERVAL 1 DAY" if ts else f"{col} <= DATE '{end}'")
    return out


def _generic(spec: dict, mid: str, plan: dict) -> Compiled:
    group_by = [_canon(spec, g) for g in (plan.get("group_by") or [])]
    gb_exprs = [(g, _resolve_dim(spec, g)) for g in group_by]

    where_defaults = list(spec.get("default_where", []))
    where_window = _window(spec, plan)
    where_filters, notes = [], []
    for k, v in (plan.get("filters") or {}).items():
        if v is None or v is False:
            continue
        k = _canon(spec, k) if k not in spec.get("filters", {}) else k
        if k in spec.get("filters", {}):
            where_filters.append(spec["filters"][k])
            notes.append(f"filter: {k}")
        else:
            expr = _resolve_dim(spec, k)
            lower = lambda lit, val: f"lower({lit})" if isinstance(val, str) else lit  # 'SMS' must match 'sms'
            if isinstance(v, list):
                where_filters.append(
                    f"{('lower(CAST(' + expr + ' AS VARCHAR))') if any(isinstance(x, str) for x in v) else expr}"
                    f" IN ({', '.join(lower(_lit(x), x) for x in v)})")
            elif isinstance(v, str):
                where_filters.append(f"lower(CAST({expr} AS VARCHAR)) = lower({_lit(v)})")
            else:
                where_filters.append(f"{expr} = {_lit(v)}")
            notes.append(f"filter: {k} = {v}")

    def build(defaults: list[str]) -> str:
        select = [f"{expr} AS {name}" for name, expr in gb_exprs]
        select += [f"{spec['measure']} AS {spec['measure_alias']}", f"{spec['count']} AS {spec['count_alias']}"]
        where = defaults + where_window + where_filters
        sql = f"SELECT {', '.join(select)}\nFROM {spec['from']}"
        if where:
            sql += "\nWHERE " + "\n  AND ".join(where)
        if gb_exprs:
            sql += "\nGROUP BY " + ", ".join(str(i + 1) for i in range(len(gb_exprs)))
        order = plan.get("order_by")
        if order:
            allowed = {n for n, _ in gb_exprs} | {spec["measure_alias"], spec["count_alias"]}
            col, _, direction = str(order).partition(" ")
            if col not in allowed:
                raise PlanError(f"Cannot order by {col!r}.")
            sql += f"\nORDER BY {col} {'DESC' if direction.lower() == 'desc' else 'ASC'}"
        elif gb_exprs:
            sql += "\nORDER BY " + ", ".join(str(i + 1) for i in range(len(gb_exprs)))
        if plan.get("limit"):
            sql += f"\nLIMIT {int(plan['limit'])}"
        return sql

    notes = [f"metric: {spec['name']}"] + notes
    if group_by:
        notes.append("by " + ", ".join(group_by))
    if plan.get("start") or plan.get("end"):
        notes.append(f"{spec.get('time_label', 'date')}: {plan.get('start', '...')} to {plan.get('end', '...')}")
    alt = alt_label = None
    if spec.get("soft_default_where") and where_defaults:
        alt = build([])
        alt_label = "without the default filters (" + "; ".join(d.replace("c.", "") for d in where_defaults) + ")"
    caveats = list(spec.get("caveats", [])) + [spec["dim_caveats"][g] for g in group_by if g in spec.get("dim_caveats", {})]
    return Compiled(build(where_defaults), mid, spec["unit"], caveats, notes, alt, alt_label or "")


# --------------------------------------------------------------------------- special metrics


def _product_expr_card_loan() -> str:
    return "product"


def _delinquency(spec: dict, mid: str, plan: dict) -> Compiled:
    params = plan.get("params") or {}
    domain = (params.get("domain") or "card").lower()
    as_of = _check_date(plan.get("as_of") or SNAPSHOT_DEFAULT, "as_of")
    group_by = [_canon({"dims": {"product": 1, "bucket": 1}}, g) for g in (plan.get("group_by") or [])]
    if domain == "card":
        prod, bucket_expr, frm, status = "product_code", "dpd_bucket", "card_accounts", "account_status IN ('active', 'blocked')"
    elif domain == "loan":
        prod, bucket_expr, frm, status = "product_type", "dpd_bucket", "loan_accounts", "(chargeoff_flag IS NULL OR NOT chargeoff_flag)"
    else:
        raise PlanError("Delinquency domain must be 'card' or 'loan'.")
    dims = {"product": prod, "bucket": bucket_expr}
    for g in group_by:
        if g not in dims:
            raise PlanError(f"'{g}' is not a delinquency dimension. Available: product, bucket.")
    select = [f"{dims[g]} AS {'product_code' if g == 'product' else g}" for g in group_by]
    select += ["round(100.0 * avg(CASE WHEN dpd >= 1 THEN 1 ELSE 0 END), 2) AS delinquency_rate_pct", "count(*) AS accounts"]
    sql = (f"SELECT {', '.join(select)}\nFROM {frm}\nWHERE snapshot_date = DATE '{as_of}'\n  AND {status}\n  AND dpd IS NOT NULL")
    for k, v in (plan.get("filters") or {}).items():
        if k in dims and v is not None:
            sql += f"\n  AND {dims[k]} = {_lit(v)}"
    if group_by:
        sql += "\nGROUP BY " + ", ".join(str(i + 1) for i in range(len(group_by))) + "\nORDER BY " + ", ".join(str(i + 1) for i in range(len(group_by)))
    notes = [f"metric: {spec['name']}", f"{domain} accounts", f"snapshot: {as_of}"] + (["by " + ", ".join(group_by)] if group_by else [])
    return Compiled(sql, mid, spec["unit"], list(spec["caveats"]), notes)


def _roll_rate(spec: dict, mid: str, plan: dict) -> Compiled:
    p = plan.get("params") or {}
    frm_b = p.get("from_bucket", "1-30")
    if frm_b not in _BUCKET_BOUNDS:
        raise PlanError(f"Unknown starting bucket {frm_b!r}. Use one of {', '.join(BUCKETS)}.")
    lo, hi = _BUCKET_BOUNDS[frm_b]
    start = _check_date(p.get("start_month_end") or plan.get("start") or "", "start_month_end")
    end = _check_date(p.get("end_month_end") or plan.get("end") or "", "end_month_end")
    group_by = [_canon({"dims": {"product": 1}}, g) for g in (plan.get("group_by") or [])]
    for g in group_by:
        if g != "product":
            raise PlanError("Roll rate can only be split by product.")
    sel_dim = "a.product_type AS product_type, " if group_by else ""
    grp = "\nGROUP BY 1\nORDER BY 1" if group_by else ""
    sql = (
        "WITH s AS (\n"
        "  SELECT account_id, product_type,\n"
        "         coalesce(try_strptime(month_end_date, '%Y-%m-%d'), try_strptime(month_end_date, '%d/%m/%Y'),\n"
        "                  try_strptime(month_end_date, '%Y%m%d'))::DATE AS me, dpd\n"
        "  FROM account_monthly_snapshot WHERE dpd IS NOT NULL)\n"
        f"SELECT {sel_dim}round(100.0 * avg(CASE WHEN b.dpd > {hi} THEN 1 ELSE 0 END), 1) AS roll_rate_pct, count(*) AS accounts\n"
        f"FROM s a JOIN s b ON a.account_id = b.account_id AND b.me = DATE '{end}'\n"
        f"WHERE a.me = DATE '{start}' AND a.dpd BETWEEN {lo} AND {hi}{grp}"
    )
    notes = [f"metric: {spec['name']}", f"accounts in {frm_b} at {start}", f"worse bucket at {end}"] + (["by product"] if group_by else [])
    return Compiled(sql, mid, spec["unit"], list(spec["caveats"]), notes)


def _write_off(spec: dict, mid: str, plan: dict) -> Compiled:
    start = _check_date(plan.get("start") or "", "start")
    end = _check_date(plan.get("end") or SNAPSHOT_DEFAULT, "end")
    sql = (
        "SELECT product, count(*) AS accounts_charged_off, round(sum(chargeoff_amount), 2) AS charged_off_cad\n"
        "FROM (\n"
        "  SELECT 'card' AS product, chargeoff_date, chargeoff_amount FROM card_accounts WHERE chargeoff_flag\n"
        "  UNION ALL\n"
        "  SELECT product_type AS product, chargeoff_date, chargeoff_amount FROM loan_accounts WHERE chargeoff_flag\n"
        ") t\n"
        f"WHERE chargeoff_date >= DATE '{start}' AND chargeoff_date <= DATE '{end}'\n"
        "GROUP BY 1\nORDER BY 1"
    )
    notes = [f"metric: {spec['name']}", f"charge-off date from {start} to {end}", "card and loan accounts by product"]
    return Compiled(sql, mid, spec["unit"], list(spec["caveats"]), notes)


def _attempts_per_case(spec: dict, mid: str, plan: dict) -> Compiled:
    dims = {
        "bucket": "c.current_bucket",
        "bucket_recomputed": load_metrics()["common_dims"]["case_bucket_recomputed"],
        "queue": "c.queue",
        "product": "c.primary_product",
        "province": "c.province_code",
    }
    group_by = [_canon({"dims": dims}, g) for g in (plan.get("group_by") or [])]
    for g in group_by:
        if g not in dims:
            raise PlanError(f"'{g}' is not a dimension of attempts per case. Available: {', '.join(dims)}.")
    label = lambda g: "current_bucket" if g == "bucket" else g
    sel = [f"{dims[g]} AS {label(g)}" for g in group_by]
    win = ""
    if plan.get("start"):
        win += f"\n  AND h.contact_ts_local >= TIMESTAMP '{_check_date(plan['start'], 'start')} 00:00:00'"
    if plan.get("end"):
        win += f"\n  AND h.contact_ts_local < DATE '{_check_date(plan['end'], 'end')}' + INTERVAL 1 DAY"
    tail = ("\nGROUP BY " + ", ".join(str(i + 1) for i in range(len(group_by))) + "\nORDER BY " + ", ".join(str(i + 1) for i in range(len(group_by)))) if group_by else ""
    # Certified formula: count(outbound attempts) / count(distinct case_id), open cases, outbound non-system contacts.
    sql = (
        f"SELECT {', '.join(sel + ['round(count(*)::DOUBLE / count(DISTINCT h.case_id), 2) AS attempts_per_case', 'count(DISTINCT h.case_id) AS cases_with_attempts'])}\n"
        "FROM contact_history h JOIN collections_cases c ON c.case_id = h.case_id\n"
        "WHERE c.outcome IS NULL\n  AND h.direction = 'outbound'\n  AND coalesce(h.channel_v2, h.channel) <> 'system'" + win + tail
    )
    alt = (
        f"SELECT {', '.join(sel + ['round(avg(c.contact_attempts_total), 2) AS avg_contact_attempts_total', 'count(*) AS open_cases'])}\n"
        "FROM collections_cases c\nWHERE c.outcome IS NULL" + tail
    )
    notes = [f"metric: {spec['name']}", "open cases", "outbound non-system contacts per case with at least one attempt"] + (["by " + ", ".join(group_by)] if group_by else [])
    return Compiled(sql, mid, spec["unit"], list(spec["caveats"]), notes, alt,
                    "using the case table's lifetime contact_attempts_total (all open cases, including those with no attempt) instead")


_SPECIAL = {
    "delinquency": _delinquency,
    "roll_rate": _roll_rate,
    "write_off": _write_off,
    "attempts_per_case": _attempts_per_case,
}
