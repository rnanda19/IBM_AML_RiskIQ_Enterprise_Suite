# 0008 - One report feed per unit drives every report format
Status: accepted (2026-12-30) - adopted from Corporate Credit RiskIQ ADR 0002

Executives read Word or PDF, analysts Excel, committees PowerPoint, dashboards need tables - and hand-copied figures
drift apart. Each unit (BP1-BP6) and the executive roll-up therefore has one feed, built by
`src/aml_riskiq/reporting/unit_feeds.py` from that unit's saved results only. `exec_report.py` (vendored from
Corporate Credit RiskIQ) renders Word, Excel, PowerPoint, PDF, offline interactive HTML (ECharts, filters, light/dark)
and a Power BI pack (placeholder `.pbix` + CSV tables + build guide) from it, and stamps every format with the
feed's SHA-256 ("same truth"). The roll-up reads only the per-unit `_rollup.json` feeds, so its figures equal the
units'. Gate checks are labelled "documented thresholds": the notebooks wrote them before scoring the test split, but
the suite never kept a separately frozen policy file.

Consequences: changing a number means re-running the notebook that saved it and `scripts/build_report_pack.py`,
never editing a report. CI fails when a pack is stale or unstamped (`--check`) and when any format disagrees with
the saved results (`check_report_consistency.py`).
