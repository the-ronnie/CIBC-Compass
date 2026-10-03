# Model card — `compass_cure_30d` v1.1.0

Trained 2026-10-04T05:05:46 · LightGBM binary classifier + isotonic calibration · owner Aman Uniyal

## Purpose and approved use

Estimates the probability that a delinquent collections case returns to current within the next 30 days **without** a change of treatment (self-cure). Used by the next-best-action optimiser to (a) skip contact where it would not change the outcome, (b) flag cases for escalation (61+ days past due and < 15% chance), and (c) pick the uplift segment. Each recommendation shows its top 3 SHAP reasons in plain English.

**Approved uses:** ranking actions inside the collections NBA, always with human approval. **Not approved:** credit decisions, limits or pricing; marketing; any automated adverse action without review.

## Data

- Unit: a case at a decision date — ages 0, 7, 14, 30, 45, 60 days while still delinquent (`features.labels_decision`), so training matches how the nightly batch scores open cases of every age.
- Label `cure_30d`: cured within 30 days after the decision date. Label maturity: only decisions ≥ 30 days before the 28 Sep 2026 snapshot.
- Training: decisions before 1 Jun 2026 (388,431 rows, cure rate 0.559). Hold-out: Jun–Aug 2026 (314,877 rows, cure rate 0.228).
- Production model: refit on all 703,308 mature decisions, calibrated on decisions from 2026-08-06 (current hardship regime).

## Features (59 in 9 groups, one definition for training and scoring)

| group | type | features | logic version |
|---|---|---|---|
| case_entry | structured | 9 | v3 |
| promise_history | structured | 6 | v1 |
| contact_history | structured | 10 | v1 |
| income_signals | structured | 7 | v2 |
| delinquency_history | structured | 9 | v1 |
| payment_behaviour | structured | 5 | v2 |
| bureau | structured | 5 | v1 |
| call_signals | text | 5 | v1 |
| note_signals | text | 3 | v1 |

Point-in-time on recorded time; offline/online parity checked on every build. Largest drivers (gain): `card_cash_advance_6m`, `ptp_to_overdue_ratio_avg_12m`, `inbound_contacts_12m`, `bureau_delinquent_trades`, `revolving_utilisation_latest`, `days_since_last_rpc`.

## Performance (hold-out, `docs/model_evaluation.md`)

- AUC 0.881, Brier 0.120 on all hold-out decisions; by age: day 0 0.868, day 7 0.877, day 14 0.880, day 30 0.897, day 45 0.914, day 60 0.932
- vs incumbent `cure_30d` v2.3 on the same 68,299 cases: AUC **0.871 vs 0.712**, Brier **0.117 vs 0.225** (incumbent scored a median 15 days later).
- Policy value on the randomised cells: contacting 61% of cases gives a 30-day cure of 0.263 vs 0.266 contacting everyone (difference CI -0.018 to +0.013); $9,507/month contact cost saved.

## Fairness

See `governance/fairness_report.md`: four-fifths ratios on recommended actions by protected group, within like-for-like scopes; proxy correlations of every feature with protected attributes (the income feature that tracked age through pensions was removed in income_signals v2).

## Limitations

- Calibration shifts with the economy: the 2026 hardship wave halved the cure rate. The production model is re-calibrated on the most recent weeks; monitor decile calibration monthly.
- Self-cure is observational for the rule-based cells; the *effect of contact* comes only from the randomised cells (`decisioning/uplift.py`), where no segment shows a statistically significant uplift.
- Salary history covers ~17% of cases; income features are missing (not zero) for the rest.
- Synthetic data: relationships are those of the generator, not of a real portfolio.
- Who can act on a recommendation depends on staffing data: some cases have no assigned agent and some teams no team lead (details in `nba_policy.md`).

## Drift at card time

PSI training vs today's open book: watch 6, shifted 31, stable 22 (`features.drift_psi`). Most shift is expected — the open book is older and deeper in the hardship wave than the training mix.

## Governance

- **Owner / developer:** Aman Uniyal (Layers 3–4), Team Richie Rich. **Independent review:** team member outside Layers 3–4 before go-live (hackathon stand-in for model validation).
- **Risk tier (E-23):** medium — it ranks actions; every customer-affecting action is approved by a person (agent, hardship specialist or team lead per `hardship_programs.approver_level`), logged in `ops.decision_log`.
- **Protected attributes:** never inputs. `features/registry.py` refuses any feature reading a protected attribute, a proxy or a routing-only column (`config/protected_columns.yaml`); fairness tested in `governance/fairness_report.md`.
- **Change control:** any change to features, training window or thresholds bumps the version, re-runs `make features train evaluate` and regenerates this card; the previous artefact stays available for rollback.
- **Monitoring:** PSI per feature (`features.drift_psi`, > 0.25 = review), monthly hold-out AUC/Brier, override rate and hardship routing on the Trust page; re-train when AUC drops 0.03 below this card or calibration error exceeds 5 points in any decile.
