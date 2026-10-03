# Model card — `promise_break` v1.0.0

LightGBM binary classifier · owner Aman Uniyal

## Purpose and approved use

Probability that an open promise to pay is broken (or only partly kept). Tells the optimiser how much a promise is at risk.

**Used for:** flagging at-risk promises on the case page and the A5 reminder value. **Not approved:** any credit or pricing decision.

## Data

Resolved promises (`promises_to_pay`, kept / broken / partially kept) with creation-time fields only; train = created before 1 Jun 2026, hold-out = after. Note: scheduled reminders show no effect on breaks (46.9% vs 46.9%).

## Performance

- Hold-out (from 1 Jun 2026): AUC **0.946** on 68,850 rows (trained on 135,519; base rate 0.462)
- vs incumbent `ptp_break` v2.1 on the same 32,869 promises: AUC **0.954 vs 0.695**
- Inputs: `ptp_amount`, `ptp_to_overdue_ratio`, `dpd_at_creation`, `days_to_due_at_creation`, `prior_broken_ptp_count`, `ptp_sequence_in_case`, `overdue_at_creation`, `grace_days`, `self_serve`, `ptp_channel`, `payment_method_promised`, `ptp_type`, `product`, `reminder_scheduled_flag` — no protected attributes or proxies.

## Governance

- **Owner / developer:** Aman Uniyal (Layers 3–4), Team Richie Rich. **Independent review:** team member outside Layers 3–4 before go-live (hackathon stand-in for model validation).
- **Risk tier (E-23):** medium — it ranks actions; every customer-affecting action is approved by a person (agent, hardship specialist or team lead per `hardship_programs.approver_level`), logged in `ops.decision_log`.
- **Protected attributes:** never inputs. `features/registry.py` refuses any feature reading a protected attribute, a proxy or a routing-only column (`config/protected_columns.yaml`); fairness tested in `governance/fairness_report.md`.
- **Change control:** any change to features, training window or thresholds bumps the version, re-runs `make features train evaluate` and regenerates this card; the previous artefact stays available for rollback.
- **Monitoring:** PSI per feature (`features.drift_psi`, > 0.25 = review), monthly hold-out AUC/Brier, override rate and hardship routing on the Trust page; re-train when AUC drops 0.03 below this card or calibration error exceeds 5 points in any decile.
