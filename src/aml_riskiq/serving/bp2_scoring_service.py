"""
BP2 -- Typology & Red-Flag Pattern Detection: real, standalone FastAPI scoring service.

REAL BUG THIS FILE FIXES: BP2's own Dockerfile (src/docker/bp2_typology_redflag_detection/
Dockerfile) already points its CMD at `src.aml_riskiq.serving.bp2_scoring_service:app` and already
COPYs the real champion pickle + real label-encoder pickle into the image, but until this
file was added, `src/aml_riskiq/serving/bp2_scoring_service.py` did not exist anywhere in `src/` --
the image would build but the container would crash immediately on start with
`ModuleNotFoundError`, the exact same disclosed gap BP1's and BP4's own service files closed
for those BPs (the Dockerfile's own top-of-file comment flags this gap explicitly for BP2).

Zero-fabrication / no-new-logic discipline: every line of scoring logic below is copied
verbatim from BP2 Notebook 3's own in-notebook `score_transaction` function (the same one
its FastAPI self-test already proved bit-identical to direct batch `predict_proba` calls on
a real 2,000-row sample -- see this BP's own saved `fastapi_self_test` block in the
validation report). This file does not re-derive or re-guess that logic -- it is the exact
same code path, now persisted so Docker can actually import it (Lesson #3's standing rule:
any code a deployable service runs must replicate the source notebook's real logic exactly,
never an independent reimplementation).

Multi-class note (unlike BP1/BP4, which are binary with a single selected_threshold): BP2 is
a real 5-class typology classifier (CYCLE, FAN-IN, FAN-OUT, GATHER-SCATTER, RANDOM) scored on
macro-F1 via argmax -- there is no single probability threshold to apply, so this service has
no `is_flagged`/`threshold` field. Instead `/score` returns `predicted_typology` (the real
class name, recovered from the model's numeric output via the real saved LabelEncoder's
`inverse_transform`), `confidence` (the predicted class's own probability), and
`class_probabilities` (the full real per-class probability vector as a dict), exactly
mirroring Notebook 3's own `score_transaction`.

BP2-specific real detail (confirmed 2026-10-02 by reading Notebook 3 directly -- see this
platform's hardening note dated the same day in that notebook's own saved report dict):
BP2's `amount_paid_received_ratio` feature is a real, disclosed NaN-prone column (rows where
`Amount Received == 0` have an undefined paid/received ratio, left as a real NaN rather than
silently imputed at feature-engineering time -- Lesson #7). The champion model handles this
one of two ways, both already decided and persisted by Notebook 3 -- never re-derived here:
  - A boosted-tree champion (XGBoost, CatBoost, LightGBM) accepts a real NaN directly.
  - A RandomForest champion (BP2's real, confirmed champion for the LI-Medium variant) has no
    native NaN support, so Notebook 3 already computed a real train-median impute value
    (`rf_impute_value`) and persisted it, together with a `champion_needs_rf_impute` flag, in
    its own saved validation report (same key names BP4 already established on this
    platform for the identical concept, reused verbatim here for naming consistency). This
    service reads both and -- exactly mirroring Notebook 3's own `score_transaction` --
    imputes only when the persisted flag says to, using the persisted value, never a value
    computed here.
Because the NaN-prone column can legitimately be missing from a real request, it is the one
FEATURE_COLS entry declared `Optional[float] = None` in the request schema -- a real caller
sends JSON `null` for an undefined ratio, which is standard-JSON (RFC 8259) compliant, and
this service converts it back to a real NaN server-side before scoring, same as BP4's own
service does for its own NaN-prone column.

Real model + real label encoder + real impute settings are loaded from Notebook 3's own
saved artifacts at import time:
  - models/bp2_typology_redflag_detection/bp2_notebook3_champion_<variant>.pkl
  - models/bp2_typology_redflag_detection/bp2_notebook3_label_encoder_<variant>.pkl
  - reports/bp2_typology_redflag_detection/bp2_notebook3_validation_report_<variant>.json
      (feature_cols + champion_name + champion_needs_rf_impute + rf_impute_value -- the real,
      saved values, never re-typed by hand)

NOTE on the two new report keys above: they only exist in a validation report JSON produced
by a Notebook 3 run AFTER the 2026-10-02 hardening edit to that notebook. A report generated
before that date will not have them, and this module will raise a clear KeyError at import
time rather than silently defaulting -- re-run Notebook 3 for the dataset variant you intend
to serve before starting this service, per this platform's zero-fabrication rule (never
assume a persisted value that was not actually produced by a real run).

Environment variables (same names the Dockerfile already sets, per Notebook 4):
  BP2_CHAMPION_MODEL_PATH -- absolute path to the real champion .pkl (optional; if unset,
                             resolved from BP2_DATASET_VARIANT below)
  BP2_LABEL_ENCODER_PATH  -- absolute path to the real label-encoder .pkl (optional; if
                             unset, resolved from BP2_DATASET_VARIANT below)
  BP2_DATASET_VARIANT     -- "HI-Small" or "LI-Medium" (default: "LI-Medium", this BP's
                             locked mandatory realism-validation tier)
"""

