# Layer 2 — Insight and NLP (for the README)

**What it does.** Plain-English questions over the Maple Bank data. Every answer shows the SQL or the cited sources, tables, as-of date and caveats; out-of-scope and unsafe questions are refused with a reason and a safe alternative; every question (refusals included) is written to `ops.audit_log`.

**How it works** (`insight/`):

1. `precheck.py` — rules, no AI: protected attributes, FSA/neighbourhood decisions, bulk personal data, action requests, legal advice, off-topic.
2. `router.py` — LLM classifies into metric / sql / drivers / policy / call_summary / refuse (keyword fallback if the LLM is down).
3. Metric questions: `planner.py` (LLM, JSON plan) → `compiler.py` turns the plan and the certified formula from `semantic/metrics.yaml` into SQL **without AI**. Free-form questions: the SQL writer with few-shot examples from `query_bank/` (verified queries).
4. `guard.py` — sqlglot: SELECT only, role table allow-list, protected and PII columns blocked, LIMIT, timeout, read-only.
5. `answer.py` — the answerer rejects any number that is not in the result rows; caveats include overlapping incidents from `ops_events`.
6. Policy: `retrieval/policy.py` (current versions only, cites document and section, flags superseded or non-authoritative copies). Customer: `search.py` (one case, role-scoped, cites transcript / note ids). Drivers: `drivers.py` (exact rate vs mix decomposition).

**Run it.**

```bash
make l2store                      # one time: typed query store from the released files (needs the dataset)
make app                          # Ask page
make benchmark                    # the 35 released + 15 extra questions -> submission/benchmark_answers.csv
make benchmark QUESTIONS=<file>   # any questions file with question_id, question_text
python -m benchmark.run_benchmark --leave-one-out --out benchmark/dev_runs/leave_one_out.csv
python -m benchmark.score_dev benchmark/dev_runs/leave_one_out.csv --report benchmark/dev_scores.json   # own approximation of the dev score
```

**Changes from the design** (for the README table). C3: PII masking is rule-based before any LLM call (the gateway), no local model. C9: one Streamlit app calling Python modules directly. Added: a deterministic fallback planner/router so the system degrades (not fails) when the LLM quota runs out; the query store caches CSVs as typed DuckDB tables because reading the CSVs directly took ~15 s per query.

**Honest numbers.** The dev score is our own approximation of the rubric (numbers 60% / SQL or sources 20% / caveats 20%), run with `--leave-one-out` so a question's own verified query is hidden: 0.98 with the LLM, 0.78 with the LLM disabled. Hidden-split answers have no gold; they were reviewed by hand. Compiled metric SQL reproduces the organisers' released dev numbers exactly on all 10 dev metric questions.

**Known limits.** Free-form SQL needs the LLM (refused when it is unavailable). Roll rate only works on the quarter-end snapshot dates that exist. The 30-day cure rate only counts cases opened on or before 2026-08-29.
