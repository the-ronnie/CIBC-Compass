"""L1-10 — golden customer record gold.c360_customer, plus gold.collections_cases / gold.promises_to_pay.

Built to governance/data_contract_c360.yaml (schema, survivorship): one row per golden_id from
gold.identity_links (L1-08). Person fields come from the survivor CRM record (latest effective
version) with fallbacks to other systems; contact restrictions and legal holds take the most
restrictive value across every merged CRM record; products, balances and income come from the
account systems through their own customer keys (the bank's account->CRM map is wrong for ~2.5% of
accounts, so it is not used here); hardship comes from features.hardship_radar_customer (L3-07).

The build lands in gold._c360_customer_staging; the contract gate (pipelines/gold/gate.py, L1-11) runs
the contract's rules on it and only then may it replace gold.c360_customer.

Run: `make gold` (after `make match` and `make features`).
"""

from __future__ import annotations

import json
import time

import duckdb
import yaml

from pipelines.ingest.run import DUCKDB_PATH, REPO_ROOT

CONTRACT_PATH = REPO_ROOT / "governance" / "data_contract_c360.yaml"
STAGING = "gold._c360_customer_staging"
PUBLISHED = "gold.c360_customer"


def load_contract(path=CONTRACT_PATH) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _exists(con, schema: str, table: str) -> bool:
    return bool(con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
        [schema, table]).fetchone()[0])


