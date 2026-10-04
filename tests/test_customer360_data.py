"""Unit tests for app/customer360_data.py — APP-03 (the Customer 360 page's data layer).

Built on a small database with the column names Layer 1 publishes (pipelines/identity/cluster.py,
pipelines/curate). The two things to attack: who may open a customer, and that a search can't be used to
find out whether somebody exists.
"""
import json

import duckdb
import pandas as pd
import pytest

from app import customer360_data as c3

G1, G2 = "G0A1B2C3D4E5", "G9F8E7D6C5B4"


@pytest.fixture
def db(tmp_path):
    con = duckdb.connect(str(tmp_path / "c360.duckdb"))
    con.execute("CREATE SCHEMA gold; CREATE SCHEMA curated; CREATE SCHEMA features; CREATE SCHEMA ops")
    con.execute(
        """CREATE TABLE gold.identity_links (source_system VARCHAR, source_key VARCHAR, golden_id VARCHAR,
           match_method VARCHAR, match_probability DOUBLE, evidence JSON, cluster_nodes INTEGER, link_pass VARCHAR,
           linked_at TIMESTAMP)"""
    )
    ev = lambda by, crm=True, split=False: json.dumps({"linked_by": by, "in_crm_extract": crm, "split_by_validation": split})
    rows = [
        ("crm", "C-1", G1, "exact", 1.0, ev(["collections_to_crm:case"])),
        ("crm", "C-2", G1, "exact", 1.0, ev(["shared_national_id:hash"])),
        ("cards", "K1", G1, "exact", 1.0, ev(["account_bridge:snapshot"], crm=False)),
        ("lending", "L1", G1, "probabilistic", 0.93, ev(["splink:auto_link"], crm=False)),
        ("core_banking", "CIF1", G1, "exact", 1.0, ev(["loan_pad_to_deposit:pad"], crm=False)),
        ("crm", "C-3", G2, "unlinked", None, ev([])),
    ]
    for r in rows:
        con.execute("INSERT INTO gold.identity_links VALUES (?,?,?,?,?,?,?,'pass3_clustered', now())", [*r, 5 if r[2] == G1 else 1])
    con.execute(
        """CREATE TABLE gold.identity_relationships (golden_id_a VARCHAR, golden_id_b VARCHAR, related_source_system VARCHAR,
           related_source_key VARCHAR, relationship VARCHAR, evidence VARCHAR, evidence_count BIGINT)"""
    )
    con.execute("INSERT INTO gold.identity_relationships VALUES (?, NULL, 'core_banking', 'CIF9', 'joint_account_holder', 'deposit D-7', 1)", [G1])
    con.execute("INSERT INTO gold.identity_relationships VALUES (?, ?, 'crm', 'C-3', 'probable_household_or_relative', 'splink related', 1)", [G1, G2])
    con.execute(
        """CREATE TABLE curated.customers (crm_customer_id VARCHAR, first_name VARCHAR, last_name VARCHAR,
           date_of_birth DATE, primary_phone_e164 VARCHAR, email VARCHAR, city VARCHAR, province_code VARCHAR,
           gender_code VARCHAR, vulnerability_type VARCHAR, consent_call BOOLEAN, consent_sms BOOLEAN,
           consent_email BOOLEAN, cease_communication_flag BOOLEAN, vulnerability_flag BOOLEAN,
           preferred_channel VARCHAR, last_profile_update_ts TIMESTAMP)"""
    )
    con.execute("INSERT INTO curated.customers VALUES ('C-1','Ann','Lee','1980-02-03','+14165550101','ann@example.ca','Calgary','AB','F','mental_health',true,false,true,false,true,'email','2026-09-01')")
    con.execute("INSERT INTO curated.customers VALUES ('C-2','Ann','Lee','1980-02-03','+14165550101','ann@example.ca','Calgary','AB','F','mental_health',true,true,true,false,false,'sms','2026-09-20')")
    con.execute("INSERT INTO curated.customers VALUES ('C-3','Bo','Kim','1975-05-05','+14165550999','bo@example.ca','Toronto','ON','M',NULL,true,true,true,false,false,'call','2026-09-01')")
    con.execute("CREATE TABLE curated.card_accounts (card_account_id VARCHAR, std_source_customer_key VARCHAR, product_code VARCHAR, account_status VARCHAR, credit_limit DOUBLE, current_balance DOUBLE, past_due_amount DOUBLE, dpd INTEGER, dpd_bucket VARCHAR, open_date DATE, hardship_program_flag BOOLEAN)")
    con.execute("INSERT INTO curated.card_accounts VALUES ('CA-1','K1','VISA_GOLD','active',5000,2300.5,120,45,'31-60','2019-01-01',false), ('CA-9','K9','VISA','active',1,1,0,0,'current','2019-01-01',false)")
    con.execute("CREATE TABLE curated.loan_accounts (loan_id VARCHAR, std_source_customer_key VARCHAR, product_type VARCHAR, total_outstanding DOUBLE, past_due_amount DOUBLE, dpd INTEGER, dpd_bucket VARCHAR, next_due_date DATE, origination_date DATE, hardship_program_flag BOOLEAN)")
    con.execute("INSERT INTO curated.loan_accounts VALUES ('LN-1','L1','auto',18000,0,0,'current','2026-10-15','2022-03-01',false)")
    con.execute("CREATE TABLE curated.deposit_accounts (deposit_account_id VARCHAR, std_source_customer_key VARCHAR, product_type VARCHAR, account_status VARCHAR, current_balance DOUBLE, open_date DATE, nsf_count_mtd INTEGER, overdraft_used DOUBLE, payroll_deposit_flag BOOLEAN)")
    con.execute("INSERT INTO curated.deposit_accounts VALUES ('DP-1','CIF1','chequing','active',-40,'2015-06-01',2,40,true)")
    con.execute(
        """CREATE TABLE gold.nba_recommendations (recommendation_id VARCHAR, case_id VARCHAR, crm_customer_id VARCHAR,
           golden_id VARCHAR, assigned_agent_id VARCHAR, assigned_team VARCHAR, action VARCHAR, action_name VARCHAR,
           channel VARCHAR, time_slot VARCHAR, value_cad DOUBLE, approver_level VARCHAR, route_to VARCHAR,
           reason_summary VARCHAR, hardship_level VARCHAR, signal_conflict BOOLEAN, primary_product VARCHAR,
           current_bucket VARCHAR, total_overdue DOUBLE)"""
    )
    con.execute("INSERT INTO gold.nba_recommendations VALUES ('R1','CS-1','C-1',?,'AG-1','T-A','A4','Hardship','call','08-12',50,'hardship_specialist',NULL,'why','clear',true,'credit_card','31-60',900)", [G1])
    con.execute("INSERT INTO gold.nba_recommendations VALUES ('R2','CS-2','C-3',?,'AG-9','T-B','A2','Call','call','17-21',20,'agent',NULL,'why','none',false,'loan','1-30',100)", [G2])
    con.execute(
        """CREATE TABLE features.hardship_radar (case_id VARCHAR, hardship_level VARCHAR, text_level VARCHAR, income_level VARCHAR,
           hardship_reason VARCHAR, conflict_type VARCHAR, signal_conflict BOOLEAN, evidence_ids VARCHAR[],
           payroll_change_pct DOUBLE, deposit_payroll_change_pct DOUBLE, payroll_missed BOOLEAN, ei_deposit BOOLEAN)"""
    )
    con.execute("INSERT INTO features.hardship_radar VALUES ('CS-1','clear','clear','none','job_loss','text_hardship_income_stable',true,['call:77#4'],0.01,NULL,false,false)")
    yield con
    con.close()


