# BP5 - Power BI build guide

`BP5_Power_BI_Dashboard.pbix` is an **empty placeholder file**: open Power BI Desktop, build the report from the CSV tables in `data/` as below, and save it over the placeholder. No Power BI visual has been built or tested in this repository.

## Tables (star schema)
- `BP5_kpis.csv` - one row per headline indicator (fact table for the KPI cards).
- `BP5_criteria.csv` - Documented gate checks.
- `BP5_variants.csv` - Test results by dataset variant.
- `BP5_stage_a.csv` - Stage A candidate ranking.
- `BP5_cv_folds.csv` - Stage B cross-validation by fold.
- `BP5_shap.csv` - Top 10 drivers (mean absolute SHAP).
- `BP5_financial.csv` - Financial scenario lines (ASSUMPTION).
- `BP5_financial_counts.csv` - Operational counts behind the scenarios.
- `BP5_routing.csv` - Alert routing tiers (test set).

## Pages
1. Overview - KPI cards from the kpis table, verdict text, the criteria table.
2. Detail - one visual per table above; slicer on `variant` where the column exists.

## Same truth
Same truth: feed SHA-256 a3c5aacbb9247b2b - identical in Word, Excel, PowerPoint, PDF, HTML and Power BI.
Full hash: `a3c5aacbb9247b2b8717f382e8bb1bbc7535d4a6775dc3473dd3e7d9ef5a8dc9`.

## SMART recommendations page
Load `BP5_smart_recommendations.csv`. Table visual: id, priority, title, deadline, owner; slicers on priority and owner; a card per recommendation showing specific, measurable, achievable, relevant and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > BP5 | IBM AML synthetic data | saved results only | dollar figures are ASSUMPTION scenarios | Same truth a3c5aacbb9247b2b
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > Every figure in this report was read from the unit's saved validation results on IBM's fully synthetic AML transaction data. Statistical results are dataset-specific benchmarks; dollar figures are labelled ASSUMPTION scenarios.
3. **Data page** - load `BP5_data_source.csv` (table visual: item, detail) and `BP5_sector_coverage.csv` (table + bar chart of the coverage rows).
