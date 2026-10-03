.PHONY: setup ingest curate match gold features train score app benchmark test check all

setup:
	pip install -r requirements.txt
	test -f .env || cp .env.example .env

ingest:
	python -m pipelines.ingest.run

curate:
	python -m pipelines.curate.run

match:
	python -m pipelines.identity.run

gold:
	python -m pipelines.gold.run

features:
	python -m decisioning.labels
	python -m features.materialise

train:
	python -m decisioning.train

score:
	python -m decisioning.score

app:
	streamlit run app/Home.py

benchmark:
	python -m benchmark.run_benchmark

test:
	pytest tests -q

check: test
	@echo "make check: OK"

all: ingest curate match gold features train score benchmark
