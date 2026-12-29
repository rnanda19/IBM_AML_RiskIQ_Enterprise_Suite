"""
Model-artifact integrity for every scoring service (BP1/BP2/BP4/BP5 pickles, BP3's rule JSON and
lookup Parquet).

A pickle file can run arbitrary code the moment it is opened, so a service must never open one
it cannot prove is the released artifact. Every committed artifact therefore has a SHA-256
sidecar next to it (``<file>.sha256``, the standard ``sha256sum`` output format). The bytes are
read once, hashed, compared in constant time against the sidecar, and only then deserialised
from the very same bytes (no second read, so the file cannot be swapped between check and load).

Behaviour:
  - sidecar present and matching          -> the artifact is loaded.
  - sidecar present and NOT matching      -> ModelIntegrityError; the service starts degraded
                                             (/ready 503, /score 503) and counts the failure in
                                             ``aml_riskiq_model_integrity_failures_total``.
  - no sidecar                            -> refused, unless the operator explicitly sets
                                             AML_RISKIQ_ALLOW_UNVERIFIED_MODEL=1 (local
                                             experiments only; never set in an image).
  - ``<NAME>_SHA256`` style override       -> callers may pass ``expected_sha256`` explicitly
                                             (e.g. from a deployment secret) instead of a sidecar.

``public_reason`` turns any load failure into a short, fixed phrase that may appear in /health,
/ready and 503 bodies; the full exception (which can contain filesystem paths) goes to the
server log only.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import pickle  # nosec B403 -- only ever used on bytes whose SHA-256 was verified first
from pathlib import Path
from typing import Any

ALLOW_UNVERIFIED_ENV_VAR = "AML_RISKIQ_ALLOW_UNVERIFIED_MODEL"
SIDECAR_SUFFIX = ".sha256"


class ModelIntegrityError(RuntimeError):
    """The artifact's SHA-256 does not match its recorded fingerprint."""


class MissingFingerprintError(RuntimeError):
    """The artifact has no recorded fingerprint and unverified loading is not allowed."""


def sidecar_path(path: Path) -> Path:
    return path.with_name(path.name + SIDECAR_SUFFIX)


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_sidecar(path: Path) -> Path:
    """Records the current SHA-256 of ``path`` in its sidecar (``sha256sum`` format). Used when
    an artifact is (re)published and by test fixtures that build synthetic stand-in artifacts."""
    digest = sha256_hex(Path(path).read_bytes())
    target = sidecar_path(Path(path))
    target.write_text(f"{digest}  {Path(path).name}\n", encoding="utf-8")
    return target


def expected_sha256(path: Path, explicit: str | None = None) -> str | None:
    if explicit and explicit.strip():
        return explicit.strip().lower()
    side = sidecar_path(Path(path))
    if side.exists():
        text = side.read_text(encoding="utf-8").split()
        return text[0].strip().lower() if text else None
    return None


def read_verified_bytes(path: Path, explicit_sha256: str | None = None) -> bytes:
    """Returns the artifact's bytes only after they match the recorded fingerprint."""
    data = Path(path).read_bytes()
    actual = sha256_hex(data)
    expected = expected_sha256(Path(path), explicit_sha256)
    if expected is None:
        if os.environ.get(ALLOW_UNVERIFIED_ENV_VAR, "").strip() != "1":
            raise MissingFingerprintError(
                f"no fingerprint for {Path(path).name} (add {Path(path).name}{SIDECAR_SUFFIX})"
            )
        return data
    if not hmac.compare_digest(actual, expected):
        raise ModelIntegrityError(
            f"fingerprint mismatch for {Path(path).name}: expected {expected[:12]}..., got {actual[:12]}..."
        )
    return data


def load_verified_pickle(path: Path, explicit_sha256: str | None = None) -> Any:
    data = read_verified_bytes(path, explicit_sha256)
    return pickle.loads(data)  # nosec B301 -- bytes verified against the released SHA-256 above


def load_verified_json(path: Path, explicit_sha256: str | None = None) -> Any:
    return json.loads(read_verified_bytes(path, explicit_sha256).decode("utf-8"))


def load_verified_parquet(path: Path, explicit_sha256: str | None = None) -> Any:
    import pandas as pd

    return pd.read_parquet(io.BytesIO(read_verified_bytes(path, explicit_sha256)))


def public_reason(exc: BaseException) -> str:
    """What /health, /ready and a 503 may say about a load failure -- never paths or details."""
    if isinstance(exc, FileNotFoundError):
        return "model artifact not found"
    if isinstance(exc, ModelIntegrityError):
        return "model fingerprint mismatch - artifact refused"
    if isinstance(exc, MissingFingerprintError):
        return "no fingerprint for the model artifact - refused"
    return "model artifact could not be loaded"


__all__ = [
    "ALLOW_UNVERIFIED_ENV_VAR",
    "MissingFingerprintError",
    "ModelIntegrityError",
    "expected_sha256",
    "load_verified_json",
    "load_verified_parquet",
    "load_verified_pickle",
    "public_reason",
    "read_verified_bytes",
    "sha256_hex",
    "sidecar_path",
    "write_sidecar",
]
