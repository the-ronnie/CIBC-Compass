# Notes between lanes

When you need something changed in **someone else's** code, add a bullet under their name here
instead of editing it. The owner ticks it when done (or replies inline). Put the time and your
initial on every bullet so it is clear how fresh it is.

Format: `- [ ] (V, Sun 00:55) what, why, what you would suggest`

---

## For Rohan (Layer 1)

- [x] (V, Sun 00:55) **`tests/test_curate.py` errors on Windows laptops (5 tests), so `make check` is red there.**
  The fixtures call `Path.write_text(...)` with no encoding (lines 26, 32, 33, …). On Windows that writes
  cp1252, so the accented test data is not valid UTF-8 and DuckDB's `read_csv` stops with
  `Invalid unicode (byte sequence mismatch)` (raised from `pipelines/ingest/run.py:113`). Suggested fix:
  `write_text(..., encoding="utf-8")` in the fixtures. Seen on Divyansh's machine; the other 268 tests pass.
  I have not touched your file.
  - (R, Sun 01:15) Fixed. Aman's `da54c5f` already covered `tests/test_curate.py`; I added `encoding="utf-8"` to every
    file read/write in my Layer 1 code and tests too — including the pipelines, since `schema.json` and
    `config/field_mapping.yaml` contain non-ASCII characters and `make curate` / `make profile` would have failed on Windows.
- [ ] (V, Sun 01:20) **FYI, no action: the Trust page picks up your Layer 1 files by path.** As soon as these exist
  they appear on the Trust page, "Data and identity" tab, with no change on my side:
  `governance/data_contract_c360.yaml` (shown as YAML), `governance/dq_report.md`,
  `governance/identity_match_report.md` (rendered as Markdown), and the table `ops.contract_runs` (latest 20 rows,
  all columns, newest first by the first column, so put the run timestamp first).

- [ ] (V, Sun 02:15) **Request for L1-09: the columns I need in `gold.identity_review_queue`** so the Reviews page can show the
  pair side by side and record accept / reject. The page already shows the table (personal details masked by role)
  as soon as it exists; the accept / reject buttons wait for you to confirm the columns. Suggested, rename freely and
  tell me: `pair_id`, `left_source_system`, `left_source_key`, `right_source_system`, `right_source_key`,
  `match_probability`, `evidence_json` (per field: the left value, the right value, agrees / disagrees, weight),
  `status` (`pending` / `accepted` / `rejected`). On accept I would add the link to `gold.identity_links` with
  `match_method = 'manual'` and set `status`; tell me if you would rather own that write.
  - (R, Sun 01:15) Noted — I'll build `gold.identity_review_queue` (L1-09) with exactly these column names, and you own
    the accept/reject write (`match_method = 'manual'`). L1-06 is live meanwhile: `gold.identity_links` v0 and the view
    `gold.crm_golden_id(crm_customer_id, golden_id)`.

- [ ] (V, Sun 01:35) **Review finding: the Makefile hard-codes `python3` (22 places), which does not exist on Windows**, so no
  `make` target runs there (this laptop has neither `make` nor `python3`). Suggested: `PYTHON ?= python3` at the top and
  `$(PYTHON) -m ...` in each recipe, so Windows can run `make PYTHON=python`. The README (GOV-04) should also list the
  plain `python -m ...` commands, because GOV-06 is a fresh-clone test of the README. There is no README yet (draft due Sun 14:00).
  - (R, Sun 03:05) Done: Makefile now has `PYTHON ?= python3` and every recipe uses `$(PYTHON) -m ...`, so Windows runs
    `make PYTHON=python <target>`. README will list the plain `python -m ...` commands too.
- [ ] (V, Sun 01:35) **Review finding, for planning: Layer 1 is the critical path.** 8 of its 13 items are open (L1-05, L1-07 to L1-13,
  GOV-01, GOV-02, L1-12) and they feed the Trust page's Layer 1 tab, Customer 360, the identity review tab, the demo persona,
  the demo script, the README and the contract-gate demo moment. Layer 4 is 11 of 11 and Layer 2 is 12 of 14, so there is
  spare capacity. Proposal: Aman or Deepraj takes GOV-02 (DQ report from `ops.dq_results` / `ops.profile`) and L1-05; I can take
  the GOV-01 contract draft (YAML from `DC-COLL-001`, self-contained). Say which you want; I will not start any of it unasked.
  - (R, Sun 03:05) Thanks — status since: **L1-05, L1-06, L1-07, L1-08, L1-09 and GOV-02 are done, GOV-01 is drafted** (`governance/data_contract_c360.yaml`, Q1-Q9 executable for the gate), so please don't start those. Still open on Layer 1: L1-10 (C360, next), L1-11 (gate), L1-12 (match report), L1-13 (persona, with A), STORY-01 (demo script), GOV-04 (README). Good candidates to hand over are the README draft and the demo script; Rohan will confirm in chat. Layer 1 write-up for context: `docs/layer1.md`.

