# BP6 Enterprise AML Compliance Monitoring -- one-shot batch rollup job (no port, no API).
# Re-executes the executive rollup notebook against the committed BP1-BP5 results and writes the five-format
# executive package into the mounted reports/ volume. Build from the repository root:
#   docker build -f src/docker/bp6_enterprise_compliance_monitoring/Dockerfile .
#   docker run --rm --read-only --tmpfs /tmp -v "$PWD/reports:/app/reports" -v "$PWD/models:/app/models:ro" <image>
#
#   - slim base image pinned by digest; full analytics requirements (the notebook builds Word/Excel/PowerPoint)
#   - non-root uid/gid 10001; read-only root filesystem: the executed notebook copy goes to /tmp, the
#     report outputs to the mounted reports/ volume
FROM python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp JUPYTER_RUNTIME_DIR=/tmp/jupyter-runtime JUPYTER_DATA_DIR=/tmp/jupyter-data \
    IPYTHONDIR=/tmp/ipython MPLCONFIGDIR=/tmp/matplotlib

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /tmp --shell /usr/sbin/nologin app

COPY --chown=10001:10001 src/ ./src/
COPY --chown=10001:10001 notebooks/bp6_enterprise_compliance_monitoring/ ./notebooks/bp6_enterprise_compliance_monitoring/
COPY --chown=10001:10001 PROJECT_STRUCTURE_LOCKED.md .

ENV AML_RISKIQ_SUITE_ROOT=/app

USER 10001:10001

HEALTHCHECK NONE
CMD ["jupyter", "nbconvert", "--to", "notebook", "--execute", "--output-dir", "/tmp/executed", \
     "notebooks/bp6_enterprise_compliance_monitoring/IBM AML RiskIQ Enterprise Suite 00_Executive_Rollup_Report.ipynb"]
