"""L1-09 — identity review queue and human decisions.

gold.identity_review_queue holds the pairs a person should decide:
    splink_review_band        Splink scored 0.80-0.95, given name fits (L1-07)
    kept_apart_by_validation  a link that pass 3 refused because the pair's DOB / given name conflict (L1-08)
Pairs already in the same golden customer are left out (nothing to decide).

Decisions live in ops.identity_review_decisions, which is never dropped: every `make match` re-reads
it, so an accepted pair becomes a `manual` link and a rejected pair a cannot-merge constraint in
pass 3 (cluster.py). record_decision() is what the Reviews page calls; it also applies an accept to
gold.identity_links straight away so the app shows the merge without waiting for a rebuild.

Values are side by side in columns the app's masker recognises (dob / phone / postal tokens,
given / surname tokens) so roles without direct-PII access see them masked; evidence_json carries
only per-field agreement and weights, never values.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import duckdb

from pipelines.identity import records
from pipelines.identity.probabilistic import MODEL_PATH

DECISIONS_DDL = """CREATE TABLE IF NOT EXISTS ops.identity_review_decisions (
    pair_id VARCHAR, decision VARCHAR, decided_by VARCHAR, decided_at TIMESTAMP, reason VARCHAR,
    left_node VARCHAR, right_node VARCHAR)"""
FIELDS = {  # Splink comparison -> column prefix in the candidates table
    "given_name": "given_name", "family_name": "family_name", "dob": "dob",
    "phone": "phone_pattern", "postal": "postal_code", "email": "email",
}


def _level_table(model_path: Path = MODEL_PATH) -> list[tuple[str, int, str, float | None]]:
    """(comparison, gamma, label, match weight) from the trained Splink model."""
    out = []
    if not model_path.exists():
        return out
    model = json.loads(model_path.read_text(encoding="utf-8"))
    for comp in model["comparisons"]:
        levels = [lv for lv in comp["comparison_levels"] if not lv.get("is_null_level")]
        for i, lv in enumerate(levels):
            m, u = lv.get("m_probability"), lv.get("u_probability")
            weight = round(math.log2(m / u), 2) if m and u else None
            out.append((comp["output_column_name"], len(levels) - 1 - i, lv.get("label_for_charts") or "", weight))
        out.append((comp["output_column_name"], -1, "missing on one side", 0.0))
    return out


def _pair_id(a: str, b: str) -> str:
    return f"md5(least({a}, {b}) || '|' || greatest({a}, {b}))"


def build_queue(con: duckdb.DuckDBPyConnection, model_path: Path = MODEL_PATH) -> dict:
    con.execute(DECISIONS_DDL)
    if not con.execute("SELECT count(*) FROM duckdb_tables() WHERE table_name = 'id_records'").fetchone()[0]:
        records.build(con, db=con.execute("SELECT current_database()").fetchone()[0])
    con.execute("CREATE OR REPLACE TEMP TABLE level_weights (comparison VARCHAR, gamma INTEGER, label VARCHAR, weight DOUBLE)")
    levels = _level_table(model_path)
    if levels:
        con.executemany("INSERT INTO level_weights VALUES (?, ?, ?, ?)", levels)

    evidence_parts = ", ".join(
        f"""{{'field': '{f}', 'agreement': coalesce((SELECT label FROM level_weights w WHERE w.comparison = '{f}'
                AND w.gamma = c.gamma_{f}), 'not compared'),
             'weight': (SELECT weight FROM level_weights w WHERE w.comparison = '{f}' AND w.gamma = c.gamma_{f})}}"""
        for f in FIELDS
    )
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE queue_pairs AS
            SELECT c.unique_id_l AS l, c.unique_id_r AS r, 'splink_review_band' AS queue_reason,
                   c.match_probability, to_json([{evidence_parts}]) AS evidence_json
            FROM gold.identity_candidates_pass2 c WHERE c.band = 'review'
            UNION ALL
            SELECT k.a, k.b, 'kept_apart_by_validation', NULL,
                   to_json([{{'field': 'dob', 'agreement': CASE WHEN dob_compatible(x.dob, y.dob) THEN 'compatible' ELSE 'conflict' END}},
                            {{'field': 'given_name', 'agreement': CASE WHEN given_compatible(x.given_name, x.given_initial, x.given_groups,
                                  y.given_name, y.given_initial, y.given_groups) THEN 'compatible' ELSE 'conflict' END}},
                            {{'field': 'linked_by', 'agreement': k.how}},
                            {{'field': 'why_queued', 'agreement': CASE
                                WHEN dob_compatible(x.dob, y.dob) AND given_compatible(x.given_name, x.given_initial, x.given_groups,
                                     y.given_name, y.given_initial, y.given_groups)
                                THEN 'this pair agrees, but merging it would put two conflicting records in one customer; a stronger link was kept'
                                ELSE 'DOB or given name conflict: likely two people (e.g. parent and child with the same name)' END}}])
            FROM all_edges k
            JOIN final fa ON fa.node = k.a JOIN final fb ON fb.node = k.b
            LEFT JOIN id_records x ON x.unique_id = k.a LEFT JOIN id_records y ON y.unique_id = k.b
            WHERE fa.label <> fb.label"""
    )
    con.execute(
        f"""CREATE OR REPLACE TABLE gold.identity_review_queue AS
            WITH q AS (
                SELECT {_pair_id('q.l', 'q.r')} AS pair_id, q.*,
                       row_number() OVER (PARTITION BY {_pair_id('q.l', 'q.r')}
                                          ORDER BY q.queue_reason DESC, q.match_probability DESC NULLS LAST) AS rk
                FROM queue_pairs q),
            gid AS (SELECT source_system || ':' || source_key AS node, golden_id FROM gold.identity_links),
            last_decision AS (
                SELECT * FROM ops.identity_review_decisions
                QUALIFY row_number() OVER (PARTITION BY pair_id ORDER BY decided_at DESC) = 1)
            SELECT q.pair_id,
                   split_part(q.l, ':', 1) AS left_source_system, substr(q.l, strpos(q.l, ':') + 1) AS left_source_key,
                   split_part(q.r, ':', 1) AS right_source_system, substr(q.r, strpos(q.r, ':') + 1) AS right_source_key,
                   gl.golden_id AS left_golden_id, gr.golden_id AS right_golden_id,
                   q.queue_reason, q.match_probability, q.evidence_json,
                   x.given_name AS left_given_name, y.given_name AS right_given_name,
                   x.family_name AS left_surname, y.family_name AS right_surname,
                   x.dob AS left_dob, y.dob AS right_dob,
                   x.phone_pattern AS left_phone, y.phone_pattern AS right_phone,
                   x.postal_code AS left_postal, y.postal_code AS right_postal,
                   coalesce(d.decision, 'pending') AS status,
                   d.decided_by, d.decided_at, d.reason AS decision_reason,
                   now() AS queued_at
            FROM q
            LEFT JOIN gid gl ON gl.node = q.l LEFT JOIN gid gr ON gr.node = q.r
            LEFT JOIN id_records x ON x.unique_id = q.l LEFT JOIN id_records y ON y.unique_id = q.r
            LEFT JOIN last_decision d ON d.pair_id = q.pair_id
            WHERE q.rk = 1 AND (gl.golden_id IS DISTINCT FROM gr.golden_id OR d.decision = 'accepted')"""
    )
    return dict(con.execute(
        "SELECT queue_reason || ':' || status, count(*) FROM gold.identity_review_queue GROUP BY 1 ORDER BY 1").fetchall())


