# 99 - Executive roll-up

**6 of 6 units PASS - 58 of 58 documented gate checks met.** Read only from the per-unit roll-up feeds in `artifacts/`, each written from that unit's saved results by `scripts/build_report_pack.py`, so every figure equals the unit's own report.

| Unit | Headline | Verdict | Gate checks | Feed |
|---|---|---|---|---|
| BP1 Transaction Monitoring & Suspicious Activity Detection | Test PR-AUC **0.1242** | PASS | 9 of 9 | `fe4c3f5c20e04008` |
| BP2 Typology & Red-Flag Pattern Detection | Test macro-F1 **0.4440** | PASS | 9 of 9 | `9f755d46b16f9a12` |
| BP3 Transaction Network & Graph Intelligence | Network-lift ratio **3.19x** | PASS | 8 of 8 | `831ac269ce58fbfb` |
| BP4 Structuring & Smurfing Detection | Test PR-AUC **0.1253** | PASS | 10 of 10 | `b3940e24ddc13fc1` |
| BP5 Correspondent Banking & Cross-Border Wire Risk | Test PR-AUC **0.1399** | PASS | 10 of 10 | `a3c5aacbb9247b2b` |
| BP6 Enterprise Compliance Monitoring (platform roll-up) | Reconciliation verdict **PASS** | PASS | 12 of 12 | `03725d82dea527e0` |

Live reports: [Interactive HTML](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/Executive_Rollup_Report.html) · [PDF](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/Executive_Rollup_Report.pdf) · [Word](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/Executive_Rollup_Report.docx) · [Excel](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/Executive_Rollup_Report.xlsx) · [PowerPoint](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/Executive_Rollup_Report.pptx) · [Power BI pack (placeholder .pbix)](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/ROLLUP_Power_BI_Dashboard.pbix)

Folders: `artifacts/` (BP1-BP6 `_rollup.json` + `99_Executive_Rollup_summary.json`), `notebooks/` (the roll-up script), `reports/` (all formats).