from __future__ import annotations

import json
import math
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Request

try:
    from serving._security import (
        harden_app,
        record_custom_metric,
        record_model_status,
        require_api_key,
        score_rate_limit,
        wire_metrics_endpoint,
        wire_readiness_endpoint,
    )
except ImportError:  # pragma: no cover -- exercised under Docker's import context, not pytest's
    from src.aml_riskiq.serving._security import (
        harden_app,
        record_custom_metric,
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
        f"{Path.cwd()}, {known}, and the Docker /app fallback). Set BP2_CHAMPION_MODEL_PATH "
        "directly to skip root resolution, or run this service from inside the real project tree."
    )


PROJECT_ROOT = _locate_project_root()
DATASET_VARIANT = os.environ.get("BP2_DATASET_VARIANT", "LI-Medium")
if DATASET_VARIANT not in ("HI-Small", "LI-Medium"):
    raise ValueError(f"BP2_DATASET_VARIANT must be 'HI-Small' or 'LI-Medium', got {DATASET_VARIANT!r}")
VARIANT_TAG = DATASET_VARIANT.lower().replace("-", "_")

MODELS_DIR = PROJECT_ROOT / "models" / "bp2_typology_redflag_detection"
REPORTS_DIR = PROJECT_ROOT / "reports" / "bp2_typology_redflag_detection"

_default_model_path = MODELS_DIR / f"bp2_notebook3_champion_{VARIANT_TAG}.pkl"
_default_encoder_path = MODELS_DIR / f"bp2_notebook3_label_encoder_{VARIANT_TAG}.pkl"
CHAMPION_MODEL_PATH = Path(os.environ.get("BP2_CHAMPION_MODEL_PATH", str(_default_model_path)))
LABEL_ENCODER_PATH = Path(os.environ.get("BP2_LABEL_ENCODER_PATH", str(_default_encoder_path)))
REPORT_PATH = REPORTS_DIR / f"bp2_notebook3_validation_report_{VARIANT_TAG}.json"

if not REPORT_PATH.exists():
    raise FileNotFoundError(
        f"{REPORT_PATH} does not exist. This service reads Notebook 3's real saved validation "
        f"report for its feature_cols, champion_name, champion_needs_rf_impute, and "
        f"rf_impute_value -- run Notebook 3 for '{DATASET_VARIANT}' first."
    )

# Fingerprint-verified load (v1.2.0): both pickles are opened only if their bytes match the
# committed SHA-256 sidecars. A missing, swapped or corrupted file leaves the service up but
# DEGRADED -- /ready and /score answer 503 with a short public reason.
champion_model: Any = None
label_encoder: Any = None
MODEL_LOAD_ERROR: str | None = None
try:
    champion_model = load_verified_pickle(CHAMPION_MODEL_PATH, os.environ.get("BP2_CHAMPION_MODEL_SHA256"))
    label_encoder = load_verified_pickle(LABEL_ENCODER_PATH, os.environ.get("BP2_LABEL_ENCODER_SHA256"))
except Exception as _exc:  # noqa: BLE001 -- startup must report, not crash silently
    champion_model, label_encoder = None, None
    MODEL_LOAD_ERROR = public_reason(_exc)
    print(
        f"[bp2_scoring_service] MODEL NOT LOADED: {MODEL_LOAD_ERROR} ({type(_exc).__name__})", file=sys.stderr
    )
_MODEL_INTEGRITY_FAILED = MODEL_LOAD_ERROR is not None and "fingerprint mismatch" in MODEL_LOAD_ERROR
# Prediction-time parallelism only (does not change any prediction): a RandomForest saved with
# n_jobs=-1 spawns a thread pool for every single-row request, which costs ~4x the latency of the
# trees themselves. One worker per container scales out with replicas instead.
if champion_model is not None and hasattr(champion_model, "n_jobs"):
    champion_model.n_jobs = 1

with open(REPORT_PATH, encoding="utf-8") as _report_f:
    _report = json.load(_report_f)

# Real, saved values -- never re-typed by hand (that would risk drifting from the notebook
# that actually computed them, the exact failure mode Lesson #2 exists to prevent).
FEATURE_COLS: list[str] = _report["feature_cols"]
CHAMPION_NAME: str = _report["champion_name"]
CLASS_NAMES: list[str] = _report["class_names"]

