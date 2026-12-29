# BP5 - Correspondent Banking & Cross-Border Wire Risk

**Question.** Which cross-border and correspondent payments carry laundering risk?

**Status: PASS - 10 of 10 documented gate checks met.** XGBoost reaches a test PR-AUC of 0.1399 (273x the random baseline) with precision 17.6% and recall 18.3%; verdict PASS. The ASSUMPTION scenarios are $4.85M of investigator capacity and a $17.00M exposure scenario - illustrative, on synthetic data.

## Headline indicators

| Indicator | Value | Note |
|---|---|---|
| Test PR-AUC | **0.1399** | XGBoost; 273x the random baseline |
| Precision | **17.6%** | at the saved threshold 0.9814 |
| Recall | **18.3%** | share of positive-labelled test rows flagged |
| Two-gate verdict | **PASS** | Gate 1 structural + Gate 2 statistical |
| Documented gate checks met | **10 of 10** | LI-Medium; documented thresholds, not pre-frozen criteria |
| FP-reduction savings (ASSUMPTION) | **$4.85M** | $4,852,169; 74,649 investigator hours |
| Exposure scenario (ASSUMPTION) | **$17.00M** | $17,000,000; +340 additional positive examples |
| Investigator hours (ASSUMPTION) | **74,649** | 298,595 fewer false-positive alerts |

## Live reports

[Interactive HTML](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP5/BP5_Executive_Report.html) · [PDF](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP5/BP5_Executive_Report.pdf) · [Word](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP5/BP5_Executive_Report.docx) · [Excel](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP5/BP5_Executive_Report.xlsx) · [PowerPoint](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP5/BP5_Executive_Report.pptx) · [Power BI pack (placeholder .pbix)](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP5/BP5_Power_BI_Dashboard.pbix)

## Folder layout (mapping to the original paths, which keep working)

| Folder | Contents |
|---|---|
| `config/` | `bp5_policy.json` - the documented gate thresholds |
| `artifacts/` | `BP5_report_feed.json` (the feed every format is rendered from) and `BP5_criteria.csv`; the saved results themselves stay in [`reports/bp5_correspondent_banking_crossborder_risk/`](../reports/bp5_correspondent_banking_crossborder_risk/) |
| `docs/` | `BP5_unit_card.md`; the full card is [`reports/bp5_correspondent_banking_crossborder_risk/MODEL_CARD.md`](../reports/bp5_correspondent_banking_crossborder_risk/MODEL_CARD.md) |
| `models/` | pointer to [`models/bp5_correspondent_banking_crossborder_risk/`](../models/bp5_correspondent_banking_crossborder_risk/) |
| `notebooks/` | pointer to [`notebooks/bp5_correspondent_banking_crossborder_risk/`](../notebooks/bp5_correspondent_banking_crossborder_risk/) |
| `reports/` | `word/ excel/ powerpoint/ pdf/ html/ powerbi/ charts/` - this unit's report pack |

Feed SHA-256: `a3c5aacbb9247b2b8717f382e8bb1bbc7535d4a6775dc3473dd3e7d9ef5a8dc9`
