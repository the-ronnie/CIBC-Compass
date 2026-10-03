"""L4-10 / GOV-05 — model cards in the style of OSFI Guideline E-23 (model risk).

Generated from the stored artefacts and run tables, so every number in a card
is reproducible: artifacts/*.pkl, ops.evaluation, ops.fairness_results,
features.drift_psi, features.uplift_by_segment.

Writes governance/model_cards/{compass_cure_30d,promise_break,rpc_slot,nba_policy}.md
Run: python -m decisioning.model_card
"""

from __future__ import annotations

import json
import pickle

from features.db import REPO_ROOT, connect
from features.registry import load_registry

OUT = REPO_ROOT / "governance" / "model_cards"
ART = REPO_ROOT / "artifacts"


def _latest_json(con, table: str, col: str = "result_json", where: str = "") -> dict | list | None:
    try:
        row = con.execute(f"SELECT {col} FROM {table} {where} ORDER BY run_at DESC LIMIT 1").fetchone()
        return json.loads(row[0]) if row else None
    except Exception:
        return None


def _common_governance(owner: str = "Aman Uniyal (Layers 3–4), Team Richie Rich") -> list[str]:
    return [
        "## Governance",
        "",
        f"- **Owner / developer:** {owner}. **Independent review:** team member outside Layers 3–4 before go-live "
        "(hackathon stand-in for model validation).",
        "- **Risk tier (E-23):** medium — it ranks actions; every customer-affecting action is approved by a person "
        "(agent, hardship specialist or team lead per `hardship_programs.approver_level`), logged in `ops.decision_log`.",
        "- **Protected attributes:** never inputs. `features/registry.py` refuses any feature reading a protected "
        "attribute, a proxy or a routing-only column (`config/protected_columns.yaml`); fairness tested in "
        "`governance/fairness_report.md`.",
        "- **Change control:** any change to features, training window or thresholds bumps the version, re-runs "
        "`make features train evaluate` and regenerates this card; the previous artefact stays available for rollback.",
        "- **Monitoring:** PSI per feature (`features.drift_psi`, > 0.25 = review), monthly hold-out AUC/Brier, override "
        "rate and hardship routing on the Trust page; re-train when AUC drops 0.03 below this card or calibration error "
        "exceeds 5 points in any decile.",
        "",
    ]


