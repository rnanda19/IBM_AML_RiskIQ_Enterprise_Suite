# AML RiskIQ Case Management Service -- RBAC-protected alert/case API image.
# Build from the repository root:  docker build -f src/docker/case_management/Dockerfile .
#
#   - slim base image pinned by digest; only the service runtime dependencies (requirements-service.txt)
#   - non-root uid/gid 10001; read-only root filesystem except the case database volume
#     (/app/data/case_management -- mount a persistent volume there) and /tmp
#   - fail-closed auth: refuses to start unless AML_RISKIQ_API_KEYS is configured
#   - one Uvicorn worker per container: the SQLite store has exactly one writer
FROM python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements-service.txt .
RUN pip install --no-cache-dir -r requirements-service.txt

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /tmp --shell /usr/sbin/nologin app \
    && mkdir -p /app/data/case_management \
    && chown -R 10001:10001 /app/data

COPY --chown=10001:10001 src/ ./src/
COPY --chown=10001:10001 PROJECT_STRUCTURE_LOCKED.md .

ENV AML_RISKIQ_REQUIRE_AUTH=true \
    AML_RISKIQ_SUITE_ROOT=/app \
    AML_RISKIQ_CASE_DB_PATH=/app/data/case_management/casework.db

USER 10001:10001
VOLUME ["/app/data/case_management"]

EXPOSE 8005
HEALTHCHECK --interval=10s --timeout=3s --start-period=10s --retries=5 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8005/health', timeout=2).status == 200 else 1)"]
CMD ["uvicorn", "src.aml_riskiq.serving.case_management_service:app", "--host", "0.0.0.0", "--port", "8005", "--workers", "1", "--no-server-header"]
