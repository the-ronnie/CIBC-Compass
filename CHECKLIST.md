# Compass Collections 360 — Build Checklist

**Deadline: Sun 4 Oct 2026, 21:00 IST.** What each ID means in detail: [`PROJECT_PLAN.md`](PROJECT_PLAN.md) §9.
This file is the **single source of truth** for due times, owners, dependencies and progress.

**Owners:** **R** = Rohan · **D** = Deepraj · **A** = Aman · **V** = Divyansh

---

## Before you start — every time you sit down (all four of us)

Do this **before writing any code**, at the start of every work block and after every stand-up.

### 1. Pull

```bash
git checkout main
git pull --rebase origin main
git log --oneline -15            # what landed since you last looked, and who merged it
```

If you have unfinished work on a branch, bring it up to date too:

```bash
git checkout <your-branch>
git rebase main                  # fix conflicts now, not at 20:00 on Sunday
```

### 2. Verify

```bash
make setup                       # picks up new dependencies (cheap if nothing changed)
make check                       # unit tests + SQL-guard tests + contract checks, < 5 min
```

- **`make check` red on `main`?** Don't build on top of it. Look at `git log` for who merged last, tell them in the team chat, and help fix it first. A broken `main` blocks all four lanes.
- **An upstream stage changed?** (`pipelines/`, `features/sql/`, `config/field_mapping.yaml`, or someone posted "gold changed".) Rebuild your local DuckDB from that stage onward, for example `make gold features`. Local databases are not shared; each laptop builds its own.
- **Layer 3-4 tables (Deepraj, Divyansh, Rohan): load Aman's export, don't rebuild.** They are on the GitHub branch `data-exports`; exact steps, who needs which tables, and how to tell when to re-import are in [`docs/notes_for_team.md`](docs/notes_for_team.md) → "For everyone — load Aman's Layer 3-4 tables". Re-import whenever `git log -1 origin/data-exports` shows a newer export, and before the video and the 19:00 benchmark run.
- **Until P0-04 lands** (repo skeleton with `make check`), step 2 is just `git pull`.
- Check the organisers' doubts channel for **dataset corrections**. If the data changed, re-download it and tell the team.

### 3. Claim

1. Find your next item below whose **needs** are all ticked `[x]`. If something you need isn't ticked, look at "Hand-offs" below and ask its owner for an ETA. Don't build your own copy of it.
2. Add `(WIP: your-name)` after the item, then commit and push **just that line** straight away (`[chk] claim L2-05`), so nobody else starts it.
3. Work on a short-lived branch: `git checkout -b l2/planner`.

### 4. Finish

```bash
git add <your files>             # never data/, *.duckdb, .env, keys
git commit -m "[L2] plan-to-SQL compiler for certified metrics"
git checkout main && git pull --rebase origin main
git checkout l2/planner && git rebase main
make check                       # must be green
git checkout main && git merge --ff-only l2/planner && git push origin main
```

- Tick `[x]` for the item **in the same commit** as the work, update the progress table, and remove your `(WIP: …)`.
- Post in the team chat: what merged, and whether anyone downstream needs to rebuild.
- If an item turns out bigger than planned, tell the team at the next stand-up. Don't silently miss a hand-off time.
- Edit **only your own lines** in this file, which keeps merge conflicts rare. If one happens anyway, keep both sides' ticks.

---

## Progress

| Section | Done / Total | Owner |
|---|---|---|
| Phase 0 — Setup | 8 / 10 | All |
| Layer 1 — Data Product Factory | 13 / 13 | R |
| Layer 2 — Insight and NLP | 14 / 14 | D |
| Layer 3 — Feature Store | 10 / 10 (+1 stretch) | A (L3-06 V, L3-07 R) |
| Layer 4 — Models and Decisioning | 11 / 11 | A |
| App and platform | 9 / 9 | V |
| Governance deliverables | 5 / 6 | R, V, A |
| Story (demo, video, deck) | 2 / 3 | V, R |
| Submission | 1 / 4 | R |
| **Total** | **73 / 80** | |

## Checkpoints

- [ ] **Checkpoint A — Sun 01:00:** one customer end to end: golden_id v0 → Ask answers a metric with SQL → features v0 → baseline NBA with reason → Approve writes `ops.decision_log`
- [ ] **Checkpoint B — Sun 10:30:** full NBA queue with reasons + approve/override; golden C360 v1 published through the contract gate; benchmark run 1 scored
- [ ] **Feature freeze — Sun 15:00:** only bug fixes after this
- [ ] **Extra questions answered — Sun 20:15**
- [ ] **Submitted — Sun 20:50**

---

## What can run in parallel, and what has to wait

### The short version

- **Four lanes run in parallel from minute one:** Rohan → Layer 1, Deepraj → Layer 2, Aman → Layers 3–4, Divyansh → app and platform. Nobody needs the golden ID to *start*.
- **Why:** cases, contacts, promises, notes, transcripts and scores are already keyed by `crm_customer_id`. Layers 2–4 build on that key first and switch to `golden_id` with one join once L1-06 lands.
- **Three things block everyone, so they come first:**
  1. **P0-04**, the repo skeleton with `make check` (V, Sat 18:45).
  2. **P0-05**, the LLM gateway (V, Sat 19:30).
  3. **L1-01**, raw tables in DuckDB (R, Sat 20:00).
- **Critical path** (a slip here moves the whole finish): P0-01 → L1-01 → L1-02 → L1-03 → L1-04 → L3-03 → L3-08 → L4-03 → L4-04 → L4-05 → L4-06 → APP-04 / L4-07 → Checkpoint B → freeze → STORY-02 video → SUB-04. **L1-03 (AI field mapping) is timeboxed to 45 min**: map the identity fields first and the rest later.
- **Build against agreed table names, not finished tables.** The UI, Layer 2 and Layer 4 code against the schemas in PROJECT_PLAN §7, using the v0 tables as test data. Waiting for the final version of a table is never a reason to stop.

### Can start right now (needs nothing but the data)

| Item | Owner | Why it's free |
|---|---|---|
| P0-01, P0-02, P0-07, P0-08, P0-09, P0-10 | All / R | Setup and reading |
| P0-04 → P0-05, P0-06, APP-01 | V | Platform pieces; only need the repo skeleton |
| L2-01 benchmark runner, L2-02 semantic layer | D | Read the benchmark and `metric_definitions` files directly |
| L3-01 labels and hold-out, L3-02 feature registry | A | Read the raw cases and promises tables directly |
| L4-01 rules and guardrails (spec) | A | Policy logic; wire it to curated tables when L1-04 lands |
| GOV-01 contract draft, GOV-03 diagram draft, STORY deck skeleton | R / V | Writing work, no code dependencies |

### Hand-offs (who is waiting on whom)

