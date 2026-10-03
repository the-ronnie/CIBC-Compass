# Compass Collections 360 — Build Phase Project Plan

**Team Richie Rich** · Rohan Agarwal · Deepraj Choudhary · Aman Uniyal · Divyansh Pipersaniya
**Use case:** hardship-aware next best action (NBA) for collections agents
**Hard deadline:** **Sun 4 Oct 2026, 21:00 IST** (commits after 21:00 are ignored)
**Plan baseline:** Sat 3 Oct 2026, 18:15 IST → **~27 hours left**
**Progress tracking:** [`CHECKLIST.md`](CHECKLIST.md) — every step below has an ID that appears there, **with its due time and what it waits for**.

> Read this file once top to bottom (15 min). After that, live in `CHECKLIST.md`.
> **Before you work on anything, follow "Before you start" at the top of `CHECKLIST.md`** (pull, verify, claim).
> All times are **IST**. Due times and dependencies are kept **only** in `CHECKLIST.md` so they can't drift apart.
> This plan **replaces** the timings, stack and folder names in *Compass — Product & Execution Plan* (that doc assumed 7–10 build days, React/FastAPI, Feast and dbt). Its ideas — golden thread, hardship radar, contradiction detector, refusal table, demo moments — still apply.

---

## 0. Contents

1. What we are building, in three lines
2. How we are scored, and what earns each point
3. What we must submit (and where it lives in the repo)
4. Changes from our system design (and why) — copy into the README
5. Team ownership
6. Repo layout
7. Integration contract between layers (the names everyone codes against)
8. Timeline, checkpoints and sleep shifts
9. Step-by-step plan (Phase 0, Layers 1–4, App, Governance, Benchmark, Story)
10. Cut order and never-cut list
11. Risks and mitigations
12. Working agreements (git, checklist, comms)
13. Things to verify in the data (the "TBC" list from our design)

---

## 1. What we are building, in three lines

- **Problem:** a Maple Bank customer's story is spread over 31 tables and 5 ID systems, so agents miss hardship and pick the wrong action.
- **Use case:** one explained next best action per open collections case (A0–A7), inside consent, contact caps and capacity, with hardship detected and routed.
- **Users:** collections agents and team leads act on it; analysts ask questions in plain English; auditors and model risk review it.

**The one golden thread the demo must show, live, on real data:**
messy source rows → one `golden_id` with match confidence → plain-English question answered with SQL shown → features (structured + text) → NBA with plain-English reasons and hardship flag → agent approves / modifies / overrides → logged.

---

## 2. How we are scored

### Build-phase rubric (this is what decides the top 10)

| Criterion | Weight | What earns the points for us | Main evidence |
|---|---|---|---|
| Technical quality and working demo | **30%** | All 4 layers working end to end; Layer 4 in depth; **benchmark CSV is auto-scored** and counts here; judges ask **unseen questions live** | Running app, `benchmark/answers/*.csv`, tests, contract gate |
| Business understanding | 20% | 30-day cure rate as the metric, buckets, PTPs, hardship, contact rules, cost to collect; offline evaluation vs incumbent `model_scores`; value formula with real numbers | Deck slides 2, 7, 8; Trust page |
| Presentation and storytelling | 20% | Persona-led story on a **real customer from the dataset**; tight 5-min video; 10-slide deck | Video, deck |
| Innovative ideas | 15% | Hardship radar with evidence; **contradiction detector** (text vs structured signals disagree → human); bitemporal features; guardrails before models; explanation fact-checker | Demo moments, deck slide 9 |
| Team work | 15% | Every member commits from their own GitHub account throughout; PRs per layer; visible checklist progress | Git history, this plan/checklist |

### Hard rules (breaking any of these costs us across criteria)

1. Every decision shown to an agent comes with a **plain-English reason**.
2. A **human can review** anything that affects a customer.
3. **No protected attributes** in decisions (gender, marital status, citizenship, household, newcomer, accessibility, vulnerability, accent — plus proxies).
4. **Flag financial hardship.**
5. Benchmark answers are produced **by running the system as-is** — no hand edits.

### Build-phase "must show" per layer (from the organisers)

| Layer | Must show | Our step IDs |
|---|---|---|
| 1. Data Product Factory | Raw → curated → golden C360 pipeline **code**; customer ID matching across the **five** source systems **with a match confidence**; DQ checks | L1-03 … L1-13 |
| 2. Insight and NLP | Plain-English questions answered over the C360; **SQL or source shown with every answer**; **out-of-scope refused** | L2-01 … L2-14 |
| 3. Feature Store | Features from structured data **and** from text or voice; **one definition** for training and live scoring | L3-01 … L3-10 |
| 4. Models and Decisioning | Working model/agent; **plain-English explanation of each decision**; a **human review/override** point | L4-01 … L4-11 |

---

## 3. What we must submit (by 21:00 IST, 4 Oct)

Everything except the video and deck goes in the repo.

| # | Deliverable | Repo path | Owner | Ready by |
|---|---|---|---|---|
| 1 | Code repo (private, organisers as collaborators), README: how to run, what changed from design, which AI tools we used and for what | `/` and `README.md` | Rohan (README), all (code) | README draft 14:00, final 18:30 |
| 2 | Architecture diagram, final | `docs/architecture.png` + `.pdf` | Divyansh | 14:00 |
| 3 | Data contract (YAML) for golden C360, based on example `DC-COLL-001` | `governance/data_contract_c360.yaml` | Rohan | 12:00 |
| 4 | Data quality report: issues, records affected, how handled | `governance/dq_report.md` (generated + narrative) | Rohan | 13:00 |
| 5 | Benchmark answers CSV (`question_id, answer, sql_or_sources, refused`) incl. the **extra questions released 19:00, 4 Oct** | `benchmark/answers/` | Deepraj | 20:15 |
| 6 | Demo video ≤ 5 min, unlisted YouTube / Drive link | link in `README.md` | Divyansh (edit), all (record) | 17:30 |
| 7 | Pitch deck ≤ 10 slides, PDF | `docs/deck.pdf` (also uploaded to form) | Divyansh + Rohan | 18:00 |

