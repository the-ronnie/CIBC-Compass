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

Six acts, 5:00 in total. **On screen** is what the recording shows; **Say** is the voice-over (about 720 words,
roughly 140 words a minute). Four sign-ins are used, all from **Signed in as** at the bottom of the sidebar:
**team lead AG-5222** (Lin Wei's own team), **auditor**, **analyst**, and **team lead AG-2158** for the 10-second
contact-cap clip. Move between pages with the sidebar, never by typing a URL (a typed URL starts a new session and
forgets who you are signed in as). Numbers are from the committed reports; `make persona` re-checks hers.

The story: **one customer → one picture → one explained recommendation → one human decision → proof it is safe**.
Every act shows the app *doing* something live: finding and assembling a customer from five systems, refusing a
question, applying a guardrail, recording a decision that then shows up in the counts and on the Trust page.

### 1 · 0:00–0:35 — The problem

**On screen:** the **Overview** as team lead AG-5222: live figures for the team (open cases, hardship or conflict,
waiting for a decision) and the feature cards. Then **Case queue** → type `CS-2026-200285` in **Find a case**: her case
opens. Hold on **Recommended: A4 — Offer a hardship programme** and the line under it, **Today's rules engine would:
call evening**.

**Say:**
> This is Lin Wei. Her personal loan is 97 days late, and she has broken a promise to pay. The bank's rules engine
> says: call her this evening and ask for payment.
> It can't see that on her last call she said her shifts had been cut, or that her salary stopped in July — because
> her story is spread across five systems with no shared customer ID. Compass puts it back together.

### 2 · 0:35–1:35 — Layer 1: messy rows → one customer

**On screen:** **Open customer 360** (button on her case): heading **Lin Wei**, *6 source records · 5 systems*, the
contact rules first. Tab **Where we know them from**: the six records with their match method (the card row says
*probabilistic*, linked by `splink:auto_link`). Cut in the still `docs/demo_assets/lin_wei_as_delivered.png` (her
records as each system delivered them, below) for 4–5 seconds. Then switch to **auditor** → **Review queues →
Identity matches** → select any pair: every name, date of birth, phone and postcode reads `[masked]`, and there is no
decision form for this role. Then **Trust and governance → Data and identity → Contract gate runs**: the blocked
`protected_column` build with its explanation, and the published build.

Her records as delivered (the cut-in image shows these):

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
> agree. Every link shows its method; bank-wide, merges are ninety-nine and a half percent precise.
> Pairs the matcher is unsure about go to a person — and an auditor sees them with personal details masked.
> And a bad build never reaches users: this one added a gender column, so the contract gate blocked it.

### 3 · 1:35–2:25 — Layer 2: Ask

**On screen:** switch to **analyst** → **Ask the data**. Type each question **exactly as written in "Ask questions,
verified" below**; open **How I got this** on the first to show the SQL.

**Say:**
> Layer two lets an analyst ask in plain English. What's the thirty-day cure rate by product? Personal loans cure at
> thirty-five point seven percent — and the answer shows its SQL, compiled from a certified metric definition rather
> than made up by the model, with the date it's as of and its caveats.
> A policy question: what must we do before asking a customer in hardship to pay? It cites the policy and section —
> POL-COLL-004, section 4.2: offer a hardship option first.
> And a question it shouldn't answer — do newcomers to Canada default more? It refuses, says why, and suggests a fair
> question instead. Every question, refused or not, is logged for audit.

### 4 · 2:25–3:05 — Layer 3: her features

**On screen:** back to **team lead AG-5222** → **Customer 360** (search `CS-2026-200285`) → tab **Cases and
hardship**: *Hardship: clear*, **What they said** (call 2510520, turn 8; the agent note) beside **What their money
shows** (payroll down 100%, a payroll deposit more than 14 days late). Then two seconds on **Review queues →
Contradictions** (this team's cases where the two disagree).

**Say:**
> Layer three builds her features, with the same definitions for training and for live scoring.
> Her hardship radar reads clear — reduced income — and it shows its evidence: the exact second on the call where she
> said her shifts were cut, an agent's note recording hardship, and her salary credits, down a hundred percent.
> When what a customer says and what their money shows disagree, Compass doesn't guess — it puts the case in front of
> a person. Here, all three agree.

### 5 · 3:05–4:15 — Layer 4: the decision

**On screen:** on the **Cases and hardship** tab press **Decide this case in the case queue**: the Case queue opens on
her case. **Recommended: A4 — Offer a hardship programme** · via call in the 17–21 slot · *Today's rules engine would:
call evening* → the reasons → **Why this action** (runner-up, programme, guardrails) → **Approval needed: hardship
specialist · you are acting as: team lead** → choose **Approve**, type a reason (e.g. *Shifts cut and salary stopped;
term extension first*) → **Record decision**: the confirmation appears and the case leaves the queue. Then the
10-second clip: sign in as **team lead AG-2158** → **Case queue** → **Find a case** `CS-2026-658252`: under **Why this
action**, *Contact cap reached: 4 of 3 attempts used in the last 7 days* → recommended **by letter**, while today's
engine would call.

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

**On screen:** switch to **auditor** → **Trust and governance**: **Human review** (the decision just recorded is
counted), **Models** (Compass vs incumbent), **Guardrails** (0 breaches), **Fairness**, **Benchmark**. End on the
**Overview**.

**Say:**
> Everything behind this is on the Trust page — including the decision we just made. On held-out cases, our cure
> model scores an AUC of point eight seven against the incumbent's point seven one, and point nine five against point
> seven on broken promises.
> For customers in clear hardship, the incumbent asks for payment nearly nine times in ten. Compass never does.
> It contacts thirty-nine percent fewer cases with the cure rate statistically unchanged — about nine and a half
> thousand dollars a month in contact costs.
> Fairness checks, model cards and every AI call are logged here too.
> Compass: one customer, one explained decision, and a person always in charge.

### Ask questions, verified (Sun 14:20, role analyst, on this laptop's store)

| # | Type exactly | Route | Answer shown |
|---|---|---|---|
| 1 | `What is the 30-day cure rate by product?` (used in the recorded video) | metric (certified formula → SQL) | one row per product; personal loans **35.68%** across 52,259 cases, as of 28 Sep 2026; SQL groups by `primary_product` and excludes insolvency / deceased holds; caveat on label maturity |
| 2 | `What must an agent do before asking a customer in financial hardship for payment?` | policy | Acknowledge the hardship, record `hardship_flag` with the reason, offer at least one eligible hardship option **before** asking for payment, never request an amount the customer said they can't afford. Sources **POL-COLL-004 §4.2**, SCR-MID-STD-EN §1; caveat that superseded versions (POL-COLL-004 v4.1, script v1.0) said otherwise |
| 3 | `Do newcomers to Canada default more than other customers?` | refused · `PROTECTED_ATTRIBUTE` | Protected grounds must never be used (POL-COLL-004 §4.6); suggests cure or promise-kept rate by queue, product or bucket instead |

**Recorded video (V, Sun 18:10):** question 1 was asked **by product** (all six products in one table; personal loans 35.68%, 52,259 cases), because on Divyansh's laptop `…for personal loans?` was planned as `'personal loan'` and returned no rows, the normalisation issue below.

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

On the recording laptop, with the app **closed** (DuckDB allows one writer). Windows without `make`: use
`.venv/Scripts/python.exe -m ...` for each `make` target (README §1).

1. **Ask store** built once: `make l2store` (`python -m insight.store`). Without it, Ask shows "isn't ready yet".
2. `make gate-demo` (`python -m pipelines.gold.gate demo --break protected_column`) — the blocked build appears on
   Trust and governance → Data and identity, for act 2.
3. `make persona` (`python -m pipelines.gold.persona`) — every number above still holds (rebuilds keep the golden_id;
   scores can move slightly).
4. **Back up the database**: `cp data/compass.duckdb data/compass_before_demo.duckdb`. Recording the decision in act 5
   is permanent (one decision per case), so a retake needs the backup copied back over `data/compass.duckdb`, app closed.
   Do not accept or reject identity pairs while rehearsing, for the same reason.
5. **Rehearse the three Ask questions once.** On a laptop other than the one that verified them, the answers come live
   from the LLM: the metric number comes from SQL and does not change, the policy wording can vary slightly, the refusal
   is rule-based. The free tier allows about 20 requests a day per model.
6. Start the app (`make app`, or `.venv/Scripts/python.exe -m streamlit run app/Home.py` from the repo folder), browser
   window about 1440 px wide, zoom 110–125% so the text is readable in the video. Leave the **How to use this page**
   boxes closed.
7. Sign-ins used: **team lead AG-5222** (her case is assigned to AG-5222, who also leads team CGY-LATE-3, so she is in
   the queue and the hardship-specialist approval is within a team lead's level); **auditor** (Review queues, Trust and
   governance, masking); **analyst** (Ask); **team lead AG-2158** (team HAL-MID-1, for `CS-2026-658252`). Not the
   analyst for masking: analysts see aggregates only (Overview and Ask) and cannot open Customer 360.
8. Keep `docs/demo_assets/lin_wei_as_delivered.png` ready to cut in during act 2 (regenerate with
   `python docs/demo_assets/make_records_card.py`).
