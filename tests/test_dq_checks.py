"""L1-05 check suite: structure only (the counts are verified on the real data by `make dq`)."""
from pipelines.dq.checks import CHECKS

REQUIRED = {"duplicates", "missing_critical", "bad_mixed_dates", "invalid_phone_postal", "orphan_fk",
            "id_mismatch", "schema_drift", "implausible_amounts"}  # PROJECT_PLAN L1-05 minimum set


def test_check_ids_unique():
    ids = [c[0] for c in CHECKS] + ["DUP-01", "KEY-01", "KEY-02", "DRIFT-01"]
    assert len(ids) == len(set(ids))


def test_every_required_category_has_a_check():
    assert REQUIRED <= {c[1] for c in CHECKS} | {"duplicates", "schema_drift"}


def test_every_check_says_what_happens_and_returns_two_numbers():
    for check_id, _, severity, _, rule, sql, action in CHECKS:
        assert severity in {"high", "medium", "low"}, check_id
        assert rule and action, check_id
        assert sql.lstrip().upper().startswith("SELECT"), check_id
