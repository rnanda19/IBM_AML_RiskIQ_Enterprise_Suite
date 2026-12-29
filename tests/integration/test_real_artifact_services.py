"""
v1.2.0 hardening tests against the REAL committed artifacts (no stubs).

Every BP1-BP5 champion artifact is committed with a SHA-256 sidecar, so these tests import each
real scoring service exactly as the container does, and check: the fingerprint-verified load,
/ready, real scoring on /score and /score/batch (batch == single, record for record), the batch
limit, security headers, request ids, Prometheus series, and that a tampered copy of the real
BP1 model is refused (service degraded, /ready 503, integrity counter incremented).
"""

from __future__ import annotations

import hashlib
import importlib
import shutil
import sys
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "src" / "aml_riskiq"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

ARTIFACTS = {
    "bp1": ["models/bp1_transaction_monitoring_detection/bp1_notebook3_champion_li_medium.pkl"],
    "bp2": [
        "models/bp2_typology_redflag_detection/bp2_notebook3_champion_li_medium.pkl",
        "models/bp2_typology_redflag_detection/bp2_notebook3_label_encoder_li_medium.pkl",
    ],
    "bp3": [
        "models/bp3_network_graph_intelligence/bp3_notebook3_champion_rule_li_medium.json",
        "models/bp3_network_graph_intelligence/bp3_notebook3_near_train_flagged_lookup_li_medium.parquet",
    ],
    "bp4": ["models/bp4_structuring_smurfing_detection/bp4_notebook3_champion_li_medium.pkl"],
    "bp5": ["models/bp5_correspondent_banking_crossborder_risk/bp5_li_medium_model_v1.pkl"],
}
MODULES = {
    "bp1": "serving.bp1_scoring_service",
    "bp2": "serving.bp2_scoring_service",
    "bp3": "serving.bp3_rule_scoring_service",
    "bp4": "serving.bp4_scoring_service",
    "bp5": "serving.bp5_scoring_service",
}
ENV_VARS = (
    "AML_RISKIQ_API_KEYS",
    "AML_RISKIQ_REQUIRE_AUTH",
    "AML_RISKIQ_SUITE_ROOT",
    "AML_RISKIQ_ALLOW_UNVERIFIED_MODEL",
    "BP1_CHAMPION_MODEL_PATH",
    "BP2_CHAMPION_MODEL_PATH",
    "BP2_LABEL_ENCODER_PATH",
    "BP3_CHAMPION_RULE_PATH",
    "BP3_LOOKUP_PATH",
    "BP4_CHAMPION_MODEL_PATH",
    "BP5_CHAMPION_MODEL_PATH",
)


def _all_artifacts_present() -> bool:
    return all((REPO / p).exists() for paths in ARTIFACTS.values() for p in paths)


pytestmark = pytest.mark.skipif(
    not _all_artifacts_present(), reason="real committed model artifacts are not present in this checkout"
)


def _fresh_import(name: str, monkeypatch: pytest.MonkeyPatch):
    for var in ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("AML_RISKIQ_SCORE_RATE_LIMIT", "100000/minute")
    monkeypatch.chdir(REPO)
    sys.modules.pop(name, None)
    return importlib.import_module(name)


@pytest.fixture(params=sorted(MODULES))
def real_service(request, monkeypatch):
    module = _fresh_import(MODULES[request.param], monkeypatch)
    yield request.param, module
    sys.modules.pop(MODULES[request.param], None)


def _sample_body(bp: str, module) -> dict:
    if bp == "bp3":
        lookup = pd.read_parquet(REPO / ARTIFACTS["bp3"][1])
        return {"account_key": str(lookup["node_key"].iloc[0])}
    return {c: 0.0 for c in module.FEATURE_COLS}


@pytest.mark.parametrize("bp", sorted(ARTIFACTS))
def test_committed_sidecars_match_committed_artifacts(bp):
    for rel in ARTIFACTS[bp]:
        path = REPO / rel
        sidecar = path.with_name(path.name + ".sha256")
        assert sidecar.exists(), f"missing fingerprint for {rel}"
        recorded = sidecar.read_text(encoding="utf-8").split()[0]
        assert recorded == hashlib.sha256(path.read_bytes()).hexdigest()


def test_real_service_is_ready_with_verified_artifact(real_service):
    bp, module = real_service
    client = TestClient(module.app)
    ready = client.get("/ready")
    assert ready.status_code == 200, ready.text
    assert ready.json()["checks"].get("model_fingerprint_verified", True) is True
    health = client.get("/health").json()
    assert health["status"] == "ok" and health["model_loaded"] is True and health["model_load_error"] is None


def test_real_service_scores_and_batch_matches_single(real_service):
    bp, module = real_service
    client = TestClient(module.app)
    body = _sample_body(bp, module)
    single = client.post("/score", json=body)
    assert single.status_code == 200, single.text
    batch = client.post("/score/batch", json={"items": [body, body]})
    assert batch.status_code == 200, batch.text
    payload = batch.json()
    assert payload["count"] == 2
    expected = {k: v for k, v in single.json().items() if k != "alert"}
    for result in payload["results"]:
        assert result == expected
    if bp in ("bp1", "bp4", "bp5"):
        assert 0.0 <= single.json()["probability"] <= 1.0
        assert single.json()["threshold"] == module.SELECTED_THRESHOLD
    if bp == "bp2":
        assert single.json()["predicted_typology"] in module.CLASS_NAMES
    if bp == "bp3":
        assert single.json()["status"] == "ok"
        assert isinstance(single.json()["near_train_flagged"], bool)


