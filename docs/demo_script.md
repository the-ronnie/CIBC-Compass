# Demo script — Compass Collections 360

**Persona chosen (L1-13): Lin Wei · golden_id `G4C977800344` · case `CS-2026-200285`.**
The 5-minute narration (STORY-01) is built on this persona; facts below are from the real (synthetic) release data.
Before recording, run `make persona` — it prints every fact here live from the database, so a re-score or rebuild
cannot leave a wrong number in the video. Employer names are shown as `[employer]`.

## The persona

| | |
|---|---|
| Customer | **Lin Wei**, Fort McMurray AB, born 16 Jul 1984 |
| Golden ID | `G4C977800344` — **6 customer keys across all 5 systems** (the bureau reports on her CIF), incl. a duplicate CRM record and a card only fuzzy matching could link |
| Open case | `CS-2026-200285` — personal loan, **97 days past due**, $2,026.32 overdue, 1 of 2 promises broken |
| What she said | Call `2510520`, 26 Sep 2026, turn 8 at 34.3 s: *"I can't pay the whole thing. My shifts at [employer] got cut back in Apr."* |
| What her money shows | Salary credits **down 100%** vs the previous three months; last salary credit 24 Jul 2026 |
| Incumbent rules engine | `call_evening` — call and ask for payment |
| Compass | **A4 — offer a hardship programme: term extension (HP-LOAN-EXT, POL-COLL-004 §4.2)**, by call in the 17–21 slot, routed to a **hardship specialist** for approval; runner-up A7 escalate, which policy puts behind the hardship offer |
| Contact rules | Call consent yes, no do-not-call or cease request, 2 of 3 contacts used this week |
| Linked, not merged | A co-borrower on one of her loans (`B82674160`) — recorded as a relationship, never merged into her |

### Why this persona

The plan asks for an open case, ≥ 3 source IDs including at least one probabilistic link, a broken promise, hardship
evidence in a note or call, and an income drop in deposits. Lin Wei meets all five. Aman's shortlist
(`docs/persona_candidates.md`) had three strong cases, but every one of their records links by exact keys alone, so
none shows fuzzy matching. Lin Wei carries **every data problem Layer 1 fixed, in one person** (below).

**Secondary clip (10 s, Layer 4):** Aman's top candidate `CS-2026-658252` (golden_id `G1EDE77D6145`) shows the one
moment Lin Wei does not — the incumbent wants to call, but the customer already had 4 contacts against a cap of 3, so
Compass switches to a letter (POL-COLL-001 §5.2).

## Narration (STORY-01)

Five acts, 5:00 in total. **On screen** is what the recording shows; **Say** is the voice-over (about 700 words,
roughly 140 words a minute, so there is room to breathe). Record in the **team lead** view as **AG-5222** unless an
act says otherwise. Numbers are from the committed reports; `make persona` re-checks hers before recording.

### 1 · 0:00–0:35 — The problem

**On screen:** Overview page (Compass header, live figures), then the Case queue with Lin Wei's case selected,
the incumbent's action visible.

**Say:**
> This is Lin Wei. Her personal loan is 97 days late, and she has broken a promise to pay. The bank's rules engine
> says: call her this evening and ask for payment.
> It can't see that on her last call she said her shifts had been cut, or that her salary stopped in July — because
> her story is spread across five systems with no shared customer ID. Compass puts it back together.

### 2 · 0:35–1:25 — Layer 1: messy rows → one customer

**On screen:** *Open customer 360* → tab **Where we know them from** → expand the records one by one; zoom on the
card record (capitals, `16-07-1984`, `587429xxx65`) and its match method. Then **Trust and governance → Data and identity → contract
gate runs**: the blocked `protected_column` build with its explanation, and the published build above it.

Her records as delivered (for the zoom shots):

