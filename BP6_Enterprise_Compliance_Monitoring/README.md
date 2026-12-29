# BP6 - Enterprise Compliance Monitoring (platform roll-up)

**Question.** Do BP1-BP5's results reconcile into one compliance view?

**Status: PASS - 12 of 12 documented gate checks met.** BP1-BP5 reconcile exactly: 5 of 5 unit verdicts PASS. ASSUMPTION scenarios, never blended: false-positive reduction $13.88M (213,496 investigator hours), exposure scenario $97.95M (1,959 additional positive examples), BP2 lines $1.3K and $1.10M.

## Headline indicators

| Indicator | Value | Note |
|---|---|---|
| FP-reduction savings total (ASSUMPTION) | **$13.88M** | $13,877,192; BP1+BP4+BP5 |
| Investigator hours total | **213,496** | 853,981 fewer false-positive alerts total |
| Exposure scenario total (ASSUMPTION) | **$97.95M** | $97,950,000; never added to the line above |
| Additional positive examples total | **1,959** | BP1+BP4+BP5 |
| Reconciliation verdict | **PASS** | 5 of 5 unit verdicts PASS |
| Documented gate checks met | **12 of 12** | Platform; documented thresholds, not pre-frozen criteria |
| BP2 auto-typing (ASSUMPTION) | **$1.3K** | $1,313; own line |
| BP2 typology confirmation (ASSUMPTION) | **$1.10M** | $1,104,000; own line |

## Live reports

[Interactive HTML](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP6/BP6_Executive_Report.html) · [PDF](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP6/BP6_Executive_Report.pdf) · [Word](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP6/BP6_Executive_Report.docx) · [Excel](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP6/BP6_Executive_Report.xlsx) · [PowerPoint](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP6/BP6_Executive_Report.pptx) · [Power BI pack (placeholder .pbix)](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP6/BP6_Power_BI_Dashboard.pbix)

## Folder layout (mapping to the original paths, which keep working)

| Folder | Contents |
|---|---|
| `config/` | `bp6_policy.json` - the documented gate thresholds |
| `artifacts/` | `BP6_report_feed.json` (the feed every format is rendered from) and `BP6_criteria.csv`; the saved results themselves stay in [`reports/bp6_enterprise_compliance_monitoring/`](../reports/bp6_enterprise_compliance_monitoring/) |
| `docs/` | `BP6_unit_card.md`; the full card is [`reports/bp6_enterprise_compliance_monitoring/PLATFORM_CARD.md`](../reports/bp6_enterprise_compliance_monitoring/PLATFORM_CARD.md) |
| `models/` | pointer to [`models/bp6_enterprise_compliance_monitoring/`](../models/bp6_enterprise_compliance_monitoring/) |
| `notebooks/` | pointer to [`notebooks/bp6_enterprise_compliance_monitoring/`](../notebooks/bp6_enterprise_compliance_monitoring/) |
| `reports/` | `word/ excel/ powerpoint/ pdf/ html/ powerbi/ charts/` - this unit's report pack |

Feed SHA-256: `03725d82dea527e07d77b2105d29fe28d59b223a2a94e2217d61a15aa5488e19`
