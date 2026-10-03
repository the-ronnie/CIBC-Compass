"""`ops.audit_log` — every Layer 2 question is recorded: who, role, question, plan, SQL, refusal.

Written to the shared `compass.duckdb` (schema `ops`) with a short-lived read-write connection so it
never blocks the read-only query connection. Logging must never break an answer: failures
are swallowed after being printed to stderr.
"""

from __future__ import annotations

import json
import sys
import uuid

import duckdb

from insight.store import COMPASS_PATH

_DDL = """
CREATE SCHEMA IF NOT EXISTS ops;
CREATE TABLE IF NOT EXISTS ops.audit_log (
    audit_id     VARCHAR,
    ts           TIMESTAMP,
    user_id      VARCHAR,
    role         VARCHAR,
    question     VARCHAR,
    route        VARCHAR,
    plan         VARCHAR,
    sql          VARCHAR,
    refused      BOOLEAN,
    refusal_code VARCHAR,
    reason       VARCHAR,
    latency_ms   DOUBLE
)
"""


def log(user_id: str, role: str, question: str, route: str, plan, sql: str, refused: bool,
        refusal_code: str = "", reason: str = "", latency_ms: float = 0.0) -> None:
    try:
        COMPASS_PATH.parent.mkdir(parents=True, exist_ok=True)
        con = duckdb.connect(str(COMPASS_PATH))
        try:
            con.execute(_DDL)
            con.execute(
                "INSERT INTO ops.audit_log VALUES (?, now(), ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [str(uuid.uuid4()), user_id, role, question, route, json.dumps(plan, default=str) if plan else None,
                 sql or None, refused, refusal_code or None, reason or None, latency_ms],
            )
        finally:
            con.close()
    except Exception as e:  # never let logging break an answer
        print(f"[audit] could not write ops.audit_log: {e}", file=sys.stderr)
