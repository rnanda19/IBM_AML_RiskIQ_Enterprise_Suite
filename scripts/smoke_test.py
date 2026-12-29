#!/usr/bin/env python3
"""Smoke test for one running AML RiskIQ service - local container, staging or production.

    python scripts/smoke_test.py --service bp1 --url http://127.0.0.1:8000 --key "$KEY"
    python scripts/smoke_test.py --service case --url http://127.0.0.1:8005 --key "$ADMIN_KEY"

Scoring services (bp1-bp5) - checks, in order: liveness, readiness (fingerprint-verified artifact loaded), the
API key is enforced (wrong key -> 401), a real score from the released model (request built from the service's
own OpenAPI schema; BP1/BP4/BP5 use their saved selected_threshold, BP2 returns one of its five typologies, BP3
looks up a real account that the committed lookup marks as near a flagged account), batch scoring, request id
echo, security headers, and the Prometheus series (model loaded = 1).
Case management - liveness, readiness, an unauthenticated write is refused (401), an authorised read works,
security headers and metrics. Standard library only. Exit code 0 = all checks passed.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

# A real account from the committed BP3 lookup that the 2-hop rule marks near a TRAIN-flagged account
# (the same key the integrated-workflow CI job uses).
BP3_FLAGGED_ACCOUNT = "020|800104D70"
BP2_TYPOLOGIES = {"CYCLE", "FAN-IN", "FAN-OUT", "GATHER-SCATTER", "RANDOM"}
SERVICE_NAMES = {
    "bp1": "bp1_scoring_service",
    "bp2": "bp2_scoring_service",
    "bp3": "bp3_rule_scoring_service",
    "bp4": "bp4_scoring_service",
    "bp5": "bp5_scoring_service",
    "case": "case_management_service",
}


def call(base: str, path: str, key: str | None = None, body: object | None = None, rid: str | None = None):
    req = urllib.request.Request(base.rstrip("/") + path, method="POST" if body is not None else "GET")
    if body is not None:
        req.data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("X-API-Key", key)
    if rid:
        req.add_header("X-Request-ID", rid)
    try:
        with urllib.request.urlopen(
            req, timeout=20
        ) as r:  # nosec B310 - URL is the operator's own deployment
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read().decode()


def sample_request(base: str, service: str) -> dict:
    """One record built from the service's own published request schema (all features 0.0)."""
    if service == "bp3":
        return {"account_key": BP3_FLAGGED_ACCOUNT}
    _, _, text = call(base, "/openapi.json")
    schema = json.loads(text)["components"]["schemas"]["TxnFeatures"]
    return {name: 0.0 for name in schema.get("required", [])}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--service", required=True, choices=sorted(SERVICE_NAMES))
    ap.add_argument("--url", default=os.environ.get("AML_RISKIQ_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--key", default=os.environ.get("AML_RISKIQ_API_KEY", ""))
    a = ap.parse_args()
    failures: list[str] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        print(f"{'PASS' if ok else 'FAIL'}  {name}{('  - ' + detail) if detail and not ok else ''}")
        if not ok:
            failures.append(name)

    s, h, b = call(a.url, "/health")
    check("liveness /health", s == 200, b[:200])
    s, _, b = call(a.url, "/ready")
    check("readiness /ready (verified artifact loaded)", s == 200, b[:200])
    check(
        "security headers set",
        h.get("x-content-type-options") == "nosniff"
        and "content-security-policy" in h
        and h.get("cross-origin-resource-policy") == "same-origin",
    )

    if a.service == "case":
        s, _, _ = call(a.url, "/alerts/x/notes", body={"text": "no key"})
        check("unauthenticated write refused (401)", s == 401, f"got {s}")
        s, h, b = call(a.url, "/alerts", key=a.key, rid="smoke-case")
        check("authorised read of /alerts", s == 200, b[:200])
        check("request id returned", h.get("x-request-id") == "smoke-case")
    else:
        body = sample_request(a.url, a.service)
        if a.key:
            s, _, _ = call(a.url, "/score", key="definitely-wrong", body=body)
            check("API key enforced (wrong key -> 401)", s == 401, f"got {s}")
        s, h, b = call(a.url, "/score", key=a.key, body=body, rid="smoke-score")
        r = json.loads(b) if s == 200 else {}
        check("score returns 200", s == 200, b[:200])
        check("request id returned", h.get("x-request-id") == "smoke-score")
        if a.service in ("bp1", "bp4", "bp5"):
            _, _, hb = call(a.url, "/health")
            threshold = json.loads(hb).get("selected_threshold")
            check(
                "saved selected_threshold in force and all-zero record not flagged",
                r.get("threshold") == threshold
                and r.get("is_flagged") is False
                and 0 <= r.get("probability", -1) <= 1,
                b[:200],
            )
        elif a.service == "bp2":
            check(
                "typology is one of the five validated classes",
                r.get("predicted_typology") in BP2_TYPOLOGIES,
                b[:200],
            )
        else:
            check(
                "real flagged account is near a TRAIN-flagged account",
                r.get("near_train_flagged") is True,
                b[:200],
            )
        s, _, b = call(a.url, "/score/batch", key=a.key, body={"items": [body, body]})
        check("batch scoring", s == 200 and json.loads(b).get("count") == 2, b[:200])

    s, _, b = call(a.url, "/metrics")
    check("Prometheus metrics exposed", s == 200 and "aml_riskiq_requests_total" in b, b[:200])
    if a.service != "case":
        check(
            "model-loaded gauge is 1",
            f'aml_riskiq_model_loaded{{service="{SERVICE_NAMES[a.service]}"}} 1.0' in b,
        )
    print(f"\n{'ALL CHECKS PASSED' if not failures else f'{len(failures)} CHECK(S) FAILED'} against {a.url}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
