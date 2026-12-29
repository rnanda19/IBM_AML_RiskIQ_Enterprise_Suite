# ROLLUP - Power BI build guide

`ROLLUP_Power_BI_Dashboard.pbix` is an **empty placeholder file**: open Power BI Desktop, build the report from the CSV tables in `data/` as below, and save it over the placeholder. No Power BI visual has been built or tested in this repository.

## Tables (star schema)
- `ROLLUP_kpis.csv` - one row per headline indicator (fact table for the KPI cards).
- `ROLLUP_units.csv` - The six business problems.
- `ROLLUP_criteria.csv` - Documented gate checks by unit.
- `ROLLUP_financial.csv` - ASSUMPTION benefit lines by unit.

## Pages
1. Overview - KPI cards from the kpis table, verdict text, the criteria table.
2. Detail - one visual per table above; slicer on `variant` where the column exists.

## Same truth
Same truth: feed SHA-256 b874d508435be362 - identical in Word, Excel, PowerPoint, PDF, HTML and Power BI.
Full hash: `b874d508435be362b9a41a4930a5a5e6b720d30d38c0830ef42ebe8ccb9d9457`.

## Data source - show it on every page
1. **Footer on every page** - add a text box at the bottom of each page with:
   > ROLLUP | IBM AML synthetic data | read from the six unit roll-up feeds | dollar figures are ASSUMPTION scenarios | Same truth b874d508435be362
2. **About the data** - on the Overview page add a text box titled *About the data* with:
   > This roll-up reads only the six <unit>_rollup.json files in 99_Executive_Rollup/artifacts/, each written from that unit's saved results, so every figure equals the unit's own report.
3. **Data page** - load `ROLLUP_data_source.csv` (table visual: item, detail) and `ROLLUP_sector_coverage.csv` (table + bar chart of the coverage rows).
