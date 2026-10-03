"""Human review of next-best actions — L4-07 / APP-02 / APP-04 (owner: Divyansh).

Every row of gold.nba_recommendations (written by decisioning/score.py) has to
be approved, modified or overridden by a person, with a mandatory reason,
before it affects a customer. This module is both the policy and the audit
trail:

  * resolve()          pure rules — who may decide what. No I/O, no Streamlit.
  * record_decision()  re-reads the recommendation from the database, runs
                       resolve() again, and appends one row to ops.decision_log.
  * load_queue()       the queue, minus (or including) cases already decided.

The page (app/pages/3_Case_Queue.py) only renders. It cannot skip a rule
because record_decision() never trusts what the browser sent: it takes a
recommendation_id and looks the rest up itself.

The rules, and where each comes from
------------------------------------
  approve / modify / override   PROJECT_PLAN L4-07; a reason is mandatory for all three.
  modify                        keeps the action; changes the call time slot and/or the
                                hardship programme (only to one the case is eligible for).
  override                      picks a different action, never one a guardrail blocked
                                (blocked_actions_json), and nothing at all when the case
                                is a policy early exit (deceased / insolvency / dispute /
                                legal hold: skipped_model) — those can only be approved.
  approver tiers                agent < hardship_specialist < team_lead
                                (hardship_programs.approver_level). A6 / A7 need a team lead,
                                A4 needs its programme's level.
  hardship / conflict cases     "go to the vulnerable-customer queue": hardship possible or
                                clear, or text-vs-income conflict, needs at least a
                                hardship_specialist.
  vulnerable_certified_agent    route: the person must be vulnerable-customer certified
                                (agents.csv) or a specialist / team lead.
  clear hardship, no conflict   no pressure actions: an override can only go to A0, A4, A6
                                (POL-COLL-004: offer a hardship option before asking for
                                payment). With a signal conflict the person is deciding
                                precisely whether the hardship is real, so this is lifted.
  row scope                     agents decide their own cases, team leads their team's
                                (same rule as the queue display: masking.scope_rows).
"""

from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping

import duckdb
import pandas as pd

from app.masking import role_config, scope_rows

REPO_ROOT = Path(__file__).resolve().parents[1]

# Mirrors decisioning.labels.ACTION_FAMILIES; tests/test_decisions.py fails if they drift.
ACTIONS = {
    "A0": "Wait / no contact (monitor for self-cure)",
    "A1": "Digital reminder with payment link",
    "A2": "Call in the best time slot",
    "A3": "Offer a payment plan",
    "A4": "Offer a hardship programme",
    "A5": "Promise-to-pay reminder",
    "A6": "Pause collections for dispute",
    "A7": "Escalate (senior agent / legal review)",
}
DECISIONS = ("approve", "modify", "override")
LEVELS = ("agent", "hardship_specialist", "team_lead")  # lowest to highest authority
MIN_REASON_CHARS = 8
DEFAULT_SLOTS = ("9-12", "12-17", "17-21")
HARDSHIP_LOCKED_ACTIONS = ("A0", "A4", "A6")
SPECIALIST_ROUTES = ("hardship_specialist", "vulnerable_certified_agent")
CERTIFIED_ROUTE = "vulnerable_certified_agent"


class DecisionError(ValueError):
    """The decision breaks a rule. `.problems` is a list of plain-English reasons."""

    def __init__(self, problems):
        self.problems = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))


@dataclass(frozen=True)
class Resolved:
    decision: str
    recommended_action: str
    final_action: str
    final_channel: str | None
    final_time_slot: str | None
    final_programme_id: str | None
    required_level: str


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _isnull(v: Any) -> bool:
    if v is None:
        return True
    try:
        return bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def _clean(rec: Mapping) -> dict:
    return {k: (None if _isnull(v) else v) for k, v in dict(rec).items()}


