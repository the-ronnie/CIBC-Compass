# Layer 1 — Data Product Factory

Owner: Rohan Agarwal. Turns 31 messy tables from five systems with no shared customer ID into curated,
typed, quality-checked tables and one `golden_id` per person, with every decision auditable.
Companion documents: [`governance/dq_report.md`](../governance/dq_report.md) (what was wrong in the data and
how it was handled), [`governance/data_contract_c360.yaml`](../governance/data_contract_c360.yaml) (the golden
record's contract), [`docs/tbc_resolved.md`](tbc_resolved.md) (facts confirmed in the data before building).

## Run it

```bash
make ingest      # ~4 min   31 tables -> raw.*  (+ raw.call_transcript_turns)
make profile     # ~2 min   ops.profile, ops.profile_tables
make curate      # ~5 min   curated.* , curated._quarantine
make match       # ~2 min   identity passes 1-3 -> gold.identity_links, gold.identity_relationships
make dq          # ~6 s     41 checks -> ops.dq_results
make gold        # ~50 s    gold.c360_customer through the contract gate (after make features)
make gate-demo   # ~1 min   break a build on purpose and watch the gate block it
make dq-report   # ~2 s     governance/dq_report.md
```

Each laptop builds its own `data/compass.duckdb` (gitignored). Steps cap DuckDB at 4 GB and spill to
`data/duckdb_tmp`; the default (80% of RAM) got `make curate` OOM-killed on a 15 GB laptop.

## What each stage produces

| Stage | Code | Output | Notes |
|---|---|---|---|
| L1-01 ingest | `pipelines/ingest/run.py` | `raw.<table>` ×31, `raw.call_transcript_turns` | Row counts match the release README exactly for all 31 tables |
| L1-02 profile | `pipelines/dq/profile.py` | `ops.profile` (1,431 columns), `ops.profile_tables` | Value *shapes* (`9999-99-99`, `A9A 9A9`) surfaced most data issues |
| L1-03 field mapping | `pipelines/curate/field_mapping.py`, `transforms.py` | `config/field_mapping.yaml` (approved) | LLM-drafted, verified on the full data, human-approved |
| L1-04 curate | `pipelines/curate/run.py` | `curated.<table>`, `curated._quarantine`, `ops.curate_log` | Same table and column names as raw, so Layers 3-4 switch with no code change |
| L1-05 DQ checks | `pipelines/dq/checks.py`, `report.py` | `ops.dq_results`, `governance/dq_report.md` | 41 checks, each with records affected and handling |
| L1-06 identity pass 1 | `pipelines/identity/exact.py` | `gold.identity_edges_pass1` | Exact keys, each link checked against identity |
| L1-07 identity pass 2 | `pipelines/identity/probabilistic.py`, `records.py` | `gold.identity_candidates_pass2` | Splink over 2.9M identity records |
| L1-08 identity pass 3 | `pipelines/identity/cluster.py`, `run.py` | `gold.identity_links` v1, `gold.crm_golden_id` (view), `gold.identity_relationships` | Pair-wise validated clusters |
| L1-09 review queue | `pipelines/identity/review.py` | `gold.identity_review_queue`, `ops.identity_review_decisions` | Human decisions survive rebuilds |
| L1-10 golden record | `pipelines/gold/run.py` | `gold.c360_customer`, `gold.collections_cases`, `gold.promises_to_pay` | Built to the contract into staging |
| L1-11 contract gate | `pipelines/gold/gate.py` | `ops.contract_runs`, `gold._c360_customer_previous` | Publishes only if Q1-Q9 pass; `make gate-demo` |

Join any fact to the golden customer with `gold.crm_golden_id(crm_customer_id, golden_id)`; other systems'
keys are in `gold.identity_links(source_system, source_key, golden_id, match_method, match_probability, evidence)`.

## Decisions and the evidence behind them

**Ingest keeps data as delivered.** CSVs are read as all-VARCHAR with `sample_size=-1`, so nothing fails to
parse at the door (typing is curate's job); Parquet uses `union_by_name`. Lineage columns are prefixed
`ingest_` because 14 source tables already ship their own `batch_id` / `record_hash`; unprefixed, DuckDB
silently renamed ours to `batch_id_1` on those tables only. Ingest now fails loudly on any such collision.
Transcript turns carry the call-level IDs (case, customer, timestamps) because Layer 3 reads them.

**The field mapping is LLM-drafted from metadata only.** The model sees column names, data-dictionary
descriptions, null % and value shapes encoded as `D`/`L`/`l` (so shapes like `999-999-9999` don't trip the
gateway's PII masking) — never values. Every proposed line is then executed on the full data and compared
with the same customer's CRM record through the account→CRM bridge. The LLM got 42 of 46 lines right; the
four corrected lines (card names incl. `FAMILY/GIVEN`, masked card phones, CIF zero-padding, day-first card
DOBs) carry a `review_note` with the evidence. The commit flipping `status: approved` is the approval.

**Curate repairs what it can prove, flags what it cannot, drops only what must go.**
- Types come from the data dictionary; `month_end_date` (declared text, delivered in three formats with
  day/month order mixed) is the one override — every slash date has exactly one valid reading because
  month-end days are > 12. Zero cast failures across all tables.
- Dropped to quarantine (full raw row kept): exact duplicate rows, superseded CRM versions, the 2,115
  CDC-deleted CRM records. Rows dropped always equal rows quarantined (enforced).
- Nulled and flagged, row kept: 26,864 contact case IDs ending in `X` that match no case (stripping the `X`
  never gives the same customer's case). Dropping the contacts would undercount the 7-day contact cap.
- Repaired and flagged: REL-0926 renamed `contact_history.channel` to `channel_v2` on 26 Sep, so the 19,463
  newest contacts (16,965 calls) had no channel; `channel` is restored from `channel_v2`.
- Flagged only: facts on customers missing from the CRM extract (10,365 cases, 2,662 open) or deleted in it.

**Identity keys alone are not trusted.** The bank's own account→CRM map (`account_monthly_snapshot`,
`salary_credit_history`) points ~2.5% of accounts at a different person — e.g. card holder `MCDANIEL V 1993`
mapped to CRM `MARKS V 1980`. Every link therefore has to agree on identity:
- **Pass 1 (exact):** collections→CRM (same ID), account→CRM bridge, loan PAD→deposit CIF, shared CRM
  national-ID hash. Accepted only with the same DOB and given name (surname may differ — surname changes),
  or the same full name with a DOB one character off / day-month swapped; full given names must match when
  both sides have one (keeps twins and same-initial relatives apart). On random wrong pairs the rule accepts
  0.0002–0.0004%.
- **Pass 2 (Splink):** one Fellegi-Sunter model over 2.9M identity records (CRM, card customers, borrowers,
  CIFs incl. bureau-only). Households break the model's independence assumption — same surname, postal code
  and landline — so ungated it auto-linked spouses and twins (CRM precision 78%). Auto-links now also need a
  compatible given name (exact, nickname, close spelling, or initial when one side only has initials) and DOB;
  different given names become `related`, never merged. Nickname groups (`config/given_name_groups.csv`) are
  common knowledge, written by hand, not mined from the held-out labels.
- **Pass 3 (clustering):** components of all accepted links; every pair of records in a customer must be
  compatible (DOB equal / swapped / 1-char / ≤ 3 days apart; given name equal / nickname / first token
  `MARY ~ MARY GRACE` / Jaro-Winkler ≥ 0.92). 191 failing components were rebuilt by a union-find that adds the
  strongest links first and merges only when every cross pair is compatible, under a 12-record cap.
- **Linked, not merged** (`gold.identity_relationships`): joint account holders, co-borrowers, probable
  household members, and pairs kept apart by validation (e.g. mother and daughter with the same name).

**People decide the uncertain pairs (L1-09).** `gold.identity_review_queue` holds Splink's review band
(0.80-0.95 or high score with a DOB that is only close) and the links validation kept apart, with values side
by side in columns the app masks by role and per-field evidence without values. Decisions go to
`ops.identity_review_decisions`, which is never dropped; every `make match` re-applies them — an accepted pair
is a forced `manual` link (a person's judgement overrides the automatic rules), a rejected pair can never be
merged by a model. Verified end to end on the real build: accept merged, reject split, removing the
decisions restored the original customers.

**The golden record follows the contract and the bank's own policy.** `gold.c360_customer` takes person
fields from the survivor CRM record (latest effective version) with fallbacks to the bureau, lending and card
systems; contact restrictions and legal holds are the most restrictive across every merged CRM record;
products, balances and income come from the account systems through their own customer keys (not the
account→CRM map). Contact flags follow POL-COLL-001: `do_not_contact` is a written cease-communication
(letters continue, §5.4) and `do_not_call` adds internal do-not-call; the National DNCL is excluded because it
covers telemarketing only (§5.3) — including it, as a first build did, would have blocked 29% of customers.
Every computed column is cast to the contract type and the build stops if the table drifts from the contract.

**Nothing reaches consumers without passing the contract (L1-11).** Every build lands in staging; the gate
runs Q1-Q9 straight from `governance/data_contract_c360.yaml` (one source of truth) and publishes only if no
critical rule fails — otherwise the previous `gold.c360_customer` stays live and the run is logged to
`ops.contract_runs`. A rule that cannot run counts as failed, never as passed. Schema drift alone is held for a
named person to approve, with an LLM-written explanation built from column names and types only (a template
if the LLM is unavailable); approval is refused if anything else is also wrong. Verified with four deliberately
broken builds (duplicate IDs, a protected attribute column, a renamed column, a missing safety flag): all blocked,
live table untouched.

**Evaluation uses truth the matcher never sees:** CRM `national_id_hash` (two records with the same hash
are the same person) and the organisers' `duplicate_of_crm_id` labels are excluded from the Splink model.

## Results (current build)

| Measure | Value |
|---|---|
| Merged CRM records that are the same person (national-ID hash) | **99.5%** |
| Organisers' labelled duplicate pairs merged | **99.46%** (exact pass alone: 94.4%) |
| Customers containing an incompatible pair | **0** |
| Duplicate CRM records merged | ~19,940 (≈ 1,020,000 records − 1,000,000 people) |
| Card customers / borrowers / CIFs linked to a person | 99.93% / 99.93% / 98.26% |
| Open collections cases linked beyond CRM | 97.0% |
| Largest customer | 9 records |
| Relationships kept, not merged | 140,521 joint holders · 69,651 co-borrowers · 24,070 household · 411 kept apart |
| Splink auto-link precision (pair level) | 99.91% |

## Open items

- **L1-12** identity match report (include the Splink parameter snapshot from `artifacts/identity/splink_model.json`);
  **L1-13** demo persona (with Aman).
- CRM IDs that facts reference but the CRM extract lacks (mostly from the snapshot) get their own golden IDs
  so every fact joins; they carry no identity data.
- DFI-0812 (bureau shifted column) left no visible trace in the delivered data — recorded as investigated.
- LLM quota: the shared free-tier Gemini key allows 20 requests/day on `gemini-flash-latest`; the field
  mapping was drafted on `gemini-flash-lite-latest`. Heavier LLM use needs billing enabled.