def _prepare(con) -> None:
    con.execute(
        """CREATE OR REPLACE TEMP TABLE members AS
           SELECT golden_id, source_system, source_key, match_method, match_probability
           FROM gold.identity_links"""
    )
    con.execute(
        """CREATE OR REPLACE TEMP TABLE crm_members AS
           SELECT m.golden_id, c.* FROM members m
           JOIN curated.customers c ON m.source_system = 'crm' AND c.crm_customer_id = m.source_key"""
    )
    # Survivor CRM record: latest effective version (ties: most recently updated, then lowest ID).
    con.execute(
        """CREATE OR REPLACE TEMP TABLE survivor AS
           SELECT * FROM crm_members
           QUALIFY row_number() OVER (PARTITION BY golden_id
                   ORDER BY effective_from_ts DESC NULLS LAST, last_profile_update_ts DESC NULLS LAST, crm_customer_id) = 1"""
    )
    # Most restrictive value across every merged CRM record.
    con.execute(
        """CREATE OR REPLACE TEMP TABLE crm_flags AS
           SELECT golden_id, count(*) AS crm_records,
                  -- POL-COLL-001 §5.3: the National DNCL covers telemarketing only and does not block
                  -- collection contact, so it is deliberately not part of either flag.
                  bool_or(coalesce(cease_communication_flag, false)) AS do_not_contact,
                  bool_or(coalesce(internal_do_not_call_flag, false) OR coalesce(cease_communication_flag, false)) AS do_not_call,
                  bool_or(coalesce(third_party_authorised_flag, false) OR coalesce(power_of_attorney_flag, false)
                          OR coalesce(legal_representative_flag, false) OR coalesce(credit_counselling_agency_flag, false)
                          OR licensed_insolvency_trustee_name IS NOT NULL) AS third_party_authorised,
                  bool_or(coalesce(deceased_flag, false)) AS deceased_flag,
                  bool_or(coalesce(bankruptcy_flag, false) OR coalesce(consumer_proposal_flag, false)) AS insolvency_flag,
                  bool_or(coalesce(fraud_victim_flag, false)) AS fraud_victim_flag,
                  bool_or(coalesce(vulnerability_flag, false)) AS vulnerability_flag
           FROM crm_members GROUP BY 1"""
    )
    # Accounts reached through each system's own customer key.
    con.execute(
        """CREATE OR REPLACE TEMP TABLE accounts AS
           SELECT m.golden_id, 'cards' AS sys, a.card_account_id AS account_id, a.std_given_name AS g,
                  a.std_family_name AS f, a.std_date_of_birth AS d, NULL::VARCHAR AS phone, a.std_postal_code AS pc
           FROM curated.card_accounts a JOIN members m ON m.source_system = 'cards' AND m.source_key = a.std_source_customer_key
           UNION ALL
           SELECT m.golden_id, 'lending', a.loan_id, a.std_given_name, a.std_family_name, a.std_date_of_birth,
                  a.std_phone_e164, a.std_postal_code
           FROM curated.loan_accounts a JOIN members m ON m.source_system = 'lending' AND m.source_key = a.std_source_customer_key
           UNION ALL
           SELECT m.golden_id, 'core_banking', a.deposit_account_id, a.std_given_name, a.std_family_name,
                  a.std_date_of_birth, a.std_phone_e164, a.std_postal_code
           FROM curated.deposit_accounts a
           JOIN members m ON m.source_system = 'core_banking' AND m.source_key = a.std_source_customer_key"""
    )
    con.execute(
        """CREATE OR REPLACE TEMP TABLE acct_summary AS
           SELECT golden_id,
                  count(DISTINCT account_id) FILTER (WHERE sys = 'cards') AS card_account_count,
                  count(DISTINCT account_id) FILTER (WHERE sys = 'lending') AS loan_account_count,
                  count(DISTINCT account_id) FILTER (WHERE sys = 'core_banking') AS deposit_account_count,
                  mode(g) FILTER (WHERE sys = 'lending') AS lending_g, mode(f) FILTER (WHERE sys = 'lending') AS lending_f,
                  mode(g) FILTER (WHERE sys = 'cards') AS cards_g, mode(f) FILTER (WHERE sys = 'cards') AS cards_f,
                  mode(f) FILTER (WHERE sys = 'core_banking') AS dep_f,
                  mode(d) AS dob_consensus,
                  mode(phone) FILTER (WHERE sys = 'lending') AS lending_phone,
                  mode(phone) FILTER (WHERE sys = 'core_banking') AS dep_phone,
                  mode(pc) FILTER (WHERE sys = 'lending') AS lending_pc, mode(pc) FILTER (WHERE sys = 'cards') AS cards_pc
           FROM accounts GROUP BY 1"""
    )
    con.execute(
        """CREATE OR REPLACE TEMP TABLE bureau AS
           SELECT m.golden_id, e.std_given_name AS g, e.std_family_name AS f, e.std_date_of_birth AS d,
                  e.std_postal_code AS pc, e.risk_score, e.pull_date
           FROM curated.external e JOIN members m ON m.source_system = 'core_banking' AND m.source_key = e.bank_subject_ref
           QUALIFY row_number() OVER (PARTITION BY m.golden_id ORDER BY e.pull_date DESC NULLS LAST, e.bureau_request_id) = 1"""
    )
    con.execute(
        """CREATE OR REPLACE TEMP TABLE balances AS
           WITH latest AS (
               SELECT s.account_id, s.month_end_date, s.balance, s.dpd FROM curated.account_monthly_snapshot s
               QUALIFY row_number() OVER (PARTITION BY s.account_id ORDER BY s.month_end_date DESC) = 1)
           SELECT a.golden_id, max(l.month_end_date) AS latest_snapshot_date, sum(l.balance) AS total_balance_latest,
                  max(l.dpd)::INTEGER AS max_dpd_latest
           FROM latest l JOIN (SELECT DISTINCT golden_id, account_id FROM accounts) a USING (account_id) GROUP BY 1"""
    )
    con.execute(
        """CREATE OR REPLACE TEMP TABLE income AS
           WITH monthly AS (
               SELECT a.golden_id, s.credit_month, sum(s.credit_amount_total) AS amount, max(s.last_credit_date) AS last_date
               FROM curated.salary_credit_history s
               JOIN (SELECT DISTINCT golden_id, account_id FROM accounts WHERE sys = 'core_banking') a
                 ON a.account_id = s.deposit_account_id
               GROUP BY 1, 2),
           ranked AS (SELECT *, row_number() OVER (PARTITION BY golden_id ORDER BY credit_month DESC) AS rk FROM monthly)
           SELECT golden_id, avg(amount) FILTER (WHERE rk <= 3) AS salary_credit_avg_3m, max(last_date) AS last_salary_credit_date
           FROM ranked GROUP BY 1"""
    )
    con.execute(
        """CREATE OR REPLACE TEMP TABLE open_cases AS
           SELECT g.golden_id, count(*)::INTEGER AS open_case_count, list(cc.case_id ORDER BY cc.case_id) AS open_case_ids,
                  sum(cc.total_overdue) AS total_overdue_open, max(cc.current_dpd)::INTEGER AS max_current_dpd_open
           FROM curated.collections_cases cc JOIN gold.crm_golden_id g ON g.crm_customer_id = cc.coll_customer_ref
           WHERE cc.outcome IS NULL GROUP BY 1"""
    )
    con.execute(
        """CREATE OR REPLACE TEMP TABLE id_summary AS
           SELECT golden_id,
                  coalesce(list(source_key ORDER BY source_key) FILTER (WHERE source_system = 'crm'), []) AS crm_customer_ids,
                  to_json({'crm': coalesce(list(source_key ORDER BY source_key) FILTER (WHERE source_system = 'crm'), []),
                           'cards': coalesce(list(source_key ORDER BY source_key) FILTER (WHERE source_system = 'cards'), []),
                           'lending': coalesce(list(source_key ORDER BY source_key) FILTER (WHERE source_system = 'lending'), []),
                           'core_banking': coalesce(list(source_key ORDER BY source_key) FILTER (WHERE source_system = 'core_banking'), []),
                           'collections': coalesce(list(source_key ORDER BY source_key) FILTER (WHERE source_system = 'collections'), [])})
                    AS source_ids,
                  count(DISTINCT source_system)::INTEGER AS source_system_count,
                  CASE WHEN count(*) = 1 THEN 'unlinked'
                       WHEN bool_or(match_method = 'probabilistic') THEN 'probabilistic'
                       WHEN bool_or(match_method = 'manual') THEN 'manual' ELSE 'exact' END AS match_method,
                  CASE WHEN count(*) = 1 THEN NULL ELSE min(match_probability) END AS match_confidence_min
           FROM members GROUP BY 1"""
    )
    con.execute(
        """CREATE OR REPLACE TEMP TABLE rel_counts AS
           SELECT golden_id, count(*)::INTEGER AS relationship_count FROM (
               SELECT golden_id_a AS golden_id FROM gold.identity_relationships
               UNION ALL SELECT golden_id_b FROM gold.identity_relationships WHERE golden_id_b IS NOT NULL)
           GROUP BY 1"""
    )
    if _exists(con, "features", "hardship_radar_customer"):
        con.execute("""CREATE OR REPLACE TEMP TABLE hardship AS
                       SELECT golden_id, hardship_level, hardship_reason, hardship_evidence_ids, hardship_signal_conflict
                       FROM features.hardship_radar_customer""")
    else:
        con.execute("""CREATE OR REPLACE TEMP TABLE hardship (golden_id VARCHAR, hardship_level VARCHAR,
                       hardship_reason VARCHAR, hardship_evidence_ids VARCHAR[], hardship_signal_conflict BOOLEAN)""")


