# Compass Collections 360: project summary

A briefing on the whole project: what it does, how, and what to know when presenting it or answering questions.
Every number comes from the committed reports (`README.md`, `docs/model_evaluation.md`, `governance/`).

## In one paragraph

Maple Bank's collections agents work cases one at a time, but a customer's story is spread over **31 tables in five
systems with no shared customer ID**. Agents can't see that a customer told someone their pay was cut, or that their
salary stopped, so the bank's rules engine keeps asking people in hardship for payment. **Compass Collections 360**
joins the five systems into one customer, reads what customers said on calls and what agents wrote in notes, and
recommends **one explained next action per open case**. Hardship always comes first, guardrails run before any model, and
**a person approves, modifies or overrides every action, with a reason that is logged**.

## The story we tell: Lin Wei

- Her personal loan is **97 days past due**, $2,026.32 overdue, and she broke 1 of 2 promises to pay.
- On a call (26 Sep, turn 8) she said her shifts were cut. Her salary credits stopped in July (**payroll −100%**).
- Her records sit in **five systems, six keys**, each formatted differently. The card has her name in capitals, a
  day-first date and a masked phone, and only probabilistic matching can link it.
- The incumbent rules engine says **"call her this evening and ask for payment"**.
- Compass recommends **a hardship programme (term extension, POL-COLL-004 §4.2) by call, 17–21**, which needs a
  hardship specialist's approval. A team lead approves it with a reason, and the decision is logged.

## How it works: four layers and an app

| Layer | What it does | Key result |
|---|---|---|
| **1 · Data product factory** | Ingests all 31 tables with lineage, curates and quarantines (nothing silently dropped), runs 41 data-quality checks, matches identities across CRM, cards, lending, core banking and the bureau in three passes (validated exact keys → Splink probabilistic model → validated clustering), and publishes the golden record `gold.c360_customer` (1.28M customers, 54 columns) only through a **contract gate** | Merge precision **99.5%** (target 98%), recall **99.46%**; uncertain pairs go to a human review queue; households linked, never merged |
| **2 · Insight and NLP (Ask)** | Plain-English questions → rule pre-check → LLM router → **certified metric formulas compiled to SQL without AI** (or a guarded LLM SQL writer) → SQL guard (SELECT only, role allow-lists, protected and PII columns blocked) → answer may quote only numbers from the result. Policy answers cite document and section. Protected-attribute, bulk-PII and action requests are refused with a reason and an alternative. Everything is logged | Own dev score **0.97** (0.78 with the LLM off); compiled metric SQL reproduces all 10 released dev metric answers |
| **3 · Feature store** | **One definition** per feature group builds both the training (point-in-time) and the live table, with a parity test. 59 features in 9 groups: 7 structured, plus calls and agent notes. The **hardship radar** rates every case none / possible / clear with evidence ids, and a **contradiction detector** flags cases where words and money disagree | Parity 0 mismatches; calls hardship macro-F1 **0.982**, notes **0.979** (hardship recall 0.966); 47,680 cases in hardship, 934 contradictions |
| **4 · Models and decisioning** | **Rules first** (consent, cease requests, 3-in-7-days contact cap, insolvency, disputes, representatives), then calibrated LightGBM models (cure in 30 days, promise break, best contact slot) and uplift from the bank's randomised test cells. An optimiser picks the action; reasons come from the top 3 SHAP drivers, the guardrails fired and why the runner-up lost. An optional LLM rewording is fact-checked | Cure AUC **0.871 vs 0.712** incumbent; promise break **0.954 vs 0.695**; clear-hardship customers asked for payment **0% vs 88.6%**; **39% fewer contacts** with the cure rate statistically level, about **$9,507 a month** saved |
| **App (Streamlit)** | Overview, Case queue, Customer 360, Review queues, Trust and governance, Ask. Role-based access and masking for five roles; every decision goes to `ops.decision_log` | Every page works for every role; no customer rows on the Trust page |

## The app, page by page

- **Overview:** what the system does, live figures for whoever is signed in, a card for every feature (locked cards
  say who can open them), the four steps behind a recommendation, the safeguards, and who sees what.
- **Case queue** (agent, team lead): standard queue and the hardship and conflicts queue; **Find a case**. A case shows
  the recommended action, channel and time slot, what today's rules engine would do, plain-English reasons, guardrails,
  the runner-up and the approval needed. **Approve, modify or override with a mandatory reason**; the rules check the
  approver level, consented channels and blocked actions.
- **Customer 360** (agent, team lead): one customer from five systems, with contact rules first (cease, consent,
  call hours), every source record with its match method, products, cases with hardship evidence (what they said
  beside what their money shows), and related people. You can open only customers with a case in your own or your
  team's queue.
- **Review queues** (team lead, auditor): contradictions, hardship cases, and **identity pairs** the matcher was unsure
  about. A team lead merges or keeps apart, with a reason; the auditor sees the same pair masked and cannot decide.
