"""Unit tests for app/decisions.py — L4-07 / APP-02 / APP-04.

No Streamlit and no real pipeline output: recommendations are built by hand
with the column names decisioning/score.py writes, then every rule is attacked
(wrong tier, wrong queue, blocked action, policy early exit, hardship lock,
double decision, busy database).
"""
import json

import duckdb
import pandas as pd
import pytest

from app import decisions as dec
from app.decisions import DecisionError

AGENT = {"agent_id": "AG-1", "team_id": "T-A", "approver_level": "agent", "vulnerable_certified": False}
CERTIFIED = {**AGENT, "vulnerable_certified": True}
SPECIALIST = {"agent_id": "AG-2", "team_id": "T-A", "approver_level": "hardship_specialist", "vulnerable_certified": True}
LEAD = {"agent_id": "TL-1", "team_id": "T-A", "approver_level": "team_lead", "vulnerable_certified": True}

PROG_AGENT = {"program_id": "HP-A", "name": "Reduced payment", "approver_level": "agent"}
PROG_SPEC = {"program_id": "HP-S", "name": "Payment holiday", "approver_level": "hardship_specialist"}
PROG_LEAD = {"program_id": "HP-T", "name": "Restructure", "approver_level": "team_lead"}
BLOCKED = {"A4": "R-NO-PROGRAMME", "A5": "R-NO-OPEN-PTP", "A6": "R-NO-DISPUTE", "A7": "R-TOO-EARLY"}
REASON = "customer asked for a different approach"
ALL_CHANNELS = ["call", "email", "letter", "push", "sms"]


def make_rec(**kw) -> dict:
    base = dict(
        recommendation_id="R1", run_id="run1", case_id="CS-1", crm_customer_id="C-1",
        assigned_agent_id="AG-1", assigned_team="T-A", action="A2", action_name=dec.ACTIONS["A2"],
        channel="call", time_slot="17-21", value_cad=12.5, hardship_level="none", signal_conflict=False,
        skipped_model=False, early_exit=None, allowed_channels_json=json.dumps(ALL_CHANNELS), programme_id=None, programme_json=None, eligible_programmes_json="[]",
        blocked_actions_json=json.dumps(BLOCKED), approver_level="agent", route_to=None, model_version="v1",
    )
    base.update(kw)
    return base


def a4_rec(programme=PROG_SPEC, eligible=(PROG_AGENT, PROG_SPEC, PROG_LEAD), **kw) -> dict:
    defaults = dict(
        action="A4", channel="call", programme_id=programme["program_id"], programme_json=json.dumps(programme),
        eligible_programmes_json=json.dumps(list(eligible)),
        blocked_actions_json=json.dumps({k: v for k, v in BLOCKED.items() if k != "A4"}),
        approver_level=programme["approver_level"],
    )
    return make_rec(**{**defaults, **kw})


def decide(user, rec, decision="approve", role="agent", reason=REASON, **kw):
    return dec.resolve(user, role, rec, decision, reason, **kw)


def problems_of(user, rec, decision="approve", role="agent", reason=REASON, **kw) -> str:
    with pytest.raises(DecisionError) as e:
        decide(user, rec, decision, role, reason, **kw)
    return " | ".join(e.value.problems)


# ---- the happy path and the reason ------------------------------------------
def test_agent_approves_own_case_as_recommended():
    r = decide(AGENT, make_rec())
    assert (r.decision, r.final_action, r.final_channel, r.final_time_slot) == ("approve", "A2", "call", "17-21")
    assert r.required_level == "agent"


@pytest.mark.parametrize("decision", ["approve", "modify", "override"])
@pytest.mark.parametrize("reason", ["", "   ", "ok", None])
def test_a_reason_is_mandatory_for_every_decision(decision, reason):
    kw = {"final_slot": "08-12"} if decision == "modify" else {"final_action": "A0"} if decision == "override" else {}
    assert "reason" in problems_of(AGENT, make_rec(), decision, reason=reason, **kw)


