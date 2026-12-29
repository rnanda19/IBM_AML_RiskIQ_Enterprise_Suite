"""
BP5 -- Correspondent Banking & Cross-Border Wire Risk: real, standalone FastAPI scoring service.

REAL GAP THIS FILE CLOSES: BP5's Dockerfile (src/docker/bp5_correspondent_banking_crossborder_risk/
Dockerfile) and docker-compose.yml already existed and already pointed their CMD at
`src.aml_riskiq.serving.bp5_scoring_service:app`, but until this file was added,
`src/aml_riskiq/serving/bp5_scoring_service.py` did not exist anywhere in `src/` -- the image would
build but the container would crash immediately on start with `ModuleNotFoundError`. Notebook
4's own packaging cell flagged this explicitly as a "DISCLOSED GAP ... ACTION NEEDED" and
printed "No hardening pass has touched BP5 yet" -- this is that hardening pass, mirroring the
same extraction already done for BP1/BP2/BP3/BP4.

Zero-fabrication / no-new-logic discipline: every line of scoring logic below is copied
verbatim from BP5 Notebook 3's own in-notebook `score_transaction` function (the same one its
FastAPI self-test already proved bit-identical to direct batch `predict_proba` calls on a real
5,000-row sample, both variants -- max_abs_diff=0.0, 0 mismatches, confirmed from each
variant's own saved `fastapi_self_test` block). This file does not re-derive or re-guess that
logic -- it is the exact same code path, now persisted so Docker can actually import it
(Lesson #3's standing rule: any code a deployable service runs must replicate the source
notebook's real logic exactly, never an independent reimplementation).

BP5-specific real detail (simpler than BP4, NOT copy-pasted blind): BP5 Notebook 3's own
in-kernel FastAPI self-test comment states explicitly that "BP5 has no disclosed-NaN column
anywhere in FEATURE_COLS" (unlike BP4's rolling-window ratio column) -- every one of BP5's 27
real feature columns is `(float, ...)`, required, no NaN/impute handling needed at all. This
service's request schema and `score_transaction` therefore have no Optional[float] field and
no impute branch, matching Notebook 3's own simpler schema exactly.

Real model + real threshold are loaded from Notebook 3's own saved artifacts at import time:
  - models/bp5_correspondent_banking_crossborder_risk/bp5_<variant>_model_v1.pkl
      (BP5's own real filename convention -- confirmed from Notebook 3's own save code and the
      real on-disk listing: bp5_hi_small_model_v1.pkl / bp5_li_medium_model_v1.pkl. This is a
      DIFFERENT naming pattern from BP4's "bp4_notebook3_champion_<variant>.pkl" -- BP5's own
      real filenames are used here, never BP4's pattern copy-pasted blind.)
  - reports/bp5_correspondent_banking_crossborder_risk/bp5_notebook3_validation_report_<variant>.json
      (selected_threshold + feature_cols -- the real, saved values, never re-typed by hand)

Environment variables (same names the existing Dockerfile already sets, per Notebook 4):
  BP5_CHAMPION_MODEL_PATH -- absolute path to the real champion .pkl (optional; if unset,
                             resolved from BP5_DATASET_VARIANT below)
  BP5_DATASET_VARIANT     -- "HI-Small" or "LI-Medium" (default: "LI-Medium", this BP's
                             locked mandatory realism-validation tier)
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request

try:
    from serving._security import (
        harden_app,
        record_decision,
        record_model_status,
        require_api_key,
        score_rate_limit,
        wire_metrics_endpoint,
        wire_readiness_endpoint,
    )
except ImportError:  # pragma: no cover -- exercised under Docker's import context, not pytest's
    from src.aml_riskiq.serving._security import (
        harden_app,
        record_decision,
        record_model_status,
        require_api_key,
        score_rate_limit,
        wire_metrics_endpoint,
        wire_readiness_endpoint,
    )
try:
    from serving._alert_dispatch import maybe_generate_and_dispatch_alert
except ImportError:  # pragma: no cover -- exercised under Docker's import context, not pytest's
    from src.aml_riskiq.serving._alert_dispatch import maybe_generate_and_dispatch_alert
from pydantic import create_model

try:
    from serving._request_validation import FiniteFloatFieldsModel
except ImportError:  # pragma: no cover -- exercised under Docker's import context, not pytest's
    from src.aml_riskiq.serving._request_validation import FiniteFloatFieldsModel
try:
    from serving._integrity import load_verified_pickle, public_reason
except ImportError:  # pragma: no cover -- exercised under Docker's import context, not pytest's
    from src.aml_riskiq.serving._integrity import load_verified_pickle, public_reason


# ----------------------------------------------------------------------------------------
# Real project-root resolution -- same pattern every notebook and service in this platform
# uses, so this service resolves correctly whether run locally, from Docker (repo root as
# build context, per Notebook 4's own Dockerfile comment), or from any other real working
# directory.
# ----------------------------------------------------------------------------------------
def _locate_project_root() -> Path:
    _override = os.environ.get("AML_RISKIQ_SUITE_ROOT")
    if _override and Path(_override).is_dir():
        return Path(_override)
    cur = Path.cwd()
    for _ in range(8):
        if (cur / "PROJECT_STRUCTURE_LOCKED.md").exists():
            return cur
        if cur.parent == cur:
            break
        cur = cur.parent
    known = Path.home() / "Documents" / "IBM_AML_RiskIQ_Enterprise_Suite"
    if (known / "PROJECT_STRUCTURE_LOCKED.md").exists():
        return known
    # Docker fallback: Notebook 4's own Dockerfile COPYs `src/` and `models/` to /app, with no
    # PROJECT_STRUCTURE_LOCKED.md marker in the image -- /app IS the real project root inside
    # the container in that case. Checked explicitly rather than assumed.
    if Path("/app/src").is_dir() and Path("/app/models").is_dir():
        return Path("/app")
    raise FileNotFoundError(
        "Could not locate the project root (checked an upward walk from "
        f"{Path.cwd()}, {known}, and the Docker /app fallback). Set BP5_CHAMPION_MODEL_PATH "
        "directly to skip root resolution, or run this service from inside the real project tree."
    )


PROJECT_ROOT = _locate_project_root()
DATASET_VARIANT = os.environ.get("BP5_DATASET_VARIANT", "LI-Medium")
if DATASET_VARIANT not in ("HI-Small", "LI-Medium"):
    raise ValueError(f"BP5_DATASET_VARIANT must be 'HI-Small' or 'LI-Medium', got {DATASET_VARIANT!r}")
VARIANT_TAG = DATASET_VARIANT.lower().replace("-", "_")

MODELS_DIR = PROJECT_ROOT / "models" / "bp5_correspondent_banking_crossborder_risk"
REPORTS_DIR = PROJECT_ROOT / "reports" / "bp5_correspondent_banking_crossborder_risk"

# BP5's own real filename convention (confirmed from Notebook 3's own save code and the real
# on-disk listing) -- NOT BP4's "bp4_notebook3_champion_<variant>.pkl" pattern.
_default_model_path = MODELS_DIR / f"bp5_{VARIANT_TAG}_model_v1.pkl"
CHAMPION_MODEL_PATH = Path(os.environ.get("BP5_CHAMPION_MODEL_PATH", str(_default_model_path)))
REPORT_PATH = REPORTS_DIR / f"bp5_notebook3_validation_report_{VARIANT_TAG}.json"

if not REPORT_PATH.exists():
    raise FileNotFoundError(
        f"{REPORT_PATH} does not exist. This service reads Notebook 3's real saved validation "
        f"report for its selected_threshold and feature_cols -- run Notebook 3 for "
        f"'{DATASET_VARIANT}' first."
    )

# Fingerprint-verified load (v1.2.0): the pickle is opened only if its bytes match the committed
# SHA-256 sidecar. A missing, swapped or corrupted file leaves the service up but DEGRADED --
# /ready and /score answer 503 with a short public reason, the full error goes to the log only.
champion_model: Any = None
MODEL_LOAD_ERROR: str | None = None
try:
    champion_model = load_verified_pickle(CHAMPION_MODEL_PATH, os.environ.get("BP5_CHAMPION_MODEL_SHA256"))
except Exception as _exc:  # noqa: BLE001 -- startup must report, not crash silently
    MODEL_LOAD_ERROR = public_reason(_exc)
    print(
        f"[bp5_scoring_service] MODEL NOT LOADED: {MODEL_LOAD_ERROR} ({type(_exc).__name__})", file=sys.stderr
    )
_MODEL_INTEGRITY_FAILED = MODEL_LOAD_ERROR is not None and "fingerprint mismatch" in MODEL_LOAD_ERROR
# Prediction-time parallelism only (does not change any prediction): one thread per request,
# one worker per container; scale out with replicas instead of threads inside one request.
if champion_model is not None and hasattr(champion_model, "n_jobs"):
    champion_model.n_jobs = 1

with open(REPORT_PATH, encoding="utf-8") as _report_f:
    _report = json.load(_report_f)

# Real, saved values -- never re-typed by hand (that would risk drifting from the notebook
# that actually computed them, the exact failure mode Lesson #2 exists to prevent).
FEATURE_COLS: list[str] = _report["feature_cols"]
SELECTED_THRESHOLD: float = _report["selected_threshold"]
CHAMPION_NAME: str = _report["champion_name"]

print(
    f"[bp5_scoring_service] Loaded real champion '{CHAMPION_NAME}' for variant "
    f"'{DATASET_VARIANT}' from {CHAMPION_MODEL_PATH.name}; "
    f"selected_threshold={SELECTED_THRESHOLD:.6f}; {len(FEATURE_COLS)} real feature columns."
)

# Real model-registry fingerprint -- computed once at import time from the actual on-disk
# model file (never cached across different files, never guessed); exposed via /health so a
# caller can verify exactly which model artifact this running process loaded.
try:
    from serving._model_registry import build_registry_entry
except ImportError:  # pragma: no cover -- exercised under Docker's import context, not pytest's
    from src.aml_riskiq.serving._model_registry import build_registry_entry

MODEL_REGISTRY_ENTRY = build_registry_entry(
    model_path=CHAMPION_MODEL_PATH,
    champion_name=CHAMPION_NAME,
    dataset_variant=DATASET_VARIANT,
    report_generated_at_utc=_report.get("generated_at_utc"),
)

# ----------------------------------------------------------------------------------------
# Real request schema -- one float field per real feature column, identical to Notebook 3's
# own in-notebook FastAPI self-test schema (same FIELD_TYPES construction). Unlike BP4, BP5
# has no disclosed-NaN column anywhere in FEATURE_COLS, so every field is simply
# (float, ...), required -- no Optional[float] special case needed.
# ----------------------------------------------------------------------------------------
_FIELD_TYPES: dict[str, tuple[Any, Any]] = {c: (float, ...) for c in FEATURE_COLS}
# Optional, non-feature identifier fields added for the end-to-end AML workflow integration
# phase (2026-10-12) -- see serving/_alert_dispatch.py's module docstring. Purely additive:
# score_transaction() below only ever reads FEATURE_COLS keys from its input dict, so these
# extra fields are silently ignored by the real scoring logic -- a caller that omits them
# sees byte-identical /score behavior to before this phase existed.
_FIELD_TYPES["entity_ref"] = (str | None, None)
_FIELD_TYPES["transaction_ref"] = (str | None, None)
_FIELD_TYPES["event_timestamp"] = (datetime | None, None)
TxnFeatures = create_model(
    "TxnFeatures", __base__=FiniteFloatFieldsModel, **_FIELD_TYPES
)  # type: ignore[call-overload]  # pydantic's mypy plugin only validates create_model()
# calls that use literal field definitions; here the fields are built dynamically from
# FEATURE_COLS (loaded from the real saved validation report at runtime, per Lesson #2 --
# never hardcode feature names), which mypy cannot statically verify. This is pydantic's
# own documented limitation for dynamic create_model() usage, not a real type error.


def score_transaction(record: dict) -> dict:
    """The exact same scoring code path Notebook 3's FastAPI self-test already verified
    bit-identical to direct batch `champion_model.predict_proba` calls (max|diff|=0.0 on a
    real 5,000-row sample, both variants). Copied verbatim, not re-derived."""
    if champion_model is None:
        raise HTTPException(status_code=503, detail=f"Model not loaded: {MODEL_LOAD_ERROR}")
    row = pd.DataFrame([{c: record[c] for c in FEATURE_COLS}])
    proba = float(champion_model.predict_proba(row)[:, 1][0])
    return {
        "probability": proba,
        "is_flagged": bool(proba >= SELECTED_THRESHOLD),
        "threshold": SELECTED_THRESHOLD,
        "champion_name": CHAMPION_NAME,
        "dataset_variant": DATASET_VARIANT,
    }


app = FastAPI(title=f"BP5 Correspondent Banking & Cross-Border Wire Risk Scoring Service ({DATASET_VARIANT})")
_limiter = harden_app(app, "bp5_scoring_service")
wire_metrics_endpoint(app)
record_model_status(
    "bp5_scoring_service", loaded=champion_model is not None, integrity_failure=_MODEL_INTEGRITY_FAILED
)


def _readiness_checks() -> dict[str, bool]:
    """Real readiness check (added 2026-10-12) -- see wire_readiness_endpoint's own
    docstring for why this is distinct from /health in this architecture."""
    return {
        "champion_model_loaded": champion_model is not None,
        "model_fingerprint_verified": MODEL_LOAD_ERROR is None,
        "feature_cols_loaded": len(FEATURE_COLS) > 0,
    }


wire_readiness_endpoint(app, _readiness_checks, lambda: MODEL_LOAD_ERROR)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok" if champion_model is not None else "degraded",
        "model_loaded": champion_model is not None,
        "model_load_error": MODEL_LOAD_ERROR,
        "dataset_variant": DATASET_VARIANT,
        "champion_name": CHAMPION_NAME,
        "selected_threshold": SELECTED_THRESHOLD,
        "feature_count": len(FEATURE_COLS),
        "model_registry": MODEL_REGISTRY_ENTRY,
    }


@app.post("/score")
@_limiter.limit(score_rate_limit())
def score_endpoint(request: Request, txn: TxnFeatures, _caller: str = Depends(require_api_key)) -> dict:
    payload = txn.model_dump()
    result = score_transaction(payload)
    record_decision("bp5_scoring_service", result["is_flagged"])
    # Scoring-to-alert integration (requirement 1): only attempted when the caller supplied
    # entity_ref -- a caller that does not is byte-identical to this service's pre-integration
    # behavior (see maybe_generate_and_dispatch_alert()'s own docstring for every skip path).
    alert_result = maybe_generate_and_dispatch_alert(
        service_name="bp5_scoring_service",
        business_problem="BP5",
        detection_source=f"{CHAMPION_NAME.lower()}_champion",
        entity_ref=payload.get("entity_ref"),
        transaction_ref=payload.get("transaction_ref"),
        is_flagged=result["is_flagged"],
        risk_score=result["probability"],
        selected_threshold=result["threshold"],
        model_name=result["champion_name"],
        model_sha256=MODEL_REGISTRY_ENTRY.get("model_sha256"),
        dataset_variant=result["dataset_variant"],
        event_timestamp=payload.get("event_timestamp"),
    )
    if alert_result is not None:
        result["alert"] = alert_result
    return result


SERVICE_NAME = "bp5_scoring_service"
MAX_BATCH = int(os.environ.get("AML_RISKIQ_MAX_BATCH", "1000"))
TxnFeaturesBatch = create_model("TxnFeaturesBatch", items=(list[TxnFeatures], ...))  # type: ignore[call-overload]


@app.post("/score/batch")
@_limiter.limit(score_rate_limit())
def score_batch_endpoint(
    request: Request, batch: TxnFeaturesBatch, _caller: str = Depends(require_api_key)  # type: ignore[valid-type]
) -> dict:
    """Bulk scoring for back-testing and file-based reviews: the same per-record code path as
    /score, at most AML_RISKIQ_MAX_BATCH records (413 above that, 422 for an empty batch).
    Deliberately does NOT dispatch case-management alerts -- alerting stays on the real-time
    /score route, so a bulk re-score can never flood the investigator queue."""
    items = batch.items  # type: ignore[attr-defined]
    if not items:
        raise HTTPException(status_code=422, detail="batch must contain at least one record")
    if len(items) > MAX_BATCH:
        raise HTTPException(status_code=413, detail=f"batch larger than {MAX_BATCH} records")
    results = []
    for item in items:
        result = score_transaction(item.model_dump())
        record_decision(SERVICE_NAME, result["is_flagged"])
        results.append(result)
    return {"count": len(results), "results": results}
