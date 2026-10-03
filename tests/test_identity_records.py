"""L1-07 record builder and model settings on tiny synthetic data (no Splink training here)."""
import datetime

import duckdb
import pytest

from pipelines.identity import probabilistic, records

D = datetime.date


@pytest.fixture
def con():
    c = duckdb.connect()
    c.execute("ATTACH ':memory:' AS compass")
    c.execute("CREATE SCHEMA compass.curated")
    c.execute("""CREATE TABLE compass.curated.customers AS SELECT * FROM (VALUES
        ('CRM-A', 'JOHN', 'SMITH', DATE '1980-01-01', '+15874400935', 'T2N 1A1', 'T2N', 'j@example.ca', 'h1', NULL)
      ) t(crm_customer_id, std_given_name, std_family_name, std_date_of_birth, std_phone_e164, std_postal_code, std_fsa,
          std_email, national_id_hash, duplicate_of_crm_id)""")
    c.execute("""CREATE TABLE compass.curated.card_accounts AS SELECT * FROM (VALUES
        ('CX1', NULL, 'J', 'SMITH', DATE '1980-01-01', '+1587440__35', 'T2N 1A1', 'T2N'),
        ('CX1', NULL, 'J', 'SMITH', DATE '1980-01-01', '+1587440__35', 'T2N 1A1', 'T2N')
      ) t(std_source_customer_key, std_given_name, std_given_initial, std_family_name, std_date_of_birth,
          std_phone_pattern, std_postal_code, std_fsa)""")
    c.execute("""CREATE TABLE compass.curated.loan_accounts (std_source_customer_key VARCHAR, std_given_name VARCHAR,
        std_given_initial VARCHAR, std_family_name VARCHAR, std_date_of_birth DATE, std_phone_e164 VARCHAR,
        std_postal_code VARCHAR, std_fsa VARCHAR)""")
    c.execute("""CREATE TABLE compass.curated.deposit_accounts AS SELECT * FROM (VALUES
        ('0000000001', NULL::VARCHAR, 'J', 'SMITH', NULL::DATE, '+15874400935', 'T2N 1A1', 'T2N')
      ) t(std_source_customer_key, std_given_name, std_given_initial, std_family_name, std_date_of_birth,
          std_phone_e164, std_postal_code, std_fsa)""")
    c.execute("""CREATE TABLE compass.curated.external AS SELECT * FROM (VALUES
        ('0000000001', 'JOHN', 'J', 'SMITH', DATE '1980-01-01', 'T2N 1A1', 'T2N'),
        ('0000000002', 'ANNA', 'A', 'LEE',   DATE '1990-02-02', 'M5V 2T6', 'M5V')
      ) t(bank_subject_ref, std_given_name, std_given_initial, std_family_name, std_date_of_birth,
          std_postal_code, std_fsa)""")
    records.build(c)
    return c


def row(con, uid):
    cols = [d[0] for d in con.execute("SELECT * FROM id_records LIMIT 0").description]
    return dict(zip(cols, con.execute("SELECT * FROM id_records WHERE unique_id = ?", [uid]).fetchone()))


def test_one_record_per_node(con):
    assert con.execute("SELECT count(*), count(DISTINCT unique_id) FROM id_records").fetchone() == (4, 4)


def test_cif_merges_deposit_and_bureau_deposit_first(con):
    r = row(con, "core_banking:0000000001")
    assert r["phone_e164"] == "+15874400935"   # deposit only has it
    assert r["dob"] == D(1980, 1, 1)           # deposit has none -> bureau fills it
    assert r["given_name"] == "JOHN"           # deposit has initials only -> bureau's full name
    assert row(con, "core_banking:0000000002")["family_name"] == "LEE"  # bureau-only CIF still a record


def test_masked_card_phone_keeps_pattern_but_no_exact_phone(con):
    r = row(con, "cards:CX1")
    assert r["phone_e164"] is None and r["phone_pattern"] == "+1587440__35"


def test_evaluation_columns_only_on_crm(con):
    assert row(con, "crm:CRM-A")["eval_national_id_hash"] == "h1"
    assert row(con, "cards:CX1")["eval_national_id_hash"] is None


def test_settings_build_with_custom_levels():
    s = probabilistic.settings()
    assert len(s.comparisons) == 6
    assert len(s.blocking_rules_to_generate_predictions) == len(probabilistic.BLOCKING_RULES)


@pytest.mark.parametrize("prob,g_given,g_dob,band", [
    (0.999, 4, 4, "auto_link"),   # exact name + exact DOB
    (0.999, 3, 4, "auto_link"),   # nickname (BILL ~ WILLIAM) + exact DOB
    (0.999, 1, 4, "auto_link"),   # initial-only source (deposit 'SMITH J') + exact DOB
    (0.999, 0, 4, "related"),     # twins / household: same DOB, different given name
    (0.999, 4, 0, "review"),      # same name, DOB far apart: a human decides
    (0.85, 4, 4, "review"),       # name fits but score below auto-link
    (0.85, 0, 1, "related"),
])
def test_band_rules(prob, g_given, g_dob, band):
    sql = f"SELECT {probabilistic.BAND_SQL} FROM (SELECT ? AS match_probability, ? AS gamma_given_name, ? AS gamma_dob)"
    assert duckdb.connect().execute(sql, [prob, g_given, g_dob]).fetchone()[0] == band