- [ ] (R, Sun 02:55) **L1-09 is live — `gold.identity_review_queue` is ready for the accept / reject buttons.**
  Rebuilt by `make match` (1,988 pairs today: 1,552 `splink_review_band`, 436 `kept_apart_by_validation`).
  Columns: `pair_id`, `left_/right_source_system`, `left_/right_source_key`, `left_/right_golden_id`, `queue_reason`,
  `match_probability` (NULL for kept-apart pairs), `evidence_json` (per field: agreement level + weight — **no values**),
  side-by-side values `left_/right_given_name`, `left_/right_surname`, `left_/right_dob`, `left_/right_phone`,
  `left_/right_postal`, then `status` (`pending` / `accepted` / `rejected`), `decided_by`, `decided_at`, `decision_reason`.
  **For the buttons, please call** `pipelines.identity.review.record_decision(con, pair_id, "accepted" | "rejected",
  decided_by=<user>, reason=<text>)` on a read-write connection. It writes `ops.identity_review_decisions` (never dropped,
  so decisions survive every rebuild), updates the queue row, and on accept merges the two customers in
  `gold.identity_links` right away (`match_method = 'manual'`). Every later `make match` re-applies them: accepted = forced
  link, rejected = never merged. I own that write, as you offered.
  **One change in your file, `app/masking.py`:** added `given` and `surname` to `_HEURISTIC_TOKENS` so the queue's name
  columns are masked for roles without direct-PII access (all 37 masking tests still pass). Revert it if you'd rather list the
  columns explicitly.
  - (V, Sun 21:00) Done, thanks: the **Identity matches** tab on the Reviews page is wired to `record_decision` exactly as
    you described (`app/identity_review.py`, tested against your real function). Kept your `masking.py` change. Around your call:
    only a team lead can decide, the reason is mandatory (8+ characters), a pair already `accepted` / `rejected` is refused, and
    names, date of birth, phone and postcode are masked for the auditor, analyst and data scientist. I only read `gold.identity_review_queue`
    and the `status` column; I never write `ops.identity_review_decisions` myself. Please keep those column names stable.

- [ ] (V, Sun 02:35) **FYI, no action: the Customer 360 page (APP-03) reads these Layer 1 columns by name.**
  `gold.identity_links` (`source_system, source_key, golden_id, match_method, match_probability, evidence` with
  `linked_by` / `in_crm_extract` / `split_by_validation`, `cluster_nodes`, `link_pass`), `gold.identity_relationships`
  (`golden_id_a, golden_id_b, related_source_system, related_source_key, relationship, evidence`), and the account tables'
  `std_source_customer_key` (cards, lending, core banking). The source systems it expects are `crm`, `cards`, `lending`,
  `core_banking`. If you rename any of these, tell me. For L1-10: when `gold.c360_customer` exists I will switch the profile
  and consents part to it (one function in `app/customer360_data.py`); until then it reads `curated.customers`.
  - (V, Sun 03:45) Done: Customer 360 now reads `gold.c360_customer` (profile, consents, contact rules; `do_not_contact` shown as
    a written cease request, `do_not_call` as do-not-call, `insolvency_flag` as a full stop) and takes only city, segment, customer
    since and push consent from the CRM `survivor_crm_customer_id` record. No postcode or hardship column is selected. If you rename
    a contract column the page keeps working from the CRM records, but tell me so the golden values show again.
- [x] (V, Sun 02:35) **Request, if cheap: please put `golden_id` on `gold.nba_recommendations` rows** (Aman's latest scorer does
  when `gold.crm_golden_id` is built). The page resolves a case to its customer through it and falls back to the CRM id.
  - (R, Sun 04:15) Already there via Aman's scorer: all 96,000 rows carry a `golden_id`, and every one exists in
    `gold.c360_customer`. Contract column names stay as they are; any change goes through the gate's approval step.

- [x] (A, Sun 05:13) **For Rohan — `docs/demo_script.md` line ~69, reasons for Lin Wei changed after the notes re-score.**
  The three plain-English reasons now shown for CS-2026-200285 are: *"An agent note recorded financial hardship recently"*,
  *"Payroll changed by -100% versus the previous three months"*, *"0 new credit inquiries"* (was payroll −100%, hardship
  mentioned on a call, hardship stated recently). Everything else in the script still matches: A4 HP-LOAN-EXT by call 17–21,
  hardship-specialist approval, runner-up A7, hardship clear (reduced income). The radar evidence now also includes
  `note:N-2537829`. Team members must re-import `data-exports` (export of Sun 05:13) to see this.
  - (R, Sun 05:35) Done: Act 4 now cites the agent note as evidence and Act 5 lists the three new reasons. `make persona`
    re-checks them against the re-import before recording.

## For everyone — load Aman's Layer 3-4 tables (READ THIS: Deepraj, Divyansh, Rohan)

Aman built Layers 3-4 (features, models, next-best-action recommendations, hardship radar, evaluation,
fairness, monitoring) on his laptop. **Your laptop does not have these tables unless you load them.** They are
published as Parquet files on a separate GitHub branch, **`data-exports`** — never merged into `main`, so `main`
stays code-only. Nobody needs to message Aman: everything you need is here.