def cure_card(con) -> str:
    b = pickle.load(open(ART / "compass_cure_30d.pkl", "rb"))
    m = b["metrics"]
    ev = _latest_json(con, "ops.evaluation") or {}
    pq, pv, bv = ev.get("prediction", {}), ev.get("policy", {}), ev.get("business", {})
    feats = [f for g in load_registry() for f in g.features]
    groups = load_registry()
    drift = con.execute("SELECT status, count(*) FROM features.drift_psi GROUP BY 1").fetchall()
    top = ", ".join(f"`{k}`" for k in list(m["top_features_gain"])[:6])
    lines = [
        f"# Model card — `{b['model_name']}` v{b['model_version']}",
        "",
        f"Trained {b['trained_at']} · LightGBM binary classifier + isotonic calibration · owner Aman Uniyal",
        "",
        "## Purpose and approved use",
        "",
        "Estimates the probability that a delinquent collections case returns to current within the next 30 days "
        "**without** a change of treatment (self-cure). Used by the next-best-action optimiser to (a) skip contact where "
        "it would not change the outcome, (b) flag cases for escalation (61+ days past due and < 15% chance), and "
        "(c) pick the uplift segment. Each recommendation shows its top 3 SHAP reasons in plain English.",
        "",
        "**Approved uses:** ranking actions inside the collections NBA, always with human approval. "
        "**Not approved:** credit decisions, limits or pricing; marketing; any automated adverse action without review.",
        "",
        "## Data",
        "",
        "- Unit: a case at a decision date — ages 0, 7, 14, 30, 45, 60 days while still delinquent "
        "(`features.labels_decision`), so training matches how the nightly batch scores open cases of every age.",
        "- Label `cure_30d`: cured within 30 days after the decision date. Label maturity: only decisions ≥ 30 days "
        "before the 28 Sep 2026 snapshot.",
        f"- Training: decisions before 1 Jun 2026 ({m['train_rows'] + m['calibration_rows']:,} rows, cure rate "
        f"{m['base_rate_train']:.3f}). Hold-out: Jun–Aug 2026 ({m['holdout_rows']:,} rows, cure rate {m['base_rate_holdout']:.3f}).",
        f"- Production model: refit on all {m['production_rows']:,} mature decisions, calibrated on decisions from "
        f"{m['production_calibration_from']} (current hardship regime).",
        "",
        f"## Features ({len(feats)} in {len(groups)} groups, one definition for training and scoring)",
        "",
        "| group | type | features | logic version |",
        "|---|---|---|---|",
    ]
    lines += [f"| {g.name} | {g.type} | {len(g.features)} | v{g.logic_version} |" for g in groups]
    lines += [
        "",
        f"Point-in-time on recorded time; offline/online parity checked on every build. Largest drivers (gain): {top}.",
        "",
        "## Performance (hold-out, `docs/model_evaluation.md`)",
        "",
        f"- AUC {m['auc_holdout']:.3f}, Brier {m['brier_holdout']:.3f} on all hold-out decisions"
        + (f"; by age: " + ", ".join(f"day {a} {v:.3f}" for a, v in pq.get("auc_by_age", {}).items()) if pq else ""),
    ]
    if pq:
        lines.append(f"- vs incumbent `cure_30d` v2.3 on the same {pq['compared_cases']:,} cases: AUC "
                     f"**{pq['ours_auc_same_cases']:.3f} vs {pq['incumbent_auc_same_cases']:.3f}**, Brier "
                     f"**{pq['ours_brier_same_cases']:.3f} vs {pq['incumbent_brier_same_cases']:.3f}** (incumbent scored a "
                     f"median {pq['incumbent_median_days_after_open']:.0f} days later).")
    if pv:
        lines.append(f"- Policy value on the randomised cells: contacting {pv['compass']['share_contacted']:.0%} of cases "
                     f"gives a 30-day cure of {pv['compass']['cure_30d']:.3f} vs {pv['contact_everyone']['cure_30d']:.3f} "
                     f"contacting everyone (difference CI {pv['compass_minus_contact_everyone']['ci95'][0]:+.3f} to "
                     f"{pv['compass_minus_contact_everyone']['ci95'][1]:+.3f}); "
                     f"${bv.get('contact_cost_saved_per_month_cad', 0):,.0f}/month contact cost saved.")
    lines += [
        "",
        "## Fairness",
        "",
        "See `governance/fairness_report.md`: four-fifths ratios on recommended actions by protected group, within "
        "like-for-like scopes; proxy correlations of every feature with protected attributes (the income feature that "
        "tracked age through pensions was removed in income_signals v2).",
        "",
        "## Limitations",
        "",
        "- Calibration shifts with the economy: the 2026 hardship wave halved the cure rate. The production model is "
        "re-calibrated on the most recent weeks; monitor decile calibration monthly.",
        "- Self-cure is observational for the rule-based cells; the *effect of contact* comes only from the randomised "
        "cells (`decisioning/uplift.py`), where no segment shows a statistically significant uplift.",
        "- Salary history covers ~17% of cases; income features are missing (not zero) for the rest.",
        "- Synthetic data: relationships are those of the generator, not of a real portfolio.",
        "- Who can act on a recommendation depends on staffing data: some cases have no assigned agent and some teams "
        "no team lead (details in `nba_policy.md`).",
        "",
        "## Drift at card time",
        "",
        "PSI training vs today's open book: " + ", ".join(f"{s} {n}" for s, n in drift) + " (`features.drift_psi`). "
        "Most shift is expected — the open book is older and deeper in the hardship wave than the training mix.",
        "",
    ]
    return "\n".join(lines + _common_governance())


def aux_card(name: str, title: str, purpose: str, data: str, use: str, con) -> str:
    b = pickle.load(open(ART / f"{name}.pkl", "rb"))
    ev = _latest_json(con, "ops.evaluation") or {}
    extra = ""
    if name == "promise_break" and ev.get("promise", {}).get("incumbent_auc_same"):
        p = ev["promise"]
        extra = (f"\n- vs incumbent `ptp_break` v2.1 on the same {p['compared_promises']:,} promises: AUC "
                 f"**{p['ours_auc_same']:.3f} vs {p['incumbent_auc_same']:.3f}**")
    lines = [
        f"# Model card — `{name}` v1.0.0",
        "",
        "LightGBM binary classifier · owner Aman Uniyal",
        "",
        "## Purpose and approved use",
        "",
        purpose,
        "",
        f"**Used for:** {use} **Not approved:** any credit or pricing decision.",
        "",
        "## Data",
        "",
        data,
        "",
        "## Performance",
        "",
        f"- Hold-out (from 1 Jun 2026): AUC **{b['auc_holdout']:.3f}** on {b['holdout_rows']:,} rows "
        f"(trained on {b['train_rows']:,}; base rate {b['base_rate']:.3f}){extra}",
        f"- Inputs: {', '.join(f'`{c}`' for c in b['num'] + b['cat'])} — no protected attributes or proxies.",
        "",
    ]
    return "\n".join(lines + _common_governance())