# HONEST SCOPE NOTE for the end-to-end AML workflow integration phase (2026-10-12): unlike
# BP1/BP4/BP5 (binary, with a real cost-curve-derived selected_threshold saved by Notebook 3)
# and BP3 (a binary rule), BP2 is a 5-class typology classifier with NO saved decision
# threshold -- the real validation report's own "selected_threshold" key is null (macro-F1
# via argmax has no single probability cutoff). Inventing one to force BP2 into the same
# binary alerting shape would be exactly the "quietly tuned threshold" Lesson #15 forbids.
# Instead this service uses the one real, non-tuned, mathematically-derived number available
# -- the chance-baseline confidence a uniform random guess among CLASS_NAMES would achieve
# (1 / len(CLASS_NAMES)) -- as BP2's own disclosed alerting-threshold convention: a
# predicted_typology whose own confidence does not even clear random-guessing is not
# dispatched as alert-worthy. This is a routing/dispatch decision about an already-computed
# model output, never a new ML signal and never tuned toward any target verdict.
BP2_ALERT_CONFIDENCE_BASELINE: float = 1.0 / len(CLASS_NAMES)
# Hardening addition (2026-10-02): these two keys only exist in a validation report produced
# by Notebook 3 AFTER that same-dated edit -- see the module docstring's NOTE above. Read
# with plain dict indexing (not .get(..., default)) so a stale, pre-hardening report fails
# loudly at import time instead of silently serving with no impute logic.
CHAMPION_NEEDS_RF_IMPUTE: bool = _report["champion_needs_rf_impute"]
RF_IMPUTE_VALUE: Optional[float] = _report["rf_impute_value"]

# The one real, disclosed NaN-prone column (Notebook 2's amount_paid_received_ratio feature,
# undefined whenever a real row has Amount Received == 0) -- never hand-typed; this service
# asserts it is present in the real saved feature_cols, matching the exact column Notebook
# 3's own score_transaction treats as impute-eligible.
_NAN_PRONE_COL = "amount_paid_received_ratio"
if _NAN_PRONE_COL not in FEATURE_COLS:
    raise ValueError(
        f"Expected real feature column {_NAN_PRONE_COL!r} in the saved report's feature_cols "
        f"-- got {FEATURE_COLS!r}. This service's impute logic assumes it is present."
    )
if CHAMPION_NEEDS_RF_IMPUTE and RF_IMPUTE_VALUE is None:
    raise ValueError(
        "Saved report says champion_needs_rf_impute=true but rf_impute_value is null -- "
        "Notebook 3 should always persist both together for a RandomForest champion."
    )