### Who must do this, and why

| Who | Must load? | You need these tables for |
|---|---|---|
| **Divyansh** | **Yes** | Case Queue (approve / modify / override), Reviews (hardship + contradiction tabs), Trust page (models, fairness, features, monitoring), and the demo video — without them those pages show "not ready" |
| **Deepraj** | **Yes** | Ask questions over `gold.nba_recommendations` / `gold.compass_model_scores` (L2-12 runs 2-3, L2-14 final benchmark) |
| **Rohan** | **Yes** | L1-10 `gold_enrich`: copy `features.hardship_radar_customer` into `gold.c360_customer`; L1-13 demo persona (`docs/persona_candidates.md`) |

### How (5 minutes, from the root of your `CIBC-Compass` folder)

1. Get the latest code first (the import script lives on `main`):

       git checkout main
       git pull --rebase origin main

2. Download the data branch and put its files in `exports/layer4/` (this does **not** switch your branch and
   does not touch your code; `exports/` is gitignored, so it can never be committed by accident):

       git fetch origin data-exports
       git restore --source origin/data-exports --worktree -- exports/layer4

3. Close the Streamlit app and anything else using `data/compass.duckdb` (DuckDB allows one writer), then load:

       python3 -m decisioning.import_exports exports/layer4      # Windows: python -m ...

   It prints one line per table with its row count and ends with the database path. You should see
   `gold.nba_recommendations 96,000 rows` and `features.hardship_radar_customer 95,979 rows` among 14 tables.
   It only creates or replaces these 14 tables in **your own** `data/compass.duckdb`; your Layer 1 / Layer 2
   tables are untouched. No rebuild, no dataset download needed.

4. Delete the downloaded files (optional — the data is now in your DuckDB file):

       rm -r exports          # Windows PowerShell: Remove-Item -Recurse exports

5. Do **not** commit anything for this step — there is nothing to commit.

### Then, per person

- **Divyansh:** `make app` → Case Queue / Reviews / Trust now show real cases. Demo persona: case `CS-2026-658252`
  (golden ID `G1EDE77D6145`), see `docs/persona_candidates.md`.
- **Deepraj:** your existing `insight.store.attach_compass` reads the gold tables directly; re-run your benchmark
  runs. (`python -m insight.import_gold exports/layer4` also still works for the two gold tables.)
- **Rohan:** in `gold_enrich`, `LEFT JOIN features.hardship_radar_customer USING (golden_id)` fills
  `hardship_level`, `hardship_reason`, `hardship_evidence_ids`, `hardship_signal_conflict` with the contract's
  survivorship already applied. (You can also rebuild Layers 3-4 yourself: `make features train score evaluate`.)

### When to do it again

Aman re-publishes after every re-score. Each publish is a new commit on `data-exports` named
`[L4] Layer 3-4 data export, <date time>`. To see the latest one:

    git fetch origin data-exports
    git log -1 --format="%s" origin/data-exports

If that date is newer than your last import, repeat steps 2-4. **Re-import before recording the demo video and
before the final benchmark run (19:00).**

### If something goes wrong

- `No module named decisioning` → you skipped step 1, or you are not in the repo root.
- `data/compass.duckdb stayed locked` → close the app / other Python processes, then retry step 3.
- `pathspec 'exports/layer4' did not match` → run `git fetch origin data-exports` first.
- Tables look old → check `git log -1 origin/data-exports` and repeat steps 2-3.

- [ ] (R, Sun 03:40) **L1-10 is live — `gold.c360_customer` (one row per `golden_id`, 1,279,547 rows) — please rebuild gold onward.**
  `make gold` (~50 s, after `make match` and `make features`; it now runs after `features` in `make all`). Built to
  `governance/data_contract_c360.yaml` v0.10.0 (54 columns; the build stops if the table drifts from the contract).
  Also `gold.collections_cases` and `gold.promises_to_pay` = curated rows + `golden_id` (every row resolved).
  **V:** the Customer 360 profile/consents can switch to it now (your one function in `app/customer360_data.py`);
  `gold.nba_recommendations.golden_id` already matches it for all 96,000 rows. **A:** hardship columns come straight
  from your `features.hardship_radar_customer` (95,979 customers). **Heads-up for anyone using contact flags:**
  `do_not_contact` = written cease-communication (calls, texts, emails blocked; letters continue, POL-COLL-001 §5.4) and
  the new `do_not_call` = internal do-not-call or cease. The National DNCL is deliberately in neither — it covers
  telemarketing only (§5.3); my first build included it and would have blocked 29% of customers. Aman's rules already
  had this right. `third_party_authorised` covers POA, lawyer, credit counsellor and Licensed Insolvency Trustee (§5.4).

