# AI tools log

Running log of which AI tools we used, where, and for what — required for the README's
"which AI tools we used" section and for judging transparency. Add an entry whenever
an AI tool (LLM assistant, Copilot, etc.) materially helped write code, data mappings,
or text that ships in the repo. One line per use is enough; link to the commit if useful.

| Date (IST) | Who | Tool | Used for | Where it landed |
|---|---|---|---|---|
| 2026-10-03 | Rohan | Claude Code | Repo bootstrap and Phase 0: committed the team's plan and checklist, dataset download and checksum check against `MANIFEST.csv`, `requirements.txt` / Makefile fixes, TBC checks in the data | Initial commit, `docs/tbc_resolved.md`, `Makefile` |
| 2026-10-04 | Rohan | Gemini (`gemini-flash-lite-latest`, via `llm/gateway.py`) | Drafted the raw → standard identity field mapping (L1-03) from column metadata and value shapes only; every line verified on the data and human-reviewed, 4 of 46 lines corrected | `config/field_mapping.yaml` |
| 2026-10-03/04 | Rohan | Claude Code | Wrote and debugged Layer 1: ingest with lineage, profiling, curation and quarantine, the three identity passes (exact keys, Splink, validated clustering), review queue, golden record, contract gate, persona script; with their tests | `pipelines/`, `tests/test_*` (Layer 1) |
| 2026-10-04 | Rohan | Claude Code | Found data issues by querying the profile and raw tables (lost CIF zeros, wrong account→CRM links, REL-0926 channel rename, masked card phones, DNCL vs cease); proposed fixes Rohan accepted or changed | `governance/dq_report.md`, `pipelines/dq/checks.py` |
| 2026-10-04 | Rohan | Claude Code | Drafted documents from pipeline outputs: data contract, DQ and identity report narratives, `docs/layer1.md`, `docs/demo_script.md`, `README.md`; kept `CHECKLIST.md` and `docs/notes_for_team.md` current | `governance/`, `docs/`, `README.md` |
| 2026-10-04 | Rohan | Gemini (`gemini-flash-lite-latest`, via `llm/gateway.py`) | Contract gate: plain-English explanation of a schema change for the approver (template fallback) | `pipelines/gold/gate.py`, `llm/prompts/schema_drift_explanation_v1.md` |
| 2026-10-03 | Divyansh | Claude Code | Phase 0 platform: the LLM gateway (provider switch, PII masking before any call, call log, budget cap), `config/roles.yaml` and `config/protected_columns.yaml`, repo hygiene fixes | `llm/gateway.py`, `config/`, `tests/test_gateway.py`, `tests/test_roles.py` |
| 2026-10-03/04 | Divyansh | Claude Code | Wrote and tested the Streamlit app: role switcher, row scoping and masking, Case Queue with the review decision rules and `ops.decision_log`, Customer 360, review queues incl. identity accept / reject, Trust page | `app/`, `tests/test_decisions.py`, `tests/test_customer360_data.py`, `tests/test_reviews_data.py`, `tests/test_trust_data.py`, `tests/test_identity_review.py` |
| 2026-10-04 | Divyansh | Claude Code | Agent-notes hardship classifier (L3-06): TF-IDF + logistic regression on the public labels, grouped cross-validation, evaluation report (no LLM labelling) | `features/text/notes.py`, `docs/note_classifier_eval.md`, `tests/test_note_classifier.py` |
| 2026-10-04 | Divyansh | Claude Code | Checked the app against the real tables and a full Layer 1 rebuild on Windows; findings passed to teammates (Windows lock detection, import crash, unassigned cases, review-band wording, differences between rebuilds) | `docs/notes_for_team.md` |
| 2026-10-04 | Divyansh | Claude Code | Architecture diagram generator; UI redesign (theme, grouped sidebar, Overview page with live figures) | `docs/make_architecture.py`, `docs/architecture.png/.pdf`, `app/ui.py`, `app/overview_data.py`, `.streamlit/config.toml` |
| 2026-10-03/04 | Divyansh | Claude Code | Kept `CHECKLIST.md` and `docs/notes_for_team.md` current and followed teammates' commits | `CHECKLIST.md`, `docs/notes_for_team.md` |