---

## 4. Changes from our system design (and why)

The rules allow changes as long as the README says what changed and why. These are the changes I recommend; the team should confirm them in Phase 0 (P0-08). **Copy the final version of this table into `README.md`.**

| # | Design said | Build does | Why |
|---|---|---|---|
| C1 | 36-hour plan from 09:00, 3 Oct | Re-baselined to start 17:30, 3 Oct (~27.5 h), with sleep shifts | We start later than planned; a plan without sleep is not realistic |
| C2 | Submit by 20:00 with 1 h buffer, freeze 15:00 | Freeze 15:00 still, but **19:00–20:30 is reserved** for running the extra benchmark questions; final commit 20:30, form by 20:50 | Extra questions are released at 19:00 and must be answered by running the system |
| C3 | On-premise open-weights SLM for PII masking and customer search | Rule-based PII masking (regex + Microsoft Presidio) before any LLM call; hosted lightweight LLM for customer search; SLM kept as the documented production path | Organisers allow sending the synthetic data to any API; standing up a local SLM costs hours on laptops for no score gain |
| C4 | Feast registry + Redis online store | In-repo feature registry (`features/registry.yaml`) + one SQL file per feature group, materialised to a DuckDB offline table (point-in-time) and a DuckDB "online" latest-value table; parity test | Rubric asks for *one definition for training and scoring*, not Feast; removes two infra dependencies. (Use Feast local mode only if Aman already knows it.) |
| C5 | dbt models for standardisation | Plain DuckDB SQL files run in order by a Python runner (`make gold`); lineage written as data | Less setup; dbt-duckdb is fine *only* if Rohan has used it before |
| C6 | LLM labels a 20K note sample, distilled classifier on 1.5M notes | LLM labels ~3–5K notes; TF-IDF + logistic regression (or small embedding model) scores all notes; evaluated on the **500 public note labels** | Time and API cost; the release ships 500 labels for notes and 500 for transcripts — use them as the test set |
| C7 | Voice features (talk/silence, interruptions) | Cut by default; stretch goal only | Optional data, first item on our own cut list |
| C8 | Data contract in ODCS v3 tested with Data Contract CLI | Follow the organisers' `DC-COLL-001` structure (still YAML); quality rules executed by our own contract gate in Python | Judges will compare against their own template |
| C9 | Separate API + app | One Streamlit app (pages: Ask, Customer 360, Case queue, Review queues, Trust) calling Python modules directly; FastAPI only if time | Fastest path to a demo judges can drive live |
| C10 | "Each model must beat the incumbent" | Compare against incumbent `model_scores` on mature hold-out months and **report honestly**, whichever way it goes | Avoid an unprovable claim; judges flag over-claims |
| C11 | (not in design) | **Contradiction detector**: when text-derived hardship and structured income signals disagree, flag the case for human review and show both | Cheap, visible innovation; was in our brief analysis |
| C12 | (not in design) | **Label maturity rule**: only cases opened ≥ 30 days before the 28 Sep 2026 snapshot get a 30-day cure label; hold-out = last 3 *mature* months | Otherwise recent cases look "not cured" and the model learns a leak |

---

## 5. Team ownership

| Person | Owns | Also responsible for |
|---|---|---|
| **Rohan Agarwal** | Layer 1 — ingest, curate, ID matching, golden C360, contract gate | Data contract YAML, DQ report, README, overall integration and timekeeping |
| **Deepraj Choudhary** | Layer 2 — semantic layer, router/planner/compiler, SQL guard, RAG, refusals | **Benchmark runner and final CSV**, Ask page logic |
| **Aman Uniyal** | Layers 3 + 4 — labels, feature registry, structured and text features, models, NBA, explanations | Model card, fairness test, offline evaluation |
| **Divyansh Pipersaniya** | App + governance — Streamlit app, roles and masking, LLM gateway, decision/audit logs, Trust page | Architecture diagram, deck, video editing |

Layer 3–4 is the deepest scope, so two items move off Aman's plate:

- **L3-06 note features → Divyansh** (Aman reviews). It is self-contained and fits Divyansh's overnight window, while Aman is asleep or training models.
- **L3-07 hardship radar + contradiction detector → Rohan + Aman.** It is mostly income-signal SQL and write-back into the C360, which Rohan already owns; Rohan builds it first thing on Sun morning, before the golden C360 build (L1-10), which then writes it back.

---

## 6. Repo layout

