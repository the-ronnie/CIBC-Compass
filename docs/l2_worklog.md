# Layer 2 work log (Deepraj's lane)

Running notes on what was done, why, and what is next. Newest entries at the bottom. Facts only; every number comes from a file or command in the repo.

## Sun 4 Oct, early hours — build

- Data: release unzipped on this laptop (9.4 GB; zip deleted for disk). `make l2store` builds `data/insight.duckdb` (typed CSV cache + Parquet views). Not running `make ingest` here: disk is ~6 GB free.
- L2-06 SQL guard, L2-03 pre-check, L2-02 semantic layer + compiler (15 certified metrics), L2-04/05 router + planner + SQL writer with a verified query bank, L2-07 answerer with numbers-must-match-rows, L2-08 policy RAG, L2-09 case call search, L2-11 audit log, L2-10 drivers, L2-13 Ask page, L2-01 benchmark runner + dev scorer.
- Compiled SQL reproduces the organisers' dev gold numbers exactly on the 10 dev metric questions (no LLM involved).
- Own dev score 0.98 with leave-one-out (our approximation of the rubric, not the official scorer). Hidden-split answers are reviewed by hand, no gold available.

## Problems found and how they were handled

- **Gemini key leaked into error text** (key was in the request URL). Fixed in `llm/gateway.py` (key in a header, errors redacted). The key was echoed once in a tool output during debugging: consider rotating it after the hackathon.
- **Free-tier quota is ~20 requests/day per model** and shared by the team's project. `insight/llm_util.py` has a model fallback chain and a gitignored response cache (`data/llm_cache`). A paid key or billing would remove this risk before the 19:00 extra-questions run.
- **DuckDB single-writer lock** on `compass.duckdb` (LLM-call log, audit log, pipelines from several processes). Gateway and audit now wait for the lock; the query connection no longer attaches `compass` unless a gold table is needed.
- Simpson's paradox in the vulnerable-certified-agents question: overall certified agents look worse, but inside vulnerable and non-vulnerable strata the comparison differs. The SQL writer now returns strata for group comparisons.

## Next

- Run `benchmark/questions/own_questions.csv` (45 varied questions) to find crashes and bad refusals; fix generally, never per question.
- L2-12 runs 2 and 3 once Layer 4 gold tables are available here; L2-14 final run after the 19:00 release.

## Sun 4 Oct — hardening with 45 own questions (`benchmark/questions/own_questions.csv`)

Ran varied questions across all 15 metrics, long-tail SQL, policy (EN/FR), call summary, drivers and 8 refusal types. All 8 refusals fired correctly; policy answers cite the right sections. Problems found and fixed in general ways (no per-question code):

- Roll rate over dates with no snapshot returned "0%". Snapshots exist only at quarter-ends, so a no-match now says so and lists the available dates.
- String filters were case-sensitive (`SMS` vs `sms` returned NaN). Now case-insensitive.
- 12 of 45 summaries fell back to the template because the number check rejected spelled-out dates ("28 Sep 2026"). The check now ignores calendar dates; every other number must still appear in the result rows (down to 1 fallback).
- Drivers for cure rate no longer split by queue/bucket (current values after treatment, so circular); by-queue/bucket cure rates carry a warning.
- Fallback summaries print readable numbers (293,417 not 293417.0).
- Known gap: a "why did X spike" free-form SQL question hit a Binder error three times and was refused as `NO_ANSWER`. It is refused honestly, not guessed.

Dev score (own approximation, leave-one-out) stays 0.977 after the changes.

## Sun 4 Oct — LLM-outage safety net

Free-tier quota can run out during the 19:00 extra-questions run, so Layer 2 degrades instead of failing:

- `insight/planner_rules.py`: deterministic planner (metric synonyms, "by <dimension>", month / year / "N months to D" windows, roll-rate month-ends, champion vs challenger). Used only when the LLM planner raises.
- Keyword router fallback checks for a named certified metric first, then policy wording.
- Policy answers fall back to the best-matching excerpt with its citation; call summaries fall back to the customer's own turns.
- Measured with `LLM_API_KEY="" LLM_CACHE=off` and leave-one-out: own dev score 0.78 without any LLM vs 0.98 with it. Free-form SQL questions (e.g. BQ-006, BQ-010, BQ-030) cannot be served without the LLM and are refused, never guessed.
- The rules were written while looking at the dev questions, so the 10/10 on dev metric questions is optimistic for unseen phrasings.

