"""Identity review for the Reviews page — APP-06 (owner: Divyansh). No Streamlit, so it is testable.

Layer 1 queues the pairs of records that a person should decide (pipelines/identity/review.py, L1-09):

    splink_review_band        the matcher scored the pair 0.80 to 0.95, or higher with a date of birth that is only close
                              (e.g. the same year): probably the same person, not sure enough to merge
    kept_apart_by_validation  a link the clustering refused because the two records' date of birth or given name conflict

Accept = "these are the same person": the two customers are merged now (match_method 'manual') and on every
rebuild. Reject = "these are different people": a rebuild will never merge them. Either way the decision is
kept in ops.identity_review_decisions, which is never dropped.

What this module adds around Layer 1's record_decision():
  * who may decide: only roles that can record decisions (team lead); the auditor and the analyst can look, not act
  * a reason is mandatory, like every other decision in the app
  * a pair is decided once: an already-decided pair is refused rather than silently decided again
  * the side-by-side values (names, date of birth, phone, postcode) are masked per role before they are shown
  * the database is written through the same patient, Windows-aware connection as the case decisions

Layer 1's evidence_json holds per-field agreement and weights, never values.
"""

from __future__ import annotations

import json
from typing import Mapping

import duckdb
import pandas as pd

from app.decisions import DecisionError, open_rw, table_exists
from app.masking import mask_columns, role_config

MIN_REASON_CHARS = 8
DECISIONS = ("accepted", "rejected")
REASON_TEXT = {
    "splink_review_band": "The matcher thinks this is probably the same person (a score between 0.80 and 0.95, or a higher score where the "
                          "date of birth is only close, such as the same year), but not sure enough to merge on its own.",
    "kept_apart_by_validation": "A link between these two records was refused because their date of birth or given name conflict, "
                                "or because merging would put two conflicting records in one customer.",
}
FIELD_LABELS = {
    "given_name": "Given name", "family_name": "Family name", "dob": "Date of birth", "phone": "Phone",
    "postal": "Postal code", "email": "Email", "linked_by": "Linked by", "why_queued": "Why it was queued",
}
SIDE_BY_SIDE = [
    ("Given name", "given_name"), ("Surname", "surname"), ("Date of birth", "dob"),
    ("Phone", "phone"), ("Postal code", "postal"),
]


def ready(con: duckdb.DuckDBPyConnection | None) -> bool:
    return con is not None and table_exists(con, "gold", "identity_review_queue")


def can_decide(role: str) -> bool:
    """Roles that can record decisions at all (team lead); the auditor and analyst are view-only."""
    try:
        return role_config(role).get("can_approve_up_to") is not None
    except ValueError:
        return False


def counts(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """pending / accepted / rejected by why the pair was queued."""
    return con.execute(
        "SELECT queue_reason, status, count(*) AS pairs FROM gold.identity_review_queue GROUP BY 1, 2 ORDER BY 1, 2"
    ).df()


def load_queue(
    con: duckdb.DuckDBPyConnection, status: str | None = "pending", queue_reason: str | None = None, limit: int = 500
) -> pd.DataFrame:
    """The pairs to show, strongest first. The columns the list needs: ids, systems, keys, probability, status.
    The personal values are fetched per pair by get_pair(), never in bulk."""
    where, params = [], []
    if status:
        where.append("status = ?")
        params.append(status)
    if queue_reason:
        where.append("queue_reason = ?")
        params.append(queue_reason)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    return con.execute(
        f"""SELECT pair_id, queue_reason, match_probability, left_source_system, left_source_key,
                   right_source_system, right_source_key, left_golden_id, right_golden_id, status, decided_by
            FROM gold.identity_review_queue {clause}
            ORDER BY queue_reason DESC, match_probability DESC NULLS LAST, pair_id LIMIT {int(limit)}""",
        params,
    ).df()


def get_pair(con: duckdb.DuckDBPyConnection, pair_id: str) -> dict | None:
    df = con.execute("SELECT * FROM gold.identity_review_queue WHERE pair_id = ?", [pair_id]).df()
    return None if df.empty else df.iloc[0].to_dict()


def evidence(pair: Mapping) -> list[dict]:
    """[{'field': 'dob', 'agreement': 'exact match', 'weight': 7.2}, ...] from evidence_json."""
    raw = pair.get("evidence_json")
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return []
    try:
        items = json.loads(raw) if isinstance(raw, str) else list(raw)
    except (TypeError, ValueError):
        return []
    return [i for i in items if isinstance(i, dict)]


def describe_evidence(items: list[dict]) -> list[str]:
    """Plain lines, strongest signal first where weights exist."""
    def key(i):
        w = i.get("weight")
        return -abs(w) if isinstance(w, (int, float)) else 0

    out = []
    for i in sorted(items, key=key):
        label = FIELD_LABELS.get(i.get("field"), str(i.get("field", "")).replace("_", " ").capitalize())
        text = str(i.get("agreement", "")).strip()
        w = i.get("weight")
        out.append(f"{label}: {text}" + (f" (weight {w:+.1f})" if isinstance(w, (int, float)) else ""))
    return out


def side_by_side(pair: Mapping, role: str) -> pd.DataFrame:
    """The two records' values next to each other, masked for the role (names, dates of birth, phones and
    postcodes are personal data: roles without direct-PII access see '[masked]')."""
    cols = {}
    for _, name in SIDE_BY_SIDE:
        for side in ("left", "right"):
            cols[f"{side}_{name}"] = [pair.get(f"{side}_{name}")]
    masked = mask_columns(pd.DataFrame(cols), role).iloc[0]
    rows = [(label, masked.get(f"left_{name}"), masked.get(f"right_{name}")) for label, name in SIDE_BY_SIDE]
    return pd.DataFrame(rows, columns=["field", "record A", "record B"]).fillna("—").astype(str)


def decide_pair(
    user: Mapping, role: str, pair_id: str, decision: str, reason: str, db_path: str | None = None
) -> dict:
    """Accept or reject one pair. Raises DecisionError with a plain-English reason when it is not allowed."""
    if decision not in DECISIONS:
        raise DecisionError(f"unknown decision {decision!r}")
    problems = []
    if not can_decide(role):
        raise DecisionError("this role can look at identity pairs but cannot decide them")
    if not (user or {}).get("agent_id"):
        problems.append("pick who you are acting as in the sidebar first")
    if len((reason or "").strip()) < MIN_REASON_CHARS:
        problems.append(f"a reason of at least {MIN_REASON_CHARS} characters is required")
    if problems:
        raise DecisionError(problems)

    from app.decisions import default_db_path

    con = open_rw(db_path or default_db_path())
    try:
        if not table_exists(con, "gold", "identity_review_queue"):
            raise DecisionError("there is no identity review queue yet (run `make match`)")
        pair = get_pair(con, pair_id)
        if pair is None:
            raise DecisionError("this pair is no longer in the queue (a rebuild replaced it): reload the page")
        if pair["status"] != "pending":
            raise DecisionError(f"already {pair['status']} by {pair.get('decided_by')}: a pair is decided once")
        from pipelines.identity.review import record_decision  # Layer 1's own write: the merge, the log, the rebuild rule

        return record_decision(con, pair_id, decision, decided_by=user["agent_id"], reason=reason.strip())
    finally:
        con.close()