```
CIBC-Compass/
├── README.md                  # how to run · what changed · AI tools used · video link
├── PROJECT_PLAN.md            # this file
├── CHECKLIST.md               # live progress
├── Makefile                   # make setup|ingest|curate|match|gold|features|train|score|app|benchmark|test|all
├── requirements.txt
├── .env.example               # MAPLE_DATA_DIR, DUCKDB_PATH, LLM keys, model names, budget cap
├── config/
│   ├── settings.yaml          # snapshot date, thresholds (match 0.95/0.80), holdout months
│   ├── roles.yaml             # 5 roles → allowed tables/columns, masking
│   ├── protected_columns.yaml # blocklist + proxy list (registry and SQL guard read this)
│   └── field_mapping.yaml     # LLM-drafted, human-approved raw→standard mapping
├── llm/
│   ├── gateway.py             # every LLM call goes through here; logs to ops.llm_calls
│   └── prompts/               # versioned prompts: <name>_v<N>.md
├── pipelines/                 # Layer 1
│   ├── ingest/  curate/  identity/  gold/  dq/
├── insight/                   # Layer 2
│   ├── precheck.py router.py planner.py compiler.py guard.py answer.py
│   ├── semantic/metrics.yaml  query_bank/*.sql  retrieval/  drivers.py
├── features/                  # Layer 3
│   ├── registry.yaml  sql/*.sql  text/  materialise.py  parity_test.py  drift.py
├── decisioning/               # Layer 4
│   ├── rules.py  labels.py  train.py  score.py  optimise.py  explain.py  evaluate.py  fairness.py
├── app/                       # Streamlit: Home, Ask, Customer360, Cases, Reviews, Trust
├── governance/
│   ├── data_contract_c360.yaml  dq_report.md  identity_match_report.md  model_cards/
├── benchmark/
│   ├── run_benchmark.py  score_dev.py  answers/
├── docs/
│   ├── architecture.png/.pdf  deck.pdf  demo_script.md  ai_tools_log.md  tbc_resolved.md
├── tests/
└── data/                      # GITIGNORED — dataset + compass.duckdb live here
```

**Never commit** anything under `data/`, any `.duckdb` file, or `.env`. The `.gitignore` in the repo already blocks these.

---

## 7. Integration contract between layers

Agree on these names in Phase 0 (P0-07) so four people can build in parallel. Everything lives in one DuckDB file, `data/compass.duckdb`, in these schemas.

| Schema.table | Grain / key | Written by | Read by |
|---|---|---|---|
| `raw.<source_table>` | as delivered + `batch_id, record_hash, source_file, load_ts` | L1 ingest | L1 curate |
| `curated.<table>` | cleaned, typed, deduped | L1 curate | L1, L2, L3 |
| `curated._quarantine` | rejected row + `reason` | L1 curate | DQ report |
| `ops.dq_results` | `run_ts, check_id, category, severity, table_name, rule, records_affected, records_checked, pct_affected, action, detail` (`table_name`, not `table`: reserved word in SQL) | L1 dq | DQ report, Trust page |
| `gold.identity_links` | `source_system, source_key → golden_id, match_method (exact/probabilistic/manual), match_probability, evidence` | L1 identity | everyone |
| `gold.identity_review_queue` | candidate pair 0.80–0.95 | L1 identity | App Reviews page |
| `gold.c360_customer` | one row per `golden_id` (schema = our data contract) | L1 gold | L2, L3, L4, App |
| `gold.collections_cases`, `gold.promises_to_pay` | source grain + `golden_id` | L1 gold | L2, L3, L4 |
| `features.offline_<entity>` | `<entity_key>, as_of_date, feature cols` | L3 materialise | L4 train |
| `features.online_<entity>` | latest value per key | L3 materialise | L4 score, App |
| `features.text_signals` | `source_id (note/transcript), golden_id, signal, value, evidence_ref, prompt_version, recorded_at` | L3 text | L3, App |
| `gold.compass_model_scores` | `case_id/ptp_id, golden_id, model_name, score_date, score, top_reason_1..3_text` | L4 score | L2 (queryable!), App |
| `gold.nba_recommendations` | one row per open case per run: action, channel, slot, value, reasons, guardrails fired, hardship level, evidence ids, runner-up, model version | L4 score | App, L2 |
| `ops.decision_log` | `recommendation_id, user, role, approve/modify/override, final_action, reason, ts` | App | Trust page, evaluation |
| `ops.audit_log` | every L2 question: user, role, question, plan, SQL, refused, reason | L2 | Trust page |
| `ops.llm_calls` | purpose, model, prompt_version, tokens, latency, cost | LLM gateway | Trust page |

**Unblocking rule:** cases, contacts, promises, notes, transcripts and scores are already keyed by `crm_customer_id`. Layers 2–4 start on that key immediately. Rohan publishes `gold.identity_links` v0 (exact keys only) by ~22:00 Sat; from then on everyone joins via `golden_id`. Switching is one join, not a rewrite.

**Pipeline order** (one `make all`): `ingest → curate → dq → match → gold_core → features → gold_enrich (hardship fields into C360) → train → score → benchmark`.

---

## 8. Timeline, checkpoints and sleep shifts

| When (IST) | Phase | Goal |
|---|---|---|
| **Sat 18:15 – 19:15** | **Phase 0 — Setup and verify** | Data downloaded on every laptop, README + dictionary read, TBCs resolved, repo skeleton, integration names agreed, LLM keys working |
| **Sat 19:15 – 01:00** | **Phase 1 — Walking skeleton** | Thin version of every layer, wired together on one customer |
| **Sun 01:00** | ✅ **Checkpoint A** | One customer flows end to end: golden_id v0 → Ask answers a metric with SQL → features v0 → baseline NBA with reasons → Approve writes to decision_log |
| **Sun 01:00 – 10:30** | **Phase 2 — Depth** (sleep shifts) | Splink matching, full L2 pipeline + RAG + refusals + benchmark run 1, text features, real models + SHAP explanations, approve/override, hardship routing |
| **Sun 10:30** | ✅ **Checkpoint B** | Full NBA queue with reasons and approval; golden C360 v1 published through the contract gate; benchmark run 2 scored on dev answers |
| **Sun 10:30 – 15:00** | **Phase 3 — Evaluate and harden** | Match eval, model eval vs incumbent, fairness, DQ report, contract YAML, Trust page, architecture diagram, README draft, benchmark run 3, deck draft |
| **Sun 15:00** | 🧊 **Feature freeze** | Only bug fixes after this |
| **Sun 15:00 – 19:00** | **Phase 4 — Story** | Fresh-clone test, demo script, record video (16:00–17:30), deck final (18:00), README final (18:30) |
| **Sun 19:00 – 20:30** | **Phase 5 — Extra questions** | Download extra questions at 19:00 → run `make benchmark` unmodified → validate CSV → commit by 20:15 |
| **Sun 20:30 – 20:50** | **Submit** | Final commit + tag `v1.0-submission`, form submitted with repo, video link, deck PDF |
| **Sun 21:00** | ⛔ Deadline | Nothing after this counts |

