# Demo persona candidates (L1-13 input from Layers 3–4)

> **Decision (R, Sun 04:30):** primary persona is **Lin Wei — `G4C977800344`, case `CS-2026-200285`** (see `docs/demo_script.md`):
> same story criteria as below, plus 6 keys across all 5 systems incl. a duplicate CRM record and a card linked only by Splink.
> The three cases below all link by exact keys alone. **#1 below is kept as a 10-second secondary clip** for the contact-cap guardrail.

Shortlisted by Aman from `gold.nba_recommendations` × `features.hardship_radar` (Sun 4 Oct, 00:55):
open case · hardship **stated on a call** (with the exact turn) · income drop in salary credits · broken promises ·
Compass recommends a hardship programme. **Rohan:** pick the one with ≥ 3 source IDs including a probabilistic
link in `gold.identity_links`, then write its `golden_id` into `docs/demo_script.md`.

Golden IDs from `gold.identity_links` v1 (L1-08), checked Sun 02:25 after the rebuild on curated data. Re-check after any re-score: `python -m decisioning.score` (the case ids are stable; the numbers may move slightly).

## 1. CS-2026-658252 · CRM JOK-4392 · golden_id G1EDE77D6145 (4 linked source records) · card — **recommended for the demo**

- **What the customer said** — call `6010517`, 25 Sep 2026, turn 13 at 52.9 s: *"I can't pay the whole thing. I've
  been off work sick since Jun."* → hardship **clear**, reason illness.
- **What their money shows** — payroll down 100% vs the previous three months (salary credits); revolving credit 80% used.
- **Case** — 81 days past due, $6,213.72 overdue, 2 promises broken, 2 accounts in the case.
- **Incumbent rules engine says:** `call_evening` — but the customer has already had **4 contact attempts in the
  last 7 days against a cap of 3** (POL-COLL-001 §5.2).
- **Compass says:** A4 — *Reduced interest rate (HP-CARD-RATE, POL-COLL-004 §4.2)*, **by letter** because the
  contact cap is reached; agent-level approval; runner-up A7 escalate, which policy puts behind the hardship offer.
- **Demo moments:** hardship radar with the exact call turn · contradiction-free (text and income agree) ·
  guardrail blocks the call the incumbent wanted · plain-English reasons · agent approves / modifies.

## 2. CS-2026-162065 · CRM RAD-5125 · golden_id GA710126B012 (4 linked source records) · overdraft

- Call `2510758`, 24 Sep 2026, turn 8 at 83.0 s: *"I'm not able to pay that right now. I lost my overtime at
  [employer], so I'm making less now."* → hardship clear, reduced income.
- Payroll −33%; 43 days past due; $5,246.45 overdue; 1 broken promise.
- Incumbent: `call_evening` (ask for payment). Compass: A4 *Overdraft repayment plan (HP-OD-REPAY)* by call in the
  17–21 slot, agent approval; runner-up A2 call.

## 3. CS-2026-389110 · CRM SHG-6850 · golden_id G032B575E119 (5 linked source records) · mortgage

- Call `5010870`, 11 Sep 2026, turn 13 at 50.1 s: *"Honestly, I can't afford that amount. I was laid off from
  [employer] in Jun."* → hardship clear, job loss.
- Payroll −100%; 102 days past due; $8,061.80 overdue; 2 broken promises.
- Compass: A4 *Term extension (HP-LOAN-EXT)* — needs a **hardship specialist** (approver level) and income evidence;
  runner-up A7 escalate. Shows the approver-level routing.

Employer names are replaced with `[employer]` here; the app shows the masked transcript turn by role.
