# Runbook - IBM AML RiskIQ services

Who this is for: the on-call engineer for the five scoring services (BP1 `:8000`, BP2 `:8001`, BP5 `:8002`,
BP3 `:8003`, BP4 `:8004`) and the case-management service (`:8005`). Every alert in
`deploy/observability/alerts.yml` links here. Scores and alerts are decision support for investigators; no
alert in this runbook is ever resolved by changing a model, a threshold or a case outcome.

## Quick reference
| Need | Command |
|---|---|
| Local stack | `docker compose up -d --build` (Grafana :3000, Prometheus :9090, Alertmanager :9093) |
| Health / readiness | `curl :8000/health` · `curl :8000/ready` (503 = artifact not loaded) |
| Smoke test any service | `python scripts/smoke_test.py --service bp1 --url https://bp1.aml-riskiq.example.com --key "$KEY"` |
| Kubernetes status | `kubectl -n aml-riskiq get deploy,pods,hpa,pdb` |
| Roll back | `kubectl -n aml-riskiq rollout undo deployment/<service>` |
| Logs (JSON lines) | `kubectl -n aml-riskiq logs deploy/bp1-scoring \| jq .` - one line per request: route, status, latency, request id |

## Alerts
### ServiceDown (critical)
Prometheus cannot scrape the service for 1 minute. Check `kubectl get pods`; a CrashLoopBackOff with
`REFUSING TO START` in the log means `AML_RISKIQ_API_KEYS` is missing from the `aml-riskiq-api-keys` secret (the
images fail closed by design). Restore the secret, then `kubectl rollout restart`.

### ModelNotLoaded (critical)
The service is up but answers 503: the startup log says `MODEL NOT LOADED: <reason>`.
- `model artifact not found` - the image was built without its artifact; rebuild from the release tag.
- `no fingerprint for the model artifact` - the `.sha256` sidecar is missing from the image; rebuild.
- `model fingerprint mismatch` - treat as **ModelIntegrityFailure** below.
Never set `AML_RISKIQ_ALLOW_UNVERIFIED_MODEL=1` in a deployment to "fix" this.

### ModelIntegrityFailure (critical - security incident)
An artifact's SHA-256 does not match its committed sidecar, so the service refused to unpickle it. Do not
restart repeatedly. Preserve the pod (`kubectl debug`/copy the file), compare `sha256sum` with
`models/<bp>/*.sha256` at the release tag and with `MODEL_REGISTRY.md`, confirm the running image digest matches the
signed release (`cosign verify`, see SECURITY.md), then redeploy the signed release. Report via SECURITY.md.

### ScoringLatencyAboveSLO (warning)
p95 of `/score*` above 50 ms for 10 minutes. Check CPU throttling (`kubectl top pods`), the HPA (at its
maximum?), and whether a client is sending large `/score/batch` calls (up to `AML_RISKIQ_MAX_BATCH`, default
1,000). Scale out (`kubectl scale`), never add Uvicorn workers inside a pod (one worker per container keeps
metrics exact; ADR 0004).

### ServerErrors (critical)
More than 1% 5xx for 5 minutes. Look up a failing request id in the logs; a scoring exception never includes
feature values in the log by design, so reproduce with the request id and the client. Roll back if it started with
a release.

### UnauthorisedRequestSpike (warning)
More than 1 rejected (401) request per second. Usually a client with a rotated-out key: check which client's
traffic dropped in `aml_riskiq_client_requests_total`. If no known client explains it, treat as probing and block
at the ingress.

### ClientRateLimited (warning)
One named client keeps hitting its per-client limit (`AML_RISKIQ_SCORE_RATE_LIMIT`, default 60/minute;
responses carry `Retry-After`). Contact the client owner (runaway job, retry storm) before raising the limit.

### AlertRateDrift (warning)
A binary service's live FLAG rate is more than 5x its validated operating point for 30 minutes (BP1 0.065%,
BP4 0.182%, BP5 0.053% - from each BP's MODEL_CARD.md). Possible causes: an upstream feature change, a new
client sending a different population, or a real typology shift. Run the drift check
(`python orchestration/pipeline_flow.py --only bp1-03`, which compares the score distribution with the saved
baseline by PSI) and tell the model owner. Do not change the threshold in production; a threshold change is a
model change that goes through notebook 3 and the registry (ADR 0002).

## Key rotation (zero downtime)
1. Add the new key under the same client name: `AML_RISKIQ_API_KEYS=gateway=service:OLD,gateway=service:NEW`.
2. Roll out; move the client to the new key; watch `aml_riskiq_client_requests_total{client="gateway"}`.
3. Remove the old entry and roll out again. Old-key requests now get 401.

## Alert routing (Alertmanager)
The webhook address is a secret: put it in `deploy/observability/alertmanager/secrets/webhook-url` (git-ignored)
for Compose, or the `alertmanager-webhook` Kubernetes secret mounted at the same path. Critical alerts repeat
hourly, warnings every 12 hours; a down service inhibits its own warnings.

## Releases and deploys
Tag `vX.Y.Z` on `main` -> `release.yml` builds, signs (cosign keyless), attests and scans the six images and
attaches digest-pinned Kubernetes bundles -> `deploy.yml` deploys staging, smoke-tests every service, waits
for the `production` environment approval, deploys production, smoke-tests again and rolls back automatically on
failure. Secrets: `KUBE_CONFIG_STAGING`, `KUBE_CONFIG_PRODUCTION`, `AML_RISKIQ_SMOKE_KEY`,
`AML_RISKIQ_CASE_SMOKE_KEY`; variables: `STAGING_BASE_DOMAIN`, `PRODUCTION_BASE_DOMAIN`. Each stage is skipped
with a notice until its secrets exist.

## Case-management data
Single-writer SQLite on the `case-management-data` volume (one replica, `Recreate` strategy). Back up the volume
before every upgrade; the hash chain (`GET /alerts/{id}/integrity`) detects - but cannot prevent - an edit made
outside the API.
