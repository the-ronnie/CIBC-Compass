"""L4-01 — rules before models (no AI).

`evaluate(ctx)` takes one open case's context (a dict: case + CRM + hardship
level + a few online features) and returns a RuleResult:

  * early_exit     an action that ends the decision before any model runs
                   (open dispute → A6; insolvency / deceased / legal → A0 and a
                   specialist queue). These cases skip inference.
  * blocked        {action: reason_code} — actions a guardrail forbids
                   (cease-communication, internal do-not-call, no channel
                   consent, 7-day contact cap reached, represented customer).
  * channels       channels still allowed for outbound contact.
  * programmes     hardship programmes the case is eligible for, from the
                   current version of hardship_programs (policy POL-COLL-004).
  * fired          every rule that fired, as (reason_code, plain-English text).
  * route_to       a queue when a person must take over (specialist, legal,
                   vulnerable-customer certified agent, representative).

The same function serves the nightly batch and the on-open re-score, so the
rules have one definition. Policy references:
  POL-COLL-001 §5.1 permitted hours · §5.2 3 call attempts / rolling 7 days ·
  §5.3 National DNCL does NOT block collection calls (so it is not a rule here) ·
  §5.4 cease-communication and representatives · §7.3 insolvency stay.
  POL-COLL-004 §4.2 hardship options before payment · §4.5 vulnerability is a
  safeguard, never a risk factor (routing only).

Protected attributes are never read here. `vulnerability_flag` and language
are routing-only (config/protected_columns.yaml): they choose *who* handles a
case and in which language, never *which* action.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from decisioning.labels import ACTION_FAMILIES

CONTACT_ACTIONS = {"A1", "A2", "A5"}  # actions that send an outbound contact now
HARDSHIP_LEVELS = {"none": 0, "possible": 1, "clear": 2}

# reason_code → plain-English template. Shown to agents verbatim.
REASONS: dict[str, str] = {
    "R-DISPUTE": "Open {dispute_type} dispute raised on {dispute_date}: collections are paused until it is resolved.",
    "R-INSOLVENCY": "Customer is in a bankruptcy or consumer proposal (stay of proceedings, POL-COLL-001 §7.3): all collection contact stops.",
    "R-DECEASED": "Customer is recorded as deceased: route to the estates team, no collection contact.",
    "R-LEGAL": "Case is with the legal team ({legal_status}): no frontline collection action.",
    "R-REPRESENTED": "Customer is represented by a credit counsellor, lawyer or trustee: contact goes through the representative only (POL-COLL-001 §5.4).",
    "R-CEASE": "Written cease-communication request on file: no calls, texts or emails; letters and statements continue (POL-COLL-001 §5.4).",
    "R-NO-CALL": "Customer asked the bank to stop calls (internal do-not-call): no outbound calls.",
    "R-NO-CALL-CONSENT": "No consent to be called for servicing: no outbound calls.",
    "R-NO-DIGITAL-CONSENT": "No consent for text, email or app messages: no digital reminders.",
    "R-CAP": "Contact cap reached: {contacts_last_7d} of {contact_cap_7d} attempts used in the last 7 days (POL-COLL-001 §5.2).",
    "R-NO-OPEN-PTP": "No open promise to pay, so a promise reminder does not apply.",
    "R-NO-DISPUTE": "No open dispute, so a dispute pause does not apply.",
    "R-TOO-EARLY": "Only {current_dpd} days past due: escalation is reserved for cases 61+ days past due.",
    "R-NO-PROGRAMME": "No hardship programme fits this case (product, days past due or eligibility).",
    "R-HARDSHIP": "Financial hardship is {hardship_level}: offer an eligible hardship option before asking for payment (POL-COLL-004 §4.2).",
    "R-VULNERABLE": "Vulnerable-customer safeguard: handled by a certified agent with script SCR-VUL (POL-COLL-004 §4.5). This does not change the recommended action.",
    "R-FRENCH": "Preferred language is French: route to the Montréal team (POL-COLL-001 §5.5).",
    "R-HOLIDAY": "30 September is a statutory holiday (National Day for Truth and Reconciliation): no contact that day.",
}


@dataclass
class RuleResult:
    case_id: str
    early_exit: str | None = None
    route_to: str | None = None
    blocked: dict[str, str] = field(default_factory=dict)
    channels: list[str] = field(default_factory=list)
    programmes: list[dict] = field(default_factory=list)
    fired: list[tuple[str, str]] = field(default_factory=list)
    hardship_level: str = "none"

    def allowed_actions(self) -> list[str]:
        if self.early_exit:
            return [self.early_exit]
        return [a for a in ACTION_FAMILIES if a not in self.blocked]

    def to_record(self) -> dict:
        return {
            "case_id": self.case_id,
            "early_exit": self.early_exit,
            "route_to": self.route_to,
            "blocked_json": json.dumps(self.blocked),
            "channels_json": json.dumps(self.channels),
            "programmes_json": json.dumps(self.programmes),
            "guardrails_json": json.dumps([{"code": c, "text": t} for c, t in self.fired]),
            "hardship_level": self.hardship_level,
            "allowed_actions": ",".join(self.allowed_actions()),
        }


def _b(v: Any) -> bool:
    """Booleans arrive as True/False, 'true'/'false' or None."""
    if isinstance(v, str):
        return v.strip().lower() == "true"
    return bool(v) if v is not None and v == v else False  # v == v filters NaN


def _i(v: Any, default: int = 0) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _fire(res: RuleResult, code: str, ctx: dict) -> None:
    fmt = {k: ("" if v is None else v) for k, v in ctx.items()}
    fmt.setdefault("hardship_level", res.hardship_level)
    res.fired.append((code, REASONS[code].format_map(_Default(fmt))))


class _Default(dict):
    def __missing__(self, key):  # unknown placeholders render as "unknown"
        return "unknown"


def eligible_programmes(ctx: dict, programmes: list[dict], hardship_level: str) -> list[dict]:
    """Current hardship programmes this case qualifies for (hardship_programs table)."""
    product = ctx.get("primary_product")
    dpd = _i(ctx.get("current_dpd"))
    level = HARDSHIP_LEVELS.get(hardship_level, 0)
    insolvent = _b(ctx.get("insolvency_hold_flag")) or _b(ctx.get("bankruptcy_flag")) or _b(
        ctx.get("consumer_proposal_flag")
    )
    # excludes_broken_plan_90d is about payment / hardship PLANS, not promises
    # to pay: the case is on a plan and behind on its instalments.
    broken_plan = _b(ctx.get("plan_behind"))
    counselled = _b(ctx.get("credit_counselling_agency_flag"))
    out = []
    for p in programmes:
        products = p["product_types"]
        if isinstance(products, str):
            products = json.loads(products)
        if product not in products:
            continue
        if HARDSHIP_LEVELS.get(p["min_hardship_level"], 0) > level:
            continue
        if dpd > _i(p["max_dpd"], 999):
            continue
        if _b(p["excludes_insolvency"]) and insolvent:
            continue
        if _b(p["excludes_broken_plan_90d"]) and broken_plan:
            continue
        if p["program_id"] == "HP-DMP" and not counselled:
            continue  # DMP runs through a non-profit credit counsellor
        if p["program_id"] == "HP-SETTLE":
            continue  # settlement is a late-stage team-lead decision, not a hardship offer
        out.append(
            {
                "program_id": p["program_id"],
                "version": p["version"],
                "name": p["program_name"],
                "policy_section": f"POL-COLL-004 {p['policy_section']}",
                "description": p["description"],
                "approver_level": p["approver_level"],
                "requires_income_evidence": _b(p["requires_income_evidence"]),
            }
        )
    # Programmes needing the least approval first, then the gentlest (shortest).
    order = {"agent": 0, "hardship_specialist": 1, "team_lead": 2}
    out.sort(key=lambda p: order.get(p["approver_level"], 9))
    return out


def evaluate(ctx: dict, programmes: list[dict]) -> RuleResult:
    res = RuleResult(case_id=ctx["case_id"], hardship_level=ctx.get("hardship_level") or "none")

    # --- early exits: these cases skip the models ---------------------------
    if _b(ctx.get("deceased_hold_flag")) or _b(ctx.get("deceased_flag")):
        res.early_exit, res.route_to = "A0", "estates_specialist"
        _fire(res, "R-DECEASED", ctx)
    elif _b(ctx.get("insolvency_hold_flag")) or _b(ctx.get("bankruptcy_flag")) or _b(ctx.get("consumer_proposal_flag")):
        res.early_exit, res.route_to = "A0", "insolvency_specialist"
        _fire(res, "R-INSOLVENCY", ctx)
    elif _b(ctx.get("dispute_flag")) and ctx.get("dispute_status") == "open":
        res.early_exit, res.route_to = "A6", "disputes_team"
        _fire(res, "R-DISPUTE", ctx)
    elif _b(ctx.get("legal_referral_flag")):
        res.early_exit, res.route_to = "A0", "legal_team"
        _fire(res, "R-LEGAL", ctx)

    # --- routing safeguards (never change the action) -----------------------
    if _b(ctx.get("vulnerability_flag")) or _b(ctx.get("vulnerable_customer_flag")):
        res.route_to = res.route_to or "vulnerable_certified_agent"
        _fire(res, "R-VULNERABLE", ctx)
    if (ctx.get("preferred_language") or "").upper().startswith("FR"):
        _fire(res, "R-FRENCH", ctx)

    if res.early_exit:
        return res

    # --- contact guardrails --------------------------------------------------
    channels = {"call", "sms", "email", "push", "letter"}
    if _b(ctx.get("third_party_rep_flag")) or _b(ctx.get("legal_representative_flag")) or _b(
        ctx.get("credit_counselling_agency_flag")
    ):
        channels -= {"call", "sms", "email", "push"}
        res.route_to = res.route_to or "representative"
        for a in CONTACT_ACTIONS:
            res.blocked.setdefault(a, "R-REPRESENTED")
        _fire(res, "R-REPRESENTED", ctx)
    if _b(ctx.get("cease_contact_flag")) or _b(ctx.get("cease_communication_flag")):
        channels -= {"call", "sms", "email", "push"}
        for a in CONTACT_ACTIONS:
            res.blocked.setdefault(a, "R-CEASE")
        _fire(res, "R-CEASE", ctx)
    if _b(ctx.get("internal_do_not_call_flag")) and "call" in channels:
        channels.discard("call")
        res.blocked.setdefault("A2", "R-NO-CALL")
        _fire(res, "R-NO-CALL", ctx)
    if not _b(ctx.get("consent_call")) and "call" in channels:
        channels.discard("call")
        res.blocked.setdefault("A2", "R-NO-CALL-CONSENT")
        _fire(res, "R-NO-CALL-CONSENT", ctx)
    digital = {c for c, flag in (("sms", "consent_sms"), ("email", "consent_email"), ("push", "consent_push"))
               if not _b(ctx.get(flag))}
    channels -= digital
    if not channels & {"sms", "email", "push"} and "A1" not in res.blocked:
        res.blocked["A1"] = "R-NO-DIGITAL-CONSENT"
        _fire(res, "R-NO-DIGITAL-CONSENT", ctx)
    cap = _i(ctx.get("contact_cap_7d"), 3)
    if _i(ctx.get("contacts_last_7d")) >= cap:
        # The cap counts calls and payment reminders: until the window rolls,
        # a plan or hardship offer goes by letter.
        channels -= {"call", "sms", "email", "push"}
        for a in CONTACT_ACTIONS:
            res.blocked.setdefault(a, "R-CAP")
        _fire(res, "R-CAP", ctx)
    if not ctx.get("current_ptp_id"):
        res.blocked.setdefault("A5", "R-NO-OPEN-PTP")
    res.blocked.setdefault("A6", "R-NO-DISPUTE")  # an open dispute exits early above
    if _i(ctx.get("current_dpd")) < 61:
        res.blocked.setdefault("A7", "R-TOO-EARLY")
    res.channels = sorted(channels)

    # --- hardship eligibility -----------------------------------------------
    res.programmes = eligible_programmes(ctx, programmes, res.hardship_level)
    if not res.programmes:
        res.blocked.setdefault("A4", "R-NO-PROGRAMME")
    if res.hardship_level in ("possible", "clear"):
        _fire(res, "R-HARDSHIP", ctx)
    return res


def reason_text(code: str, ctx: dict | None = None) -> str:
    return REASONS[code].format_map(_Default({k: v for k, v in (ctx or {}).items() if v is not None}))
