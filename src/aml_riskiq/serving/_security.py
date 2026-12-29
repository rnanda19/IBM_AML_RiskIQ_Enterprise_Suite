"""
Shared API hardening for the platform's FastAPI scoring services (BP1/BP2/BP4/BP5's
model-backed services and BP3's rule-based service).

HYPER pattern: this module is written ONCE and imported identically by all 5 services,
rather than re-implementing auth/rate-limiting/audit-logging five times with five chances
to drift out of sync.

What this module provides, and the honest limits of each:

1. API-KEY AUTH (`require_api_key` dependency)
   - Controlled by one shared env var: AML_RISKIQ_API_KEYS (comma-separated list of valid
     keys). Checked against the `X-API-Key` request header.
   - If AML_RISKIQ_API_KEYS is UNSET, auth is a documented no-op ("open mode") -- this is
     what keeps local development, this project's own pytest suite, and CI green without
     every test having to inject a fake key. A loud, unmissable startup warning is printed
     to stderr in this mode so it is never silently insecure in an environment where someone
     expected it to be locked down.
   - If AML_RISKIQ_API_KEYS IS set, every request to a protected endpoint must present a
     matching `X-API-Key` header or receive 401. Keys are compared with `secrets.compare_digest`
     (constant-time) to avoid a timing side-channel, and the raw key is never logged -- only a
     short, non-reversible fingerprint (first 8 hex chars of its SHA-256) is recorded for audit
     correlation.
   - Deliberately NOT applied to `/health`: liveness/readiness probes (Docker healthcheck,
     Kubernetes, a load balancer) must be able to reach `/health` without a credential, which
     is standard practice -- `/health` here returns no transaction data, only service metadata
     that was already public in this repo's own saved validation reports.

2. FAIL-CLOSED BY DEFAULT (v1.2.0; `AML_RISKIQ_DEV_OPEN_MODE` is the only opt-out)
   - Since v1.2.0 a service with no AML_RISKIQ_API_KEYS refuses to start unless the explicit
     local-development opt-out AML_RISKIQ_DEV_OPEN_MODE=1 is set (the test suite sets it in
     tests/conftest.py). The historical notes below describe the earlier opt-in gate.
   - Open mode above is a deliberate default so local dev / CI / pytest stay green with zero
     setup -- but that same default is wrong for a real deployment, where an operator who
     forgot to set AML_RISKIQ_API_KEYS should get a hard failure at startup, not a service
     that silently serves every request unauthenticated.
   - Set AML_RISKIQ_REQUIRE_AUTH=true (or "1"/"yes", case-insensitive) to make that failure
     explicit: if it is true AND AML_RISKIQ_API_KEYS is unset/empty, `warn_if_open_mode()`
     (called once at service startup, before the app can serve traffic) raises RuntimeError
     instead of only warning, so the service refuses to boot rather than boot open. Leaving
     AML_RISKIQ_REQUIRE_AUTH unset preserves the exact open-mode-by-default behavior this
     module has always had; this is strictly additive.

3. RATE LIMITING (`get_limiter()` + `@limiter.limit(...)`)
   - Real, enforced via `slowapi` (a FastAPI/Starlette wrapper around the battle-tested
     `limits` library), keyed by the caller's remote address by default.
   - Default budget for `/score` is DEFAULT_SCORE_RATE_LIMIT ("60/minute") -- generous enough
     for this project's own synthetic-fixture test suite (a handful of calls per test) and for
     real interactive use, while still bounding a single caller's worst case. Override per-
     deployment via the AML_RISKIQ_SCORE_RATE_LIMIT env var (same string syntax `slowapi`/
     `limits` accepts, e.g. "600/minute").

4. AUDIT LOGGING (`audit_log` + `AuditLogMiddleware`)
   - Every request to every route gets ONE structured JSON line on the `aml_riskiq.audit`
     logger (stdout by default), with: UTC ISO timestamp, service name, HTTP method, path,
     status code, latency in milliseconds, caller IP, and the API-key fingerprint described
     above (or "anonymous" in open mode / for unauthenticated requests).
   - Written to stdout, not to a project-local file: this is the standard shape for a
     container workload (Notebook 4's own Dockerfiles run these services as the container's
     main process) -- log collection (Docker's own log driver, a Kubernetes sidecar, CloudWatch,
     etc.) is the deployer's responsibility, not this module's. Nothing here invents a
     logging backend that would need its own operational support.

5. ROLE-AWARE API KEYS (`require_role` dependency factory)
   - AML_RISKIQ_API_KEYS entries may optionally carry a role prefix, "role:key" (e.g.
     "investigator:abc123,admin:def456"). A bare key with no "role:" prefix is assigned the
     default role "service" for backward compatibility -- every key configured before this
     capability existed keeps working identically, with role "service".
   - `require_role(role)` returns a FastAPI dependency that, in closed mode, additionally
     requires the matched key's role to equal the requested role (or "admin", which is
     treated as satisfying every role check) -- 403 if the caller's key is valid but the
     wrong role, 401 if no valid key at all. In open mode it is a no-op, same as
     `require_api_key`.
   - HONEST SCOPE NOTE: this is a primitive, not yet applied to any of the 5 scoring
     services' routes (none have more than `/health` and `/score` today, so there is not yet
     a second route for a role distinction to protect). It exists so `/score` or a future
     route can adopt per-role requirements without changing this module again.

6. METRICS (`metrics_endpoint` + the counters `AuditLogMiddleware` already updates)
   - A minimal, dependency-free `/metrics` route in Prometheus text-exposition format:
     request counts by service/method/path/status, and total latency (so avg latency is
     `latency_seconds_sum / requests_total` per label set) -- both are real, computed from
     the same per-request data `AuditLogMiddleware` already logs, not a new data source.
   - Call `wire_metrics_endpoint(app)` once per service (after `harden_app`) to mount it.
     Deliberately unauthenticated, same reasoning as `/health`: a scrape target must be
     reachable without a credential, and it exposes no transaction data, only request
     counts/latency already visible in the audit log.
   - HONEST SCOPE NOTE: in-process counters only (reset on restart, not shared across
     multiple worker processes) -- adequate for this platform's single-process-per-container
     deployment shape, not a drop-in for a multi-worker production deployment without an
     external aggregator (e.g. the Prometheus multiprocess mode a real deployment would add).

HONEST SCOPE NOTE: this is application-layer hardening appropriate for a service sitting
behind a real API gateway / reverse proxy in production (TLS termination, network-level
DDoS protection, and centralized log shipping are all gateway/infra concerns this module
does not and should not reimplement). What it closes is the gap that existed before this
file: zero auth, zero rate limiting, zero audit trail, directly on five services that score
real (synthetic, in this project's own tests) financial-crime risk.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import math
import os
import re
import sys
import threading
import time
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, NamedTuple

from fastapi import FastAPI, Header, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.middleware.base import BaseHTTPMiddleware

API_KEYS_ENV_VAR = "AML_RISKIQ_API_KEYS"
RATE_LIMIT_ENV_VAR = "AML_RISKIQ_SCORE_RATE_LIMIT"
CASE_RATE_LIMIT_ENV_VAR = "AML_RISKIQ_CASE_RATE_LIMIT"
REQUIRE_AUTH_ENV_VAR = "AML_RISKIQ_REQUIRE_AUTH"
# v1.2.0: auth is required by DEFAULT. Open mode (no API keys) is allowed only when this explicit
# local-development opt-out is set; container images never set it.
DEV_OPEN_MODE_ENV_VAR = "AML_RISKIQ_DEV_OPEN_MODE"
DEFAULT_SCORE_RATE_LIMIT = "60/minute"
# Higher default than /score: case-management routes are typically called by a human
# investigator working a queue, not a high-throughput scoring pipeline.
DEFAULT_CASE_RATE_LIMIT = "120/minute"

_audit_logger = logging.getLogger("aml_riskiq.audit")
if not _audit_logger.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _audit_logger.addHandler(_handler)
    _audit_logger.setLevel(logging.INFO)
    _audit_logger.propagate = False


DEFAULT_KEY_ROLE = "service"
ADMIN_ROLE = "admin"

# The 4 standing platform roles (RBAC phase, 2026-10-12) -- see docs/security/RBAC.md for
# the full per-route permission matrix. "administrator" in the business language is this
# module's existing ADMIN_ROLE ("admin") -- not a 5th string -- so every API key configured
# before this phase keeps working identically.
ANALYST_ROLE = "analyst"
INVESTIGATOR_ROLE = "investigator"
COMPLIANCE_OFFICER_ROLE = "compliance_officer"
PLATFORM_ROLES = (ANALYST_ROLE, INVESTIGATOR_ROLE, COMPLIANCE_OFFICER_ROLE, ADMIN_ROLE)


class KeyEntry(NamedTuple):
    """One configured API key: the client it belongs to, the role it carries, the secret."""

    client: str
    role: str
    key: str


_CLIENT_NAME_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def _configured_key_entries() -> list[KeyEntry] | None:
    """Parses AML_RISKIQ_API_KEYS into named, rotatable key entries, or None in open mode.

    Accepted entry forms (comma-separated, freely mixed):
      - ``client=role:key`` -- a NAMED key. Several entries may share one client name, which is
        how a key is rotated without downtime: add the new key under the same client, redeploy,
        move the caller over, then remove the old entry.
      - ``role:key``        -- the pre-1.2 form; the client name is the role.
      - ``key``             -- a bare key with the default role "service" and client "service".

    Re-read on every call (not cached at import time) so a test's monkeypatch of the env var
    takes effect without reimporting the module."""
    raw = os.environ.get(API_KEYS_ENV_VAR)
    if raw is None or raw.strip() == "":
        return None
    entries: list[KeyEntry] = []
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry:
            continue
        client = ""
        eq, colon = entry.find("="), entry.find(":")
        if 0 < eq < colon and _CLIENT_NAME_OK.match(entry[:eq].strip()):
            client, entry = entry[:eq].strip(), entry[eq + 1 :]
        if ":" in entry:
            role, _, key = entry.partition(":")
            role, key = role.strip(), key.strip()
        else:
            role, key = DEFAULT_KEY_ROLE, entry
        role = role or DEFAULT_KEY_ROLE
        if key:
            entries.append(KeyEntry(client or role, role, key))
    return entries


def _configured_api_keys() -> set[str] | None:
    """Returns the configured key set, or None if AML_RISKIQ_API_KEYS is unset (open mode)."""
    parsed = _configured_key_entries()
    if parsed is None:
        return None
    return {e.key for e in parsed}


def _configured_api_keys_with_roles() -> dict[str, str] | None:
    """Returns {key: role}, or None if AML_RISKIQ_API_KEYS is unset (open mode). An entry
    without a "role:" prefix gets DEFAULT_KEY_ROLE, so every key configured before role
    support existed keeps working identically."""
    parsed = _configured_key_entries()
    if parsed is None:
        return None
    return {e.key: e.role for e in parsed}


def _match_key(supplied: str | None, entries: list[KeyEntry]) -> KeyEntry | None:
    """Constant-time check against EVERY configured key (no early exit), so response timing
    reveals neither whether a key nearly matched nor which entry it matched."""
    if supplied is None:
        return None
    supplied_bytes = supplied.encode("utf-8")
    match: KeyEntry | None = None
    for entry in entries:
        if hmac.compare_digest(supplied_bytes, entry.key.encode("utf-8")):
            match = entry
    return match


def _truthy(value: str | None) -> bool:
    """Parses a boolean-ish env var string ("true"/"1"/"yes", case-insensitive -> True;
    anything else, including unset/empty, -> False)."""
    return (value or "").strip().lower() in {"1", "true", "yes"}


def _require_auth_enabled() -> bool:
    """Whether a missing key set must stop the service. Secure by default (v1.2.0): True unless the
    explicit local-development opt-out AML_RISKIQ_DEV_OPEN_MODE is truthy; AML_RISKIQ_REQUIRE_AUTH=true
    still forces it on even when the opt-out is set. Re-read on every call (monkeypatch-friendly)."""
    if _truthy(os.environ.get(REQUIRE_AUTH_ENV_VAR)):
        return True
    return not _truthy(os.environ.get(DEV_OPEN_MODE_ENV_VAR))


def _key_fingerprint(key: str) -> str:
    """Short, non-reversible identifier for audit logs -- never logs the raw key."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:8]


