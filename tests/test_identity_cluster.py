"""L1-08 pass 3: pair-compatibility rules and the constrained union-find (pure, no dataset)."""
import datetime

import duckdb
import pytest

from pipelines.identity.cluster import COMPAT_MACROS, split_component

D = datetime.date


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect()
    c.execute(COMPAT_MACROS)
    return c


@pytest.mark.parametrize("a,b,ok", [
    ((D(1990, 1, 1), "MARY", "M", None), (D(1990, 1, 1), "MARY GRACE", "M", None), True),     # compound first name
    ((D(1995, 1, 1), "ALEXIS", "A", None), (D(1994, 12, 31), "ALEXIS", "A", None), True),      # DOB a day apart
    ((D(1980, 5, 6), "BILL", "B", ["WILLIAM"]), (D(1980, 5, 6), "WILLIAM", "W", ["WILLIAM"]), True),  # nickname
    ((D(1980, 5, 6), None, "J", None), (D(1980, 5, 6), "JOHN", "J", None), True),             # initials-only source
    ((D(2006, 4, 6), "ASHA", "A", None), (D(2006, 4, 6), "MARIE", "M", None), False),         # twins
    ((D(1961, 3, 6), "SANA", "S", None), (D(2005, 3, 11), "SANA", "S", None), False),         # mother / daughter
    ((D(1986, 7, 6), "SANJAY", "S", None), (D(1986, 7, 6), "SHARI", "S", None), False),       # same initial only
])
def test_pair_compatible(con, a, b, ok):
    got = con.execute("SELECT pair_compatible(?::DATE, ?, ?, ?::VARCHAR[], ?::DATE, ?, ?, ?::VARCHAR[])", [*a, *b]).fetchone()[0]
    assert got is ok


def test_weak_record_cannot_chain_two_different_people():
    # MOM and KID are incompatible; WEAK ('SANA V', no DOB) links to both. Strongest link wins,
    # the other is refused: two customers, never one.
    out = split_component(
        nodes=["MOM", "KID", "WEAK"],
        edges=[("MOM", "WEAK", 0.99), ("KID", "WEAK", 0.97)],
        incompatible={frozenset(("MOM", "KID"))},
    )
    assert out["WEAK"] == out["MOM"]
    assert out["KID"] != out["MOM"]


def test_compatible_component_stays_whole():
    out = split_component(["A", "B", "C"], [("A", "B", 1.0), ("B", "C", 0.96)], set())
    assert len(set(out.values())) == 1


def test_size_cap_splits_oversized_component():
    nodes = [f"N{i:02d}" for i in range(5)]
    edges = [(nodes[i], nodes[i + 1], 1.0) for i in range(4)]
    out = split_component(nodes, edges, set(), max_nodes=3)
    sizes = sorted(list(out.values()).count(label) for label in set(out.values()))
    assert max(sizes) <= 3 and sum(sizes) == 5


def test_exact_links_are_applied_before_probabilistic_ones():
    # A~B exact (1.0) and A~C splink (0.96) conflict through B~C: the exact link must win.
    out = split_component(["A", "B", "C"], [("A", "C", 0.96), ("A", "B", 1.0)], {frozenset(("B", "C"))})
    assert out["A"] == out["B"] and out["C"] != out["A"]


def test_human_accept_overrides_automatic_conflict_but_not_a_rejection():
    from pipelines.identity.cluster import MANUAL
    # A~B accepted by a person although the rules call them incompatible -> merged.
    out = split_component(["A", "B"], [("A", "B", MANUAL)], {frozenset(("A", "B"))})
    assert out["A"] == out["B"]
    # C~D only linked by the model and rejected by a person (in `incompatible`) -> kept apart.
    out = split_component(["C", "D"], [("C", "D", 0.99)], {frozenset(("C", "D"))})
    assert out["C"] != out["D"]
