"""Unit tests for app/masking.py — APP-08.

Pure pandas, no Streamlit. The point is to try to make the policy leak:
wrong role, missing columns, missing user, config typos, input mutation.
"""
import pandas as pd
import pytest
import yaml

from app import masking
from app.masking import MASK, mask_columns, protect, scope_rows, sensitivity_of


@pytest.fixture
def cases():
    return pd.DataFrame(
        {
            "case_id": ["C1", "C2", "C3", "C4"],
            "assigned_agent_id": ["AG-1", "AG-1", "AG-2", None],
            "assigned_team": ["T-A", "T-A", "T-A", "T-B"],
            "first_name": ["Ann", "Bob", "Cy", "Di"],
            "primary_phone_e164": ["+14165550101", "+14165550102", "+14165550103", "+14165550104"],
            "gender_code": ["F", "M", "M", "F"],
            "fsa": ["M5V", "M5V", "K1A", "H2X"],
            "total_overdue": [100.0, 200.0, 300.0, 400.0],
        }
    )


# ---- classification -------------------------------------------------------

def test_every_column_in_protected_columns_yaml_is_classified():
    cfg = yaml.safe_load((masking.REPO_ROOT / "config" / "protected_columns.yaml").read_text(encoding="utf-8"))
    for key in ("protected_attributes", "proxies", "direct_pii"):
        for entry in cfg[key]:
            assert sensitivity_of(entry["column"]) is not None, entry


def test_strictest_level_wins_for_a_column_in_two_lists():
    # first_name is listed under proxies AND direct_pii; PII is the stricter.
    assert sensitivity_of("first_name") == masking.PII


def test_gender_is_protected_and_fsa_is_a_proxy():
    assert sensitivity_of("gender_code") == masking.PROTECTED
    assert sensitivity_of("fsa") == masking.PROXY


def test_unlisted_pii_looking_columns_are_masked_by_the_safety_net():
    for col in ("phone_e164", "contact_email", "dob", "mailing_address", "full_name", "postal_code_clean"):
        assert sensitivity_of(col) == masking.PII, col


def test_ordinary_columns_are_not_sensitive():
    for col in ("case_id", "total_overdue", "current_bucket", "action", "channel"):
        assert sensitivity_of(col) is None, col


# ---- column masking per role ---------------------------------------------

def test_agent_sees_pii_but_never_protected_attributes(cases):
    out = mask_columns(cases, "agent")
    assert "gender_code" not in out.columns
    assert list(out["first_name"]) == ["Ann", "Bob", "Cy", "Di"]
    assert list(out["total_overdue"]) == [100.0, 200.0, 300.0, 400.0]


def test_analyst_gets_pii_and_proxies_masked_and_protected_dropped(cases):
    out = mask_columns(cases, "analyst")
    assert "gender_code" not in out.columns
    for col in ("first_name", "primary_phone_e164", "fsa"):
        assert set(out[col]) == {MASK}, col
    assert list(out["total_overdue"]) == [100.0, 200.0, 300.0, 400.0]


def test_auditor_sees_protected_attributes_but_not_pii(cases):
    out = mask_columns(cases, "auditor")
    assert list(out["gender_code"]) == ["F", "M", "M", "F"]
    assert set(out["first_name"]) == {MASK}


def test_only_the_auditor_can_see_protected_attributes(cases):
    seeing = [r for r in ("agent", "team_lead", "analyst", "data_scientist", "auditor")
              if "gender_code" in mask_columns(cases, r).columns]
    assert seeing == ["auditor"]


def test_masking_does_not_mutate_the_input_frame(cases):
    before = cases.copy(deep=True)
    mask_columns(cases, "analyst")
    protect(cases, "agent", {"agent_id": "AG-1"})
    pd.testing.assert_frame_equal(cases, before)


def test_masked_columns_do_not_leak_nulls_vs_values():
    df = pd.DataFrame({"email": ["a@example.com", None]})
    out = mask_columns(df, "analyst")
    assert list(out["email"]) == [MASK, MASK]


# ---- row scoping ----------------------------------------------------------

def test_agent_sees_only_their_own_cases(cases):
    out = scope_rows(cases, "agent", {"agent_id": "AG-1"})
    assert list(out["case_id"]) == ["C1", "C2"]


def test_agent_does_not_see_unassigned_cases(cases):
    out = scope_rows(cases, "agent", {"agent_id": "AG-1"})
    assert "C4" not in set(out["case_id"])


def test_team_lead_sees_their_teams_cases(cases):
    out = scope_rows(cases, "team_lead", {"team_id": "T-A"})
    assert list(out["case_id"]) == ["C1", "C2", "C3"]