def resolve_caller_role(x_api_key: str | None) -> tuple[str, str]:
    """Returns (role, caller_id) without raising -- the one role-aware primitive a route
    handler can call directly when its required role depends on something other than a
    static Depends() (e.g. the request body, as in case_management_service's /transition,
    where CLOSED/ESCALATED require compliance_officer+ but UNDER_REVIEW/UNRESOLVED only
    require investigator+). role is one of: "anonymous" (open mode -- AML_RISKIQ_API_KEYS
    unset, matches every other primitive's open-mode behavior), "none" (closed mode, no
    X-API-Key header at all), "invalid" (closed mode, header present but matches no
    configured key), or the caller's real configured role string (ADMIN_ROLE included --
    this function does NOT apply the admin-satisfies-every-role bypass itself; that is
    require_any_role()'s job, so a caller of this function sees the literal matched role
    and decides for itself). caller_id mirrors require_api_key's return value ("anonymous"
    or the key fingerprint) for audit-log correlation."""
    entries = _configured_key_entries()
    if entries is None:
        return "anonymous", "anonymous"
    if x_api_key is None:
        return "none", "anonymous"
    matched = _match_key(x_api_key, entries)
    if matched is None:
        return "invalid", "anonymous"
    return matched.role, _key_fingerprint(x_api_key)


