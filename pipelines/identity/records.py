"""One identity record per node (source_system:source_key) for probabilistic matching (L1-07).

Built from the std_* columns curate (L1-04) derived with the approved field mapping (L1-03).
A node with several accounts (a card customer with two cards) takes the most common value
of each field. A CIF node merges the deposit record with the bureau record of the same CIF
(deposit first). `national_id_hash` and `duplicate_of_crm_id` are carried only for
evaluation — the model never sees them, so precision/recall measured on them stays honest.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

RECORDS_SQL = """
CREATE OR REPLACE TEMP TABLE id_records AS
WITH crm AS (
    SELECT 'crm:' || crm_customer_id AS unique_id, 'crm' AS source_system,
           std_given_name AS given_name, left(std_given_name, 1) AS given_initial, std_family_name AS family_name,
           std_date_of_birth AS dob, std_phone_e164 AS phone_e164, std_phone_e164 AS phone_pattern,
           std_postal_code AS postal_code, std_fsa AS fsa, std_email AS email,
           national_id_hash AS eval_national_id_hash, duplicate_of_crm_id AS eval_duplicate_of
    FROM {db}.curated.customers),
cards AS (
    SELECT 'cards:' || std_source_customer_key, 'cards',
           mode(std_given_name), mode(std_given_initial), mode(std_family_name), mode(std_date_of_birth),
           mode(CASE WHEN std_phone_pattern NOT LIKE '%\\_%' ESCAPE '\\' THEN std_phone_pattern END), mode(std_phone_pattern),
           mode(std_postal_code), mode(std_fsa), NULL, NULL, NULL
    FROM {db}.curated.card_accounts WHERE std_source_customer_key IS NOT NULL GROUP BY std_source_customer_key),
lending AS (
    SELECT 'lending:' || std_source_customer_key, 'lending',
           mode(std_given_name), mode(std_given_initial), mode(std_family_name), mode(std_date_of_birth),
           mode(std_phone_e164), mode(std_phone_e164), mode(std_postal_code), mode(std_fsa), NULL, NULL, NULL
    FROM {db}.curated.loan_accounts WHERE std_source_customer_key IS NOT NULL GROUP BY std_source_customer_key),
dep AS (
    SELECT std_source_customer_key AS cif,
           mode(std_given_name) g, mode(std_given_initial) i, mode(std_family_name) f, mode(std_date_of_birth) d,
           mode(std_phone_e164) p, mode(std_postal_code) pc, mode(std_fsa) fs
    FROM {db}.curated.deposit_accounts WHERE std_source_customer_key IS NOT NULL GROUP BY 1),
bur AS (
    SELECT bank_subject_ref AS cif,
           mode(std_given_name) g, mode(std_given_initial) i, mode(std_family_name) f, mode(std_date_of_birth) d,
           mode(std_postal_code) pc, mode(std_fsa) fs
    FROM {db}.curated.external WHERE bank_subject_ref IS NOT NULL GROUP BY 1),
cif AS (
    SELECT 'core_banking:' || coalesce(dep.cif, bur.cif), 'core_banking',
           coalesce(dep.g, bur.g), coalesce(dep.i, bur.i), coalesce(dep.f, bur.f), coalesce(dep.d, bur.d),
           dep.p, dep.p, coalesce(dep.pc, bur.pc), coalesce(dep.fs, bur.fs), NULL, NULL, NULL
    FROM dep FULL JOIN bur ON dep.cif = bur.cif)
SELECT * FROM crm UNION ALL SELECT * FROM cards UNION ALL SELECT * FROM lending UNION ALL SELECT * FROM cif
"""


NICKNAMES_CSV = Path(__file__).resolve().parents[2] / "config" / "given_name_groups.csv"


def build(con: duckdb.DuckDBPyConnection, db: str = "compass", nicknames=NICKNAMES_CSV) -> int:
    con.execute(RECORDS_SQL.format(db=db))
    # Common-knowledge nickname groups (BILL ~ WILLIAM); written by hand, not mined from this data,
    # so the held-out duplicate labels stay unseen. A name can sit in several groups (ALEX).
    con.execute(
        f"""CREATE OR REPLACE TEMP TABLE id_records AS
            SELECT r.*, g.groups AS given_groups FROM id_records r
            LEFT JOIN (SELECT name, list(group_name ORDER BY group_name) AS groups
                       FROM read_csv('{nicknames.as_posix()}', header = true, all_varchar = true) GROUP BY 1) g
              ON g.name = r.given_name"""
    )
    return con.execute("SELECT count(*) FROM id_records").fetchone()[0]