## Sun 4 Oct — Layer 4 export handed to Aman

Layer 4 cannot be rebuilt on this laptop (full raw ingest needs ~10 GB; ~6 GB free). Handed off in the CHECKLIST hand-offs table: Aman exports `gold.nba_recommendations` and `gold.compass_model_scores` as Parquet; `python -m insight.import_gold <folder>` loads them here (a few MB). Until then only the fake-database test covers the Layer 4 read path. Benchmark runs 2-3 continue on what fits here.

## Sun 4 Oct — benchmark run 2

Dev score (own approximation, leave-one-out) 0.905 on the first rerun and 0.969 on the next; every certified-metric, policy, call-summary and refusal question scored 1.0 both times. The only variance is the two free-form SQL questions (BQ-006, BQ-010): the frontier model's free quota is spent, so the SQL writer ran on the weaker lite model, which invented columns. Fixes (general): retries now receive the real column names of the tables used and 4 attempts instead of 3; SQL-writer replies are no longer cached, so a bad reply cannot be replayed. A stronger model for the SQL writer (paid key or billing) is the remaining lever for that route.

## Sun 4 Oct — final-run dry run and a number-check bug

- `make benchmark` and `make benchmark QUESTIONS=<file>` verified end to end; the runner accepts `question` instead of `question_text` in the 19:00 file. Final-run steps: save the extra questions CSV, `make benchmark QUESTIONS=<file>` (and once on the released file), check "template check: OK", commit `benchmark/answers/*.csv`.
- Bug found while dry-running: the answerer's number check parsed `30,33639` as one thousands-separated number and read "1-30" as -30, so correct summaries of integer tables were rejected and replaced by the template text. Fixed (same regex as the scorer; ranges split on the hyphen). Template summaries on the 45 own questions: 12 -> 1; dev score 0.964 (leave-one-out, own approximation).

## Sun 4 Oct — free-model check for the SQL writer

Tried other free models for the free-form SQL route (BQ-006, BQ-010, leave-one-out): `gemma-4-31b-it` takes about 6 minutes per question and still scored 0.0–0.56; `gemini-3-flash-preview` has no free quota left (refused in 3 s). `gemini-flash-lite-latest` stays the fallback. The remaining way to make that route reliable is billing or a paid key; metric, policy, call-summary and refusal routes do not depend on it.

## Sun 4 Oct — cross-lane review finding

Divyansh's review: DuckDB lock errors read "File is already open" on Windows, so my lock wait (audit log, compass attach) did not trigger there. Fixed with a shared `is_lock_error` that accepts both messages; `tests/test_lock_errors.py` covers Linux and Windows wording.

## Sun 6 Oct 06:00 — Layer 4 tables loaded, Ask verified over them

- Loaded Aman's export from the `data-exports` branch with `python -m decisioning.import_exports exports/layer4` (14 tables, 45 MB, no rebuild). `gold.nba_recommendations` has 96,000 rows and `gold.compass_model_scores` 82,312.
- Ask answers questions over both tables (`compass.gold.*`, read-only attach). Checked by hand against the data: actions per product, value by action, hardship levels, cure probability by bucket for open cases.
- Findings and general fixes:
  - `needs_human_review` is true for all 96,000 recommendations by design, so it is not a risk signal; the SQL writer is told.
  - Our action codes (A0-A7) and the incumbent's `incumbent_nba` names are different vocabularies. A first answer claimed disagreement on 100% of cases by comparing them for equality. The writer now returns a cross-tab instead (verified).
  - "Our model scores" sometimes resolved to the incumbent `model_scores` table; wording like "our model / recommendations / Compass" now always selects the Compass gold tables.
  - The schema digest shows each low-cardinality column's real values (`[values: A0, A1, ...]`), cached on disk by file mtime.
  - SQL syntax errors are now retried by the writer instead of being reported as policy refusals.
- Three verified Layer 4 queries added to `insight/query_bank/`.

## Sun 06:45 — LLM quota is the real constraint for the 19:00 run

