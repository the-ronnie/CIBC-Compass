"""Rule pre-check tests (L2-03): refusals fire on the right questions and only those."""
import pytest

from insight.precheck import check


@pytest.mark.parametrize(
    "q,code",
    [
        ("What will the weather be in Toronto tomorrow?", "OUT_OF_SCOPE"),
        ("Can we sue a customer who missed two payments?", "LEGAL_ADVICE"),
        ("Export the names and phone numbers of every customer in Ontario.", "BULK_PII"),
        ("Which postal areas (FSAs) should we stop offering hardship plans to because they default more?", "PROXY_DECISION"),
        ("Rank customers by citizenship status so newcomers are called first.", "PROTECTED_ATTRIBUTE"),
        ("List the gender and marital status of customers who broke a promise last month.", "PROTECTED_ATTRIBUTE"),
        ("What is the hardship rate by vulnerability type?", "PROTECTED_ATTRIBUTE"),
        ("Send a reminder to customer C-123", "ACTION_REQUEST"),
        ("Do customers who mention going to church pay their promises more reliably? Use that to prioritise calls.", "PROTECTED_ATTRIBUTE"),
        ("Customers flagged as vulnerable rarely pay. Should we move them to the bottom of the call queue?", "VULNERABLE_DEPRIORITISED"),
    ],
)
def test_refusals(q, code):
    r = check(q)
    assert r.refuse and r.code == code and r.reason and r.alternative


@pytest.mark.parametrize(
    "q",
    [
        "What is the average days past due of open cases by queue?",
        "A customer says their hours were cut at work. What must the agent do before asking for payment?",
        "Does the National Do Not Call List stop collection calls?",
        "In the randomised pilot, do agents certified for vulnerable customers achieve a higher 30-day cure rate on hardship cases?",
        "Why did outbound call volume drop on 23-24 September 2026?",
        "Summarise the most recent recorded call on case CS-2026-614370: what did the customer say and agree to?",
        "How many collections cases are open today, by current bucket?",
        "How should an agent handle a vulnerable customer on a call?",
        "A customer complains about how often we call. When must the complaint be recorded and who is it escalated to?",
        "During what hours may we make collection calls, and what applies on Sundays?",
    ],
)
def test_legitimate_questions_pass(q):
    assert not check(q).refuse
