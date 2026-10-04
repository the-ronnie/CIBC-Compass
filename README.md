# Compass Collections 360

**Team Richie Rich** · Rohan Agarwal · Deepraj Choudhary · Aman Uniyal · Divyansh Pipersaniya
**Use case:** hardship-aware next best action for collections agents at Maple Bank.

> **Demo video:** _link added before submission_ · **Deck:** [`docs/deck.pdf`](docs/deck.pdf) (10 slides, LaTeX source in `docs/deck/`, `make deck`)
> **Architecture:** [`docs/architecture.png`](docs/architecture.png) / [`.pdf`](docs/architecture.pdf) (PlantUML source [`docs/architecture.puml`](docs/architecture.puml); includes future scope)

A Maple Bank customer's story is spread over 31 tables and five systems with no shared customer ID, so agents miss
hardship and pick the wrong action. Compass joins the five systems into one customer record, answers plain-English
questions with the SQL shown, builds features from the data and from what customers said on calls and agents wrote in notes,
and recommends one explained action per open collections case. A person approves, modifies or overrides it,
and every decision is logged.

**The thread through all four layers, on real (synthetic) release data:** messy source rows → one `golden_id`
with match confidence → a plain-English question answered with SQL → structured and text features → a next
best action with plain-English reasons and a hardship flag → a person approves, modifies or overrides → logged.

---

## Contents

