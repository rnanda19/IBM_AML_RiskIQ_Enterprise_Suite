# BP3 Transaction Network & Graph Intelligence (rule service) -- scoring API image.
# Build from the repository root:  docker build -f src/docker/bp3_network_graph_intelligence/Dockerfile .
#
# Security choices (each one real, none decorative):
#   - slim base image pinned by digest (Dependabot proposes new digests; minor/major Python bumps are ignored
#     because the committed model pickles are verified on Python 3.11)
#   - only the service runtime dependencies (requirements-service.txt, pinned to requirements.txt)
#   - the committed champion artifact AND its SHA-256 sidecar are copied in; the service refuses an artifact
#     that does not match its fingerprint (a pickle can run code) and reports itself not ready (/ready 503)
#   - non-root uid/gid 10001 (matches the Kubernetes securityContext); runs with a read-only root filesystem
#     (only /tmp is writable: alert outbox and Python temp files)
#   - fail-closed auth: refuses to start unless AML_RISKIQ_API_KEYS is configured
#   - one Uvicorn worker per container: scale out with replicas, which also keeps the Prometheus counters exact
FROM python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1

WORKDIR /app

COPY requirements-service.txt .
RUN pip install --no-cache-dir -r requirements-service.txt

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /tmp --shell /usr/sbin/nologin app \
    && mkdir -p /app/data/alert_outbox && chown -R 10001:10001 /app/data

COPY --chown=10001:10001 src/ ./src/
COPY --chown=10001:10001 models/bp3_network_graph_intelligence/bp3_notebook3_champion_rule_li_medium.json models/bp3_network_graph_intelligence/bp3_notebook3_champion_rule_li_medium.json.sha256 ./models/bp3_network_graph_intelligence/
COPY --chown=10001:10001 models/bp3_network_graph_intelligence/bp3_notebook3_near_train_flagged_lookup_li_medium.parquet models/bp3_network_graph_intelligence/bp3_notebook3_near_train_flagged_lookup_li_medium.parquet.sha256 ./models/bp3_network_graph_intelligence/
COPY --chown=10001:10001 reports/bp3_network_graph_intelligence/bp3_notebook3_validation_report_li_medium.json ./reports/bp3_network_graph_intelligence/bp3_notebook3_validation_report_li_medium.json

ENV AML_RISKIQ_REQUIRE_AUTH=true \
    AML_RISKIQ_SUITE_ROOT=/app \
    AML_RISKIQ_ALERT_OUTBOX_DIR=/tmp/alert_outbox \
    BP3_CHAMPION_RULE_PATH=/app/models/bp3_network_graph_intelligence/bp3_notebook3_champion_rule_li_medium.json \
    BP3_LOOKUP_PATH=/app/models/bp3_network_graph_intelligence/bp3_notebook3_near_train_flagged_lookup_li_medium.parquet \
    BP3_DATASET_VARIANT=LI-Medium

USER 10001:10001

EXPOSE 8003
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s --retries=5 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8003/health', timeout=2).status == 200 else 1)"]
CMD ["uvicorn", "src.aml_riskiq.serving.bp3_rule_scoring_service:app", "--host", "0.0.0.0", "--port", "8003", "--workers", "1", "--no-server-header"]
