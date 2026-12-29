# Architecture decision records
| # | Decision |
|---|---|
| [0001](0001-verify-artifact-fingerprint-before-loading.md) | Verify every artifact's SHA-256 before unpickling; start degraded instead of loading |
| [0002](0002-thresholds-come-from-saved-reports.md) | Thresholds and features are read from the saved validation reports, never re-typed |
| [0003](0003-one-container-per-service.md) | One container per business problem, one shared gateway module |
| [0004](0004-one-worker-per-container.md) | One Uvicorn worker per container; scale with replicas |
| [0005](0005-registry-alias-follows-governance.md) | The MLflow alias follows the two-gate verdict |
| [0006](0006-ai-agents-through-governed-apis.md) | AI agents use read-only tools through the secured APIs |
| [0007](0007-batch-scoring-never-raises-alerts.md) | Batch scoring never dispatches case alerts |
| [0008](0008-one-feed-every-report-format.md) | One feed per unit renders every report format, stamped with the feed hash |
