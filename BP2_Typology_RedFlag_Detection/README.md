# BP2 - Typology & Red-Flag Pattern Detection

**Question.** Which laundering typology does a flagged pattern follow?

**Status: PASS - 9 of 9 documented gate checks met.** RandomForest classifies 5 laundering typologies with a test macro-F1 of 0.4440, against 0.0812 for the single-typology baseline; verdict PASS. ASSUMPTION lines: $1.3K auto-typing and $1.10M typology confirmation, kept separate.

## Headline indicators

| Indicator | Value | Note |
|---|---|---|
| Test macro-F1 | **0.4440** | RandomForest over 5 typologies |
| Single-typology baseline macro-F1 | **0.0812** | always 'FAN-OUT' |
| CV mean macro-F1 | **0.4637** | 95% interval 0.4297 to 0.4977 |
| Two-gate verdict | **PASS** | Gate 1 structural + Gate 2 statistical |
| Documented gate checks met | **9 of 9** | LI-Medium; documented thresholds, not pre-frozen criteria |
| Auto-typing savings (ASSUMPTION) | **$1.3K** | $1,313; +101 cases auto-typed |
| Typology confirmation value (ASSUMPTION) | **$1.10M** | $1,104,000; 138 cases the old rule missed |
| Test patterns | **480** | held-out labelled patterns |

## Live reports

[Interactive HTML](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP2/BP2_Executive_Report.html) · [PDF](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP2/BP2_Executive_Report.pdf) · [Word](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP2/BP2_Executive_Report.docx) · [Excel](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP2/BP2_Executive_Report.xlsx) · [PowerPoint](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP2/BP2_Executive_Report.pptx) · [Power BI pack (placeholder .pbix)](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP2/BP2_Power_BI_Dashboard.pbix)

## Folder layout (mapping to the original paths, which keep working)

| Folder | Contents |
|---|---|
| `config/` | `bp2_policy.json` - the documented gate thresholds |
| `artifacts/` | `BP2_report_feed.json` (the feed every format is rendered from) and `BP2_criteria.csv`; the saved results themselves stay in [`reports/bp2_typology_redflag_detection/`](../reports/bp2_typology_redflag_detection/) |
| `docs/` | `BP2_unit_card.md`; the full card is [`reports/bp2_typology_redflag_detection/MODEL_CARD.md`](../reports/bp2_typology_redflag_detection/MODEL_CARD.md) |
| `models/` | pointer to [`models/bp2_typology_redflag_detection/`](../models/bp2_typology_redflag_detection/) |
| `notebooks/` | pointer to [`notebooks/bp2_typology_redflag_detection/`](../notebooks/bp2_typology_redflag_detection/) |
| `reports/` | `word/ excel/ powerpoint/ pdf/ html/ powerbi/ charts/` - this unit's report pack |

Feed SHA-256: `9f755d46b16f9a12a2a972e3d58c7377e78efa9a1da98b0d9ebfaa3988dd4885`