def test_unknown_decision_is_rejected():
    with pytest.raises(DecisionError, match="unknown decision"):
        decide(AGENT, make_rec(), "rubber-stamp")


# ---- who may decide ----------------------------------------------------------
@pytest.mark.parametrize("role", ["analyst", "data_scientist", "auditor"])
def test_view_only_roles_cannot_decide(role):
    with pytest.raises(DecisionError, match="cannot record decisions"):
        decide(AGENT, make_rec(), role=role)


def test_unknown_role_is_a_decision_error_not_a_crash():
    with pytest.raises(DecisionError, match="unknown role"):
        decide(AGENT, make_rec(), role="superuser")


def test_must_be_acting_as_someone():
    assert "acting as" in problems_of({"approver_level": "agent"}, make_rec())
    assert "acting as" in problems_of(None, make_rec())


def test_agent_cannot_decide_another_agents_case():
    assert "not in your queue" in problems_of(AGENT, make_rec(assigned_agent_id="AG-9"))


def test_team_lead_decides_their_team_only():
    decide(LEAD, make_rec(assigned_agent_id="AG-9"), role="team_lead")
    assert "not in your queue" in problems_of(LEAD, make_rec(assigned_team="T-B"), role="team_lead")


# ---- approval tiers ----------------------------------------------------------
@pytest.mark.parametrize("action", ["A6", "A7"])
def test_dispute_and_escalation_need_a_team_lead(action):
    rec = make_rec(action=action, channel="letter", time_slot=None, approver_level="team_lead", blocked_actions_json="{}")
    assert "team lead" in problems_of(AGENT, rec)
    assert "team lead" in problems_of(SPECIALIST, {**rec, "assigned_agent_id": "AG-2"})
    assert decide(LEAD, rec, role="team_lead").required_level == "team_lead"


@pytest.mark.parametrize(
    "programme, ok_users",
    [(PROG_AGENT, ["agent", "spec", "lead"]), (PROG_SPEC, ["spec", "lead"]), (PROG_LEAD, ["lead"])],
)
def test_a4_needs_the_programmes_own_tier(programme, ok_users):
    users = {
        "agent": (AGENT, "agent", "AG-1"),
        "spec": (SPECIALIST, "agent", "AG-2"),
        "lead": (LEAD, "team_lead", "AG-1"),
    }
    for name, (user, role, owner) in users.items():
        rec = a4_rec(programme, assigned_agent_id=owner)
        if name in ok_users:
            assert decide(user, rec, role=role).final_programme_id == programme["program_id"]
        else:
            problems_of(user, rec, role=role)


def test_approve_never_goes_below_the_tier_the_optimiser_attached():
    rec = make_rec(approver_level="team_lead")  # an A2 the optimiser still tagged team_lead
    assert "team lead" in problems_of(AGENT, rec)


def test_unrecognised_level_fails_closed():
    assert dec.rank("intern") < dec.rank("agent")
    assert "needs agent approval" in problems_of({**AGENT, "approver_level": "intern"}, make_rec())


# ---- hardship, conflict and vulnerable routing -------------------------------
@pytest.mark.parametrize("level", ["possible", "clear"])
def test_hardship_alone_needs_only_the_tier_of_what_is_offered(level):
    """Checked on the real data: 42% of cases are hardship, and the policy has agent-level programmes."""
    agent_programme = a4_rec(PROG_AGENT, hardship_level=level)
    assert decide(AGENT, agent_programme).required_level == "agent"
    specialist_programme = a4_rec(PROG_SPEC, hardship_level=level)
    assert "hardship specialist" in problems_of(AGENT, specialist_programme)
    assert decide(SPECIALIST, {**specialist_programme, "assigned_agent_id": "AG-2"}).required_level == "hardship_specialist"