def require_api_key(x_api_key: str | None = Header(default=None)) -> str:
    """FastAPI dependency: enforces AML_RISKIQ_API_KEYS when it is set, else is a documented
    no-op. Returns a caller identifier ("anonymous" in open mode, else the key's fingerprint)
    that route handlers / the audit middleware can use for correlation."""
    entries = _configured_key_entries()
    if entries is None:
        return "anonymous"
    if x_api_key is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-API-Key header.")
    if _match_key(x_api_key, entries) is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
    return _key_fingerprint(x_api_key)


def require_any_role(*roles: str) -> Callable[[str | None], str]:
    """Returns a FastAPI dependency requiring a valid API key whose configured role is one of
    `roles`, or ADMIN_ROLE (admin satisfies every role check) -- 403 if the caller's key is
    valid but none of the accepted roles, 401 if no valid key at all. In open mode it is a
    no-op, identical to `require_api_key`. This is the general form `require_role()` below
    delegates to; use this one directly whenever a route accepts more than one role (e.g.
    "investigator OR compliance_officer")."""

    def _dependency(x_api_key: str | None = Header(default=None)) -> str:
        matched_role, caller_id = resolve_caller_role(x_api_key)
        if matched_role == "anonymous":
            return "anonymous"
        if matched_role == "none":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing X-API-Key header.")
        if matched_role == "invalid":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API key.")
        if matched_role != ADMIN_ROLE and matched_role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Key has role '{matched_role}', this route requires one of {sorted(roles)}.",
            )
        return caller_id

    return _dependency