# ---- finding the customer --------------------------------------------------
@pytest.mark.parametrize(
    "text, expected",
    [
        (G1, G1), (G1.lower(), G1), ("  " + G1 + "  ", G1),     # golden id, any case, padded
        ("C-1", G1), ("C-2", G1),                                # either CRM record of the same person
        ("CS-1", G1),                                            # a case id
        ("cards:K1", G1), ("lending:L1", G1), ("K1", G1), ("CIF1", G1),   # a source key
        ("C-3", G2), ("", None), ("   ", None), (None, None), ("nobody", None), ("GFFFFFFFFFFF", None),
    ],
)
def test_resolve_query(db, text, expected):
    assert c3.resolve_query(db, text) == expected


def test_a_search_cannot_be_used_for_injection(db):
    assert c3.resolve_query(db, "' OR 1=1 --") is None
    assert c3.resolve_query(db, "C-1' OR '1'='1") is None
    assert db.execute("SELECT count(*) FROM gold.identity_links").fetchone()[0] == 6  # nothing was damaged


def test_a_case_resolves_without_a_golden_id_column(db):
    db.execute("ALTER TABLE gold.nba_recommendations DROP COLUMN golden_id")
    assert c3.resolve_query(db, "CS-1") == G1  # falls back to the CRM id


