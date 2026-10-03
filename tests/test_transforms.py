"""L1-03 transform vocabulary — each case is a real format found in the release data."""
import datetime

import duckdb
import pytest

from pipelines.curate.transforms import expressions


def _run(transform, value, field="x", params=None):
    exprs = expressions("v", field, transform, params)
    sel = ", ".join(f"{e} AS {k}" for k, e in exprs.items())
    row = duckdb.connect().execute(f"SELECT {sel} FROM (SELECT ?::VARCHAR AS v)", [value]).fetchone()
    return dict(zip(exprs, row))


@pytest.mark.parametrize("raw,expected", [
    ("587-440-0935", "+15874400935"),
    ("(672) 829-9615", "+16728299615"),
    ("+1 (226) 722 5877", "+12267225877"),
    ("873-570-9791 x425", "+18735709791"),
    ("4385820895", "+14385820895"),
    ("367897xxx58", None),
    ("12345", None),
])
def test_phone_to_e164(raw, expected):
    assert _run("phone_to_e164", raw)["x"] == expected


def test_masked_card_phone_becomes_like_pattern_that_matches_the_real_number():
    pattern = _run("phone_masked_pattern", "587440xxx35")["x"]
    assert pattern == "+1587440__35"
    assert duckdb.connect().execute("SELECT '+15874400935' LIKE ?", [pattern]).fetchone()[0]


@pytest.mark.parametrize("raw,expected", [("t2n 8y7", "T2N 8Y7"), ("L0C5C2", "L0C 5C2"), ("12345", None)])
def test_postal_normalise(raw, expected):
    assert _run("postal_normalise", raw)["x"] == expected


def test_postal_from_bureau_address_tail():
    assert _run("postal_from_address_tail", "3986 VICTORIA ST, HALIFAX NS B3L1A7")["x"] == "B3L 1A7"


def test_lpad_restores_lost_cif_leading_zeros():
    assert _run("lpad", "42328458", params={"width": 10, "char": "0"})["x"] == "0042328458"


def test_parse_date_day_first():
    assert _run("parse_date", "14-11-1963", params={"formats": ["%d-%m-%Y"]})["x"] == datetime.date(1963, 11, 14)


@pytest.mark.parametrize("pattern,raw,given,family,initial", [
    ("initial_or_first_then_last", "P. RAY", None, "RAY", "P"),
    ("initial_or_first_then_last", "ANTOINE LABRECQUE", "ANTOINE", "LABRECQUE", "A"),
    ("initial_or_first_then_last", "MCMAHON/SARAH", "SARAH", "MCMAHON", "S"),
    ("last_then_initials", "DE LEON M A", None, "DE LEON", "M"),
    ("last_comma_first", "RYAN, LUCAS LUCAS", "LUCAS", "RYAN", "L"),
    ("upper_is_last_first", "LAROCHE PAULINE", "PAULINE", "LAROCHE", "P"),
    ("upper_is_last_first", "Rémi Côté", "REMI", "COTE", "R"),
    ("first_middle_last", "Huang, Todd", "TODD", "HUANG", "T"),
])
def test_name_parse(pattern, raw, given, family, initial):
    out = _run("name_parse", raw, field="person_name", params={"pattern": pattern})
    assert (out["given_name"], out["family_name"], out["given_initial"]) == (given, family, initial)


def test_unknown_transform_and_bad_params_are_rejected():
    with pytest.raises(ValueError):
        expressions("v", "x", "made_up")
    with pytest.raises(ValueError):
        expressions("v", "x", "parse_date", {"formats": ["%Y'; DROP TABLE x; --"]})
    with pytest.raises(ValueError):
        expressions("v", "person_name", "name_parse", {"pattern": "nope"})


def test_ignore_produces_nothing():
    assert expressions("v", "ignore", "ignore") == {}


@pytest.mark.parametrize("pattern", ["first_middle_last", "last_comma_first", "last_then_initials",
                                     "initial_or_first_then_last", "upper_is_last_first"])
def test_name_parse_outputs_are_always_text(pattern):
    # A bare NULL types as INTEGER in DuckDB; comparing it with a name later fails at runtime.
    exprs = expressions("v", "person_name", "name_parse", {"pattern": pattern})
    sel = ", ".join(f"typeof({e})" for e in exprs.values())
    types = duckdb.connect().execute(f"SELECT {sel} FROM (SELECT 'SMITH J'::VARCHAR AS v)").fetchone()
    assert set(types) == {"VARCHAR"}
