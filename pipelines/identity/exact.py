"""L1-06 — Match pass 1: exact keys, each link checked against identity -> gold.identity_links v0.

Nodes are (source_system, source_key):
    crm           customers.crm_customer_id, plus every CRM ID that facts reference (so every
                  case gets a golden_id even when its customer is missing from the CRM extract)
    collections   collections_cases.coll_customer_ref (copied from CRM at case open)
    cards         card_accounts.src_customer_ref
    lending       loan_accounts.src_customer_ref
    core_banking  CIF: deposit_accounts.src_customer_ref (zero-padded, L1-03), and the bureau's
                  bank_subject_ref, which is the same CIF sent to the bureau

Candidate edges, all deterministic:
    collections -> crm     same ID by construction (accepted without a check)
    account bridge         account_monthly_snapshot / salary_credit_history map an account to a
                           CRM ID; the account's own system ref -> that CRM ID
    loan PAD               loan_accounts.pad_source_account -> deposit account -> CIF
    national_id_hash       two CRM records with the same hashed national ID

Every edge except the first must pass `identity_rule`: same DOB and given name (full name when
both sides have one, else initial), with the same family name or not (surname change); or same
family + given name with a DOB one character off / day-month swapped / missing. L1-02/L1-06
found the bridge maps ~2.5% of accounts to a different person (different surname, DOB years
apart), so keys alone would merge strangers. All candidate edges, accepted or not, are kept in
gold.identity_edges_pass1 for audit; golden IDs are connected components of accepted edges.
"""

from __future__ import annotations

import json
import time

import duckdb

# Systems' customer-key columns in curated (std_* = standardised by L1-04 from the approved mapping).
SYSTEM_KEYS = {
    "cards": ("card_accounts", "card_account_id"),
    "lending": ("loan_accounts", "loan_id"),
    "core_banking": ("deposit_accounts", "deposit_account_id"),
}
# Facts keyed by CRM ID: their IDs become crm nodes even if absent from customers.
CRM_REFS = {
    "collections_cases": "coll_customer_ref",
    "contact_history": "crm_customer_id",
    "promises_to_pay": "crm_customer_id",
    "agent_notes": "crm_customer_id",
    "call_transcripts": "crm_customer_id",
    "model_scores": "crm_customer_id",
    "account_monthly_snapshot": "crm_customer_id",
    "salary_credit_history": "crm_customer_id",
}
MAX_CLUSTER_NODES = 12

IDENTITY_MACROS = """
CREATE OR REPLACE TEMP MACRO dob_typo(d1, d2) AS
    (day(d1::DATE) = month(d2::DATE) AND month(d1::DATE) = day(d2::DATE) AND year(d1::DATE) = year(d2::DATE))
    OR levenshtein(d1::DATE::VARCHAR, d2::DATE::VARCHAR) = 1;
CREATE OR REPLACE TEMP MACRO given_ok(g1, i1, g2, i2) AS
    CASE WHEN g1 IS NOT NULL AND g2 IS NOT NULL THEN g1 = g2 ELSE i1 = i2 END;
CREATE OR REPLACE TEMP MACRO identity_rule(d1, f1, g1, i1, d2, f2, g2, i2) AS CASE
    WHEN d1 = d2 AND f1 = f2 AND given_ok(g1, i1, g2, i2) THEN 'dob+family+given'
    WHEN d1 = d2 AND given_ok(g1, i1, g2, i2) THEN 'dob+given'
    WHEN f1 = f2 AND given_ok(g1, i1, g2, i2) AND dob_typo(d1, d2) THEN 'family+given+dob_typo'
    -- A missing DOB is only tolerated with full matching given names: with initials only,
    -- 'MCKNIGHT D' with no DOB would bridge a father and son.
    WHEN f1 = f2 AND (d1 IS NULL OR d2 IS NULL) AND g1 = g2 THEN 'family+full_given+dob_missing'
    ELSE 'rejected' END;
"""


def _exists(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> bool:
    return bool(con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
        [schema, table]).fetchone()[0])