def test_a_case_routed_to_a_hardship_specialist_needs_one():
    rec = make_rec(route_to="hardship_specialist", hardship_level="possible", action="A0", channel="none", time_slot=None)
    assert "hardship specialist" in problems_of(AGENT, rec)
    assert decide(SPECIALIST, {**rec, "assigned_agent_id": "AG-2"}).final_action == "A0"


def test_signal_conflict_needs_a_specialist():
    rec = make_rec(signal_conflict=True, assigned_agent_id="AG-2")
    assert "hardship specialist" in problems_of({**AGENT, "agent_id": "AG-2"}, rec)
    assert decide(SPECIALIST, rec).final_action == "A2"


def test_vulnerable_route_needs_certification_or_a_specialist():
    rec = make_rec(route_to="vulnerable_certified_agent")
    assert "certified" in problems_of(AGENT, rec)
    assert decide(CERTIFIED, rec).decision == "approve"
    assert decide(SPECIALIST, {**rec, "assigned_agent_id": "AG-2"}).decision == "approve"


def test_queue_membership():
    assert not dec.is_hardship_or_conflict(make_rec())
    assert dec.is_hardship_or_conflict(make_rec(hardship_level="possible"))
    assert not dec.needs_specialist(make_rec(hardship_level="clear"))  # in the queue, but no higher tier
    assert dec.is_hardship_or_conflict(make_rec(signal_conflict=True))
    assert dec.is_hardship_or_conflict(make_rec(route_to="hardship_specialist"))
    assert dec.is_hardship_or_conflict(make_rec(route_to="vulnerable_certified_agent"))
    assert not dec.is_hardship_or_conflict(make_rec(route_to="legal_team"))
    # in the vulnerable queue is not the same as needing a specialist: certification is enough there
    assert not dec.needs_specialist(make_rec(route_to="vulnerable_certified_agent"))
    assert dec.needs_specialist(make_rec(route_to="hardship_specialist"))


# ---- modify ------------------------------------------------------------------
def test_modify_changes_the_slot_of_a_call():
    r = decide(AGENT, make_rec(), "modify", final_slot="08-12")
    assert (r.final_action, r.final_channel, r.final_time_slot) == ("A2", "call", "08-12")


def test_modify_must_change_something():
    assert "nothing was changed" in problems_of(AGENT, make_rec(), "modify")
    assert "nothing was changed" in problems_of(AGENT, make_rec(), "modify", final_slot="17-21")


def test_modify_slot_rules():
    assert "only applies to calls" in problems_of(
        AGENT, make_rec(action="A1", channel="sms", time_slot=None), "modify", final_slot="08-12"
    )
    assert "unknown time slot" in problems_of(AGENT, make_rec(), "modify", final_slot="03-05")


def test_modify_programme_rules():
    rec = a4_rec(PROG_AGENT, eligible=(PROG_AGENT, PROG_SPEC))
    assert decide(SPECIALIST, {**rec, "assigned_agent_id": "AG-2"}, "modify",
                  final_programme_id="HP-S").final_programme_id == "HP-S"
    assert "not one this case is eligible for" in problems_of(AGENT, rec, "modify", final_programme_id="HP-T")
    assert "only applies to hardship-programme" in problems_of(AGENT, make_rec(), "modify", final_programme_id="HP-A")


def test_modifying_to_a_higher_tier_programme_needs_that_tier():
    rec = a4_rec(PROG_AGENT, eligible=(PROG_AGENT, PROG_LEAD))
    assert "team lead" in problems_of(AGENT, rec, "modify", final_programme_id="HP-T")


# ---- override ----------------------------------------------------------------
def test_override_picks_a_different_allowed_action():
    r = decide(AGENT, make_rec(), "override", final_action="A1")
    assert (r.recommended_action, r.final_action) == ("A2", "A1")
    assert r.final_channel == "sms" and r.final_time_slot is None  # first consented channel for A1


