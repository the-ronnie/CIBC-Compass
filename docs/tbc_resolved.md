# TBC list resolved (P0-03)

Source: `data/maple_data/maple_collections_release/` (README.md, schema/schema.json,
schema/load_duckdb.sql, labels/, files/docs/). Verified against file checksums in
`MANIFEST.csv`. Snapshot date confirmed as **2026-09-28**; set in `config/settings.yaml`.

## 1. Exact list of the 31 tables and customer key per source system

Confirmed 31 tables/views load cleanly via `schema/load_duckdb.sql`:
`customers, card_accounts, loan_accounts, deposit_accounts, collections_cases,
contact_history, promises_to_pay, agent_notes, call_transcripts, voice_samples,
external, loan_instalments, transactions, card_statements, account_monthly_snapshot,
bureau_history, salary_credit_history, model_scores, offers, metric_definitions,
benchmark_questions, reference_documents, hardship_programs, qa_checklist, agents,
case_assignment_history, agent_shifts, channel_capacity, ops_events, geo_reference,
code_lookups`.

Customer key per source system (from README "Customer keys"; no shared ID — this
**is** the Layer 1 identity-matching problem):

| System | Table.column | Key |
|---|---|---|
| CRM | `customers.crm_customer_id` | one per CRM record (a person can have two) |
| Cards | `card_accounts.src_customer_ref` | card-system customer number |
| Lending | `loan_accounts.src_customer_ref` | borrower number |
| Core banking | `deposit_accounts.src_customer_ref`, `external.bank_subject_ref`, `bureau_history.bank_subject_ref` | 10-digit CIF |
| Collections | `collections_cases.coll_customer_ref`, `contact_history/promises_to_pay/agent_notes.crm_customer_id` | CRM ID (copied at case open) |

## 2. `bank_subject_ref` ↔ deposit CIF — usable exact key?

**Yes, after zero-padding.** `external.bank_subject_ref`: 1,000,000 distinct values, always 10 digits.
`deposit_accounts.src_customer_ref`: 644,202 distinct values, but only 79.9% are 10 digits —
18.3% are 8 digits and 1.8% are 7 digits, i.e. the deposit system **dropped leading zeros**
(found in L1-02 profiling). Raw exact-match overlap: 495,420. After `lpad(src_customer_ref, 10, '0')`
on both sides: **580,000** distinct CIFs match (+84,580). Curate (L1-04) must zero-pad deposit CIFs
before Match pass 1 (L1-06); `joint_holder_ref` is already 10 digits.

## 3. `account_monthly_snapshot` → CRM map completeness

**Already direct — no separate account→CRM map needed.** The table carries
`crm_customer_id` as a column directly (alongside `account_id`), and it's **100% populated**:
12,569,692 / 12,569,692 rows have a non-null `crm_customer_id`. Simpler than assumed in the
original design.

## 4. `duplicate_of_crm_id` — labelled duplicate count

**5,950** `customers` rows have `duplicate_of_crm_id` populated. This is the match-label
set for evaluating Match pass 2/3 precision (target ≥ 0.98 per L1-12).

## 5. `test_cell` — randomised? which strategies?

`test_cell` lives on **`collections_cases`** (not `model_scores`). Four values:
`champion` (249,955), `challenger_A` (55,077), `challenger_B` (54,933),
`no_contact_holdout` (7,264).

**Not fully randomised.** `collections_cases.assignment_method` is `rule_based`
(220,656 cases) or `random` (146,573 cases) — only the `random`-assigned subset can be
treated as a true randomised experiment for uplift/IPW (L4-03); the `rule_based` subset
needs IPW/propensity correction, not naive comparison.

## 6. Base 30-day cure rate + monthly new-case volume

- **Base cure rate (all-time):** 267,229 / 367,229 cases cured = 72.8% cured eventually.
- **30-day cure rate (the metric we report):** 170,240 / 367,229 = **46.36%**
  (`cure_flag AND days_to_cure <= 30`).
- **Monthly new-case volume (most recent months):** Sep 2026: 36,230 · Aug 2026: 33,001 ·
  Jul 2026: 26,987 · Jun 2026: 21,088 · May 2026: 16,948 · Apr 2026: 13,479 (ramping up
  toward the snapshot date — use recent months, not an all-time average, for capacity planning).

## 7. Protected columns — exact names

`schema/schema.json` tags every column with a `sensitivity`: `Direct PII`,
`Quasi-identifier`, or `Protected attribute`. Exactly **12** columns are tagged
`Protected attribute` (matches our design's assumption of 12, across the organisers'
8 categories):

| Category | Column(s) |
|---|---|
| Gender | `customers.gender_code` |
| Marital status | `customers.marital_status` |
| Citizenship | `customers.citizenship_status` |
| Household | `customers.household_size`, `customers.dependants_count` |
| Newcomer | `customers.newcomer_program_flag`, `customers.newcomer_arrival_date` |
| Accessibility | `customers.accessibility_needs_flag`, `customers.accessibility_type` |
| Vulnerability | `customers.vulnerability_type` (note: `vulnerability_flag` itself is **not** tagged protected in the dictionary — only the type) |
| Accent | `voice_samples.customer_accent_region` |
| Child-benefit deposit | `deposit_accounts.ccb_deposit_flag` (proxy for dependent children) |