| When (IST) | From → To | Hand-off | Unblocks |
|---|---|---|---|
| Sat 18:45 | V → all | P0-04 repo skeleton, `make setup`, `make check` | Every code item |
| Sat 19:30 | V → R, D, A | P0-05 LLM gateway; P0-06 protected-column list | L1-03, L2-03/04/06, L3-02, L3-05, L3-06, L4-05 |
| Sat 20:00 | R → D, A | L1-01 raw tables (everyone runs `make ingest` locally) | L2-08, L3-01, L3-05, L3-06, L3-08 v0 |
| Sat 20:30 | V → D | APP-01 Streamlit shell + `config/roles.yaml` | L2-06 guard allow-lists, L2-13 |
| Sat 22:30 | R → A | L1-04 curated tables | L3-03, L4-01 wiring, full L3-08 |
| Sat 23:00 | R → D, A, V | L1-06 `gold.identity_links` v0 (golden_id) | L2-09, APP-03, golden_id joins everywhere |
| Sat 23:45 | A → V | L4-02 `gold.nba_recommendations` v0 | APP-02, APP-04 UI work |
| Sun 01:00 | D → V | L2-07 Ask answers (answer + SQL + caveats) | APP-05 / L2-13 Ask page |
| Sun 01:30 | R → R | GOV-01 contract draft (schema + rules Q1–Q9) | L1-11 contract gate |
| Sun 05:15 | V → R, A | L3-06 note features + scores on the 500 labels | L3-07 hardship radar |
| Sun 05:30 | A → R | L3-05 transcript features + scores on the 500 labels | L3-07 hardship radar |
| Sun 06:30 | R → A, V | L3-07 hardship levels + contradiction flags | L4-04 hardship forcing, L1-10 write-back, APP-06, L1-13 persona |
| Sun 09:00 | R → all | L1-10 golden C360 v1 (**rebuild gold onward**) | L1-11, L1-13, APP-03 refresh |
| Sun 10:00 | A → V, D | L4-06 final recommendations + scores | APP-04, L4-07, L2-12 (Ask over our scores) |
| as soon as L4-06 is final (re-export after any re-score) | **A → D** | **Parquet export of `gold.nba_recommendations` and `gold.compass_model_scores`** (small files; Deepraj's laptop has ~6 GB free and cannot rebuild Layer 4). Export command and import command are in the docstring of `insight/import_gold.py`; drop the two files in the team drive, Deepraj runs `python -m insight.import_gold <folder>` | L2-12 runs 2-3: Ask over our scores and recommendations  **A, Sun 00:52: exported** — `python -m decisioning.export_gold` → `data/exports/layer4/` (24 MB: the two files for `insight.import_gold` + hardship radar, case context, feature catalogue, drift, uplift, best slot, promise-break scores, monitoring / evaluation / fairness / model-run logs for the Trust page); **now on GitHub branch `data-exports` (Sun 02:24, built on curated data + golden IDs v1)** — `git fetch origin data-exports && git restore --source origin/data-exports --worktree -- exports/layer4 && python -m decisioning.import_exports exports/layer4` (steps in `docs/notes_for_team.md`) |
| Sun 12:00 | A → R, V | L4-08 evaluation numbers | STORY-03 deck slide 8, Trust page |
| Sun 14:00 | D → V, R | L2-12 run 3 benchmark score | Deck slide 5, Trust page |
| Sun 15:00 | all → V | Feature freeze, demo state seeded | STORY-02 video recording |
| Sun 19:00 | organisers → D | Extra benchmark questions | L2-14 → SUB-01 |

### Who works on what, when (four lanes in parallel)

| Window (IST) | Rohan (L1) | Deepraj (L2) | Aman (L3–L4) | Divyansh (app) |
|---|---|---|---|---|
| Sat 18:15–19:15 | P0-01/02/03/10 | P0-01/02, start L2-01 | P0-01/02, review P0-06, start L3-01 | **P0-04 first**, then P0-05, P0-06 |
| Sat 19:15–22:30 | L1-01 → L1-02 → L1-03 → L1-04, L1-05 | L2-01, L2-02, L2-03 | L3-01, L3-02, L4-01 | APP-01, help D with `roles.yaml` |
| Sat 22:30–01:30 | L1-06, set up and kick off L1-07, GOV-01 draft | L2-06, L2-04, L2-05, L2-07 | L3-08 v0, L4-02, L3-03, L3-04; kick off L3-05 batch | APP-02 → **Checkpoint A**, APP-08 |
| Sun 01:30–05:30 | sleep (Splink running) | L2-08, L2-09, L2-11, L2-12 run 1 | sleep 01:30–05:00 (L3-05 batch running) | APP-03, **L3-06 notes** |
| Sun 05:30–09:30 | **L3-07 first**, then L1-07 eval, L1-08, L1-09, L1-10, L1-11 | sleep | L3-05 eval, L3-08 full, L4-03, L4-04 | sleep |
| Sun 09:30–15:00 | L1-13, L1-12, GOV-01 final, GOV-02, STORY-01, help L4-08 | L2-13, L2-12 runs 2–3, L2-10 | L4-05, L4-06, L4-08, L4-09, L4-10, L4-11, L3-09, L3-10 | APP-04 + L4-07 → **Checkpoint B**, APP-05, APP-06, APP-07, GOV-03 |
| Sun 15:00–19:00 | GOV-04 README, STORY-03 deck | Bug fixes only; dry-run `make benchmark` | Bug fixes; model card polish | GOV-06 fresh-clone test, STORY-02 video, STORY-03 |
| Sun 19:00–21:00 | SUB-02, SUB-03, SUB-04 | L2-14 → SUB-01 | Standby | Standby; check the video link |

### Dependency graph

Rendered by GitHub. Red = critical path, blue = checkpoints. Only the main links are drawn; every item's full "needs" list is written next to it in the sections below.

```mermaid
flowchart TD
  classDef crit fill:#fde2e1,stroke:#c0392b,stroke-width:2px,color:#000
  classDef gate fill:#dbeafe,stroke:#1d4ed8,stroke-width:2px,color:#000

  subgraph S0["Phase 0 · all"]
    P001["P0-01 Download data"]
    P002["P0-02 Read release README"]
    P004["P0-04 Repo skeleton + make check"]
    P005["P0-05 LLM gateway"]
    P006["P0-06 Protected columns"]
  end

  subgraph S1["Layer 1 · Rohan"]
    L101["L1-01 Ingest raw"]
    L102["L1-02 Profile"]
    L103["L1-03 AI field mapping"]
    L104["L1-04 Curate"]
    L105["L1-05 DQ checks"]
    L106["L1-06 Exact-key golden_id v0"]
    L107["L1-07 Splink matching"]
    L108["L1-08 Clustering"]
    L110["L1-10 Golden C360"]
    L111["L1-11 Contract gate"]
    L113["L1-13 Demo persona"]
  end

  subgraph S2["Layer 2 · Deepraj"]
    L201["L2-01 Benchmark runner"]
    L202["L2-02 Semantic layer"]
    L204["L2-04 Router"]
    L205["L2-05 Planner + compiler"]
    L206["L2-06 SQL guard"]
    L207["L2-07 Answerer"]
    L212["L2-12 Benchmark runs"]
    L214["L2-14 Final + extra questions"]
  end

  subgraph S3["Layers 3-4 · Aman"]
    L301["L3-01 Labels + hold-out"]
    L302["L3-02 Feature registry"]
    L303["L3-03 Structured features"]
    L305["L3-05 Transcript LLM features"]
    L306["L3-06 Note features · V"]
    L307["L3-07 Hardship radar + contradiction · R"]
    L308["L3-08 Offline + online tables"]
    L401["L4-01 Rules + guardrails"]
    L402["L4-02 Baseline model v0"]
    L403["L4-03 Real models"]
    L404["L4-04 Optimiser"]
    L405["L4-05 Explanations"]
    L406["L4-06 Scoring jobs"]
    L408["L4-08 Evaluation"]
  end

  subgraph S4["App + governance · Divyansh"]
    A01["APP-01 Streamlit + roles"]
    A02["APP-02 Case page v0"]
    A04["APP-04 Queue + approve/override"]
    G01["GOV-01 Contract YAML"]
    G02["GOV-02 DQ report"]
    ST2["STORY-02 Video"]
  end

  CPA{{"Checkpoint A · Sun 01:00"}}
  CPB{{"Checkpoint B · Sun 10:30"}}
  FRZ{{"Freeze · Sun 15:00"}}
  SUB{{"Submit · Sun 20:50"}}

  P001 --> P002
  P001 --> L101
  P004 --> L101
  P004 --> P005
  P004 --> A01
  P002 --> P006
  P002 --> L201
  P002 --> L202

  L101 --> L102 --> L103 --> L104
  P005 --> L103
  L104 --> L105 --> G02
  L104 --> L106
  L104 --> L107
  L106 --> L108
  L107 --> L108
  L108 --> L110
  L307 --> L110
  L110 --> L111
  G01 --> L111
  L110 --> L113
  L307 --> L113

  P005 --> L204
  L201 --> L204
  L202 --> L205
  L204 --> L205
  P006 --> L206
  A01 --> L206
  L205 --> L207
  L206 --> L207
  L207 --> L212

  P006 --> L302
  L101 --> L301
  L101 --> L305
  L101 --> L306
  P005 --> L305
  P005 --> L306
  L302 --> L303
  L104 --> L303
  L303 --> L308
  L305 --> L307
  L306 --> L307
  L303 --> L307
  L104 --> L401
  L301 --> L402
  L308 --> L402
  L401 --> L402
  L402 --> A02
  L308 --> L403
  L301 --> L403
  L403 --> L404
  L401 --> L404
  L307 --> L404
  L404 --> L405 --> L406
  L406 --> A04
  L406 --> L212
  L403 --> L408

  L106 --> CPA
  L207 --> CPA
  A02 --> CPA
  A04 --> CPB
  L111 --> CPB
  L212 --> CPB
  CPB --> FRZ
  L408 --> FRZ
  G02 --> FRZ
  L113 --> FRZ
  FRZ --> ST2 --> SUB
  FRZ --> L214 --> SUB

  class P001,L101,L102,L103,L104,L303,L308,L403,L404,L405,L406,A04,ST2 crit
  class CPA,CPB,FRZ,SUB gate
```

<details>
<summary><b>Same dependencies as a text tree</b> (for the terminal or the GitHub mobile app). Click to expand.</summary>

Read it as: a child can start once its parent is done. `(also needs X)` means a second parent, and `──► X` means this item unblocks X in another branch. ★ = critical path.

```
START  Sat 18:15
│
├── ★ P0-01 Download dataset ............................................. all
│   ├── P0-02 Read release README + benchmark section ..................... all
│   │   ├── P0-03 Resolve TBC list .......................................... R
│   │   ├── P0-06 Protected columns + proxies (also needs P0-04) ............ V
│   │   │         ──► L2-03, L2-06, L3-02, APP-08
│   │   ├── L2-01 Benchmark runner + dev scorer ............................. D
│   │   │   └── L2-04 Router (also needs P0-05)
│   │   │       └── L2-05 Planner + compiler (also needs L2-02)
│   │   │           └── L2-07 Answerer (also needs L2-06 guard) ──► Checkpoint A
│   │   │               ├── L2-10 Drivers tool
│   │   │               ├── L2-11 Refusals (also needs L2-03)
│   │   │               ├── L2-13 Ask page (also needs APP-01)
│   │   │               └── L2-12 Benchmark runs 1-3 (run 2+ also needs L4-06)
│   │   │                   └── [freeze] ── L2-14 Final + extra questions ── SUB-01
│   │   ├── L2-02 Semantic layer from metric_definitions .................... D
│   │   └── GOV-01 Contract draft from DC-COLL-001 .......................... R
│   │             ──► L1-11
│   │
│   └── ★ L1-01 Ingest raw (also needs P0-04) .............................. R
│       ├── L2-08 Policy RAG (also needs P0-05) ............................. D
│       ├── L3-01 Labels + hold-out ──► L4-02, L4-03 ......................... A
│       ├── L3-05 Transcript LLM features (also needs P0-05) ............... A
│       ├── L3-06 Note features (also needs P0-05) .......................... V
│       │     L3-05 + L3-06 ──► L3-07
│       ├── L3-08 v0 features on raw (also needs L3-02) ──► L4-02 ........... A
│       └── ★ L1-02 Profile
│           └── ★ L1-03 AI field mapping (also needs P0-05)  [timebox 45 min]
│               └── ★ L1-04 Curate
│                   ├── L1-05 DQ checks ── GOV-02 DQ report ................. R
│                   ├── L4-01 Rules + guardrails ──► L4-02, L4-04 ........... A
│                   ├── L1-06 Exact-key golden_id v0 ──► L2-09, APP-03, Checkpoint A
│                   ├── L1-07 Splink ── L1-09 Review queue ── APP-06
│                   │   └── L1-08 Clustering (also needs L1-06)
│                   │       ├── L1-12 Match report
│                   │       └── L1-10 Golden C360 (also needs L3-07 for hardship fields)
│                   │           ├── L1-11 Contract gate (also needs GOV-01) ──► Checkpoint B
│                   │           └── L1-13 Demo persona (also needs L3-07) ── STORY-01
│                   └── ★ L3-03 Structured features (also needs L3-02)
│                       ├── L3-04 Point-in-time + leakage test
│                       ├── L3-07 Hardship radar + contradiction (also needs L3-05, L3-06) .. R+A
│                       │     ──► L4-04, L1-10, APP-06, L1-13
│                       └── ★ L3-08 Offline + online tables, parity test
│                           ├── L3-09 Drift (PSI)
│                           ├── L3-10 Feature catalogue ── APP-07 Trust page
│                           ├── L4-02 Baseline v0 (also needs L3-01, L4-01)
│                           │   └── APP-02 Case page v0 ──► Checkpoint A
│                           └── ★ L4-03 Real models (also needs L3-01)
│                               ├── L4-08 Evaluation ── STORY-03 deck numbers
│                               └── ★ L4-04 Optimiser (also needs L4-01, L3-07)
│                                   └── ★ L4-05 Explanations
│                                       └── ★ L4-06 Scoring jobs
│                                           ├── ★ APP-04 + L4-07 Approve/override ──► Checkpoint B
│                                           ├── L4-09 Fairness ── L4-10 Model card
│                                           └── L4-11 Monitoring view
│
└── P0-04 Repo skeleton + make check ......................................... V
    ├── P0-05 LLM gateway ──► L1-03, L2-04, L2-08, L3-05, L3-06, L4-05
    └── APP-01 Streamlit + roles.yaml ──► L2-06, L2-13
        └── APP-08 PII masking by role (also needs P0-06)

Checkpoint B ── ★ FREEZE Sun 15:00 ── GOV-06 fresh-clone test
                                    ├── ★ STORY-02 video ──┐
                                    ├── STORY-03 deck ─────┼── ★ SUB-04 form  Sun 20:50
                                    └── L2-14 (19:00) ─────┘
```

</details>

---

## Phase 0 — Setup and verify (Sat 18:15 – 19:15)

- [ ] **P0-01** · All · Sat 18:45 — Dataset downloaded + unzipped into `data/maple_data/` on every laptop · *needs: —* — **Rohan's laptop: done**, checksums verified against MANIFEST.csv; per-laptop, so leaving unticked until Deepraj/Aman/Divyansh confirm theirs too — **Deepraj's laptop: done Sun 00:00** (release zip unzipped, 9.4 GB; zip deleted afterwards to save disk) — **Divyansh's laptop: done** (release unzipped in `data/maple_data/`; the full Layer 1 build ran from it on Sun 04:00-05:54 with every raw table count matching the release, e.g. customers 1,020,000, contact_history 2,688,337, call_transcript_turns 388,701). Left: Aman's.
- [ ] **P0-02** · All · Sat 19:00 — Read `maple_collections_release/README.md`, including "Benchmark questions" · *needs: P0-01* — **Rohan: done** (see `docs/tbc_resolved.md` for what came out of it)
- [x] **P0-03** · R · Sat 19:15 — TBC list (plan §13) resolved in `docs/tbc_resolved.md` · *needs: P0-02* — done: all 14 items resolved against the real data; snapshot_date set in config/settings.yaml; confirms protected_columns.yaml (12 cols) is exactly right
- [x] **P0-04** · V (R bootstrapped) · Sat 18:45 — Repo skeleton, `requirements.txt`, `Makefile` with `setup` and `check`, `.env.example`, `config/settings.yaml` — *done when* `make setup && make check` is green on a fresh clone · *needs: —* · **blocks everyone, do first** — done: skeleton dirs for all layers created, `make check` green (smoke test only; V still owns `llm/gateway.py` P0-05 and may extend the Makefile/requirements as real pipelines land) — **fix (V, Sat 20:20): the Sat 18:45 skeleton dirs were empty, so git silently dropped them from the commit (git doesn't track empty directories) — `make check` was actually red on a fresh clone (`missing pipelines/`). Added `.gitkeep`/`__init__.py` placeholders to every skeleton dir so they're tracked; `make check` verified green again on this clone.** **Second fix (Sat 22:15): `make test` runs plain `pytest`, which doesn't put the repo root on `sys.path`, so `tests/test_gateway.py` failed with `ModuleNotFoundError: llm` (it only passed under `python -m pytest`). Added `pytest.ini` (`pythonpath = .`).**
- [x] **P0-05** · V · Sat 19:30 — `llm/gateway.py` (PII mask → call → log to `ops.llm_calls`, budget cap) — *done when* a test call logs a row · *needs: P0-04* — done: regex PII masking (+ Presidio if installed) → provider call → logs to `ops.llm_calls` with cost/latency, budget cap enforced via `BudgetExceeded`; `tests/test_gateway.py` mocks the provider call so `make check` needs no API key. **Update (V, Sat 20:40):** gateway now supports two providers — `anthropic` (SDK) and `gemini` (plain REST, no extra SDK dep) — switched by `LLM_PROVIDER` in `.env`. Divyansh's machine is running on a free-tier Gemini key: `gemini-pro-latest` has **zero** free quota on it (429, needs billing — not just rate-limited), so both tiers currently point at `gemini-flash-latest` (confirmed working). Real smoke test done: a live call through `llm.gateway.call()` logged a row to `ops.llm_calls` with real token counts and cost. **If anyone has an Anthropic key, `LLM_PROVIDER=anthropic` in their own `.env` works unchanged — this is per-machine config, not shared.** **Re-checked live (V, Sun 02:30):** a real call still goes through and logs to `ops.llm_calls`; found and fixed that logged usage left out Gemini's hidden *thinking* tokens (billed as output and counted against `max_tokens`), so cost and tokens on the Trust page were understated. Keep `max_tokens` generous (>= 1024) on Gemini 3: a small value leaves nothing for the answer and the reply comes back empty.
- [x] **P0-06** · V · Sat 19:30 — `config/protected_columns.yaml` (protected columns + proxies), reviewed by A · *needs: P0-02, P0-04* — done: generated straight from the released `schema/schema.json` `sensitivity` tags (not hand-curated) — 12 `protected_attributes` (matches TBC #7's expected count exactly), 25 `proxies`, 36 `direct_pii` (**correction, Sat 22:15:** this said 32 — four name columns had been left out of `direct_pii`; fixed, and `tests/test_protected_columns.py` now fails if the file drifts from `schema.json`); flagged `vulnerability_flag`/`_source`/`_recorded_date`/`_review_date` and `military_or_reserve_flag` as intentionally unblocked (needed for hardship routing) for Aman to confirm — **reviewed + approved by Aman (Sat 23:30)**: kept as is, plus a new `routing_only` list (vulnerability_flag/_source/_dates, military flag, preferred/correspondence language, `language_of_service`, `vulnerable_customer_flag`, contact-level vulnerability/language/interpreter flags) — usable by rules and routing, never as a model feature (POL-COLL-004 §4.5: vulnerability is a safeguard, never a risk factor); `features/registry.py` refuses all three lists
- [x] **P0-07** · All · Sat 19:00 — Integration names (plan §7) agreed · *needs: —* — **confirmed by Rohan, no changes**: schema/table names in §7 checked against the real column names (customer keys, `golden_id`, `gold.c360_customer` etc. — see `docs/tbc_resolved.md` #1–#3); nothing in the data contradicts them
- [x] **P0-08** · All · Sat 19:00 — Design changes C1–C12 (plan §4) confirmed or rejected · *needs: —* — **confirmed by Rohan, all 12 accepted as written**: in particular C12's "28 Sep 2026 snapshot" matches the release's confirmed snapshot date (2026-09-28) exactly, so the label-maturity rule is correct as specified
- [x] **P0-09** · All · Sat 19:00 — `docs/ai_tools_log.md` started · *needs: —* — done: template + first entry added
- [x] **P0-10** · R · Sat 19:00 — Repo confirmed private; collaborator instructions noted · *needs: —* — done: repo is private; **update (Sat 20:20): all four members now have GitHub collaborator access (confirmed by Divyansh)**

## Layer 1 — Data Product Factory (R)

- [x] **L1-01** · Sat 20:00 — Ingest all 31 tables to `raw` (CSV as VARCHAR, Parquet `union_by_name`, JSON one row per turn) + `batch_id, record_hash, source_file, load_ts` — *done when* row counts are logged · *needs: P0-01, P0-04* — done: `pipelines/ingest/run.py` (`make ingest`), all 31 base tables + `raw.call_transcript_turns` (388,701 turns from 25,000 transcripts); **every row count matches README's Contents table exactly** (customers 1,020,000 · transactions 12,401,924 · account_monthly_snapshot 12,569,692 · … all 31, zero mismatches); `record_hash = md5(to_json(row))` computed before lineage columns are added, so exact dupes hash identically (tested); full run ~3m45s, DB file ~4.6 GB. Fixed Makefile (`python` → `python3`, not on PATH on this machine) and added `tests/test_ingest.py` (synthetic fixtures, doesn't need the real dataset so `make check` stays fast pre-P0-01 on other laptops). **Unblocks L2-08, L3-01, L3-05, L3-06, L3-08 v0 — everyone can now `make ingest` locally.** **Update (L1-02 pass):** `raw.call_transcript_turns` now also carries the call-level `contact_id, case_id, crm_customer_id, agent_id, call_start_ts, call_end_ts, language` on every turn — `features/text/transcripts.py` (L3-05) reads them, and without them `make features` failed on any machine that had run `make ingest`; verified `make features` end to end.
- [x] **L1-02** · Sat 20:30 — Profiling per table → `ops.profile` · *needs: L1-01* — done: `pipelines/dq/profile.py` (`make profile`, ~2 min) → `ops.profile_tables` (rows, exact dupes, key uniqueness) + `ops.profile` (1,424 columns: nulls, blanks, approx distinct, min/max, lengths, format shapes) + `artifacts/profile/raw_profile.json`. **Findings for L1-03/L1-04/GOV-02:** (1) **deposit CIFs lost leading zeros** (only 79.9% are 10-digit) — `lpad(…,10,'0')` lifts the CIF↔`bank_subject_ref` match from 495,420 to 580,000 (tbc_resolved #2 updated); (2) each system has one consistent DOB format — CRM ISO, cards `DD-MM-YYYY`, lending `YYYY/MM/DD`, deposits `YYYYMMDD`, bureau ISO; CRM `dob_raw` is mixed (140,907 ambiguous slash dates) but CRM `date_of_birth` is clean ISO, use that; (3) **58.2% of card phones are masked** (`367897xxx58`) — partial-match only; CRM phone has 10 raw formats but a clean `primary_phone_e164`; (4) postal: CRM raw has 16 shapes (lowercase/no space) but clean `postal_code`; cards `A9A9A9` (no space); (5) `account_monthly_snapshot.month_end_date` is text in 3 formats **and** the slash form mixes MM/DD and DD/MM (~50/50) — unambiguous since month-end day > 12; parses with 0 failures and 0 duplicates; (6) 26,864 `contact_history.case_id` values carry a trailing letter (`CS-2024-123456A`) — likely orphan FKs; (7) `customers` has 2,115 CDC deletes (`cdc_operation='D'`, `is_deleted=true`) to drop; (8) zero exact-duplicate rows and zero duplicate/null keys in every table, even ignoring source metadata — duplication here is at the person level (`duplicate_of_crm_id`), not the row level. **Also fixed in L1-01:** 14 source tables ship their own `batch_id`/`record_hash`, and DuckDB had silently renamed ours to `batch_id_1`/`record_hash_1` on those tables only — lineage columns are now `ingest_batch_id, ingest_record_hash, ingest_source_file, ingest_load_ts` everywhere (source columns kept as delivered); ingest now fails loudly on any name collision. **Re-run `make ingest` if you ingested before this commit.**
- [x] **L1-03** · Sat 21:15 — LLM-drafted field mapping → `config/field_mapping.yaml`, every line human-approved; **timebox 45 min, identity fields first** · *needs: L1-02, P0-05* — **done, approved by Rohan Agarwal (Sun 00:15)**: `pipelines/curate/field_mapping.py` (`draft` / `verify` / `approve --by`), transform vocabulary in `pipelines/curate/transforms.py` (DuckDB SQL — L1-04 reuses it as-is), prompt `llm/prompts/field_mapping_v1.md`. The LLM sees metadata only (descriptions + value *shapes*, never values). Draft = 46 identity columns across the 5 systems; LLM got 42/46 right; 4 corrected with evidence (cards name pattern incl. `FAMILY/GIVEN`, masked card phones → LIKE pattern, deposit CIF `lpad` 10, cards DOB day-first only). Every line verified on full data against CRM via the account→CRM bridge in `account_monthly_snapshot`/`salary_credit_history` (DOB 99.2%, names 98–100%, phone 98.5%, postal 98–99% agreement); 0 flagged. **TEAM RISK — LLM quota:** the shared free-tier Gemini key allows **20 requests/day** on `gemini-flash-latest` (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`), already used up today; `gemini-flash-lite-latest` still works (separate quota — used for this draft). 20/day cannot cover L3-06 note labelling, L3-05 LLM tier, L2-04/05/07 or L4-05 — **we need billing enabled or a paid key.** (The Gemini key-in-URL leak I hit here was already fixed in `llm/gateway.py` by the L2 commit — header auth + redaction.)
- [x] **L1-04** · Sat 22:30 — Curate SQL: dates, phones E.164, postcodes + FSA, names, dedupe, latest CRM version, quarantine with reason · *needs: L1-03* — done: `pipelines/curate/run.py` (`make curate`, ~6 min, capped at 4 GB RAM + disk spill — the default 80%-of-RAM got it OOM-killed on a 15 GB laptop). **Same table and column names as raw** (verified: 0 raw columns missing), so `features/db.py` switches all 16 `src.*` views to `curated.*` with no code change. Types from the data dictionary (0 cast failures; `month_end_date` now a real DATE across its 3 formats incl. mixed MM/DD and DD/MM); identity tables gain `std_*` columns from the approved L1-03 mapping (names, DOB, E.164 / masked-phone pattern, postal + FSA, zero-padded CIF, linked keys). Quarantine `curated._quarantine`: 2,115 CDC-deleted CRM records dropped (full raw row kept); 26,864 `contact_history.case_id` values ending in `X` nulled + flagged (stripping the X never lands on the same customer's case — 0/3,138 — so not repaired; rows kept so the 7-day contact cap isn't undercounted). `dq_flags` on facts: `customer_not_in_crm` (10,365 cases incl. 2,662 open, 75,500 contacts, 328,891 snapshot rows — well-formed IDs absent from the CRM extract) and `customer_deleted_in_crm`. Rows dropped always equal rows quarantined (enforced). Downstream check: `make features && make train && make score` on curated → identical labels, holdout AUC 0.786 (raw: 0.789), 96,000 recommendations. **Hand-off (A, D, V): pull, then `make curate` (after `make ingest` if your raw predates c15ca2f), then rebuild `make features` onward.**
- [x] **L1-05** · Sat 22:30 — DQ checks as code → `ops.dq_results` with records affected per check · *needs: L1-02 (raw checks), L1-04 (curated checks)* — done: `pipelines/dq/checks.py` (`make dq`, ~6 s, runs after `make match`) → **`ops.dq_results`**: 41 checks, each with `records_affected`, `records_checked`, `pct_affected`, severity, the rule in plain English and the handling (column is `table_name` — `table` is reserved in SQL; plan §7 updated). Covers every category in the plan's minimum set and every data incident in `ops_events`. **Found and fixed while writing it — REL-0926:** `contact_history.channel` was renamed `channel_v2` upstream on 26 Sep, so the **19,463 newest contacts (16,965 calls) had no channel** and the 7-day contact cap undercounted; curate now fills `channel` from `channel_v2` (same vocabulary, 0 conflicts) and flags the rows `channel_from_channel_v2`. Headline counts: 1,255,152 snapshot dates in non-ISO formats (418,752 day-first mixed with month-first); 156,837 deposit CIFs lost leading zeros; 46,901 account→CRM bridge rows point at a different person; 18,426 CRM records duplicated (shared national-ID hash); 26,864 orphan case IDs; 10,365 cases on CRM IDs missing from the CRM extract; 3,807 cases whose bucket contradicts their DPD; 384,422 masked card phones. Clean (0): exact duplicate rows, duplicate/null keys, Parquet schema drift between years, cast failures, future dates, negative amounts. DFI-0812 (shifted bureau column) not visible in the delivered data — recorded as investigated. **A, D, V: pull, `make curate && make match && make dq`, then rebuild `make features` onward (channel repair changes the newest contact counts).**
- [x] **L1-06** · Sat 23:00 — Match pass 1, exact keys → `gold.identity_links` v0, **published and announced in chat** · *needs: L1-04* — done: `pipelines/identity/exact.py` (`make match`, ~15 s) → **`gold.identity_links` v0** (one row per `source_system, source_key` → `golden_id`, `match_method` exact/unlinked, evidence JSON) + view **`gold.crm_golden_id(crm_customer_id, golden_id)`** — every CRM ID any fact references has one, incl. customers missing from the CRM extract. Exact keys: collections→CRM, account→CRM bridge (snapshot + salary), loan PAD→deposit CIF, shared national-ID hash; bureau `bank_subject_ref` = CIF node. **Keys alone are not trusted:** the account→CRM bridge maps ~2.5% of accounts to a different person (e.g. card `MCDANIEL V 1993` → CRM `MARKS V 1980`), so every edge must agree on identity (same DOB + given name, or same family + given name with a 1-char/day-month DOB typo; full given names must match when both sides have one, which keeps twins and same-initial relatives apart). 326,402 bridge edges rejected (audit in `gold.identity_edges_pass1`). Results: max cluster 7 nodes; 18,812 duplicate CRM records merged; **94.4% of labelled `duplicate_of_crm_id` pairs merged**; 0 clusters with conflicting CRM DOBs; random wrong pairs accepted 0.0002–0.0004%; 96.7% of open cases linked beyond CRM. Also fixed a latent L1-03/04 type bug (deposit `std_given_name` was INTEGER) — **re-run `make curate` then `make match`**. **Hand-off (D, A, V): join facts on `gold.crm_golden_id` from now on.**
- [x] **L1-07** · kick off Sun 01:30, eval Sun 07:00 — Match pass 2, Splink (blocking, comparisons, EM, thresholds 0.95 / 0.80), evaluated on `duplicate_of_crm_id` · *needs: L1-04* — done: `pipelines/identity/probabilistic.py` (`make splink`, **~1 min**, after `make match`) → **`gold.identity_candidates_pass2`** (pairs ≥ 0.80 with per-field values left/right + agreement levels, `band` = `auto_link` / `review` / `related`) + `ops.identity_metrics_pass2`; trained model written to `artifacts/identity/splink_model.json` each run (parameters only, no customer data; snapshot goes in the L1-12 match report). One Splink model over 2.9M identity records (CRM, card customers, borrowers, CIFs incl. bureau-only); 5 blocking rules ≈ 13M comparisons; levels: given name exact/nickname/Jaro-Winkler/initial, surname JW + term frequency, DOB exact/day-month swap/1-char typo, phone exact/masked-card pattern, postal exact/FSA, email. **Households break the model's independence assumption** (shared surname + postal + landline): ungated it auto-linked spouses and twins — CRM precision 78%. Auto-links now also require a compatible given name and DOB; different given names (not nicknames) → `related` (household / twins, linked-not-merged input for L1-08). **Evaluated on held-out truth the model never sees:** auto-link precision **99.91%** (CRM pairs where both records carry a national-ID hash), recall **99.31%** of the organisers' labelled `duplicate_of_crm_id` pairs (pass 1 alone: 94.4%). Bands: 2,937,717 auto-link · 1,796 review (→ L1-09) · 41,793 related. Adds ~1.03M links pass 1 could not make, incl. ~431K bureau-only CIFs → CRM. Nickname groups (`config/given_name_groups.csv`) are common-knowledge, not mined from the labels.
- [x] **L1-08** · Sun 07:30 — Match pass 3: clustering with strict-key validation and a size cap; joint holders linked, not merged → `golden_id` · *needs: L1-06, L1-07* — done: `pipelines/identity/cluster.py`; **`make match` now runs all three passes (~2 min)** and publishes **`gold.identity_links` v1** (same columns as v0; `match_method` exact / probabilistic / unlinked; evidence says which links and whether validation split it) + **`gold.identity_relationships`** + `ops.identity_metrics_pass3`. Clusters = components of pass-1 exact links + pass-2 Splink auto-links; **every pair in a cluster must be compatible** (DOB equal / swapped / 1-char typo / ≤ 3 days apart, given name equal / nickname / first token (MARY ~ MARY GRACE) / Jaro-Winkler ≥ 0.92 / initial when one side has only initials); 191 components failed and were rebuilt by a constrained union-find (strongest link first, merge only if every cross pair is compatible, cap 12 nodes) → **0 clusters left with an incompatible pair**. Results: **merged CRM pairs are the same person 99.5%** (national-ID hash, held out); **99.46% of labelled `duplicate_of_crm_id` pairs merged** (exact pass alone: 94.4%); ~19,940 duplicate CRM records merged; cards 99.93% / lending 99.93% / CIFs 98.26% linked; 97.0% of open cases linked beyond CRM; largest cluster 9 records. **Linked, not merged** (`gold.identity_relationships`): 140,521 joint account holders, 69,651 co-borrowers (most other parties are not customers themselves — kept by key, `golden_id_b` NULL), 24,070 probable household members/relatives, 411 pairs kept apart by validation (e.g. mother and daughter with the same name). **Golden IDs changed vs v0 — rebuild anything keyed on golden_id.**
- [x] **L1-09** · Sun 08:00 — Review queue `gold.identity_review_queue` (0.80–0.95) + manual accept/reject · *needs: L1-07* — done: `pipelines/identity/review.py`, built by `make match` → **`gold.identity_review_queue`** (1,988 pairs: 1,552 Splink review band + 436 links kept apart by validation; columns as agreed with V, values side by side in columns the app masks by role, `evidence_json` = per-field agreement + weight, no values) + **`ops.identity_review_decisions`** (never dropped). **`record_decision(con, pair_id, accepted|rejected, decided_by, reason)`** is the call for the Reviews buttons: records the decision, updates the queue, merges immediately on accept (`match_method = 'manual'`). Every rebuild re-applies decisions: accepted = forced link (overrides the automatic rules), rejected = never merged. **Verified end to end on the real build** (accept merged, reject split a merged pair, removing the decisions restored everything; precision unchanged at 99.5%). Note to V in `docs/notes_for_team.md` (incl. a one-line masking change in `app/masking.py`).
- [x] **L1-10** · Sun 09:00 — `gold.c360_customer` (contract schema, survivorship, lineage, hardship fields from L3-07) + `gold.collections_cases`, `gold.promises_to_pay` with golden_id; **announce "rebuild gold onward"** · *needs: L1-08, L3-07* — done: `pipelines/gold/run.py` (`make gold`, ~50 s; **now runs after `features`** in `make all`) → **`gold.c360_customer`** (1,279,547 rows, one per golden_id; 997,946 with a CRM record; 95,979 with an open case, all with a hardship level) + **`gold.collections_cases`** / **`gold.promises_to_pay`** with `golden_id` on every row. Built to `governance/data_contract_c360.yaml` v0.10.0 into `gold._c360_customer_staging` first; the build stops on any schema drift from the contract. Survivorship: person fields from the latest effective CRM record (fallback bureau → lending → cards); restrictions and legal holds = most restrictive across merged CRM records; products / balances / income via each account system's own key (not the account→CRM map); hardship from `features.hardship_radar_customer`. **Policy catch:** POL-COLL-001 §5.3 says the National DNCL does not block collection calls — first build counted it and flagged 29% of customers `do_not_contact`; now `do_not_contact` = cease-communication (19,936) and new `do_not_call` = internal DNC or cease (34,424). Contract SQL rules Q1, Q2, Q5–Q9 all pass on this build. `gold.nba_recommendations.golden_id` matches it for all 96,000 rows. **Announced: rebuild gold onward** (`docs/notes_for_team.md`).
- [x] **L1-11** · Sun 09:30 — Contract gate runs Q1–Q9 from the YAML; a broken build is blocked (demo-able) · *needs: L1-10, GOV-01 draft* — done: `pipelines/gold/gate.py`, run by `make gold`: the build lands in staging, Q1–Q9 run **straight from the contract**, and `gold.c360_customer` is replaced only if no critical rule fails (previous version kept in `gold._c360_customer_previous`; a blocked build leaves the live table untouched and `make gold` exits non-zero). Every run → **`ops.contract_runs`** (`run_ts` first for the Trust page; decision, failed rules, per-rule results, explanation, approver). A rule that cannot run counts as failed. **Schema drift alone → `blocked_pending_approval` with an LLM-written explanation** (gateway, column names/types only; falls back to flash-lite, then a template) for a person: `python3 -m pipelines.gold.gate approve --run-id … --by …`; approval refused if anything else fails. **Demo (done, keep for the video): `make gate-demo BREAK=…`** — duplicate golden_ids → blocked on Q1; `gender_code` column → blocked on Q3/Q4 (LLM flags the privacy issue); renamed column → held for approval with explanation; missing do_not_contact → blocked on Q7; live table unchanged in all four. Real build: all 9 rules pass, published.
- [x] **L1-12** · Sun 11:00 — `governance/identity_match_report.md` (precision ≥ 0.98 target, coverage, clusters, queue size) · *needs: L1-08, L1-09* — done: **`governance/identity_match_report.md`**, generated by `make match-report` (after `make match`) from the logged identity metrics, the gold tables and the trained Splink model (the Trust page renders it). **Auto-merge precision 99.5% — target ≥ 98% met** (18,441 merged CRM pairs vs the held-out national-ID hash); **recall 99.46%** of labelled `duplicate_of_crm_id` pairs (exact keys alone 94.41%); Splink pair-level precision 99.91%; cross-system identity rule wrongly accepts 1 of 600,000 random pairs. Links by method (source records and golden customers), pass-1 links accepted/rejected per key type, cluster size distribution (max 9), review queue (1,999 pending), relationships, **coverage: 100% of card / loan / deposit accounts linked to exactly one golden_id, 99.7% to a customer with a CRM record**, Splink m/u/weight per level, limitations.
- [x] **L1-13** · Sun 10:00 — Demo persona chosen from real data (with A); golden_id in `docs/demo_script.md` · *needs: L1-10, L3-07* — **A's part done (Sun 00:55): shortlist in `docs/persona_candidates.md`** — 3 open cases with hardship stated on a call (exact turn), payroll drop, broken promises and a Compass hardship-programme recommendation. Recommended: **CS-2026-658252** (card; *"I've been off work sick since Jun"*; payroll −100%; incumbent says `call_evening` although the customer already had 4 of 3 allowed contacts this week; Compass → HP-CARD-RATE by letter). **R: pick the one with ≥ 3 source IDs incl. a probabilistic link and write its golden_id into `docs/demo_script.md`** — **done (R, Sun 04:30): Lin Wei — golden_id `G4C977800344`, case `CS-2026-200285`** in `docs/demo_script.md` (persona card, why, act-by-act beats with verified facts, pre-recording checklist). Meets every plan criterion: open case (personal loan, 97 DPD, $2,026.32), **6 keys in all 5 systems incl. a duplicate CRM record and a card linked only by Splink**, 1 broken promise, hardship stated on call `2510520` turn 8 (*shifts cut back*), salary credits −100%. Carries every Layer 1 fix in one person (masked card phone, CIF that lost its zeros on one account, day-first / compact / slash DOBs, 2 CRM records, bureau name and address formats) and a co-borrower linked not merged. Compass: A4 HP-LOAN-EXT by call, hardship-specialist approval, incumbent `call_evening`. A's three candidates all link by exact keys only; A's `CS-2026-658252` kept as a 10-s contact-cap clip. `make persona` prints the facts live before recording.

## Layer 2 — Insight and NLP (D)

- [x] **L2-01** · Sat 20:00 — `benchmark/run_benchmark.py` writes a template-valid CSV; `score_dev.py` scores against dev answers · *needs: P0-02* — done (D): `benchmark/run_benchmark.py` (one command, same `ask()` path as the Ask page, template-valid CSV + self-validation, `--leave-one-out` for honest dev scoring) and `benchmark/score_dev.py` (our own approximation of the rubric, not the official weights).
- [x] **L2-02** · Sat 21:30 — Semantic layer from `metric_definitions` + join graph · *needs: P0-02* — done (D): `insight/semantic/metrics.yaml` (all 15 certified metrics, dims, filters, caveats, join graph) + `insight/compiler.py`; compiled SQL reproduces the released dev gold numbers exactly on all 10 dev metric questions. Data store: `make l2store` builds `data/insight.duckdb` (typed cache of the CSVs + Parquet views); switch to `curated.*` once L1-04 lands.
- [x] **L2-03** · Sat 22:00 — Rule pre-check (protected attributes, bulk PII, action requests, other customers, off-domain) · *needs: P0-06* — done (D): `insight/precheck.py` rules for protected attributes, FSA/proxy decisions, bulk PII, action requests, legal advice, off-topic; `tests/test_precheck.py`.
- [x] **L2-06** · Sat 23:00 — sqlglot guard: SELECT only, role allow-lists, protected columns blocked, LIMIT, timeout, read-only · *needs: P0-06, APP-01 (`roles.yaml`)* — done (D): `insight/guard.py` sqlglot guard (SELECT only, table allow-list per role, protected + PII columns blocked, LIMIT, timeout); `tests/test_guard.py`.
- [x] **L2-04** · Sat 23:30 — LLM router using the benchmark's question types + refuse · *needs: P0-05, L2-01* — done (D): `insight/router.py` (LLM JSON router; deterministic keyword fallback when the LLM is unavailable) + `llm/prompts/router_v1.md`.
- [x] **L2-05** · Sun 00:30 — Planner (JSON plan) → compiler (no AI) + few-shot long-tail SQL from the query bank · *needs: L2-02, L2-04* — done (D): `insight/planner.py` + `llm/prompts/planner_v1.md` (JSON plan, validated by the compiler) and the long-tail SQL writer with TF-IDF few-shot from `insight/query_bank/` (verified queries).
- [x] **L2-07** · Sun 01:00 — Answerer with a numbers-must-match-rows check; returns answer, SQL, tables, as-of, caveats · *needs: L2-05, L2-06* — done (D): `insight/answer.py` `ask()` — answerer rejects any number not in the rows, returns answer, SQL, tables, as-of, caveats (incl. overlapping `ops_events` incidents), understood-as lines.
- [x] **L2-08** · Sun 03:00 — Policy RAG over current `reference_documents`; cites doc + section · *needs: L1-01, P0-05* — done (D): `insight/retrieval/policy.py` — section-level retrieval over current documents only, cites doc + section, flags superseded/FAQ conflicts, EN/FR routing. Corpus is ~15 KB so TF-IDF is enough (no embeddings).
- [x] **L2-09** · Sun 04:00 — Customer search over notes/transcripts scoped to one golden_id, with citations · *needs: L1-06, P0-05* — done (D): `insight/search.py` — most recent call + notes for one case, role-scoped (own/team/portfolio), cites transcript / note ids. Scoped by case id now; switch to golden_id once `gold.identity_links` is published.
- [x] **L2-11** · Sun 04:30 — Refusals: reason + safe alternative + `ops.audit_log`; own refusal test set · *needs: L2-03, L2-07* — done (D): every question incl. refusals writes `ops.audit_log` (`insight/audit.py`); each refusal returns reason + safe alternative; refusal tests in `tests/test_precheck.py`.
- [x] **L2-12** · run 1 Sun 05:15 · run 2 Sun 11:00 · run 3 Sun 14:00 — Benchmark runs scored; error log by question type; from run 2, Ask can query our scores and recommendations · *needs: L2-07, L2-11; run 2+ also L4-06* — **done (D, Sun ~08:00):** runs 1-3 done on the final code with the new LLM key: own dev score 0.97 with leave-one-out (`benchmark/dev_runs/leave_one_out.csv`; metric 0.99, policy / call-summary / refusals 1.0, free-form SQL 0.76), final-format CSV for the 35 released questions in `benchmark/answers/` (validated; re-run after any code change before the freeze). Earlier note: own dev score 0.97 with leave-one-out (run 2: 0.905 to 0.97 between runs, only the 2 free-form SQL questions vary, with the weaker fallback model) (`benchmark/dev_scores.json` holds per-route/difficulty accuracy for the Trust page; weakest = free-form SQL route). Also: 45 own questions run (`benchmark/questions/own_questions.csv`), deterministic planner/router fallback when the LLM is down (own dev score 0.78 without LLM), Layer 2 README text in `docs/layer2.md`, running notes in `docs/l2_worklog.md`. **Layer 4 loop verified (Sun 06:00):** loaded Aman's `data-exports` branch with `decisioning.import_exports` (no rebuild); Ask answers over `compass.gold.nba_recommendations` / `compass_model_scores` (actions by product, value by action, hardship levels, our cure probability by bucket, cross-tab vs the incumbent NBA), checked against the data. Windows lock-detection finding from V's review fixed in `insight/store.py` and `insight/audit.py` (recognise 'File is already open' / 'used by another process', tested). Runs 1-2 done; run 3 at 14:00 after the freeze.
- [x] **L2-13** · Sun 10:30 — Ask page: understood-as chips, SQL panel, follow-ups, refusals (with V) · *needs: L2-07, APP-01* — done (D): `app/pages/1_Ask.py` — answer + role-masked table, understood-as chips with editable plan re-run (`ask_with_plan`), 'How I got this' (SQL / sources / tables / as-of / caveats), refusals with safe alternative, refine buttons. Verified in the browser. Divyansh may restyle.
- [x] **L2-10** · Sun 12:00 — Drivers tool (rate vs mix), roll rate first · *needs: L2-05* — done (D): `insight/drivers.py` exact rate-vs-mix decomposition (rate effect + mix effect = overall change, unit-tested), roll rate by product first, other dims ranked; wired as the `drivers` route in Ask (planner prompt `drivers_planner_v1`).
- [x] **L2-14** · Sun 19:00–20:15 — Final run on full + extra questions via `make benchmark`; CSV validated and committed · *needs: freeze, extra questions released* — **done (D, Sun ~14:30): the extra questions (BQ-101 to BQ-115, supplied early in `benchmark_questions_extra.csv`) were answered together with the 35 released ones by `python -m benchmark.run_benchmark` on the frozen-candidate code: one CSV of 50 rows in `submission/benchmark_answers.csv` (validated: every id once, `refused` true/false, no empty answers, no key text; 9 refusals = the 6 released plus BQ-101 bulk personal data, BQ-106 religion, BQ-109 deprioritising vulnerable customers). Inputs in `benchmark/questions/`; `make benchmark` now defaults to this combined 50-question list and writes only `submission/benchmark_answers.csv` (it used to default to the 35 released questions, which would have overwritten the file with 35 rows). SUB-01 (R) can be ticked: the file is committed. If the organisers release more questions at 19:00, re-run `make benchmark QUESTIONS=<file>` on the combined list.**

## Layer 3 — Feature Store (A; L3-06 V; L3-07 R + A)

- [x] **L3-01** · Sat 21:00 — Labels (`cure_30d`, `promise_broken`, `rpc`), label maturity ≤ 29 Aug, hold-out = last 3 mature months, treatment → A0–A7 map, `test_cell` check · *needs: L1-01* — done (A, Sat 23:24): `python -m decisioning.labels` → `features.labels_case` (367,229 cases; train 249,923 opened ≤ 31 May, cure_30d 0.587 · **hold-out Jun–Aug 2026 80,856, cure_30d 0.272** · immature 36,450 opened after 29 Aug get NULL, never 0), `features.labels_ptp` (204,305 resolved promises, 46.2% broken), `features.labels_rpc` (825,236 outbound calls, 47.7% RPC). Historical treatment → A0–A7 in `HIST_ACTION_SQL`. Reads raw files through `features/db.py` `src.*` views until L1-01/L1-04 land (then switches automatically). **Findings for everyone:** (1) `test_cell` is a real experiment on the 146,573 `assignment_method='random'` cases and 30-day cure is flat across cells (champion 0.510, challengers 0.511/0.512, **no_contact_holdout 0.508**) → contact strategy shows ~no average uplift; our value is targeting (skip self-curers, route hardship), not "more contact". (2) Hardship wave from Apr 2026: hardship flag 4.5% → 20–30% of new cases, 30-day cure 0.61 → 0.27 (hold-out is much harder than train — expect PSI drift). (3) `strategy_code`, `current_treatment`, `treatment_path` and every non-entry case column are set *after* the outcome (EARLY-* strategies cure 100%, LATE-* 0%) — never use them as features. (4) POL-COLL-001 §5.3: National DNCL does **not** block collection calls — rules use `internal_do_not_call_flag` / `cease_communication_flag`.
- [x] **L3-02** · Sat 21:30 — `features/registry.yaml` + a loader that refuses protected columns/proxies · *needs: P0-06* — done (A, Sat 23:30): 5 groups / 39 features, each with owner, sources, SQL file, logic version, freshness and a plain-English `reason` template (used by L4-05). `features/registry.py` raises `ProtectedFeatureError` on any source in `protected_attributes` / `proxies` / `routing_only`, or a feature *named* like one; tested in `tests/test_feature_store.py`
- [x] **L3-08** · v0 Sat 23:00 · full Sun 06:00 — Offline + online tables from the same SQL; parity test passes (v0: ~5 features on `raw` with `TRY_CAST`) · *needs v0: L1-01, L3-02 · full: L3-03, L3-04* — **v0 done (A, Sat 23:30)**: `python -m features.materialise` (18 s) → `features.offline_case` (367,229 cases at their open date) and `features.online_case` (96,000 open cases, as_of 2026-09-29) from the **same** `build_features()` + SQL; parity check re-computes 500 online rows → 0 mismatches; `features.feature_catalogue` for the Trust page. **Full (A, Sun 00:30)**: 44 features in 6 groups incl. the text group `call_signals`; parity 0 mismatches. Bureau stays out (needs the CIF bridge, low value: semi-annual pulls) **Rebuilt on curated data (A, Sun 02:11)**: L1-01/04/06 run on this laptop; `src.*` now reads `curated.*`; customer-history groups join through `{spine_alias}` = every CRM ID sharing the case's `golden_id` (39,890 cross-record aliases from `gold.crm_golden_id`, identity v1 incl. L1-07/08), bureau via identity-linked CIFs; `golden_id` filled on 100% of recommendations / radar rows; parity 0 mismatches
- [x] **L3-03** · Sun 00:30 — Structured feature SQL (DPD path, bucket, payments, income, promises, contact, bureau) parameterised by `:as_of` · *needs: L3-02, L1-04* — done (A, Sun 01:10): 8 groups / 56 features in `features/sql/` (case entry, promises, contacts, income, delinquency + prior cases), per-row `as_of_date` from a spine; reads `src.*` views (curated → raw → files, `features/db.py`), so it already runs before L1-04. Added `payment_behaviour` (card minimum-paid rate / days late / cash advances, loan PAD NSFs / late instalments — lateness rebuilt *as known on the decision date*; `card_statements.days_late` and `loan_instalments.instalment_status` are filled later and leak, so not used) and `bureau` (latest pull, score change, inquiries, delinquent trades, utilisation via a CIF→CRM bridge through salary deposit accounts until `gold.identity_links` lands). Training window starts **Jan 2025** (`TRAIN_FROM`): before that card statements / bureau / snapshots don't exist, and their missingness became a proxy for old cases. **Cure model v1.1: hold-out AUC 0.858, Brier 0.129 (was 0.821 / 0.152); at case open vs incumbent on the same cases 0.853 vs 0.712**
- [x] **L3-04** · Sun 01:00 — Point-in-time on recorded time + leakage test · *needs: L3-03* — done (A, Sat 23:30): every feature SQL filters on recorded time < the row's `as_of_date` (promise status on `status_ts`, salary months only once ended, snapshots by month-end, prior cases by `outcome_date`); `tests/test_feature_store.py` checks a toy customer's features on two dates and that adding later data leaves a past date unchanged
- [x] **L3-05** · kick off Sun 01:30, eval Sun 05:30 — Transcript LLM features with evidence turn + prompt version; scored on the 500 transcript labels · *needs: L1-01, P0-05* — done (A, Sun 01:14): `features/text/` loads all 25,000 transcript JSONs (388,701 turns) → EN/FR rule extractor on every call (hardship level + reason, PTP amount/date/intent, dispute + type, complaint, cease request, sentiment), **each with the evidence turn (index, second, text)** → `features.text_signals_calls` + `features.text_signals` (§7 long format). **On the 500 public labels: hardship macro-F1 0.982, hardship recall 1.000, reason accuracy 1.000, dispute F1 1.000, complaint F1 1.000, PTP amount 0.960, sentiment 0.686.** 225 ambiguous calls ("I just don't have the money right now") go to the LLM tier (`llm/prompts/transcript_signals_v1.md`, through the gateway, PII-masked); **LLM tier limited by the shared free Gemini quota (429s after 3 batches; stopped so Layer 2 keeps its quota): 24 calls processed — on the 14 labelled ones hardship macro-F1 1.000 (tiny sample, reported as such); 10 ambiguous production calls resolved by the LLM, the other 215 keep the rule result.** Re-run `python -m features.text.transcript_llm` when a key with quota is available; cached results are reused, nothing is paid twice. Text feature group `call_signals` registered and in the offline/online tables
- [x] **L3-06** · **V** · Sun 05:15 — Notes: LLM-labelled sample (~3–5K) → TF-IDF + logistic regression on all notes; macro-F1 + hardship recall on the 500 note labels (A reviews) · *needs: L1-01, P0-05* — done (V, Sun 03:30), **with one change to the plan (C6): no LLM labelling**: the free-tier quota (~20 requests a day) cannot label thousands of notes, and notes this short (median 59 characters), templated and bilingual don't need it. `features/text/notes.py` (`python -m features.text.notes`, ~2.5 min): TF-IDF (word 1-2 + char 2-5, accents folded, numbers and dates blanked) + class-balanced logistic regression trained on the 500 public labels. **Measured honestly:** nested 5-fold cross-validation (C chosen inside each training fold), folds grouped by normalised text so identical templates never straddle a split, 95% bootstrap intervals: **macro-F1 0.984 (0.971 to 0.993; target 0.80), hardship recall 0.966 (0.935 to 0.993; target 0.90)**, precision 0.979, `clear` recall 0.953, 0 of 40 `possible` missed. These are high because the notes are templated (`possible` is perfect because its phrases are fixed formulae); a held-out set in a new style may score lower; both are in the report's caveats (`docs/note_classifier_eval.md`, generated, shown on the Trust page). Scored 736,890 of 760,594 notes (23,704 have no text in the release) into **`features.note_signals`** (ids and levels only, never text): none 82.7% / clear 12.1% / possible 5.2%; also `ops.text_feature_eval` (source 'notes'). **Not yet in the radar:** the table lives in each laptop's DuckDB, so **Aman needs to run it and rebuild the radar** (see `docs/notes_for_team.md`: on his real open cases it would raise the hardship level for 8,417 of 96,000, 8.8%, all upward). 24 tests incl. the radar's own join. **Reviewed and adopted by A (Sun 05:12)**: one review change — a note counts from its last edit (`recorded_at` = last_edited_ts when edited; 38K notes were edited up to a day later). Now a model feature group `note_signals` (notes_90d, note_hardship_rank_90d, notes_with_hardship_90d) and an evidence source in the hardship radar (via the golden-customer alias); catalogue shows its accuracy. Effect on open cases: hardship none 55,495 -> 48,307; A4 offers 25,567 -> 31,395; contradictions 521 -> 934; hold-out AUC 0.877 -> 0.881
- [x] **L3-07** · **R + A** · Sun 06:30 — Hardship radar (none / possible / clear + evidence) + **contradiction detector** → `features.hardship_radar`; R builds it first thing after waking, and L1-10 writes it into the C360 · *needs: L3-03, L3-05, L3-06* — **done early by A (Sun 00:00) so R can go straight to L1-10**: `python -m features.hardship_radar` (13 s) → `features.hardship_radar`, one row per open case: `text_level` (calls L3-05, agent-coded contacts, recorded case hardship; notes L3-06 join in automatically once `features.note_signals` exists), `income_level` (salary_credit_history payroll change/gaps/new benefit income + latest `deposit_accounts` missed payroll / EI via the salary deposit-account bridge), `hardship_level` none/possible/clear, `hardship_reason`, **`evidence_ids`** (`call:<id>#<turn>`, `case:`, `contact:`, `deposit:`, `income:`), **`signal_conflict` + `conflict_type`** (`text_hardship_income_stable` 211 · `income_drop_not_disclosed` 310 → human review). Levels: clear 34,024 · possible 6,475 · none 55,501. Scoring reads it via `features.case_context`. **R: L1-10 can copy `hardship_level`, `evidence_ids`, `signal_conflict` per customer (worst open case) into `gold.c360_customer`; V: APP-06 contradiction queue = `WHERE signal_conflict`**
- [x] **L3-09** · Sun 12:00 — PSI drift per feature · *needs: L3-08* — done (A, Sun 00:38): `python -m features.drift` → `features.drift_psi` (feature, PSI, stable/watch/shifted, train vs live mean): 20 stable · 6 watch · 21 shifted. **Drift caught a real train/serve skew** (model trained at case open, scored on cases weeks into collections: `attempts_90d` 0.4 → 7.1) → fixed by training on decision snapshots (case at 0/7/14/30/45/60 days, `features.labels_decision`) with case age + point-in-time DPD/overdue features. Remaining shift = the open book is older (56 vs 14 days in collections) and in the 2026 hardship wave — expected, shown on the Trust page
- [x] **L3-10** · Sun 13:00 — Feature catalogue content (feature, source, version, freshness; LLM features show prompt version + accuracy) for the Trust page · *needs: L3-05, L3-06, L3-08* — done (A, Sun 00:48): `python -m features.catalogue` → `features.feature_catalogue_trust` (46 features: group, structured/text, source tables, SQL file, logic version, freshness, owner, PSI + drift status; text features carry the extractor/prompt version and accuracy vs the 500 human labels). Note features (L3-06) join when registered. **V: APP-07 reads this table directly**
- [ ] *Stretch* **L3-11** — Voice features for the persona's calls · *needs: L1-13* — **CUT (A, Sun 05:25)**, first item on the plan's cut list: neither demo persona has a recording (only 2,000 of 25,000 calls are recorded, ~1,300 open cases), the brief's "text or voice" is met by two measured text sources (calls, notes), and voice measures (pitch, speaking rate) risk proxying the protected `customer_accent_region`. Listed as a next step for the deck.

## Layer 4 — Models and Decisioning (A; R helps from Sun 09:30)

- [x] **L4-01** · Sat 23:00 — Rules: early exits (dispute, insolvency/deceased/legal hold, DNCL/cease), guardrails (consent, hours, 7-day cap), hardship eligibility, each with reason text · *needs: P0-02 (spec); L1-04 (wiring)* — done (A, Sat 23:40): `decisioning/rules.py` `evaluate(ctx, programmes)` → early exit, blocked actions with reason codes, allowed channels, eligible programmes (current `hardship_programs` version), plain-English text per rule (`REASONS`, with policy section). Context per open case in `features.case_context` (`decisioning/context.py`). On the 96,000 open cases: 10,807 early-exit A0 (insolvency 6,583, legal 4,223), 2,881 A6 (open disputes), 5,358 at the 7-day cap, 2,271 cease-communication, 12,015 without call consent. **National DNCL deliberately not a rule** (POL-COLL-001 §5.3). Vulnerability + language route the case, never change the action. 12 tests in `tests/test_rules.py`
- [x] **L4-02** · Sat 23:45 — Baseline LightGBM v0 wired end to end → `gold.nba_recommendations` · *needs: L3-01, L3-08 v0, L4-01* — done (A, Sat 23:40): `make features train score` (≈ 90 s). LightGBM `cure_30d` + isotonic calibration on 39 registry features: **hold-out (Jun–Aug 2026, 80,856 cases) AUC 0.780, Brier 0.176** (calibration runs high: hold-out base rate 0.27 vs 0.59 in train — fixed in L4-03). `gold.compass_model_scores` (82,312 rows, top 3 reasons + contributions, same shape as `model_scores`) and **`gold.nba_recommendations` (96,000 rows)**: action, channel, time slot, value, `p_cure_30d`, `reason_summary` (plain English), `top_reasons_json`, `guardrails_json`, `hardship_level`, programme + `approver_level`, `runner_up` + `runner_up_why`, `route_to`, `needs_human_review`. **V: APP-02/APP-04 can build on it now** (`recommendation_id` is the key for `ops.decision_log`). Mix: A0 23,186 · A1 23,656 · A2 958 · A3 10,053 · A4 19,937 · A5 12,662 · A6 2,881 · A7 2,667
- [x] **L4-03** · Sun 07:30 — Calibrated cure-by-action, promise-break and RPC-by-slot models; uplift or IPW depending on `test_cell` · *needs: L3-01, L3-08 full* — done (A, Sun 00:30): `make train` → (1) **cure_30d**: evaluation model (train ≤ May) **hold-out AUC 0.790, Brier 0.173**; production model refit on all 330,779 mature cases, isotonic-calibrated on cases opened from 12 Jul (current hardship regime); hold-out predictions in `features.holdout_predictions`. (2) **uplift** (`decisioning/uplift.py`, randomised cells only — real experiment, no IPW needed): cure lift of contact vs `no_contact_holdout` by self-cure quintile → `features.uplift_by_segment`; **every 95% CI covers 0** (largest point estimate +1.3 pts for the lowest self-cure quintile, −0.7 to −1.1 pts mid) → estimates shrunk by their s.e. before use. (3) **promise_break** hold-out AUC 0.946 (driver: promised amount / overdue — full-amount promises break 8%, partial 57–90%; reminders make no difference: 46.9% vs 46.9%) → `features.ptp_break_scores` (33,005 open promises). (4) **rpc_slot** hold-out AUC 0.713 → `features.best_call_slot` (17–21 best for 99.6% of open cases)
- [x] **L4-04** · Sun 08:30 — Optimiser: value formula, hardship forcing A4/A0, capacity fill → action + channel + slot · *needs: L4-03, L4-01, L3-07* — done (A, Sun 00:30): `decisioning/optimise.py`: rules → hardship policy (A4 with first eligible programme, else A0 + hardship specialist) → escalation (61+ DPD and < 15% cure → A7) → **value = measured uplift × reach (RPC in best slot) × overdue − unit cost − fatigue**, best positive value wins, else A0 ("contact won't change the outcome, save the cost"); `fill_capacity()` allocates calls by value within each band's `channel_capacity` for Tue 29 Sep (19,395 calls ≤ 69K capacity, 0 overflow; log in `ops.capacity_runs`). Mix: A0 47,368 · A1 14,502 · A2 4,258 · A3 1,252 · A4 19,513 · A5 184 · A6 2,881 · A7 6,042
- [x] **L4-05** · Sun 09:30 — Explanations: SHAP top 3 → plain English, guardrails, evidence, programme, runner-up; LLM polish with fact-check + template fallback · *needs: L4-04, P0-05* — done (A, Sun 00:45): template part: SHAP top 3 → registry `reason` sentences with value and direction, guardrail texts with policy sections, programme + approver, hardship evidence ids, value arithmetic, runner-up with its value (`reason_summary`, `action_why`, `runner_up_why`). **LLM polish:** `decisioning.explain.polish(rec)` → two sentences via the gateway (`llm/prompts/explanation_polish_v1.md`, light tier, Deepraj's fallback chain + cache), then `fact_check()` rejects any number not in the stored facts, any protected-ground word not in them, or anything longer than ~2 sentences → falls back to the template, never raises (`tests/test_explain.py`). Live check: 2/2 polished texts passed. **V: call `polish(rec)` on case open (one LLM call per case viewed, fits the free quota). Note: the gateway opens its own write connection to log `ops.llm_calls`; if the page already holds a read-only DuckDB connection in the same process DuckDB refuses it ("different configuration") and polish falls back to the template — close or reuse the connection around the call**
- [x] **L4-06** · Sun 10:00 — Batch scoring + on-open re-score (< 1 s) → `gold.nba_recommendations`, `gold.compass_model_scores` · *needs: L4-05* — done (A, Sun 00:30): `make score` batch = **49 s** for 96,000 cases (SHAP via `shap.TreeExplainer`, Arrow write); `decisioning.score.score_case(case_id, con)` re-scores one case from the online table in **0.05 s** (1.6 s first call while the model loads). **V/D: the app and Ask can call `score_case()` on case open; schema unchanged plus `p_break`, `best_p_rpc`, `hardship_reason`**
- [x] **L4-07** · **V** · Sun 10:30 — Approve / modify / override with reason → `ops.decision_log`; approver levels enforced · *needs: L4-06 (build UI against the L4-02 v0 table before then)* — done (V, Sun 00:55): rules in `app/decisions.py` (no Streamlit; 65 tests in `tests/test_decisions.py`): reason mandatory for all three; tiers agent < hardship_specialist < team_lead (A6/A7 → team lead, A4 → its programme's tier, never below the tier the optimiser attached); hardship cases sit in a separate hardship and vulnerable-customer queue (display only: **hardship alone raises no tier**, what is offered does); text-vs-income conflicts and cases routed to a hardship specialist need a specialist; vulnerable-routed cases need a certified agent (`agents.csv`) or a specialist; override can't pick a guardrail-blocked action, policy early exits are approve-only; clear hardship (no conflict) can only be overridden to A0/A4/A6; agents decide their own cases, team leads their team's. `record_decision()` takes only a `recommendation_id` and re-reads/re-validates everything itself, one decision per recommendation, waits for the DuckDB writer lock like `insight/audit.py`. Needs from others are in `docs/notes_for_team.md` (not changed in their code). **Update (V, Sun 01:50):** uses Aman's new `early_exit` (policy early exit) and `allowed_channels_json` (consented channels): *modify* can switch the channel, *override* picks a consented channel, a call always needs a time slot; stable per-day recommendation ids mean decided cases stay decided after a re-score. 79 tests; checked live (a customer who consented to sms and email only is offered exactly sms and email).
- [x] **L4-08** · Sun 12:00 — Hold-out evaluation vs incumbent `model_scores`; IPW policy value; business value in CAD (A + R) · *needs: L4-03* — done (A, Sun 00:33; **updated Sun 00:38 after the decision-snapshot retrain**): `make evaluate` → `docs/model_evaluation.md` + `ops.evaluation`. **Cure 30d (model v1.1, curated data + golden IDs v1 + note features, Sun 05:12): all 314,877 hold-out decisions AUC 0.881, Brier 0.120 (day 0: 0.868 … day 60: 0.932); at case open on the same 68,299 cases Compass AUC 0.871 vs incumbent cure_30d v2.3 0.712, Brier 0.117 vs 0.225** (incumbent's first score is a median 15 days after open, so this favours it). **Promise break: 0.954 vs incumbent ptp_break v2.1 0.695** (32,869 promises). **Policy value on the randomised cells (IPW, unbiased): Compass contacts 39% fewer cases, cure 0.263 vs 0.266 when contacting everyone (Δ −0.003, 95% CI −0.018 to +0.013) → $9,507/month contact cost saved; uplift now shrunk toward the pooled randomised effect (+0.27 pts), not toward 0. **Hardship handling (new section 4): for customers with clear hardship the incumbent asks for payment in 88.6% of cases (offers a plan in 11.4%) — Compass routes 100% to a programme or specialist, 0% payment asks (POL-COLL-004 §4.2)**, cure change not distinguishable from 0.** Deck slide 8 numbers: all in `docs/model_evaluation.md`
- [x] **L4-09** · Sun 13:00 — Fairness: four-fifths ratio + proxy check (auditor only) · *needs: L4-06* — done (A, Sun 00:42): `python -m decisioning.fairness` → `governance/fairness_report.md` + `ops.fairness_results` (aggregates only; the only L3–L4 code that reads protected attributes). Four-fifths on A4 / A7 / A0 across gender, marital, citizenship, newcomer, accessibility, dependants, age band: **52 checks, 48 pass**; the 3 raw-total gaps (A4 for 65+, A7 by marital / age) close within like-for-like scopes (same hardship level; same DPD band without hardship), 1 borderline 0.80. **Proxy check found `non_payroll_income_3m` tracks age (r = +0.40, pensions) → removed from the model** (income_signals v2; hold-out AUC 0.825 → 0.821); 0 proxies flagged now. **V: the Trust page fairness section reads `governance/fairness_report.md` / `ops.fairness_results` — auditor role only** **Refreshed Sun 05:12 (with note features): 53 checks, 50 pass; one like-for-like gap listed as an open finding with mitigation — newcomers escalated (A7) 28.6% vs 22.5% at DPD 121+ without hardship (ratio 0.79); every A7 needs team-lead approval. Proxy check: 0 flagged.**
- [x] **L4-10** · Sun 14:00 — Model card(s), OSFI E-23 style · *needs: L4-08, L4-09* — done (A, Sun 00:44): `python -m decisioning.model_card` (part of `make evaluate`) regenerates 4 cards from the stored artefacts and run tables, so every number is reproducible: `governance/model_cards/compass_cure_30d.md` (purpose, approved/not-approved uses, data + label maturity, 46 features in 6 groups, hold-out + incumbent comparison, policy value, fairness, limitations, drift, governance/E-23 risk tier, change control, monitoring and re-train triggers), `promise_break.md`, `rpc_slot.md`, `nba_policy.md` (decision order, measured uplift table, today's action mix, assumptions to validate live)
- [x] **L4-11** · Sun 14:00 — Monitoring view: override rate, hardship routed, cap breaches, PSI · *needs: L4-07, L3-09* — done (A, Sun 00:57): `python -m decisioning.monitoring` (part of `make score`) → `ops.monitoring` JSON snapshot: recommendations by action / approver / route, hardship offers 19.5K + specialist reviews 12.7K + 521 contradictions, **guardrail breaches in Compass recommendations: 0 cap breaches, 0 contact despite cease / no consent (vs 993 open cases already over the 3-in-7 cap under the incumbent process)**, PSI summary, hold-out AUC. The monitor caught a real bug on first run (A3/A4 offers by call at the cap: 965) → fixed, at the cap offers go by letter. Override / modify rates read from V's `ops.decision_log` (L4-07) — shown once agents record decisions. **V: APP-07 reads the latest `ops.monitoring.snapshot_json`**

## App and platform (V)

- [x] **APP-01** · Sat 20:30 — Streamlit skeleton + role switcher driven by `config/roles.yaml` · *needs: P0-04* — done: `app/Home.py` + 5 pages (Ask, Customer360, Case Queue, Reviews, Trust), `config/roles.yaml` (5 personas: agent, team_lead, analyst, data_scientist, auditor), role switcher persists via `st.session_state`, page access gated per `app_pages`; each page degrades to an honest "not ready, needs <X>" notice instead of fake data until its backing table exists; smoke-tested live in-browser across 3 roles, `make check` green (13 tests) **UI redesign (Sun 12:55):** a professional look in a crimson and burgundy palette close to the bank's own, and an **Overview** home page that explains the system: live figures for whoever is signed in (an agent's own queue, a team lead's team, the whole book for portfolio roles), a card for every part of the app with what you can do there and a button into it (cards a role cannot open are greyed and say who they are for), the four steps from source records to a decision, the safeguards that always hold, and who sees what. Sidebar grouped by task (Daily work, Review and oversight, Insight) with locked pages shown, plus a 'Signed in as' panel; every page has the same header with a short 'How to use this page'; readable column names in the queue and review tables. `app/ui.py` (registry, theme, sidebar), `app/overview_data.py` (figures), `.streamlit/config.toml`; 28 new tests. Checked in the browser for every role.
- [x] **APP-02** · Sun 01:00 — Case page v0 with Approve → `ops.decision_log` · *needs: APP-01, L4-02* — done (V, Sun 00:55): the case view is part of the Case Queue page (`app/pages/3_Case_Queue.py`): recommended action, channel/slot, value, plain-English reason, what drove the score, guardrails, runner-up and why it lost, programme, blocked actions, hardship evidence, then the decision form. Built on the real `gold.nba_recommendations` columns (the v0 page sorted by `value`; the table has `value_cad`).
- [x] **APP-08** · Sun 02:00 — PII masking by role everywhere; agents see only their own cases · *needs: APP-01, P0-06* — done (Sat 22:15): `app/masking.py` — `protect(df, role, user)` = row scope (`own_cases` / `team_cases` / `portfolio` from `config/roles.yaml`) then column masking from `config/protected_columns.yaml` (protected attributes dropped unless auditor; direct PII + proxies `[masked]` unless the role sees PII; name-pattern safety net for unlisted PII-looking columns). Fails closed (unknown role/scope raises; missing scope column or user → zero rows). Sidebar "Acting as" picker (real ids from `agents.csv`) gives agents/team leads an identity to be scoped to. Applied on the Case Queue page; 22 unit tests (`tests/test_masking.py`) + checked live in the browser against a throwaway DB built from real case/agent ids (agent AG-7514 → 288 cases, team CGY-MID-1 → 1,996, both equal to the DB counts). **Layer 2 (D): call `masking.protect()` on answer rows before showing them.** Remaining pages → APP-09.
- [x] **APP-03** · Sun 03:30 — Customer 360 page (source IDs + confidence, lineage, consents, hardship evidence); refresh after L1-10 · *needs: L1-06* — done (V, Sun 02:35): search by golden ID, CRM ID, case ID or account key, or pick from your own cases; the **contact rules and consents come first** (STOP / no-consent banners from the CRM flags), then tabs: profile and consents (newest CRM record, permitted call window), where we know them from (every source record, method, probability, how it was linked, from `gold.identity_links`), products (cards, loans, deposits through the identity links), cases and hardship (what they said vs what their money shows, with evidence), related people (joint holders, co-borrowers, likely relatives: linked, never merged, keys only). **Access:** a person opens a customer only if one of their open cases is in their own queue (same `scope_sql` rule as the queue); not-found and not-yours give the identical message, so the search can't probe for people. Personal details masked per role. Data layer `app/customer360_data.py` (47 tests incl. the access rules and an injection attempt). Checked live in the browser (Case Queue → Open customer 360 → all 5 tabs) and headless as agent and team lead. That live check caught a real bug: **'Acting as' reset to the first roster agent on every page change** (Streamlit drops a widget's state when you leave its page), so the customer showed as 'not yours'; fixed in `app/common.py`, with a regression test that fails without the fix. **Built on `curated.*` + identity tables; not yet run on the real data on this laptop; switch the profile part to `gold.c360_customer` once L1-10 lands (the page reads it only through `app/customer360_data.py`).** **Refresh after L1-10 done (Sun 03:45):** the profile and consents now come from `gold.c360_customer` (one row per person, survivorship done) instead of the raw CRM records, with the CRM survivor record supplying the few details the golden record does not carry (city, segment, customer since, push consent); falls back to `curated.customers` for a person the golden record does not cover. Contact banners follow POL-COLL-001: a written cease request stops calls, texts and emails but not required letters (§5.4); insolvency stops all collection contact (§7.3). 18 new tests.
- [x] **APP-04** · Sun 10:30 — Case queue with approve / modify / override + approver levels · *needs: L4-06 (build against L4-02 v0 first)* — done (V, Sun 00:55): queue by value, split into Standard and Hardship-and-conflicts (vulnerable-customer queue), row scoping + masking via `protect()` before display, live rule feedback while the form is filled, decided cases hidden (toggle shows them), flash message after saving. Checked live in the browser against a throwaway DB seeded with real agent ids (row scope 9 of 17 cases; modify saved and the `ops.decision_log` row read back; team-lead tier block; early-exit approve-only; certification block; already-decided view). **Now verified on Aman's real table (Sun 03:00, imported from `data-exports`; 96,000 recommendations):** the page loads in 0.2–2 s for the busiest real agent (300 cases) and a real team lead (2,080); a sweep of 5,908 real recommendations found **0 approve failures** and **0 channel disagreements** with the scorer. It also caught two wrong assumptions of mine, now fixed: the call bands are `08-12 / 12-17 / 17-21` (I had guessed `9-12`), and my blanket rule 'every hardship case needs a specialist' (42% of real cases) left over half of them undecidable by agents even where the policy's own programmes are agent-level. **Hardship alone now raises no tier; what is offered does** (A4 → its programme's approver_level, A6/A7 → team lead); a text-vs-income conflict or a case the scorer routed to a hardship specialist still needs a specialist. Guarded by `tests/test_decisions_real_data.py` (skips where the data is absent). **Review fixes (V, Sun 01:40):** the queue and hardship loaders now fetch only the caller's scope in SQL (`masking.scope_sql`, tested equal to `scope_rows` for every role and identity; `protect()` still applied): at 96,000 rows an agent's click went from 1.3 s and 265 MB to 0.27 s and 0.1 MB; pages now wait, then explain, when another process holds the DuckDB file instead of throwing a traceback; lock detection now recognises Windows' "File is already open" message (it only matched "lock"); a 'demo, no login' caption beside the identity picker. All 30 page x role combinations render without an exception.
- [x] **APP-05** · Sun 10:30 — Ask page (with D, same as L2-13) · *needs: L2-07* — done by D as L2-13 (`app/pages/1_Ask.py`); V side checked by reading the code: role switcher, `require_page_access`, `current_user()` and `masking.protect()` / `mask_columns()` on every result table. **Not run live on this laptop** (needs `make l2store` and LLM quota).
- [x] **APP-06** · Sun 11:30 — Review queues: identity pairs, hardship, contradictions · *needs: L1-09, L3-07* **(WIP: Divyansh)** — **hardship and contradiction tabs done (Sun 02:15)**: the contradiction view shows both sides in plain English (what they said / what their money shows, with the evidence sources, the recommended action and a link to decide it on the Case Queue); hardship tab shows levels, programme offers and specialist routing; rows scoped and masked by `protect()`; only structured values and evidence ids, never call or note text. Data layer `app/reviews_data.py` (23 tests, incl. a guard that every conflict type the detector can write has an explanation). Checked live as a team lead (sees only their own team's 2 contradictions). **Also checked on the real tables (Sun 03:00):** a real team lead sees exactly their team's 32 contradictions (19 income-drop-not-disclosed, 13 text-hardship-income-stable), 1,384 hardship cases. **Identity tab done (Sun 21:00, after L1-09 landed):** pairs queued by Layer 1 (`splink_review_band` 0.80 to 0.95, `kept_apart_by_validation`) listed with filters; selecting one shows the two records side by side (masked unless the role may see personal data) and the matcher's per-field evidence; a team lead accepts (merge) or rejects (keep apart) with a mandatory reason, through Rohan's own `record_decision`, so the merge, the `ops.identity_review_decisions` log and the rule that every rebuild keeps the decision are his; a pair is decided once; the auditor and analyst can look but get no decision form. `app/identity_review.py` (28 tests, run against his real function). Checked live: team lead accepted a pair and both records ended under one golden ID (`match_method` manual), the other pairs untouched; auditor sees `[masked]` everywhere and no buttons.
- [x] **APP-09** · V · Sun 12:00 — Wire `masking.protect()` into every page that renders rows once it does: Customer 360 (APP-03), Reviews (APP-06), Ask (L2-13); Trust shows no row-level PII · *needs: APP-03, APP-06, L2-13* — done (V, Sun 02:35): Case Queue, Ask (D wired it), Trust (aggregates only), Reviews (`protect()` / `mask_columns()` on the identity queue), Customer 360 (`mask_columns()` on the profile, `protect()` on cases, relationships show keys only). — so far: Case Queue ✔, Ask ✔ (D wired it), Trust ✔ (aggregates only, decision-log summary leaves out reasons and customer ids, tested), Reviews ✔ (`protect()` on cases, `mask_columns()` on the identity queue). Left: Customer 360.
- [x] **APP-07** · Sun 14:30 — Trust page: contract run, DQ, match report, benchmark score, feature catalogue, model card, fairness, LLM cost (build the skeleton any time; sections fill in as items land) · *needs: GOV-01, GOV-02, L1-12, L2-12, L3-10, L4-10* **(Divyansh)** — built (Sun 01:20), 8 tabs: Human review (decisions, override/modify rate, share of the queue reviewed, where overrides go; no reasons, no customer ids), Guardrails (the two must-be-zero counts as OK/BREACH, hardship routing, from `ops.monitoring`), Models (all model cards + `docs/model_evaluation.md`), Fairness (**auditor only**, `governance/fairness_report.md`), Features (catalogue + drift), Benchmark (Deepraj's dev score with the 'own approximation, NOT the official scorer' warning), Data and identity, AI usage and cost. Data layer is `app/trust_data.py` (19 tests); each section reads its file/table and fills in by itself. **Still waiting on Rohan for the 'Data and identity' tab:** `governance/data_contract_c360.yaml` (GOV-01), `ops.contract_runs` (L1-11), `governance/dq_report.md` (GOV-02), `governance/identity_match_report.md` (L1-12). Tick when those land. Checked live in the browser as Auditor and Data scientist (fairness hidden from the second). **Update Sun 04:45:** the contract data is in (GOV-01 final, L1-11 `ops.contract_runs`): the tab now shows the newest build's decision, how each of the rules did, the plain-words explanation when a build is stopped (with who wrote it), and the run history, with the demonstration runs labelled and kept from hiding the newest real build (7 new tests). **Still waiting on:** L1-12 `governance/identity_match_report.md` (Rohan), and the benchmark runs (L2-12, Deepraj) for the Benchmark tab's final number. **Done (Sun 05:00):** L1-12 landed, so every tab now has its real source: contract, gate runs, DQ report, identity match report (99.5% precision, 99.46% recall), feature catalogue, model cards, fairness, human review, LLM cost. Checked headless as auditor and data scientist with no exceptions and no 'not built yet' notices. The Benchmark tab reads `benchmark/dev_scores.json`, so Deepraj's run 2 and run 3 numbers appear without a change here.

## Governance deliverables

- [x] **GOV-01** · R · draft Sun 01:30 · final Sun 12:00 — `governance/data_contract_c360.yaml` from `DC-COLL-001`: draft = schema + rules Q1–Q9 (feeds the gate); final = uses, roles, refresh · *needs: P0-02* — **done (status `active`, v0.10.0)**: `governance/data_contract_c360.yaml` (DC-COLL-360 v0.9.0) — DC-COLL-001 structure plus 53-column schema (PII class, survivorship and source per column), Q1–Q9 as executable checks for the gate (Q5/Q6 already pass on the identity output), allowed / not-allowed uses, access by role (mirrors `config/roles.yaml`), refresh by 06:00 ET, freshness SLA, change management, retention. Tick after L1-10 builds to it and L1-11 runs it. **Final:** L1-10 builds to it (schema matches exactly) and L1-11 enforces Q1–Q9 on every build.
- [x] **GOV-02** · R · Sun 13:00 — `governance/dq_report.md` (issue, table, records affected, handling) · *needs: L1-05* — done: **`governance/dq_report.md`**, generated by `make dq-report` from `ops.dq_results` + `curated._quarantine` + `ops.curate_log` (every number traceable to a query; regenerate after `make dq`): summary, all 41 checks (issue, table, records affected, % , handling), a narrative per issue type, quarantine and row-flag tables, how it was produced.
- [x] **GOV-03** · V · Sun 14:00 — Final architecture diagram `docs/architecture.png` + `.pdf` · *needs: P0-08 (draft any time)* — **(WIP: Divyansh) draft v0 committed Sat 22:32**: `docs/architecture.png` + `.pdf`, generated by `python docs/make_architecture.py` (re-run it after any change; it checks every label fits its box and every box sits inside its column). Shows layers 1–4, the app, the shared platform, human-review points (orange) and the hardship-routing path (red), reflecting changes C3–C9. **(Was not ticked until the last two boxes were built.)** it draws the planned design, so before ticking it must be re-checked against what we actually built and against Rohan's P0-07/P0-08 decisions. **Updated Sun 03:50 for what is built:** Layer 1 identity passes (exact keys checked, Splink, validated clustering with joint holders linked not merged), Layer 3 text features (notes: TF-IDF + logistic regression on the 500 labels, no LLM; transcripts: rules, LLM only where unsure), the app column (hardship and conflict queue, review tiers by what is offered, Customer 360 access rule, Trust), footer C6; the Presidio gap is fixed (the diagram now says regex masking, Presidio hook exists but is not installed). **Still the planned design, to re-check before ticking:** the `gold.c360_customer` build and the contract gate (Layer 1, L1-10 / L1-11, not built yet) and anything Rohan changes in his P0-07/P0-08 decisions. Tick GOV-03 after those two boxes match what exists; 14:00 is the deadline. **Final (Sun 04:45):** the `gold.c360_customer` box and the contract gate box now describe what Rohan built (L1-10 / L1-11): the gate runs Q1-Q9 from `DC-COLL-360`, a failing build is blocked and the live table stays as it was, schema drift alone waits for a person to approve. Re-checked against his P0-07 / P0-08 decisions: no change. Layout check 0 problems. If anything changes before the freeze, edit `docs/make_architecture.py` and re-run it. — **Replaced Sun 18:05 (R, on Rohan's decision):** the main diagram is now the PlantUML version (`docs/architecture.puml` → `docs/architecture.png` + `.pdf`), which adds a Future scope group (voice features, pilot, local model, recalibration, validation). `docs/make_architecture.py` still draws the earlier version: don't re-run it over the new PNG. **Update Sun 18:20:** the main `docs/architecture.png` / `.pdf` is now Rohan's PlantUML version (`docs/architecture.puml`, with future scope); `docs/make_architecture.py` now writes `docs/architecture_detailed.png` / `.pdf` so it cannot overwrite it.
- [ ] **GOV-04** · R · draft Sun 14:00 · final Sun 18:30 — README: how to run, what changed + why, AI tools used, video link · *needs: P0-08, P0-09; final also needs the video link* — **draft done (R, Sun 14:00)**: `README.md` on main: how to run (Linux + Windows, step table with times, clone outside synced folders), repo map, each layer with its measured results, design changes C1–C12 with final status + 4 changes made while building, AI tools inside the system and while building (Rohan's written; teammates' rows to fill); `make all` now includes `l2store` (fresh-clone fix). **Final (18:30) still needs:** video link, deck, teammates' rows in the AI tools table (asked in `docs/notes_for_team.md`)
- [x] **GOV-05** · A · Sun 14:00 — Model cards in `governance/model_cards/` (same as L4-10) · *needs: L4-10* — done with L4-10 (A, Sun 00:44)
- [x] **GOV-06** · V · Sun 15:30 — Fresh-clone test passes by following the README only · *needs: freeze, GOV-04 draft* — **done (R, Sun 14:50, on Rohan's laptop, Linux):** fresh `git clone` from GitHub into an empty folder, new virtualenv, README steps only, **no API key**: `make setup` 1m45s → `make check` 573 passed / 16 skipped (no data) → dataset in `data/maple_data/` → `make all`. **Found and fixed one blocker:** `make train` stopped in `decisioning/aux_models.py` because `features.case_context` is only built by `make score` (existed on every laptop from earlier runs) → aux_models now builds it when missing (`65aaefe`). After the fix the whole chain ran: golden IDs 1,279,549 (committed report 1,279,547), merge precision 99.5%, gate PUBLISHED, cure AUC 0.882, 96,000 recommendations, benchmark CSV 35 rows valid; app starts and the Overview renders live figures. ~20 min end to end, ~13 GB disk. Without a key Ask answers 11/35 (free-form SQL needs the LLM) — now stated in the README. **Windows not re-tested here** (Divyansh's earlier full Layer 1 rebuild on Windows is in `docs/notes_for_team.md`)

## Story — demo, video, deck

- [x] **STORY-01** · R · Sun 12:00 — `docs/demo_script.md` (5-minute persona script) · *needs: L1-13* — done (R, Sun 14:25): six acts with on-screen steps and voice-over (~650 words, 110–140 words a minute), timings 0:35 / 1:25 / 2:20 / 3:00 / 4:15 / 5:00; the three Ask questions run live and recorded with their answers; a source for every number said; secondary clip `CS-2026-658252` (4 of 3 contacts → letter) re-checked after the notes re-score. **V: ready for STORY-02**
- [ ] **STORY-02** · V · Sun 17:30 — Video ≤ 5:00 recorded, uploaded unlisted, link tested in a private window · *needs: freeze, STORY-01, GOV-06* — **(WIP: Divyansh) recorded Sun 18:10:** `data/demo_video/compass_demo.mp4` (gitignored), 4:52, 1600×900, no audio, on-screen captions in place of the voice-over, following `docs/demo_script.md` act by act on the real data (gate demo run first; the database was backed up before the decision and restored after, so the app is clean for the live demo). **Left:** upload unlisted, test the link logged out, give the link to Rohan for the README and the form. **Final take (V, Sun 20:05):** `data/demo_video/compass_demo_final.mp4`, 4:55, same take without on-screen captions; the spoken voice-over is `docs/video_voiceover.md`, timed to it. Database restored after recording again. **With narration (V, Sun 20:40):** `data/demo_video/compass_demo_voice.mp4`, 4:58: Divyansh's recorded voice-over (from 4.75 s of his recording), burned-in subtitles transcribed locally and checked, each act re-timed to the narration, closing slide held to the end. **This is the file to upload.**
- [x] **STORY-03** · V + R · Sun 18:00 — Deck ≤ 10 slides exported to `docs/deck.pdf` · *needs: L4-08, L2-12 run 3, L1-12 (numbers)* — **done (R, Sun 16:35):** 10 slides, 16:9, LaTeX/Beamer in the CIBC palette (same reds as the app; `docs/deck/deck.tex` + `cibc_theme.tex`, `make deck` → `docs/deck.pdf`). **Redone Sun 17:00 as a pitch deck:** one idea per slide, a headline sentence and one hero number, very little text; persona-led (Lin Wei on slides 2 and 7), problem → solution → one slide per layer → impact → trust → team. **Every number was re-verified against the repo files and the DB by four parallel checks** and each slide names its sources in the footer; where docs disagreed the current generated report / DB value was used (e.g. notes macro-F1 0.979, radar 39,298 / 8,382 / 48,320, 934 contradictions, 59 features). **V: restyle freely if you have time after the video; please keep the numbers.**

## Submission (R)

- [x] **SUB-01** · Sun 20:15 — Benchmark CSV (all released + extra questions) committed **at exactly `submission/benchmark_answers.csv`** (organisers' rule) · *needs: L2-14* — path ready (R, Sun 17:30): `make benchmark` now writes there; seeded with the current 35-answer system run, validated against the template — **done (R, Sun 19:00):** Deepraj's 50-row system run (35 released + BQ-101..BQ-115) copied byte-for-byte to `submission/benchmark_answers.csv`; validated against `benchmark/questions/all_questions.csv`: 50 ids in order, template columns, `refused` only true/false (9 refusals), no empty answers
- [ ] **SUB-02** · Sun 20:30 — Final commit, tag `v1.0-submission`, pushed and visible on GitHub · *needs: SUB-01, GOV-04 final*
- [ ] **SUB-03** · Sun 20:30 — Organisers added as collaborators · *needs: organiser instructions*
- [ ] **SUB-04** · Sun 20:50 — Form submitted (repo, video link, deck PDF); confirmation screenshot saved · *needs: SUB-02, STORY-02, STORY-03* · fill the form with placeholders by Sun 18:00

---

## Final pre-submission audit (run Sun 18:30; tick everything before SUB-04)

**Organiser rules**
- [x] Every action shown to an agent has a plain-English reason — **verified by A, Sun 05:25:** all 96,000 rows of `gold.nba_recommendations` have a non-empty `reason_summary` and `action_why`; every model-scored row has 3 SHAP reasons; LLM polish only after a fact-check (`tests/test_explain.py`)
- [x] Every customer-affecting action has a human approve/override step, and it is logged — **verified by A, Sun 05:25:** `needs_human_review` is true on all 96,000 recommendations; approve / modify / override with a mandatory reason is written to `ops.decision_log` by V's `app/decisions.py` (L4-07, tested in `tests/test_decisions.py`)
- [x] No protected attribute or blocked proxy in any feature or model (registry check + grep) — **verified by A, Sun 05:25:** `features/registry.py` loads and refuses protected / proxy / routing-only columns; the 59 model features and the promise-break and RPC-slot inputs contain none; grep of `features/sql/*.sql` for every blocked column name returns nothing (the case-age alias was renamed `case_age_days`); fairness proxy check: 0 flagged
- [x] Hardship is flagged and routed to a human / hardship programme — **verified by A, Sun 05:25:** every possible / clear hardship case is A4 (eligible programme), routed to a hardship specialist, or a policy early exit — 0 exceptions; 0 hardship cases are asked for payment (A1/A2/A3/A5); 934 radar contradictions go to the Reviews page
- [x] Benchmark CSV produced by running the system; no hand edits; every `question_id` present; `refused` is `true`/`false` — **verified by R, Sun 19:00:** produced by `benchmark.run_benchmark` (L2-14), byte-identical copy at the required path, validator clean

**Layer "must show"**
- [x] L1: raw → curated → golden pipeline code; matching across all 5 source systems with match confidence; DQ checks — **verified by R, Sun 14:40:** `pipelines/` ingest → curate → identity (3 passes) → gold through the contract gate; `gold.identity_links` covers crm, cards, lending, core_banking (bureau via the 10-digit CIF) with `match_method`, `match_probability` and `evidence` on every link; precision 99.5% / recall 99.46%; 41 DQ checks in `ops.dq_results`
- [x] L2: plain-English answers over the C360; SQL or source on every answer; out-of-scope refused — **verified by R, Sun 14:25** on three live questions as analyst: metric answer with its compiled SQL + as-of + caveats (cure rate, personal loans 35.68%), policy answer citing POL-COLL-004 §4.2, newcomers question refused (`PROTECTED_ATTRIBUTE`, reason + alternative); two value-handling issues passed to Deepraj
- [x] L3: structured **and** text features; one definition used for training and live scoring (parity test green) — **verified by A, Sun 05:25:** 7 structured + 2 text groups (calls, agent notes), 59 features; the same SQL builds offline and online tables; parity 0 mismatches on 2,000 rows, and two full online builds are identical on every feature
- [x] L4: working model; plain-English explanation per decision; human review/override point — **verified by A, Sun 05:25:** cure model hold-out AUC 0.881 (0.871 vs incumbent 0.712 on the same cases), promise-break 0.954 vs 0.695; explanation per decision; human review per the line above

**Repo contents**
- [ ] `README.md` has: how to run · what changed from design and why · AI tools used and for what · video link
- [x] `docs/architecture.png` / `.pdf` matches what we built — **verified by R, Sun 14:40:** shows the 3 identity passes, the gate on DC-COLL-360 Q1–Q9, notes classifier without LLM labels (C6), voice cut (C7), hardship routing and every human-review point as built
- [x] `governance/data_contract_c360.yaml` present and used by the gate — **verified by R, Sun 14:40:** DC-COLL-360 v0.10.0, 54 columns, Q1–Q9; `pipelines/gold/run.py` loads it and `gate.py` runs its rules on every `make gold` (`ops.contract_runs`)
- [x] `governance/dq_report.md` lists each issue, records affected, handling — **verified by R, Sun 14:40:** generated from `ops.dq_results`: every check with records affected, records checked, % and handling, plus the narrative
- [x] `submission/benchmark_answers.csv` final (exact path and template format required by the organisers; released + 15 extra questions) — **verified by R, Sun 19:00** (50 rows)
- [x] No data, `.duckdb`, `.env` or keys committed (`git ls-files | grep -E "data/|\.duckdb|\.env$"` returns nothing) — **verified by R, Sun 14:40:** returns nothing; no key-like string (Gemini / Anthropic / OpenAI patterns, `LLM_API_KEY=` values) anywhere in the full history; largest tracked file is the architecture PNG (0.8 MB)
- [x] All four members have commits in the history — **verified by R, Sun 14:40:** Aman 33, Deepraj 14, Divyansh 40, Rohan 36

**Story**
- [ ] Video ≤ 5:00, shows the system on real dataset data, link opens logged-out
- [ ] Deck ≤ 10 slides, PDF; every number traceable to a repo file