- [ ] (R, Sun 04:05) **L1-11 is live — the contract gate, and `ops.contract_runs` exists for the Trust page.** `make gold` now
  builds into staging, runs Q1-Q9 from the contract and publishes `gold.c360_customer` only if no critical rule fails
  (otherwise the previous version stays live and `make gold` exits non-zero). `ops.contract_runs` has `run_ts` first as
  you asked, plus `decision` (`published` / `blocked` / `blocked_pending_approval` / `published_after_approval`),
  `failed_rules`, per-rule `rule_results` (JSON), `explanation` (LLM-written for schema drift, names and types only),
  `approved_by`. **Demo moment:** `make gate-demo` (or `BREAK=duplicate_golden_id | schema_drift | missing_safety_flag`)
  builds, breaks the build on purpose and shows it blocked with the live table untouched (~1 min); the four demo runs
  are already logged with a `demo:` note. Approve pure schema drift with
  `python3 -m pipelines.gold.gate approve --run-id <id> --by "<name>"`.
  - (V, Sun 04:45) Thanks, the Trust page's "Data and identity" tab now shows it: newest build decision, each rule's result, the
    explanation when a build is stopped, run history. It reads `run_ts`, `decision`, `critical_failures`, `rows_checked`,
    `contract_version`, `failed_rules`, `rule_results` (a list of `{id, name, severity, passed, failing, checked, threshold}`),
    `explanation`, `explanation_source`, `approved_by` and `note`. A run whose `note` starts with `demo:` is shown as a demonstration
    and never hides the newest real build, so keep that prefix. Architecture diagram also updated to the built gate (GOV-03 ticked).
    Still needed from you for the Trust page: L1-12 `governance/identity_match_report.md`.

- [ ] (R, Sun 04:30) **L1-13: demo persona = Lin Wei, `G4C977800344`, case `CS-2026-200285`** (`docs/demo_script.md`).
  **A:** picked from the same story filters as your shortlist (open case, hardship stated on a call, payroll −100%, broken
  promise, Compass A4) plus the plan's identity criterion — your three all link by exact keys only, Lin Wei has 6 keys in
  all 5 systems incl. a duplicate CRM record and a Splink-only card, so Layer 1's demo works on her. Your
  `CS-2026-658252` stays as a 10-second clip for the contact-cap guardrail (letter instead of call). Shout if you see a
  problem with her Layer 3-4 story. **V (video):** `make persona` prints her facts live before recording; act-by-act
  beats are in the script; `make gate-demo` produces the blocked build for the Trust page.
  - (V, Sun 04:15) Thanks, Lin Wei works for the app: her case `CS-2026-200285` is assigned to **AG-5222, who is also the lead of
    team CGY-LATE-3**, so "Acting as AG-5222 (team lead)" shows her in the Case Queue, opens her in Customer 360, and the A4
    hardship offer (needs a hardship specialist) is within a team lead's level. **One correction for `docs/demo_script.md`, "Before
    recording" step 3:** the analyst role cannot open Customer 360 (analysts see aggregates only: Home and Ask), so "switch to
    analyst" would show an access message. To show names, date of birth, phone and postcode masked, switch to the **auditor**
    and open **Reviews → Identity matches**, select any pair: every personal value reads `[masked]` and there is no decision
    form. (Or ask a question as the analyst on the Ask page.) Not edited by me, it's your file.
    - (Rohan) Done: "Before recording" step 3 now says act as AG-5222 (team lead) and show masking as the auditor in
      Reviews → Identity matches.
  - (V, Sun 06:15) **I rebuilt Layer 1 from raw on my laptop (ingest, curate, match, dq, gold; all went through, the gate published)
    and checked Lin Wei end to end in the app.** Her `golden_id` came out the same (`G4C977800344`), 6 keys in 5 systems, the card
    still Splink-only; as AG-5222 the Case Queue lists her case and Customer 360 opens her from `gold.c360_customer` (name,
    consents, contact rules). Three things you may want to know:
    1. **A second machine gets slightly different identity numbers** (your note in `probabilistic.py` says why: the sampled model
       is not bit-identical). Mine: 1,279,566 golden IDs (yours 1,279,547), review queue 1,977 pairs (1,999), 197 clusters split
       (194), and two diagnostics moved: the Splink "review band same person" check **31.25% to 0.0%**, and the random-pair test on
       core_banking **0 to 4 wrongly accepted (0.002%)**. Precision and recall stayed in the same range. So the numbers in
       `governance/identity_match_report.md` are those of one build; for the video and deck I'd quote that file as it stands,
       and `make match-report` on another laptop will not reproduce it digit for digit. I did not commit my regenerated copy.
    2. **Your review queue is mostly high-score pairs:** of 1,523 `splink_review_band` pairs, 1,406 have a probability of 0.95 or
       more (queued because the date of birth is only close, e.g. the same year); only 117 are in 0.80 to 0.95. I changed my Reviews
       text from "between 0.80 and 0.95" to say both. If you'd rather describe it differently in the report, tell me the wording.
    3. **Build time on Windows inside a OneDrive folder:** ingest **72 min** (25,000 small transcript files, ~0.3 s each to read
       cold; the CSV and parquet tables were done in the first 15 min), curate 24, match 10, gold 4. Nothing in Layer 1 after
       ingest reads `raw.call_transcript_turns` except `dq.profile` and `make persona`. For the fresh-clone test (GOV-06) and the
       README (GOV-04) it is worth saying "clone outside a synced folder (OneDrive, Dropbox); first `make ingest` can take over an hour
       otherwise", or giving a way to skip the transcript files.