def build_staging(con: duckdb.DuckDBPyConnection, contract: dict) -> int:
    _prepare(con)
    version = contract["version"]
    con.execute(
        f"""CREATE OR REPLACE TABLE {STAGING} AS
            SELECT i.golden_id,
                   s.crm_customer_id AS survivor_crm_customer_id,
                   i.crm_customer_ids,
                   i.source_ids,
                   i.source_system_count,
                   i.match_method,
                   i.match_confidence_min::DOUBLE AS match_confidence_min,
                   coalesce(r.relationship_count, 0) AS relationship_count,
                   to_json({{
                       'person': CASE WHEN s.crm_customer_id IS NOT NULL THEN 'curated.customers ' || s.crm_customer_id || ' (survivor CRM record)'
                                      WHEN b.golden_id IS NOT NULL THEN 'curated.external (latest bureau pull)'
                                      WHEN a.golden_id IS NOT NULL THEN 'curated.loan_accounts / card_accounts / deposit_accounts'
                                      ELSE NULL END,
                       'contact_permissions': CASE WHEN s.crm_customer_id IS NOT NULL
                           THEN 'survivor CRM record; restrictions = most restrictive of ' || cf.crm_records || ' CRM record(s)' END,
                       'products_and_balances': 'account systems via their own customer keys; account_monthly_snapshot latest month-end per account',
                       'income': 'curated.salary_credit_history, last 3 credit months',
                       'bureau': CASE WHEN b.pull_date IS NOT NULL THEN 'curated.external pull ' || b.pull_date END,
                       'hardship': CASE WHEN h.hardship_level IS NOT NULL THEN 'features.hardship_radar_customer' END
                   }}) AS field_lineage,
                   coalesce(s.std_given_name, b.g, a.lending_g, a.cards_g) AS given_name,
                   coalesce(s.std_family_name, b.f, a.lending_f, a.cards_f, a.dep_f) AS family_name,
                   coalesce(s.std_date_of_birth, a.dob_consensus, b.d) AS date_of_birth,
                   coalesce(s.std_phone_e164, a.lending_phone, a.dep_phone) AS primary_phone_e164,
                   s.std_email AS email,
                   coalesce(s.std_postal_code, b.pc, a.lending_pc, a.cards_pc) AS postal_code,
                   left(coalesce(s.std_postal_code, b.pc, a.lending_pc, a.cards_pc), 3) AS fsa,
                   s.province_code,
                   s.preferred_language,
                   s.time_zone,
                   s.consent_call, s.consent_sms, s.consent_email, s.consent_letter, s.consent_autodialer,
                   coalesce(cf.do_not_contact, false) AS do_not_contact,
                   coalesce(cf.do_not_call, false) AS do_not_call,
                   s.permitted_call_start_local, s.permitted_call_end_local,
                   coalesce(cf.third_party_authorised, false) AS third_party_authorised,
                   coalesce(cf.deceased_flag, false) AS deceased_flag,
                   coalesce(cf.insolvency_flag, false) AS insolvency_flag,
                   coalesce(cf.fraud_victim_flag, false) AS fraud_victim_flag,
                   coalesce(cf.vulnerability_flag, false) AS vulnerability_flag,
                   s.customer_status,
                   coalesce(a.card_account_count, 0)::INTEGER AS card_account_count,
                   coalesce(a.loan_account_count, 0)::INTEGER AS loan_account_count,
                   coalesce(a.deposit_account_count, 0)::INTEGER AS deposit_account_count,
                   bal.latest_snapshot_date::DATE AS latest_snapshot_date, bal.total_balance_latest::DOUBLE AS total_balance_latest,
                   bal.max_dpd_latest::INTEGER AS max_dpd_latest,
                   inc.salary_credit_avg_3m::DOUBLE AS salary_credit_avg_3m, inc.last_salary_credit_date::DATE AS last_salary_credit_date,
                   coalesce(oc.open_case_count, 0) AS open_case_count,
                   coalesce(oc.open_case_ids, []::VARCHAR[]) AS open_case_ids,
                   oc.total_overdue_open::DOUBLE AS total_overdue_open, oc.max_current_dpd_open::INTEGER AS max_current_dpd_open,
                   b.risk_score::INTEGER AS bureau_risk_score, b.pull_date::DATE AS bureau_pull_date,
                   h.hardship_level, h.hardship_reason, h.hardship_evidence_ids, h.hardship_signal_conflict,
                   now()::TIMESTAMP AS built_at,
                   '{version}' AS contract_version
            FROM id_summary i
            LEFT JOIN survivor s USING (golden_id)
            LEFT JOIN crm_flags cf USING (golden_id)
            LEFT JOIN acct_summary a USING (golden_id)
            LEFT JOIN bureau b USING (golden_id)
            LEFT JOIN balances bal USING (golden_id)
            LEFT JOIN income inc USING (golden_id)
            LEFT JOIN open_cases oc USING (golden_id)
            LEFT JOIN rel_counts r USING (golden_id)
            LEFT JOIN hardship h USING (golden_id)"""
    )
    return con.execute(f"SELECT count(*) FROM {STAGING}").fetchone()[0]