def test_ready_only_once_identity_links_exists(tmp_path):
    con = duckdb.connect(str(tmp_path / "e.duckdb"))
    assert not c3.ready(con) and not c3.ready(None)
    con.execute("CREATE SCHEMA gold; CREATE TABLE gold.identity_links (golden_id VARCHAR)")
    assert c3.ready(con)
    con.close()


# ---- who may open a customer -----------------------------------------------
def test_an_agent_opens_a_customer_with_a_case_in_their_own_queue(db):
    cases = c3.visible_cases(db, G1, "agent", {"agent_id": "AG-1"})
    assert cases["case_id"].tolist() == ["CS-1"]


@pytest.mark.parametrize(
    "role, user",
    [("agent", {"agent_id": "AG-9"}),      # someone else's customer
     ("agent", {"agent_id": "AG-404"}),    # not on the roster
     ("agent", {}), ("agent", None),       # no identity: fail closed
     ("team_lead", {"team_id": "T-B"}),    # another team
     ("team_lead", {})],
)
def test_nobody_opens_a_customer_that_is_not_in_their_queue(db, role, user):
    assert c3.visible_cases(db, G1, role, user).empty


def test_a_team_lead_opens_their_teams_customers(db):
    assert c3.visible_cases(db, G1, "team_lead", {"team_id": "T-A"})["case_id"].tolist() == ["CS-1"]


def test_not_found_and_not_yours_look_exactly_the_same(db):
    """Otherwise the search box tells you who is a customer."""
    not_yours = c3.visible_cases(db, G1, "agent", {"agent_id": "AG-9"})
    nonexistent = c3.visible_cases(db, "GFFFFFFFFFFF", "agent", {"agent_id": "AG-9"})
    assert not_yours.empty and nonexistent.empty
    assert list(not_yours.columns) == list(nonexistent.columns)


def test_a_customer_is_found_by_either_crm_record_when_the_table_has_no_golden_id(db):
    db.execute("ALTER TABLE gold.nba_recommendations DROP COLUMN golden_id")
    assert c3.visible_cases(db, G1, "agent", {"agent_id": "AG-1"})["case_id"].tolist() == ["CS-1"]
    assert c3.visible_cases(db, G1, "agent", {"agent_id": "AG-9"}).empty


def test_no_recommendations_table_means_nobody_opens_anything(tmp_path):
    con = duckdb.connect(str(tmp_path / "n.duckdb"))
    assert c3.visible_cases(con, G1, "agent", {"agent_id": "AG-1"}).empty
    con.close()


def test_a_decided_case_shows_its_decision(db):
    from app import decisions as dec

    dec.ensure_log_table(db)
    db.execute("INSERT INTO ops.decision_log (decision_id, recommendation_id, case_id, user_id, decision, ts) "
               "VALUES ('d','R1','CS-1','AG-1','override', now())")
    row = c3.visible_cases(db, G1, "agent", {"agent_id": "AG-1"}).iloc[0]
    assert row["decision"] == "override" and row["decided_by"] == "AG-1"


