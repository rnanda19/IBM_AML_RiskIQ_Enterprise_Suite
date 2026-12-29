# 0007 - Batch scoring never dispatches case alerts
Status: accepted (v1.2.0)

`POST /score/batch` (up to `AML_RISKIQ_MAX_BATCH`, default 1,000 records, 413 above it) runs the same per-record
scoring code as `/score` but does not dispatch alerts, so a bulk back-test can never flood the investigator queue.
Real-time alerting stays on `/score` with an `entity_ref`.
