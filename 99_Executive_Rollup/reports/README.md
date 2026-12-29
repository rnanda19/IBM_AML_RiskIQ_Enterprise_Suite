# Executive roll-up - reports

**[Open the live interactive report](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/Executive_Rollup_Report.html)**  
GitHub shows HTML files as source code, so open the live report from the link above.

| Format | File in this repository | On the live site |
|---|---|---|
| Interactive HTML | [html/Executive_Rollup_Report.html](html/Executive_Rollup_Report.html) | [open](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/Executive_Rollup_Report.html) |
| PDF | [pdf/Executive_Rollup_Report.pdf](pdf/Executive_Rollup_Report.pdf) | [open](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/Executive_Rollup_Report.pdf) |
| Word | [word/Executive_Rollup_Report.docx](word/Executive_Rollup_Report.docx) | [download](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/Executive_Rollup_Report.docx) |
| Excel | [excel/Executive_Rollup_Report.xlsx](excel/Executive_Rollup_Report.xlsx) | [download](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/Executive_Rollup_Report.xlsx) |
| PowerPoint | [powerpoint/Executive_Rollup_Report.pptx](powerpoint/Executive_Rollup_Report.pptx) | [download](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/Executive_Rollup_Report.pptx) |
| Power BI pack (placeholder .pbix) | [powerbi/ROLLUP_Power_BI_Dashboard.pbix](powerbi/ROLLUP_Power_BI_Dashboard.pbix) | [download](https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite/reports/ROLLUP/ROLLUP_Power_BI_Dashboard.pbix) |

All formats come from one report feed and show the same numbers; each carries the feed's SHA-256 ("Same truth" line). Charts are in `charts/`; the Power BI `.pbix` is an empty placeholder - build it in Power BI Desktop from `powerbi/data/` with the guide in `powerbi/`.

Regenerate: `python scripts/build_report_pack.py`.
