"""L4-04 — from scores and rules to one action, channel and time slot.

Order of decisions (each step is explainable on its own):

1. Rules (L4-01): early exits (dispute → A6; insolvency / deceased / legal →
   A0 + specialist) and blocked actions.
2. Hardship policy (POL-COLL-004 §4.2): hardship possible/clear → A4 with the
   first eligible programme, or A0 + hardship specialist when none fits.
   Never ask a customer in hardship for a payment first.
3. Escalation policy: 61+ days past due and < 15% chance of curing → A7.
4. Value for every remaining allowed action, pick the highest:

       value = uplift(segment) × reach(channel) × overdue − unit cost − fatigue

   uplift(segment)  measured on the randomised test cells (decisioning/uplift.py),
                    shrunk by its standard error; 0 where contact made no difference
   reach            P(right-party contact) in the best slot for calls
                    (decisioning/aux_models.py), relative to the average RPC rate;
                    1 for digital (a link works whenever it is read)
   unit cost        channel_capacity.unit_cost_cad
   fatigue          a cost per recent contact (customer experience, complaint risk)

   If nothing beats 0 → A0: contact is not expected to change the outcome, so
   wait and save the cost (the randomised no-contact cell backs this up).
5. Capacity (fill_capacity): calls are allocated by value within each time
   band's capacity on the scoring day; overflow moves to the next best band,
   then to a digital reminder.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from decisioning.labels import ACTION_FAMILIES
from decisioning.rules import RuleResult
from decisioning.uplift import uplift_for

# CAD per unit, from channel_capacity.unit_cost_cad (Sep 2026).
CHANNEL_COST = {"call": 2.40, "sms": 0.01, "email": 0.001, "push": 0.001, "letter": 1.10, "none": 0.0, "internal": 0.0}
FATIGUE_BASE = 0.25        # CAD-equivalent cost of any contact (customer experience)
FATIGUE_PER_RECENT = 0.50  # extra per attempt already made in the last 7 days
AVG_RPC = 0.4766           # outbound-call RPC rate (features.labels_rpc)
ESCALATE_THRESHOLD = 0.15
PLAN_EXTRA_UPLIFT = 0.0    # no causal estimate for plans: they compete on contact uplift only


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
    return ctx.get("best_call_band") or "17-21"


def _fatigue(ctx: dict) -> float:
    return FATIGUE_BASE + FATIGUE_PER_RECENT * float(ctx.get("contacts_last_7d") or 0)


def _contact_value(action: str, channel: str, ctx: dict, uplift: float) -> tuple[float, str]:
    overdue = float(ctx.get("total_overdue") or 0.0)
    reach = 1.0
    if channel == "call":
        p_rpc = ctx.get("best_p_rpc")
        reach = (float(p_rpc) / AVG_RPC) if p_rpc is not None else 1.0
    gain = uplift * reach * overdue
    cost = CHANNEL_COST.get(channel, 0.0)
    fatigue = _fatigue(ctx)
    value = round(gain - cost - fatigue, 2)
    how = (f"expected gain ${gain:,.2f} ({uplift:.1%} measured uplift × ${overdue:,.0f} overdue"
           + (f" × {reach:.2f} reach in the {_slot(ctx, channel)} slot" if channel == "call" else "")
           + f") − ${cost:.2f} {channel} cost − ${fatigue:.2f} contact fatigue = ${value:,.2f}")
    return value, how


def decide(ctx: dict, rules: RuleResult, p_cure: float | None, uplift_table: list[dict] | None = None) -> Decision:
    allowed = rules.allowed_actions()
    p = 0.5 if p_cure is None else p_cure
    seg = uplift_for(p_cure, uplift_table or [])
    uplift = float(seg["uplift_used"]) if seg else 0.0

    def make(action: str, why: str, value: float = 0.0) -> Decision:
        ch = _channel_for(action, rules.channels)
        return Decision(action, ch, _slot(ctx, ch), value, why)

    cands: list[tuple[str, str, float]] = []  # (action, why, value) — policy items first
    if rules.early_exit:
        cands.append((rules.early_exit, rules.fired[0][1], 0.0))
    else:
        if rules.hardship_level in ("possible", "clear"):
            if "A4" in allowed:
                prog = rules.programmes[0]
                cands.append(("A4", f"Hardship is {rules.hardship_level}; {prog['name']} ({prog['program_id']}, "
                                    f"{prog['policy_section']}) fits this {ctx.get('primary_product')} case.", 0.0))
            else:
                cands.append(("A0", f"Hardship is {rules.hardship_level} but no programme fits: a hardship "
                                    "specialist should review before any payment request.", 0.0))
        dpd = int(ctx.get("current_dpd") or 0)
        if dpd >= 61 and p < ESCALATE_THRESHOLD and "A7" in allowed:
            cands.append(("A7", f"{dpd} days past due and only {p:.0%} chance of curing.", 0.0))

        valued: list[tuple[str, str, float]] = []
        for a in ("A1", "A2", "A5", "A3"):
            if a not in allowed:
                continue
            if a == "A3" and int(ctx.get("ptp_broken_90d") or 0) == 0 and dpd < 31:
                continue  # plans are for repeat breakers or later-stage cases
            ch = _channel_for(a, rules.channels)
            v, how = _contact_value(a, ch, ctx, uplift + (PLAN_EXTRA_UPLIFT if a == "A3" else 0.0))
            lead = {
                "A1": "A digital reminder with a payment link",
                "A2": "A call",
                "A5": f"A reminder of the open ${float(ctx.get('current_ptp_amount') or 0):,.2f} promise"
                      + (f" ({float(ctx['p_break']):.0%} risk it breaks)" if ctx.get("p_break") is not None else ""),
                "A3": "A structured payment plan",
            }[a]
            valued.append((a, f"{lead}: {how}.", v))
        valued.sort(key=lambda t: -t[2])
        wait_why = (f"{p:.0%} chance of curing on its own and contact is not expected to change that "
                    f"(measured uplift {uplift:.1%} for similar cases): wait and save the cost.")
        if valued and valued[0][2] > 0:
            cands.extend(valued)
            cands.append(("A0", wait_why, 0.0))
        else:
            cands.append(("A0", wait_why, 0.0))
            cands.extend(valued)

    seen, ordered = set(), []
    for a, why, v in cands:
        if a not in seen and (a in allowed or a == "A0"):
            seen.add(a)
            ordered.append((a, why, v))
    best = make(ordered[0][0], ordered[0][1], ordered[0][2])
    if rules.hardship_level in ("possible", "clear") and best.action == "A0" and not rules.early_exit:
        best.route_to = "hardship_specialist"
    if len(ordered) > 1:
        ra, rwhy, rv = ordered[1]
        best.runner_up = ra
        if best.action in ("A4", "A6", "A7") or rules.early_exit or (best.action == "A0" and best.route_to):
            best.runner_up_why = (f"{ACTION_FAMILIES[ra]} was next, but policy puts "
                                  f"'{ACTION_FAMILIES[best.action]}' first here.")
        else:
            best.runner_up_why = (f"{ACTION_FAMILIES[ra]} scored ${rv:,.2f} vs ${best.value_cad:,.2f} "
                                  f"for '{ACTION_FAMILIES[best.action]}'.")
    if best.action == "A4" and rules.programmes:
        best.programme = rules.programmes[0]
        best.approver_level = rules.programmes[0]["approver_level"]
    elif best.action in ("A6", "A7"):
        best.approver_level = "team_lead"
    best.route_to = best.route_to or rules.route_to
    best.candidates = [{"action": a, "why": w, "value_cad": v} for a, w, v in ordered]
    return best


def fill_capacity(recs: list[dict], capacity: dict[str, int]) -> dict:
    """Allocate calls by value within each band's capacity; overflow moves to the
    next band with room, then to a digital reminder (or A0). Mutates recs."""
    used = {band: 0 for band in capacity}
    moved_band = moved_digital = 0
    calls = sorted((r for r in recs if r["channel"] == "call"), key=lambda r: -(r["value_cad"] or 0))
    for r in calls:
        band = r["time_slot"] or "17-21"
        if used.get(band, 0) < capacity.get(band, 0):
            used[band] = used.get(band, 0) + 1
            continue
        alt = next((b for b in capacity if used[b] < capacity[b]), None)
        if alt:
            r["time_slot"] = alt
            r["action_why"] += f" (moved to the {alt} slot: {band} is full)"
            used[alt] += 1
            moved_band += 1
        else:
            r["action"], r["channel"], r["time_slot"] = "A1", "sms", None
            r["action_name"] = ACTION_FAMILIES["A1"]
            r["action_why"] += " (no call capacity left today: sent a digital reminder instead)"
            moved_digital += 1
    return {"calls": len(calls), "used": used, "capacity": capacity,
            "moved_band": moved_band, "moved_digital": moved_digital}