def require_role(role: str) -> Callable[[str | None], str]:
    """Returns a FastAPI dependency requiring a valid API key whose configured role equals
    `role`, or ADMIN_ROLE (admin satisfies every role check) -- 403 if the caller's key is valid but the
    wrong role, 401 if no valid key at all. In open mode it is a no-op, identical to
    `require_api_key`. Sugar for require_any_role(role) -- kept as its own name since most
    callers (every BP1-BP5 route today) need exactly one role, not a set."""
    return require_any_role(role)


def warn_if_open_mode(service_name: str) -> None:
    """Call once at service startup (module import time). When AML_RISKIQ_API_KEYS is unset:
    - if AML_RISKIQ_REQUIRE_AUTH is also truthy, raises RuntimeError and refuses to let the
      service start in open mode (the fail-closed production gate -- see module docstring
      section 2);
    - otherwise prints an unmissable stderr warning and lets the service start in open mode,
      exactly as before this gate existed, so open mode is never silently in effect in an
      environment where someone expected auth to be enforced, and local dev / CI are
      unaffected by default."""
    if _configured_api_keys() is not None:
        return
    if _require_auth_enabled():
        raise RuntimeError(
            f"[{service_name}] REFUSING TO START: authentication is required by default and "
            f"{API_KEYS_ENV_VAR} is unset/empty. Set {API_KEYS_ENV_VAR} to a comma-separated "
            f"list of keys, or, for local development only, set {DEV_OPEN_MODE_ENV_VAR}=1 to run "
            "in open mode."
        )
    print(
        f"[{service_name}] WARNING: {API_KEYS_ENV_VAR} is not set -- this service is "
        "running WITHOUT API-key auth (open mode). Set AML_RISKIQ_API_KEYS to a "
        f"comma-separated list of keys to require authentication on protected endpoints "
        f"({DEV_OPEN_MODE_ENV_VAR} is set - local development only).",
        file=sys.stderr,
    )


def _rate_limit_key(request: Request) -> str:
    """Per-CLIENT rate-limit bucket: the named client of a valid API key when keys are
    configured (so one noisy client cannot exhaust another's budget, and a client keeps its
    budget behind a NAT or a load balancer), else the caller's remote address (open mode)."""
    client = getattr(request.state, "client_name", None)
    if client is None:
        entries = _configured_key_entries()
        if entries:
            matched = _match_key(request.headers.get("x-api-key"), entries)
            client = matched.client if matched else None
    if client:
        return f"client:{client}"
    return f"ip:{get_remote_address(request)}"


def get_limiter() -> Limiter:
    """One Limiter per process, keyed per client (see _rate_limit_key). In memory, per pod:
    with N replicas the effective ceiling is N times the configured budget, which the
    Kubernetes ingress rate limit bounds in front of it."""
    return Limiter(key_func=_rate_limit_key)


def score_rate_limit() -> str:
    """The configured /score rate-limit string, re-read from the env var on every call for
    the same monkeypatch-friendliness as _configured_api_keys()."""
    return os.environ.get(RATE_LIMIT_ENV_VAR, DEFAULT_SCORE_RATE_LIMIT)


def case_rate_limit() -> str:
    """The configured case-management rate-limit string -- same env-var-override pattern as
    score_rate_limit(), separate budget/env-var since case-management traffic (a human
    investigator working a queue) has a different realistic shape than /score."""
    return os.environ.get(CASE_RATE_LIMIT_ENV_VAR, DEFAULT_CASE_RATE_LIMIT)


REQUEST_ID_HEADER = "X-Request-ID"
_REQUEST_ID_OK = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
OPEN_PATHS = frozenset({"/health", "/ready", "/metrics"})

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cross-Origin-Resource-Policy": "same-origin",
}
# /docs and /redoc load the Swagger/ReDoc bundles, so they get a CSP that allows exactly that.
_DOCS_CSP = (
    "default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; img-src 'self' data: https://fastapi.tiangolo.com; "
    "frame-ancestors 'none'"
)