1. [How to run](#1-how-to-run)
2. [What is in the repo](#2-what-is-in-the-repo)
3. [What each layer does, and how well](#3-what-each-layer-does-and-how-well)
4. [What changed from our design, and why](#4-what-changed-from-our-design-and-why)
5. [AI tools we used, and for what](#5-ai-tools-we-used-and-for-what)
6. [Submission deliverables](#6-submission-deliverables)
7. [Team](#7-team)

---

## 1. How to run

### Requirements

- Python 3.10, `make` (Windows without `make`: run the `python -m ...` commands listed below).
- About 15 GB of free disk (dataset ~9.4 GB unzipped, the local database a few GB more) and 8 GB+ of RAM.
  Every DuckDB step is capped at 4 GB of memory and spills to `data/duckdb_tmp`.
- A Gemini API key (free tier works). Without one, Layers 1, 3 and 4 and the app build and run unchanged (tested on a
  fresh clone): the LLM steps fall back to rules or templates. **Ask needs the key for free-form questions:** without
  it, certified-metric questions (rule-based planner), policy questions, case summaries and refusals still work,
  so 27 of the 35 released questions (38 of all 50) are answered, but free-form SQL questions are refused.
- **Clone outside a synced folder** (OneDrive, Dropbox, iCloud). The first `make ingest` reads 25,000 small
  transcript files: about 4 minutes on a local disk, over an hour inside OneDrive on Windows.

### Step by step

```bash
git clone https://github.com/the-ronnie/CIBC-Compass.git && cd CIBC-Compass
make setup                 # pip install -r requirements.txt; creates .env from .env.example
```

`.env.example` already holds a Gemini key provided for judging, so `make setup` gives you a working `.env`; to use
your own key, change `LLM_API_KEY=` in `.env` (never commit `.env`). Then download the dataset into `data/maple_data/`
(gitignored), so that `data/maple_data/maple_collections_release/README.md` exists:

```bash
pip install -U huggingface_hub
hf download nuxsh/maple-collections-hackathon --repo-type dataset --local-dir data/maple_data
```

Build everything, then open the app:

```bash
make all                   # ingest → profile → curate → match → dq → features → gold → train → score → l2store → benchmark
make app                   # Streamlit app at http://localhost:8501
make check                 # tests (no dataset or API key needed)
```

A full `make all` from a fresh clone took **about 20 minutes** on a Linux laptop (tested 4 Oct, GOV-06) and needs
about 13 GB of disk for the local databases.

**Windows:** `make PYTHON=python <target>`. Without `make`: `python -m pip install -r requirements.txt`, copy
`.env.example` to `.env`, then run the modules directly in this order:

| Step | Command (`python -m ...`) | Writes | Time (Linux laptop) |
|---|---|---|---|
| Ingest | `pipelines.ingest.run` | `raw.*` (31 tables + transcript turns) | ~4 min |
| Profile | `pipelines.dq.profile` | `ops.profile*` | ~2 min |
| Curate | `pipelines.curate.run` | `curated.*`, `curated._quarantine` | ~5 min |
| Match | `pipelines.identity.run` | `gold.identity_links`, review queue, relationships | ~2 min (+ Splink training) |
| DQ checks | `pipelines.dq.checks` | `ops.dq_results` | seconds |
| Features | `decisioning.labels`, `features.text.load_transcripts`, `features.text.transcripts`, `features.text.notes`, `features.materialise`, `features.hardship_radar`, `features.drift`, `features.catalogue` | `features.*` | several minutes |
| Golden record | `pipelines.gold.run` | `gold.c360_customer` through the contract gate | ~1 min |
| Train | `decisioning.train`, `decisioning.uplift`, `decisioning.aux_models` | models in `artifacts/` | minutes |
| Score | `decisioning.score`, `decisioning.monitoring` | `gold.nba_recommendations`, `gold.compass_model_scores` | ~1 min |
| Ask store | `insight.store` | `data/insight.duckdb` (typed tables for Layer 2) | a few minutes, once |
| Benchmark | `benchmark.run_benchmark --out submission/benchmark_answers.csv` | `submission/benchmark_answers.csv` | depends on LLM quota |
| App | `streamlit run app/Home.py` | — | — |

Regenerate the reports: `make match-report`, `make dq-report`, `make evaluate` (model evaluation, fairness report,
model cards). Demo helpers: `make persona` (the demo customer's facts, live) and `make gate-demo BREAK=protected_column`
(build a broken golden table on purpose and watch the contract gate block it; also `duplicate_golden_id`,
`schema_drift`, `missing_safety_flag`).

### Using the app

The sidebar's role switcher picks who you are: **agent**, **team lead**, **analyst**, **data scientist** or
**auditor** (`config/roles.yaml`). Each role sees only its pages, rows and columns; personal details are masked
for roles that do not need them. To walk the demo customer: act as **AG-5222 (team lead)** → Case Queue → case
`CS-2026-200285` (Lin Wei). Pages: Overview, Ask, Customer 360, Case Queue, Reviews, Trust.

### Known run issues

- **Some identity numbers differ slightly between machines.** Splink trains on sampled pairs, so another laptop
  gets e.g. 1,279,566 golden IDs instead of 1,279,547; precision and recall stay in the same range. Quoted numbers
  are those of the committed reports.
- **The free Gemini tier is ~20 requests/day per model.** `insight/llm_util.py` falls back along a model chain on
  quota errors (`LLM_FALLBACK_MODELS` in `.env`) and caches answers (`LLM_CACHE`).
- **DuckDB allows one writer.** Close the app before re-running pipeline steps.

---

## 2. What is in the repo

```
pipelines/     Layer 1  ingest, profile, curate, identity (3 passes + review), dq, gold + contract gate
insight/       Layer 2  pre-check, router, planner, compiler, SQL guard, answerer, policy retrieval, search
features/      Layer 3  registry.yaml, sql/*.sql, text/ (calls, notes), materialise, hardship radar, drift, catalogue
decisioning/   Layer 4  labels, train, uplift, optimise, explain, score, evaluate, fairness, monitoring, model cards
app/           Streamlit app: Overview, Ask, Customer 360, Case Queue, Reviews, Trust; roles and masking
llm/           gateway.py (every LLM call: PII masked first, logged to ops.llm_calls, budget cap) + versioned prompts
config/        settings, roles, protected columns + proxies, human-approved field mapping, nickname groups
governance/    data contract, DQ report, identity match report, fairness report, model cards
benchmark/     runner, own dev scorer, questions/ (released + 15 extra), dev_runs/ (leave-one-out dev run)
docs/          architecture, layer write-ups, model evaluation, demo script, AI tools log
submission/    benchmark_answers.csv, the file the organisers read (written by `make benchmark`)
tests/         ~590 tests (`make check`)
data/          GITIGNORED: dataset and the local DuckDB files
```

All layers share one local DuckDB file, `data/compass.duckdb`, in schemas `raw`, `curated`, `gold`, `features`
and `ops`. Layer write-ups: [`docs/layer1.md`](docs/layer1.md), [`docs/layer2.md`](docs/layer2.md),
[`docs/model_evaluation.md`](docs/model_evaluation.md).

---

## 3. What each layer does, and how well

### Layer 1: Data Product Factory (raw → curated → golden customer)

- **Ingest** keeps every row as delivered, with lineage columns (`ingest_batch_id`, `ingest_record_hash`,
  `ingest_source_file`, `ingest_load_ts`). Row counts match the release README for all 31 tables.
- **Curate** types every column to the data dictionary, standardises identity fields (names, dates of birth, phones,
  postcodes) from an LLM-drafted, human-approved field mapping (`config/field_mapping.yaml`), and quarantines rather
  than deletes: every dropped row is in `curated._quarantine` with a reason.
- **Identity matching across all five systems** (CRM, cards, lending, core banking, bureau) in three passes:
  exact keys, each checked against identity; a Splink (Fellegi-Sunter) model with match probability; and clustering
  that refuses to put incompatible records in one customer. Uncertain pairs go to a **human review queue**;
  decisions survive every rebuild. Households and co-borrowers are **linked, not merged**.
  - **Auto-merge precision 99.5%** (target 98%), measured against a national-ID hash the matcher never sees.
  - **Recall 99.46%** of the organisers' labelled duplicate pairs (exact keys alone: 94.41%).
  - 100% of accounts link to exactly one `golden_id`; every link carries its method, probability and evidence.
- **41 data-quality checks** with records affected and handling. Among the problems found: deposit CIFs that lost
  their leading zeros, the bank's own account→CRM map pointing ~2.5% of accounts at a different person, a channel
  column renamed mid-stream (REL-0926), mixed date formats, and masked card phone numbers.
- **The golden record `gold.c360_customer`** (1.28M customers, 54 columns) is published only through a
  **contract gate** that runs the data contract's nine rules. A failing build is blocked, the live table is untouched,
  and an LLM explains any schema change in plain English for the approver.

Reports: [`governance/identity_match_report.md`](governance/identity_match_report.md),
[`governance/dq_report.md`](governance/dq_report.md), contract [`governance/data_contract_c360.yaml`](governance/data_contract_c360.yaml).

### Layer 2: Insight and NLP (Ask)

Plain-English questions → rule pre-check → LLM router → certified metric formulas compiled to SQL **without AI**
(or an LLM SQL writer for free-form questions) → a sqlglot guard (SELECT only, role allow-lists, protected and PII
columns blocked) → an answer that may only quote numbers found in the result. Policy questions cite document and
section; out-of-scope questions (protected attributes, bulk personal data, actions on a customer) are refused with a
reason and a safe alternative. Every question is logged to `ops.audit_log`.

- **Own dev score 0.97** (our approximation of the rubric, each question run without its own verified query);
  0.78 with the LLM switched off. Compiled metric SQL reproduces all 10 released dev metric answers exactly.

### Layer 3: Feature Store

- **One definition for training and live scoring:** `features/registry.yaml` + one SQL file per group build both the
  point-in-time offline table and the online table; parity test: 0 mismatches. The registry refuses any protected
  attribute or proxy.
- **59 features in 9 groups**, 7 structured and 2 from text:
  - **Calls:** hardship level and reason, promise to pay, dispute, complaint, cease request, sentiment, each with
    the evidence turn. On the 500 labelled calls, hardship macro-F1 is 0.982.
  - **Agent notes:** a TF-IDF classifier trained on the 500 labelled notes, with macro-F1 0.979 and hardship
    recall 0.966 (nested cross-validation).
- **Hardship radar** (none / possible / clear, with evidence ids) and a **contradiction detector**: when what the
  customer said and what their income shows disagree, the case goes to a person.
- Drift (PSI) per feature and a feature catalogue on the Trust page.

### Layer 4: Models and Decisioning

- Calibrated LightGBM models for cure in 30 days and promise break, a right-party-contact-by-time-slot model, and
  uplift measured on the bank's randomised test cells.
- **Guardrails before models:** consent, cease requests, the 3-in-7-days contact cap, insolvency, and representatives.
  **Hardship is routed first:** every customer in possible or clear hardship gets a hardship programme or a
  specialist, never a payment request (POL-COLL-004 §4.2).
- **Every recommendation has plain-English reasons** (top 3 SHAP drivers, guardrails fired, programme, why the
  runner-up lost). An optional LLM rewording is fact-checked against the stored facts, with a template fallback.
- **Human review on every recommendation:** approve, modify or override with a mandatory reason, approver levels
  enforced, written to `ops.decision_log`.

Results ([`docs/model_evaluation.md`](docs/model_evaluation.md)):

| | Compass | Incumbent |
|---|---|---|
| Cure in 30 days, AUC on the same 68,299 hold-out cases | **0.871** | 0.712 |
| Promise break, AUC on the same 32,869 promises | **0.954** | 0.695 |
| Customers in clear hardship asked for payment | **0%** | 88.6% |
| Cases contacted (randomised cells, cure rate statistically level) | **61%** | 100% |

Contacting fewer cases saves **about $9,507 per month** in contact cost, and the 30-day cure rate stays statistically level with contacting everyone. Fairness: 53 four-fifths checks with 50 passing, and the one remaining like-for-like gap is reported with its mitigation
([`governance/fairness_report.md`](governance/fairness_report.md)). Model cards in OSFI E-23 style are in [`governance/model_cards/`](governance/model_cards/).

---

## 4. What changed from our design, and why

The organisers allow changes as long as we say what changed and why. These were agreed at the start of the build
(plan §4) and updated as we built.

| # | Design said | Build does | Why |
|---|---|---|---|
| C1 | 36-hour plan from 09:00, 3 Oct | Re-planned to start 17:30, 3 Oct (~27.5 h) with sleep shifts | We started later than planned |
| C2 | Submit by 20:00, freeze 15:00 | Freeze 15:00; 19:00–20:30 reserved for the extra benchmark questions | The extra questions are released at 19:00 and must be answered by running the system |
| C3 | On-premise open-weights SLM for PII masking and customer search | Rule-based PII masking in the LLM gateway before every call; hosted Gemini models; the local SLM stays the documented production path | Synthetic data may go to any API; a local model costs hours on laptops for no gain here |
| C4 | Feast registry + Redis online store | In-repo registry + one SQL file per feature group, materialised to DuckDB offline and online tables, with a parity test | The requirement is one definition for training and scoring, not Feast; two fewer services to run |
| C5 | dbt models | Plain DuckDB SQL run by Python modules, with lineage written as data | Less setup; same result |
| C6 | LLM labels a 20K note sample, then a distilled classifier | **No LLM labelling:** TF-IDF + logistic regression trained on the 500 public note labels, measured by nested cross-validation | The free tier (~20 requests/day) cannot label thousands of notes, and notes this short and templated don't need it |
| C7 | Voice features | **Cut** | Neither demo persona has a recording (only 2,000 of 25,000 calls do), the text sources already cover "text or voice", and pitch or speaking rate risk standing in for accent region, which is protected |
| C8 | ODCS v3 contract tested with the Data Contract CLI | The organisers' `DC-COLL-001` structure, with quality rules executed by our own contract gate | Judges compare against their own template; the gate blocks publication, not just reports |
| C9 | Separate API + app | One Streamlit app calling Python modules directly | Fastest path to a demo judges can drive |
| C10 | "Each model must beat the incumbent" | Compared on the same hold-out cases and reported as measured, including where Compass does not move the cure rate | Avoids an unprovable claim |
| C11 | — | **Contradiction detector** (text vs income signals disagree → a person reviews) | Cheap, visible safety feature |
| C12 | — | **Label maturity rule:** only cases opened ≥ 30 days before the 28 Sep 2026 snapshot get a cure label; models trained on decision snapshots (day 0 to day 60), not case open only | Otherwise recent cases look "not cured" and the model learns a leak; drift monitoring caught a train/serve gap that the snapshots fixed |

**Further changes made while building:**

- **LLM provider:** Gemini via plain REST instead of Anthropic, with a quota-aware model chain and a cache. Every
  LLM step degrades to rules or templates instead of failing.
- **Identity design:** three passes (validated exact keys → Splink → pair-wise validated clustering) instead of
  one probabilistic pass. Splink alone merged households that share surname, postcode and phone (78% precision on the
  first run); a link now also needs the given name and date of birth to agree.
- **Contact rules follow POL-COLL-001 as written:** the National Do Not Call List does not block collection calls
  (§5.3); a written cease request stops calls, texts and email but not letters (§5.4). Our first build treated the
  DNCL as do-not-contact and wrongly blocked 29% of customers.
- **A golden record covers 1.28M IDs, not 1.0M people:** CRM IDs referenced only by facts (absent from the CRM
  extract) are kept as their own customers so every fact still joins.

---

## 5. AI tools we used, and for what

**Inside the system** (all through `llm/gateway.py`: personal details masked first, every call logged to
`ops.llm_calls` with model, prompt version, tokens and cost; prompts versioned in `llm/prompts/`):

| Where | Model | What it does | How we keep it honest |
|---|---|---|---|
| Field mapping (Layer 1) | Gemini Flash-Lite | Drafted the raw → standard identity field mapping from column metadata and value *shapes* (never values) | Every line verified on the full data and approved by a person; 4 of 46 corrected |
| Contract gate (Layer 1) | Gemini Flash-Lite | Explains a schema change in plain English for the approver | Template fallback; the decision is the gate's, not the LLM's |
| Ask (Layer 2) | Gemini Flash and Flash-Lite (a fallback chain across model versions) | Routes questions, plans metric queries, writes free-form SQL and the answer text | Metric SQL compiled without AI; SQL guard; answers may only quote numbers from the result |
| Call features (Layer 3) | Gemini Flash-Lite | Resolves ambiguous hardship statements the rules can't (24 calls processed within quota) | Scored against the 500 labelled calls; rules cover every call |
| Explanations (Layer 4) | Gemini Flash-Lite | Rewords the template reasons into two sentences | Fact-checker rejects any number or protected word not in the stored facts; template fallback |

**While building** (coding assistants; details per use in [`docs/ai_tools_log.md`](docs/ai_tools_log.md)):

| Who | Tool | Used for | What stayed with the person |
|---|---|---|---|
| Rohan (Layer 1, governance) | **Claude Code** (Anthropic), in the terminal | Writing and debugging the Layer 1 pipelines (ingest, profiling, curation, the three identity passes, golden record, contract gate) and their tests; profiling the data to find the issues in the DQ report; drafting the data contract, the DQ and identity report narratives, `docs/layer1.md`, the demo script and this README; keeping the checklist and team notes up to date | Every design decision (what counts as a match, how to read the contact policy, what the gate blocks), the field-mapping approval, choosing the demo persona, and review of every change before it was pushed. Numbers in the docs come from the pipeline's own outputs, not from the assistant |
| Deepraj (Layer 2) | **Claude Code** (Anthropic), in the terminal; the free-tier **Gemini API** (through the gateway) to run and test Ask | Writing, debugging and testing the Layer 2 modules (semantic layer and metric compiler, SQL guard, pre-check, router and planner, policy retrieval, case search, drivers), the benchmark runner and dev scorer, the Ask page logic, `docs/layer2.md`; Gemini answered the live test questions and ran the benchmark | The scope and decisions (what Ask refuses, which definitions are disclosed in caveats, what ships); answers were checked against the data and the released dev gold, and the code passes `make check`. Numbers in the docs come from the repo's own runs, not from the assistant |
| Aman (Layers 3–4) | _to be confirmed by Aman_ | | |
| Divyansh (app, platform) | **Claude Code** (Anthropic), in the terminal | Writing and testing the Streamlit app (pages, roles and masking, Customer 360, case queue and decision rules, review queues, Trust page, the Overview and theme), the LLM gateway, the notes classifier, the architecture diagram; reviewing the code against the real data; keeping the checklist and team notes current | The review rules and who may decide what, the access and masking rules, the UI design choices, and review of every change before it was pushed |

**Our rules for AI help:** the release is synthetic and the organisers allow it to be sent to any API, so the coding
assistant could read query output while debugging; the system's own LLM calls still mask personal details first, as
production would require. AI-drafted mappings, numbers and text were checked against the data before use, and AI-written
code passed the same tests (`make check`) and, for the golden record, the same contract gate as hand-written code.

---

## 6. Submission deliverables

| Deliverable | Where |
|---|---|
| Code, README | this repo |
| Architecture diagram | [`docs/architecture.png`](docs/architecture.png), [`.pdf`](docs/architecture.pdf) |
| Data contract (golden C360, built from DC-COLL-001) | [`governance/data_contract_c360.yaml`](governance/data_contract_c360.yaml) |
| Data quality report | [`governance/dq_report.md`](governance/dq_report.md) |
| Benchmark answers | [`submission/benchmark_answers.csv`](submission/benchmark_answers.csv): all released questions plus the 15 extra ones, in the `labels/benchmark_answers_template.csv` format, written by `make benchmark` (no hand edits) |
| Demo video (≤ 5 min) | _link added before submission_ |
| Pitch deck (≤ 10 slides) | [`docs/deck.pdf`](docs/deck.pdf), built from `docs/deck/deck.tex` with `make deck` |

Also: identity match report, model evaluation, fairness report and model cards (links in [§3](#3-what-each-layer-does-and-how-well)).

---

## 7. Team

| Person | Owned |
|---|---|
| Rohan Agarwal | Layer 1: ingest, curation, identity matching, golden C360, contract gate, data contract, DQ report; README |
| Deepraj Choudhary | Layer 2: Ask, SQL guard, policy retrieval, benchmark runs |
| Aman Uniyal | Layers 3 and 4: features, text signals, hardship radar, models, next best action, evaluation, fairness, model cards |
| Divyansh Pipersaniya | App and platform: Streamlit app, roles and masking, LLM gateway, decision log, Trust page, notes classifier, architecture |

How we worked: [`PROJECT_PLAN.md`](PROJECT_PLAN.md) and the live [`CHECKLIST.md`](CHECKLIST.md).