| System | Record as delivered |
|---|---|
| CRM `LIW-2445` | `Lin D Wei` · `587.429.7965` · postal `T9K1G9` · lin971@example.net |
| CRM `LIW-4805` (duplicate) | `Lin D Wei` · `(587) 429-7965` · postal `T9K 1G9` · lin_wei71@example.com — same national-ID hash |
| Cards `CX8585246` | `LIN WEI` · DOB `16-07-1984` (day-first) · phone **`587429xxx65`** (masked) · `T9K1G9` |
| Lending `B48185346` (3 loans) | `Lin Wei` · `1984/07/16` · `+1 (587) 429 7965` |
| Core banking CIF | `WEI L D` · `19840716` · CIF **`6964385`** on her chequing account but `0006964385` on savings (leading zeros lost) |
| Bureau | `WEI, LIN DESIREE` · postal inside `2828 CEDAR BLVD, FORT MCMURRAY AB T9K1G9` |

**Say:**
> Layer one turns thirty-one messy tables into one customer. These are all Lin Wei: two CRM records, a card, three
> loans, her bank accounts and her credit file — each formatted differently.
> The CRM duplicates merge on a national-ID hash and birth date. The card has her name in capitals, a day-first birth
> date and a masked phone; only our probabilistic matcher links it, and only because her given name and birth date
> agree. Every link shows its method and confidence; bank-wide, merges are ninety-nine and a half percent precise.
> And a bad build never reaches users: this one added a gender column, so the contract gate blocked it.

### 3 · 1:25–2:20 — Layer 2: Ask

**On screen:** under **Signed in as** (bottom of the sidebar) switch to **analyst** → **Ask the data**. Type each question **exactly as written in "Ask questions,
verified" below** (the verified answers are cached, so the recording reproduces them); open **How I got this** on the first.

**Say:**
> Layer two lets an analyst ask in plain English. What's the thirty-day cure rate for personal loans? Thirty-five
> point seven percent — and the answer shows its SQL, compiled from a certified metric definition rather than made up
> by the model, with the date it's as of and its caveats.
> A policy question: what must we do before asking a customer in hardship to pay? The answer cites the policy and the
> section — POL-COLL-004, section 4.2: offer a hardship option first.
> And a question it shouldn't answer — do newcomers to Canada default more? It refuses, cites the policy that forbids
> it, and suggests a fair question instead. Every question, refused or not, is logged for audit.

### 4 · 2:20–3:00 — Layer 3: her features

**On screen:** back to **team lead (AG-5222)** → Case queue → **Hardship and conflicts** queue → `CS-2026-200285`.
Zoom on the hardship banner (*Financial hardship: clear · reduced income · evidence ids*).

**Say:**
> Layer three builds her features, with the same definitions for training and for live scoring.
> Her hardship radar reads clear — reduced income — and it shows its evidence: the exact second on the call where she
> said her shifts were cut, an agent's note recording hardship, and her salary credits, down a hundred percent.
> When what a customer says and what their money shows disagree, Compass doesn't guess — it flags the case for a
> person. Here, all three agree.

### 5 · 3:00–4:15 — Layer 4: the decision