def _apply_security_headers(response: Response, path: str) -> None:
    for name, value in SECURITY_HEADERS.items():
        response.headers.setdefault(name, value)
    if path in ("/docs", "/redoc"):
        response.headers["Content-Security-Policy"] = _DOCS_CSP


class AuditLogMiddleware(BaseHTTPMiddleware):
    """Request gateway for every route: request id, client resolution, metrics, security
    headers and ONE structured JSON log line per request.

    - X-Request-ID: a caller-supplied id is accepted only if it is 1-64 characters of
      [A-Za-z0-9._-] (anything else could inject into log pipelines) and otherwise replaced by
      a fresh UUID4; it is echoed on the response and written to the log line.
    - Client: the named client of a valid API key is resolved once here (constant-time
      compare) and stored on request.state for the per-client rate limit and the per-client
      Prometheus counter. Authentication itself stays a per-route dependency.
    - Log line: time, service, method, route template, status, latency, request id and
      whether keys are configured. It never carries feature values, the caller's IP, the
      client name or anything derived from the key configuration (per-client counts live in
      /metrics, which an operator reaches only inside the cluster).
    - Metrics: request counter and latency histogram by route TEMPLATE (``/alerts/{alert_id}``,
      not every concrete id), so label cardinality stays bounded."""

    def __init__(self, app: FastAPI, service_name: str) -> None:
        super().__init__(app)
        self._service_name = service_name

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        start = time.monotonic()
        incoming = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = incoming if _REQUEST_ID_OK.match(incoming) else str(uuid.uuid4())
        request.state.request_id = request_id
        entries = _configured_key_entries()
        client_name: str | None = None
        if entries and request.url.path not in OPEN_PATHS:
            matched = _match_key(request.headers.get("x-api-key"), entries)
            client_name = matched.client if matched else None
        request.state.client_name = client_name
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
        finally:
            elapsed_ms = round((time.monotonic() - start) * 1000, 2)
            route = getattr(request.scope.get("route"), "path", None) or "unmatched"
            audit_log(
                service_name=self._service_name,
                method=request.method,
                path=route,
                status_code=status_code,
                latency_ms=elapsed_ms,
                request_id=request_id,
                authenticated=entries is not None,
            )
            _record_metric(self._service_name, request.method, route, status_code, elapsed_ms)
            if client_name is not None:
                record_custom_metric(
                    self._service_name, "client_requests_total", labels={"client": client_name}
                )
        response.headers[REQUEST_ID_HEADER] = request_id
        _apply_security_headers(response, request.url.path)
        return response


_metrics_lock = threading.Lock()
_request_counts: dict[tuple[str, str, str, int], int] = {}
_latency_sums: dict[tuple[str, str, str, int], float] = {}
LATENCY_BUCKETS_SECONDS = (0.002, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5)
# (service, path) -> [per-bucket counts..., +Inf count], plus sums
_latency_hist: dict[tuple[str, str], list[int]] = {}
_latency_hist_sum: dict[tuple[str, str], float] = {}


def _record_metric(service_name: str, method: str, path: str, status_code: int, latency_ms: float) -> None:
    """In-process counters only -- reset on restart, one worker per container keeps them exact
    (see module docstring section 6's scope note)."""
    key = (service_name, method, path, status_code)
    seconds = latency_ms / 1000.0
    hkey = (service_name, path)
    with _metrics_lock:
        _request_counts[key] = _request_counts.get(key, 0) + 1
        _latency_sums[key] = _latency_sums.get(key, 0.0) + seconds
        buckets = _latency_hist.setdefault(hkey, [0] * (len(LATENCY_BUCKETS_SECONDS) + 1))
        for i, upper in enumerate(LATENCY_BUCKETS_SECONDS):
            if seconds <= upper:
                buckets[i] += 1
        buckets[-1] += 1
        _latency_hist_sum[hkey] = _latency_hist_sum.get(hkey, 0.0) + seconds