def build_nodes(con: duckdb.DuckDBPyConnection) -> None:
    parts = ["SELECT 'crm' AS source_system, crm_customer_id AS source_key, true AS in_crm_extract FROM curated.customers"]
    for table, col in CRM_REFS.items():
        if _exists(con, "curated", table):
            parts.append(f"SELECT 'crm', {col}, false FROM curated.{table} WHERE {col} IS NOT NULL")
    parts.append("SELECT 'collections', coll_customer_ref, NULL FROM curated.collections_cases WHERE coll_customer_ref IS NOT NULL")
    for system, (table, _) in SYSTEM_KEYS.items():
        parts.append(f"SELECT '{system}', std_source_customer_key, NULL FROM curated.{table} WHERE std_source_customer_key IS NOT NULL")
    for table in ("external", "bureau_history"):
        if _exists(con, "curated", table):
            parts.append(f"SELECT 'core_banking', bank_subject_ref, NULL FROM curated.{table} WHERE bank_subject_ref IS NOT NULL")
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE id_nodes AS
            SELECT source_system, source_key, source_system || ':' || source_key AS node,
                   bool_or(in_crm_extract) AS in_crm_extract
            FROM ({' UNION ALL '.join(parts)}) GROUP BY 1, 2"""
    )


def build_candidate_edges(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(IDENTITY_MACROS)
    con.execute(
        """CREATE OR REPLACE TEMP TABLE crm_id AS
           SELECT crm_customer_id, std_date_of_birth AS dob, std_family_name AS fam, std_given_name AS giv,
                  left(std_given_name, 1) AS ini, national_id_hash
           FROM curated.customers"""
    )
    con.execute(
        """CREATE OR REPLACE TEMP TABLE acct_crm AS
           SELECT DISTINCT account_id, crm_customer_id FROM curated.account_monthly_snapshot
           UNION SELECT DISTINCT deposit_account_id, crm_customer_id FROM curated.salary_credit_history"""
    )
    parts = [
        """SELECT 'collections:' || coll_customer_ref AS a, 'crm:' || coll_customer_ref AS b,
                  'collections_copy' AS via, 'same_key' AS rule
           FROM curated.collections_cases WHERE coll_customer_ref IS NOT NULL"""
    ]
    for system, (table, acct) in SYSTEM_KEYS.items():
        # CRM ID absent from the extract -> nothing to check against -> 'no_crm_record' (not accepted).
        parts.append(
            f"""SELECT '{system}:' || a.std_source_customer_key, 'crm:' || m.crm_customer_id, 'account_bridge',
                       coalesce(identity_rule(a.std_date_of_birth, a.std_family_name, a.std_given_name, a.std_given_initial,
                                              c.dob, c.fam, c.giv, c.ini), 'rejected')
                         || CASE WHEN c.crm_customer_id IS NULL THEN ':no_crm_record' ELSE '' END
                FROM curated.{table} a JOIN acct_crm m ON m.account_id = a.{acct}
                LEFT JOIN crm_id c ON c.crm_customer_id = m.crm_customer_id
                WHERE a.std_source_customer_key IS NOT NULL"""
        )
    parts.append(
        """SELECT 'lending:' || l.std_source_customer_key, 'core_banking:' || d.std_source_customer_key, 'loan_pad',
                  identity_rule(l.std_date_of_birth, l.std_family_name, l.std_given_name, l.std_given_initial,
                                d.std_date_of_birth, d.std_family_name, d.std_given_name, d.std_given_initial)
           FROM curated.loan_accounts l JOIN curated.deposit_accounts d ON d.deposit_account_id = l.pad_source_account
           WHERE l.std_source_customer_key IS NOT NULL AND d.std_source_customer_key IS NOT NULL"""
    )
    parts.append(
        # Same hashed national ID + same DOB is decisive on its own (nicknames, surname typos).
        """SELECT 'crm:' || x.crm_customer_id, 'crm:' || y.crm_customer_id, 'national_id_hash',
                  CASE WHEN x.dob = y.dob THEN 'national_id+dob'
                       ELSE identity_rule(x.dob, x.fam, x.giv, x.ini, y.dob, y.fam, y.giv, y.ini) END
           FROM crm_id x JOIN crm_id y ON x.national_id_hash = y.national_id_hash AND x.crm_customer_id < y.crm_customer_id
           WHERE x.national_id_hash IS NOT NULL"""
    )
    # One row per (a, b, via): accepted if any underlying account row passed the check.
    con.execute(
        f"""CREATE OR REPLACE TABLE gold.identity_edges_pass1 AS
            WITH e AS ({' UNION ALL '.join(parts)}),
            r AS (SELECT a, b, via, rule, rule IN ('same_key', 'national_id+dob', 'dob+family+given', 'dob+given', 'family+given+dob_typo', 'family+full_given+dob_missing') AS ok FROM e)
            SELECT a AS node_a, b AS node_b, via,
                   bool_or(ok) AS accepted,
                   coalesce(min(rule) FILTER (WHERE ok), min(rule)) AS rule,
                   count(*) AS evidence_rows
            FROM r WHERE a <> b GROUP BY 1, 2, 3"""
    )


def connected_components(con: duckdb.DuckDBPyConnection) -> int:
    """Min-label propagation over accepted edges; returns iterations to converge."""
    con.execute(
        """CREATE OR REPLACE TEMP TABLE und AS
           SELECT node_a AS x, node_b AS y FROM gold.identity_edges_pass1 WHERE accepted
           UNION SELECT node_b, node_a FROM gold.identity_edges_pass1 WHERE accepted"""
    )
    con.execute("CREATE OR REPLACE TEMP TABLE lbl AS SELECT node, node AS label FROM id_nodes")
    for i in range(1, 100):
        con.execute(
            """CREATE OR REPLACE TEMP TABLE lbl2 AS
               SELECT l.node, least(l.label, coalesce(min(n.label), l.label)) AS label
               FROM lbl l LEFT JOIN und u ON u.x = l.node LEFT JOIN lbl n ON n.node = u.y
               GROUP BY l.node, l.label"""
        )
        changed = con.execute(
            "SELECT count(*) FROM lbl2 JOIN lbl USING (node) WHERE lbl2.label <> lbl.label").fetchone()[0]
        con.execute("CREATE OR REPLACE TEMP TABLE lbl AS SELECT * FROM lbl2")
        if not changed:
            return i
    raise RuntimeError("connected components did not converge in 100 iterations")


def publish_links(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        """CREATE OR REPLACE TABLE gold.identity_links AS
           WITH ev AS (
               SELECT node, list(DISTINCT via || ':' || rule ORDER BY via || ':' || rule) AS how
               FROM (SELECT node_a AS node, via, rule FROM gold.identity_edges_pass1 WHERE accepted
                     UNION ALL SELECT node_b, via, rule FROM gold.identity_edges_pass1 WHERE accepted)
               GROUP BY 1),
           sizes AS (SELECT label, count(*) AS n FROM lbl GROUP BY 1)
           SELECT n.source_system, n.source_key,
                  'G' || upper(left(md5(l.label), 11)) AS golden_id,
                  CASE WHEN s.n > 1 THEN 'exact' ELSE 'unlinked' END AS match_method,
                  CASE WHEN s.n > 1 THEN 1.0 END AS match_probability,
                  to_json({'linked_by': coalesce(ev.how, []), 'in_crm_extract': n.in_crm_extract}) AS evidence,
                  s.n AS cluster_nodes,
                  'pass1_exact' AS link_pass,
                  now() AS linked_at
           FROM id_nodes n JOIN lbl l USING (node) JOIN sizes s USING (label) LEFT JOIN ev USING (node)"""
    )
    con.execute(
        """CREATE OR REPLACE VIEW gold.crm_golden_id AS
           SELECT source_key AS crm_customer_id, golden_id FROM gold.identity_links WHERE source_system = 'crm'"""
    )


def metrics(con: duckdb.DuckDBPyConnection) -> dict:
    m: dict = {}
    m["nodes_by_system"] = dict(con.execute(
        "SELECT source_system, count(*) FROM gold.identity_links GROUP BY 1 ORDER BY 1").fetchall())
    m["linked_pct_by_system"] = {s: round(p, 2) for s, p in con.execute(
        "SELECT source_system, 100.0 * avg((match_method = 'exact')::INT) FROM gold.identity_links GROUP BY 1 ORDER BY 1").fetchall()}
    m["golden_ids"] = con.execute("SELECT count(DISTINCT golden_id) FROM gold.identity_links").fetchone()[0]
    # CRM IDs seen only in facts (mostly the snapshot) with nothing linked are kept so every fact joins,
    # but they are not evidence of a person.
    m["golden_ids_excluding_fact_only_crm_singletons"] = con.execute(
        """SELECT count(DISTINCT golden_id) FROM gold.identity_links
           WHERE NOT (source_system = 'crm' AND match_method = 'unlinked' AND NOT (evidence->>'in_crm_extract')::BOOLEAN)"""
    ).fetchone()[0]
    m["cluster_size_hist"] = dict(con.execute(
        "SELECT cluster_nodes, count(DISTINCT golden_id) FROM gold.identity_links GROUP BY 1 ORDER BY 1").fetchall())
    m["max_cluster_nodes"] = max(m["cluster_size_hist"])
    m["edges"] = {f"{via}:{'accepted' if ok else 'rejected'}": n for via, ok, n in con.execute(
        "SELECT via, accepted, count(*) FROM gold.identity_edges_pass1 GROUP BY 1, 2 ORDER BY 1, 2").fetchall()}
    m["crm_records_merged"] = con.execute(
        """SELECT count(*) FROM (SELECT golden_id FROM gold.identity_links WHERE source_system = 'crm'
           AND (evidence->>'in_crm_extract')::BOOLEAN GROUP BY 1 HAVING count(*) > 1)""").fetchone()[0]
    lab, same = con.execute(
        """SELECT count(*), count_if(g1.golden_id = g2.golden_id)
           FROM curated.customers c
           JOIN gold.crm_golden_id g1 ON g1.crm_customer_id = c.crm_customer_id
           JOIN gold.crm_golden_id g2 ON g2.crm_customer_id = c.duplicate_of_crm_id
           WHERE c.duplicate_of_crm_id IS NOT NULL""").fetchone()
    m["labelled_duplicate_pairs"] = lab
    m["labelled_duplicates_merged_pct"] = round(100.0 * same / lab, 2) if lab else None
    m["clusters_with_conflicting_crm_dob"] = con.execute(
        """SELECT count(*) FROM (SELECT g.golden_id FROM gold.crm_golden_id g JOIN curated.customers c USING (crm_customer_id)
           WHERE c.std_date_of_birth IS NOT NULL GROUP BY 1 HAVING count(DISTINCT c.std_date_of_birth) > 1)""").fetchone()[0]
    m["open_cases_linked_beyond_crm_pct"] = con.execute(
        """SELECT round(100.0 * avg((l.cluster_nodes > 2)::INT), 2)
           FROM curated.collections_cases cc JOIN gold.crm_golden_id g ON g.crm_customer_id = cc.coll_customer_ref
           JOIN gold.identity_links l ON l.source_system = 'crm' AND l.source_key = cc.coll_customer_ref
           WHERE cc.outcome IS NULL""").fetchone()[0]
    return m


def run(con: duckdb.DuckDBPyConnection) -> dict:
    t0 = time.time()
    con.execute("CREATE SCHEMA IF NOT EXISTS gold")
    con.execute("CREATE SCHEMA IF NOT EXISTS ops")
    build_nodes(con)
    build_candidate_edges(con)
    iterations = connected_components(con)
    publish_links(con)
    m = metrics(con)
    m["cc_iterations"] = iterations
    m["seconds"] = round(time.time() - t0, 1)
    con.execute("CREATE OR REPLACE TABLE ops.identity_metrics_pass1 AS SELECT ? AS metrics_json, now() AS run_ts",
                [json.dumps(m)])
    if m["max_cluster_nodes"] > MAX_CLUSTER_NODES:
        print(f"WARNING: a cluster has {m['max_cluster_nodes']} nodes (> {MAX_CLUSTER_NODES}) — inspect before trusting it")
    return m