def test_batch_limits(real_service, monkeypatch):
    bp, module = real_service
    monkeypatch.setattr(module, "MAX_BATCH", 2)
    client = TestClient(module.app)
    body = _sample_body(bp, module)
    assert client.post("/score/batch", json={"items": [body] * 3}).status_code == 413
    assert client.post("/score/batch", json={"items": []}).status_code == 422


def test_security_headers_and_request_id(real_service):
    bp, module = real_service
    client = TestClient(module.app)
    resp = client.post("/score", json=_sample_body(bp, module), headers={"X-Request-ID": "trace-123.abc"})
    assert resp.headers["X-Request-ID"] == "trace-123.abc"
    for header in (
        "X-Content-Type-Options",
        "X-Frame-Options",
        "Content-Security-Policy",
        "Cross-Origin-Resource-Policy",
        "Referrer-Policy",
        "Cache-Control",
    ):
        assert header in resp.headers
    assert resp.headers["Cross-Origin-Resource-Policy"] == "same-origin"
    # a request id that could inject into a log pipeline is replaced, never echoed
    bad = client.get("/health", headers={"X-Request-ID": "x\ny" + "z" * 80})
    assert bad.headers["X-Request-ID"] != "x\ny" + "z" * 80
    assert len(bad.headers["X-Request-ID"]) == 36


def test_metrics_expose_model_status_histogram_and_decisions(real_service):
    bp, module = real_service
    client = TestClient(module.app)
    client.post("/score", json=_sample_body(bp, module))
    text = client.get("/metrics").text
    service = module.app.state.aml_service_name
    assert f'aml_riskiq_model_loaded{{service="{service}"}} 1.0' in text
    assert f'aml_riskiq_model_integrity_failures_total{{service="{service}"}} 0.0' in text
    assert "aml_riskiq_request_duration_seconds_bucket" in text
    if bp == "bp2":
        assert "aml_riskiq_typology_predictions_total" in text
    else:
        assert "aml_riskiq_decisions_total" in text


def _copy_bp1_tree(tmp_path: Path) -> Path:
    root = tmp_path / "suite"
    (root / "models" / "bp1_transaction_monitoring_detection").mkdir(parents=True)
    (root / "reports" / "bp1_transaction_monitoring_detection").mkdir(parents=True)
    (root / "PROJECT_STRUCTURE_LOCKED.md").write_text("fixture marker", encoding="utf-8")
    model = ARTIFACTS["bp1"][0]
    shutil.copy2(REPO / model, root / model)
    shutil.copy2(REPO / (model + ".sha256"), root / (model + ".sha256"))
    report = "reports/bp1_transaction_monitoring_detection/bp1_notebook3_validation_report_li_medium.json"
    shutil.copy2(REPO / report, root / report)
    return root / model


def test_tampered_real_model_is_refused(tmp_path, monkeypatch):
    model_path = _copy_bp1_tree(tmp_path)
    data = bytearray(model_path.read_bytes())
    data[len(data) // 2] ^= 0xFF  # one flipped byte in the real champion
    model_path.write_bytes(bytes(data))
    for var in ENV_VARS:
        monkeypatch.delenv(var, raising=False)
    sys.modules.pop("serving.bp1_scoring_service", None)
    monkeypatch.setenv("BP1_CHAMPION_MODEL_PATH", str(model_path))
    monkeypatch.chdir(model_path.parents[2])
    module = importlib.import_module("serving.bp1_scoring_service")
    try:
        assert module.champion_model is None
        client = TestClient(module.app)
        ready = client.get("/ready")
        assert ready.status_code == 503
        assert ready.json()["reason"] == "model fingerprint mismatch - artifact refused"
        assert str(tmp_path) not in ready.text  # public reason only, never a path
        assert client.get("/health").json()["status"] == "degraded"
        score = client.post("/score", json={c: 0.0 for c in module.FEATURE_COLS})
        assert score.status_code == 503
        text = client.get("/metrics").text
        assert 'aml_riskiq_model_loaded{service="bp1_scoring_service"} 0.0' in text
        assert 'aml_riskiq_model_integrity_failures_total{service="bp1_scoring_service"} 1.0' in text
    finally:
        sys.modules.pop("serving.bp1_scoring_service", None)


def test_missing_fingerprint_is_refused_unless_explicitly_allowed(tmp_path, monkeypatch):
    model_path = _copy_bp1_tree(tmp_path)
    model_path.with_name(model_path.name + ".sha256").unlink()
    for allow, expect_loaded in (("", False), ("1", True)):
        sys.modules.pop("serving.bp1_scoring_service", None)
        for var in ENV_VARS:
            monkeypatch.delenv(var, raising=False)
        monkeypatch.setenv("BP1_CHAMPION_MODEL_PATH", str(model_path))
        if allow:
            monkeypatch.setenv("AML_RISKIQ_ALLOW_UNVERIFIED_MODEL", allow)
        monkeypatch.chdir(model_path.parents[2])
        module = importlib.import_module("serving.bp1_scoring_service")
        assert (module.champion_model is not None) is expect_loaded
        if not expect_loaded:
            assert module.MODEL_LOAD_ERROR == "no fingerprint for the model artifact - refused"
    sys.modules.pop("serving.bp1_scoring_service", None)


def test_bp2_fast_tree_average_is_bit_identical_to_sklearn(monkeypatch):
    module = _fresh_import("serving.bp2_scoring_service", monkeypatch)
    try:
        assert module._FAST_PATH_EXACT is True
        import numpy as np

        rng = np.random.default_rng(7)
        rows = pd.DataFrame(
            rng.uniform(-3, 3, size=(64, len(module.FEATURE_COLS))), columns=module.FEATURE_COLS
        )
        assert np.array_equal(module._tree_average_proba(rows), module.champion_model.predict_proba(rows))
    finally:
        sys.modules.pop("serving.bp2_scoring_service", None)