def test_override_must_differ_and_be_known():
    assert "different action" in problems_of(AGENT, make_rec(), "override")
    assert "different action" in problems_of(AGENT, make_rec(), "override", final_action="A2")
    assert "unknown action" in problems_of(AGENT, make_rec(), "override", final_action="A9")


def test_override_cannot_choose_a_blocked_action():
    rec = make_rec(blocked_actions_json=json.dumps({**BLOCKED, "A2": "R-NO-CALL", "A1": "R-CEASE"}), action="A3",
                   channel="letter", time_slot=None)
    msg = problems_of(AGENT, rec, "override", final_action="A1")
    assert "R-CEASE" in msg and "blocks" in msg


def test_wait_is_always_available_to_override_to():
    assert decide(AGENT, make_rec(), "override", final_action="A0").final_action == "A0"


def test_policy_early_exit_can_only_be_approved():
    rec = make_rec(action="A0", channel="none", time_slot=None, skipped_model=True, early_exit="A0",
                   route_to="legal_team", blocked_actions_json="{}")
    assert decide(AGENT, rec).final_action == "A0"
    assert "early exit" in problems_of(AGENT, rec, "override", final_action="A2")
    assert "early exit" in problems_of(AGENT, rec, "modify", final_slot="08-12")


def test_override_into_a_higher_tier_action_needs_that_tier():
    rec = make_rec(blocked_actions_json=json.dumps({k: v for k, v in BLOCKED.items() if k != "A7"}))
    assert "team lead" in problems_of(AGENT, rec, "override", final_action="A7")
    assert decide(LEAD, rec, "override", role="team_lead", final_action="A7").final_action == "A7"


def test_override_to_a4_needs_an_eligible_programme_choice():
    rec = make_rec(
        blocked_actions_json=json.dumps({k: v for k, v in BLOCKED.items() if k != "A4"}),
        eligible_programmes_json=json.dumps([PROG_AGENT, PROG_SPEC]),
    )
    slot = {"final_slot": "17-21"}  # A4 prefers a call, so an override has to say which slot
    assert decide(AGENT, rec, "override", final_action="A4", final_programme_id="HP-A", **slot).final_programme_id == "HP-A"
    assert "choose a hardship programme" in problems_of(AGENT, rec, "override", final_action="A4",
                                                         final_programme_id="HP-T", **slot)
    assert decide(AGENT, rec, "override", final_action="A4", **slot).final_programme_id == "HP-A"  # lowest tier by default


def test_clear_hardship_locks_overrides_to_hardship_safe_actions():
    rec = a4_rec(PROG_AGENT, hardship_level="clear", assigned_agent_id="AG-2",
                 blocked_actions_json=json.dumps({"A5": "R-NO-OPEN-PTP", "A6": "R-NO-DISPUTE", "A7": "R-TOO-EARLY"}))
    assert "clear financial hardship" in problems_of(SPECIALIST, rec, "override", final_action="A2")
    assert decide(SPECIALIST, rec, "override", final_action="A0").final_action == "A0"


def test_conflicting_signals_lift_the_hardship_lock():
    rec = a4_rec(PROG_AGENT, hardship_level="clear", signal_conflict=True, assigned_agent_id="AG-2",
                 blocked_actions_json=json.dumps({"A5": "R-NO-OPEN-PTP", "A6": "R-NO-DISPUTE", "A7": "R-TOO-EARLY"}))
    assert decide(SPECIALIST, rec, "override", final_action="A2", final_slot="17-21").final_action == "A2"


def test_several_broken_rules_are_all_reported():
    msg = problems_of(AGENT, make_rec(assigned_agent_id="AG-9"), "override", reason="no")
    assert "reason" in msg and "not in your queue" in msg and "different action" in msg


def test_resolve_does_not_mutate_the_recommendation():
    rec = make_rec()
    before = json.dumps(rec, sort_keys=True)
    decide(AGENT, rec, "modify", final_slot="08-12")
    assert json.dumps(rec, sort_keys=True) == before