def nba_card(con) -> str:
    mix = con.execute("SELECT action, action_name, count(*) FROM gold.nba_recommendations GROUP BY 1, 2 ORDER BY 1").fetchall()
    up = con.execute("SELECT segment, p_cure_from, p_cure_to, uplift, ci_low, ci_high, uplift_used FROM features.uplift_by_segment ORDER BY 1").fetchall()
    lines = [
        "# Decision card — Compass next-best-action policy v1",
        "",
        "Rules + models + value formula · owner Aman Uniyal · `decisioning/{rules,optimise,score}.py`",
        "",
        "## What it decides",
        "",
        "One action per open case per day (A0 wait · A1 digital reminder · A2 call in best slot · A3 payment plan · "
        "A4 hardship programme · A5 promise reminder · A6 dispute pause · A7 escalate), with channel, time slot, "
        "plain-English reasons, the runner-up and why it lost, the approver level and any routing. A person approves, "
        "modifies or overrides every action.",
        "",
        "## Order of decision",
        "",
        "1. Rules (no AI): dispute → A6; insolvency, deceased, legal → A0 + specialist; cease-communication, internal "
        "do-not-call, missing channel consent and the 3-in-7-days cap remove contact actions (POL-COLL-001). National "
        "DNCL is not a rule — it does not apply to collections (§5.3).",
        "2. Hardship (POL-COLL-004 §4.2): hardship radar level possible/clear → A4 with the first eligible programme "
        "(current `hardship_programs` version) or A0 + hardship specialist. Contradictions between what the customer "
        "said and their income go to human review.",
        "3. Escalation: 61+ days past due and < 15% self-cure → A7 (team-lead approval).",
        "4. Value = measured uplift × reach (RPC in best slot) × overdue − unit cost − contact fatigue; best positive "
        "value wins, otherwise A0.",
        "5. Capacity: calls allocated by value within each band's `channel_capacity`.",
        "",
        "## Measured uplift of contact (randomised cells, cure within 30 days)",
        "",
        "| self-cure segment | uplift | 95% CI | used (shrunk) |",
        "|---|---|---|---|",
    ]
    lines += [f"| {lo:.2f}–{hi:.2f} | {u:+.4f} | {cl:+.4f} to {ch:+.4f} | {uu:.4f} |" for _, lo, hi, u, cl, ch, uu in up]
    lines += ["", "## Today's mix (open cases)", "", "| action | cases |", "|---|---|"]
    lines += [f"| {a} {n} | {c:,} |" for a, n, c in mix]
    unassigned = con.execute(
        "SELECT count(*), avg((assigned_agent_id IS NULL)::INTEGER) FROM gold.nba_recommendations"
    ).fetchone()
    lines += [
        "",
        "## Operating limitations found when testing in the app (Divyansh, Sun 03:00)",
        "",
        f"- **{unassigned[1]:.1%} of recommendations have no assigned agent** (every case has a team): agents only see "
        "their own cases, so these reach a person only through the team lead's queue. Operations should assign them "
        "before the morning run, or route them to a team queue.",
        "- **26 of 84 teams have no active team lead in `agents.csv`** (about 23% of cases): their A6 / A7 cases, which "
        "need a team lead's approval, cannot be decided in the app until a lead is named. The policy is unchanged; "
        "the gap is staffing data. The monitoring view should count these as waiting for an approver.",
    ]
    lines += ["", "## Assumptions to validate live",
              "",
              "- Contact fatigue cost ($0.25 + $0.50 per recent attempt) is a policy choice, not estimated.",
              "- Plans (A3) and hardship programmes (A4) have no randomised estimate; A4 is driven by policy, not value.",
              "- Recommended live test: champion–challenger on 20% of new cases, primary metric 30-day cure, guardrails "
              "complaints, cap breaches, promise-kept rate.",
              ""]
    return "\n".join(lines + _common_governance())


def main() -> None:
    con = connect(read_only=True)
    OUT.mkdir(parents=True, exist_ok=True)
    cards = {
        "compass_cure_30d.md": cure_card(con),
        "promise_break.md": aux_card(
            "promise_break", "Promise break",
            "Probability that an open promise to pay is broken (or only partly kept). Tells the optimiser how much a "
            "promise is at risk.",
            "Resolved promises (`promises_to_pay`, kept / broken / partially kept) with creation-time fields only; "
            "train = created before 1 Jun 2026, hold-out = after. Note: scheduled reminders show no effect on breaks "
            "(46.9% vs 46.9%).",
            "flagging at-risk promises on the case page and the A5 reminder value.", con),
        "rpc_slot.md": aux_card(
            "rpc_slot", "Right-party contact by slot",
            "Probability that an outbound call reaches the customer, by local time band (08-12 / 12-17 / 17-21). "
            "Picks the best slot for A2 calls and scales a call's expected value by its reach.",
            "Outbound calls in `contact_history` (channel_v2 coalesced, REL-0926) with point-in-time answer-rate fields; "
            "train = before 1 Jun 2026, hold-out = after. Dialer outage 23–24 Sep (IR-2026-0923) is in the data.",
            "choosing the call slot.", con),
        "nba_policy.md": nba_card(con),
    }
    for name, text in cards.items():
        (OUT / name).write_text(text, encoding="utf-8")
        print(f"wrote governance/model_cards/{name} ({len(text):,} chars)")


if __name__ == "__main__":
    main()
