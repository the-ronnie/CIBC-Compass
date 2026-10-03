# AI tools log

Running log of which AI tools we used, where, and for what — required for the README's
"which AI tools we used" section and for judging transparency. Add an entry whenever
an AI tool (LLM assistant, Copilot, etc.) materially helped write code, data mappings,
or text that ships in the repo. One line per use is enough; link to the commit if useful.

| Date (IST) | Who | Tool | Used for | Where it landed |
|---|---|---|---|---|
| 2026-10-03 | Rohan | — | Repo bootstrap (plan/checklist authored by team, committed from Rohan's machine) | Initial commit |
| 2026-10-04 | Rohan | Gemini (`gemini-flash-lite-latest`, via `llm/gateway.py`) | Drafted the raw → standard identity field mapping (L1-03) from column metadata and value shapes only; every line verified on the data and human-reviewed, 4 of 46 lines corrected | `config/field_mapping.yaml` |
