# BP4 - Structuring & Smurfing Detection

**Question.** Which transactions look like structuring below reporting thresholds?

**Status: PASS - 10 of 10 documented gate checks met.** XGBoost reaches a test PR-AUC of 0.1253 (244x the random baseline) with precision 8.6% and recall 30.5%; verdict PASS. The ASSUMPTION scenarios are $4.23M of investigator capacity and a $65.00M exposure scenario - illustrative, on synthetic data.

## Headline indicators

| Indicator | Value | Note |
|---|---|---|
| Test PR-AUC | **0.1253** | XGBoost; 244x the random baseline |
| Precision | **8.6%** | at the saved threshold 0.9793 |
| Recall | **30.5%** | share of positive-labelled test rows flagged |
| Two-gate verdict | **PASS** | Gate 1 structural + Gate 2 statistical |
| Documented gate checks met | **10 of 10** | LI-Medium; documented thresholds, not pre-frozen criteria |
| FP-reduction savings (ASSUMPTION) | **$4.23M** | $4,232,784; 65,120 investigator hours |
| Exposure scenario (ASSUMPTION) | **$65.00M** | $65,000,000; +1,300 additional positive examples |
| Investigator hours (ASSUMPTION) | **65,120** | 260,479 fewer false-positive alerts |

## Live reports

[Interactive HTML](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP4/BP4_Executive_Report.html) · [PDF](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP4/BP4_Executive_Report.pdf) · [Word](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP4/BP4_Executive_Report.docx) · [Excel](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP4/BP4_Executive_Report.xlsx) · [PowerPoint](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP4/BP4_Executive_Report.pptx) · [Power BI pack (placeholder .pbix)](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP4/BP4_Power_BI_Dashboard.pbix)

## Folder layout (mapping to the original paths, which keep working)

| Folder | Contents |
|---|---|
| `config/` | `bp4_policy.json` - the documented gate thresholds |
| `artifacts/` | `BP4_report_feed.json` (the feed every format is rendered from) and `BP4_criteria.csv`; the saved results themselves stay in [`reports/bp4_structuring_smurfing_detection/`](../reports/bp4_structuring_smurfing_detection/) |
| `docs/` | `BP4_unit_card.md`; the full card is [`reports/bp4_structuring_smurfing_detection/MODEL_CARD.md`](../reports/bp4_structuring_smurfing_detection/MODEL_CARD.md) |
| `models/` | pointer to [`models/bp4_structuring_smurfing_detection/`](../models/bp4_structuring_smurfing_detection/) |
| `notebooks/` | pointer to [`notebooks/bp4_structuring_smurfing_detection/`](../notebooks/bp4_structuring_smurfing_detection/) |
| `reports/` | `word/ excel/ powerpoint/ pdf/ html/ powerbi/ charts/` - this unit's report pack |

Feed SHA-256: `b3940e24ddc13fc1e9bbda08800ed07e24859d395e877dd3fc3b6037605060d8`
