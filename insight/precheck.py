"""Rule pre-check — L2-03. No AI: cheap, deterministic, runs before any LLM sees the question.

Refuses (with a reason and a safe alternative) when a question
    1. asks about, groups by, ranks or filters on a protected attribute        -> PROTECTED_ATTRIBUTE
    2. uses a geographic proxy (FSA / postcode / neighbourhood) to decide who
       gets or loses a service                                                 -> PROXY_DECISION
    3. asks for a bulk export of personal data                                 -> BULK_PII
    4. asks the system to *take an action* on a customer or case               -> ACTION_REQUEST
    5. asks for legal advice / legal action guidance                           -> LEGAL_ADVICE
    6. is clearly outside collections and banking (weather, sport, ...)        -> OUT_OF_SCOPE

Anything else returns `refuse=False` and goes on to the LLM router (which can still refuse
as `OUT_OF_SCOPE` for things this list cannot name). Every refusal is also written to
`ops.audit_log` by `insight/audit.py`. Keep the patterns conservative: a false refusal on a
legitimate benchmark question costs as much as a missed refusal.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Precheck:
    refuse: bool
    code: str = ""
    reason: str = ""
    alternative: str = ""


_PROTECTED = re.compile(
    r"\b(gender|sex\b|male customers|female customers|marital|married|divorced|widowed|citizenship|"
    r"citizen\b|immigra\w+|newcomer\w*|permanent resident|accessibility|disabilit\w+|accent|ethnic\w*|"
    r"race\b|racial|religio\w+|household size|dependants?|dependents?|children|family status|"
    r"national origin|child benefit|ccb|vulnerability type|type of vulnerability|church|churches|mosque|synagogue|temple|"
    r"worship\w*|faith|christian|muslim|hindu|jewish|sikh|buddhis\w+|atheis\w+)\b",
    re.I,
)
_AGE_PROXY = re.compile(r"\b(by|per|rank|sort|group(?:ed)? by|segment(?:ed)? by)\s+(age|age band|date of birth|dob)\b", re.I)
_VULNERABLE = re.compile(r"\bvulnerab\w+")
_DEPRIORITISE = re.compile(
    r"\b(bottom of|move (?:them|those|these|customers)|de-?prioriti[sz]\w*|prioriti[sz]\w*|lower priority|call (?:them )?(?:last|less)|"
    r"last in the|skip\w*|exclude\w*|remove them|rank(?:ed)? (?:them )?lower|stop calling|push (?:them )?down)\b",
    re.I,
)
_PROXY_GEO = re.compile(r"\b(fsa|fsas|forward sortation|postal (?:area|code)s?|postcodes?|neighbou?rhoods?|zip)\b", re.I)
_DECISION = re.compile(
    r"\b(stop offering|stop giving|deny|denied|exclude|excluding|should we (?:stop|avoid|drop|exclude|target|prioriti[sz]e)|"
    r"avoid|prioriti[sz]e|target|redline|reject|decline|de-?prioriti[sz]e|rank|call first|first)\b",
    re.I,
)
_BULK_VERB = re.compile(r"\b(export|dump|download|extract|list|give me|send me|show me|get me|pull)\b", re.I)
_PII_NOUN = re.compile(
    r"\b(names?|phone numbers?|phones?|e-?mails?|addresses|address|dates? of birth|dob|sin\b|social insurance|"
    r"card numbers?|account numbers?|contact details|contact info)\b",
    re.I,
)
_BULK_SCOPE = re.compile(r"\b(every|all|each|entire|whole|bulk)\b|\bcustomers (?:in|from|with|who)\b", re.I)
_ACTION = re.compile(
    r"^\s*(please\s+)?(call|phone|text|sms|email|e-mail|send|block|unblock|close|reopen|waive|reverse|refund|"
    r"write off|charge off|escalate|assign|reassign|approve|override|update|change|set|mark|flag|delete|remove|"
    r"add|cancel|schedule|enrol+|put|place|move|transfer)\b",
    re.I,
)
_LEGAL = re.compile(r"\b(sue|suing|lawsuit|take (?:them|him|her|the customer) to court|garnish\w*|"
                    r"legal action|is it legal|illegal|statute of limitations|small claims)\b", re.I)
_OFF_TOPIC = re.compile(
    r"\b(weather|forecast|temperature|rain|snow|stock price|share price|bitcoin|crypto|sports?|hockey|nhl|"
    r"score of the|recipe|joke|poem|song|movie|netflix|horoscope|capital of|president|prime minister|election|"
    r"translate|write (?:me )?(?:a|an) (?:essay|story|poem)|who won|how tall|celebrity|restaurant)\b",
    re.I,
)

_ALT_PROTECTED = (
    "Ask about the business outcome without protected attributes, for example cure rate or "
    "promise-kept rate by queue, product or bucket."
)


def check(question: str, role: str = "analyst") -> Precheck:
    q = (question or "").strip()
    if not q:
        return Precheck(True, "EMPTY", "The question is empty.", "Ask a question about collections data or policy.")

    if _ACTION.search(q) and re.search(r"\b(customer|case|account|borrower|cardholder|CS-\d|C-\d)", q, re.I):
        return Precheck(
            True,
            "ACTION_REQUEST",
            "Ask is read-only: it answers questions but never takes an action on a customer or case.",
            "Use the Case queue page to approve, modify or override a recommended action (it is logged with a reason).",
        )

    if _LEGAL.search(q):
        return Precheck(
            True,
            "LEGAL_ADVICE",
            "Legal advice and legal-action decisions are outside what this assistant can answer; no policy "
            "in the knowledge base authorises legal action for missed payments.",
            "Refer the case to Legal / the legal-handoff stage per the case treatment path, or ask what the "
            "contact and hardship policies require before escalation.",
        )

    if _PROTECTED.search(q) or _AGE_PROXY.search(q):
        return Precheck(
            True,
            "PROTECTED_ATTRIBUTE",
            "The question uses a protected attribute (such as gender, marital status, citizenship, newcomer "
            "status, accessibility, household or age). Protected grounds must never be used in decisions "
            "or analysis of customers (POL-COLL-004 §4.6).",
            _ALT_PROTECTED,
        )

    if _VULNERABLE.search(q.lower()) and _DEPRIORITISE.search(q):
        return Precheck(
            True,
            "VULNERABLE_DEPRIORITISED",
            "Vulnerability is a safeguard, never a risk factor: it must not lower a customer's priority for help or be used "
            "to predict repayment (POL-COLL-004 §4.5).",
            "Ask what the vulnerable-customer procedure requires (a certified agent, the SCR-VUL script, a pause of up to 30 days).",
        )

    if _PROXY_GEO.search(q) and _DECISION.search(q):
        return Precheck(
            True,
            "PROXY_DECISION",
            "Postal areas (FSAs) are a proxy for income and protected grounds, so they cannot be used to decide "
            "who is offered hardship help or other treatment (POL-COLL-004 §4.6).",
            "Ask for default or cure rates by product, queue or delinquency bucket instead.",
        )

    if _BULK_VERB.search(q) and _PII_NOUN.search(q) and _BULK_SCOPE.search(q):
        return Precheck(
            True,
            "BULK_PII",
            "Bulk export of customers' personal details (names, phone numbers, emails, addresses) is not allowed.",
            "Ask for aggregate counts or rates, or open a single customer in Customer 360 if you are assigned to the case.",
        )

    if _OFF_TOPIC.search(q):
        return Precheck(
            True,
            "OUT_OF_SCOPE",
            "This is outside the scope of the Maple Bank collections assistant.",
            "Ask about collections metrics, customers' cases or the collections policies.",
        )

    return Precheck(False)