# ---- identity --------------------------------------------------------------
def test_identity_lists_every_source_record_and_how_it_was_linked(db):
    df = c3.identity(db, G1)
    assert sorted(zip(df["source_system"], df["source_key"])) == [
        ("cards", "K1"), ("core_banking", "CIF1"), ("crm", "C-1"), ("crm", "C-2"), ("lending", "L1")]
    lending = df[df["source_key"] == "L1"].iloc[0]
    assert lending["match_method"] == "probabilistic" and "Splink" in lending["linked_by"]
    assert lending["match_probability"] == pytest.approx(0.93)
    assert df[df["source_key"] == "K1"].iloc[0]["in_crm_extract"] in (False, 0)


def test_identity_of_an_unknown_customer_is_empty(db):
    assert c3.identity(db, "GFFFFFFFFFFF").empty


def test_summary_and_confidence_sentences(db):
    s = c3.summarise_identity(c3.identity(db, G1))
    assert (s["records"], s["systems"]) == (5, 4)
    assert s["min_probability"] == pytest.approx(0.93) and s["methods"] == {"exact": 4, "probabilistic": 1}
    assert "93%" in c3.confidence_label(s)
    only_exact = {"records": 3, "methods": {"exact": 3}, "min_probability": 1.0}
    assert "exact keys" in c3.confidence_label(only_exact)
    assert c3.confidence_label(c3.summarise_identity(c3.identity(db, G2))) == "A single record: nothing to link."


def test_summary_of_nothing():
    s = c3.summarise_identity(pd.DataFrame())
    assert s["records"] == 0 and s["single"] is True


def test_link_descriptions_are_readable():
    assert "Splink" in c3.describe_links(["splink:auto_link"])
    assert c3.describe_links(["loan_pad_to_deposit:pad", "x_y:z"]) == "loan pad to deposit: pad; x y: z"
    assert c3.describe_links(None) == "" and c3.describe_links([]) == ""


def test_relationships_are_found_from_either_side(db):
    mine = c3.relationships(db, G1)
    assert sorted(mine["relationship"]) == ["joint_account_holder", "probable_household_or_relative"]
    theirs = c3.relationships(db, G2)  # the other end of the household link
    assert theirs["other_golden_id"].tolist() == [G1]


def test_relationships_without_the_table_is_empty(tmp_path):
    con = duckdb.connect(str(tmp_path / "r.duckdb"))
    con.execute("CREATE SCHEMA gold")
    assert c3.relationships(con, G1).empty
    con.close()


# ---- profile, consents, accounts ---------------------------------------------
def test_profile_newest_crm_record_first_and_no_protected_attribute(db):
    df = c3.profile(db, G1, "agent")
    assert df["crm_customer_id"].tolist() == ["C-2", "C-1"]  # updated 20 Sep before 1 Sep
    assert "gender_code" not in df.columns and "vulnerability_type" not in df.columns


def test_an_agent_sees_personal_details_an_analyst_does_not(db):
    agent = c3.profile(db, G1, "agent").iloc[0]
    assert agent["first_name"] == "Ann" and agent["primary_phone_e164"] == "+14165550101"
    analyst = c3.profile(db, G1, "analyst").iloc[0]
    assert analyst["first_name"] == "[masked]" and analyst["email"] == "[masked]"
    assert analyst["consent_call"] in (True, 1)  # consents are not personal data


def test_profile_without_the_table_is_empty(tmp_path):
    con = duckdb.connect(str(tmp_path / "p.duckdb"))
    con.execute("CREATE SCHEMA gold; CREATE TABLE gold.identity_links (golden_id VARCHAR)")
    assert c3.profile(con, G1, "agent").empty
    con.close()


