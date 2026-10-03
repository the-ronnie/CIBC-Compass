.PHONY: setup ingest profile curate match splink dq dq-report gold features train score app benchmark test check all l2store evaluate

setup:
	pip install -r requirements.txt
	test -f .env || cp .env.example .env

ingest:
	python3 -m pipelines.ingest.run

profile:
	python3 -m pipelines.dq.profile

curate:
	python3 -m pipelines.curate.run

match:
	python3 -m pipelines.identity.run

splink:
	python3 -m pipelines.identity.probabilistic

dq:
	python3 -m pipelines.dq.checks

dq-report:
	python3 -m pipelines.dq.report

gold:
	python3 -m pipelines.gold.run

features:
	python3 -m decisioning.labels
	python3 -m features.text.load_transcripts
	python3 -m features.text.transcripts
	python3 -m features.materialise
	python3 -m features.hardship_radar
	python3 -m features.drift
	python3 -m features.catalogue

train:
	python3 -m decisioning.train
	python3 -m decisioning.uplift
	python3 -m decisioning.aux_models

score:
	python3 -m decisioning.score
	python3 -m decisioning.monitoring

evaluate:
	python3 -m decisioning.evaluate
	python3 -m decisioning.fairness
	python3 -m decisioning.model_card

app:
	streamlit run app/Home.py

benchmark:
	python3 -m benchmark.run_benchmark

l2store:
	python3 -m insight.store

test:
	pytest tests -q

check: test
	@echo "make check: OK"

all: ingest profile curate match dq gold features train score benchmark
