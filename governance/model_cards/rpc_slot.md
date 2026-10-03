# Model card — `rpc_slot` v1.0.0

LightGBM binary classifier · owner Aman Uniyal

## Purpose and approved use

Probability that an outbound call reaches the customer, by local time band (08-12 / 12-17 / 17-21). Picks the best slot for A2 calls and scales a call's expected value by its reach.

**Used for:** choosing the call slot. **Not approved:** any credit or pricing decision.

## Data

Outbound calls in `contact_history` (channel_v2 coalesced, REL-0926) with point-in-time answer-rate fields; train = before 1 Jun 2026, hold-out = after. Dialer outage 23–24 Sep (IR-2026-0923) is in the data.

## Performance

- Hold-out (from 1 Jun 2026): AUC **0.714** on 421,477 rows (trained on 403,759; base rate 0.477)
- Inputs: `answer_rate_prior_30d`, `rpc_count_prior_30d`, `attempt_number_case`, `dpd_at_contact`, `time_band`, `day_of_week` — no protected attributes or proxies.

## Governance

- **Owner / developer:** Aman Uniyal (Layers 3–4), Team Richie Rich. **Independent review:** team member outside Layers 3–4 before go-live (hackathon stand-in for model validation).
- **Risk tier (E-23):** medium — it ranks actions; every customer-affecting action is approved by a person (agent, hardship specialist or team lead per `hardship_programs.approver_level`), logged in `ops.decision_log`.
- **Protected attributes:** never inputs. `features/registry.py` refuses any feature reading a protected attribute, a proxy or a routing-only column (`config/protected_columns.yaml`); fairness tested in `governance/fairness_report.md`.
- **Change control:** any change to features, training window or thresholds bumps the version, re-runs `make features train evaluate` and regenerates this card; the previous artefact stays available for rollback.
- **Monitoring:** PSI per feature (`features.drift_psi`, > 0.25 = review), monthly hold-out AUC/Brier, override rate and hardship routing on the Trust page; re-train when AUC drops 0.03 below this card or calibration error exceeds 5 points in any decile.