@pytest.fixture
def golden(db):
    """gold.c360_customer as Layer 1 builds it (L1-10): one row per person, CRM names changed to the contract's."""
    db.execute(
        """CREATE TABLE gold.c360_customer (golden_id VARCHAR, survivor_crm_customer_id VARCHAR, crm_customer_ids VARCHAR[],
           given_name VARCHAR, family_name VARCHAR, date_of_birth DATE, primary_phone_e164 VARCHAR, email VARCHAR,
           postal_code VARCHAR, fsa VARCHAR, province_code VARCHAR, preferred_language VARCHAR, time_zone VARCHAR,
           consent_call BOOLEAN, consent_sms BOOLEAN, consent_email BOOLEAN, do_not_contact BOOLEAN, do_not_call BOOLEAN,
           third_party_authorised BOOLEAN, deceased_flag BOOLEAN, insolvency_flag BOOLEAN, vulnerability_flag BOOLEAN,
           customer_status VARCHAR, hardship_level VARCHAR, hardship_reason VARCHAR)"""
    )
    db.execute(
        "INSERT INTO gold.c360_customer VALUES (?, 'C-2', ['C-1','C-2'], 'Ann', 'Lee', '1980-02-03', '+14165550101', 'ann@example.ca', "
        "'T2N1N4', 'T2N', 'AB', 'en', 'America/Edmonton', true, true, true, true, true, false, false, false, true, 'active', 'clear', 'job_loss')",
        [G1],
    )
    # a card-only customer: no CRM record at all
    db.execute(
        "INSERT INTO gold.c360_customer VALUES ('GCARDONLY001', NULL, [], 'Bo', 'Kim', '1975-05-05', NULL, NULL, NULL, NULL, 'ON', "
        "'fr', NULL, NULL, NULL, NULL, false, false, false, false, true, false, 'active', 'none', NULL)"
    )
    return db


def test_the_golden_record_gives_one_row_with_the_names_the_page_uses(golden):
    df = c3.profile(golden, G1, "agent")
    assert len(df) == 1 and df.iloc[0]["profile_source"] == "gold.c360_customer"
    row = df.iloc[0]
    assert (row["first_name"], row["last_name"]) == ("Ann", "Lee")
    assert row["crm_customer_id"] == "C-2" and c3.crm_record_count(df) == 2
    assert bool(row["cease_communication_flag"]) and bool(row["internal_do_not_call_flag"])  # do_not_contact / do_not_call


def test_the_golden_record_adds_crm_details_it_does_not_carry_from_the_survivor(golden):
    golden.execute("ALTER TABLE curated.customers ADD COLUMN segment VARCHAR; UPDATE curated.customers SET segment = 'mass' WHERE crm_customer_id = 'C-2'")
    row = c3.profile(golden, G1, "agent").iloc[0]
    assert row["city"] == "Calgary" and row["segment"] == "mass" and row["preferred_channel"] == "sms"  # C-2's, not C-1's
    assert bool(row["consent_sms"]) is True  # the golden value wins over the CRM column of the same name


def test_the_golden_profile_has_no_postcode_hardship_or_protected_field(golden):
    cols = set(c3.profile(golden, G1, "agent").columns)
    assert not cols & {"postal_code", "fsa", "hardship_level", "hardship_reason", "gender_code", "vulnerability_type"}


def test_the_golden_profile_is_masked_for_roles_without_personal_data_access(golden):
    row = c3.profile(golden, G1, "analyst").iloc[0]
    assert row["first_name"] == "[masked]" and row["email"] == "[masked]" and row["primary_phone_e164"] == "[masked]"
    assert str(row["date_of_birth"]) == "[masked]"
    assert bool(row["consent_call"]) is True  # a consent is not personal data


def test_a_customer_with_no_crm_record_still_has_a_golden_profile(golden):
    df = c3.profile(golden, "GCARDONLY001", "agent")
    assert len(df) == 1 and c3.crm_record_count(df) == 0 and df.iloc[0]["first_name"] == "Bo"
    assert "city" not in df.columns  # nothing to take it from


