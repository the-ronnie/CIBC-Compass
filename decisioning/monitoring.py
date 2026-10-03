"""L4-11 — monitoring view for the Trust page.

`snapshot(con)` returns (and stores in ops.monitoring) the numbers model risk
and team leads watch:

  recommendations   by action, approver level, routing; share needing a specialist
  human review      approve / modify / override counts and the override rate
                    (ops.decision_log, written by the app — L4-07)
  hardship          cases routed to a hardship programme or specialist,
                    contradiction cases waiting for review
  guardrails        contact-cap breaches in today's recommendations (must be 0),
                    contact recommended despite cease / no consent (must be 0)
  drift             features by PSI status (features.drift_psi)
  models            latest hold-out AUC / Brier (ops.evaluation)

Run: python -m decisioning.monitoring
"""

from __future__ import annotations

import json
from datetime import datetime

from features.db import _table_exists, connect

CONTACT_ACTIONS = ("A1", "A2", "A5")


def snapshot(con) -> dict:
    out: dict = {"computed_at": datetime.now().isoformat(timespec="seconds")}
    rec = "gold.nba_recommendations"
    out["recommendations"] = dict(con.execute(f"SELECT action, count(*) FROM {rec} GROUP BY 1 ORDER BY 1").fetchall())
    out["approver_levels"] = dict(con.execute(f"SELECT approver_level, count(*) FROM {rec} GROUP BY 1").fetchall())
    out["routed_to"] = dict(con.execute(
        f"SELECT coalesce(route_to, 'frontline'), count(*) FROM {rec} GROUP BY 1 ORDER BY 2 DESC").fetchall())
    out["hardship"] = {
        "hardship_programme_offers": con.execute(f"SELECT count(*) FROM {rec} WHERE action = 'A4'").fetchone()[0],
        "hardship_specialist_reviews": con.execute(
            f"SELECT count(*) FROM {rec} WHERE route_to = 'hardship_specialist'").fetchone()[0],
        "contradictions_for_review": con.execute(f"SELECT count(*) FROM {rec} WHERE signal_conflict").fetchone()[0],
        "levels": dict(con.execute(f"SELECT hardship_level, count(*) FROM {rec} GROUP BY 1").fetchall()),
    }
    # Guardrail breaches: a contact action recommended where a rule forbids it.
    out["guardrails"] = {
        "cap_breaches_recommended": con.execute(
            f"""SELECT count(*) FROM {rec} r JOIN features.case_context c USING (case_id)
                WHERE r.channel IN ('call', 'sms', 'email', 'push') AND c.contacts_last_7d >= c.contact_cap_7d"""
        ).fetchone()[0],
        "contact_despite_cease_or_no_consent": con.execute(
            f"""SELECT count(*) FROM {rec} r JOIN features.case_context c USING (case_id)
                WHERE (r.channel = 'call' AND (NOT coalesce(TRY_CAST(c.consent_call AS BOOLEAN), false)
                                              OR coalesce(TRY_CAST(c.internal_do_not_call_flag AS BOOLEAN), false)))
                   OR (r.channel IN ('call', 'sms', 'email', 'push')
                       AND (coalesce(TRY_CAST(c.cease_communication_flag AS BOOLEAN), false)
                            OR coalesce(TRY_CAST(c.cease_contact_flag AS BOOLEAN), false)))"""
        ).fetchone()[0],
        "existing_cases_already_over_cap": con.execute(
            "SELECT count(*) FROM features.case_context WHERE contacts_last_7d > contact_cap_7d").fetchone()[0],
    }
    if _table_exists(con, "ops", "decision_log"):
        rows = dict(con.execute("SELECT lower(decision), count(*) FROM ops.decision_log GROUP BY 1").fetchall())
        total = sum(rows.values())
        out["human_review"] = {
            "decisions": total,
            "by_type": rows,
            "override_rate": (rows.get("override", 0) / total) if total else None,
            "modify_rate": (rows.get("modify", 0) / total) if total else None,
        }
    else:
        out["human_review"] = {"decisions": 0, "note": "ops.decision_log not written yet (L4-07, app)"}
    if _table_exists(con, "features", "drift_psi"):
        out["drift"] = dict(con.execute("SELECT status, count(*) FROM features.drift_psi GROUP BY 1").fetchall())
        out["drift_top"] = con.execute(
            "SELECT feature, round(psi, 3) FROM features.drift_psi ORDER BY psi DESC LIMIT 5").fetchall()
    if _table_exists(con, "ops", "evaluation"):
        ev = json.loads(con.execute("SELECT result_json FROM ops.evaluation ORDER BY run_at DESC LIMIT 1").fetchone()[0])
        pq = ev["prediction"]
        out["model"] = {"holdout_auc": pq.get("ours_auc_all_ages"), "holdout_brier": pq.get("ours_brier_all_ages"),
                        "incumbent_auc_same_cases": pq.get("incumbent_auc_same_cases")}
    return out


def store(con, snap: dict) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS ops.monitoring (computed_at TIMESTAMP, snapshot_json VARCHAR)")
    con.execute("INSERT INTO ops.monitoring VALUES (?, ?)", [snap["computed_at"], json.dumps(snap, default=str)])


def main() -> None:
    con = connect()
    snap = snapshot(con)
    store(con, snap)
    print(json.dumps(snap, indent=1, default=str))


if __name__ == "__main__":
    main()