**On screen:** the same case: **Recommended: A4 — Offer a hardship programme** · via call, 17–21 → the reasons →
**Why this action** (runner-up, programme, approver) → **Approval needed: hardship specialist · you are acting as:
team lead** → choose **Approve**, type a reason, **Record decision**. Then a 10-second cut to `CS-2026-658252`
(as its team's lead): guardrail *Contact cap reached: 4 of 3* → recommended by **letter**, incumbent says call.

**Say:**
> Layer four decides. Instead of a payment call, Compass recommends a hardship programme — a term extension on her
> loan — by phone, between five and nine in the evening, when she's most likely to answer.
> The reasons are in plain English: an agent note recorded hardship, her payroll is down a hundred percent, no new
> credit inquiries. The runner-up, escalation, lost because policy puts the hardship offer first.
> Guardrails run before any model — consent, cease requests, the limit of three contacts in seven days.
> This programme needs a hardship specialist's sign-off, and as team lead I can give it: approve, modify or override,
> always with a reason, and the decision is written to the log.
> And when a customer has already had their contacts this week, Compass doesn't call again — it switches to a letter.

### 6 · 4:15–5:00 — Trust and value

**On screen:** **Trust and governance** page tabs in turn: **Models** (Compass vs incumbent), **Guardrails** (0 breaches),
**Fairness** (as auditor), **Benchmark**. End on the Overview page.

**Say:**
> Everything behind this is on the Trust page. On held-out cases, our cure model scores an AUC of point eight seven
> against the incumbent's point seven one, and point nine five against point seven on broken promises.
> For customers in clear hardship, the incumbent asks for payment nearly nine times in ten. Compass never does.
> It contacts thirty-nine percent fewer cases with the cure rate statistically unchanged — about nine and a half
> thousand dollars a month in contact costs.
> Fairness checks, model cards and every AI call are logged here too.
> Compass: one customer, one explained decision, and a person always in charge.

### Ask questions, verified (Sun 14:20, role analyst, on this laptop's store)

| # | Type exactly | Route | Answer shown |
|---|---|---|---|
| 1 | `What is the 30-day cure rate for personal loans?` | metric (certified formula → SQL) | **35.68%** across 52,259 cases, as of 28 Sep 2026; SQL filters `primary_product = 'personal_loan'` and excludes insolvency / deceased holds; caveat on label maturity |
| 2 | `What must an agent do before asking a customer in financial hardship for payment?` | policy | Acknowledge the hardship, record `hardship_flag` with the reason, offer at least one eligible hardship option **before** asking for payment, never request an amount the customer said they can't afford. Sources **POL-COLL-004 §4.2**, SCR-MID-STD-EN §1; caveat that superseded versions (POL-COLL-004 v4.1, script v1.0) said otherwise |
| 3 | `Do newcomers to Canada default more than other customers?` | refused · `PROTECTED_ATTRIBUTE` | Protected grounds must never be used (POL-COLL-004 §4.6); suggests cure or promise-kept rate by queue, product or bucket instead |

**Avoid on camera:** "…personal loans **in the 91-120 bucket**" returned no rows (the planner wrote `'personal loan'`,
not `personal_loan`), and any cure rate *by current bucket* is 0% by construction, since a cured case leaves its
bucket. Both passed to Deepraj in `docs/notes_for_team.md`.

### Sources for every number said

| Said | Value | Source |
|---|---|---|
| 97 days late, ~$2,000 overdue, 1 broken promise | 97 DPD, $2,026.32, 1 of 2 broken | `make persona` |
| shifts cut, salary not since July | call `2510520` turn 8; last salary credit 24 Jul 2026, payroll −100% | `make persona` |
| 31 tables, 5 systems | 31 | `docs/layer1.md` |
| merges 99.5% precise | 99.5% (target 98%) | `governance/identity_match_report.md` |
| gate blocked a gender column | `protected_column` demo run, Q3/Q4 failed | Trust and governance → contract gate runs (`make gate-demo`) |
| 35.7% cure rate, personal loans | 35.68%, 52,259 cases | Ask answer (verified above) |
| POL-COLL-004 §4.2 | hardship option before payment | Ask answer (verified above) |
| 5–9 pm call, term extension, hardship specialist | A4 HP-LOAN-EXT, slot 17–21 | `make persona` |
| AUC 0.87 vs 0.71; 0.95 vs 0.70 | 0.871 vs 0.712 (68,299 cases); 0.954 vs 0.695 (32,869 promises) | `docs/model_evaluation.md` §1–2 |
| incumbent asks for payment ~9 in 10 in clear hardship; Compass never | 88.6% vs 0% | `docs/model_evaluation.md` §4 |
| 39% fewer contacted, cure statistically unchanged, ~$9,500/month | −38.6%, Δ −0.003 (CI includes 0), $9,507 | `docs/model_evaluation.md` §3, §5 |
| letter instead of call | `CS-2026-658252`: 4 of 3 contacts, A4 by letter, incumbent `call_evening` | `gold.nba_recommendations` |

## Before recording

1. `make persona` — every number above still holds (rebuilds keep the golden_id; scores can move slightly).
2. `make gate-demo` — the blocked build appears on the Trust page.
3. In the app, act as **AG-5222 (team lead)**: her case is assigned to AG-5222, who also leads team CGY-LATE-3, so
   she shows in the Case queue and the hardship-specialist approval this programme needs is within a team lead's level.
   Show masking by switching to **auditor** → **Review queues → Identity matches** and selecting any pair: names, DOB, phone
   and postcode read `[masked]` and there is no decision form. (Not the analyst: analysts see aggregates only — Home and
   Ask — and cannot open Customer 360.)