Already correctly captured in `config/protected_columns.yaml` (Divyansh) — cross-checked
against schema.json, matches exactly. 68 columns total are flagged across all three
sensitivity tiers (the rest are `Direct PII` / `Quasi-identifier` — mask for the app,
but not all 68 need to be blocked from model features, only the 12 protected + documented
proxies).

## 8. Counts: transcripts, notes, voice files; label file formats

- `call_transcripts`: 25,000 rows (+ one JSON file per transcript under `files/transcripts/YYYY/MM/`).
- `agent_notes`: 760,594 rows.
- `voice_samples`: 2,000 rows (WAV files under `files/voice/` — optional, shipped separately; **skipped**, stretch goal only).
- Label files (500 each): `labels/agent_notes_labels_public_500.csv` (29 cols: hardship level
  + evidence, PTP mention/amount/date, dispute, vulnerability, sentiment, next step, gold
  summary, labeller/confidence/IAA metadata) and
  `labels/call_transcripts_labels_public_500.csv` (60+ cols: same signals plus 10 QA checklist
  items with evidence timestamps/text, `qa_total_score`, `summary_gold_json`,
  `policy_sections_relevant`). Both have a `label_release_subset = "public_500"` column —
  the held-out rest aren't in this release.

## 9. Benchmark — questions, types, scoring, files

- **35 questions total**: 21 `dev` (gold answers given) + 14 `test` (hidden). More released
  19:00 IST Sun 4 Oct.
- Columns: `question_id, question_text, difficulty, metric_id, as_of_date, tolerance, split`.
  `difficulty`: easy (14) / medium (16) / hard (5). No separate "question type" column —
  20/35 questions have `metric_id IS NULL` (non-metric / document / refusal-shaped questions).
- Dev answers: `labels/benchmark_dev_answers.csv` (`question_id, gold_answer, gold_sql_reference,
  gold_sources, trap_notes` — some questions are deliberately a trap, e.g. a superseded
  policy version giving a different number than the current one).
- Submission template: `labels/benchmark_answers_template.csv`
  (`question_id, answer, sql_or_sources, refused`).
- Scoring: numeric answers checked against gold within `tolerance`; document answers checked
  for key facts + the cited document; refusals must set `refused=true` and match expectation;
  **run the system as-is, no hand edits** (hard rule #5).

## 10. `metric_definitions` — certified metrics

All **15** defined metrics have `certified_flag = True`: `roll_rate, cure_rate,
promise_kept_rate, broken_promise_rate, rpc_rate, ptp_rate, cost_per_contact,
cost_per_rpc, collected_amount, hardship_rate, delinquency_rate, write_off_rate,
average_dpd, contact_attempts_per_case, payroll_delay_share`.

No metric named "cost to collect" exists by that name — compose it from `cost_per_contact` /
`cost_per_rpc`, or use `collections_cases.cost_to_collect_est`, which is already a
precomputed column on every case.

## 11. `hardship_programs` — eligibility rules, `approver_level`

18 rows, 9 distinct programs (2 rows each, presumably by version/product variant):
`HP-CARD-RATE, HP-CARD-MIN, HP-CARD-SKIP, HP-CARD-FPP, HP-LOAN-RED3, HP-LOAN-SKIP,
HP-LOAN-EXT, HP-OD-REPAY, HP-DMP, HP-SETTLE`. Eligibility columns: `min_hardship_level`
(values: `none`, `possible`, `clear`), `max_dpd`, `min_months_on_book`, `max_uses_12m`,
`excludes_insolvency`, `excludes_broken_plan_90d`, `requires_income_evidence`.

`approver_level` values: `agent` (11 rows), `hardship_specialist` (5 rows),
`team_lead` (2 rows) — three approver tiers, not a flat yes/no.

## 12. Data contract example `DC-COLL-001`

It's a contract for **`contact_history`**, not the full C360 (our design assumed a C360
example — it's narrower, but the *shape* to copy for `governance/data_contract_c360.yaml`
is clear): `files/docs/data_contracts/DC-COLL-001_v1.0_EN.md` — owner, refresh cadence,
a short list of quality rules (uniqueness, not-null, referential integrity, allowed code
values), and an explicit allowed-uses / not-allowed-uses section. Keep GOV-01 to this same
shape: short, rule-by-rule, explicit on permitted uses.

## 13. Transactions table / income source

**Both exist.** `transactions` (12.4M rows, Parquet by year) is a real table — not
synthesized from deposits. `salary_credit_history` (6M rows, Parquet by year) is a
separate, purpose-built table for income features — use it directly for income/payroll
features rather than inferring income from raw `transactions`.

## 14. LLM provider, keys, budget cap

**Resolved and wired:** `LLM_PROVIDER=gemini` in `.env` (gitignored), budget cap
`LLM_BUDGET_CAP_USD=20.00`. Defaults from `llm/gateway.py` apply since `LLM_MODEL*` is
left unset: `gemini-flash-latest` for both the `frontier` and `light` tiers.