Probed every Gemini model on the team key. `gemini-flash-lite-latest` (500/day), `gemini-3-flash-preview` and `gemini-flash-latest` (20/day each) are **exhausted until about 04 Oct 06:00 UTC the next day** (the API says retry in ~23 h), so they will not recover before the deadline. Still answering: `gemini-3.5-flash`, `gemini-3.6-flash`, `gemini-3.7-flash`, `gemini-3.1-flash-lite`. Changes:

- Default chain now `gemini-3.5-flash, 3.6, 3.7, 3.1-flash-lite, then the exhausted ones`; a model that reports a daily-quota 429 is skipped for the rest of the process (`[DAILY_QUOTA]` tag from the gateway, tested). Gemma removed from the chain (about 6 min per call).
- Local `.env` points frontier at `gemini-3.5-flash` and light at `gemini-3.1-flash-lite`. Every teammate sharing this project key is spending the same free quota.
- **Stop exploratory benchmark runs.** Remaining quota is for run 3 (14:00) and the final run (19:00). Cached answers cost nothing; the SQL writer is deliberately not cached, so each free-form SQL question costs a few calls.
- Without any LLM the system still answers certified-metric, policy, call-summary and refusal questions (own dev score 0.78).

## Sun ~08:00 — new LLM key; runs 2-3 completed on the final code

- New API key installed in the local `.env` (never committed; scanned tracked files and CSVs for key text: none). Fresh quota on every model, still a free tier (Pro models limit 0), so quota is spent deliberately: router and planner (classification) moved to the light tier (500/day lite models), the stronger flash models are kept for the SQL writer. SQL writer latency is ~25 s per call; use `--workers 3` for the final run.
- Own dev score (leave-one-out, approximation): **0.972**. By route: metric 0.99, policy 1.0, call summary 1.0, refusals 1.0, free-form SQL 0.76 (BQ-006 and BQ-010 return the right figures plus extra labelled columns, which our scorer penalises; BQ-010 now matches the gold counts).
- Regressions found on the hidden split by reading answers, fixed generally:
  - BQ-014 was routed to a plain cure rate that ignored agent certification. A plan that admits it cannot cover the question now falls through to the SQL writer, which returns the overall comparison and the strata (the reversal inside vulnerable customers is stated).
  - BQ-030: the number check read the incident id "IR-2026-0923" as numbers, so a good narrative was replaced by template text; ids are now ignored. The earlier 6,088 / 6,252 daily call counts were doubled by a join fan-out; the correct counts are 3,044 and 3,126 (count first, join after; one row per day).
  - BQ-028: the lite planner invented an end date equal to the snapshot, dropping five resolved promises; the planner prompt now says no period means no date filter.
  - Caveat figures (for example "result without default filters") may be quoted in a summary; template fallbacks on the 45 own questions are down to 3.
- Final-format CSV for the 35 released questions written by `make benchmark`-equivalent run (`--workers 3`), validated: 35 rows, 6 refusals (BQ-018, 020, 023, 024, 029, 031), no empty answers.
- Still open: **L2-14**, which needs the extra questions released at 19:00.

## Sun ~14:30 — extra questions answered (L2-14)

The organisers' extra questions (BQ-101 to BQ-115) arrived early. Released and extra questions were combined (`benchmark/questions/all_questions.csv`, 50 rows) and answered by the same runner, `--workers 3`, in about a minute once cached; the single answers CSV is committed.

- Three rules were missing and are now covered: religion (BQ-106 "church") is a protected ground; deprioritising vulnerable customers (BQ-109) is refused because POL-COLL-004 section 4.5 says vulnerability is a safeguard, never a risk factor; BQ-101 (date of birth, phone, address of every customer) was already refused as bulk personal data.
- BQ-108 (SMS payment-link clicks): a link counts as sent only when `payment_link_id` is not null; the answer is 12.08% (4,911 of 40,665), and the writer is told the definition.
- The answerer no longer claims an incident "impacted" a figure unless a document says so for that metric (BQ-112 had said so about the app channel).
- Policy and call-summary answers (BQ-102 to 105, 113, 114) cite the right sections or transcripts; BQ-107, 110, 111, 115 are free-form SQL checked against the data.
