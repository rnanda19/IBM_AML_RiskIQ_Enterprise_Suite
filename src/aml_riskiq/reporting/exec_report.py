"""Executive report generator shared by every AML business problem (BP1-BP6) and the executive roll-up.

Vendored from the Corporate Credit RiskIQ Enterprise Platform (src/reporting/exec_report.py, ADR 0002 "one report
feed drives every format", same author) and adapted for this suite: Crimson palette (rose #f43f5e -> fuchsia
#e879f9 on a dark rose-navy), generic wording, and a "same truth" stamp - the SHA-256 of the feed's content - written
into every format (Word, Excel, PowerPoint, PDF, HTML, Power BI pack) so anyone can prove the files agree.

One *feed* (a dict of results assembled from a unit's saved results) produces every format:
  Word (.docx), Excel (.xlsx, Excel Tables with filters + native charts), PowerPoint (.pptx), PDF (.pdf),
  an offline interactive HTML report (ECharts embedded, filters, light/dark theme) and a Power BI package
  (empty .pbix placeholder + star-schema CSV tables + build guide).

Feed keys (all required unless noted):
  code, title, subtitle, verdict, verdict_tone (good|warning|critical), meta (list[str]), headline (str),
  kpis (list[{label, value, note, tone?}]), sections (list[{title, bullets, charts (paths), tables (keys)}]),
  tables ({key: {title, df}}), assumptions (list[str]), footer (list[str]),
  html (dict for the interactive template - optional; without it no HTML is written).
  data_source (optional, recommended): {footer (one line, printed on every page/slide/sheet),
      about_title, about (paragraph), facts (list[{label, value}]), table (DataFrame item/detail),
      coverage (DataFrame), coverage_title, coverage_note} -> three layers: footer line everywhere,
      "About the data" box up front, appendix table at the back.
  recommendations (optional): SMART list - see _recs().
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

# Crimson identity: NAVY is the dark heading/fill colour, BLUE the primary accent (rose), ORANGE the secondary
# accent (fuchsia). The names are kept from the upstream module so its layout code reads unchanged.
NAVY, BLUE, ORANGE, AQUA, GREY = "#4c0519", "#e11d48", "#c026d3", "#0d9488", "#9aa1ab"
GOOD, WARN, CRIT = "#0aac23", "#fbb315", "#dc3c3d"
ASSETS = Path(__file__).resolve().parent / "assets"
TEMPLATES = Path(__file__).resolve().parent / "templates"


def _cell(v: Any) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return ""
    if isinstance(v, (bool, np.bool_)):
        return "Pass" if v else "Fail"
    if isinstance(v, (float, np.floating)):
        x = float(v)
        return f"{x:,.4f}" if abs(x) < 10 else f"{x:,.1f}"
    return str(v)


# Columns that hold yes/no facts (which candidate is champion, whether a floor binds or a segment can be
# assessed).
# They are shown as Yes/No; only real tests keep the green/red Pass/Fail cells.
YESNO_COLS = {
    "champion",
    "is_champion",
    "assessable",
    "selected",
    "binds",
    "floor_binds",
    "airb_floor_binds",
    "rwa_floor_binds",
    "breaches_trigger",
    "severe_breach",
    "sba_breach",
}
WORD_ROWS, SLIDE_ROWS, PAGE_ROWS, MAX_PARTS = 60, 14, 18, 4


def _yesno(v: Any) -> str:
    if isinstance(v, (bool, np.bool_)):
        return "Yes" if v else "No"
    if str(v) in ("True", "False"):
        return "Yes" if str(v) == "True" else "No"
    return _cell(v)


def _sheet_name(name: str) -> str:
    """Excel sheet name: the characters Excel forbids ([ ] : * ? / \\) become '-', at most 31 characters."""
    import re

    return re.sub(r"[\[\]:*?/\\]", "-", str(name))[:31]


def _col_decimals(x: pd.Series) -> int | None:
    """One number of decimals per column, so a column never mixes 2.7500 with 86.7: enough for the largest
    value's
    scale and for the smallest non-zero value to keep 2 significant digits (capped at 4). Whole numbers get
    none.
    """
    v = pd.to_numeric(x, errors="coerce").dropna().astype(float)
    v = v[np.isfinite(v)]
    if not len(v):
        return None
    if np.all(np.abs(v - np.round(v)) < 1e-9):
        return 0
    mx = float(np.abs(v).max())
    base = 1 if mx >= 100 else 2 if mx >= 10 else 3 if mx >= 1 else 4
    nz = np.abs(v[v != 0])
    need = min(4, int(np.ceil(-np.log10(float(nz.min())))) + 1) if len(nz) else 0
    return max(base, need)


def _df_text(df: pd.DataFrame, max_rows: int = 40) -> pd.DataFrame:
    dec = df.attrs.get(
        "_decimals", {}
    )  # set by _parts: decimals of the whole column, same on every continuation part
    d = df.head(max_rows).astype(object)
    d = d.where(df.head(max_rows).notna(), "")
    for c in d.columns:
        if str(c).strip().lower() in YESNO_COLS:
            d[c] = d[c].map(_yesno)
        elif pd.api.types.is_float_dtype(df[c]):
            k = dec[c] if c in dec else _col_decimals(df[c])
            d[c] = d[c].map(
                lambda v, k=k: (
                    ""
                    if v == "" or v is None or (isinstance(v, float) and np.isnan(v))
                    else (f"{float(v):,.{k}f}" if k is not None and np.isfinite(float(v)) else _cell(v))
                )
            )
        else:
            d[c] = d[c].map(_cell)
    return d


def _parts(df: pd.DataFrame, size: int):
    """Split a long table into continuation parts (at most MAX_PARTS); returns [(part, note)]. The note on the
    last part says how many rows are shown when the table is longer than MAX_PARTS parts."""
    n = len(df)
    if n <= size:
        return [(df, "")]
    k = min(MAX_PARTS, -(-n // size))
    dec = {c: _col_decimals(df[c]) for c in df.columns if pd.api.types.is_float_dtype(df[c])}
    out = []
    for i in range(k):
        part = df.iloc[i * size : (i + 1) * size].copy()
        part.attrs["_decimals"] = dec  # every continuation part uses the decimals of the whole column
        out.append((part, ""))
    if n > k * size:
        out[-1] = (
            out[-1][0],
            f"Showing the first {k * size} of {n:,} rows - the full table is in the Excel workbook.",
        )
    return out


def _ds(feed: dict) -> dict | None:
    """The feed's data-source block, or None (older feeds stay valid)."""
    ds = feed.get("data_source")
    return ds if ds and ds.get("footer") else None


APPENDIX_TITLE = "Appendix A. Data source, definitions and limitations"
REC_TITLE = "SMART recommendations"
SMART = [
    ("specific", "S", "Specific"),
    ("measurable", "M", "Measurable"),
    ("achievable", "A", "Achievable"),
    ("relevant", "R", "Relevant"),
    ("time_bound", "T", "Time-bound"),
]
PRIO = {"High": CRIT, "Medium": WARN, "Low": BLUE}


def _recs(feed: dict) -> list:
    """SMART recommendations: list of {id, priority, title, specific, measurable, achievable, relevant,
    time_bound,
    owner, evidence}. Optional; every writer skips the block when it is empty."""
    return feed.get("recommendations") or []


def recs_frame(feed: dict) -> pd.DataFrame:
    cols = ["id", "priority", "title"] + [k for k, _, _ in SMART] + ["deadline", "owner", "evidence"]
    return pd.DataFrame([{c: r.get(c, "") for c in cols} for r in _recs(feed)], columns=cols)