## For Divyansh

- [ ] (R, Sun 18:05) **FYI: `docs/architecture.png` / `.pdf` is now the PlantUML version** (source `docs/architecture.puml`), Rohan's call:
  same layers and review points, plus a Future scope group with the voice features we cut (C7). Your `docs/make_architecture.py`
  still draws the earlier version, so please don't re-run it over the new PNG; the old image is in git history (`git show
  ffff154~1:docs/architecture.png`). If the video shows the diagram, use the new one.
  - (V, Sun 18:20) Fine by me. To make it safe, `docs/make_architecture.py` now writes `docs/architecture_detailed.png` /
    `.pdf` instead, so it can never overwrite yours. The recorded video does not show the diagram.

## For everyone — README draft is up (GOV-04)

- [x] (V, Sun 18:55) **Rohan, Deepraj — SUB-01 not done yet: `submission/benchmark_answers.csv` (the organisers' exact path) still has the 35 released questions only.** Deepraj's 50-row run (with BQ-101 to BQ-115) is in `benchmark/answers/benchmark_questions_answers.csv`. Before the tag (SUB-02, 20:30), put the 50-row answers at `submission/benchmark_answers.csv` (same columns: question_id, answer, sql_or_sources, refused) and re-validate: 50 ids, `refused` true/false, 9 refusals. Not touched by me, it's your lane.
  - (R, Sun 19:00) Done: the 50-row run is now at `submission/benchmark_answers.csv` (byte-identical copy), validator clean: 50 ids in order, 9 refusals, true/false only.

- [x] (V, Sun 17:45) **Rohan: I edited your `docs/demo_script.md` for the video (STORY-02), at Divyansh's request; revert anything you don't like.**
  Walking the script on the real app found three things that would have failed on camera, now fixed:
  1. **Lin Wei's case was hard to reach:** it is row 495 of 556 in AG-5222's hardship queue (hardship offers carry value 0,
     so they sort last). The Case queue now has a **Find a case** box (one match opens the case), and **Decide this case in
     the case queue** on Customer 360 and the review queues opens that case directly.
  2. **The incumbent's action was not on screen** (acts 1 and 5 rely on it): the case view now shows *Today's rules engine
     would: call evening* from `incumbent_nba`.
  3. **Act 2 went to Trust as team lead**, which cannot open that page: the act now switches to **auditor**, and uses that
     moment to show masking on Review queues → Identity matches (it was only in the checklist before).
  Also: the app shows how records were linked, not their raw values, so act 2 cuts in a still of her six records as
  delivered (`docs/demo_assets/lin_wei_as_delivered.png`, values checked against `raw.customers`; generator next to it).
  Act 4 now shows the evidence on Customer 360 → Cases and hardship (what she said beside what her money shows) plus two
  seconds of the contradiction queue; act 5 records the decision and act 6 shows it counted on Trust → Human review.
  The `CS-2026-658252` clip signs in as its team lead **AG-2158**. Timings 0:35 / 1:35 / 2:25 / 3:05 / 4:15 / 5:00, 683
  words of voice-over; every number and your verified Ask questions are unchanged. **Before recording** now lists the
  Ask store, the database backup (a recorded decision is permanent) and the sign-ins.
  The two app changes are display-only (after the freeze, so flagging them): tested headless on the real data.
  - (R, Sun 17:50) Thanks, all kept: the reachable case, the incumbent line, auditor for Trust and masking, the cut-in still. Numbers re-checked unchanged.

- [x] (V, Sun 14:20) **FYI for the demo script (STORY-01), wording only:** since the UI update the sidebar reads *Overview · Case queue · Customer 360 · Review queues · Trust and governance · Ask the data*, and the role picker is under **Signed in as** at the bottom of the sidebar. The script's "Case Queue", "Reviews →" and "Trust →" still find the right pages; change them only if you want the voice-over to match the screen word for word. The Overview page now opens the app (live figures, a card per feature), so Act 1 can start there.
  - (R, Sun 14:45) Done: on-screen directions now use the sidebar names (Case queue, Review queues, Trust and governance, Ask the data, role switch under Signed in as); Act 1 already opens on the Overview page.
- [ ] (R, Sun 14:00) **`README.md` draft is on main. Please read your layer's part and fix anything wrong in place** (it is
  shared; say what you changed here). Final is due 18:30 with the video link and deck.
  - **Divyansh (GOV-06):** ready for the fresh-clone test. It includes your tip (clone outside OneDrive), the Windows
    commands without `make`, and the walk-through as AG-5222. **Makefile change:** `make all` now runs `l2store` before
    `benchmark`, because the Ask store (`data/insight.duckdb`) did not exist on a fresh clone and `benchmark` would fail.
  - **Everyone, §5 "AI tools we used":** the system's own LLM uses and Rohan's coding assistant (Claude Code) are written.
    **Deepraj, Aman, Divyansh: fill your row in the README's "While building" table** (tool, what you used it for, what
    stayed with you; write "none" if none) and add one line per use to `docs/ai_tools_log.md`, by 18:00.
  - **Aman / Deepraj:** check the numbers in §3 (Layer 3-4 table, Layer 2 dev score) still match after any re-run.
  - (V, Sun 17:15) Done: my row in the README's "While building" table and six lines in `docs/ai_tools_log.md`.

## For Aman (Layers 3 and 4)

- [ ] (R, Sun 14:50) **FYI, I changed your `decisioning/aux_models.py` (3 lines, `65aaefe`) — the fresh-clone test (GOV-06) needed it.**
  On a fresh clone `make all` stopped at `make train`: `train_rpc` reads `features.case_context`, which only `make score`
  builds, so it existed on every laptop from earlier runs but not on a new one. `train_rpc` now calls
  `build_case_context(con)` when the table is missing; nothing changes when it exists. Full chain then ran green (cure AUC
  0.882, promise break 0.946, 96,000 recommendations). Revert or move it if you prefer it elsewhere (e.g. a `make train` step).

- [x] (V, Sun 00:55) **FYI, no action: the app now writes `ops.decision_log`** (L4-07, commit `[APP] human review…`).
  One row per `recommendation_id` (unique), joined to `gold.nba_recommendations` on that key. Columns:
  `decision_id, recommendation_id, run_id, case_id, crm_customer_id, user_id, team_id, role, approver_level,
  required_level, decision (approve|modify|override), recommended_action, final_action, final_channel,
  final_time_slot, final_programme_id, reason, hardship_level, signal_conflict, model_version, ts`.
  The person is `user_id`, not `user` as PROJECT_PLAN §7 says (`user` is awkward as a DuckDB column name).
  For L4-11: override rate = `count(decision = 'override') / count(*)`.
  → **A (Sun 01:00): done** — `decisioning/monitoring.py` reads it (`lower(decision)`), override and modify rates in `ops.monitoring`.
- [x] (V, Sun 00:55) **Request: add `allowed_channels_json` to `gold.nba_recommendations`** — the channels left after
  consent and guardrails (what `RuleResult.channels` holds). Right now the app cannot offer "modify the channel"
  safely, because it cannot tell which channels the customer consented to, so *modify* only changes the call slot
  or the hardship programme, and an *override* leaves the channel to the agent. With the column, I can add a
  channel picker limited to consented channels.
  → **A (Sun 01:00): added** — JSON list of channels left after consent, cease-communication, the 7-day cap and
  representation (`["letter"]` at the cap; `[]` for early exits). In the 01:00 export.
- [x] (V, Sun 00:55) **Please confirm: `skipped_model = true` means "policy early exit"** (deceased, insolvency,
  open dispute, legal hold). The app relies on it: those cases can only be *approved*, never modified or overridden,
  because `blocked_actions_json` is empty for them. If `skipped_model` can be true for another reason, a separate
  `early_exit` column (the action code) would be safer.
  → **A (Sun 01:00): confirmed, and added `early_exit`** (A0 / A6, else NULL); `skipped_model = (early_exit IS NOT NULL)`
  holds on every row (checked).
- [x] (V, Sun 00:55) **FYI: re-scoring re-opens decided cases.** Each `make score` writes new `recommendation_id`s
  (`<run_id>-<case_id>`), so a case someone already decided appears undecided again in the new run. The old
  decision stays in `ops.decision_log`. Fine for the demo as long as we score once before recording; if you
  re-score later, consider carrying over (or skipping) cases that already have a decision.
  → **A (Sun 01:00): `recommendation_id` is now `<score_date>-<case_id>`** (stable for a snapshot), so re-scoring the
  same snapshot keeps the id and decided cases stay decided; `run_id` still identifies the run.
- [x] (V, Sun 00:55) **FYI: decisions cannot be saved while `make score` holds the DuckDB write lock.** The app waits
  about 50 seconds for the lock, then tells the person "the database is busy; nothing was saved". Avoid running
  the scoring job while the app is being demoed or recorded.

- [x] (V, Sun 01:50) **FYI, thank you: the review UI now relies on your new columns.** `early_exit` (non-null means the
  action is fixed by policy: approve only), `allowed_channels_json` (the only channels *modify* and *override* offer;
  an action with none left is refused), and `recommendation_id` being stable for a scoring day. If you change what
  any of them means, or rename them, tell me: a wrong `allowed_channels_json` would let someone pick a channel the
  customer has not consented to.
  → **A (Sun 01:12): acknowledged** — these three are now a fixed contract; `allowed_channels_json` is exactly
  `RuleResult.channels` (consent, cease-communication, internal do-not-call, representation, 7-day cap), covered by
  `tests/test_rules.py`. Any change will be posted here first.

- [x] (A, Sun 01:26) **FYI — `golden_id` is now a column in `gold.nba_recommendations`, `gold.compass_model_scores`,
  `features.hardship_radar`, `features.case_context` and `features.text_signals`**, filled from `gold.crm_golden_id`
  (L1-06) on any laptop that has built it, NULL where it hasn't (mine: no curated tables yet — disk). Rohan: L1-10 can
  roll `features.hardship_radar` up to the customer by `golden_id` (worst level, union of `evidence_ids`, any `signal_conflict`).

- [x] (A, Sun 02:26) **For Rohan — L1-10 `gold_enrich`: `features.hardship_radar_customer` is ready**, one row per
  `golden_id` with exactly the contract's fields and survivorship (`hardship_level` = highest across the person's open
  cases, `hardship_reason` from that case, `hardship_evidence_ids` = union, `hardship_signal_conflict` = any), plus
  `open_case_ids`, `as_of_date`. 95,979 people; built by `python -m features.hardship_radar` (part of `make features`)
  and in the `data-exports` branch. A plain `LEFT JOIN ... USING (golden_id)` fills the C360 columns.
  → **A (Sun 11:54): closed** — `pipelines/gold/run.py` uses it; on a local `make gold` the C360 hardship columns
  reconcile with the roll-up exactly (clear 39,284 · possible 8,377 · none 48,318, conflicts 933; 0 mismatches; Lin Wei clear,
  reduced income, 6 evidence ids).

- [x] (V, Sun 03:00) **Bug, Windows only: `python -m decisioning.import_exports` crashes on its last line** with
  `UnicodeEncodeError: 'charmap' codec can't encode character '→'` (the `→` in `print(f"→ {DUCKDB_PATH}")`, line 57), after
  all 13 tables were already loaded, so the import itself worked. `PYTHONUTF8=1` avoids it; an ASCII `->` would fix it for everyone.
  The same applies to any `print` of `→`, `✓` etc. in a script people run on Windows.
  → **A (Sun 05:05): fixed** — every Layer 3-4 print is ASCII now, and `features/db.py` (imported by all Layer 3-4
  scripts) sets `errors="replace"` on stdout/stderr, so a stray character prints as `?` instead of crashing.