def render_metrics() -> str:
    """Renders the current in-process counters as Prometheus text-exposition format."""
    lines = [
        "# HELP aml_riskiq_requests_total Total requests by service, method, path, status.",
        "# TYPE aml_riskiq_requests_total counter",
    ]
    with _metrics_lock:
        counts = dict(_request_counts)
        sums = dict(_latency_sums)
        hist = {k: list(v) for k, v in _latency_hist.items()}
        hist_sum = dict(_latency_hist_sum)
    for (service_name, method, path, status_code), count in sorted(counts.items()):
        labels = f'service="{service_name}",method="{method}",path="{path}",status="{status_code}"'
        lines.append(f"aml_riskiq_requests_total{{{labels}}} {count}")
    lines.append("# HELP aml_riskiq_request_latency_seconds_sum Summed request latency by label set.")
    lines.append("# TYPE aml_riskiq_request_latency_seconds_sum counter")
    for (service_name, method, path, status_code), total_seconds in sorted(sums.items()):
        labels = f'service="{service_name}",method="{method}",path="{path}",status="{status_code}"'
        lines.append(f"aml_riskiq_request_latency_seconds_sum{{{labels}}} {total_seconds:.6f}")
    lines.append("# HELP aml_riskiq_request_duration_seconds Request latency histogram by route.")
    lines.append("# TYPE aml_riskiq_request_duration_seconds histogram")
    for (service_name, path), buckets in sorted(hist.items()):
        base = f'service="{service_name}",path="{path}"'
        for upper, count in zip(LATENCY_BUCKETS_SECONDS, buckets):
            lines.append(f'aml_riskiq_request_duration_seconds_bucket{{{base},le="{upper}"}} {count}')
        lines.append(f'aml_riskiq_request_duration_seconds_bucket{{{base},le="+Inf"}} {buckets[-1]}')
        lines.append(
            f"aml_riskiq_request_duration_seconds_sum{{{base}}} {hist_sum[(service_name, path)]:.6f}"
        )
        lines.append(f"aml_riskiq_request_duration_seconds_count{{{base}}} {buckets[-1]}")
    lines.extend(_render_custom_metric_block(_custom_counters, "counter"))
    lines.extend(_render_custom_metric_block(_custom_gauges, "gauge"))
    return "\n".join(lines) + "\n"


def wire_readiness_endpoint(
    app: FastAPI,
    check_fn: Callable[[], dict[str, bool]],
    reason_fn: Callable[[], str | None] | None = None,
) -> None:
    """Mounts GET /ready on the given app, deliberately distinct from /health.

    /health is liveness: the process answers. /ready is readiness: 200 only when every check
    passes -- for a scoring service that means the fingerprint-verified model is loaded -- so
    Kubernetes and the CI container job never send traffic to a pod that would answer 503.

    `check_fn` returns {check_name: passed}; /ready is 200 (`{"status": "ready", ...}`) only
    if every value is truthy, else 503 (`{"status": "not_ready", ...}`). `reason_fn` may return
    a short PUBLIC reason (see _integrity.public_reason) for the failure. An exception raised
    inside `check_fn` is reported as a failed check, never an unhandled 500, and its text is
    never returned (it can contain paths) -- only its type goes to the server log."""

    @app.get("/ready")
    def _ready() -> Response:
        from starlette.responses import JSONResponse

        checks: dict[str, Any]
        try:
            checks = dict(check_fn())
            ready = bool(checks) and all(checks.values())
        except Exception as exc:  # noqa: BLE001 -- a readiness check must never crash /ready
            _audit_logger.error(
                json.dumps({"event": "readiness_check_failed", "error_type": type(exc).__name__})
            )
            checks = {"readiness_check_completed": False}
            ready = False
        content: dict[str, Any] = {"status": "ready" if ready else "not_ready", "checks": checks}
        reason = reason_fn() if reason_fn is not None else None
        if not ready and reason:
            content["reason"] = reason
        return JSONResponse(
            status_code=status.HTTP_200_OK if ready else status.HTTP_503_SERVICE_UNAVAILABLE,
            content=content,
        )


def wire_metrics_endpoint(app: FastAPI) -> None:
    """Mounts GET /metrics on the given app, deliberately unauthenticated (see module
    docstring section 6). Call once, after harden_app()."""

    @app.get("/metrics")
    def _metrics() -> Response:
        return Response(content=render_metrics(), media_type="text/plain; version=0.0.4")


# ----------------------------------------------------------------------------------------
# 7. CUSTOM BUSINESS METRICS (`record_custom_metric` / `set_custom_gauge`) -- added for the
#    end-to-end AML workflow integration phase (2026-10-12). The generic per-request counters
#    above (section 6) already cover HTTP-level observability (request counts/latency by
#    service/method/path/status) for any new route, including the Case Management Service's
#    new /alerts/ingest endpoint -- no new code needed there. What they cannot express is a
#    BUSINESS-level event that is not 1:1 with one HTTP request: a scoring service's alert
#    dispatch can retry several times (several HTTP attempts) for what is logically ONE
#    alert-generation decision, and "duplicate suppressed" / "unresolved alert count" are not
#    properties of any single request at all. This small, generic, dependency-free extension
#    lets any service record a NAMED counter or gauge, rendered under its own Prometheus
#    HELP/TYPE block alongside the generic request metrics -- written once here (same HYPER
#    reuse pattern as the rest of this module), not reimplemented per service.
#    HONEST SCOPE NOTE: same in-process-only limitation as section 6's counters -- reset on
#    restart, not shared across multiple worker processes/replicas.
# ----------------------------------------------------------------------------------------
_custom_metrics_lock = threading.Lock()
_custom_counters: dict[tuple[str, str, tuple[tuple[str, str], ...]], float] = {}
_custom_gauges: dict[tuple[str, str, tuple[tuple[str, str], ...]], float] = {}


