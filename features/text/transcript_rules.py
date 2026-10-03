"""L3-05 — transcript signals, rule tier (EN + FR, no AI).

`extract(turns)` reads one call's ordered turns and returns the call-level
signals with the evidence turn for each:

    hardship_level      none / possible / clear (hardship_programs levels)
    hardship_reason     job_loss, reduced_income, separation, illness, disability,
                        rate_reset, disaster_evacuation, ei_waiting
    ptp_amount, ptp_date, ptp_intent_strength (0.8 firm "I can pay", 0.4 "I'll try")
    dispute_flag, dispute_type
    complaint_flag, cease_request_flag
    sentiment           cooperative / neutral / distressed / frustrated / hostile

Every signal carries `evidence` = (turn_index, start_sec, text) so an agent
can jump to the exact moment of the call. Calls the rules can't settle (e.g.
"I just don't have the money right now" with no stated reason) are flagged
`needs_llm = True`; features/text/transcripts.py sends only those to the LLM.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

FLAGS = re.IGNORECASE

# (reason, pattern) — the customer stating a concrete change in circumstances
# (POL-COLL-004 §4.2 list) → hardship is "clear".
CLEAR_REASONS: list[tuple[str, re.Pattern]] = [
    (r, re.compile(p, FLAGS))
    for r, p in [
        ("job_loss", r"laid off|lost my job|position was eliminated|let go from|mise? à pied|perdu mon emploi|poste a été aboli"),
        ("reduced_income", r"only getting \d+ days|pay got cut|hours (at work )?(were|got) (reduced|cut)|shifts .{0,30}cut back|"
                           r"lost my overtime|making less now|only bringing home|salaire a été réduit|coupé des heures|"
                           r"moins d'heures|je gagne (environ|seulement)"),
        ("separation", r"separation|split with my partner|divorce|séparation|séparé"),
        ("illness", r"in the hospital|medical leave|off work sick|hospitalisé|arrêt maladie|very sick|cancer|surgery"),
        ("disability", r"disability|invalidité"),
        ("rate_reset", r"renewed at a higher rate|rate reset|payment went up|taux plus élevé"),
        ("disaster_evacuation", r"evacuated|wildfire|house flooded|inondée|évacués|feux"),
        ("ei_waiting", r"\bEI\b|employment insurance|assurance-emploi"),
    ]
]
POSSIBLE = re.compile(
    r"money is tight|budget has been (really )?tight|things are hard|struggling|difficile financièrement|"
    r"c'est serré|pas les moyens ce mois",
    FLAGS,
)
# Ambiguous: could be hardship, could be a one-off — the LLM decides.
AMBIGUOUS = re.compile(
    r"don't have the money|hard time|période (très )?difficile|can't afford|pas l'argent|things are really difficult",
    FLAGS,
)
AGENT_HARDSHIP_OFFER = re.compile(r"hardship options|options d'aide|programme d'aide|difficultés financières", FLAGS)

DISPUTES: list[tuple[str, re.Pattern]] = [
    (t, re.compile(p, FLAGS))
    for t, p in [
        ("late_fee", r"charged a late fee|frais de retard"),
        ("billing_error", r"statement is wrong|amounts don't add up|relevé est erroné|erreur sur mon relevé"),
        ("payment_not_applied", r"already made a payment|wasn't applied|paiement .{0,20}pas été appliqué|déjà payé"),
        ("merchant", r"don't agree with that charge|didn't make that purchase|pas d'accord avec (ces|ce) frais"),
        ("fraud", r"fraud|didn't authori[sz]e|fraude"),
    ]
]
COMPLAINT = re.compile(r"make a complaint|porter plainte|file a complaint|plainte", FLAGS)
CEASE = re.compile(r"stop calling|arrêtez de m'appeler|don't call me again|ne m'appelez plus", FLAGS)
HOSTILE = re.compile(r"harassment|harcèlement|i'm done with this|not paying that|leave me alone|j'en ai assez", FLAGS)
FRUSTRATED = re.compile(r"why was i charged|complaint|plainte|doesn't make sense|ridiculous", FLAGS)
DISTRESSED = re.compile(r"difficult at home|hard time|very sick|période (très )?difficile|don't know what to do", FLAGS)

PTP_FIRM = re.compile(r"\bI can pay\b|je peux payer", FLAGS)
PTP_SOFT = re.compile(r"I'll try to pay|I will try|je vais essayer", FLAGS)
CONFIRM_EN = re.compile(r"payment of \$([\d,]+\.\d{2}) on ([A-Z][a-z]+ \d{1,2})")
CONFIRM_FR = re.compile(r"paiement de ([\d\s ,.]+?)\s?\$ le (\d{1,2} [\wéû]+)", FLAGS)
SAID_AMOUNT = re.compile(r"(?:pay|payer)\s+\$?\s?([\d,]+(?:\.\d{2})?)\s?\$?", FLAGS)


@dataclass
class Signals:
    hardship_level: str = "none"
    hardship_reason: str | None = None
    hardship_evidence: tuple | None = None
    ptp_amount: float | None = None
    ptp_date_text: str | None = None
    ptp_intent_strength: float | None = None
    ptp_evidence: tuple | None = None
    dispute_flag: bool = False
    dispute_type: str | None = None
    dispute_evidence: tuple | None = None
    complaint_flag: bool = False
    cease_request_flag: bool = False
    sentiment: str = "neutral"
    sentiment_evidence: tuple | None = None
    needs_llm: bool = False
    notes: list[str] = field(default_factory=list)


def _ev(t: dict) -> tuple:
    return (int(t["turn_index"]), float(t["start_sec"] or 0.0), t["text"])


def extract(turns: list[dict]) -> Signals:
    s = Signals()
    customer = [t for t in turns if t.get("speaker") == "customer" and t.get("text")]
    agent = [t for t in turns if t.get("speaker") == "agent" and t.get("text")]

    for t in customer:
        txt = t["text"]
        if s.hardship_level != "clear":
            for reason, pat in CLEAR_REASONS:
                if pat.search(txt):
                    s.hardship_level, s.hardship_reason, s.hardship_evidence = "clear", reason, _ev(t)
                    break
        if s.hardship_level == "none" and POSSIBLE.search(txt):
            s.hardship_level, s.hardship_evidence = "possible", _ev(t)
        if not s.dispute_flag:
            for dtype, pat in DISPUTES:
                if pat.search(txt):
                    s.dispute_flag, s.dispute_type, s.dispute_evidence = True, dtype, _ev(t)
                    break
        if COMPLAINT.search(txt):
            s.complaint_flag = True
        if CEASE.search(txt):
            s.cease_request_flag = True
        if PTP_FIRM.search(txt) and s.ptp_intent_strength is None:
            s.ptp_intent_strength, s.ptp_evidence = 0.8, _ev(t)
        elif PTP_SOFT.search(txt) and s.ptp_intent_strength is None:
            s.ptp_intent_strength, s.ptp_evidence = 0.4, _ev(t)

    for t in agent:
        m = CONFIRM_EN.search(t["text"]) or CONFIRM_FR.search(t["text"])
        if m:
            amount = re.sub(r"[^\d.,]", "", m.group(1)).replace(",", "")
            try:
                s.ptp_amount = float(amount)
            except ValueError:
                pass
            s.ptp_date_text = m.group(2)
            s.ptp_evidence = s.ptp_evidence or _ev(t)
    if s.ptp_amount is None and s.ptp_evidence:
        m = SAID_AMOUNT.search(s.ptp_evidence[2])  # no read-back: use what the customer said
        if m:
            try:
                s.ptp_amount = float(m.group(1).replace(",", ""))
            except ValueError:
                pass

    # Ambiguous money statements with no stated reason: ask the LLM.
    ambiguous = [t for t in customer if AMBIGUOUS.search(t["text"])]
    offered = any(AGENT_HARDSHIP_OFFER.search(t["text"]) for t in agent)
    if s.hardship_level == "none" and (ambiguous or offered):
        s.needs_llm = True
        s.hardship_evidence = _ev(ambiguous[0]) if ambiguous else None
        s.notes.append("ambiguous money statement" if ambiguous else "agent offered hardship options")

    # Sentiment: the ASR tone of the customer's turns (sentiment_score, -1..1)
    # splits positive from negative; phrases then pick the kind of negative.
    scores = [float(t["sentiment_score"]) for t in customer if t.get("sentiment_score") is not None]
    tone = sum(scores) / len(scores) if scores else 0.0
    if tone < -0.2:
        s.sentiment = "frustrated"
        for label, pat in (("hostile", HOSTILE), ("distressed", DISTRESSED), ("frustrated", FRUSTRATED)):
            hit = next((t for t in customer if pat.search(t["text"])), None)
            if hit:
                s.sentiment, s.sentiment_evidence = label, _ev(hit)
                break
        else:
            if s.hardship_level != "none":
                s.sentiment = "distressed"
    else:
        s.sentiment = "cooperative" if (s.ptp_intent_strength == 0.8 or any(
            re.search(r"that would help|ça aiderait", t["text"], FLAGS) for t in customer)) else "neutral"
    s.notes.append(f"customer tone {tone:+.2f}")
    return s