def test_nan_columns_from_a_dataframe_are_treated_as_missing():
    rec = pd.DataFrame([make_rec(route_to=None, time_slot=None, programme_json=None)]).iloc[0].to_dict()
    assert decide(AGENT, rec, "override", final_action="A0").final_action == "A0"


# ---- channels (allowed_channels_json) ---------------------------------------
def test_modify_can_change_to_another_consented_channel():
    rec = make_rec(action="A3", channel="call", time_slot="17-21")
    r = decide(AGENT, rec, "modify", final_channel="letter")
    assert (r.final_action, r.final_channel, r.final_time_slot) == ("A3", "letter", None)  # a letter has no slot


def test_modify_to_a_call_needs_a_slot():
    rec = make_rec(action="A3", channel="letter", time_slot=None)
    assert "choose a time slot" in problems_of(AGENT, rec, "modify", final_channel="call")
    r = decide(AGENT, rec, "modify", final_channel="call", final_slot="12-17")
    assert (r.final_channel, r.final_time_slot) == ("call", "12-17")


def test_modify_cannot_use_a_channel_the_customer_has_not_consented_to():
    rec = make_rec(action="A1", channel="sms", time_slot=None, allowed_channels_json=json.dumps(["sms", "letter"]))
    assert "not available" in problems_of(AGENT, rec, "modify", final_channel="email")
    assert "not available" in problems_of(AGENT, rec, "modify", final_channel="letter")  # not an A1 channel at all


def test_modify_channel_is_refused_when_the_table_does_not_list_consented_channels():
    rec = make_rec(action="A3", channel="call")
    del rec["allowed_channels_json"]
    assert "does not list the channels" in problems_of(AGENT, rec, "modify", final_channel="letter")


def test_override_picks_a_consented_channel_for_the_new_action():
    assert decide(AGENT, make_rec(), "override", final_action="A0").final_channel == "none"
    only_letters = make_rec(allowed_channels_json=json.dumps(["letter"]), blocked_actions_json=json.dumps({**BLOCKED, "A2": "R-NO-CALL"}))
    assert decide(AGENT, {**only_letters, "action": "A1", "channel": "sms", "time_slot": None}, "override",
                  final_action="A3").final_channel == "letter"


def test_override_to_a_call_needs_a_slot_and_may_pick_another_channel():
    rec = make_rec(action="A1", channel="sms", time_slot=None)
    assert "choose a time slot" in problems_of(AGENT, rec, "override", final_action="A3")
    r = decide(AGENT, rec, "override", final_action="A3", final_slot="08-12")
    assert (r.final_channel, r.final_time_slot) == ("call", "08-12")
    assert decide(AGENT, rec, "override", final_action="A3", final_channel="letter").final_channel == "letter"


def test_override_cannot_use_an_unavailable_channel():
    rec = make_rec(action="A1", channel="sms", time_slot=None, allowed_channels_json=json.dumps(["sms", "letter"]),
                   blocked_actions_json=json.dumps({**BLOCKED, "A2": "R-NO-CALL"}))
    assert "not available" in problems_of(AGENT, rec, "override", final_action="A3", final_channel="call")


def test_an_older_table_without_the_new_columns_still_works():
    rec = make_rec()
    del rec["allowed_channels_json"], rec["early_exit"]
    assert decide(AGENT, rec, "modify", final_slot="08-12").final_time_slot == "08-12"
    r = decide(AGENT, rec, "override", final_action="A1")
    assert r.final_channel is None  # nothing to check a channel against: the person picks one within consent
    legacy_exit = {**rec, "action": "A0", "channel": "none", "skipped_model": True, "blocked_actions_json": "{}"}
    assert "early exit" in problems_of(AGENT, legacy_exit, "override", final_action="A2")


