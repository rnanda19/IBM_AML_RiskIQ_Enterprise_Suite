"""
BP3 -- Transaction Network & Graph Intelligence: real, standalone FastAPI RULE-scoring
service.

NAMING: `_rule_` (not `_scoring_` alone, and never `_model_`) because BP3 has no trained ML
model (see reports/bp3_network_graph_intelligence/RULE_CARD.md). The real deployable
artifact is a directly-interpretable graph-STRUCTURAL RULE -- currently "2-hop proximity to
a TRAIN-flagged account" on the real LI-Medium account-to-account transaction graph
(2,032,095 real nodes, 4,363,197 real distinct directed edges) -- never a pickled
classifier. There is no SHAP/LIME, no `predict_proba`, no probability threshold here:
genuinely not applicable, not merely omitted (RULE_CARD.md, Explainability section).

REAL GAP THIS FILE CLOSES: BP3's own Dockerfile (src/docker/bp3_network_graph_intelligence/
Dockerfile) already points its CMD at `src.aml_riskiq.serving.bp3_scoring_service:app` and already
COPYs the real champion rule JSON into the image, but until this file was added,
`src/aml_riskiq/serving/bp3_rule_scoring_service.py` did not exist anywhere in `src/` -- the same
disclosed "ACTION NEEDED" gap BP1's and BP4's own service files closed for their BPs. The
Dockerfile's CMD target is updated alongside this file (see that Dockerfile's own
"RESOLVED" note).

Zero-fabrication / no-new-logic discipline: this service's `/score` route reproduces
Notebook 3's own in-kernel `score_account` decision for the real non-threshold champion
signal exactly -- `flagged = bool(near_train_flagged_account)` (see that notebook's
Section "Deployable Scoring Service", confirmed bit-identical to direct computation on a
real 2,000-row sample, 0 mismatches). The one real difference from Notebook 3's own
in-process self-test, disclosed honestly: that self-test's AccountFeatures request schema
took the already-computed `near_train_flagged_account` boolean as INPUT (it was testing
API wiring, not graph computation, against rows it had already labeled). A real deployed
service is handed an ACCOUNT KEY, not a pre-computed boolean, so this file adds exactly one
real lookup step Notebook 3 did not need for its own self-test: resolving that key against
the real per-account `near_train_flagged` table Notebook 3's in-kernel `near_flagged_ids`
set already computes (persisted to disk by this platform's 2026-10-02 notebook hardening
addition -- see that notebook's own "HARDENING ADDITION" comment). No new graph logic is
introduced -- this service never re-runs or re-derives the 2-hop BFS; it only looks up a
value Notebook 3 already computed.

Real artifacts loaded at import time (never hand-typed):
  - models/bp3_network_graph_intelligence/bp3_notebook3_champion_rule_<variant>.json
      (champion_signal, champion_column, is_threshold_signal, threshold, note)
  - models/bp3_network_graph_intelligence/bp3_notebook3_near_train_flagged_lookup_<variant>.parquet
      (node_key -> near_train_flagged, the real per-account table the notebook hardening
      addition persists -- does NOT exist until the maintainer re-runs Notebook 3 once post-patch)
  - reports/bp3_network_graph_intelligence/bp3_notebook3_validation_report_<variant>.json
      (real champion_name, real lift_ratio, real bootstrap CI -- for /score's metadata and
      /health; never re-typed by hand)

Environment variables:
  BP3_CHAMPION_RULE_PATH -- absolute path to the real champion rule JSON (optional; if
                            unset, resolved from BP3_DATASET_VARIANT below). Name matches
                            the Dockerfile's own existing env var.
  BP3_LOOKUP_PATH         -- absolute path to the real near_train_flagged lookup Parquet
                            (optional; if unset, resolved from BP3_DATASET_VARIANT below).
  BP3_DATASET_VARIANT     -- "HI-Small" or "LI-Medium" (default: "LI-Medium", this BP's
                            locked mandatory realism-validation tier).
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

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
from pydantic import BaseModel, create_model

try:
    from serving._integrity import load_verified_json, load_verified_parquet, public_reason
except ImportError:  # pragma: no cover -- exercised under Docker's import context, not pytest's
    from src.aml_riskiq.serving._integrity import load_verified_json, load_verified_parquet, public_reason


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
        f"{Path.cwd()}, {known}, and the Docker /app fallback). Set BP3_CHAMPION_RULE_PATH "
        "and BP3_LOOKUP_PATH directly to skip root resolution, or run this service from "
        "inside the real project tree."
    )


PROJECT_ROOT = _locate_project_root()
DATASET_VARIANT = os.environ.get("BP3_DATASET_VARIANT", "LI-Medium")
if DATASET_VARIANT not in ("HI-Small", "LI-Medium"):
    raise ValueError(f"BP3_DATASET_VARIANT must be 'HI-Small' or 'LI-Medium', got {DATASET_VARIANT!r}")
VARIANT_TAG = DATASET_VARIANT.lower().replace("-", "_")

MODELS_DIR = PROJECT_ROOT / "models" / "bp3_network_graph_intelligence"
REPORTS_DIR = PROJECT_ROOT / "reports" / "bp3_network_graph_intelligence"

_default_rule_path = MODELS_DIR / f"bp3_notebook3_champion_rule_{VARIANT_TAG}.json"
CHAMPION_RULE_PATH = Path(os.environ.get("BP3_CHAMPION_RULE_PATH", str(_default_rule_path)))

_default_lookup_path = MODELS_DIR / f"bp3_notebook3_near_train_flagged_lookup_{VARIANT_TAG}.parquet"
LOOKUP_PATH = Path(os.environ.get("BP3_LOOKUP_PATH", str(_default_lookup_path)))

REPORT_PATH = REPORTS_DIR / f"bp3_notebook3_validation_report_{VARIANT_TAG}.json"

if not REPORT_PATH.exists():
    raise FileNotFoundError(
        f"{REPORT_PATH} does not exist. This service reads Notebook 3's real saved validation "
        f"report for its champion_name, real lift_ratio, and real bootstrap CI -- run "
        f"Notebook 3 for '{DATASET_VARIANT}' first."
    )

# Fingerprint-verified load (v1.2.0): the rule JSON and the lookup Parquet are read only if
# their bytes match the committed SHA-256 sidecars. Any failure leaves the service up but
# DEGRADED (/ready and /score answer 503 with a short public reason).
MODEL_LOAD_ERROR: str | None = None
_MODEL_INTEGRITY_FAILED = False
_rule: dict = {}
try:
    _rule = load_verified_json(CHAMPION_RULE_PATH, os.environ.get("BP3_CHAMPION_RULE_SHA256"))
except Exception as _exc:  # noqa: BLE001 -- startup must report, not crash silently
    MODEL_LOAD_ERROR = public_reason(_exc)
    print(
        f"[bp3_rule_scoring_service] RULE NOT LOADED: {MODEL_LOAD_ERROR} ({type(_exc).__name__})",
        file=sys.stderr,
    )

with open(REPORT_PATH, encoding="utf-8") as _f:
    _report = json.load(_f)

# Real, saved values -- never re-typed by hand (Lesson #2's standing rule: any value a
# deployable service relies on comes from the notebook's own saved artifact, never a
# hand-typed re-derivation that could drift from what was actually validated).
CHAMPION_SIGNAL: str = _rule.get("champion_signal", "")
CHAMPION_COLUMN: str = _rule.get("champion_column", "")
IS_THRESHOLD_SIGNAL: bool = bool(_rule.get("is_threshold_signal", False))
THRESHOLD = _rule.get("threshold")

REAL_LIFT_RATIO: float = _report["test_metrics"]["lift_ratio"]
REAL_BOOTSTRAP_CI95_LOW: Optional[float] = _report.get("bootstrap", {}).get("ci95_low")
REAL_BOOTSTRAP_CI95_HIGH: Optional[float] = _report.get("bootstrap", {}).get("ci95_high")
REAL_CHAMPION_NAME: str = _report["champion_name"]

if IS_THRESHOLD_SIGNAL:
    # Disclosed, not worked around: this service's /score route (below) is built for BP3's
    # real current champion, the set-membership "near_train_flagged" rule. If a future real
    # re-run's champion flips back to a threshold-type structural signal (out/in/total-degree
    # or PageRank, top-decile), this service's lookup-table design no longer matches the real
    # champion and must not silently keep serving the old rule -- fail loudly instead.
    raise RuntimeError(
        f"Real saved champion rule ({CHAMPION_SIGNAL!r}) is a THRESHOLD signal, not the "
        f"set-membership 'near_train_flagged' rule this service is built for. This service's "
        f"/score route and its near_train_flagged lookup table do not apply to a threshold "
        f"signal -- a separate threshold-scoring service (reading real out_degree/in_degree/"
        f"total_degree/pagerank values directly, per threshold={THRESHOLD!r}) would be needed "
        f"instead. Not implemented here; disclosed rather than silently mismatched."
    )

# Real per-account lookup table -- Notebook 3's own already-computed near_flagged_ids BFS
# result, persisted by the 2026-10-02 hardening addition. Loaded once at import time and
# indexed by the real node_key (Bank|Account composite string, identical format to every
# other real key in this BP).
NEAR_TRAIN_FLAGGED_BY_KEY: dict | None = None
if MODEL_LOAD_ERROR is None:
    try:
        _lookup_df = load_verified_parquet(LOOKUP_PATH, os.environ.get("BP3_LOOKUP_SHA256"))
    except Exception as _exc:  # noqa: BLE001 -- startup must report, not crash silently
        MODEL_LOAD_ERROR = public_reason(_exc)
        print(
            f"[bp3_rule_scoring_service] LOOKUP NOT LOADED: {MODEL_LOAD_ERROR} ({type(_exc).__name__})",
            file=sys.stderr,
        )
    else:
        if "node_key" not in _lookup_df.columns or "near_train_flagged" not in _lookup_df.columns:
            raise ValueError(
                f"{LOOKUP_PATH} is missing the expected real columns ('node_key', "
                f"'near_train_flagged') -- got {list(_lookup_df.columns)!r}. This service never "
                f"guesses a replacement column name."
            )
        NEAR_TRAIN_FLAGGED_BY_KEY = (
            _lookup_df.set_index("node_key")["near_train_flagged"].astype(bool).to_dict()
        )
        del _lookup_df
_MODEL_INTEGRITY_FAILED = MODEL_LOAD_ERROR is not None and "fingerprint mismatch" in MODEL_LOAD_ERROR

print(
    f"[bp3_rule_scoring_service] Loaded real champion RULE {CHAMPION_SIGNAL!r} for variant "
    f"'{DATASET_VARIANT}' (rule_column={CHAMPION_COLUMN!r}, is_threshold_signal="
    f"{IS_THRESHOLD_SIGNAL}); real lift_ratio={REAL_LIFT_RATIO:.4f}x; "
    f"{len(NEAR_TRAIN_FLAGGED_BY_KEY or {}):,} real accounts in the near_train_flagged lookup."
)


class AccountKey(BaseModel):
    """Real request schema: the one real identifier every account in this BP's graph has --
    the (Bank, Account) composite key, identical string format to Notebook 3's own
    `node_key` ("<Bank>|<Account>", e.g. "070|10042B660", per RULE_CARD.md's own illustrative
    seed_node_key examples). This is NOT a model feature vector (BP3 has no trained model) --
    it is the account identifier a real investigator or upstream system would supply.

    Unlike BP1/BP2/BP4/BP5, BP3 needs no separate entity_ref field for the end-to-end AML
    workflow integration phase (2026-10-12): account_key IS the entity identifier (there is
    no separate transaction being scored -- see score_account()'s own docstring). Only
    event_timestamp is added, optionally, for the same reason every other BP's identifier
    fields are optional: a caller that omits it is byte-identical to this service's
    pre-integration behavior."""

    account_key: str
    event_timestamp: datetime | None = None


def score_account(account_key: str) -> dict:
    """Real rule lookup -- never a live graph recomputation (that logic lives only in
    Notebook 3's own vectorized 2-hop frontier BFS, which this service does not reproduce or
    re-derive). Looks up `account_key` in the real, already-computed near_train_flagged
    table. An account_key genuinely absent from that table (never seen anywhere in Notebook
    3's real LI-Medium graph as of its last run) gets an honest, disclosed "not in graph"
    response -- `near_train_flagged` is never fabricated as True or False for an unknown
    account."""
    if NEAR_TRAIN_FLAGGED_BY_KEY is None:
        raise HTTPException(status_code=503, detail=f"Rule not loaded: {MODEL_LOAD_ERROR}")
    if account_key not in NEAR_TRAIN_FLAGGED_BY_KEY:
        return {
            "account_key": account_key,
            "status": "account_not_in_graph_as_of_last_run",
            "near_train_flagged": None,
            "champion_signal": CHAMPION_SIGNAL,
            "champion_lift_ratio": REAL_LIFT_RATIO,
            "champion_lift_ratio_ci95": [REAL_BOOTSTRAP_CI95_LOW, REAL_BOOTSTRAP_CI95_HIGH],
            "dataset_variant": DATASET_VARIANT,
        }
    flagged = bool(NEAR_TRAIN_FLAGGED_BY_KEY[account_key])
    return {
        "account_key": account_key,
        "status": "ok",
        "near_train_flagged": flagged,
        "champion_signal": CHAMPION_SIGNAL,
        "champion_lift_ratio": REAL_LIFT_RATIO,
        "champion_lift_ratio_ci95": [REAL_BOOTSTRAP_CI95_LOW, REAL_BOOTSTRAP_CI95_HIGH],
        "dataset_variant": DATASET_VARIANT,
    }


app = FastAPI(title=f"BP3 Network-Signal Rule Scoring Service ({DATASET_VARIANT})")
_limiter = harden_app(app, "bp3_rule_scoring_service")
wire_metrics_endpoint(app)
record_model_status(
    "bp3_rule_scoring_service",
    loaded=NEAR_TRAIN_FLAGGED_BY_KEY is not None,
    integrity_failure=_MODEL_INTEGRITY_FAILED,
)


def _readiness_checks() -> dict[str, bool]:
    """Real readiness check (added 2026-10-12) -- BP3 has no trained model, so its
    equivalent of "the model is loaded" is "the real near_train_flagged lookup table (built
    once, at import time, from Notebook 3's own committed Parquet) is present and the
    champion rule signal resolved"."""
    return {
        "near_train_flagged_lookup_loaded": isinstance(NEAR_TRAIN_FLAGGED_BY_KEY, dict),
        "rule_fingerprint_verified": MODEL_LOAD_ERROR is None,
        "champion_signal_resolved": bool(CHAMPION_SIGNAL),
    }


wire_readiness_endpoint(app, _readiness_checks, lambda: MODEL_LOAD_ERROR)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok" if NEAR_TRAIN_FLAGGED_BY_KEY is not None else "degraded",
        "model_loaded": NEAR_TRAIN_FLAGGED_BY_KEY is not None,
        "model_load_error": MODEL_LOAD_ERROR,
        "dataset_variant": DATASET_VARIANT,
        "champion_signal": CHAMPION_SIGNAL,
        "is_threshold_signal": IS_THRESHOLD_SIGNAL,
        "real_lift_ratio": REAL_LIFT_RATIO,
        "real_lift_ratio_ci95": [REAL_BOOTSTRAP_CI95_LOW, REAL_BOOTSTRAP_CI95_HIGH],
        "accounts_in_lookup": len(NEAR_TRAIN_FLAGGED_BY_KEY or {}),
        "no_trained_model_note": (
            "BP3 has no trained ML model -- this is a RULE artifact (set-membership test), "
            "never a probability or threshold score."
        ),
    }


@app.post("/score")
@_limiter.limit(score_rate_limit())
def score_endpoint(request: Request, acct: AccountKey, _caller: str = Depends(require_api_key)) -> dict:
    result = score_account(acct.account_key)
    # Scoring-to-alert integration (requirement 1): BP3 has no probability/threshold pair
    # (genuinely not applicable -- see this module's own docstring), so its real binary rule
    # outcome is normalized to risk_score=1.0 meeting selected_threshold=1.0 exactly when
    # near_train_flagged is True; an account absent from the graph (near_train_flagged is
    # None, the "account_not_in_graph_as_of_last_run" status) is never alert-worthy -- it is
    # honestly unknown, never treated as a negative result.
    near_train_flagged = result.get("near_train_flagged")
    if near_train_flagged is not None:
        record_decision("bp3_rule_scoring_service", bool(near_train_flagged))
    alert_result = maybe_generate_and_dispatch_alert(
        service_name="bp3_rule_scoring_service",
        business_problem="BP3",
        detection_source=f"{CHAMPION_SIGNAL}_rule",
        entity_ref=acct.account_key,
        is_flagged=bool(near_train_flagged),
        risk_score=1.0 if near_train_flagged else 0.0,
        selected_threshold=1.0,
        model_name=REAL_CHAMPION_NAME,
        dataset_variant=DATASET_VARIANT,
        event_timestamp=acct.event_timestamp,
        reason_codes=[CHAMPION_SIGNAL],
    )
    if alert_result is not None:
        result["alert"] = alert_result
    return result


SERVICE_NAME = "bp3_rule_scoring_service"
MAX_BATCH = int(os.environ.get("AML_RISKIQ_MAX_BATCH", "1000"))
AccountKeyBatch = create_model("AccountKeyBatch", items=(list[AccountKey], ...))  # type: ignore[call-overload]


@app.post("/score/batch")
@_limiter.limit(score_rate_limit())
def score_batch_endpoint(
    request: Request, batch: AccountKeyBatch, _caller: str = Depends(require_api_key)  # type: ignore[valid-type]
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
        result = score_account(item.account_key)
        if result.get("near_train_flagged") is not None:
            record_decision(SERVICE_NAME, bool(result["near_train_flagged"]))
        results.append(result)
    return {"count": len(results), "results": results}