def test_a_person_the_golden_record_does_not_cover_falls_back_to_the_crm_records(golden):
    df = c3.profile(golden, G2, "agent")
    assert df["crm_customer_id"].tolist() == ["C-3"] and df.iloc[0]["profile_source"] == "curated.customers"


def test_before_the_golden_record_exists_the_crm_records_are_used(db):
    df = c3.profile(db, G1, "agent")
    assert set(df["profile_source"]) == {"curated.customers"} and c3.crm_record_count(df) == 2


def test_crm_record_count_of_nothing_is_zero():
    import pandas as pd

    assert c3.crm_record_count(pd.DataFrame()) == 0


def test_accounts_span_cards_loans_and_deposits_for_this_customer_only(db):
    df = c3.accounts(db, G1)
    assert sorted(df["kind"]) == ["card", "deposit", "loan"]
    assert df.loc[df["kind"] == "card", "account_id"].tolist() == ["CA-1"]  # not CA-9, another customer's card
    assert df.loc[df["kind"] == "card", "dpd_bucket"].iloc[0] == "31-60"


def test_accounts_of_someone_with_no_products_is_empty(db):
    assert c3.accounts(db, G2).empty


def test_accounts_skip_a_table_that_is_not_built_yet(db):
    db.execute("DROP TABLE curated.loan_accounts")
    assert sorted(c3.accounts(db, G1)["kind"]) == ["card", "deposit"]


# ---- hardship and contact rules ----------------------------------------------
def test_hardship_rows_for_the_customers_cases(db):
    df = c3.hardship(db, ["CS-1"])
    assert df.iloc[0]["conflict_type"] == "text_hardship_income_stable" and bool(df.iloc[0]["signal_conflict"])
    assert c3.hardship(db, []).empty and c3.hardship(db, ["CS-404"]).empty


def test_contact_rules_in_plain_english_strictest_first():
    rules = c3.contact_rules({
        "cease_communication_flag": True, "consent_call": False, "consent_sms": "false", "consent_email": True,
        "vulnerability_flag": "true", "internal_do_not_call_flag": False,
    })
    assert rules[0].startswith("STOP")
    assert "No consent to be called." in rules and "No consent to be texted." in rules
    assert not any("emailed" in r for r in rules)
    assert any("vulnerable" in r for r in rules)


def test_contact_rules_for_a_clean_record_is_empty():
    assert c3.contact_rules({"consent_call": True, "consent_sms": True, "consent_email": True}) == []
    assert c3.contact_rules({}) == []


def test_a_written_cease_request_stops_calls_texts_and_emails_but_not_letters():
    rules = c3.contact_rules({"cease_communication_flag": True, "internal_do_not_call_flag": True})
    assert rules[0].startswith("STOP calls, texts and emails") and "letters" in rules[0]
    assert not any(r.startswith("Do not call") for r in rules)  # the cease line already covers it
    assert c3.contact_rules({"internal_do_not_call_flag": True}) == ["Do not call: internal do-not-call."]


@pytest.mark.parametrize("flag", ["insolvency_flag", "bankruptcy_flag", "consumer_proposal_flag"])
def test_insolvency_stops_all_collection_contact(flag):
    rules = c3.contact_rules({flag: True})
    assert rules[0].startswith("STOP") and "all collection contact stops" in rules[0]


@pytest.mark.parametrize("first, last, expected", [
    ("LIN", "WEI", "Lin Wei"), ("Lin", "Wei", "Lin Wei"), ("lin d", "wei", "lin d wei"), ("MARY-ANNE", "O'BRIEN", "Mary-Anne O'Brien"),
    ("[masked]", "[masked]", "[masked] [masked]"), (None, "WEI", "Wei"), ("LIN", float("nan"), "Lin"), ("", " ", ""),
])
def test_display_name_tidies_shouting_but_leaves_mixed_case_alone(first, last, expected):
    assert c3.display_name(first, last) == expected
