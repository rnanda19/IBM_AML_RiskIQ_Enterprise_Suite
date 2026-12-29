# make help - one-word commands for the whole platform (Linux, macOS, WSL; on Windows use the commands inside)
CODE = src tests scripts agents mlops orchestration docs/architecture/build_architecture.py 99_Executive_Rollup/notebooks
SERVICE ?= bp1
PORT ?= 8000
.PHONY: reports help install dev lint format test check bandit lock lock-service up down smoke load k8s-validate rules register pipeline-plan pipeline monitor agent site architecture docker-verify clean

help:            ## list the commands
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk 'BEGIN {FS=":.*## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

install:         ## runtime and test dependencies
	pip install -r requirements.txt && pip install -e .

dev:             ## developer tools, operations layer and git hooks
	pip install -r requirements-dev.txt -r requirements-ops.txt && pre-commit install

lint:            ## black, isort, flake8, mypy (as CI)
	black --check $(CODE)
	isort --check-only $(CODE)
	flake8 $(CODE)
	mypy src

format:          ## auto-format the code
	black $(CODE)
	isort $(CODE)

bandit:          ## static security scan (as CI)
	bandit -q -r src agents mlops orchestration -x src/docker,src/runtime -ll

test:            ## the full test suite (scores the real committed champion artifacts)
	pytest

check: lint bandit test ## everything CI runs on Python code
	python scripts/check_notebook_syntax.py
	python scripts/check_docker_copy_paths.py
	python scripts/build_site.py --check
	python scripts/build_report_pack.py --check
	python scripts/build_governance.py --check
	python scripts/check_report_consistency.py

lock:            ## regenerate requirements.txt from requirements.in
	pip-compile requirements.in --output-file=requirements.txt

lock-service:    ## regenerate the service image requirements, pinned to requirements.txt
	grep -v '^nvidia\|^xgboost==' requirements.txt > /tmp/aml-constraints.txt
	uv pip compile requirements-service.in -c /tmp/aml-constraints.txt -p 3.11 -o requirements-service.txt

up:              ## 5 scoring services + case management + Prometheus (9090) + Alertmanager (9093) + Grafana (3000)
	docker compose up -d --build

down:            ## stop the local stack
	docker compose down

smoke:           ## smoke test one service: make smoke SERVICE=bp2 PORT=8001 (key from AML_RISKIQ_API_KEY)
	python scripts/smoke_test.py --service $(SERVICE) --url http://127.0.0.1:$(PORT)

load:            ## k6 load test one service: make load SERVICE=bp1 PORT=8000 (p95 must stay under 50 ms)
	docker run --rm -i --network host -e BASE_URL=http://127.0.0.1:$(PORT) -e API_KEY=$$AML_RISKIQ_API_KEY -e SERVICE=$(SERVICE) grafana/k6:1.8.3 run - < loadtest/score_load.js

k8s-validate:    ## render and validate the Kubernetes manifests
	for o in staging production; do kubectl kustomize deploy/k8s/overlays/$$o | kubeconform -strict -summary -kubernetes-version 1.31.0 -; done

rules:           ## Prometheus alert-rule unit tests
	cd deploy/observability && promtool test rules alerts_test.yml

register:        ## register every champion in MLflow (local SQLite registry)
	python mlops/register_model.py

pipeline-plan:   ## show the 21-step notebook run order (Prefect flow)
	python orchestration/pipeline_flow.py --plan

pipeline:        ## run every notebook in order (needs the IBM AML files in data/raw/)
	python orchestration/pipeline_flow.py

monitor:         ## schedule the monthly drift check (notebook 3 of BP1, BP4, BP5) with Prefect - keeps running
	python orchestration/pipeline_flow.py --serve-monitoring

agent:           ## start the MCP server for AI agents (stdio)
	python agents/mcp_server.py

site:            ## refresh site/ and the README results from the saved results
	python scripts/build_site.py

architecture:    ## regenerate the architecture SVG and 3200 px PNG
	python docs/architecture/build_architecture.py

docker-verify:   ## static check that every Dockerfile COPY source exists
	python scripts/check_docker_copy_paths.py

clean:           ## remove local run outputs and caches
	rm -rf orchestration/runs mlops/mlruns mlops/mlflow.db .pytest_cache .mypy_cache _site
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true

reports:         ## rebuild every unit's report pack and the executive roll-up from the saved results
	python scripts/build_report_pack.py
	python scripts/build_governance.py
	python scripts/build_site.py