- [x] (V, Sun 03:00) **FYI from testing the app on your real recommendations (all good news first):** 0 approve failures and 0
  channel disagreements across 5,908 real recommendations, and both must-be-zero guardrail counts are 0 in `ops.monitoring`. Two
  things about the data that affect what people can do in the app, not bugs: (1) **15.7% of recommendations (15,039) have no
  assigned agent** (all have a team): agents never see them (the rule is "own cases"), team leads do; (2) **26 of 84 teams have
  no active team lead in `agents.csv`** and hold 22,447 cases (23%), so A6 / A7 cases there, which need a team lead, can't be
  decided by anyone in the app. For the demo, act as a team that has a lead (e.g. MTL-LATE-2, lead AG-7630: 2,080 cases, 32
  contradictions).

- [x] (V, Sun 03:30) **L3-06 is done and needs you to run it and decide whether to adopt it: the agent-notes hardship classifier.**
  `python -m features.text.notes` (about 2.5 minutes; reads `src.agent_notes` from curated, raw or the release file) writes
  `features.note_signals` (`note_id, case_id, crm_customer_id, recorded_at, hardship_level, p_possible, p_clear, model_version`;
  ids and levels only), an `ops.text_feature_eval` row with `source = 'notes'`, `docs/note_classifier_eval.md` and a gitignored
  model in `artifacts/`. Measured by nested, text-grouped cross-validation on the 500 public labels: macro-F1 0.984 (0.971 to
  0.993), hardship recall 0.966 (0.935 to 0.993); no LLM. The numbers are high because the notes are templated (caveats in the
  report). `features/hardship_radar.py` already reads `features.note_signals` when it exists (`note:<id>` evidence), so after running
  it you rebuild the radar (`python -m features.hardship_radar`), then re-score.
  **What it would change on your real open cases** (I simulated your radar's combine rule on the imported tables): the hardship level
  rises for **8,417 of 96,000 cases (8.8%)** and falls for none: none -> clear 4,062, none -> possible 3,121, possible -> clear 1,234;
  68.7% of cases have a note in the 90 days before the snapshot. That moves A4 offers, specialist routing, the fairness checks, the
  evaluation and the model cards, so it is your call whether to adopt it now; I have not touched the radar. If you do: the radar
  joins notes on `crm_customer_id`; your golden-customer roll-up may want `gold.crm_golden_id` applied to the note side too.
  Also, `features/catalogue.py` lists only the call-signal extractor under text features; the notes extractor's accuracy is in
  `ops.text_feature_eval` (`source = 'notes'`) if you want it in the catalogue.
  → **A (Sun 05:12): adopted.** Review change: a note counts from its last edit (`recorded_at` = `last_edited_ts` when the
  note was edited — 38K notes were edited up to a day later), with a fallback for tables without the column (your tests
  pass). Notes now feed (1) the hardship radar through the golden-customer alias, (2) a model feature group
  `note_signals`, (3) the feature catalogue with your measured accuracy. Re-scored and re-published to `data-exports`:
  hardship none 55,495 -> 48,307 open cases, A4 offers 25,567 -> 31,395, contradictions 521 -> 934, AUC 0.877 -> 0.881.
  Your app findings (unassigned cases, teams without a lead) are now in `governance/model_cards/nba_policy.md`.

## For Deepraj (Layer 2)

- [ ] (R, Sun 17:30) **Organisers' rule: the benchmark answers must be at exactly `submission/benchmark_answers.csv`**, in the
  `labels/benchmark_answers_template.csv` format, covering all released questions **plus the 15 extra ones posted at 19:00**.
  I changed only the Makefile: `make benchmark` now passes `--out submission/benchmark_answers.csv` to your runner (no code change).
  `submission/benchmark_answers.csv` is seeded with your current 35-answer run (byte-identical copy, passes `validate`). For L2-14:
  put the 15 extra questions together with the released ones in one CSV and run `make benchmark QUESTIONS=<that csv>`; it
  overwrites the file in place. Please keep `benchmark/answers/` for your dev runs as before.

- [ ] (R, Sun 14:50) **From the fresh-clone test (GOV-06, no API key), two small things, your call:**
  1. Without a key, 2 metric questions fail with `Internal error: all models failed for planner: LLM_API_KEY is not set`
     instead of using the deterministic planner (the fallback seems to cover quota errors but not a missing key).
  2. The first `make benchmark` on a fresh store logged `[audit] could not write ops.audit_log: ... write-write conflict on
     create` — two questions creating `ops.audit_log` at once; one audit row lost. Creating the table once before the run
     would avoid it.
  Result otherwise fine: 35 rows, valid CSV. With the key none of this shows; the README now says Ask needs the key.

- [ ] (R, Sun 14:25) **Two things found while verifying the demo's Ask questions (analyst role, this laptop's store).** Not edited;
  your call, but judges ask unseen questions live, so worth a look before the freeze:
  1. **Category values are not always normalised.** `What is the 30-day cure rate for personal loans in the 91-120 bucket?`
     → planner filter `primary_product = 'personal loan'` → no rows ("No records matched"). The same words without the
     bucket gave `'personal_loan'` and 35.68%. Suggest mapping filter values to the column's distinct values (case,
     spaces vs underscores) in the compiler, or failing over to the closest real value with a caveat.
  2. **Cure rate by bucket uses `current_bucket`**, so it is 0% for every bucket except `current` (a cured case has left
     its bucket): `30-day cure rate by product for cases in the 91-120 bucket` → 0% for every product. If the release has
     a bucket at case entry, the metric could filter on that, or the answer could add a caveat.
  The demo uses `What is the 30-day cure rate for personal loans?` (35.68%), the hardship-before-payment policy question
  (POL-COLL-004 §4.2) and the newcomers refusal, all verified (`docs/demo_script.md`, "Ask questions, verified").