def _json(value: Any, default: Any) -> Any:
    if _isnull(value):
        return default
    if isinstance(value, (list, dict)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


clean, parse_json = _clean, _json  # public names for the page


def rank(level: str | None) -> int:
    """Authority rank; anything unrecognised ranks below every real level (fail closed)."""
    return LEVELS.index(level) if level in LEVELS else -1


def max_level(a: str, b: str) -> str:
    return a if rank(a) >= rank(b) else b


def needs_specialist(rec: Mapping) -> bool:
    """Hardship (possible / clear), a text-vs-income conflict, or routed to a hardship specialist:
    a person at hardship-specialist level or above has to decide."""
    rec = _clean(rec)
    return (
        (rec.get("hardship_level") or "none") in ("possible", "clear")
        or bool(rec.get("signal_conflict"))
        or rec.get("route_to") == "hardship_specialist"
    )


def is_hardship_or_conflict(rec: Mapping) -> bool:
    """True for the cases that belong in the vulnerable-customer queue: everything that needs a
    specialist, plus cases routed to vulnerable-customer certified agents (who need certification,
    not a higher tier)."""
    return needs_specialist(rec) or _clean(rec).get("route_to") in SPECIALIST_ROUTES


def hardship_locked(rec: Mapping) -> bool:
    rec = _clean(rec)
    return (rec.get("hardship_level") or "none") == "clear" and not rec.get("signal_conflict")


def allowed_actions(rec: Mapping) -> list[str]:
    """Actions a person may choose for this case (the recommended one is always approvable)."""
    rec = _clean(rec)
    if rec.get("skipped_model"):  # policy early exit: the action is fixed
        return [rec["action"]]
    blocked = _json(rec.get("blocked_actions_json"), {})
    return [a for a in ACTIONS if a not in blocked]


def blocked_reason(rec: Mapping, action: str) -> str:
    rec = _clean(rec)
    if rec.get("skipped_model"):
        return "policy fixed the action for this case (early exit), so it can only be approved"
    code = _json(rec.get("blocked_actions_json"), {}).get(action)
    return f"a guardrail blocks it for this case ({code})" if code else "it is not allowed for this case"


def programmes(rec: Mapping) -> dict[str, dict]:
    return {p["program_id"]: p for p in _json(_clean(rec).get("eligible_programmes_json"), [])}


def required_level(rec: Mapping, final_action: str, programme: Mapping | None = None) -> str:
    """Lowest approval tier that may decide `final_action` on this case."""
    rec = _clean(rec)
    need = "agent"
    if final_action in ("A6", "A7"):
        need = "team_lead"
    elif final_action == "A4":
        need = (programme or {}).get("approver_level") or rec.get("approver_level") or "hardship_specialist"
    if needs_specialist(rec):
        need = max_level(need, "hardship_specialist")
    return need if need in LEVELS else "team_lead"


def user_ceiling(user: Mapping, role: str) -> str | None:
    return (user or {}).get("approver_level") or role_config(role).get("can_approve_up_to")


# ---------------------------------------------------------------------------
# the rules
# ---------------------------------------------------------------------------

def resolve(
    user: Mapping,
    role: str,
    rec: Mapping,
    decision: str,
    reason: str,
    final_action: str | None = None,
    final_slot: str | None = None,
    final_programme_id: str | None = None,
    known_slots: tuple[str, ...] = DEFAULT_SLOTS,
) -> Resolved:
    """Check a proposed decision against every rule. Returns what would be
    recorded, or raises DecisionError listing every rule it breaks."""
    if decision not in DECISIONS:
        raise DecisionError(f"unknown decision {decision!r}")
    try:
        cfg = role_config(role)
    except ValueError as e:
        raise DecisionError(str(e)) from None
    if cfg.get("can_approve_up_to") is None:
        raise DecisionError(f"the {cfg['label']} role can view cases but cannot record decisions")

    rec = _clean(rec)
    user = user or {}
    problems: list[str] = []

    if not user.get("agent_id"):
        problems.append("pick who you are acting as in the sidebar first")
    if len((reason or "").strip()) < MIN_REASON_CHARS:
        problems.append(f"a reason of at least {MIN_REASON_CHARS} characters is required")
    if scope_rows(pd.DataFrame([rec]), role, user).empty:
        problems.append("this case is not in your queue")

    rec_action = rec["action"]
    eligible = programmes(rec)
    current_programme = _json(rec.get("programme_json"), None) or None
    final_channel, slot, programme = rec.get("channel"), rec.get("time_slot"), current_programme
    f_action = rec_action

    if decision == "modify":
        if rec.get("skipped_model"):
            problems.append(blocked_reason(rec, rec_action))
        changed = False
        if final_slot is not None and final_slot != slot:
            if rec.get("channel") != "call":
                problems.append("a time slot only applies to calls")
            elif final_slot not in known_slots:
                problems.append(f"unknown time slot {final_slot!r}")
            else:
                slot, changed = final_slot, True
        if final_programme_id is not None and final_programme_id != (current_programme or {}).get("program_id"):
            if rec_action != "A4":
                problems.append("a programme only applies to hardship-programme offers (A4)")
            elif final_programme_id not in eligible:
                problems.append("that programme is not one this case is eligible for")
            else:
                programme, changed = eligible[final_programme_id], True
        if not changed and not problems:
            problems.append("nothing was changed: approve it as it is, or change the slot / programme")

    elif decision == "override":
        if final_action is None or final_action == rec_action:
            problems.append("an override has to choose a different action")
        elif final_action not in ACTIONS:
            problems.append(f"unknown action {final_action!r}")
        elif final_action not in allowed_actions(rec):
            problems.append(f"{final_action} cannot be chosen: {blocked_reason(rec, final_action)}")
        elif hardship_locked(rec) and final_action not in HARDSHIP_LOCKED_ACTIONS:
            problems.append(
                f"{final_action} cannot be chosen: this customer is in clear financial hardship, so only "
                f"{', '.join(HARDSHIP_LOCKED_ACTIONS)} are allowed (POL-COLL-004: offer a hardship option first)"
            )
        else:
            f_action = final_action
            final_channel, slot, programme = None, None, None  # the person picks the channel within consent
            if f_action == "A4":
                pid = final_programme_id or next(iter(eligible), None)
                if pid not in eligible:
                    problems.append("choose a hardship programme this case is eligible for")
                else:
                    programme = eligible[pid]

    need = required_level(rec, f_action, programme)
    if decision == "approve":  # never below the tier the optimiser itself attached
        need = max_level(need, rec.get("approver_level") or "agent")
    ceiling = user_ceiling(user, role)
    if rank(ceiling) < rank(need):
        problems.append(
            f"'{ACTIONS[f_action]}' on this case needs {need.replace('_', ' ')} approval; "
            f"you are acting as {str(ceiling or 'someone with no approval level').replace('_', ' ')}"
        )
    if rec.get("route_to") == CERTIFIED_ROUTE and not (
        user.get("vulnerable_certified") or rank(ceiling) >= rank("hardship_specialist")
    ):
        problems.append("this case is routed to vulnerable-customer certified agents; you are not certified")

    if problems:
        raise DecisionError(problems)
    return Resolved(
        decision=decision,
        recommended_action=rec_action,
        final_action=f_action,
        final_channel=final_channel,
        final_time_slot=slot,
        final_programme_id=(programme or {}).get("program_id"),
        required_level=need,
    )


# ---------------------------------------------------------------------------
# the audit trail
# ---------------------------------------------------------------------------

LOG_DDL = """
CREATE SCHEMA IF NOT EXISTS ops;
CREATE TABLE IF NOT EXISTS ops.decision_log (
    decision_id         VARCHAR NOT NULL PRIMARY KEY,
    recommendation_id   VARCHAR NOT NULL UNIQUE,   -- one final decision per recommendation
    run_id              VARCHAR,
    case_id             VARCHAR,
    crm_customer_id     VARCHAR,
    user_id             VARCHAR,                   -- agent id of the person who decided
    team_id             VARCHAR,
    role                VARCHAR,                   -- app persona (agent / team_lead)
    approver_level      VARCHAR,                   -- that person's approval ceiling
    required_level      VARCHAR,                   -- lowest tier allowed to decide this
    decision            VARCHAR,                   -- approve | modify | override
    recommended_action  VARCHAR,
    final_action        VARCHAR,
    final_channel       VARCHAR,
    final_time_slot     VARCHAR,
    final_programme_id  VARCHAR,
    reason              VARCHAR,
    hardship_level      VARCHAR,
    signal_conflict     BOOLEAN,
    model_version       VARCHAR,
    ts                  TIMESTAMP
);
"""
LOG_COLUMNS = [
    "decision_id", "recommendation_id", "run_id", "case_id", "crm_customer_id", "user_id", "team_id", "role",
    "approver_level", "required_level", "decision", "recommended_action", "final_action", "final_channel",
    "final_time_slot", "final_programme_id", "reason", "hardship_level", "signal_conflict", "model_version", "ts",
]


def ensure_log_table(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(LOG_DDL)


def default_db_path() -> str:
    p = Path(os.environ.get("DUCKDB_PATH", "data/compass.duckdb"))
    return str(p if p.is_absolute() else REPO_ROOT / p)


def _open_rw(path: str) -> duckdb.DuckDBPyConnection:
    """Writable connection. DuckDB lets one process write at a time, so wait for
    the lock (same approach as insight/audit.py) instead of failing the click."""
    last: Exception | None = None
    for attempt in range(40):
        try:
            return duckdb.connect(path)
        except duckdb.IOException as e:
            if "lock" not in str(e).lower():
                raise
            last = e
            time.sleep(0.25 + 0.05 * attempt)
    raise DecisionError(
        "the database is busy (another process is writing to it, for example the scoring job); "
        "nothing was saved: try again in a moment"
    ) from last


def table_exists(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
        [schema, table],
    ).fetchone()
    return bool(row and row[0])


def record_decision(
    user: Mapping,
    role: str,
    recommendation_id: str,
    decision: str,
    reason: str,
    final_action: str | None = None,
    final_slot: str | None = None,
    final_programme_id: str | None = None,
    db_path: str | None = None,
) -> dict:
    """Validate and append one row to ops.decision_log. Returns the row written.

    Raises DecisionError (with plain-English `.problems`) when a rule is
    broken, when the recommendation is gone, or when it was already decided."""
    con = _open_rw(db_path or default_db_path())
    try:
        if not table_exists(con, "gold", "nba_recommendations"):
            raise DecisionError("there are no recommendations to decide yet (run the scoring job)")
        ensure_log_table(con)
        rec_df = con.execute(
            "SELECT * FROM gold.nba_recommendations WHERE recommendation_id = ?", [recommendation_id]
        ).df()
        if rec_df.empty:
            raise DecisionError(
                "this recommendation is no longer in the queue (a newer scoring run replaced it): reload the page"
            )
        rec = _clean(rec_df.iloc[0].to_dict())
        slots = tuple(
            dict.fromkeys(
                [*DEFAULT_SLOTS, *[r[0] for r in con.execute(
                    "SELECT DISTINCT time_slot FROM gold.nba_recommendations WHERE time_slot IS NOT NULL"
                ).fetchall()]]
            )
        )
        r = resolve(user, role, rec, decision, reason, final_action, final_slot, final_programme_id, slots)
        row = {
            "decision_id": uuid.uuid4().hex,
            "recommendation_id": recommendation_id,
            "run_id": rec.get("run_id"),
            "case_id": rec.get("case_id"),
            "crm_customer_id": rec.get("crm_customer_id"),
            "user_id": user.get("agent_id"),
            "team_id": user.get("team_id"),
            "role": role,
            "approver_level": user_ceiling(user, role),
            "required_level": r.required_level,
            "decision": r.decision,
            "recommended_action": r.recommended_action,
            "final_action": r.final_action,
            "final_channel": r.final_channel,
            "final_time_slot": r.final_time_slot,
            "final_programme_id": r.final_programme_id,
            "reason": reason.strip(),
            "hardship_level": rec.get("hardship_level"),
            "signal_conflict": bool(rec.get("signal_conflict")),
            "model_version": rec.get("model_version"),
            "ts": datetime.now().replace(microsecond=0),
        }
        try:
            con.execute("BEGIN")
            prior = con.execute(
                "SELECT user_id, decision, ts FROM ops.decision_log WHERE recommendation_id = ?",
                [recommendation_id],
            ).fetchone()
            if prior:
                raise DecisionError(f"already decided ({prior[1]} by {prior[0]} at {prior[2]})")
            con.execute(
                f"INSERT INTO ops.decision_log ({', '.join(LOG_COLUMNS)}) "
                f"VALUES ({', '.join('?' for _ in LOG_COLUMNS)})",
                [row[c] for c in LOG_COLUMNS],
            )
            con.execute("COMMIT")
        except duckdb.ConstraintException:
            con.execute("ROLLBACK")
            raise DecisionError("already decided by someone else a moment ago: reload the page") from None
        except Exception:
            try:
                con.execute("ROLLBACK")
            except duckdb.Error:
                pass
            raise
        return row
    finally:
        con.close()


# ---------------------------------------------------------------------------
# the queue
# ---------------------------------------------------------------------------

def load_queue(con: duckdb.DuckDBPyConnection, include_decided: bool = False) -> pd.DataFrame:
    """gold.nba_recommendations, best value first, with the decision (if any) joined on.
    Rows are NOT scoped or masked here: pass the result through masking.protect()."""
    cols = {r[0] for r in con.execute("DESCRIBE gold.nba_recommendations").fetchall()}
    order = "n.value_cad" if "value_cad" in cols else ("n.value" if "value" in cols else "n.case_id")
    if table_exists(con, "ops", "decision_log"):
        sql = (
            "SELECT n.*, d.decision AS decision, d.user_id AS decided_by, d.final_action AS final_action, "
            "d.reason AS decision_reason, d.ts AS decided_at "
            "FROM gold.nba_recommendations n LEFT JOIN ops.decision_log d USING (recommendation_id)"
        )
        if not include_decided:
            sql += " WHERE d.recommendation_id IS NULL"
        return con.execute(f"{sql} ORDER BY {order} DESC").df()
    df = con.execute(f"SELECT n.* FROM gold.nba_recommendations n ORDER BY {order} DESC").df()
    for c in ("decision", "decided_by", "final_action", "decision_reason", "decided_at"):
        df[c] = None
    return df