def decided_pairs(con: duckdb.DuckDBPyConnection) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """(accepted, rejected) node pairs from the latest decision per pair; used by pass 3."""
    con.execute("CREATE SCHEMA IF NOT EXISTS ops")
    con.execute(DECISIONS_DDL)
    rows = con.execute(
        """SELECT decision, left_node, right_node FROM ops.identity_review_decisions
           QUALIFY row_number() OVER (PARTITION BY pair_id ORDER BY decided_at DESC) = 1"""
    ).fetchall()
    return ([(a, b) for d, a, b in rows if d == "accepted"], [(a, b) for d, a, b in rows if d == "rejected"])


def record_decision(con: duckdb.DuckDBPyConnection, pair_id: str, decision: str, decided_by: str,
                    reason: str | None = None) -> dict:
    """Called by the Reviews page. accepted -> the two customers are merged now (match_method 'manual')
    and on every rebuild; rejected -> they are never merged by a rebuild."""
    if decision not in ("accepted", "rejected"):
        raise ValueError("decision must be 'accepted' or 'rejected'")
    pair = con.execute(
        """SELECT left_source_system || ':' || left_source_key, right_source_system || ':' || right_source_key,
                  left_golden_id, right_golden_id FROM gold.identity_review_queue WHERE pair_id = ?""", [pair_id]
    ).fetchone()
    if pair is None:
        raise ValueError(f"pair {pair_id!r} is not in gold.identity_review_queue")
    left, right, g_left, g_right = pair
    con.execute(DECISIONS_DDL)
    con.execute("BEGIN TRANSACTION")
    try:
        con.execute("INSERT INTO ops.identity_review_decisions VALUES (?, ?, ?, now(), ?, ?, ?)",
                    [pair_id, decision, decided_by, reason, left, right])
        con.execute("UPDATE gold.identity_review_queue SET status = ?, decided_by = ?, decided_at = now(), "
                    "decision_reason = ? WHERE pair_id = ?", [decision, decided_by, reason, pair_id])
        if decision == "accepted" and g_left != g_right:
            con.execute(
                """UPDATE gold.identity_links SET golden_id = ?,
                       evidence = json_merge_patch(evidence, json_object('manual_merge_pair', ?))
                   WHERE golden_id = ?""", [g_left, pair_id, g_right])
            con.execute(
                """UPDATE gold.identity_links SET match_method = 'manual', match_probability = 1.0
                   WHERE source_system || ':' || source_key IN (?, ?)""", [left, right])
            con.execute(
                """UPDATE gold.identity_links SET cluster_nodes = (SELECT count(*) FROM gold.identity_links WHERE golden_id = ?)
                   WHERE golden_id = ?""", [g_left, g_left])
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return {"pair_id": pair_id, "decision": decision, "golden_id": g_left if decision == "accepted" else None}
