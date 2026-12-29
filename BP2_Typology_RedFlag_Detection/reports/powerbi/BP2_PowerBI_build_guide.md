# BP2 - Power BI build guide

`BP2_Power_BI_Dashboard.pbix` is an **empty placeholder file**: open Power BI Desktop, build the report from the CSV tables in `data/` as below, and save it over the placeholder. No Power BI visual has been built or tested in this repository.

## Tables (star schema)
- `BP2_kpis.csv` - one row per headline indicator (fact table for the KPI cards).
- `BP2_criteria.csv` - Documented gate checks.
- `BP2_per_class.csv` - Per-typology test results.
- `BP2_class_counts.csv` - Labelled patterns by typology.
- `BP2_stage_a.csv` - Stage A candidate ranking.
- `BP2_cv_folds.csv` - Stage B cross-validation by fold.
- `BP2_shap.csv` - Top 10 drivers (mean absolute SHAP).
- `BP2_financial.csv` - Financial scenario lines (ASSUMPTION).

## Pages
1. Overview - KPI cards from the kpis table, verdict text, the criteria table.
2. Detail - one visual per table above; slicer on `variant` where the column exists.

## Same truth
Same truth: feed SHA-256 9f755d46b16f9a12 - identical in Word, Excel, PowerPoint, PDF, HTML and Power BI.
Full hash: `9f755d46b16f9a12a2a972e3d58c7377e78efa9a1da98b0d9ebfaa3988dd4885`.

## SMART recommendations page
Load `BP2_smart_recommendations.csv`. Table visual: id, priority, title, deadline, owner; slicers on priority and owner; a card per recommendation showing specific, measurable, achievable, relevant and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > BP2 | IBM AML synthetic data | saved results only | dollar figures are ASSUMPTION scenarios | Same truth 9f755d46b16f9a12
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > Every figure in this report was read from the unit's saved validation results on IBM's fully synthetic AML transaction data. Statistical results are dataset-specific benchmarks; dollar figures are labelled ASSUMPTION scenarios.
3. **Data page** - load `BP2_data_source.csv` (table visual: item, detail) and `BP2_sector_coverage.csv` (table + bar chart of the coverage rows).
