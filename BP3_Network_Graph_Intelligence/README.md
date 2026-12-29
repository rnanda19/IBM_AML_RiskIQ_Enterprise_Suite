# BP3 - Transaction Network & Graph Intelligence

**Question.** Does an account's place in the payment network raise its risk?

**Status: PASS - 8 of 8 documented gate checks met.** Accounts two hops from a train-flagged account are 3.19x as likely to touch laundering as the 1.157% base rate (bootstrap 95% CI 3.157x to 3.219x) on a graph of 2,032,095 accounts and 4,363,197 edges; verdict PASS. No dollar figure is claimed.

## Headline indicators

| Indicator | Value | Note |
|---|---|---|
| Network-lift ratio | **3.19x** | 2-hop proximity to a TRAIN-flagged account |
| Bootstrap 95% CI | **3.157x to 3.219x** | 2,000 resamples, 0 invalid |
| Base rate | **1.157%** | accounts touching a laundering transaction |
| Two-gate verdict | **PASS** | Gate 1 structural + Gate 2 bootstrap |
| Documented gate checks met | **8 of 8** | LI-Medium; documented thresholds, not pre-frozen criteria |
| Accounts (graph nodes) | **2,032,095** | LI-Medium payment graph |
| Distinct edges | **4,363,197** | 31,251,483 transaction edges |
| Dollar figure | **None claimed** | no sourced per-account investigation cost (RULE_CARD.md) |

## Live reports

[Interactive HTML](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP3/BP3_Executive_Report.html) · [PDF](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP3/BP3_Executive_Report.pdf) · [Word](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP3/BP3_Executive_Report.docx) · [Excel](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP3/BP3_Executive_Report.xlsx) · [PowerPoint](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP3/BP3_Executive_Report.pptx) · [Power BI pack (placeholder .pbix)](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/BP3/BP3_Power_BI_Dashboard.pbix)

## Folder layout (mapping to the original paths, which keep working)

| Folder | Contents |
|---|---|
| `config/` | `bp3_policy.json` - the documented gate thresholds |
| `artifacts/` | `BP3_report_feed.json` (the feed every format is rendered from) and `BP3_criteria.csv`; the saved results themselves stay in [`reports/bp3_network_graph_intelligence/`](../reports/bp3_network_graph_intelligence/) |
| `docs/` | `BP3_unit_card.md`; the full card is [`reports/bp3_network_graph_intelligence/RULE_CARD.md`](../reports/bp3_network_graph_intelligence/RULE_CARD.md) |
| `models/` | pointer to [`models/bp3_network_graph_intelligence/`](../models/bp3_network_graph_intelligence/) |
| `notebooks/` | pointer to [`notebooks/bp3_network_graph_intelligence/`](../notebooks/bp3_network_graph_intelligence/) |
| `reports/` | `word/ excel/ powerpoint/ pdf/ html/ powerbi/ charts/` - this unit's report pack |

Feed SHA-256: `831ac269ce58fbfb5250aeaee0056e5faf7ea1850cafc507e65521a45722fb47`
