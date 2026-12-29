"""v1.2.0 gateway controls in serving/_security.py: named rotatable keys, constant-time matching,
per-client rate limits with Retry-After, security headers, request-id hygiene, and log lines that
never carry client identity, key-derived values or request bodies."""

from __future__ import annotations

import importlib
import json
import logging
import sys
from pathlib import Path

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parents[2] / "src" / "aml_riskiq"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.fixture()
def sec(monkeypatch):
    for var in ("AML_RISKIQ_API_KEYS", "AML_RISKIQ_REQUIRE_AUTH", "AML_RISKIQ_SCORE_RATE_LIMIT"):
        monkeypatch.delenv(var, raising=False)
    return importlib.import_module("serving._security")


def _app(sec, limit: str = "3/minute") -> FastAPI:
    app = FastAPI()
    limiter = sec.harden_app(app, "gateway-test")

    @app.post("/score")
    @limiter.limit(limit)
    def score(request: Request, body: dict, _caller: str = Depends(sec.require_api_key)) -> dict:
        return {"ok": True}

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    sec.wire_metrics_endpoint(app)
    return app


def test_named_key_entries_parse_all_three_forms(sec, monkeypatch):
    monkeypatch.setenv(
        "AML_RISKIQ_API_KEYS", "gateway=service:k1, gateway=service:k1b,investigator:k2,bare-k3,pad:abc=="
    )
    entries = sec._configured_key_entries()
    assert sec.KeyEntry("gateway", "service", "k1") in entries
    assert sec.KeyEntry("gateway", "service", "k1b") in entries  # rotation: two keys, one client
    assert sec.KeyEntry("investigator", "investigator", "k2") in entries
    assert sec.KeyEntry("service", "service", "bare-k3") in entries
    assert sec.KeyEntry("pad", "pad", "abc==") in entries  # '=' inside a key is not a client name


def test_match_key_checks_every_entry_without_early_exit(sec, monkeypatch):
    monkeypatch.setenv("AML_RISKIQ_API_KEYS", "a=service:same,b=service:other")
    calls = []
    real = sec.hmac.compare_digest

    def counting(x, y):
        calls.append(1)
        return real(x, y)

    monkeypatch.setattr(sec.hmac, "compare_digest", counting)
    entries = sec._configured_key_entries()
    assert sec._match_key("same", entries).client == "a"
    assert len(calls) == len(entries)  # the first entry matched, but every entry was compared


def test_rotation_both_keys_accepted_then_old_removed(sec, monkeypatch):
    monkeypatch.setenv("AML_RISKIQ_API_KEYS", "gw=service:old-key,gw=service:new-key")
    client = TestClient(_app(sec, "100/minute"))
    assert client.post("/score", json={}, headers={"X-API-Key": "old-key"}).status_code == 200
    assert client.post("/score", json={}, headers={"X-API-Key": "new-key"}).status_code == 200
    monkeypatch.setenv("AML_RISKIQ_API_KEYS", "gw=service:new-key")
    assert client.post("/score", json={}, headers={"X-API-Key": "old-key"}).status_code == 401
    assert client.post("/score", json={}, headers={"X-API-Key": "new-key"}).status_code == 200


def test_rate_limit_is_per_client_with_retry_after(sec, monkeypatch):
    monkeypatch.setenv("AML_RISKIQ_API_KEYS", "alpha=service:ka,beta=service:kb")
    client = TestClient(_app(sec, "3/minute"))
    for _ in range(3):
        assert client.post("/score", json={}, headers={"X-API-Key": "ka"}).status_code == 200
    limited = client.post("/score", json={}, headers={"X-API-Key": "ka"})
    assert limited.status_code == 429
    retry_after = int(limited.headers["Retry-After"])
    assert 1 <= retry_after <= 60
    assert limited.headers["Cross-Origin-Resource-Policy"] == "same-origin"
    # a different client keeps its own budget
    assert client.post("/score", json={}, headers={"X-API-Key": "kb"}).status_code == 200
    metrics = client.get("/metrics").text
    assert 'aml_riskiq_rate_limited_total{service="gateway-test",client="alpha"} 1.0' in metrics
    assert 'aml_riskiq_client_requests_total{service="gateway-test",client="beta"}' in metrics


