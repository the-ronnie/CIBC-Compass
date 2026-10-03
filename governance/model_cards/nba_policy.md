# Decision card — Compass next-best-action policy v1

Rules + models + value formula · owner Aman Uniyal · `decisioning/{rules,optimise,score}.py`

## What it decides

One action per open case per day (A0 wait · A1 digital reminder · A2 call in best slot · A3 payment plan · A4 hardship programme · A5 promise reminder · A6 dispute pause · A7 escalate), with channel, time slot, plain-English reasons, the runner-up and why it lost, the approver level and any routing. A person approves, modifies or overrides every action.

## Order of decision

1. Rules (no AI): dispute → A6; insolvency, deceased, legal → A0 + specialist; cease-communication, internal do-not-call, missing channel consent and the 3-in-7-days cap remove contact actions (POL-COLL-001). National DNCL is not a rule — it does not apply to collections (§5.3).
2. Hardship (POL-COLL-004 §4.2): hardship radar level possible/clear → A4 with the first eligible programme (current `hardship_programs` version) or A0 + hardship specialist. Contradictions between what the customer said and their income go to human review.
3. Escalation: 61+ days past due and < 15% self-cure → A7 (team-lead approval).
4. Value = measured uplift × reach (RPC in best slot) × overdue − unit cost − contact fatigue; best positive value wins, otherwise A0.
5. Capacity: calls allocated by value within each band's `channel_capacity`.

## Measured uplift of contact (randomised cells, cure within 30 days)

| self-cure segment | uplift | 95% CI | used (shrunk) |
|---|---|---|---|
| 0.00–0.18 | +0.0017 | -0.0166 to +0.0201 | 0.0027 |
| 0.18–0.35 | +0.0044 | -0.0248 to +0.0335 | 0.0027 |
| 0.35–0.64 | +0.0025 | -0.0246 to +0.0296 | 0.0027 |
| 0.64–0.81 | -0.0069 | -0.0360 to +0.0222 | 0.0027 |
| 0.81–1.00 | -0.0141 | -0.0390 to +0.0109 | 0.0027 |

## Today's mix (open cases)

| action | cases |
|---|---|
| A0 Wait / no contact (monitor for self-cure) | 37,312 |
| A1 Digital reminder with payment link | 20,477 |
| A2 Call in the best time slot | 1,153 |
| A3 Offer a payment plan | 1,148 |
| A4 Offer a hardship programme | 25,567 |
| A5 Promise-to-pay reminder | 149 |
| A6 Pause collections for dispute | 2,881 |
| A7 Escalate (senior agent / legal review) | 7,313 |

## Assumptions to validate live

- Contact fatigue cost ($0.25 + $0.50 per recent attempt) is a policy choice, not estimated.
- Plans (A3) and hardship programmes (A4) have no randomised estimate; A4 is driven by policy, not value.
- Recommended live test: champion–challenger on 20% of new cases, primary metric 30-day cure, guardrails complaints, cap breaches, promise-kept rate.

## Governance

- **Owner / developer:** Aman Uniyal (Layers 3–4), Team Richie Rich. **Independent review:** team member outside Layers 3–4 before go-live (hackathon stand-in for model validation).
- **Risk tier (E-23):** medium — it ranks actions; every customer-affecting action is approved by a person (agent, hardship specialist or team lead per `hardship_programs.approver_level`), logged in `ops.decision_log`.
- **Protected attributes:** never inputs. `features/registry.py` refuses any feature reading a protected attribute, a proxy or a routing-only column (`config/protected_columns.yaml`); fairness tested in `governance/fairness_report.md`.
- **Change control:** any change to features, training window or thresholds bumps the version, re-runs `make features train evaluate` and regenerates this card; the previous artefact stays available for rollback.
- **Monitoring:** PSI per feature (`features.drift_psi`, > 0.25 = review), monthly hold-out AUC/Brier, override rate and hardship routing on the Trust page; re-train when AUC drops 0.03 below this card or calibration error exceeds 5 points in any decile.
