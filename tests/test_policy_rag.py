"""Policy RAG tests (L2-08): current versions only, right sections cited. Skipped when the dataset isn't on this machine."""
import pytest

from insight.retrieval import policy
from insight.store import RELEASE_DIR

pytestmark = pytest.mark.skipif(
    not (RELEASE_DIR / "data" / "reference_documents.csv").exists(), reason="released dataset not present"
)


def cites(q, k=4):
    return [c.cite for c in policy.search(q, k)]


def test_contact_frequency_cites_current_policy_not_old_script():
    top = cites("How many call attempts can we make on a mid-stage account in a week?")
    assert "POL-COLL-001 §5.2" in top


def test_superseded_documents_are_never_returned():
    for q in ["reduced payment programme", "call attempts per week mid-stage", "hardship policy"]:
        assert all(c.doc_id not in {"POL-COLL-004-V4.1", "SCR-MID-STD-EN-V1.0"} for c in policy.search(q, 10))


def test_superseded_copies_are_available_as_warnings():
    notes = policy.superseded_notes({"SCR-MID-STD-EN", "POL-COLL-004"})
    assert {n["doc_id"] for n in notes} == {"SCR-MID-STD-EN-V1.0", "POL-COLL-004-V4.1"}


def test_consumer_proposal_finds_insolvency_section():
    assert "POL-COLL-001 §7.3" in cites("A customer filed a consumer proposal, what should the agent do?")


def test_french_question_returns_french_documents():
    langs = {c.language for c in policy.search("Quelle est la politique pour les clients vulnérables ?", 4)}
    assert "FR" in langs
