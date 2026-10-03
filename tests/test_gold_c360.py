"""L1-10 golden customer record on a tiny synthetic curated + identity layer, built to the real contract."""
import datetime

import duckdb
import pytest

from pipelines.gold import run as gold

D = datetime.date
TS = datetime.datetime


@pytest.fixture
def con():
    c = duckdb.connect()
    for s in ("curated", "gold", "features"):
        c.execute(f"CREATE SCHEMA {s}")
    # Person G1 = two CRM records (A old, B newer) + a card; person G2 = one CRM record with only a DNCL flag.
    c.execute("""CREATE TABLE curated.customers AS SELECT * FROM (VALUES
        ('A', 'JOHN', 'SMITH', DATE '1980-01-01', '+14165550100', 'old@example.ca', 'M5V 2T6', 'M5V', 'ON', 'en', 'ET',
         true, true, true, true, false, false, false, false, false, false, false, NULL, true, false, false, false, false, 'active',
         TIMESTAMP '2020-01-01 00:00:00', TIMESTAMP '2020-01-01 00:00:00', '09:00', '20:00'),
        ('B', 'JOHN', 'SMITH', DATE '1980-01-01', '+14165550199', 'new@example.ca', 'M5V 2T6', 'M5V', 'ON', 'en', 'ET',
         true, false, true, true, false, false, false, true, false, false, false, NULL, false, false, false, false, false, 'active',
         TIMESTAMP '2024-01-01 00:00:00', TIMESTAMP '2024-01-01 00:00:00', '09:00', '20:00'),
        ('C', 'ANNA', 'LEE', DATE '1990-02-02', '+16045550123', NULL, 'V6B 1A1', 'V6B', 'BC', 'en', 'PT',
         true, true, true, true, false, true, false, false, false, false, false, NULL, false, false, false, false, false, 'active',
         TIMESTAMP '2022-01-01 00:00:00', TIMESTAMP '2022-01-01 00:00:00', '09:00', '20:00')
      ) t(crm_customer_id, std_given_name, std_family_name, std_date_of_birth, std_phone_e164, std_email, std_postal_code,
          std_fsa, province_code, preferred_language, time_zone, consent_call, consent_sms, consent_email, consent_letter,
          consent_autodialer, national_dncl_flag, internal_do_not_call_flag, cease_communication_flag,
          third_party_authorised_flag, power_of_attorney_flag, legal_representative_flag, licensed_insolvency_trustee_name,
          deceased_flag, bankruptcy_flag, consumer_proposal_flag, fraud_victim_flag, vulnerability_flag, customer_status,
          effective_from_ts, last_profile_update_ts, permitted_call_start_local, permitted_call_end_local)""")
    c.execute("ALTER TABLE curated.customers ADD COLUMN credit_counselling_agency_flag BOOLEAN DEFAULT false")
    c.execute("""CREATE TABLE curated.card_accounts AS SELECT * FROM (VALUES
        ('C-1', 'CX1', NULL::VARCHAR, 'SMITH', DATE '1980-01-01', 'M5V 2T6')
      ) t(card_account_id, std_source_customer_key, std_given_name, std_family_name, std_date_of_birth, std_postal_code)""")
    c.execute("""CREATE TABLE curated.loan_accounts (loan_id VARCHAR, std_source_customer_key VARCHAR, std_given_name VARCHAR,
        std_family_name VARCHAR, std_date_of_birth DATE, std_phone_e164 VARCHAR, std_postal_code VARCHAR)""")
    c.execute("""CREATE TABLE curated.deposit_accounts (deposit_account_id VARCHAR, std_source_customer_key VARCHAR,
        std_given_name VARCHAR, std_family_name VARCHAR, std_date_of_birth DATE, std_phone_e164 VARCHAR, std_postal_code VARCHAR)""")
    c.execute("""CREATE TABLE curated.external (bureau_request_id VARCHAR, bank_subject_ref VARCHAR, std_given_name VARCHAR,
        std_family_name VARCHAR, std_date_of_birth DATE, std_postal_code VARCHAR, risk_score BIGINT, pull_date DATE)""")
    c.execute("""CREATE TABLE curated.account_monthly_snapshot AS SELECT * FROM (VALUES
        ('C-1', DATE '2026-03-31', 900.0, 10), ('C-1', DATE '2026-06-30', 1200.0, 45)
      ) t(account_id, month_end_date, balance, dpd)""")
    c.execute("""CREATE TABLE curated.salary_credit_history (deposit_account_id VARCHAR, credit_month VARCHAR,
        credit_amount_total DOUBLE, last_credit_date DATE)""")
    c.execute("""CREATE TABLE curated.collections_cases AS SELECT * FROM (VALUES
        ('CS-1', 'B', NULL, 1200.0, 45), ('CS-2', 'A', 'cured', 50.0, 0)
      ) t(case_id, coll_customer_ref, outcome, total_overdue, current_dpd)""")
    c.execute("CREATE TABLE curated.promises_to_pay AS SELECT 'P-1' AS ptp_id, 'B' AS crm_customer_id")
    c.execute("""CREATE TABLE gold.identity_links AS SELECT * FROM (VALUES
        ('crm', 'A', 'G1', 'exact', 1.0), ('crm', 'B', 'G1', 'exact', 1.0), ('cards', 'CX1', 'G1', 'probabilistic', 0.97),
        ('collections', 'B', 'G1', 'exact', 1.0), ('crm', 'C', 'G2', 'unlinked', NULL)
      ) t(source_system, source_key, golden_id, match_method, match_probability)""")
    c.execute("""CREATE VIEW gold.crm_golden_id AS SELECT source_key AS crm_customer_id, golden_id
                 FROM gold.identity_links WHERE source_system = 'crm'""")
    c.execute("""CREATE TABLE gold.identity_relationships (golden_id_a VARCHAR, golden_id_b VARCHAR,
        related_source_system VARCHAR, related_source_key VARCHAR, relationship VARCHAR, evidence VARCHAR, evidence_count BIGINT)""")
    c.execute("""CREATE TABLE features.hardship_radar_customer AS SELECT 'G1' AS golden_id, 'clear' AS hardship_level,
        'job_loss' AS hardship_reason, ['N-1'] AS hardship_evidence_ids, false AS hardship_signal_conflict""")
    gold.build_staging(c, gold.load_contract())
    return c


