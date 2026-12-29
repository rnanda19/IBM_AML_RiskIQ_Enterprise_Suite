# BP4 - Power BI build guide

`BP4_Power_BI_Dashboard.pbix` is an **empty placeholder file**: open Power BI Desktop, build the report from the CSV tables in `data/` as below, and save it over the placeholder. No Power BI visual has been built or tested in this repository.

## Tables (star schema)
- `BP4_kpis.csv` - one row per headline indicator (fact table for the KPI cards).
- `BP4_criteria.csv` - Documented gate checks.
- `BP4_variants.csv` - Test results by dataset variant.
- `BP4_stage_a.csv` - Stage A candidate ranking.
- `BP4_cv_folds.csv` - Stage B cross-validation by fold.
- `BP4_shap.csv` - Top 10 drivers (mean absolute SHAP).
- `BP4_financial.csv` - Financial scenario lines (ASSUMPTION).
- `BP4_financial_counts.csv` - Operational counts behind the scenarios.
- `BP4_routing.csv` - Alert routing tiers (test set).

## Pages
1. Overview - KPI cards from the kpis table, verdict text, the criteria table.
2. Detail - one visual per table above; slicer on `variant` where the column exists.

## Same truth
Same truth: feed SHA-256 b3940e24ddc13fc1 - identical in Word, Excel, PowerPoint, PDF, HTML and Power BI.
Full hash: `b3940e24ddc13fc1e9bbda08800ed07e24859d395e877dd3fc3b6037605060d8`.

## SMART recommendations page
Load `BP4_smart_recommendations.csv`. Table visual: id, priority, title, deadline, owner; slicers on priority and owner; a card per recommendation showing specific, measurable, achievable, relevant and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > BP4 | IBM AML synthetic data | saved results only | dollar figures are ASSUMPTION scenarios | Same truth b3940e24ddc13fc1
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > Every figure in this report was read from the unit's saved validation results on IBM's fully synthetic AML transaction data. Statistical results are dataset-specific benchmarks; dollar figures are labelled ASSUMPTION scenarios.
3. **Data page** - load `BP4_data_source.csv` (table visual: item, detail) and `BP4_sector_coverage.csv` (table + bar chart of the coverage rows).
