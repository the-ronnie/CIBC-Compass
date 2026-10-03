"""L1-06 pass 1 on a tiny synthetic curated layer: which exact links are accepted, which are not."""
import duckdb
import pytest

from pipelines.identity import exact


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute("CREATE SCHEMA curated")
    c.execute("""CREATE TABLE curated.customers AS SELECT * FROM (VALUES
        ('CRM-A', DATE '1980-01-01', 'SMITH', 'JOHN', 'h1', NULL),
        ('CRM-B', DATE '1980-01-01', 'SMITH', 'JACK', 'h1', 'CRM-A'),   -- duplicate record, nickname
        ('CRM-C', DATE '2000-05-05', 'LEE',   'ANNA', 'h2', NULL),
        ('CRM-D', DATE '1990-07-07', 'NG',    'MAYA', 'h3', NULL)
      ) t(crm_customer_id, std_date_of_birth, std_family_name, std_given_name, national_id_hash, duplicate_of_crm_id)""")
    c.execute("""CREATE TABLE curated.collections_cases AS SELECT * FROM (VALUES
        ('CRM-A', NULL), ('CRM-Z', NULL)) t(coll_customer_ref, outcome)""")
    c.execute("""CREATE TABLE curated.card_accounts AS SELECT * FROM (VALUES
        ('C-1', 'CX1', DATE '1980-01-01', 'SMITH', NULL, 'J'),       -- same person as CRM-A (initial only)
        ('C-2', 'CX2', DATE '1975-03-03', 'JONES', 'PETER', 'P'),    -- bridge points at CRM-A: wrong person
        ('C-3', 'CX3', DATE '1990-07-07', 'PATEL', 'MAYA', 'M')      -- CRM-D after a surname change
      ) t(card_account_id, std_source_customer_key, std_date_of_birth, std_family_name, std_given_name, std_given_initial)""")
    c.execute("""CREATE TABLE curated.loan_accounts AS SELECT * FROM (VALUES
        ('L-1', 'B1', DATE '2000-05-05', 'LEE', 'AMY', 'A', NULL)     -- twin of CRM-C: same DOB+surname, other name
      ) t(loan_id, std_source_customer_key, std_date_of_birth, std_family_name, std_given_name, std_given_initial, pad_source_account)""")
    c.execute("""CREATE TABLE curated.deposit_accounts AS SELECT * FROM (VALUES
        ('D-1', '0000000001', NULL::DATE, 'LEE', NULL::VARCHAR, 'A')  -- initials only, no DOB: too weak
      ) t(deposit_account_id, std_source_customer_key, std_date_of_birth, std_family_name, std_given_name, std_given_initial)""")
    c.execute("""CREATE TABLE curated.account_monthly_snapshot AS SELECT * FROM (VALUES
        ('C-1', 'CRM-A'), ('C-2', 'CRM-A'), ('C-3', 'CRM-D'), ('L-1', 'CRM-C'), ('D-1', 'CRM-C')
      ) t(account_id, crm_customer_id)""")
    c.execute("CREATE TABLE curated.salary_credit_history (deposit_account_id VARCHAR, crm_customer_id VARCHAR)")
    exact.run(c)
    return c


def gid(con, system, key):
    return con.execute("SELECT golden_id FROM gold.identity_links WHERE source_system = ? AND source_key = ?",
                       [system, key]).fetchone()[0]


def test_bridge_with_agreeing_identity_links(con):
    assert gid(con, "cards", "CX1") == gid(con, "crm", "CRM-A")


def test_bridge_to_a_different_person_is_rejected(con):
    assert gid(con, "cards", "CX2") != gid(con, "crm", "CRM-A")
    rule = con.execute("SELECT accepted, rule FROM gold.identity_edges_pass1 WHERE node_a = 'cards:CX2'").fetchone()
    assert rule == (False, "rejected")


def test_duplicate_crm_records_merge_on_national_id_and_dob_despite_nickname(con):
    assert gid(con, "crm", "CRM-B") == gid(con, "crm", "CRM-A")


def test_surname_change_links_on_dob_and_given_name(con):
    assert gid(con, "cards", "CX3") == gid(con, "crm", "CRM-D")


def test_twins_with_same_dob_and_surname_are_not_merged(con):
    assert gid(con, "lending", "B1") != gid(con, "crm", "CRM-C")


def test_initials_without_dob_do_not_link(con):
    assert gid(con, "core_banking", "0000000001") != gid(con, "crm", "CRM-C")


def test_every_case_customer_gets_a_golden_id_even_if_missing_from_crm(con):
    assert gid(con, "collections", "CRM-Z") == gid(con, "crm", "CRM-Z")
    assert con.execute("SELECT golden_id FROM gold.crm_golden_id WHERE crm_customer_id = 'CRM-Z'").fetchone()


def test_one_row_per_node_and_methods(con):
    rows, distinct = con.execute(
        "SELECT count(*), count(DISTINCT (source_system, source_key)) FROM gold.identity_links").fetchone()
    assert rows == distinct
    assert {r[0] for r in con.execute("SELECT DISTINCT match_method FROM gold.identity_links").fetchall()} == {"exact", "unlinked"}
