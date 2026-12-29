# BP1 - Transaction Monitoring & Suspicious Activity Detection

**Question.** Which transactions should an investigator review first?

**Status: PASS - 9 of 9 documented gate checks met.** XGBoost reaches a test PR-AUC of 0.1242 (242x the random baseline) with precision 14.2% and recall 17.9%; verdict PASS. The ASSUMPTION scenarios are $4.79M of investigator capacity and a $15.95M exposure scenario - illustrative, on synthetic data.

## Headline indicators

| Indicator | Value | Note |
|---|---|---|
| Test PR-AUC | **0.1242** | XGBoost; 242x the random baseline |
| Precision | **14.2%** | at the saved threshold 0.9798 |
| Recall | **17.9%** | share of positive-labelled test rows flagged |
| Two-gate verdict | **PASS** | Gate 1 structural + Gate 2 statistical |
| Documented gate checks met | **9 of 9** | LI-Medium; documented thresholds, not pre-frozen criteria |
| FP-reduction savings (ASSUMPTION) | **$4.79M** | $4,792,239; 73,727 investigator hours |
| Exposure scenario (ASSUMPTION) | **$15.95M** | $15,950,000; +319 additional positive examples |
| Investigator hours (ASSUMPTION) | **73,727** | 294,907 fewer false-positive alerts |

## Live reports

[Interactive HTML](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP1/BP1_Executive_Report.html) · [PDF](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP1/BP1_Executive_Report.pdf) · [Word](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP1/BP1_Executive_Report.docx) · [Excel](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP1/BP1_Executive_Report.xlsx) · [PowerPoint](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP1/BP1_Executive_Report.pptx) · [Power BI pack (placeholder .pbix)](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP1/BP1_Power_BI_Dashboard.pbix)

## Folder layout (mapping to the original paths, which keep working)

| Folder | Contents |
|---|---|
| `config/` | `bp1_policy.json` - the documented gate thresholds |
| `artifacts/` | `BP1_report_feed.json` (the feed every format is rendered from) and `BP1_criteria.csv`; the saved results themselves stay in [`reports/bp1_transaction_monitoring_detection/`](../reports/bp1_transaction_monitoring_detection/) |
| `docs/` | `BP1_unit_card.md`; the full card is [`reports/bp1_transaction_monitoring_detection/MODEL_CARD.md`](../reports/bp1_transaction_monitoring_detection/MODEL_CARD.md) |
| `models/` | pointer to [`models/bp1_transaction_monitoring_detection/`](../models/bp1_transaction_monitoring_detection/) |
| `notebooks/` | pointer to [`notebooks/bp1_transaction_monitoring_detection/`](../notebooks/bp1_transaction_monitoring_detection/) |
| `reports/` | `word/ excel/ powerpoint/ pdf/ html/ powerbi/ charts/` - this unit's report pack |

Feed SHA-256: `fe4c3f5c20e04008b21ddd901fce2653c333bf979e14b7387c34e6e1f7d458cf`