def schema_diff(con: duckdb.DuckDBPyConnection, contract: dict, table: str = STAGING) -> dict:
    """Contract vs built table: missing, undeclared and mistyped columns (empty dict = match)."""
    want = {c["name"]: c["type"].upper() for c in contract["schema"]}
    have = {n: t.upper() for n, t, *_ in con.execute(f"DESCRIBE {table}").fetchall()}
    diff = {
        "missing": sorted(set(want) - set(have)),
        "undeclared": sorted(set(have) - set(want)),
        "mistyped": sorted(f"{c}: contract {want[c]}, built {have[c]}" for c in set(want) & set(have) if want[c] != have[c]),
    }
    return {k: v for k, v in diff.items() if v}


def build_fact_tables(con: duckdb.DuckDBPyConnection) -> dict:
    """gold.collections_cases and gold.promises_to_pay: curated rows + golden_id (plan §7)."""
    con.execute("""CREATE OR REPLACE TABLE gold.collections_cases AS
                   SELECT g.golden_id, cc.* FROM curated.collections_cases cc
                   LEFT JOIN gold.crm_golden_id g ON g.crm_customer_id = cc.coll_customer_ref""")
    con.execute("""CREATE OR REPLACE TABLE gold.promises_to_pay AS
                   SELECT g.golden_id, p.* FROM curated.promises_to_pay p
                   LEFT JOIN gold.crm_golden_id g ON g.crm_customer_id = p.crm_customer_id""")
    return {t: con.execute(f"SELECT count(*), count(golden_id) FROM gold.{t}").fetchone()
            for t in ("collections_cases", "promises_to_pay")}