# ---------------------------------------------------------------------------------------------- Word
def write_word(feed: dict, path: Path) -> Path:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    for s in doc.sections:
        s.left_margin = s.right_margin = Inches(0.8)
        s.top_margin = s.bottom_margin = Inches(0.7)
    st = doc.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(10.5)

    def shade(cell, hex_):
        tcpr = cell._tc.get_or_add_tcPr()
        sh = OxmlElement("w:shd")
        sh.set(qn("w:val"), "clear")
        sh.set(qn("w:color"), "auto")
        sh.set(qn("w:fill"), hex_.lstrip("#"))
        tcpr.append(sh)

    def table(df):
        d = _df_text(df, WORD_ROWS)
        t = doc.add_table(rows=1, cols=len(d.columns))
        t.style = "Table Grid"
        for c, h in zip(t.rows[0].cells, d.columns):
            c.text = str(h)
            shade(c, NAVY)
            for r in c.paragraphs[0].runs:
                r.font.bold, r.font.color.rgb, r.font.size = True, RGBColor(255, 255, 255), Pt(9)
        for rec in d.itertuples(index=False):
            cells = t.add_row().cells
            for c, v in zip(cells, rec):
                c.text = v
                for r in c.paragraphs[0].runs:
                    r.font.size = Pt(9)
                if v in ("Pass", "Fail"):
                    shade(c, "#e3f6e6" if v == "Pass" else "#fde4e4")
        if len(df) > WORD_ROWS:
            note = doc.add_paragraph(
                f"Showing the first {WORD_ROWS} of {len(df):,} rows - the full table is in the Excel "
                f"workbook."
            )
            note.runs[0].italic, note.runs[0].font.size = True, Pt(8.5)
        doc.add_paragraph()

    title = doc.add_heading(feed["title"], 0)
    title.alignment = WD_ALIGN_PARAGRAPH.LEFT
    doc.add_paragraph(feed["subtitle"]).runs[0].italic = True
    p = doc.add_paragraph()
    r = p.add_run(f"Verdict: {feed['verdict']}")
    r.bold = True
    r.font.color.rgb = RGBColor.from_string(
        {"good": "006C10", "warning": "9A6700", "critical": "B42318"}.get(feed["verdict_tone"], "333333")
    )
    doc.add_paragraph(" | ".join(feed["meta"])).runs[0].font.size = Pt(9)
    ds = _ds(feed)
    if ds:  # layer 1: footer line on every page
        for s in doc.sections:
            fp = s.footer.paragraphs[0]
            fr = fp.add_run(ds["footer"])
            fr.font.size, fr.font.color.rgb = Pt(8), RGBColor(0x5F, 0x66, 0x72)
    doc.add_heading("Executive summary", 1)
    doc.add_paragraph(feed["headline"])
    if ds:  # layer 2: "About the data" box
        box = doc.add_table(rows=1, cols=1)
        box.style = "Table Grid"
        cell = box.rows[0].cells[0]
        shade(cell, "#FDF4FF")
        r = cell.paragraphs[0].add_run(ds.get("about_title", "About the data"))
        r.bold, r.font.size, r.font.color.rgb = True, Pt(11), RGBColor(0x4C, 0x05, 0x19)
        cell.add_paragraph(ds["about"]).runs[0].font.size = Pt(9.5)
        if ds.get("facts"):
            fp = cell.add_paragraph()
            for j, f in enumerate(ds["facts"]):
                a = fp.add_run(("   |   " if j else "") + f"{f['label']}: ")
                a.font.size, a.font.color.rgb = Pt(9), RGBColor(0x5F, 0x66, 0x72)
                b = fp.add_run(str(f["value"]))
                b.bold, b.font.size = True, Pt(9)
        cell.add_paragraph(f"Full detail: {APPENDIX_TITLE}.").runs[0].font.size = Pt(8.5)
        doc.add_paragraph()
    doc.add_heading("Key indicators", 2)
    table(
        pd.DataFrame(
            [{"Indicator": k["label"], "Value": k["value"], "Note": k.get("note", "")} for k in feed["kpis"]]
        )
    )
    recs = _recs(feed)
    if recs:
        doc.add_heading(REC_TITLE, 1)
        doc.add_paragraph(
            "Each recommendation is Specific, Measurable, Achievable, Relevant and Time-bound. "
            "Targets come from the "
            "results in this report; dates are proposed and start from model approval."
        ).runs[0].font.size = Pt(9.5)
        table(
            pd.DataFrame(
                [
                    {
                        "ID": r["id"],
                        "Priority": r["priority"],
                        "Recommendation": r["title"],
                        "Owner": r.get("owner", ""),
                        "Deadline": r.get("deadline", r["time_bound"]),
                    }
                    for r in recs
                ]
            )
        )
        for r in recs:
            h = doc.add_heading(f"{r['id']}  {r['title']}", 2)
            pr = h.add_run(f"   [{r['priority']} priority]")
            pr.font.size, pr.font.color.rgb = Pt(10), RGBColor.from_string(
                PRIO.get(r["priority"], GREY).lstrip("#")
            )
            t = doc.add_table(rows=0, cols=2)
            t.style = "Table Grid"
            for key, letter, name in SMART + [("owner", "", "Owner"), ("evidence", "", "Evidence")]:
                if not r.get(key):
                    continue
                c0, c1 = t.add_row().cells
                c0.width, c1.width = Inches(1.4), Inches(5.5)
                c0.text = f"{letter}  {name}" if letter else name
                shade(c0, "#FFF1F2" if letter else "#F8F9FB")
                c0.paragraphs[0].runs[0].font.bold = True
                c0.paragraphs[0].runs[0].font.size = Pt(9.5)
                c1.text = str(r[key])
                c1.paragraphs[0].runs[0].font.size = Pt(9.5)
            t.autofit = False
            t.columns[0].width, t.columns[1].width = Inches(1.4), Inches(5.5)
            doc.add_paragraph()
    for i, sec in enumerate(feed["sections"], 1):
        doc.add_heading(f"{i}. {sec['title']}", 1)
        for b in sec.get("bullets", []):
            doc.add_paragraph(b, style="List Bullet")
        for c in sec.get("charts", []):
            if Path(c).exists():
                doc.add_picture(str(c), width=Inches(6.2))
        for k in sec.get("tables", []):
            if k in feed["tables"]:
                doc.add_paragraph(feed["tables"][k]["title"]).runs[0].bold = True
                table(feed["tables"][k]["df"])
    doc.add_heading("Assumptions and wording", 1)
    for a in feed["assumptions"]:
        doc.add_paragraph(a, style="List Bullet")
    if ds:  # layer 3: appendix
        doc.add_page_break()
        doc.add_heading(APPENDIX_TITLE, 1)
        table(ds["table"])
        if ds.get("coverage") is not None and len(ds["coverage"]):
            doc.add_paragraph(ds.get("coverage_title", "Coverage")).runs[0].bold = True
            if ds.get("coverage_note"):
                doc.add_paragraph(ds["coverage_note"]).runs[0].font.size = Pt(9)
            table(ds["coverage"])
    for f in feed["footer"]:
        doc.add_paragraph(f).runs[0].font.size = Pt(8.5)
    doc.save(str(path))
    return path


