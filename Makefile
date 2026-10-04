# Windows: make PYTHON=python <target>
PYTHON ?= python3

.PHONY: setup ingest profile curate match match-report persona splink dq dq-report gate-demo gold features train score app benchmark test check all l2store evaluate deck

setup:
	$(PYTHON) -m pip install -r requirements.txt
	test -f .env || cp .env.example .env

ingest:
	$(PYTHON) -m pipelines.ingest.run

profile:
	$(PYTHON) -m pipelines.dq.profile

curate:
	$(PYTHON) -m pipelines.curate.run

match:
	$(PYTHON) -m pipelines.identity.run

match-report:
	$(PYTHON) -m pipelines.identity.report

splink:
	$(PYTHON) -m pipelines.identity.probabilistic

dq:
	$(PYTHON) -m pipelines.dq.checks

dq-report:
	$(PYTHON) -m pipelines.dq.report

gold:
	$(PYTHON) -m pipelines.gold.run

# Demo: build, break on purpose, watch the contract gate block it. BREAK = duplicate_golden_id |
# protected_column | schema_drift | missing_safety_flag. The published table is never touched.
BREAK ?= protected_column
gate-demo:
	$(PYTHON) -m pipelines.gold.gate demo --break $(BREAK)

# Demo persona's facts, live — check docs/demo_script.md before recording.
persona:
	$(PYTHON) -m pipelines.gold.persona

features:
	$(PYTHON) -m decisioning.labels
	$(PYTHON) -m features.text.load_transcripts
	$(PYTHON) -m features.text.transcripts
	$(PYTHON) -m features.text.notes
	$(PYTHON) -m features.materialise
	$(PYTHON) -m features.hardship_radar
	$(PYTHON) -m features.drift
	$(PYTHON) -m features.catalogue

train:
	$(PYTHON) -m decisioning.train
	$(PYTHON) -m decisioning.uplift
	$(PYTHON) -m decisioning.aux_models

score:
	$(PYTHON) -m decisioning.score
	$(PYTHON) -m decisioning.monitoring

evaluate:
	$(PYTHON) -m decisioning.evaluate
	$(PYTHON) -m decisioning.fairness
	$(PYTHON) -m decisioning.model_card

# Pitch deck (STORY-03): LaTeX source in docs/deck/, PDF to docs/deck.pdf. Needs pdflatex + latexmk.
deck:
	cd docs/deck && latexmk -pdf -interaction=nonstopmode -outdir=build deck.tex && cp build/deck.pdf ../deck.pdf

app:
	$(PYTHON) -m streamlit run app/Home.py

# Submission file required by the organisers: exactly submission/benchmark_answers.csv (template format).
# Final run: make benchmark QUESTIONS=<released + extra questions csv>
benchmark:
	$(PYTHON) -m benchmark.run_benchmark --out submission/benchmark_answers.csv

l2store:
	$(PYTHON) -m insight.store

test:
	$(PYTHON) -m pytest tests -q

check: test
	@echo "make check: OK"

all: ingest profile curate match dq features gold train score l2store benchmark
