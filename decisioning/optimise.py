"""L4-04 — from scores and rules to one action, channel and time slot.

v0 (Checkpoint A): a transparent policy over the calibrated cure probability,
the rules engine and the hardship level, with a value per action used to rank
and to explain why the runner-up lost.

    value(action) = uplift(action) × overdue − unit cost of the channel
    uplift(A0) = 0 by definition; contact uplifts come from UPLIFT (estimated
    on the randomised test cells, see decisioning/evaluate.py).

Hard policy, applied before value:
  * early exit (dispute / insolvency / deceased / legal) → that action;
  * hardship possible or clear → A4 with the first eligible programme, or A0
    and a hardship specialist when no programme fits (never ask a customer in
    hardship for a payment first, POL-COLL-004 §4.2);
  * very likely self-cure → A0 (save the contact and the customer's patience).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from decisioning.labels import ACTION_FAMILIES
from decisioning.rules import RuleResult

# CAD per unit, from channel_capacity.unit_cost_cad (Sep 2026).
CHANNEL_COST = {"call": 2.40, "sms": 0.01, "email": 0.001, "push": 0.001, "letter": 1.10, "none": 0.0, "internal": 0.0}
# Expected cure-rate uplift vs waiting, by action (absolute). Replaced by the
# estimates from the randomised cells in L4-03 / L4-04.
UPLIFT = {"A0": 0.0, "A1": 0.004, "A2": 0.004, "A3": 0.02, "A4": 0.03, "A5": 0.01, "A6": 0.0, "A7": 0.0}

SELF_CURE_THRESHOLD = 0.85
ESCALATE_THRESHOLD = 0.15


@dataclass
class Decision:
    action: str
    channel: str
    time_slot: str | None
    value_cad: float
    why: str
    runner_up: str | None = None
    runner_up_why: str | None = None
    programme: dict | None = None
    approver_level: str = "agent"
    route_to: str | None = None
    candidates: list[dict] = field(default_factory=list)


def _channel_for(action: str, channels: list[str]) -> str:
    prefs = {
        "A0": ["none"],
        "A1": ["sms", "email", "push"],
        "A2": ["call"],
        "A3": ["call", "letter"],
        "A4": ["call", "letter"],
        "A5": ["sms", "email", "call"],
        "A6": ["letter"],
        "A7": ["internal"],
    }[action]
    for c in prefs:
        if c in ("none", "internal") or c in channels:
            return c
    return "letter"


def _slot(ctx: dict, channel: str) -> str | None:
    if channel != "call":
        return None
    start = (ctx.get("preferred_contact_window_start") or "")[:2]
    if start.isdigit():
        h = int(start)
        return "08-12" if h < 12 else "12-17" if h < 17 else "17-21"
    return ctx.get("best_call_band") or "17-21"


def _value(action: str, channel: str, p_cure: float, overdue: float) -> float:
    return round(UPLIFT[action] * overdue - CHANNEL_COST.get(channel, 0.0), 2)


def decide(ctx: dict, rules: RuleResult, p_cure: float | None) -> Decision:
    overdue = float(ctx.get("total_overdue") or 0.0)
    allowed = rules.allowed_actions()
    p = 0.5 if p_cure is None else p_cure

    def make(action: str, why: str) -> Decision:
        ch = _channel_for(action, rules.channels)
        return Decision(action, ch, _slot(ctx, ch), _value(action, ch, p, overdue), why)

    # Candidate preference list for this case, best first, each with a why.
    cands: list[tuple[str, str]] = []
    if rules.early_exit:
        cands.append((rules.early_exit, rules.fired[0][1]))
    else:
        if rules.hardship_level in ("possible", "clear"):
            if "A4" in allowed:
                prog = rules.programmes[0]
                cands.append(("A4", f"Hardship is {rules.hardship_level}; {prog['name']} ({prog['program_id']}, "
                                    f"{prog['policy_section']}) fits this {ctx.get('primary_product')} case."))
            else:
                cands.append(("A0", f"Hardship is {rules.hardship_level} but no programme fits: a hardship "
                                    "specialist should review before any payment request."))
        if ctx.get("current_ptp_id") and "A5" in allowed:
            cands.append(("A5", f"An open promise of ${float(ctx.get('current_ptp_amount') or 0):,.2f} is due "
                                f"{ctx.get('current_ptp_due_date')}: a reminder protects it."))
        if p >= SELF_CURE_THRESHOLD:
            cands.append(("A0", f"{p:.0%} chance of curing without contact: wait and save the contact."))
        if (ctx.get("current_dpd") or 0) >= 61 and p < ESCALATE_THRESHOLD and "A7" in allowed:
            cands.append(("A7", f"{ctx.get('current_dpd')} days past due and only {p:.0%} chance of curing."))
        if (ctx.get("ptp_broken_90d") or 0) > 0 and "A3" in allowed:
            cands.append(("A3", "Promises were broken recently: a structured payment plan is more realistic."))
        if "A1" in allowed:
            cands.append(("A1", f"A low-cost digital reminder with a payment link; {p:.0%} chance of curing."))
        if "A2" in allowed:
            cands.append(("A2", f"A call is needed to reach the customer; {p:.0%} chance of curing."))
        if "A3" in allowed:
            cands.append(("A3", "Contact channels are limited: offer a payment plan by letter."))
        cands.append(("A0", "No contact action is allowed today by the guardrails."))

    seen, ordered = set(), []
    for a, why in cands:
        if a not in seen and (a in allowed or a == "A0"):
            seen.add(a)
            ordered.append((a, why))
    best = make(*ordered[0])
    if rules.hardship_level in ("possible", "clear") and best.action == "A0" and not rules.early_exit:
        best.route_to = "hardship_specialist"
    if len(ordered) > 1:
        ra, rwhy = ordered[1]
        best.runner_up = ra
        best.runner_up_why = (f"{ACTION_FAMILIES[ra]} ranked second: the policy puts "
                              f"'{ACTION_FAMILIES[best.action]}' first for this case.")
    if best.action == "A4" and rules.programmes:
        best.programme = rules.programmes[0]
        best.approver_level = rules.programmes[0]["approver_level"]
    elif best.action in ("A6", "A7"):
        best.approver_level = "team_lead"
    best.route_to = best.route_to or rules.route_to
    best.candidates = [{"action": a, "why": w} for a, w in ordered]
    return best
