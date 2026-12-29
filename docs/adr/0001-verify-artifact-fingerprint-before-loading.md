# 0001 - Verify every artifact's SHA-256 before unpickling
Status: accepted (v1.2.0)

**Context.** BP1/BP2/BP4/BP5 load pickles, and a pickle executes code when opened. A swapped or corrupted file in
an image or volume would run with the service's permissions.

**Decision.** Every committed artifact has a `<file>.sha256` sidecar. `serving/_integrity.py` reads the bytes once,
compares them in constant time with the sidecar and only then deserialises the same bytes. A missing sidecar or a
mismatch leaves the process running but degraded: `/ready` and `/score` answer 503 with a fixed public reason,
`aml_riskiq_model_loaded` is 0 and `aml_riskiq_model_integrity_failures_total` increments (alerts
ModelNotLoaded / ModelIntegrityFailure). `AML_RISKIQ_ALLOW_UNVERIFIED_MODEL=1` exists for local experiments only.

**Consequences.** Re-publishing a model means updating its sidecar in the same commit (and `MODEL_REGISTRY.md`);
the tests check both against the committed bytes.