def publish(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(f"CREATE OR REPLACE TABLE {PUBLISHED} AS SELECT * FROM {STAGING}")


def summary(con: duckdb.DuckDBPyConnection, table: str = PUBLISHED) -> dict:
    row = con.execute(
        f"""SELECT count(*), count(survivor_crm_customer_id), count_if(open_case_count > 0),
                   count(hardship_level), count_if(hardship_level = 'clear'), count_if(do_not_contact), count_if(do_not_call),
                   count_if(card_account_count + loan_account_count + deposit_account_count > 0),
                   count(bureau_risk_score), count(salary_credit_avg_3m)
            FROM {table}"""
    ).fetchone()
    keys = ["golden_customers", "with_crm_record", "with_open_case", "with_hardship_level", "hardship_clear",
            "do_not_contact", "do_not_call", "with_accounts", "with_bureau_score", "with_salary_credits"]
    return dict(zip(keys, row))


def main() -> None:
    t0 = time.time()
    con = duckdb.connect(str(DUCKDB_PATH))
    tmp = REPO_ROOT / "data" / "duckdb_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    con.execute("SET memory_limit = '4GB'")
    con.execute(f"SET temp_directory = '{tmp.as_posix()}'")
    con.execute("SET preserve_insertion_order = false")
    for schema, table in [("gold", "identity_links"), ("curated", "customers")]:
        if not _exists(con, schema, table):
            raise SystemExit(f"{schema}.{table} not found — run `make curate` and `make match` first.")
    contract = load_contract()
    n = build_staging(con, contract)
    facts = build_fact_tables(con)
    from pipelines.gold import gate  # the gate decides whether staging replaces the published table (L1-11)
    run = gate.decide(con, contract)
    s = summary(con) if _exists(con, "gold", "c360_customer") else {}
    con.close()
    print(f"{STAGING}: {n:,} rows built in {time.time() - t0:.0f}s -> contract gate: {run['decision'].upper()} "
          f"(run {run['run_id']}, contract {contract['version']})")
    for r in run["rule_results"]:
        mark = "ok  " if r["passed"] else ("FAIL" if r["severity"] == "critical" else "warn")
        print(f"  {mark} {r['id']} {r['name']}")
    if run["explanation"]:
        print(f"\nWhy it was blocked ({run['explanation_source']}):\n{run['explanation']}")
    print(json.dumps({"published_c360": s, "facts_rows_and_with_golden_id": facts}, indent=1))
    if run["decision"] != "published":
        raise SystemExit(f"Build not published; {PUBLISHED} kept at its previous version. "
                         f"If only the schema changed: python3 -m pipelines.gold.gate approve --run-id {run['run_id']} --by <name>")


if __name__ == "__main__":
    main()