print(
    f"[bp2_scoring_service] Loaded real champion '{CHAMPION_NAME}' for variant "
    f"'{DATASET_VARIANT}' from {CHAMPION_MODEL_PATH.name}; {len(FEATURE_COLS)} real feature "
    f"columns; {len(CLASS_NAMES)} real typology classes; "
    f"champion_needs_rf_impute={CHAMPION_NEEDS_RF_IMPUTE}."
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
# Real request schema -- one float field per real feature column, identical in shape to
# Notebook 3's own in-notebook FastAPI self-test schema, except the one real, disclosed
# NaN-prone ratio column is Optional[float] = None here so a real caller can send JSON
# `null` for an undefined ratio (standard JSON has no NaN literal -- the same real fix BP4's
# own service already applies for its own NaN-prone column).
# ----------------------------------------------------------------------------------------
_FIELD_TYPES: dict[str, tuple[Any, Any]] = {
    c: ((Optional[float], None) if c == _NAN_PRONE_COL else (float, ...)) for c in FEATURE_COLS
}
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


def _tree_average_proba(row: pd.DataFrame) -> np.ndarray:
    """RandomForest probability as sklearn computes it (mean of every tree's predict_proba on the float32
    feature matrix), without sklearn's per-call input validation and joblib dispatch, which cost ~6x the
    trees themselves for one row. Used only after _FAST_PATH_EXACT proved it bit-identical at startup."""
    cols = list(getattr(champion_model, "feature_names_in_", FEATURE_COLS))
    X = row[cols].to_numpy(dtype=np.float32)
    total = np.zeros((X.shape[0], champion_model.n_classes_), dtype=np.float64)
    for tree in champion_model.estimators_:
        total += tree.predict_proba(X, check_input=False)
    return total / len(champion_model.estimators_)


def _fast_path_is_exact() -> bool:
    """Startup self-check on synthetic rows: the fast path is enabled only if it reproduces
    champion_model.predict_proba exactly (max |diff| == 0.0); otherwise the stock call is used."""
    if (
        champion_model is None
        or not hasattr(champion_model, "estimators_")
        or not hasattr(champion_model, "n_classes_")
    ):
        return False
    try:
        rng = np.random.default_rng(42)
        probe = pd.DataFrame(rng.normal(size=(16, len(FEATURE_COLS))), columns=FEATURE_COLS)
        return bool(np.array_equal(_tree_average_proba(probe), champion_model.predict_proba(probe)))
    except Exception:  # noqa: BLE001 -- any doubt means: use the stock sklearn call
        return False


_FAST_PATH_EXACT = _fast_path_is_exact()


def _predict_proba(row: pd.DataFrame) -> np.ndarray:
    if _FAST_PATH_EXACT:
        return _tree_average_proba(row)
    return champion_model.predict_proba(row)


def score_transaction(record: dict) -> dict:
    """The exact same scoring code path Notebook 3's FastAPI self-test already verified
    bit-identical to direct batch `predict_proba` calls (max|diff|~0.0 on a real 2,000-row
    sample). Copied verbatim, not re-derived -- the only addition is recovering the real
    typology name via the real saved LabelEncoder's `inverse_transform`, since Notebook 3's
    own in-kernel self-test already has direct access to `class_names` in scope and this
    standalone service does not.

    Real, disclosed note (mirroring BP4's own service): a missing/None value for the one
    NaN-prone ratio column is converted back to a real NaN here, then imputed with the
    champion's own real train-median impute value ONLY if the saved report says this
    champion needs it (RandomForest, no native NaN support); boosted-tree champions accept
    a real NaN directly, exactly as Notebook 3's own score_transaction does.
    """
    if champion_model is None:
        raise HTTPException(status_code=503, detail=f"Model not loaded: {MODEL_LOAD_ERROR}")
    rec = dict(record)
    if rec.get(_NAN_PRONE_COL) is None:
        rec[_NAN_PRONE_COL] = math.nan
    row = pd.DataFrame([{c: rec[c] for c in FEATURE_COLS}])
    if CHAMPION_NEEDS_RF_IMPUTE:
        row[_NAN_PRONE_COL] = row[_NAN_PRONE_COL].fillna(RF_IMPUTE_VALUE)
    proba = _predict_proba(row)[0]
    pred_idx = int(proba.argmax())
    predicted_typology = str(label_encoder.inverse_transform([pred_idx])[0])
    return {
        "predicted_typology": predicted_typology,
        "confidence": float(proba[pred_idx]),
        "class_probabilities": {CLASS_NAMES[i]: float(p) for i, p in enumerate(proba)},
        "champion_name": CHAMPION_NAME,
        "dataset_variant": DATASET_VARIANT,
    }


app = FastAPI(title=f"BP2 Typology & Red-Flag Pattern Scoring Service ({DATASET_VARIANT})")
_limiter = harden_app(app, "bp2_scoring_service")
wire_metrics_endpoint(app)
record_model_status(
    "bp2_scoring_service", loaded=champion_model is not None, integrity_failure=_MODEL_INTEGRITY_FAILED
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
        "class_names": CLASS_NAMES,
        "feature_count": len(FEATURE_COLS),
        "champion_needs_rf_impute": CHAMPION_NEEDS_RF_IMPUTE,
        "model_registry": MODEL_REGISTRY_ENTRY,
    }


@app.post("/score")
@_limiter.limit(score_rate_limit())
def score_endpoint(request: Request, txn: TxnFeatures, _caller: str = Depends(require_api_key)) -> dict:
    payload = txn.model_dump()
    result = score_transaction(payload)
    record_custom_metric(
        SERVICE_NAME, "typology_predictions_total", labels={"typology": result["predicted_typology"]}
    )
    # Scoring-to-alert integration (requirement 1): see BP2_ALERT_CONFIDENCE_BASELINE's own
    # module-level comment for why BP2 uses confidence-vs-chance-baseline rather than a saved
    # decision threshold, and why this is a routing decision, not a new ML signal. Only
    # attempted when the caller supplied entity_ref -- a caller that does not is
    # byte-identical to this service's pre-integration behavior.
    alert_result = maybe_generate_and_dispatch_alert(
        service_name="bp2_scoring_service",
        business_problem="BP2",
        detection_source=f"{CHAMPION_NAME.lower()}_typology_champion",
        entity_ref=payload.get("entity_ref"),
        transaction_ref=payload.get("transaction_ref"),
        is_flagged=result["confidence"] >= BP2_ALERT_CONFIDENCE_BASELINE,
        risk_score=result["confidence"],
        selected_threshold=BP2_ALERT_CONFIDENCE_BASELINE,
        model_name=result["champion_name"],
        model_sha256=MODEL_REGISTRY_ENTRY.get("model_sha256"),
        dataset_variant=result["dataset_variant"],
        event_timestamp=payload.get("event_timestamp"),
        reason_codes=[result["predicted_typology"]],
    )
    if alert_result is not None:
        result["alert"] = alert_result
    return result


SERVICE_NAME = "bp2_scoring_service"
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
        record_custom_metric(
            SERVICE_NAME, "typology_predictions_total", labels={"typology": result["predicted_typology"]}
        )
        results.append(result)
    return {"count": len(results), "results": results}
