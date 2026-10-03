"""L4-06 — scoring job: every open case → one explained recommendation.

Nightly batch:
    features.online_case (L3-08)  ─┐
    features.case_context          ├→ rules (L4-01) → model (L4-02/03) → optimiser (L4-04)
    hardship_programs (current)   ─┘                → explanations (L4-05)
    → gold.compass_model_scores   one row per case: calibrated p(cure in 30 days) + top 3 reasons
    → gold.nba_recommendations    one row per open case: action, channel, slot, value,
                                  reasons, guardrails, hardship level, programme,
                                  runner-up, approver level, route

`score_case(case_id)` re-scores one case from the online table (on case open).

Run: python -m decisioning.score
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime

import pandas as pd

from decisioning.context import build_case_context, load_programmes
from decisioning.explain import top_reasons
from decisioning.labels import ACTION_FAMILIES
from decisioning.optimise import decide
from decisioning.rules import evaluate
from decisioning.train import load_model, to_matrix
from features.db import connect, snapshot_date


def _predict(bundle: dict, feats: pd.DataFrame) -> tuple[list[float], list[list[dict]]]:
    X, _ = to_matrix(feats, bundle["features"], bundle["categorical"], bundle["categories"])
    booster = bundle["booster"]
    raw = booster.predict(X, num_iteration=booster.best_iteration)
    p = bundle["calibrator"].predict(raw)
    reasons = top_reasons(booster, X, feats, k=3, num_iteration=booster.best_iteration)
    return [float(x) for x in p], reasons


def _summary(action: str, why: str, reasons: list[dict] | None, guardrails: list[tuple[str, str]]) -> str:
    parts = [f"Recommended: {ACTION_FAMILIES[action]}. {why}"]
    if reasons:
        parts.append("Main factors: " + "; ".join(r["text"] for r in reasons) + ".")
    blocking = [t for c, t in guardrails if c not in ("R-HARDSHIP",)]
    if blocking:
        parts.append("Rules applied: " + " ".join(blocking))
    return " ".join(parts)


def score_all(con, case_ids: list[str] | None = None) -> pd.DataFrame:
    bundle = load_model()
    snap = snapshot_date()
    build_case_context(con)
    programmes = load_programmes(con, snap)
    where = ""
    if case_ids:
        ids = ",".join("'" + c.replace("'", "''") + "'" for c in case_ids)
        where = f"WHERE c.case_id IN ({ids})"
    df = con.execute(
        f"""
        SELECT c.*, f.* EXCLUDE (case_id, crm_customer_id, ptp_broken_90d, payroll_change_pct, hardship_mentions_12m)
        FROM features.case_context c
        LEFT JOIN features.online_case f USING (case_id)
        {where}
        """
    ).fetchdf()
    ctxs = df.to_dict("records")
    rules = [evaluate(c, programmes) for c in ctxs]

    # Early-exit cases skip the model (saves compute; hard rules stay out of it).
    model_idx = [i for i, r in enumerate(rules) if not r.early_exit]
    p_cure: dict[int, float] = {}
    reasons: dict[int, list[dict]] = {}
    if model_idx:
        probs, rs = _predict(bundle, df.iloc[model_idx].reset_index(drop=True))
        for k, i in enumerate(model_idx):
            p_cure[i], reasons[i] = probs[k], rs[k]

    run_id = datetime.now().strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]
    scored_at = datetime.now().isoformat(timespec="seconds")
    recs, scores = [], []
    for i, (ctx, r) in enumerate(zip(ctxs, rules)):
        d = decide(ctx, r, p_cure.get(i))
        rs = reasons.get(i) or []
        recs.append(
            {
                "recommendation_id": f"{run_id}-{ctx['case_id']}",
                "run_id": run_id,
                "case_id": ctx["case_id"],
                "crm_customer_id": ctx["crm_customer_id"],
                "assigned_agent_id": ctx.get("assigned_agent_id"),
                "assigned_team": ctx.get("assigned_team"),
                "primary_product": ctx.get("primary_product"),
                "current_bucket": ctx.get("current_bucket"),
                "current_dpd": ctx.get("current_dpd"),
                "total_overdue": ctx.get("total_overdue"),
                "action": d.action,
                "action_name": ACTION_FAMILIES[d.action],
                "channel": d.channel,
                "time_slot": d.time_slot,
                "value_cad": d.value_cad,
                "p_cure_30d": p_cure.get(i),
                "skipped_model": bool(r.early_exit),
                "reason_summary": _summary(d.action, d.why, rs, r.fired),
                "action_why": d.why,
                "top_reasons_json": json.dumps(rs, default=str),
                "guardrails_json": json.dumps([{"code": c, "text": t} for c, t in r.fired]),
                "blocked_actions_json": json.dumps(r.blocked),
                "hardship_level": r.hardship_level,
                "signal_conflict": bool(ctx.get("signal_conflict")),
                "hardship_evidence_ids": ctx.get("hardship_evidence_ids"),
                "programme_id": (d.programme or {}).get("program_id"),
                "programme_json": json.dumps(d.programme) if d.programme else None,
                "eligible_programmes_json": json.dumps(r.programmes),
                "approver_level": d.approver_level,
                "route_to": d.route_to,
                "runner_up": d.runner_up,
                "runner_up_why": d.runner_up_why,
                "candidates_json": json.dumps(d.candidates),
                "incumbent_nba": ctx.get("incumbent_nba"),
                "needs_human_review": True,
                "model_name": bundle["model_name"],
                "model_version": bundle["model_version"],
                "score_date": snap,
                "scored_at": scored_at,
            }
        )
        if i in p_cure:
            scores.append(
                {
                    "case_id": ctx["case_id"],
                    "crm_customer_id": ctx["crm_customer_id"],
                    "model_name": bundle["model_name"],
                    "model_version": bundle["model_version"],
                    "score_date": snap,
                    "score": round(p_cure[i], 4),
                    **{f"top_reason_{k + 1}": (rs[k]["code"] if k < len(rs) else None) for k in range(3)},
                    **{f"top_reason_{k + 1}_text": (rs[k]["text"] if k < len(rs) else None) for k in range(3)},
                    **{f"top_reason_{k + 1}_contribution": (rs[k]["contribution"] if k < len(rs) else None)
                       for k in range(3)},
                }
            )
    return pd.DataFrame(recs), pd.DataFrame(scores)


def write_gold(con, recs: pd.DataFrame, scores: pd.DataFrame) -> None:
    con.register("recs_df", recs)
    con.register("scores_df", scores)
    con.execute("CREATE OR REPLACE TABLE gold.nba_recommendations AS SELECT * FROM recs_df")
    con.execute("CREATE OR REPLACE TABLE gold.compass_model_scores AS SELECT * FROM scores_df")
    con.unregister("recs_df")
    con.unregister("scores_df")


def score_case(case_id: str) -> dict:
    """On-open re-score of one case from the online feature table."""
    con = connect()
    recs, _ = score_all(con, [case_id])
    return recs.iloc[0].to_dict() if len(recs) else {}


def main() -> None:
    t0 = time.time()
    con = connect()
    recs, scores = score_all(con)
    write_gold(con, recs, scores)
    print(f"gold.nba_recommendations: {len(recs):,} rows · gold.compass_model_scores: {len(scores):,} rows "
          f"({time.time() - t0:.0f}s)")
    print(recs.groupby("action").size().rename(lambda a: f"{a} {ACTION_FAMILIES[a]}").to_string())
    print("hardship:", recs.hardship_level.value_counts().to_dict())


if __name__ == "__main__":
    main()