**Stand-ups (5 minutes, on call):** Sat 19:00, Sat 22:00, Sun 01:00 (Checkpoint A), Sun 10:30 (Checkpoint B), Sun 13:00, Sun 15:00 (freeze), Sun 19:00.

**Sleep shifts** (kick off long jobs — Splink training, LLM labelling, model training — *before* you sleep):

| Shift | Who | Sleep | Long jobs left running |
|---|---|---|---|
| A | Rohan | Sun 01:30 – 05:30 | Splink EM training (L1-07) |
| A | Aman | Sun 01:30 – 05:00 | Transcript LLM extraction (L3-05), first model training run |
| B | Deepraj, Divyansh | Sun 05:30 – 09:30 | — (benchmark run 1 and notes classifier finished before sleeping) |

Between 05:30 and 09:30 only Rohan and Aman are awake; nothing in that window may need Deepraj or Divyansh. The full per-person lane view is in `CHECKLIST.md` → "Who works on what, when".

---

## 9. Step-by-step plan

Each step: **ID · owner** — what to do — *done when*. The same IDs are in `CHECKLIST.md`, which holds each step's **due time** and **what it waits for**.

### Phase 0 — Setup and verify (Sat 17:30 – 19:00, everyone)

- **P0-01 · All** — Download and unzip the dataset into `data/maple_data/` on every laptop (~10 GB; skip voice zip for now):
  ```bash
  pip install -U huggingface_hub
  hf download nuxsh/maple-collections-hackathon --repo-type dataset --local-dir data/maple_data
  cd data/maple_data && unzip maple_collections_release.zip
  ```
  *Done when* `data/maple_data/maple_collections_release/README.md` opens on each machine.
