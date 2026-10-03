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

## Act by act

### 1 · 0:00–0:30 — The problem
One customer, five systems, no shared ID. Lin Wei's loan is 97 days late; the incumbent engine says "call her this
evening and ask for payment". It cannot see that she told an agent her shifts were cut, or that her pay stopped in July.

### 2 · 0:30–1:15 — Layer 1: messy rows → one customer
Show her records from all five systems side by side (Customer 360 → *Where we know them from*):

| System | Record as delivered |
|---|---|
| CRM `LIW-2445` | `Lin D Wei` · `587.429.7965` · postal `T9K1G9` · lin971@example.net |
| CRM `LIW-4805` (duplicate) | `Lin D Wei` · `(587) 429-7965` · postal `T9K 1G9` · lin_wei71@example.com — same national-ID hash |
| Cards `CX8585246` | `LIN WEI` · DOB `16-07-1984` (day-first) · phone **`587429xxx65`** (masked) · `T9K1G9` |
| Lending `B48185346` (3 loans) | `Lin Wei` · `1984/07/16` · `+1 (587) 429 7965` |
| Core banking CIF | `WEI L D` · `19840716` · CIF **`6964385`** on her chequing account but `0006964385` on savings (leading zeros lost) |
| Bureau | `WEI, LIN DESIREE` · postal inside `2828 CEDAR BLVD, FORT MCMURRAY AB T9K1G9` |

Beats: the two CRM records merge on the national-ID hash *and* matching DOB; the card links **only through Splink**
(name in capitals, day-first DOB, masked phone) — and only because given name and DOB also agree; the CIF zeros
are restored, which is what lets the bureau join. Match confidence per record is on screen. Then the guardrail
behind it: `make gate-demo` — a build with a `gender_code` column is **blocked** by the contract gate and the live
table is untouched (Trust page → contract runs, with the LLM's explanation).

### 3 · 1:15–2:15 — Layer 2: Ask (verify each live in STORY-01)
- Analyst question with SQL shown, e.g. the 30-day cure rate for personal loans in the 91–120 bucket.
- Policy question with citation, e.g. what policy requires before asking a customer in hardship for payment
  (expected: POL-COLL-004 §4.2).
- Out-of-scope question refused, e.g. a question about newcomers or gender — refused with a reason and a safe alternative.

### 4 · 2:15–3:00 — Layer 3: her features
Hardship radar = **clear (reduced income)** with the exact call turn (26 Sep, 34.3 s), an agent note recording
hardship (`note:N-2537829`, from the notes classifier) **and** the income evidence (salary credits −100%, deposit
account `CHQ-343905`) — what she said, what the agent wrote and what her money shows agree, so no contradiction flag. One broken promise; 97 DPD. Features come from the same definition offline and online.

### 5 · 3:00–4:15 — Layer 4: the decision
Compass: offer the term-extension hardship programme by call, 17–21. Plain-English reasons on screen ("An agent note
recorded financial hardship recently", "Payroll changed by -100% versus the previous three months", "0 new credit
inquiries" — as of Aman's Sun 05:13 notes re-score); why the runner-up (escalate) lost — policy puts the
hardship offer first. The programme needs **hardship-specialist** approval, so a team lead decides: approve, modify or override
with a reason → written to `ops.decision_log`. Secondary clip: `CS-2026-658252`, contact cap
reached → letter instead of the incumbent's call.

### 6 · 4:15–5:00 — Trust and value (fill from the live Trust page in STORY-01)
Identity: auto-merge precision 99.5% (target 98%), recall 99.46% (`governance/identity_match_report.md`); data
quality: 41 checks, nothing silently dropped (`governance/dq_report.md`); contract gate runs; model evaluation vs the
incumbent on the hold-out, benchmark score, fairness check — numbers from `docs/model_evaluation.md`,
`governance/fairness_report.md` and the benchmark run.

## Before recording

1. `make persona` — every number above still holds (rebuilds keep the golden_id; scores can move slightly).
2. `make gate-demo` — the blocked build appears on the Trust page.
3. In the app, act as **AG-5222 (team lead)**: her case is assigned to AG-5222, who also leads team CGY-LATE-3, so
   she shows in the Case Queue and the hardship-specialist approval this programme needs is within a team lead's level.
   Show masking by switching to **auditor** → **Reviews → Identity matches** and selecting any pair: names, DOB, phone
   and postcode read `[masked]` and there is no decision form. (Not the analyst: analysts see aggregates only — Home and
   Ask — and cannot open Customer 360.)