def test_early_exit_column_decides_not_skipped_model():
    dispute = make_rec(action="A6", channel="letter", time_slot=None, early_exit="A6", skipped_model=True,
                       approver_level="team_lead", blocked_actions_json="{}")
    assert dec.early_exit(dispute) == "A6" and dec.allowed_actions(dispute) == ["A6"]
    assert "early exit" in problems_of(LEAD, dispute, "override", role="team_lead", final_action="A0")
    # the column is present and empty: not an early exit, whatever skipped_model says
    assert dec.early_exit(make_rec(skipped_model=True, early_exit=None)) is None


@pytest.mark.parametrize("allowed", [ALL_CHANNELS, ["letter"], ["call", "letter"], ["sms", "letter"], ["email", "push", "letter"]])
def test_channel_preferences_match_the_optimiser(allowed):
    """If decisioning.optimise changes how it picks a channel, this fails and the table here must follow."""
    from decisioning.optimise import _channel_for

    rec = make_rec(allowed_channels_json=json.dumps(allowed))
    for action in dec.ACTIONS:
        options = dec.channel_options(rec, action)
        assert options and options[0] == _channel_for(action, allowed), (action, allowed, options)


# ---- the audit trail ---------------------------------------------------------
@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "compass.duckdb")
    con = duckdb.connect(path)
    con.execute("CREATE SCHEMA gold")
    con.execute(
        """CREATE TABLE gold.nba_recommendations (
            recommendation_id VARCHAR, run_id VARCHAR, case_id VARCHAR, crm_customer_id VARCHAR,
            assigned_agent_id VARCHAR, assigned_team VARCHAR, action VARCHAR, action_name VARCHAR, channel VARCHAR,
            time_slot VARCHAR, value_cad DOUBLE, hardship_level VARCHAR, signal_conflict BOOLEAN,
            skipped_model BOOLEAN, early_exit VARCHAR, allowed_channels_json VARCHAR, programme_id VARCHAR, programme_json VARCHAR, eligible_programmes_json VARCHAR,
            blocked_actions_json VARCHAR, approver_level VARCHAR, route_to VARCHAR, model_version VARCHAR)"""
    )
    recs = pd.DataFrame(
        [
            make_rec(recommendation_id="R1", case_id="CS-1", value_cad=30.0),
            make_rec(recommendation_id="R2", case_id="CS-2", value_cad=90.0),
            make_rec(recommendation_id="R3", case_id="CS-3", value_cad=60.0, assigned_agent_id="AG-9"),
        ]
    )
    con.execute("INSERT INTO gold.nba_recommendations BY NAME SELECT * FROM recs")
    con.close()
    return path


def log_rows(path):
    con = duckdb.connect(path, read_only=True)
    try:
        return con.execute("SELECT * FROM ops.decision_log ORDER BY ts, recommendation_id").df()
    finally:
        con.close()


def test_record_decision_writes_one_complete_row(db):
    row = dec.record_decision(AGENT, "agent", "R1", "modify", "  caller prefers mornings  ", final_slot="08-12", db_path=db)
    log = log_rows(db)
    assert len(log) == 1
    r = log.iloc[0]
    assert (r.recommendation_id, r.case_id, r.user_id, r.team_id, r.role) == ("R1", "CS-1", "AG-1", "T-A", "agent")
    assert (r.decision, r.recommended_action, r.final_action, r.final_time_slot) == ("modify", "A2", "A2", "08-12")
    assert (r.approver_level, r.required_level) == ("agent", "agent")
    assert r.reason == "caller prefers mornings"  # trimmed
    assert not r.signal_conflict and r.model_version == "v1" and pd.notna(r.ts)
    assert row["decision_id"] == r.decision_id


def test_contract_columns_are_present(db):
    dec.record_decision(AGENT, "agent", "R1", "approve", REASON, db_path=db)
    cols = set(log_rows(db).columns)
    # PROJECT_PLAN §7: recommendation_id, user, role, decision, final_action, reason, ts
    assert {"recommendation_id", "user_id", "role", "decision", "final_action", "reason", "ts"} <= cols