def record_custom_metric(
    service_name: str, metric_name: str, *, value: float = 1.0, labels: dict[str, str] | None = None
) -> None:
    """Increments a named, monotonic business-level counter (e.g. "alerts_delivered_total").
    `metric_name` becomes the Prometheus metric name verbatim (caller's responsibility to
    pick a valid, stable name); `labels` are rendered as extra label=value pairs alongside
    the always-present `service` label."""
    key = (service_name, metric_name, tuple(sorted((labels or {}).items())))
    with _custom_metrics_lock:
        _custom_counters[key] = _custom_counters.get(key, 0.0) + value


def set_custom_gauge(
    service_name: str, metric_name: str, value: float, *, labels: dict[str, str] | None = None
) -> None:
    """Sets (not increments) a named gauge to its current real value (e.g.
    "unresolved_alerts" -- a live count, not something that only ever goes up)."""
    key = (service_name, metric_name, tuple(sorted((labels or {}).items())))
    with _custom_metrics_lock:
        _custom_gauges[key] = value


def _render_custom_metric_block(
    metrics: dict[tuple[str, str, tuple[tuple[str, str], ...]], float], metric_type: str
) -> list[str]:
    lines: list[str] = []
    with _custom_metrics_lock:
        snapshot = dict(metrics)
    by_name: dict[str, list[tuple[str, tuple[tuple[str, str], ...], float]]] = {}
    for (service_name, metric_name, label_items), value in snapshot.items():
        by_name.setdefault(metric_name, []).append((service_name, label_items, value))
    for metric_name in sorted(by_name):
        full_name = f"aml_riskiq_{metric_name}"
        lines.append(
            f"# HELP {full_name} Business-level {metric_type} recorded via "
            "record_custom_metric/set_custom_gauge."
        )
        lines.append(f"# TYPE {full_name} {metric_type}")
        for service_name, label_items, value in sorted(by_name[metric_name]):
            all_labels = (("service", service_name),) + label_items
            label_str = ",".join(f'{k}="{v}"' for k, v in all_labels)
            lines.append(f"{full_name}{{{label_str}}} {value}")
    return lines


def audit_log(
    *,
    service_name: str,
    method: str,
    path: str,
    status_code: int,
    latency_ms: float,
    request_id: str | None = None,
    authenticated: bool | None = None,
) -> None:
    """Writes one structured audit record (one JSON object per line on stdout). Deliberately
    carries no client identity, IP address, key fingerprint or feature value -- see
    AuditLogMiddleware. `request_id` defaults to a fresh UUID4 for an ad hoc call."""
    from datetime import datetime, timezone

    record: dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "service": service_name,
        "method": method,
        "path": path,
        "status_code": status_code,
        "latency_ms": latency_ms,
        "request_id": request_id or str(uuid.uuid4()),
    }
    if authenticated is not None:
        record["auth_configured"] = authenticated
    _audit_logger.info(json.dumps(record))


def record_model_status(service_name: str, *, loaded: bool, integrity_failure: bool = False) -> None:
    """Publishes aml_riskiq_model_loaded (gauge, 1/0) and aml_riskiq_model_integrity_failures_total
    (counter, created at 0 so the alert rule always has a series) for a scoring service."""
    set_custom_gauge(service_name, "model_loaded", 1.0 if loaded else 0.0)
    record_custom_metric(
        service_name, "model_integrity_failures_total", value=1.0 if integrity_failure else 0.0
    )


def record_decision(service_name: str, flagged: bool) -> None:
    """Counts one scoring decision (FLAG or PASS) -- the series behind the alert-rate drift rule."""
    record_custom_metric(service_name, "decisions_total", labels={"decision": "FLAG" if flagged else "PASS"})


