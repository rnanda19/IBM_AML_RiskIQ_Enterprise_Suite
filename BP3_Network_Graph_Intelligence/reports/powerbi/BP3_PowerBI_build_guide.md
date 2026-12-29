# BP3 - Power BI build guide

`BP3_Power_BI_Dashboard.pbix` is an **empty placeholder file**: open Power BI Desktop, build the report from the CSV tables in `data/` as below, and save it over the placeholder. No Power BI visual has been built or tested in this repository.

## Tables (star schema)
- `BP3_kpis.csv` - one row per headline indicator (fact table for the KPI cards).
- `BP3_criteria.csv` - Documented gate checks.
- `BP3_signals.csv` - Candidate structural signals (test split).
- `BP3_bootstrap.csv` - Bootstrap of the champion lift.
- `BP3_graph.csv` - Graph scale.

## Pages
1. Overview - KPI cards from the kpis table, verdict text, the criteria table.
2. Detail - one visual per table above; slicer on `variant` where the column exists.

## Same truth
Same truth: feed SHA-256 831ac269ce58fbfb - identical in Word, Excel, PowerPoint, PDF, HTML and Power BI.
Full hash: `831ac269ce58fbfb5250aeaee0056e5faf7ea1850cafc507e65521a45722fb47`.

## SMART recommendations page
Load `BP3_smart_recommendations.csv`. Table visual: id, priority, title, deadline, owner; slicers on priority and owner; a card per recommendation showing specific, measurable, achievable, relevant and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > BP3 | IBM AML synthetic data | saved results only | dollar figures are ASSUMPTION scenarios | Same truth 831ac269ce58fbfb
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > Every figure in this report was read from the unit's saved validation results on IBM's fully synthetic AML transaction data. Statistical results are dataset-specific benchmarks; dollar figures are labelled ASSUMPTION scenarios.
3. **Data page** - load `BP3_data_source.csv` (table visual: item, detail) and `BP3_sector_coverage.csv` (table + bar chart of the coverage rows).
