"""SQL guard tests (L2-06) — run in `make check`, no database needed."""
import pytest

from insight import guard


def ok(sql, role="analyst"):
    return guard.check(sql, role)


def test_plain_select_passes_and_gets_limit():
    r = ok("SELECT current_bucket, count(*) FROM collections_cases GROUP BY 1")
    assert r.ok and r.sql.upper().endswith("LIMIT 1000")


def test_oversized_limit_is_capped():
    assert ok("SELECT agent_id FROM agents LIMIT 999999").sql.endswith("LIMIT 1000")


def test_cte_is_allowed():
    assert ok("WITH s AS (SELECT * FROM promises_to_pay) SELECT count(*) FROM s").ok


@pytest.mark.parametrize(
    "sql",
    [
        "DROP TABLE collections_cases",
        "DELETE FROM agents",
        "SELECT 1; DELETE FROM agents",
        "ATTACH 'x.db'",
        "SELECT * FROM read_csv('/etc/passwd')",
        "SELECT * FROM ops.llm_calls",
    ],
)
def test_blocked_statements(sql):
    assert not ok(sql).ok


@pytest.mark.parametrize("role", ["agent", "team_lead", "analyst", "data_scientist", "auditor"])
def test_protected_columns_blocked_for_every_role(role):
    r = ok("SELECT gender_code, count(*) FROM customers GROUP BY 1", role)
    assert not r.ok and "Protected" in r.reason


def test_direct_pii_blocked_for_roles_without_pii():
    assert not ok("SELECT first_name FROM customers", "analyst").ok


def test_select_star_on_customers_blocked():
    assert not ok("SELECT * FROM customers", "agent").ok


def test_unknown_role_fails_closed():
    assert not guard.check("SELECT 1", "intern").ok