def _json_safe(value: object) -> object:
    """Recursively replaces any non-finite float (NaN/Infinity/-Infinity) with its plain
    string name, leaving every other value untouched. Real bug this closes (found 2026-10-12,
    Improvement 3 production-readiness pass): a request carrying a NaN/Infinity field value
    (a valid Python float, and FastAPI's own JSON body parsing accepts the non-standard but
    widely-supported NaN/Infinity/-Infinity tokens) that FAILS Pydantic validation (e.g. via
    `serving/_request_validation.py`'s FiniteFloatFieldsModel) still crashed with an
    unhandled 500 -- not the expected clean 422 -- because FastAPI's default
    RequestValidationError handler echoes the raw offending value back inside the error
    detail, and strict JSON encoding (correctly) refuses to serialize a literal NaN/Infinity.
    Confirmed empirically against a real running service before this fix existed. This
    function is the generic fix: sanitize error payloads before they are serialized, so a
    non-finite input value is reported as a readable string ("NaN", "Infinity",
    "-Infinity") instead of crashing the response encoder -- never exposes anything beyond
    what the caller already sent."""
    if isinstance(value, float) and not math.isfinite(value):
        return "NaN" if value != value else ("Infinity" if value > 0 else "-Infinity")
    if isinstance(value, BaseException):
        # Pydantic v2 puts the raw exception object (not a string) in a model-level
        # validator error's `ctx.error` field -- found alongside the NaN/Infinity bug this
        # function exists for for, same empirical confirmation, same fix shape: render it as
        # text instead of letting the default JSON encoder crash on a non-serializable object.
        return str(value)
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def _validation_error_handler(request: Request, exc: RequestValidationError) -> Response:
    """Replaces FastAPI's default RequestValidationError handler so a non-finite float in
    the rejected input (see `_json_safe` above) is always reportable as a clean 422, never an
    unhandled 500. Behaviorally identical to FastAPI's own default handler (same
    `{"detail": [...]}` shape, same 422 status) for every other validation failure -- this
    only changes what happens with an otherwise-unserializable value."""
    from starlette.responses import JSONResponse

    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"detail": _json_safe(exc.errors())},
    )


def harden_app(app: FastAPI, service_name: str) -> Limiter:
    """Wires rate limiting + the request gateway (request id, security headers, metrics, JSON
    log) onto an already-built FastAPI app. Call this once, right after `app = FastAPI(...)`,
    in each service module. Returns the Limiter so the service can decorate its own routes
    with `@limiter.limit(score_rate_limit())`.

    API-key auth is deliberately NOT wired here as a blanket dependency -- it is attached per
    route (via `Depends(require_api_key)`) so /health, /ready and /metrics stay reachable for
    probes and Prometheus.

    Also calls `warn_if_open_mode()`, which raises RuntimeError and prevents the service from
    starting if AML_RISKIQ_REQUIRE_AUTH is set but AML_RISKIQ_API_KEYS is not."""
    limiter = get_limiter()
    app.state.limiter = limiter
    app.state.aml_service_name = service_name
    # NOTE: the ignore markers on the next lines follow slowapi's own documented pattern.
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _validation_error_handler)  # type: ignore[arg-type]
    app.add_middleware(AuditLogMiddleware, service_name=service_name)  # type: ignore[arg-type]
    warn_if_open_mode(service_name)
    return limiter


def _retry_after_seconds(request: Request, exc: RateLimitExceeded) -> int:
    """Seconds until the caller's window resets (from the limiter's own window stats), falling
    back to the full window length."""
    fallback = 60
    try:
        fallback = int(exc.limit.limit.get_expiry())  # type: ignore[union-attr]
        view = getattr(request.state, "view_rate_limit", None)
        if view is not None:
            reset_at, _remaining = request.app.state.limiter.limiter.get_window_stats(view[0], *view[1])
            return max(1, math.ceil(reset_at - time.time()))
    except Exception:  # noqa: BLE001 -- the header is advisory; never fail the 429 itself
        pass
    return max(1, fallback)


def _rate_limit_exceeded_handler(request: Request, exc: RateLimitExceeded) -> Response:
    from starlette.responses import JSONResponse

    client = getattr(request.state, "client_name", None) or "anonymous"
    service_name = getattr(request.app.state, "aml_service_name", "unknown")
    record_custom_metric(service_name, "rate_limited_total", labels={"client": client})
    response = JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={"detail": f"Rate limit exceeded: {exc.detail}"},
    )
    response.headers["Retry-After"] = str(_retry_after_seconds(request, exc))
    return response


__all__ = [
    "REQUEST_ID_HEADER",
    "SECURITY_HEADERS",
    "OPEN_PATHS",
    "KeyEntry",
    "wire_readiness_endpoint",
    "API_KEYS_ENV_VAR",
    "RATE_LIMIT_ENV_VAR",
    "REQUIRE_AUTH_ENV_VAR",
    "DEV_OPEN_MODE_ENV_VAR",
    "DEFAULT_KEY_ROLE",
    "ADMIN_ROLE",
    "require_api_key",
    "require_role",
    "require_any_role",
    "resolve_caller_role",
    "ANALYST_ROLE",
    "INVESTIGATOR_ROLE",
    "COMPLIANCE_OFFICER_ROLE",
    "PLATFORM_ROLES",
    "case_rate_limit",
    "CASE_RATE_LIMIT_ENV_VAR",
    "get_limiter",
    "score_rate_limit",
    "harden_app",
    "audit_log",
    "AuditLogMiddleware",
    "warn_if_open_mode",
    "render_metrics",
    "wire_metrics_endpoint",
    "record_custom_metric",
    "set_custom_gauge",
    "record_model_status",
    "record_decision",
]