- **Trust and governance** (data scientist, auditor): human review and override rates, guardrails (must be 0), model
  cards and evaluation, fairness (auditor only), feature catalogue and drift, benchmark, the data contract and
  **contract gate runs**, data quality and identity match reports, AI usage and cost.
- **Ask the data** (agent, team lead, analyst, data scientist): plain-English questions with SQL or sources shown.

**Roles:** agent (own cases), team lead (team's cases, approves escalations, reviews), analyst (aggregates, Ask), data
scientist (Ask, Trust), auditor (Trust, reviews, fairness). Agents and team leads see personal details; the others see
them masked. There is no login in the demo: you choose the role in the sidebar.

## Crucial features to know (the questions judges ask)

1. **Hardship first, by design.** Possible or clear hardship always gets a hardship programme or a specialist, never a
   payment request. The incumbent asks 88.6% of clear-hardship customers for payment; Compass asks 0%.
2. **Guardrails before models.** Consent, cease requests (POL-COLL-001 §5.4: calls, texts and email stop, letters
   continue), the 3-contacts-in-7-days cap, insolvency stays and disputes are applied before any score. Breaches
   recommended: **0**.
3. **A person is always in charge.** Every action needs approve, modify or override, with a reason. Approval tiers come
   from the programme (agent < hardship specialist < team lead), and everything goes to an audit log.
4. **Explainable.** Every recommendation has plain-English reasons, the guardrails applied and why the runner-up lost.
   LLM wording is fact-checked against the stored facts, with a template fallback.
5. **No protected attributes.** The feature registry refuses protected columns and their proxies, and Ask refuses
   protected-ground questions. Fairness is a four-fifths check (53 checks, 50 pass; the remaining like-for-like gap
   is reported with its mitigation), visible to the auditor only.
6. **Privacy by role.** Rows are scoped in SQL to your own or your team's cases, and personal columns are masked for
   roles that don't need them. Every LLM call goes through one gateway that masks personal details first, logs the call
   and enforces a budget cap.
7. **Trustworthy data.** Quarantine instead of deletion, 41 data-quality checks, a 99.5%-precise identity match with
   human review of uncertain pairs, and a **contract gate** that blocks a bad build (for example a build that adds a
   gender column) while the live table stays untouched.
8. **Contradiction detector.** When what the customer says and what their money shows disagree, a person decides, not
   the model.
9. **Real data problems found and fixed:** CIFs that lost leading zeros, the bank's own account→CRM map pointing about
   2.5% of accounts at the wrong person, a channel renamed mid-stream (REL-0926), mixed date formats, masked card
   phones, and a do-not-call misreading that would have blocked 29% of customers.

## Results to quote

| | Compass | Incumbent |
|---|---|---|
| Cure in 30 days, AUC (68,299 hold-out cases) | **0.871** | 0.712 |
| Promise break, AUC (32,869 promises) | **0.954** | 0.695 |
| Clear-hardship customers asked for payment | **0%** | 88.6% |
| Cases contacted (cure rate statistically level) | **61%** | 100% |
| Contact cost saved | **about $9,507 / month** | |
| Identity merge precision / recall | **99.5% / 99.46%** | |
| Ask, own dev score | **0.97** | |

## What changed from the design (the honest version)

Rule-based PII masking and hosted Gemini models instead of a local language model (C3). An in-repo feature registry
instead of Feast and Redis (C4). Plain DuckDB SQL instead of dbt (C5). A notes classifier trained on the 500 public
labels instead of LLM labelling (C6, free-tier quota). **Voice features cut** (C7). Our own contract gate on the
organisers' contract structure (C8). One Streamlit app instead of an API plus an app (C9). Added during the build: the
contradiction detector (C11) and a label-maturity rule to avoid leakage (C12).

## Limitations to be upfront about

- **Compass does not raise the cure rate**; it reaches the same cure rate with 39% fewer contacts and no hardship
  customer asked for payment.
- The benchmark score is **our own approximation** of the rubric, not the official scorer.
- Ask needs an LLM key; without one it answers 11 of the 35 released questions. Some category values are not yet
  normalised ("personal loan" against `personal_loan`).
- Identity numbers differ slightly between machines (Splink trains on sampled pairs); quoted figures are those in the
  committed reports.
- The demo has no login; the role picker stands in for the bank's sign-on. All data is synthetic.

## Where things are

`README.md` (run instructions and results) · `docs/demo_script.md` (demo story) · `docs/deck.pdf` (10 slides) ·
`docs/architecture.png` · `governance/` (data contract, DQ and identity reports, fairness report, model cards) ·
`docs/model_evaluation.md` · `app/` (the Streamlit app) · `pipelines/`, `insight/`, `features/`, `decisioning/`
(layers 1–4).

**Team Richie Rich:** Rohan Agarwal (Layer 1, governance), Deepraj Choudhary (Layer 2), Aman Uniyal (Layers 3–4),
Divyansh Pipersaniya (app and platform: Streamlit app, roles and masking, LLM gateway, decision log, Trust page,
notes classifier, architecture).