- **P0-02 · All** — Everyone reads `maple_collections_release/README.md` (file conventions, loading code, customer key per source system, **Benchmark questions** section). *Done when* each person can name the key column for their layer's tables.
- **P0-03 · Rohan** — Resolve the TBC list (section 13) into `docs/tbc_resolved.md`. *Done when* every TBC has an answer or "not in data".
- **P0-04 · Divyansh** — Repo skeleton: folders from section 6, `requirements.txt` (duckdb, polars, pyarrow, splink, sqlglot, lightgbm, shap, scikit-learn, presidio-analyzer/anonymizer, streamlit, pyyaml, python-dotenv, LLM SDK), `Makefile` stubs, `.env.example`, `config/settings.yaml`, and **`make check`** — the fast verification everyone runs after every pull (pytest unit tests + SQL-guard tests + contract checks on whatever tables exist; must finish in under 5 minutes and skip stages whose tables aren't built yet). *Done when* `make setup && make check` is green on a fresh clone.
- **P0-05 · Divyansh** — `llm/gateway.py`: one function `call(purpose, prompt_name, version, inputs, model_tier)` → masks PII, calls the model, logs to `ops.llm_calls`, enforces a budget cap. *Done when* a test call logs a row.
- **P0-06 · Divyansh** — `config/protected_columns.yaml` from the data dictionary: every protected column (gender, marital status, citizenship, household/dependants, newcomer, accessibility, vulnerability, accent, child-benefit deposits) + proxies (age/DOB, salutation, names, postcode, FSA, geography, FSA income index, employer). *Done when* reviewed by Aman.
- **P0-07 · All** — Agree the integration names in section 7 (5-minute call). *Done when* nobody objects.
- **P0-08 · All** — Confirm or reject the design changes C1–C12. *Done when* table in section 4 is final.
- **P0-09 · All** — Start `docs/ai_tools_log.md`: one line each time an AI tool is used (tool, for what, by whom). README needs this. *Done when* file exists with first entries.
- **P0-10 · Rohan** — Confirm repo is **private**; note who to add as collaborator once organisers clarify. *Done when* settings checked.

### Layer 1 — Data Product Factory (owner: Rohan)

- **L1-01 · Rohan** — **Ingest** all 31 tables into `raw` schema with DuckDB: CSVs read as all-VARCHAR (no parse failures), yearly Parquet read with `union_by_name=true` (absorbs schema drift), transcript JSON flattened to one row per turn, WAV metadata only. Add `batch_id, record_hash, source_file, load_ts`. *Done when* row counts per table are logged and match file counts.
- **L1-02 · Rohan** — **Profile** each table: rows, null %, distinct, exact-duplicate count, date-format variants, ID format variants → `ops.profile` + JSON. This is the raw material for the DQ report.
- **L1-03 · Rohan** — **AI field mapping:** LLM (frontier tier, via gateway) drafts `raw → standard field` mapping for name, DOB, phone, address/postal, email, IDs across the 5 systems → `config/field_mapping.yaml`. Rohan reviews every line; the commit is the approval record. *Done when* mapping committed with "approved-by" header.
- **L1-04 · Rohan** — **Curate** (SQL): parse mixed date formats (coalesce of `try_strptime` patterns; impossible dates → quarantine), phones → E.164, postal → `A1A 1A1` + FSA, names → trimmed/cased, initials and nickname map, emails lower-case; drop exact duplicates by `record_hash`; CRM history → latest effective version per customer; unparseable rows → `curated._quarantine` with reason. *Done when* `make curate` runs clean.
- **L1-05 · Rohan** — **DQ checks as code** writing `ops.dq_results` (`check_id, table, rule, records_affected, action`). Minimum set: duplicates, missing critical fields, bad/mixed dates, invalid phones/postcodes, orphan foreign keys, ID mismatches across systems, schema drift between yearly files, negative/implausible amounts. *Done when* every check has a count.
- **L1-06 · Rohan** — **Match pass 1, exact keys** (auditable): bureau `bank_subject_ref` ↔ deposit CIF (if confirmed), loan `pad_source_account` ↔ paying deposit account, `account_monthly_snapshot` account → CRM map. Write `gold.identity_links` v0 with `match_method='exact', match_probability=1.0`. *Done when* v0 is published and the team is told (unblocks golden_id joins).
- **L1-07 · Rohan** — **Match pass 2, Splink** (DuckDB backend): blocking on DOB, surname+FSA, phone; comparisons — name (Jaro-Winkler), DOB (exact / day–month swap / one-digit typo), phone, postcode/FSA. Train m/u by EM; use `duplicate_of_crm_id` as labels for evaluation. Thresholds: ≥ 0.95 auto-link, 0.80–0.95 review queue, < 0.80 no link. Same model de-duplicates CRM. *Kick off before sleep shift A.*
- **L1-08 · Rohan** — **Match pass 3, clustering with validation:** connected components on links; before any transitive merge every pair in the cluster must agree on a strict key (exact DOB, or exact phone + surname); cap cluster size; otherwise split. Joint holders / co-borrowers are **linked, not merged**. Assign `golden_id`.
- **L1-09 · Rohan** — **Review queue:** pairs 0.80–0.95 → `gold.identity_review_queue` with side-by-side evidence; accept/reject from the app writes `match_method='manual'`.
- **L1-10 · Rohan** — **Golden record** `gold.c360_customer` per the contract schema: survivorship per field (consent from latest effective CRM version, balances from latest snapshot, income from salary credits), `source_ids`, `match_confidence_min`, field-level lineage pointer. Plus `gold.collections_cases`, `gold.promises_to_pay` with `golden_id`. Hardship fields filled later by `gold_enrich`.
- **L1-11 · Rohan** — **Contract gate:** run quality rules Q1–Q9 from the contract against the new build; any critical failure → do not publish, keep previous version, log to `ops.contract_runs`; schema drift → stop with an LLM-written explanation for a person to approve. *Done when* a deliberately broken run is blocked (keep this for the demo).
- **L1-12 · Rohan** — **Match evaluation** → `governance/identity_match_report.md`: precision/recall on labelled pairs (target auto-merge precision ≥ 0.98), links by method, cluster size distribution, review-queue size, coverage of card/loan/deposit accounts linked to exactly one golden_id.
- **L1-13 · Rohan + Aman** — **Pick the demo persona** from real data: an open case, ≥ 3 source IDs incl. at least one probabilistic link, a broken promise, hardship evidence in a note or call, income drop in deposits. Write the customer's `golden_id` into `docs/demo_script.md`.

### Layer 2 — Insight and NLP (owner: Deepraj)

- **L2-01 · Deepraj** — **Benchmark first:** load the benchmark questions, the dev answers file and the answers template; write `benchmark/run_benchmark.py` that reads a questions file and writes a template-valid CSV (`question_id, answer, sql_or_sources, refused`), and `benchmark/score_dev.py` that scores against dev answers (numbers 60% · SQL/sources 20% · caveats 20%, with tolerances — confirm in release README). Start with placeholder answers so the format is right from hour one.
- **L2-02 · Deepraj** — **Semantic layer:** load `metric_definitions` → `insight/semantic/metrics.yaml` (certified formula, grain, default filters, synonyms) + join graph from the dictionary's Relationships sheet. This is the only source for metric questions.
- **L2-03 · Deepraj** — **Pre-check (rules, no AI):** protected attributes, bulk PII export, requests to *take an action* on a customer, another customer's data outside role, out-of-domain. Returns refuse + reason + safe alternative.
- **L2-04 · Deepraj** — **Router (frontier LLM, structured output):** classify into the benchmark's own question types (e.g. metric, ranking, comparison over window, drivers, policy, customer) or `refuse`.
- **L2-05 · Deepraj** — **Planner → Compiler:** LLM produces a JSON plan (metric, filters, as-of date, window, grouping, sort, limit); compiler turns plan + certified formula into SQL **without AI**. Long-tail plans only: LLM writes SQL with few-shot from `insight/query_bank/*.sql` (5–10 verified DuckDB queries retrieved by similarity), only allowed tables exposed.
- **L2-06 · Deepraj** — **SQL guard (sqlglot):** SELECT only, role allow-list of tables/columns from `config/roles.yaml`, protected columns blocked, LIMIT enforced, timeout, read-only connection.
- **L2-07 · Deepraj** — **Answerer (lightweight LLM):** writes the answer from result rows; a check rejects any number not present in the rows; returns `{answer, sql, tables, as_of, caveats}` (default filters, freshness, small samples, overlapping `ops_events` incidents). ✅ Checkpoint A uses this.
- **L2-08 · Deepraj** — **Policy RAG** over `reference_documents`: embed, keep only current versions (`effective_date`, `superseded_by`), cite document + section, EN/FR.
- **L2-09 · Deepraj** — **Customer search** over notes and transcripts **scoped to one golden_id**, PII-masked, cites note_id / transcript turn.
- **L2-10 · Deepraj** — **Drivers tool:** split a metric's change into rate vs mix effect by dimension; roll rate first.
- **L2-11 · Deepraj** — **Refusals end to end:** every refusal returns reason + safe alternative and writes `ops.audit_log`. Add our own refusal test questions.
- **L2-12 · Deepraj** — **Benchmark runs 1, 2, 3** on the full released set; score dev; keep an error log by question type; fix the worst type each round. Also make Layer 2 able to query `gold.compass_model_scores` and `gold.nba_recommendations` (the "Layer 4 writes back, Layer 2 reads" loop).
- **L2-13 · Deepraj + Divyansh** — **Ask page:** "understood as" editable chips from the plan, "How I got this" SQL panel, tables + as-of, follow-up chips, refusal display.
- **L2-14 · Deepraj** — **Final run:** extra questions + full set through `make benchmark` with the frozen code; validate CSV (every question_id present, `refused` is `true/false`); commit.

### Layer 3 — Feature Store (owner: Aman)

- **L3-01 · Aman** — **Labels and hold-out:** `cure_30d` from `collections_cases` (`cure_flag`, `days_to_cure ≤ 30`, `dpd_at_day_30`); `promise_broken` from `promises_to_pay`; `rpc` from contacts. **Label maturity:** only cases opened ≤ 29 Aug 2026 (snapshot − 30 days). Hold-out = last 3 mature months; train on earlier. Map historical treatments to A0–A7 families; check whether `test_cell` was randomised.
- **L3-02 · Aman** — **Feature registry** `features/registry.yaml`: name, entity (customer / case / promise), owner, source tables, SQL file, logic version, freshness, type (structured / text). The loader **refuses** any feature whose sources include a column in `config/protected_columns.yaml`.
- **L3-03 · Aman** — **Structured features** (SQL, parameterised by `:as_of`): DPD path `dpd_m01..m12`, bucket and bucket age, roll count; minimum-paid streak, PAD NSF count; income — payroll delay days, payroll amount change %, salary gap flag, EI deposits (derived from deposit credits); promises — kept, broken, broken_90d, promise-to-overdue ratio; contact — RPC rate, best slot, attempts 7d; bureau — 90-day score change, new inquiries.
- **L3-04 · Aman** — **Point-in-time (bitemporal):** every query filters on *recorded* time ≤ `as_of`, not event time. Leakage test: features for a past date must not change when later data is added.
- **L3-05 · Aman (+Divyansh)** — **Transcript features:** mask PII (Presidio) → lightweight LLM extracts `hardship_reason`, `ptp_intent_strength`, `stated_pay_date`, `dispute_flag`, `sentiment_last_call`, each with the transcript turn as evidence; prompt in `llm/prompts/` with version. Evaluate on the **500 transcript labels**. *Kick off batch before sleep shift A.*
- **L3-06 · Divyansh (Aman reviews)** — **Note features:** LLM labels ~3–5K notes → train TF-IDF + logistic regression → score all notes. Evaluate on the **500 note labels**: macro-F1 (target ≥ 0.80) and hardship recall (target ≥ 0.90). Report actuals honestly.
- **L3-07 · Rohan + Aman** — **Hardship radar:** combine income signals + text signals → `none / possible / clear` (levels used by `hardship_programs`) with evidence IDs. **Contradiction detector:** if text says hardship but income is stable (or the reverse), set `signal_conflict=true` and route to human review with both sides shown. Write hardship fields back to `gold.c360_customer` (`gold_enrich`).
- **L3-08 · Aman** — **Materialise** from the same SQL: offline table (one row per decision date, for training) and online table (latest values, for live scoring). **Parity test:** recompute a sample offline for today and assert equality with online. *v0 with ~5 features for Checkpoint A may read `raw` with `TRY_CAST`, so it does not wait for curation; the full version runs on `curated`.*
- **L3-09 · Aman** — **Drift:** PSI per feature, train vs latest; shown on Trust page.
- **L3-10 · Aman + Divyansh** — **Feature catalogue** on Trust page: feature, source, version, freshness; for LLM features also prompt version and accuracy vs human labels.
- *Stretch* **L3-11** — Voice: talk-to-silence ratio and interruptions on a handful of WAVs for the persona only.

### Layer 4 — Models and Decisioning (owner: Aman; Rohan joins Sun 09:00)

- **L4-01 · Aman** — **Rules first (no AI):** early exits — dispute ⇒ A6; insolvency / deceased / legal hold ⇒ A0 + specialist; DNCL / cease-communication ⇒ remove contact actions. Guardrails — channel consent, permitted hours in the customer's time zone, `contact_cap_7d`. Hardship eligibility from `hardship_programs`. Each rule returns a reason code + plain-English text.
- **L4-02 · Aman** — **Baseline model v0** (LightGBM `cure_30d`, structured features) wired end to end → `gold.nba_recommendations` with a template reason. ✅ for Checkpoint A.
- **L4-03 · Aman** — **Real models:** calibrated (isotonic) LightGBM for cure-in-30-days by action family (action as feature, or one model per family), promise-break, RPC by slot. Use uplift only if `test_cell` was randomised, otherwise inverse-propensity weighting and label results "observational". *Train before sleep shift A if possible.*
- **L4-04 · Aman** — **Optimiser:** value = cure uplift × overdue − channel cost (`channel_capacity.unit_cost_cad`, `contact_cost_cad`) − fatigue penalty; hardship `possible/clear` forces A4 (or A0 + human); fill `agent_shifts` and `channel_capacity` greedily by value. Output action + channel + time slot.
- **L4-05 · Aman** — **Explanations:** top 3 SHAP features → reason-code dictionary → plain-English sentences (same shape as `model_scores.top_reason_*`); plus guardrails fired, evidence links (note / call turn), eligible programme with policy section, and why the runner-up action lost. Lightweight LLM turns this into two sentences; a **fact-check** rejects any fact not in the stored codes and falls back to the template.
- **L4-06 · Aman** — **Scoring jobs:** nightly batch → `gold.nba_recommendations` + `gold.compass_model_scores`; on case-open re-score from the online table (< 1 s).
- **L4-07 · Divyansh** — **Human review:** agent approves / modifies / overrides every action with a mandatory reason → `ops.decision_log`; A4/A6/A7 need specialist or team lead per `hardship_programs.approver_level`; hardship and conflict cases go to the vulnerable-customer queue.
- **L4-08 · Aman + Rohan** — **Evaluation** on mature hold-out months: AUC, Brier, calibration plot; compare with incumbent `model_scores`; IPW policy-value estimate of cure rate if our action had been taken (labelled observational); split by bucket. Translate to business value: Δcure × cases/month × avg overdue − Δcontact cost.
- **L4-09 · Aman** — **Fairness (auditor role only):** four-fifths ratio of recommended actions across protected groups; correlation of top features with protected attributes (proxy check); write results + mitigations.
- **L4-10 · Aman** — **Model card(s)** in OSFI E-23 style → `governance/model_cards/`: purpose, data, features, performance, fairness, limits, monitoring, owner, version, approved uses.
- **L4-11 · Aman** — **Monitoring view:** override rate, hardship routing count, cap breaches (should be 0), PSI.

### App and platform (owner: Divyansh)

- **APP-01** — Streamlit skeleton with a role switcher (agent, team lead, analyst, data scientist, auditor); `config/roles.yaml` drives what each page shows.
- **APP-02** — **Case page** v0: one case, NBA + reasons, Approve button → `ops.decision_log`. ✅ Checkpoint A.
- **APP-03** — **Customer 360 page:** golden record, source IDs with match method and confidence, lineage, consents and contact window, products, hardship level with evidence links.
- **APP-04** — **Case queue page:** today's NBA queue sorted by value; approve / modify / override with reason; approver-level enforcement.
- **APP-05** — **Ask page** (with Deepraj, L2-13).
- **APP-06** — **Review queues page:** identity pairs (L1-09), hardship cases, contradiction flags.
- **APP-07** — **Trust page:** contract + last gate run, DQ report, match report, benchmark score, feature catalogue, model card, fairness (auditor only), LLM call log and cost.
- **APP-08** — **PII masking by role** in every page and in L2 answers; agents only see their own cases.

### Governance deliverables

- **GOV-01 · Rohan** — `governance/data_contract_c360.yaml` from `files/docs/data_contracts/DC-COLL-001`: owner, schema (from our design page 6), quality rules Q1–Q9, allowed and forbidden uses, access by role, refresh (daily by 06:00 ET), freshness SLA, change/retention. Gate (L1-11) reads its rules from this file — one source of truth — so a **draft with the schema and rules Q1–Q9 is needed before L1-11**; the final version (uses, roles, refresh) follows.
- **GOV-02 · Rohan** — `governance/dq_report.md`: generated table from `ops.dq_results` (issue, table, records affected, handling) + short narrative per issue type (duplicates, missing values, mixed dates, mismatched IDs, schema drift).
- **GOV-03 · Divyansh** — Final **architecture diagram** (PNG + PDF) reflecting changes C3–C9; human review points and hardship routing visible; draw/adjust by hand, avoid a generic AI look.
- **GOV-04 · Rohan** — **README:** one-paragraph pitch, quick start (`make setup && make all && make app`), expected runtime, env vars, how to run the benchmark, **what changed from the design and why** (section 4), **AI tools used and for what** (from `docs/ai_tools_log.md`), video link, team and ownership.
- **GOV-05 · Aman** — Model cards (L4-10).
- **GOV-06 · Divyansh** — **Fresh-clone test:** someone who didn't write the code follows README on a clean clone. *Done when* it runs without help.

### Benchmark protocol (owner: Deepraj)

- Runner is **one command**: `make benchmark QUESTIONS=<file>` → `benchmark/answers/<name>.csv`.
- Runs the **same code path** as the Ask page (no special benchmark logic, no hand edits).
- Scored on dev answers after each run; results and per-type accuracy on the Trust page.
- Code freeze for Layer 2 at 15:00; between 15:00 and 19:00 only fixes that make the *whole* system better (no question-specific hacks).
- At 19:00: download extra questions → run → validate → commit by 20:15.

### Story: demo, video and deck (owner: Divyansh, with Rohan)

- **STORY-01 · Rohan** — `docs/demo_script.md`: persona-led 5-minute script on the real customer (L1-13):
  1. *0:00–0:30* The problem: one customer, five systems, an agent who can't see the hardship.
  2. *0:30–1:15* Layer 1: messy source rows → one golden_id, match confidence, contract gate blocking a bad build.
  3. *1:15–2:15* Layer 2: an analyst question with SQL shown; a policy question with citation; an out-of-scope question refused.
  4. *2:15–3:00* Layer 3: the customer's features — income drop, broken promise, hardship from the call with the exact turn; contradiction flag.
  5. *3:00–4:15* Layer 4: NBA = payment plan / hardship programme, reasons in plain English, why the runner-up lost; agent overrides with a reason; logged.
  6. *4:15–5:00* Trust page + business value: cure-rate lift on hold-out, benchmark score, fairness check.
- **STORY-02 · Divyansh** — Record (screen + voice), edit to ≤ 5:00, upload **unlisted**, test the link in a private window.
- **STORY-03 · Divyansh + Rohan** — Deck, ≤ 10 slides, PDF:
  1. Title + team + one-line pitch
  2. The collections problem (persona, real data)
  3. Solution and architecture
  4. Layer 1: golden C360 + ID matching results
  5. Layer 2: ask anything, with SQL; benchmark score
  6. Layer 3: features, LLM features with measured accuracy
  7. Layer 4: NBA with explanation + human review
  8. Business value: metric, hold-out result, value formula, how we'd A/B it live (champion–challenger 20%)
  9. Responsible AI + innovation: hardship radar, contradiction detector, no protected attributes, contract gate
  10. What changed from design, what's next, team

### Submission (owner: Rohan)

- **SUB-01** — Benchmark CSV committed (L2-14).
- **SUB-02** — Final commit; tag `v1.0-submission`; push; check GitHub shows it.
- **SUB-03** — Organisers added as collaborators (per their instructions).
- **SUB-04** — Form submitted: repo URL, video link, deck PDF. Screenshot the confirmation.

---

## 10. Cut order and never-cut list

**If we fall behind, cut in this order** (decide at a stand-up, update checklist with "CUT"):
1. Voice features (L3-11)
2. Drivers tool beyond roll rate (L2-10)
3. Notes classifier → keep transcript features only (L3-06)
4. Per-action uplift → single cure model + rules + value formula (L4-03)
5. Policy RAG in French → English only (L2-08)
6. Review-queue UI → show queue as a table (APP-06)

**Never cut:**
golden_id with match evidence and confidence · SQL/source on every answer · refusals · one feature definition used offline and online · plain-English reasons on every action · human approve/override with log · hardship flags and routing · contract gate tests · benchmark CSV produced by the system · README sections the organisers require.

---

## 11. Risks and mitigations

| Risk | Signal | Mitigation |
|---|---|---|
| Dataset too big for laptops | DuckDB OOM / slow | `SET memory_limit`, Parquet everywhere, work on one year sample in dev, full run overnight |
| Splink precision < 0.98 | L1-12 report | Raise auto threshold, push more pairs to review queue, add strict-key validation |
| `test_cell` not randomised | P0-03 | IPW and label results "observational" |
| LLM cost / rate limits | `ops.llm_calls` | Budget cap in gateway, cache by input hash, lightweight tier for volume, batch overnight |
| Benchmark accuracy low | dev score | Fix by question type; add verified queries to query bank; more caveats |
| Integration breaks late | checkpoint fails | Walking skeleton first (Checkpoint A), `make all` run at each stand-up |
| One person's laptop dies | — | Push every hour; anyone can run `make all` from README |
| Over-claiming in deck | — | Every number in the deck must come from a file in the repo |
| Last-minute submission failure | — | Form filled with placeholders by 18:00; only links updated at 20:45 |

---

## 12. Working agreements

- **Before you start anything:** pull, verify, claim — the exact commands are in `CHECKLIST.md` → "Before you start". Never build on a red `main`.
- **Git:** short-lived branch per task (`l1/splink`, `l2/guard`, `app/queue` …), merge into `main` at least every 2–3 hours. Self-merge is fine when `make check` is green after rebasing on `main`; post the merge in the team chat. Commit from **your own GitHub account** (team-work score reads the history). Message format: `[L1] add splink matching`.
- **Local databases are not shared.** Each laptop builds its own `data/compass.duckdb`. When someone merges a change to an upstream stage (ingest, curate, match, gold, features), they say so in chat, and everyone downstream rebuilds that stage onward. If a rebuild takes more than ~20 minutes, the owner shares the built gold/feature tables as Parquet on the team drive instead.
- **Checklist:** tick items in `CHECKLIST.md` **in the same commit** as the work. Mark in-progress items with `(WIP: name)`. Add new items with the next free ID rather than editing old ones.
- **Never commit:** `data/`, `*.duckdb`, `.env`, API keys, raw customer text exports.
- **AI tools log:** one line in `docs/ai_tools_log.md` whenever an AI tool helps (code, prompts, diagrams, writing).
- **Blocked > 30 minutes?** Say so in the team chat with what you tried. Dataset problems go to the organisers' doubts channel.
- **Numbers rule:** any number in the deck, video or README must be reproducible from the repo.

---

## 13. Things to verify in the data (from our design's TBCs) — P0-03

Record answers in `docs/tbc_resolved.md`.

1. Exact list and names of the 31 tables and the customer key used by each of the 5 source systems.
2. Bureau `bank_subject_ref` ↔ deposit CIF: is it a usable exact key?
3. `account_monthly_snapshot` account → CRM map: how complete?
4. `duplicate_of_crm_id`: how many labelled duplicates (our match labels)?
5. `test_cell` in `model_scores` (or elsewhere): randomised? Which strategies?
6. Base 30-day cure rate and monthly new-case volume (feeds power calc and value).
7. Protected columns in the dictionary — exact names (organisers list 8 categories; our design said 12 columns).
8. Counts: transcripts, notes, voice files; format of the 500 note labels and 500 transcript labels.
9. Benchmark: number of questions, question types, scoring method and tolerances, dev answers file, answers template file name.
10. `metric_definitions` coverage: which metrics are certified (cure rate, roll rate, kept rate, RPC, cost to collect?).
11. `hardship_programs`: eligibility rules and `approver_level` values.
12. Data contract example `DC-COLL-001`: fields and format we must follow.
13. Is there a transactions table, or do income features come from deposit salary credits?
14. LLM: which provider/keys the team will use, and a budget cap in CAD/INR.