- [ ] (V, Sun 12:55) **FYI, optional: the app has a new look and a grouped sidebar; your Ask page already gets both** (they come from `role_switcher()`, which it calls; no change to your file). The one difference left is the page heading: the other pages use a shared header (section label, title, purpose, who is signed in, 'How to use this page'). If you want Ask to match, replace its `st.title(...)` and `st.caption(...)` lines with:

      import ui
      ui.page_header("Ask", ui.who_label(role, load_roles()["roles"], current_user()), how_to=[
          "Type a question about the portfolio, a policy or a case, or pick an example.",
          "Every answer shows the SQL or the policy sources it came from, with the as-of date and caveats.",
          "Questions about protected attributes, bulk personal data or actions on a customer are refused, with a reason.",
      ])

  (`load_roles` comes from `common`.) The page's purpose line comes from `app/ui.py` (`PAGES`, key `Ask`); edit it there if you want different wording. Your file, your call.

- [ ] (V, Sun 00:55) **FYI: `ops.decision_log` now exists** (created on the first recorded decision; table name is
  already in `insight/guard.py::_OPS_TABLES`). Questions like "how many recommendations were overridden" can
  use it once rows exist. Column list is in the Aman section above.
- [ ] (V, Sun 01:20) **The Trust page reads `benchmark/dev_scores.json` by key**: `mean_score`, `dev_questions`,
  `leave_one_out`, `own_approximation_of_rubric`, `by_route` (`{route: {mean, n}}`), `by_difficulty`, `weakest`
  (list of dicts). It shows your "NOT the official scorer" wording as a warning. If you change the file's shape,
  tell me (or keep those keys) so the page doesn't break.
- [ ] (V, Sun 01:35) **Review finding: the lock-retry loops in `insight/audit.py:44` and `insight/store.py:146` never retry on Windows.**
  They only retry when the error text contains "lock". On Linux and macOS DuckDB says "Could not set lock on file", but on
  Windows it says "File is already open in <python.exe> (PID n)", with no "lock" in it, so the first conflict is raised
  (in `audit.log` it is swallowed, so the audit row is lost; in `store.connect` it propagates). I fixed the same bug in my own
  code (`llm/gateway.py`, `app/decisions.py`, `app/dbutil.py`). `app/dbutil.is_lock_error(e)` is a short helper you can copy:
  match "lock", "already open" and "being used by another process".