def row(con, gid):
    cols = [d[0] for d in con.execute(f"SELECT * FROM {gold.STAGING} LIMIT 0").description]
    return dict(zip(cols, con.execute(f"SELECT * FROM {gold.STAGING} WHERE golden_id = ?", [gid]).fetchone()))


def test_schema_matches_the_contract(con):
    assert gold.schema_diff(con, gold.load_contract()) == {}


def test_survivor_is_latest_effective_crm_record(con):
    r = row(con, "G1")
    assert r["survivor_crm_customer_id"] == "B"
    assert r["email"] == "new@example.ca" and r["primary_phone_e164"] == "+14165550199"
    assert sorted(r["crm_customer_ids"]) == ["A", "B"]


def test_restrictions_are_most_restrictive_across_merged_records(con):
    r = row(con, "G1")
    assert r["do_not_contact"] is True and r["do_not_call"] is True   # B: cease-communication
    assert r["deceased_flag"] is True                                  # only A says so — still wins
    assert r["consent_sms"] is False                                   # consents come from the survivor


def test_national_dncl_alone_does_not_block_collection_contact(con):
    r = row(con, "G2")  # POL-COLL-001 §5.3
    assert r["do_not_contact"] is False and r["do_not_call"] is False


def test_products_balances_cases_and_hardship(con):
    r = row(con, "G1")
    assert r["card_account_count"] == 1
    assert r["latest_snapshot_date"] == D(2026, 6, 30) and r["total_balance_latest"] == 1200.0 and r["max_dpd_latest"] == 45
    assert r["open_case_count"] == 1 and r["open_case_ids"] == ["CS-1"]  # CS-2 has an outcome -> not open
    assert r["match_method"] == "probabilistic" and r["match_confidence_min"] == pytest.approx(0.97)
    assert (r["hardship_level"], r["hardship_evidence_ids"]) == ("clear", ["N-1"])


def test_fact_tables_carry_golden_id(con):
    out = gold.build_fact_tables(con)
    assert out["collections_cases"] == (2, 2) and out["promises_to_pay"] == (1, 1)