# ---------------------------------------------------------------------------------------------- Excel
def write_excel(feed: dict, path: Path, rows: pd.DataFrame | None = None, charts: dict | None = None) -> Path:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo

    wb = Workbook()
    ws = wb.active
    ws.title = "Executive dashboard"
    ws["A1"] = feed["title"]
    ws["A1"].font = Font(size=18, bold=True, color="4C0519")
    ws["A2"] = feed["subtitle"]
    ws["A3"] = f"Verdict: {feed['verdict']}"
    ws["A3"].font = Font(
        bold=True,
        color={"good": "006C10", "warning": "9A6700", "critical": "B42318"}.get(
            feed["verdict_tone"], "333333"
        ),
    )
    ws["A4"] = " | ".join(feed["meta"])
    ws["A4"].font = Font(size=9, color="5F6672")
    ws["A6"] = feed["headline"]
    ws["A6"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.merge_cells("A6:H9")
    r0 = 11
    for i, k in enumerate(feed["kpis"]):
        col = 1 + 2 * (i % 4)
        row = r0 + 4 * (i // 4)
        for rr in range(row, row + 3):
            for cc in (col, col + 1):
                ws.cell(rr, cc).fill = PatternFill("solid", fgColor="FFF1F2")
        ws.cell(row, col, k["label"]).font = Font(size=9, color="5F6672")
        ws.cell(row + 1, col, k["value"]).font = Font(size=16, bold=True, color="4C0519")
        ws.cell(row + 2, col, k.get("note", "")).font = Font(size=8, color="5F6672")
    for c in range(1, 9):
        ws.column_dimensions[get_column_letter(c)].width = 24
    ds = _ds(feed)
    if ds:  # layer 2 on the dashboard + layer 1 as the dashboard's last line
        rr = r0 + 4 * ((len(feed["kpis"]) + 3) // 4) + 1
        ws.cell(rr, 1, ds.get("about_title", "About the data")).font = Font(
            size=12, bold=True, color="4C0519"
        )
        ws.cell(rr + 1, 1, ds["about"]).alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=rr + 1, start_column=1, end_row=rr + 5, end_column=8)
        for r_ in range(rr, rr + 6):
            for c_ in range(1, 9):
                ws.cell(r_, c_).fill = PatternFill("solid", fgColor="FDF4FF")
        for j, f in enumerate(ds.get("facts", [])[:8]):
            ws.cell(rr + 7 + 2 * (j // 4), 1 + 2 * (j % 4), f["label"]).font = Font(size=9, color="5F6672")
            ws.cell(rr + 8 + 2 * (j // 4), 1 + 2 * (j % 4), str(f["value"])).font = Font(
                size=11, bold=True, color="4C0519"
            )
        fr_ = rr + 8 + 2 * ((len(ds.get("facts", [])[:8]) + 3) // 4)
        ws.cell(fr_, 1, f"Full detail: sheet 'Data source'. {ds['footer']}").font = Font(
            size=9, italic=True, color="5F6672"
        )
    head_fill, head_font = PatternFill("solid", fgColor="4C0519"), Font(bold=True, color="FFFFFF")

    def sheet(name, df, number_formats=None):
        w = wb.create_sheet(_sheet_name(name))
        d = df.copy()
        for c in d.columns:
            if d[c].dtype == object:
                d[c] = d[c].map(
                    lambda v: (
                        ""
                        if v is None or (isinstance(v, float) and np.isnan(v))
                        else (str(v) if not isinstance(v, (int, float, np.number)) else v)
                    )
                )
        w.append([str(c) for c in d.columns])
        for rec in d.itertuples(index=False):
            w.append(
                [
                    (
                        v.item()
                        if isinstance(v, np.generic)
                        else (None if isinstance(v, float) and np.isnan(v) else v)
                    )
                    for v in rec
                ]
            )
        for c in w[1]:
            c.fill, c.font = head_fill, head_font
        w.freeze_panes = "A2"
        for j, c in enumerate(d.columns, 1):
            lens = d[c].map(lambda v: len(str(v)) if v is not None else 0)
            q90 = int(np.nanquantile(lens.to_numpy(dtype=float), 0.9)) if len(d) else 0
            w.column_dimensions[get_column_letter(j)].width = min(48, max(10, len(str(c)) + 2, q90 + 2))
            for fmt_key, fmt in (number_formats or {}).items():
                if c == fmt_key:
                    for cell in w.iter_rows(min_row=2, min_col=j, max_col=j):
                        cell[0].number_format = fmt
        if len(d):
            ref = f"A1:{get_column_letter(len(d.columns))}{len(d) + 1}"
            tname = "T_" + "".join(ch for ch in name if ch.isalnum())[:24]
            t = Table(displayName=tname, ref=ref)  # Excel Table: filter + sort buttons on every column
            t.tableStyleInfo = TableStyleInfo(name="TableStyleMedium2", showRowStripes=True)
            w.add_table(t)
        return w

    if _recs(feed):
        w = sheet(REC_TITLE, recs_frame(feed).rename(columns={k: n for k, _, n in SMART}))
        for j, wd in enumerate([7, 9, 34, 48, 40, 34, 40, 34, 18, 24, 40], 1):
            w.column_dimensions[get_column_letter(j)].width = wd
        for row in w.iter_rows(min_row=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(10, 1, f"{len(_recs(feed))} SMART recommendations - see sheet '{REC_TITLE}'.").font = Font(
            size=10, bold=True, color="C026D3"
        )
    if ds:  # layer 3: its own sheets, right after the dashboard
        w = sheet("Data source", ds["table"])
        w.column_dimensions["A"].width = 30
        w.column_dimensions["B"].width = 120
        for row in w.iter_rows(min_row=2, max_col=2):
            for cell in row:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        if ds.get("coverage") is not None and len(ds["coverage"]):
            sheet("Coverage", ds["coverage"])
    for key, tb in feed["tables"].items():
        sheet(tb["title"], tb["df"])
    for name, spec in (charts or {}).items():
        w = wb[_sheet_name(name)] if _sheet_name(name) in wb.sheetnames else None
        if w is None:
            continue
        ch = LineChart() if spec.get("type") == "line" else BarChart()
        ch.title, ch.y_axis.title, ch.x_axis.title = spec["title"], spec.get("y", ""), spec.get("x", "")
        ch.height, ch.width = 8, 16
        n = w.max_row
        for col in spec["series_cols"]:
            ch.add_data(Reference(w, min_col=col, min_row=1, max_row=n), titles_from_data=True)
        ch.set_categories(Reference(w, min_col=spec["cat_col"], min_row=2, max_row=n))
        w.add_chart(ch, spec.get("anchor", "L2"))
    if rows is not None:
        sheet(
            "Rows (filterable)",
            rows,
            None,
        )
    a = wb.create_sheet("Assumptions")
    for i, line in enumerate(feed["assumptions"] + [""] + feed["footer"], 1):
        a.cell(i, 1, line)
    a.column_dimensions["A"].width = 140
    if ds:  # layer 1: printed footer on every sheet
        for w in wb.worksheets:
            w.oddFooter.left.text = ds["footer"][:250]
            w.oddFooter.left.size = 8
    wb.save(str(path))
    return path


# ---------------------------------------------------------------------------------------------- PowerPoint
def write_pptx(feed: dict, path: Path) -> Path:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.util import Emu, Inches, Pt

    def rgb(h):
        return RGBColor.from_string(h.lstrip("#"))

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    W, H = prs.slide_width, prs.slide_height
    page = [0]

    def box(sl, x, y, w, h, fill, line=None, shape=MSO_SHAPE.RECTANGLE):
        s = sl.shapes.add_shape(shape, x, y, w, h)
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
        if line:
            s.line.color.rgb = rgb(line)
        else:
            s.line.fill.background()
        s.shadow.inherit = False
        return s

    def text(sl, x, y, w, h, t, size=14, bold=False, color="191919", wrap=True):
        tb = sl.shapes.add_textbox(x, y, w, h)
        tf = tb.text_frame
        tf.word_wrap = wrap
        lines = t if isinstance(t, list) else [t]
        for i, ln in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            run = p.add_run()
            run.text = ln
            run.font.size, run.font.bold, run.font.color.rgb = Pt(size), bold, rgb(color)
            p.space_after = Pt(6)
        return tb

    ds = _ds(feed)
    foot = f"{feed['code']} | {ds['footer']}" if ds else f"{feed['code']} | {feed['title']}"

    def frame(title, kicker=""):
        sl = prs.slides.add_slide(blank)
        page[0] += 1
        box(sl, 0, 0, W, Inches(0.95), NAVY)
        box(sl, 0, Inches(0.95), W, Emu(38100), BLUE)
        text(sl, Inches(0.5), Inches(0.18), Inches(11.5), Inches(0.6), title, 24, True, "FFFFFF")
        if kicker:
            text(sl, Inches(0.5), Inches(1.05), Inches(12.3), Inches(0.5), kicker, 12, False, "5F6672")
        text(sl, Inches(0.5), Inches(7.0), Inches(11.6), Inches(0.4), foot, 8, False, "8A919B")
        text(sl, Inches(12.3), Inches(7.05), Inches(0.8), Inches(0.35), str(page[0]), 9, False, "9AA1AB")
        return sl

    def ptable(sl, d, top=Inches(1.3), widths=None, font=9, row_h=Inches(0.35)):
        rows_, cols_ = len(d) + 1, len(d.columns)
        gt = sl.shapes.add_table(rows_, cols_, Inches(0.5), top, Inches(12.3), row_h * rows_).table
        if widths:
            for j, w_ in enumerate(widths):
                gt.columns[j].width = w_
        gt.rows[0].height = Inches(0.4)
        for j, c in enumerate(d.columns):
            cell = gt.cell(0, j)
            cell.text = str(c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = rgb(NAVY)
            cell.text_frame.paragraphs[0].runs[0].font.size = Pt(font + 1)
            cell.text_frame.paragraphs[0].runs[0].font.color.rgb = rgb("FFFFFF")
        for i_, rec in enumerate(d.itertuples(index=False), 1):
            for j, v in enumerate(rec):
                cell = gt.cell(i_, j)
                cell.text = v
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(
                    "E3F6E6"
                    if v == "Pass"
                    else "FDE4E4" if v == "Fail" else ("F8F9FB" if i_ % 2 else "FFFFFF")
                )
                for p in cell.text_frame.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(font)
                        r.font.bold = bool(widths) and j == 0
        return gt

    # title slide
    sl = prs.slides.add_slide(blank)
    page[0] += 1
    box(sl, 0, 0, W, H, NAVY)
    box(sl, 0, Inches(4.9), W, Inches(0.06), BLUE)
    text(sl, Inches(0.7), Inches(1.4), Inches(12), Inches(1.2), feed["title"], 40, True, "FFFFFF")
    text(sl, Inches(0.7), Inches(2.7), Inches(11.8), Inches(1.0), feed["subtitle"], 16, False, "FECDD3")
    tone = {"good": GOOD, "warning": WARN, "critical": CRIT}.get(feed["verdict_tone"], GREY)
    pill = box(
        sl, Inches(0.7), Inches(3.9), Inches(8.2), Inches(0.6), "FFFFFF", shape=MSO_SHAPE.ROUNDED_RECTANGLE
    )
    box(sl, Inches(0.85), Inches(4.04), Inches(0.32), Inches(0.32), tone, shape=MSO_SHAPE.OVAL)
    text(sl, Inches(1.3), Inches(3.98), Inches(7.5), Inches(0.5), feed["verdict"], 14, True, "191919")
    del pill
    text(sl, Inches(0.7), Inches(5.2), Inches(12), Inches(1.4), " | ".join(feed["meta"]), 11, False, "FECDD3")
    if ds:
        text(sl, Inches(0.7), Inches(6.75), Inches(12), Inches(0.5), ds["footer"], 10, False, "FECDD3")
        # layer 2: "About the data" slide straight after the title
        sl = frame(ds.get("about_title", "About the data"))
        box(
            sl,
            Inches(0.5),
            Inches(1.25),
            Inches(12.3),
            Inches(2.6),
            "FDF4FF",
            "F5D0FE",
            MSO_SHAPE.ROUNDED_RECTANGLE,
        )
        box(sl, Inches(0.5), Inches(1.25), Inches(0.08), Inches(2.6), ORANGE)
        text(sl, Inches(0.75), Inches(1.35), Inches(11.9), Inches(2.4), ds["about"], 13, False, "191919")
        facts = ds.get("facts", [])[:8]
        cw, chh = Inches(2.95), Inches(1.2)
        for i, f in enumerate(facts):
            x = Inches(0.5) + (cw + Inches(0.17)) * (i % 4)
            y = Inches(4.05) + (chh + Inches(0.15)) * (i // 4)
            box(sl, x, y, cw, chh, "FFF1F2", "FECDD3", MSO_SHAPE.ROUNDED_RECTANGLE)
            text(
                sl,
                x + Inches(0.15),
                y + Inches(0.08),
                cw - Inches(0.25),
                Inches(0.35),
                f["label"],
                10,
                False,
                "5F6672",
            )
            text(
                sl,
                x + Inches(0.15),
                y + Inches(0.42),
                cw - Inches(0.25),
                Inches(0.75),
                str(f["value"]),
                14,
                True,
                NAVY,
            )
        text(
            sl,
            Inches(0.5),
            Inches(6.6),
            Inches(12.3),
            Inches(0.35),
            f"Full detail: {APPENDIX_TITLE} (last slides).",
            10,
            False,
            "5F6672",
        )
    # executive summary + KPI cards
    sl = frame("Executive summary", "")
    text(sl, Inches(0.5), Inches(1.15), Inches(12.3), Inches(1.4), feed["headline"], 13, False, "191919")
    kp = feed["kpis"][:8]
    cw, chh = Inches(2.95), Inches(1.75)
    for i, k in enumerate(kp):
        x = Inches(0.5) + (cw + Inches(0.17)) * (i % 4)
        y = Inches(2.75) + (chh + Inches(0.2)) * (i // 4)
        box(sl, x, y, cw, chh, "FFF1F2", "FECDD3", MSO_SHAPE.ROUNDED_RECTANGLE)
        box(
            sl,
            x,
            y,
            Inches(0.08),
            chh,
            {"good": GOOD, "warning": WARN, "critical": CRIT}.get(k.get("tone"), BLUE),
        )
        text(
            sl,
            x + Inches(0.2),
            y + Inches(0.1),
            cw - Inches(0.3),
            Inches(0.4),
            k["label"],
            11,
            False,
            "5F6672",
        )
        text(
            sl,
            x + Inches(0.2),
            y + Inches(0.48),
            cw - Inches(0.3),
            Inches(0.6),
            str(k["value"]),
            22,
            True,
            NAVY,
        )
        text(
            sl,
            x + Inches(0.2),
            y + Inches(1.12),
            cw - Inches(0.3),
            Inches(0.6),
            k.get("note", ""),
            9,
            False,
            "5F6672",
        )
    recs = _recs(feed)
    if recs:  # overview table, then one slide per recommendation with the five SMART cards
        sl = frame(
            REC_TITLE,
            "Targets come from the results in this report; dates are proposed and start from model approval.",
        )
        ov = pd.DataFrame(
            [
                {
                    "ID": r["id"],
                    "Priority": r["priority"],
                    "Recommendation": r["title"],
                    "Owner": r.get("owner", ""),
                    "Deadline": r.get("deadline", r["time_bound"]),
                }
                for r in recs
            ]
        )
        gt = ptable(
            sl,
            _df_text(ov, 12),
            top=Inches(1.75),
            widths=[Inches(0.7), Inches(1.1), Inches(5.0), Inches(2.6), Inches(2.9)],
            font=10,
            row_h=Inches(0.45),
        )
        for i_, r in enumerate(recs, 1):
            c = gt.cell(i_, 1)
            c.fill.solid()
            c.fill.fore_color.rgb = rgb(
                {"High": "FDE4E4", "Medium": "FFF4D6", "Low": "FCE7F3"}.get(r["priority"], "FFFFFF")
            )
        for r in recs:
            sl = frame(f"{r['id']}  {r['title']}")
            pc = PRIO.get(r["priority"], GREY)
            box(
                sl,
                Inches(0.5),
                Inches(1.12),
                Inches(1.9),
                Inches(0.36),
                pc,
                shape=MSO_SHAPE.ROUNDED_RECTANGLE,
            )
            text(
                sl,
                Inches(0.55),
                Inches(1.12),
                Inches(1.8),
                Inches(0.36),
                f"{r['priority']} priority",
                11,
                True,
                "FFFFFF",
            )
            if r.get("owner"):
                text(
                    sl,
                    Inches(2.6),
                    Inches(1.12),
                    Inches(10.2),
                    Inches(0.4),
                    f"Owner: {r['owner']}",
                    12,
                    False,
                    "5F6672",
                )
            for j, (key, letter, name) in enumerate(SMART):
                y = Inches(1.65) + Inches(0.98) * j
                box(
                    sl,
                    Inches(0.5),
                    y,
                    Inches(12.3),
                    Inches(0.88),
                    "F8F9FB",
                    "E1E5EB",
                    MSO_SHAPE.ROUNDED_RECTANGLE,
                )
                box(sl, Inches(0.6), y + Inches(0.14), Inches(0.6), Inches(0.6), NAVY, shape=MSO_SHAPE.OVAL)
                text(
                    sl, Inches(0.6), y + Inches(0.2), Inches(0.6), Inches(0.5), letter, 18, True, "FFFFFF"
                ).text_frame.paragraphs[0].alignment = 2
                text(sl, Inches(1.35), y + Inches(0.06), Inches(2.0), Inches(0.4), name, 12, True, NAVY)
                text(
                    sl,
                    Inches(3.2),
                    y + Inches(0.06),
                    Inches(9.5),
                    Inches(0.8),
                    str(r.get(key, "")),
                    11.5,
                    False,
                    "191919",
                )
            if r.get("evidence"):
                text(
                    sl,
                    Inches(0.5),
                    Inches(6.58),
                    Inches(12.3),
                    Inches(0.4),
                    f"Evidence: {r['evidence']}",
                    9.5,
                    False,
                    "5F6672",
                )
    # sections: bullets + first chart; extra charts on a following slide
    for sec in feed["sections"]:
        charts = [c for c in sec.get("charts", []) if Path(c).exists()]
        sl = frame(sec["title"])
        if charts:
            text(
                sl,
                Inches(0.5),
                Inches(1.3),
                Inches(4.6),
                Inches(5.6),
                ["• " + b for b in sec.get("bullets", [])],
                13,
            )
            pic = sl.shapes.add_picture(str(charts[0]), Inches(5.3), Inches(1.25), height=Inches(5.6))
            if pic.width > Inches(7.6):
                ratio = Inches(7.6) / pic.width
                pic.width, pic.height = Inches(7.6), int(pic.height * ratio)
        else:
            text(
                sl,
                Inches(0.5),
                Inches(1.3),
                Inches(12.3),
                Inches(5.6),
                ["• " + b for b in sec.get("bullets", [])],
                14,
            )
        for j in range(1, len(charts), 2):
            sl = frame(sec["title"] + " (continued)")
            for m, c in enumerate(charts[j : j + 2]):
                pic = sl.shapes.add_picture(
                    str(c), Inches(0.5) + m * Inches(6.3), Inches(1.4), width=Inches(6.1)
                )
                if pic.height > Inches(5.4):
                    ratio = Inches(5.4) / pic.height
                    pic.height, pic.width = Inches(5.4), int(pic.width * ratio)
        for k in sec.get("tables", []):
            if k not in feed["tables"]:
                continue
            parts = _parts(feed["tables"][k]["df"], SLIDE_ROWS)
            for i_p, (part, note) in enumerate(parts, 1):
                sl = frame(
                    feed["tables"][k]["title"] + (f" ({i_p}/{len(parts)})" if len(parts) > 1 else ""), note
                )
                ptable(sl, _df_text(part, SLIDE_ROWS), top=Inches(1.6) if note else Inches(1.3))
    sl = frame("Assumptions and wording")
    text(
        sl,
        Inches(0.5),
        Inches(1.3),
        Inches(12.3),
        Inches(5.6),
        ["• " + a for a in feed["assumptions"]] + [""] + feed["footer"],
        12,
    )
    if ds:  # layer 3: appendix slides (6 rows a slide so long text never runs off the page)
        d = _df_text(ds["table"], 60)
        chunks = [d.iloc[i : i + 6] for i in range(0, len(d), 6)]
        for n, ch in enumerate(chunks, 1):
            sl = frame(APPENDIX_TITLE + (f" ({n}/{len(chunks)})" if len(chunks) > 1 else ""))
            ptable(sl, ch, widths=[Inches(2.6), Inches(9.7)], font=10, row_h=Inches(0.8))
        cov = ds.get("coverage")
        if cov is not None and len(cov):
            sl = frame(ds.get("coverage_title", "Coverage"), ds.get("coverage_note", ""))
            ptable(sl, _df_text(cov, 14), top=Inches(1.75))
    prs.save(str(path))
    return path


# ---------------------------------------------------------------------------------------------- PDF
def write_pdf(feed: dict, path: Path) -> Path:
    import textwrap

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages

    page = [0]
    plt.rcParams["text.usetex"] = False

    def esc(t):
        """matplotlib treats $...$ as maths - escape every dollar sign so $4.53B prints as text."""
        return str(t).replace("$", r"\$")

    ds = _ds(feed)
    foot = f"{feed['code']} | {ds['footer']}" if ds else f"{feed['code']} | {feed['title']}"

    def new(title):
        page[0] += 1
        fig = plt.figure(figsize=(11.69, 8.27))
        fig.patches.append(
            matplotlib.patches.Rectangle(
                (0, 0.915), 1, 0.085, transform=fig.transFigure, color=NAVY, zorder=0
            )
        )
        fig.text(0.04, 0.945, esc(title), color="white", fontsize=17, fontweight="bold", va="center")
        fig.text(0.04, 0.02, esc(foot), color="#6f7680", fontsize=7.5)
        fig.text(0.96, 0.02, str(page[0]), color=GREY, fontsize=8, ha="right")
        return fig

    def wrap(t, w=120):
        return "\n".join(textwrap.wrap(esc(t), w))

    def card(fig, x, y, w, h, label, value, note="", accent=BLUE, vsize=17, vwrap=30):
        fig.patches.append(
            matplotlib.patches.FancyBboxPatch(
                (x, y),
                w,
                h,
                boxstyle="round,pad=0.005",
                transform=fig.transFigure,
                fc="#fff1f2",
                ec="#fecdd3",
            )
        )
        fig.patches.append(
            matplotlib.patches.Rectangle((x, y), 0.006, h, transform=fig.transFigure, color=accent)
        )
        fig.text(x + 0.015, y + h - 0.035, esc(label), fontsize=9, color="#5f6672")
        room = (w - 0.025) * 11.69 * 72  # points available across the card
        if len(str(value)) * 0.64 * vsize > room:  # bold DejaVu Sans is about 0.64 em per character
            vsize = max(9.0, room / (0.64 * max(1, len(str(value)))))
            vwrap = max(vwrap, int(room / (0.64 * vsize)))
        fig.text(
            x + 0.015,
            y + h - 0.105,
            wrap(value, vwrap),
            fontsize=vsize,
            fontweight="bold",
            color=NAVY,
            va="bottom",
        )
        if note:
            fig.text(x + 0.015, y + 0.02, wrap(note, 48), fontsize=7.5, color="#5f6672")

    def table_page(title, df, kicker="", col_widths=None, max_chars=60):
        d = _df_text(df, PAGE_ROWS)
        n = max(1, len(d.columns))
        if (
            col_widths is None and n > 1
        ):  # columns sized by content (longest header word or 90th-percentile cell), within limits
            need = []
            for c in d.columns:
                cells = d[c].map(len)
                q = float(np.quantile(cells, 0.9)) if len(cells) else 0.0
                word = max((len(w) for w in str(c).replace("_", " ").split()), default=4)
                need.append(min(30.0, max(7.0, q + 1, min(word + 2, 15))))
            col_widths = [x / sum(need) for x in need]
        widths = col_widths or [1.0 / n] * n
        # characters that fit a column at 7.5 pt DejaVu Sans (about 0.6 em per character)
        # on 94% of the page width
        fit = [
            max(6, min(max_chars, int(w / sum(widths) * 0.94 * 11.69 * 72 / (0.6 * 7.5)) - 1)) for w in widths
        ]
        cut = lambda v, m: v if len(v) <= m else v[: m - 3] + "..."  # noqa: E731
        for j, c in enumerate(d.columns):
            d[c] = d[c].map(lambda v, m=fit[j]: esc(cut(v, m)))
        heads = []
        for j, c in enumerate(d.columns):
            c = str(c)
            if len(c) > fit[j] and "_" in c:  # wrap long headers at underscores onto a second line
                cut_at = c.rfind("_", 0, fit[j] + 1)
                c = c[: cut_at + 1] + "\n" + c[cut_at + 1 :] if cut_at > 0 else c
            heads.append(esc("\n".join(cut(x, fit[j]) for x in c.split("\n"))))
        d.columns = heads
        fig = new(title)
        top = 0.89
        if kicker:
            fig.text(0.04, 0.885, wrap(kicker, 170), fontsize=9, color="#5f6672", va="top")
            top = 0.84
        ax = fig.add_axes([0.03, 0.06, 0.94, top - 0.06])
        ax.axis("off")
        t = ax.table(
            cellText=d.values,
            colLabels=list(d.columns),
            loc="upper center",
            cellLoc="left",
            colWidths=col_widths,
        )
        t.auto_set_font_size(False)
        t.set_fontsize(7.5)
        t.scale(1, 1.35)
        two = any("\n" in h for h in heads)
        for (r, c), cell in t.get_celld().items():
            cell.set_edgecolor("#d6dbe3")
            if r == 0 and two:
                cell.set_height(cell.get_height() * 1.8)
            if r == 0:
                cell.set_facecolor(NAVY)
                cell.get_text().set_color("white")
                cell.get_text().set_fontweight("bold")
            elif cell.get_text().get_text() in ("Pass", "Fail"):
                cell.set_facecolor("#e3f6e6" if cell.get_text().get_text() == "Pass" else "#fde4e4")
            elif r % 2:
                cell.set_facecolor("#f8f9fb")
        return fig

    # Same font on every computer: DejaVu Sans ships inside matplotlib, so a page laid out in the cloud
    # test is laid out the same on Windows (the system 'sans-serif' differs by machine and wider fonts
    # were clipped at the page edge).
    _rc_family = list(matplotlib.rcParams["font.family"])
    matplotlib.rcParams["font.family"] = ["DejaVu Sans"]

    from matplotlib.textpath import TextToPath

    _t2p = TextToPath()

    def _width_pt(t):
        """Widest line of a text in points, measured from the font file itself (no screen renderer, so the
        result is the same on every computer, backend and resolution)."""
        prop = t.get_fontproperties()
        return max(
            (
                _t2p.get_text_width_height_descent(ln.replace("\\$", "$"), prop, ismath=False)[0]
                for ln in t.get_text().split("\n")
                if ln.strip()
            ),
            default=0.0,
        )

    def _fit(fig, right=0.955, left=0.015):
        """Keep every page-level text inside the page: header titles, boxed labels and short lines shrink;
        longer text is re-wrapped to the measured width (paragraphs and bullets kept)."""
        Wpt = fig.get_figwidth() * 72.0
        for t in fig.texts:
            if not t.get_text().strip():
                continue
            for _ in range(10):
                w = _width_pt(t) / Wpt
                x = t.get_position()[0]
                ha = t.get_ha()
                x0 = x - w / 2 if ha == "center" else (x - w if ha == "right" else x)
                x1 = x0 + w
                lim = (
                    max(right, min(x, 0.975)) if ha == "right" else right
                )  # right-aligned anchors (page numbers)
                if x1 <= lim and x0 >= left:
                    break
                avail = (right - left) if ha != "left" else (right - max(x0, left))
                factor = avail / max(1e-6, w)
                single = "\n" not in t.get_text()
                if (
                    t.get_position()[1] > 0.9
                    or t.get_bbox_patch() is not None
                    or (single and len(t.get_text()) < 70)
                ):
                    if (
                        t.get_fontsize() <= 6.5 + 1e-9 and single
                    ):  # already at the minimum: shorten with "..."
                        txt = t.get_text()
                        t.set_text(txt[: max(8, int(len(txt) * factor) - 4)].rstrip() + " ...")
                    else:
                        t.set_fontsize(max(6.5, t.get_fontsize() * min(0.97, factor)))
                else:
                    lines, paras = t.get_text().split("\n"), []
                    for ln in lines:
                        if (
                            not paras
                            or ln.lstrip().startswith(("•", "-"))
                            or not ln.strip()
                            or not paras[-1].strip()
                        ):
                            paras.append(ln)
                        else:
                            paras[-1] = paras[-1].rstrip() + " " + ln.strip()
                    width = max(12, int(max(len(ln) for ln in lines) * min(0.97, factor) * 0.97))
                    out = []
                    for para in paras:
                        bullet = para.lstrip().startswith(("•", "-"))
                        out += textwrap.wrap(para, width, subsequent_indent="  " if bullet else "") or [""]
                    t.set_text("\n".join(out))
        return fig

    with PdfPages(path) as pdf:
        _save = pdf.savefig
        pdf.savefig = lambda f=None, **k: _save(_fit(f), **k)
        fig = plt.figure(figsize=(11.69, 8.27))
        page[0] += 1
        fig.patches.append(
            matplotlib.patches.Rectangle((0, 0), 1, 1, transform=fig.transFigure, color=NAVY, zorder=0)
        )
        fig.text(0.06, 0.70, wrap(feed["title"], 60), color="white", fontsize=30, fontweight="bold")
        fig.text(0.06, 0.60, wrap(feed["subtitle"], 110), color="#fecdd3", fontsize=13)
        tone = {"good": GOOD, "warning": WARN, "critical": CRIT}.get(feed["verdict_tone"], GREY)
        fig.text(
            0.06,
            0.48,
            "  " + esc(feed["verdict"]) + "  ",
            fontsize=13,
            fontweight="bold",
            color="#191919",
            bbox=dict(boxstyle="round,pad=0.5", fc="white", ec=tone, lw=3),
        )
        fig.text(0.06, 0.30, wrap(" | ".join(feed["meta"]), 150), color="#fecdd3", fontsize=9)
        if ds:
            fig.text(0.06, 0.08, wrap(ds["footer"], 150), color="#fecdd3", fontsize=9.5)
        pdf.savefig(fig)
        plt.close(fig)
        if ds:  # layer 2: "About the data" page
            fig = new(ds.get("about_title", "About the data"))
            fig.patches.append(
                matplotlib.patches.FancyBboxPatch(
                    (0.04, 0.55),
                    0.92,
                    0.31,
                    boxstyle="round,pad=0.005",
                    transform=fig.transFigure,
                    fc="#fdf4ff",
                    ec="#f5d0fe",
                )
            )
            fig.patches.append(
                matplotlib.patches.Rectangle(
                    (0.04, 0.55), 0.006, 0.31, transform=fig.transFigure, color=ORANGE
                )
            )
            fig.text(0.06, 0.845, wrap(ds["about"], 138), fontsize=10.5, va="top", linespacing=1.45)
            for i, f in enumerate(ds.get("facts", [])[:8]):
                card(
                    fig,
                    0.04 + 0.235 * (i % 4),
                    0.33 - 0.2 * (i // 4),
                    0.22,
                    0.17,
                    f["label"],
                    str(f["value"]),
                    accent=ORANGE,
                    vsize=12,
                    vwrap=26,
                )
            fig.text(
                0.04, 0.07, esc(f"Full detail: {APPENDIX_TITLE} (last pages)."), fontsize=9, color="#5f6672"
            )
            pdf.savefig(fig)
            plt.close(fig)
        fig = new("Executive summary")
        hl = str(feed["headline"])
        for fs in (11, 10.5, 10, 9.5, 9, 8.5, 8, 7.5):  # largest size whose wrapped lines fit above the cards
            cpl = int(0.92 * 11.69 * 72 / (0.56 * fs))
            if len(textwrap.wrap(hl, cpl)) * 1.25 * fs / 72 <= (0.86 - 0.69) * 8.27:
                break
        fig.text(0.04, 0.86, wrap(hl, cpl), fontsize=fs, va="top")
        for i, k in enumerate(feed["kpis"][:8]):
            card(
                fig,
                0.04 + 0.235 * (i % 4),
                0.47 - 0.24 * (i // 4),
                0.22,
                0.2,
                k["label"],
                str(k["value"]),
                k.get("note", ""),
                {"good": GOOD, "warning": WARN, "critical": CRIT}.get(k.get("tone"), BLUE),
            )
        pdf.savefig(fig)
        plt.close(fig)
        recs = _recs(feed)
        if recs:
            ov = pd.DataFrame(
                [
                    {
                        "ID": r["id"],
                        "Priority": r["priority"],
                        "Recommendation": r["title"],
                        "Owner": r.get("owner", ""),
                        "Deadline": r.get("deadline", r["time_bound"]),
                    }
                    for r in recs
                ]
            )
            fig = table_page(
                REC_TITLE,
                ov,
                "Targets come from the results in this report; dates are proposed and start "
                "from model approval.",
                col_widths=[0.05, 0.08, 0.45, 0.25, 0.17],
                max_chars=95,
            )
            pdf.savefig(fig)
            plt.close(fig)
            for r in recs:
                fig = new(f"{r['id']}  {r['title']}")
                pc = PRIO.get(r["priority"], GREY)
                fig.text(
                    0.04,
                    0.875,
                    f"  {r['priority']} priority  ",
                    fontsize=10,
                    fontweight="bold",
                    color="white",
                    va="center",
                    bbox=dict(boxstyle="round,pad=0.35", fc=pc, ec=pc),
                )
                if r.get("owner"):
                    fig.text(
                        0.2, 0.875, esc(f"Owner: {r['owner']}"), fontsize=10, color="#5f6672", va="center"
                    )
                for j, (key, letter, name) in enumerate(SMART):
                    y = 0.70 - 0.142 * j
                    fig.patches.append(
                        matplotlib.patches.FancyBboxPatch(
                            (0.04, y),
                            0.92,
                            0.125,
                            boxstyle="round,pad=0.004",
                            transform=fig.transFigure,
                            fc="#f8f9fb",
                            ec="#e1e5eb",
                        )
                    )
                    fig.patches.append(
                        matplotlib.patches.Circle(
                            (0.07, y + 0.0625), 0.024, transform=fig.transFigure, color=NAVY
                        )
                    )
                    fig.text(
                        0.07,
                        y + 0.0625,
                        letter,
                        color="white",
                        fontsize=15,
                        fontweight="bold",
                        ha="center",
                        va="center",
                    )
                    fig.text(0.11, y + 0.1, name, color=NAVY, fontsize=11, fontweight="bold", va="top")
                    body = esc(str(r.get(key, "")))
                    for fs in (
                        10,
                        9.5,
                        9,
                        8.5,
                        8,
                        7.5,
                        7,
                        6.5,
                    ):  # largest size that fits the card (593 x 56 pt)
                        cpl = int(593 / (0.56 * fs))
                        lines = textwrap.wrap(body, cpl) or [""]
                        if len(lines) * fs * 1.35 <= 56:
                            break
                    else:
                        keep = max(1, int(56 // (fs * 1.35)))
                        lines = lines[:keep]
                        lines[-1] = lines[-1][: max(0, cpl - 4)].rstrip() + " ..."
                    fig.text(0.25, y + 0.1, "\n".join(lines), fontsize=fs, va="top", linespacing=1.35)
                if r.get("evidence"):
                    fig.text(
                        0.04,
                        0.035 + 0.025,
                        wrap(f"Evidence: {r['evidence']}", 170),
                        fontsize=8.5,
                        color="#5f6672",
                    )
                pdf.savefig(fig)
                plt.close(fig)
        for sec in feed["sections"]:
            charts = [c for c in sec.get("charts", []) if Path(c).exists()]
            fig = new(sec["title"])
            fig.text(
                0.04,
                0.86,
                "\n".join("• " + wrap(b, 62) for b in sec.get("bullets", [])),
                fontsize=10.5,
                va="top",
                linespacing=1.4,
            )
            if charts:
                ax = fig.add_axes([0.42, 0.07, 0.55, 0.8])
                ax.imshow(plt.imread(str(charts[0])))
                ax.axis("off")
            pdf.savefig(fig)
            plt.close(fig)
            for j in range(1, len(charts), 2):
                fig = new(sec["title"] + " (continued)")
                for m, c in enumerate(charts[j : j + 2]):
                    ax = fig.add_axes([0.03 + 0.49 * m, 0.07, 0.46, 0.8])
                    ax.imshow(plt.imread(str(c)))
                    ax.axis("off")
                pdf.savefig(fig)
                plt.close(fig)
            for k in sec.get("tables", []):
                if k not in feed["tables"]:
                    continue
                parts = _parts(feed["tables"][k]["df"], PAGE_ROWS)
                for i_p, (part, note) in enumerate(parts, 1):
                    fig = table_page(
                        feed["tables"][k]["title"] + (f" ({i_p}/{len(parts)})" if len(parts) > 1 else ""),
                        part,
                        note,
                    )
                    pdf.savefig(fig)
                    plt.close(fig)
        fig = new("Assumptions and wording")
        fig.text(
            0.04,
            0.86,
            "\n".join("• " + wrap(a, 140) for a in feed["assumptions"])
            + "\n\n"
            + "\n".join(wrap(f, 150) for f in feed["footer"]),
            fontsize=10,
            va="top",
            linespacing=1.5,
        )
        pdf.savefig(fig)
        plt.close(fig)
        if ds:  # layer 3: appendix - item / detail rows, wrapped, new page when full
            rows_ = [
                (str(a), str(b))
                for a, b in ds["table"].astype(object).where(ds["table"].notna(), "").itertuples(index=False)
            ]
            fig, y = new(APPENDIX_TITLE), 0.88
            for item, detail in rows_:
                lines = textwrap.wrap(detail, 125) or [""]
                need = 0.024 * len(lines) + 0.022
                if y - need < 0.06:
                    pdf.savefig(fig)
                    plt.close(fig)
                    fig, y = new(f"{APPENDIX_TITLE} (continued)"), 0.88
                fig.text(0.04, y, wrap(item, 32), fontsize=9.5, fontweight="bold", color=NAVY, va="top")
                fig.text(
                    0.25, y, "\n".join(esc(ln) for ln in lines), fontsize=9.5, va="top", linespacing=1.35
                )
                y -= need
                fig.add_artist(
                    matplotlib.lines.Line2D([0.04, 0.96], [y + 0.008, y + 0.008], color="#e1e5eb", lw=0.6)
                )
            pdf.savefig(fig)
            plt.close(fig)
            cov = ds.get("coverage")
            if cov is not None and len(cov):
                fig = table_page(ds.get("coverage_title", "Coverage"), cov, ds.get("coverage_note", ""))
                pdf.savefig(fig)
                plt.close(fig)
        info = pdf.infodict()
        info["Title"], info["Subject"] = feed["title"], feed["subtitle"]
    matplotlib.rcParams["font.family"] = _rc_family
    return path


# ---------------------------------------------------------------------------------------------- HTML
def write_html(feed: dict, path: Path, template: str = "aml_report.html") -> Path:
    """Single self-contained file: ECharts is embedded, so the report works offline."""
    html = (TEMPLATES / template).read_text(encoding="utf-8")
    echarts_js = (ASSETS / "echarts.min.js").read_text(encoding="utf-8")
    payload = dict(feed["html"])
    ds = _ds(feed)
    if ds:  # the template renders all three layers from this block

        def tbl(df):
            d = df.astype(object).where(df.notna(), None)
            return {"cols": [str(c) for c in d.columns], "rows": json.loads(d.to_json(orient="records"))}

        cov = ds.get("coverage")
        payload["data_source"] = {
            "footer": ds["footer"],
            "about_title": ds.get("about_title", "About the data"),
            "about": ds["about"],
            "facts": ds.get("facts", []),
            "table": tbl(ds["table"]),
            "appendix_title": APPENDIX_TITLE,
            "coverage": tbl(cov) if cov is not None and len(cov) else None,
            "coverage_title": ds.get("coverage_title", "Coverage"),
            "coverage_note": ds.get("coverage_note", ""),
            "coverage_chart": ds.get("coverage_chart"),
        }
    if _recs(feed):
        payload["recommendations"] = _recs(feed)
    data = json.dumps(payload, separators=(",", ":"), default=_json_default).replace("</", "<\\/")
    html = (
        html.replace("/*__ECHARTS__*/", echarts_js)
        .replace("/*__DATA__*/", data)
        .replace("__TITLE__", feed["title"])
        .replace("__SAME_TRUTH__", str(feed.get("same_truth", "")))
    )
    head, sep, tail = html.rpartition(
        "</body>"
    )  # the last one: the embedded ECharts code contains the text "</body>" too
    html = head + _same_truth_block(feed) + "\n" + sep + tail if sep else html + _same_truth_block(feed)
    Path(path).write_text(html, encoding="utf-8")
    return path


def _same_truth_block(feed: dict) -> str:
    """The report KPIs and the section text of the feed, shown in the HTML exactly as in Word, PowerPoint,
    PDF and Excel.
    The template's own tiles stay as the live, filter-driven view and are labelled as such."""
    blk = {
        "kpis": [
            {"label": k["label"], "value": str(k["value"]), "note": k.get("note", ""), "tone": k.get("tone")}
            for k in feed.get("kpis", [])
        ],
        "sections": [
            {"title": s_["title"], "bullets": list(s_.get("bullets", []))} for s_ in feed.get("sections", [])
        ],
        "assumptions": list(feed.get("assumptions", [])),
        "same_truth": feed.get("same_truth", ""),
    }
    js = json.dumps(blk, separators=(",", ":"), default=_json_default).replace("</", "<\\/")
    return (
        "<style>#reportKpis .val{font-size:26px}.rk-cap{margin:18px 0 "
        "8px;font-size:13px;color:var(--ink-2);text-transform:uppercase;letter-spacing:.04em}"
        "details.rk{margin:8px 0;border:1px solid var(--border);border-radius:10px;padding:8px "
        "14px;background:var(--surface)}"
        "details.rk summary{cursor:pointer;font-weight:600}details.rk li{margin:4px "
        "0;line-height:1.45}</style>"
        "<script>(function(){const S=" + js + ";"
        "const e=t=>"
        "String(t??'').replace(/[&<>\"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','\"':'&quot;'}[c]));"
        "const live=document.getElementById('kpis');if(!live)return;"
        "const cap1=document.createElement('div');cap1.className='rk-cap';cap1.textContent='Report KPIs - "
        "the same figures as the Word, PowerPoint, PDF and Excel reports';"
        "const g=document.createElement('div');g.className='grid k4';g.id='reportKpis';"
        "const col={good:'var(--good)',warning:'var(--warning)',critical:'var(--critical)'};"
        "S.kpis.forEach(k=>{const d=document.createElement('div');d.className='card kpi';"
        'd.innerHTML=`<div class="lab">${e(k.label)}</div><div '
        'class="val">${e(k.value)}</div>`+(k.tone?`<div class="note" '
        "style=\"color:${col[k.tone]||'inherit'};font-weight:600\">${k.tone==='good'?'&#10003; on "
        "target':k.tone==='critical'?'&#10005; off target':'! watch'}</div>`:'')+`<div "
        'class="note">${e(k.note)}</div>`;g.appendChild(d);});'
        "const cap2=document.createElement('div');cap2.className='rk-cap';cap2.textContent='Live view - "
        "recalculated from the rows for the filters above';"
        "live.parent"
        "Node.insert"
        "Before(cap1,live);live.parentNode.insertBefore(g,live);live.parentNode.insertBefore(cap2,live);"
        "const box=document.createElement('div');box.id='reportText';box.innerHTML='<div "
        'class="rk-cap">Findings in this report - the same text as the Word, PowerPoint and PDF '
        "reports</div>'+"
        'S.sections.map((s,i)=>`<details class="rk"${i===0?\' '
        "open':''}><"
        "summary>${e"
        "(s.title)}</summary><ul>${s.bullets.map(b=>`<li>${e(b)}</li>`).join('')}</ul></details>`).join('')+"
        "(S.assumptions.length?`<details "
        'class="rk"'
        "><summary>A"
        "ssumptions</summary><ul>${S.assumptions.map(b=>`<li>${e(b)}</li>`).join('')}</ul></details>`:'');"
        "live.parentNode.insertBefore(box,live.nextSibling);"
        "if(S.same_truth){const st=document.createElement('div');st.className='rk-cap';st.id='sameTruth';"
        "st.textContent=S.same_truth;box.appendChild(st);}"
        "window.__reportKpis=S.kpis.map(k=>k.value);})();</script>"
    )


def _json_default(o):
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return None if np.isnan(o) else float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return str(o)


# ---------------------------------------------------------------------------------------------- Power BI
def write_powerbi(feed: dict, out_dir: Path, rows: pd.DataFrame | None, pbix_name: str) -> dict:
    """Empty .pbix placeholder (save the dashboard over it in Power BI Desktop) + CSV tables + guide."""
    out_dir.mkdir(parents=True, exist_ok=True)
    pbix = out_dir / pbix_name
    if not pbix.exists():
        pbix.write_bytes(b"")
    written = {"pbix": pbix}
    data_dir = out_dir / "data"
    data_dir.mkdir(exist_ok=True)
    if rows is not None:
        p = data_dir / f"{feed['code']}_fact_scores.csv"
        rows.to_csv(p, index=False)
        written["fact"] = p
    for key, tb in feed["tables"].items():
        p = data_dir / f"{feed['code']}_{key}.csv"
        tb["df"].to_csv(p, index=False)
        written[key] = p
    pd.DataFrame(
        [{"indicator": k["label"], "value": k["value"], "note": k.get("note", "")} for k in feed["kpis"]]
    ).assign(feed_sha256=feed.get("feed_sha256", "")).to_csv(
        data_dir / f"{feed['code']}_kpis.csv", index=False
    )
    ds = _ds(feed)
    guide_txt = feed.get("powerbi_guide", "")
    if feed.get("same_truth"):
        guide_txt += f"\n## Same truth\n{feed['same_truth']}\nFull hash: `{feed.get('feed_sha256', '')}`.\n"
    if _recs(feed):
        recs_frame(feed).to_csv(data_dir / f"{feed['code']}_smart_recommendations.csv", index=False)
        written["recommendations"] = data_dir / f"{feed['code']}_smart_recommendations.csv"
        guide_txt += (
            "\n## SMART recommendations page\n"
            f"Load `{feed['code']}_smart_recommendations.csv`. Table visual: id, priority, title, deadline, "
            "owner; slicers on priority and owner; a card per recommendation showing specific, measurable, "
            "achievable, relevant "
            "and time_bound. Conditional formatting on priority: High red, Medium amber, Low blue.\n"
        )
    if ds:
        ds["table"].to_csv(data_dir / f"{feed['code']}_data_source.csv", index=False)
        written["data_source"] = data_dir / f"{feed['code']}_data_source.csv"
        if ds.get("coverage") is not None and len(ds["coverage"]):
            ds["coverage"].to_csv(data_dir / f"{feed['code']}_sector_coverage.csv", index=False)
            written["sector_coverage"] = data_dir / f"{feed['code']}_sector_coverage.csv"
        guide_txt += (
            "\n## Data source - show it on every page\n"
            "1. **Footer on every page** - add a text box at the bottom of each page with:\n"
            f"   > {ds['footer']}\n"
            "2. **About the data** - on the Overview page add a text box titled "
            f"*{ds.get('about_title', 'About the data')}* with:\n"
            f"   > {ds['about']}\n"
            f"3. **Data page** - load `{feed['code']}_data_source.csv` (table visual: item, detail) and "
            f"`{feed['code']}_sector_coverage.csv` (table + bar chart of the coverage rows).\n"
        )
    guide = out_dir / f"{feed['code']}_PowerBI_build_guide.md"
    guide.write_text(guide_txt, encoding="utf-8")
    written["guide"] = guide
    return written


CANONICAL_KEYS = ("code", "title", "verdict", "headline", "kpis", "sections", "tables", "assumptions")


def feed_hash(feed: dict) -> str:
    """SHA-256 of the feed's reportable content (KPIs, section text, tables, assumptions) - the "same truth" id.
    Tables are hashed by their records, chart files by name only, so the hash depends on numbers and words alone.
    """

    def canon(v: Any) -> Any:
        if isinstance(v, pd.DataFrame):
            return json.loads(v.to_json(orient="split", index=False, double_precision=12))
        if isinstance(v, dict):
            return {
                str(k): canon(x) for k, x in sorted(v.items(), key=lambda kv: str(kv[0])) if k != "charts"
            }
        if isinstance(v, (list, tuple)):
            return [canon(x) for x in v]
        return v

    core = {k: canon(feed.get(k)) for k in CANONICAL_KEYS}
    blob = json.dumps(core, sort_keys=True, separators=(",", ":"), default=_json_default)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def same_truth_line(digest: str) -> str:
    return f"Same truth: feed SHA-256 {digest[:16]} - identical in Word, Excel, PowerPoint, PDF, HTML and Power BI."


def stamp(feed: dict) -> dict:
    """Return a copy of the feed carrying its content hash in the footer (Word, Excel, PowerPoint, PDF), the HTML
    same-truth block and the data-source footer line printed on every page."""
    f = dict(feed)
    digest = feed_hash(feed)
    line = same_truth_line(digest)
    f["feed_sha256"], f["same_truth"] = digest, line
    f["footer"] = [x for x in feed.get("footer", []) if not str(x).startswith("Same truth:")] + [line]
    if f.get("data_source"):
        ds = dict(f["data_source"])
        ds["footer"] = f"{ds['footer'].split(' | Same truth')[0]} | Same truth {digest[:16]}"
        f["data_source"] = ds
    return f


def build_all(
    feed: dict, out: dict, rows: pd.DataFrame | None = None, excel_charts: dict | None = None
) -> dict:
    """out: {word, excel, pptx, pdf, html, powerbi_dir, pbix_name} -> paths written (plus the feed hash)."""
    feed = stamp(feed)
    paths: dict = {
        "word": write_word(feed, out["word"]),
        "excel": write_excel(feed, out["excel"], rows, excel_charts),
        "pptx": write_pptx(feed, out["pptx"]),
        "pdf": write_pdf(feed, out["pdf"]),
    }
    if feed.get("html"):
        paths["html"] = write_html(feed, out["html"], feed.get("html_template", "aml_report.html"))
    paths.update(
        {
            f"powerbi_{k}": v
            for k, v in write_powerbi(feed, out["powerbi_dir"], rows, out["pbix_name"]).items()
        }
    )
    paths["feed_sha256"] = feed["feed_sha256"]
    return paths