def test_unauthorised_requests_are_counted_as_401(sec, monkeypatch):
    monkeypatch.setenv("AML_RISKIQ_API_KEYS", "alpha=service:ka")
    client = TestClient(_app(sec, "100/minute"))
    assert client.post("/score", json={}, headers={"X-API-Key": "wrong"}).status_code == 401
    assert 'path="/score",status="401"' in client.get("/metrics").text


def test_log_lines_carry_no_identity_key_material_or_body(sec, monkeypatch, caplog):
    monkeypatch.setenv("AML_RISKIQ_API_KEYS", "alpha=service:super-secret-key")
    client = TestClient(_app(sec, "100/minute"))
    with caplog.at_level(logging.INFO, logger="aml_riskiq.audit"):
        caplog.clear()
        client.post("/score", json={"amount_paid": 987654.321}, headers={"X-API-Key": "super-secret-key"})
        records = [json.loads(r.message) for r in caplog.records if r.name == "aml_riskiq.audit"]
    assert records
    blob = json.dumps(records)
    for forbidden in ("super-secret-key", "alpha", "987654.321", "testclient", "caller_id", "client_ip"):
        assert forbidden not in blob
    assert sec._key_fingerprint("super-secret-key") not in blob
    assert records[-1]["path"] == "/score" and records[-1]["status_code"] == 200


def test_security_headers_on_every_response(sec):
    client = TestClient(_app(sec))
    resp = client.get("/health")
    for name, value in sec.SECURITY_HEADERS.items():
        assert resp.headers[name] == value


def test_latency_histogram_is_cumulative(sec):
    sec._latency_hist.clear()
    sec._latency_hist_sum.clear()
    sec._record_metric("svc", "GET", "/x", 200, 3.0)  # 3 ms
    sec._record_metric("svc", "GET", "/x", 200, 70.0)  # 70 ms
    text = sec.render_metrics()
    assert 'aml_riskiq_request_duration_seconds_bucket{service="svc",path="/x",le="0.005"} 1' in text
    assert 'aml_riskiq_request_duration_seconds_bucket{service="svc",path="/x",le="0.1"} 2' in text
    assert 'aml_riskiq_request_duration_seconds_bucket{service="svc",path="/x",le="+Inf"} 2' in text
    assert 'aml_riskiq_request_duration_seconds_count{service="svc",path="/x"} 2' in text


def test_auth_is_required_by_default_without_the_dev_opt_out(sec, monkeypatch):
    """Secure by default: no keys and no explicit AML_RISKIQ_DEV_OPEN_MODE -> refuse to start."""
    monkeypatch.delenv("AML_RISKIQ_DEV_OPEN_MODE", raising=False)
    assert sec._require_auth_enabled() is True
    with pytest.raises(RuntimeError, match="REFUSING TO START"):
        sec.harden_app(FastAPI(), "default-secure-test")


def test_require_auth_true_overrides_the_dev_opt_out(sec, monkeypatch):
    monkeypatch.setenv("AML_RISKIQ_REQUIRE_AUTH", "true")
    assert sec._require_auth_enabled() is True


def test_csp_on_docs_allows_only_the_swagger_cdn(sec):
    client = TestClient(_app(sec))
    directives = {
        part.strip().split()[0]: part.strip().split()[1:]
        for part in client.get("/docs").headers["Content-Security-Policy"].split(";")
        if part.strip()
    }
    assert directives["script-src"] == ["'self'", "'unsafe-inline'", "https://cdn.jsdelivr.net"]
    assert directives["frame-ancestors"] == ["'none'"]