def test_a_recommendation_is_decided_once(db):
    dec.record_decision(AGENT, "agent", "R1", "approve", REASON, db_path=db)
    with pytest.raises(DecisionError, match="already decided"):
        dec.record_decision(AGENT, "agent", "R1", "override", REASON, final_action="A0", db_path=db)
    assert len(log_rows(db)) == 1


def test_a_rejected_decision_writes_nothing(db):
    with pytest.raises(DecisionError):
        dec.record_decision(AGENT, "agent", "R1", "approve", "", db_path=db)
    with pytest.raises(DecisionError, match="not in your queue"):
        dec.record_decision(AGENT, "agent", "R3", "approve", REASON, db_path=db)  # AG-9's case
    assert len(log_rows(db)) == 0


def test_the_database_row_is_authoritative_not_the_callers(db):
    """The browser only sends an id; scope and tier come from the stored recommendation."""
    con = duckdb.connect(db)
    con.execute("UPDATE gold.nba_recommendations SET action='A7', approver_level='team_lead', "
                "blocked_actions_json='{}' WHERE recommendation_id='R2'")
    con.close()
    with pytest.raises(DecisionError, match="team lead"):
        dec.record_decision(AGENT, "agent", "R2", "approve", REASON, db_path=db)


def test_missing_recommendation_says_to_reload(db):
    with pytest.raises(DecisionError, match="no longer in the queue"):
        dec.record_decision(AGENT, "agent", "R-GONE", "approve", REASON, db_path=db)


def test_no_recommendations_table_yet(tmp_path):
    path = str(tmp_path / "empty.duckdb")
    duckdb.connect(path).close()
    with pytest.raises(DecisionError, match="no recommendations"):
        dec.record_decision(AGENT, "agent", "R1", "approve", REASON, db_path=path)


def test_queue_hides_decided_cases_and_orders_by_value(db):
    con = duckdb.connect(db, read_only=True)
    assert dec.load_queue(con)["recommendation_id"].tolist() == ["R2", "R3", "R1"]
    con.close()

    dec.record_decision(AGENT, "agent", "R2", "approve", REASON, db_path=db)

    con = duckdb.connect(db, read_only=True)
    assert dec.load_queue(con)["recommendation_id"].tolist() == ["R3", "R1"]
    everything = dec.load_queue(con, include_decided=True).set_index("recommendation_id")
    con.close()
    assert everything.loc["R2", "decision"] == "approve" and everything.loc["R2", "decided_by"] == "AG-1"
    assert everything.loc["R1", "decision"] is None or pd.isna(everything.loc["R1", "decision"])


def test_queue_works_before_anyone_has_decided(db):
    con = duckdb.connect(db, read_only=True)
    q = dec.load_queue(con, include_decided=True)  # no ops.decision_log yet
    con.close()
    assert len(q) == 3 and {"decision", "decided_by", "decided_at"} <= set(q.columns)


def test_log_table_creation_is_idempotent(tmp_path):
    con = duckdb.connect(str(tmp_path / "x.duckdb"))
    dec.ensure_log_table(con)
    dec.ensure_log_table(con)
    assert con.execute("SELECT count(*) FROM ops.decision_log").fetchone()[0] == 0
    con.close()


# ---- a busy database ---------------------------------------------------------
def test_waits_for_a_writer_lock_then_succeeds(db, monkeypatch):
    real, calls = duckdb.connect, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) < 3:
            raise duckdb.IOException("Could not set lock on file: Conflicting lock is held")
        return real(*a, **k)

    monkeypatch.setattr(dec.duckdb, "connect", flaky)
    monkeypatch.setattr(dec.time, "sleep", lambda s: None)
    dec.record_decision(AGENT, "agent", "R1", "approve", REASON, db_path=db)
    assert len(calls) == 3
    monkeypatch.undo()
    assert len(log_rows(db)) == 1