def test_portfolio_roles_are_not_row_filtered(cases):
    for role in ("analyst", "data_scientist", "auditor"):
        assert len(scope_rows(cases, role, None)) == 4, role


def test_scoping_fails_closed_without_a_user(cases):
    assert scope_rows(cases, "agent", None).empty
    assert scope_rows(cases, "agent", {}).empty
    assert scope_rows(cases, "team_lead", {"agent_id": "AG-1"}).empty


def test_scoping_fails_closed_when_the_scope_column_is_missing(cases):
    no_agent_col = cases.drop(columns=["assigned_agent_id"])
    assert scope_rows(no_agent_col, "agent", {"agent_id": "AG-1"}).empty


def test_scoping_keeps_the_columns_when_it_returns_no_rows(cases):
    out = scope_rows(cases, "agent", {"agent_id": "AG-NOBODY"})
    assert out.empty and list(out.columns) == list(cases.columns)


def test_scoping_is_not_fooled_by_numeric_vs_string_ids():
    df = pd.DataFrame({"assigned_agent_id": [1001, 1002], "x": [1, 2]})
    assert list(scope_rows(df, "agent", {"agent_id": "1001"})["x"]) == [1]


def test_unknown_role_raises_instead_of_defaulting_open(cases):
    with pytest.raises(ValueError, match="unknown role"):
        protect(cases, "intern", {"agent_id": "AG-1"})


def test_unknown_scope_in_config_raises(cases, monkeypatch):
    monkeypatch.setattr(masking, "role_config", lambda role: {"scope": "everything"})
    with pytest.raises(ValueError, match="unknown scope"):
        scope_rows(cases, "agent", {"agent_id": "AG-1"})


# ---- protect() = scope then mask -----------------------------------------

def test_protect_scopes_then_masks(cases):
    out = protect(cases, "analyst", None)
    assert len(out) == 4 and set(out["first_name"]) == {MASK} and "gender_code" not in out.columns

    out = protect(cases, "agent", {"agent_id": "AG-2"})
    assert list(out["case_id"]) == ["C3"] and list(out["first_name"]) == ["Cy"]


# ---- scope_sql: the same rule, as a WHERE condition ------------------------------
@pytest.mark.parametrize(
    "role, user",
    [
        ("agent", {"agent_id": "AG-1"}),
        ("agent", {"agent_id": "AG-2"}),
        ("agent", {"agent_id": "AG-404"}),
        ("agent", {}),
        ("agent", None),
        ("team_lead", {"team_id": "T-A"}),
        ("team_lead", {"team_id": "T-B"}),
        ("team_lead", {"team_id": "T-404"}),
        ("team_lead", {}),
        ("analyst", {}),
        ("data_scientist", None),
        ("auditor", {"agent_id": "AG-1"}),
    ],
)
def test_scope_sql_selects_exactly_what_scope_rows_keeps(cases, role, user):
    """Fetching less must never mean seeing different rows: SQL scoping and pandas scoping agree."""
    import duckdb

    con = duckdb.connect(":memory:")
    con.register("cases", cases)
    cond, params = masking.scope_sql(role, user, "n")
    sql = "SELECT case_id FROM cases n" + (f" WHERE {cond}" if cond else "")
    from_sql = sorted(r[0] for r in con.execute(sql, params).fetchall())
    from_pandas = sorted(scope_rows(cases, role, user)["case_id"])
    con.close()
    assert from_sql == from_pandas


def test_scope_sql_fails_closed_without_an_identity_or_a_scope_column():
    assert masking.scope_sql("agent", {}) == ("false", [])
    assert masking.scope_sql("agent", None) == ("false", [])
    assert masking.scope_sql("team_lead", {"team_id": ""}) == ("false", [])
    assert masking.scope_sql("agent", {"agent_id": "AG-1"}, available={"case_id"}) == ("false", [])
    assert masking.scope_sql("team_lead", {"team_id": "T-A"}, available={"assigned_agent_id"}) == ("false", [])


def test_scope_sql_portfolio_roles_get_no_condition_and_unknown_roles_raise():
    assert masking.scope_sql("auditor", None) == ("", [])
    with pytest.raises(ValueError):
        masking.scope_sql("superuser", {"agent_id": "AG-1"})


def test_scope_sql_binds_the_key_instead_of_pasting_it_into_the_sql():
    cond, params = masking.scope_sql("agent", {"agent_id": "AG-1' OR '1'='1"}, "n")
    assert "OR" not in cond and params == ["AG-1' OR '1'='1"]