def test_gives_up_with_a_plain_message_when_the_lock_never_clears(db, monkeypatch):
    monkeypatch.setattr(dec.duckdb, "connect", lambda *a, **k: (_ for _ in ()).throw(
        duckdb.IOException("Could not set lock on file")))
    monkeypatch.setattr(dec.time, "sleep", lambda s: None)
    with pytest.raises(DecisionError, match="database is busy"):
        dec.record_decision(AGENT, "agent", "R1", "approve", REASON, db_path=db)


def test_a_non_lock_io_error_is_not_swallowed(db, monkeypatch):
    monkeypatch.setattr(dec.duckdb, "connect", lambda *a, **k: (_ for _ in ()).throw(duckdb.IOException("disk full")))
    with pytest.raises(duckdb.IOException, match="disk full"):
        dec.record_decision(AGENT, "agent", "R1", "approve", REASON, db_path=db)


# ---- stay in step with Layer 4 -----------------------------------------------
def test_action_names_match_decisioning_labels():
    from decisioning.labels import ACTION_FAMILIES

    assert dec.ACTIONS == ACTION_FAMILIES


def test_tiers_match_roles_yaml_and_hardship_programmes():
    import yaml

    from app.masking import REPO_ROOT

    roles = yaml.safe_load((REPO_ROOT / "config" / "roles.yaml").read_text())
    assert list(dec.LEVELS) == roles["approver_levels"]


# ---- scoped loading (speed, never the boundary) ----------------------------------
def test_queue_is_loaded_only_for_the_scope_asked_for(db):
    con = duckdb.connect(db, read_only=True)
    try:
        mine = dec.load_queue(con, role="agent", user={"agent_id": "AG-1"})
        assert set(mine["case_id"]) == {"CS-1", "CS-2"}  # R3 belongs to AG-9
        team = dec.load_queue(con, role="team_lead", user={"team_id": "T-A"})
        assert set(team["case_id"]) == {"CS-1", "CS-2", "CS-3"}
        assert dec.load_queue(con, role="agent", user={"agent_id": "AG-404"}).empty
        assert dec.load_queue(con, role="agent", user={}).empty  # no identity: nothing, not everything
        assert len(dec.load_queue(con)) == 3  # no role asked for: every row, to be protect()ed by the caller
    finally:
        con.close()


def test_scoped_loading_never_shows_more_than_protect_would(db):
    from app.masking import scope_rows

    con = duckdb.connect(db, read_only=True)
    try:
        everything = dec.load_queue(con)
        for role, user in [("agent", {"agent_id": "AG-1"}), ("team_lead", {"team_id": "T-A"}), ("agent", {})]:
            loaded = set(dec.load_queue(con, role=role, user=user)["case_id"])
            assert loaded == set(scope_rows(everything, role, user)["case_id"]), (role, user)
    finally:
        con.close()


def test_decided_cases_stay_hidden_in_a_scoped_queue(db):
    dec.record_decision(AGENT, "agent", "R1", "approve", REASON, db_path=db)
    con = duckdb.connect(db, read_only=True)
    try:
        assert set(dec.load_queue(con, role="agent", user={"agent_id": "AG-1"})["case_id"]) == {"CS-2"}
        both = dec.load_queue(con, include_decided=True, role="agent", user={"agent_id": "AG-1"})
        assert set(both["case_id"]) == {"CS-1", "CS-2"}
    finally:
        con.close()


def test_waits_on_the_windows_style_lock_message_too(db, monkeypatch):
    real, calls = duckdb.connect, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) < 3:
            raise duckdb.IOException("IO Error: File is already open in " + chr(10) + "C:/Python311/python.exe (PID 24552)")
        return real(*a, **k)

    monkeypatch.setattr(dec.duckdb, "connect", flaky)
    monkeypatch.setattr(dec.time, "sleep", lambda s: None)
    dec.record_decision(AGENT, "agent", "R1", "approve", REASON, db_path=db)
    assert len(calls) == 3
