"""Cross-format consistency check: every BP's headline numbers agree across all formats.

Source of truth: the notebooks' saved results - each BP's notebook-3 validation reports (LI-Medium and, where run,
HI-Small) and the BP6 rollup JSON (bp6_platform_source_data.json / bp6_notebook3_platform_validation_report.json).
Checked formats per BP: the HTML dashboard (visible text and the data it renders from), Word, PowerPoint, Excel
(cell values and formulas), the BP6 PDF, the BP's model / rule / platform card, the README and the generated site.

For every KPI the check reports, per format:
  MATCH     the value appears, formatted the way the reports format it (0.1242, 14.2%, $4.79M, 3.19x, 2,032,095 ...)
  MISSING   the value does not appear (fails the run only for headline KPIs in the BP's own executive package)
  CONFLICT  a number written right after the KPI's label is not one of the saved values for that BP (fails the run)
It also checks that the BP6 rollup's per-BP figures equal each BP's own saved results and that its totals add up.
Section 12 pack: every unit's one-feed report pack (<unit>/reports/{html,word,powerpoint,excel,pdf}, columns pack-*)
and the executive roll-up (99_Executive_Rollup) are checked the same way; every format of a pack must carry the
same feed SHA-256 stamp, and the roll-up's per-unit figures must equal each unit's saved results.

    python scripts/check_report_consistency.py            # writes reports/consistency_report.md, exit 1 on failure
    python scripts/check_report_consistency.py --quiet
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
OUT = REPORTS / "consistency_report.md"
NUM = r"[-+]?\$?\d[\d,]*(?:\.\d+)?\s*(?:%|[xX]\b|[KMB]\b)?"

PACK = {
    "BP1": "BP1_Transaction_Monitoring",
    "BP2": "BP2_Typology_RedFlag_Detection",
    "BP3": "BP3_Network_Graph_Intelligence",
    "BP4": "BP4_Structuring_Smurfing_Detection",
    "BP5": "BP5_Correspondent_CrossBorder_Risk",
    "BP6": "BP6_Enterprise_Compliance_Monitoring",
    "ROLLUP": "99_Executive_Rollup",
}
PACK_KINDS = ("pack-html", "pack-docx", "pack-pptx", "pack-xlsx", "pack-pdf")
PACK_DIRS = {
    "pack-html": "html",
    "pack-docx": "word",
    "pack-pptx": "powerpoint",
    "pack-xlsx": "excel",
    "pack-pdf": "pdf",
}
ALL_KINDS = ("html", "docx", "pptx", "xlsx", "pdf", "card", "readme", "site") + PACK_KINDS

FOLDERS = {
    "BP1": "bp1_transaction_monitoring_detection",
    "BP2": "bp2_typology_redflag_detection",
    "BP3": "bp3_network_graph_intelligence",
    "BP4": "bp4_structuring_smurfing_detection",
    "BP5": "bp5_correspondent_banking_crossborder_risk",
    "BP6": "bp6_enterprise_compliance_monitoring",
}


# ------------------------------------------------------------------ text extraction
def extract(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        from pypdf import PdfReader

        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    if suffix == ".pptx":
        from pptx import Presentation

        out = []
        for slide in Presentation(str(path)).slides:
            for shape in slide.shapes:
                if shape.has_text_frame:
                    out.append(shape.text_frame.text)
                if getattr(shape, "has_table", False) and shape.has_table:
                    out += [" | ".join(c.text for c in row.cells) for row in shape.table.rows]
            if slide.has_notes_slide:
                out.append(slide.notes_slide.notes_text_frame.text)
        return "\n".join(out)
    if suffix == ".docx":
        import docx

        d = docx.Document(str(path))
        out = [p.text for p in d.paragraphs]
        for table in d.tables:
            out += [" | ".join(c.text for c in row.cells) for row in table.rows]
        return "\n".join(out)
    if suffix == ".xlsx":
        return _xlsx_text(path)
    text = path.read_text(encoding="utf-8")
    if suffix == ".html":
        # visible text plus the data the page renders from (several dashboards fill their tiles from embedded JSON);
        # parsed with an HTML parser, never with regular expressions over tags
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(text, "html.parser")
        code = " ".join(tag.get_text() for tag in soup.find_all("script"))
        for tag in soup.find_all(["script", "style"]):
            tag.decompose()
        visible = soup.get_text(" ")
        # only the data literals of the scripts ("key": value pairs), never the JavaScript code itself
        pairs = re.findall(r'"([A-Za-z_][\w ./()-]*)"\s*:\s*("[^"]*"|-?\d[\d.eE+-]*)', code)
        scripts = "\n".join(f"{k}: {v.strip(chr(34))}" for k, v in pairs)
        return visible + "\n" + scripts
    return text


_REF = re.compile(r"(?:'([^']+)'|([A-Za-z_][\w ]*?))?!?\$?([A-Z]{1,3})\$?(\d+)")


def _xlsx_text(path: Path) -> str:
    """Cell values, formulas, and the computed value of every arithmetic / SUM / cross-sheet formula (the workbooks
    use live formulas, which openpyxl does not calculate). IF/TEXT display formulas are left as written."""
    import ast
    import operator

    import openpyxl
    from openpyxl.utils import column_index_from_string, range_boundaries

    wb = openpyxl.load_workbook(str(path), data_only=False)
    names: dict[str, tuple[str, str]] = {}
    for name, defn in wb.defined_names.items():
        for sheet, ref in defn.destinations:
            names[name] = (sheet, ref.replace("$", ""))
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

    def arith(node):
        if isinstance(node, ast.Expression):
            return arith(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](arith(node.left), arith(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -arith(node.operand)
        raise ValueError("unsupported")

    def value(sheet: str, ref: str, depth: int = 0):
        v = wb[sheet][ref].value
        if isinstance(v, str) and v.startswith("=") and depth < 20:
            return evaluate(sheet, v[1:], depth + 1)
        return v

    def evaluate(sheet: str, formula: str, depth: int = 0):
        def total(m):
            ws_name = m.group(1) or sheet
            lo_c, lo_r, hi_c, hi_r = range_boundaries(m.group(2).replace("$", ""))
            acc = 0.0
            for r in range(lo_r, hi_r + 1):
                for c in range(lo_c, hi_c + 1):
                    v = value(ws_name, f"{openpyxl.utils.get_column_letter(c)}{r}", depth)
                    acc += v if isinstance(v, (int, float)) else 0
            return repr(acc)

        f = re.sub(r"SUM\((?:'([^']+)'!)?([A-Z$]+\d+:[A-Z$]+\d+)\)", total, formula)
        for name, (ws_name, ref) in names.items():
            if re.search(rf"\b{re.escape(name)}\b", f):
                f = re.sub(rf"\b{re.escape(name)}\b", repr(value(ws_name, ref, depth)), f)

        def cell(m):
            ws_name = m.group(1) or sheet
            column_index_from_string(m.group(2))
            return repr(value(ws_name, f"{m.group(2)}{m.group(3)}", depth))

        f = re.sub(r"(?:'([^']+)'!)?\$?([A-Z]{1,3})\$?(\d+)(?![\d(])", cell, f)
        return arith(ast.parse(f, mode="eval"))

    out = []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            vals = []
            for c in row:
                if c.value is None:
                    continue
                vals.append(str(c.value))
                if (
                    isinstance(c.value, str)
                    and c.value.startswith("=")
                    and "IF(" not in c.value
                    and "TEXT(" not in c.value
                ):
                    try:
                        computed = evaluate(ws.title, c.value[1:])
                        vals.append(f"{computed:,.0f}" if abs(computed) >= 1000 else repr(computed))
                        if abs(computed) >= 1000:
                            vals.append(f"${computed:,.0f}")
                    except (
                        Exception
                    ):  # noqa: BLE001 - a formula this small evaluator does not support is just text
                        pass
            if vals:
                out.append(" | ".join(vals))
    return "\n".join(out)


# ------------------------------------------------------------------ number handling
def parse_number(token: str) -> tuple[float, int, str] | None:
    """(value, decimals, unit) for '0.1242', '14.2%', '$4.79M', '3.19x', '2,032,095'."""
    t = token.strip().replace(" ", "")
    unit = ""
    money = t.startswith("$")
    t = t.lstrip("$+")
    if t[-1:] in "%xX":
        unit, t = t[-1].lower(), t[:-1]
    scale = 1.0
    if t[-1:] in "KMB":
        scale = {"K": 1e3, "M": 1e6, "B": 1e9}[t[-1]]
        unit = unit or t[-1]
        t = t[:-1]
    if money:
        unit = "$" + unit
    try:
        value = float(t.replace(",", ""))
    except ValueError:
        return None
    decimals = len(t.split(".")[1]) if "." in t else 0
    if unit.endswith("%"):
        return value / 100.0, decimals + 2, unit
    return value * scale, decimals, unit


def agrees(token: str, truth: float) -> bool:
    """True when the written token is the truth rounded the way it is written."""
    parsed = parse_number(token)
    if parsed is None:
        return False
    value, decimals, unit = parsed
    if unit.endswith(("K", "M", "B")):
        scale = {"K": 1e3, "M": 1e6, "B": 1e9}[unit[-1]]
        d = len(token.split(".")[1].rstrip("KMB% ")) if "." in token else 0
        return round(truth / scale, d) == round(value / scale, d)
    return round(truth, decimals) == round(value, decimals) and (decimals > 0 or truth == int(truth))


@dataclass
class KPI:
    key: str
    label: str  # how the table names it
    truth: float | str
    renders: list[str]  # accepted renderings (MATCH if any appears)
    headline: bool = False
    anchor: str | None = None  # regex; a number written right after it must be a known value of this metric
    allowed: list[float] = field(
        default_factory=list
    )  # other saved values of the same metric (other variants, CV)
    formats: tuple[str, ...] = ("html", "docx", "pptx", "xlsx", "pdf", "card", "readme", "site")
    pack: bool = True  # the section-12 pack (one feed) carries every KPI of its unit


def fmt_money(v: float) -> list[str]:
    out = [f"${v:,.0f}"]
    if v >= 1e6:
        out.append(f"${v / 1e6:.2f}M")
    elif v >= 1e3:
        out += [f"${v / 1e3:.1f}K", f"${v:,.0f}"]
    return out


def fmt_metric(v: float, pct: bool = False) -> list[str]:
    out = [f"{v:.4f}", f"{v:.3f}", repr(v)[:18]]
    if pct:
        out.append(f"{v:.1%}")
    return out


def _load(rel: str) -> dict:
    return json.loads((REPORTS / rel).read_text(encoding="utf-8"))


def kpis_for(bp: str) -> list[KPI]:
    src = _load(f"{FOLDERS['BP6']}/bp6_platform_source_data.json")["bps"]
    if bp in ("BP1", "BP4", "BP5"):
        n = bp.lower()
        li = _load(f"{FOLDERS[bp]}/{n}_notebook3_validation_report_li_medium.json")
        variants = [li]
        hi_path = REPORTS / FOLDERS[bp] / f"{n}_notebook3_validation_report_hi_small.json"
        if hi_path.exists():
            variants.append(json.loads(hi_path.read_text(encoding="utf-8")))
        tm = li["test_metrics"]
        fin = src[bp]["financial"]
        cv = [c["mean_pr_auc"] for v in variants for c in v["stage_b_cv_results"].values()]
        pr_allowed = (
            [v["test_metrics"]["pr_auc"] for v in variants]
            + cv
            + [v["random_baseline_pr_auc"] for v in variants]
        )
        pr_allowed += [v.get("isolation_forest_unsupervised_pr_auc", 0) for v in variants]
        pr_allowed += [
            r.get("test_pr_auc", r.get("pr_auc", 0)) for v in variants for r in v.get("stage_a_ranking", [])
        ]
        return [
            KPI(
                "pr_auc",
                "Test PR-AUC",
                tm["pr_auc"],
                fmt_metric(tm["pr_auc"]),
                True,
                r"(?<!CV )(?<!Baseline )\bPR-AUC\b[^\d\n|]{0,12}?",
                pr_allowed,
            ),
            KPI(
                "precision",
                "Precision",
                tm["precision"],
                fmt_metric(tm["precision"], True),
                False,
                r"\bprecision\b[^\d\n|]{0,12}?",
                [v["test_metrics"]["precision"] for v in variants],
            ),
            KPI(
                "recall",
                "Recall",
                tm["recall"],
                fmt_metric(tm["recall"], True),
                False,
                r"\brecall\b[^\d\n|]{0,12}?",
                [v["test_metrics"]["recall"] for v in variants],
            ),
            KPI("verdict", "Two-gate verdict", li["overall_verdict"], [li["overall_verdict"]], True),
            KPI(
                "fp_savings",
                "FP-reduction savings (ASSUMPTION)",
                fin["fp_dollar_savings"],
                fmt_money(fin["fp_dollar_savings"]),
                formats=("html", "docx", "pptx", "xlsx", "card", "readme"),
            ),
            KPI(
                "hours",
                "Investigator hours (ASSUMPTION)",
                fin["investigator_hours_saved"],
                [f"{fin['investigator_hours_saved']:,}"],
                formats=("html", "docx", "pptx", "xlsx", "card", "readme"),
            ),
            KPI(
                "tp_value",
                "Exposure scenario (ASSUMPTION)",
                fin["tp_dollar_illustrative"],
                fmt_money(fin["tp_dollar_illustrative"]),
                formats=("html", "docx", "pptx", "xlsx", "card", "readme"),
            ),
            KPI(
                "cases",
                "Additional positive examples",
                fin["additional_real_cases_caught"],
                [f"+{fin['additional_real_cases_caught']:,}", f"{fin['additional_real_cases_caught']:,} "],
                formats=("html", "docx", "pptx", "xlsx", "card", "readme"),
            ),
        ]
    if bp == "BP2":
        r = _load(f"{FOLDERS[bp]}/bp2_notebook3_validation_report_li_medium.json")
        fin = src[bp]["financial"]
        f1 = r["test_metrics"]["macro_f1"]
        allowed = [f1, r["before_macro_f1"]] + [c["mean_macro_f1"] for c in r["stage_b_cv_results"].values()]
        allowed += [s.get("test_macro_f1", s.get("macro_f1", 0)) for s in r.get("stage_a_ranking", [])]
        return [
            KPI(
                "macro_f1", "Test macro-F1", f1, fmt_metric(f1), True, r"\bmacro-F1\b[^\d\n|]{0,12}?", allowed
            ),
            KPI(
                "baseline",
                "Single-typology baseline macro-F1",
                r["before_macro_f1"],
                fmt_metric(r["before_macro_f1"]),
                formats=("html", "docx", "pptx", "card", "readme", "site"),
            ),
            KPI("verdict", "Two-gate verdict", r["overall_verdict"], [r["overall_verdict"]], True),
            KPI(
                "auto_typing",
                "Auto-typing savings (ASSUMPTION)",
                fin["auto_typing_efficiency_savings"],
                fmt_money(fin["auto_typing_efficiency_savings"]),
                formats=("html", "docx", "pptx", "xlsx", "card", "readme"),
            ),
            KPI(
                "confirmation",
                "Typology confirmation value (ASSUMPTION)",
                fin["typology_confirmation_value"],
                fmt_money(fin["typology_confirmation_value"]),
                formats=("html", "docx", "pptx", "xlsx", "card", "readme"),
            ),
        ]
    if bp == "BP3":
        r = _load(f"{FOLDERS[bp]}/bp3_notebook3_validation_report_li_medium.json")
        lift = r["test_metrics"]["lift_ratio"]
        bs = r["bootstrap"]
        allowed = [lift, bs["ci95_low"], bs["ci95_high"], bs["bootstrap_mean"]]
        allowed += [s.get("lift_ratio", 0) or 0 for s in r.get("stage_results", []) if isinstance(s, dict)]
        return [
            KPI(
                "lift",
                "Network-lift ratio",
                lift,
                [f"{lift:.2f}x", f"{lift:.4f}", f"{lift:.3f}"],
                True,
                r"\b(?:network-)?lift(?: ratio)?\b[^\d\n|]{0,12}?",
                allowed,
            ),
            KPI(
                "ci_low",
                "Bootstrap 95% CI low",
                bs["ci95_low"],
                [f"{bs['ci95_low']:.2f}x", f"{bs['ci95_low']:.3f}"],
            ),
            KPI(
                "ci_high",
                "Bootstrap 95% CI high",
                bs["ci95_high"],
                [f"{bs['ci95_high']:.2f}x", f"{bs['ci95_high']:.3f}"],
            ),
            KPI("nodes", "Accounts (graph nodes)", r["n_nodes"], [f"{r['n_nodes']:,}"]),
            KPI("edges", "Distinct edges", r["n_distinct_edges"], [f"{r['n_distinct_edges']:,}"]),
            KPI("verdict", "Two-gate verdict", r["overall_verdict"], [r["overall_verdict"]], True),
        ]
    roll = _load(f"{FOLDERS['BP6']}/bp6_notebook3_platform_validation_report.json")["master_rollup"]
    c1, c2 = roll["benefit_category_1_fp_reduction_savings"], roll["benefit_category_2_tp_uplift_value"]
    c3 = roll["benefit_category_3_bp2_typology_lines"]
    pkg = ("html", "docx", "pptx", "xlsx", "pdf", "card")
    return (
        [
            KPI(
                "cat1",
                "FP-reduction savings total (ASSUMPTION)",
                c1["total_usd"],
                fmt_money(c1["total_usd"]),
                True,
            ),
            KPI(
                "cat1_hours",
                "Investigator hours total",
                c1["total_investigator_hours_saved"],
                [f"{c1['total_investigator_hours_saved']:,}"],
                True,
            ),
            KPI(
                "cat1_alerts",
                "Fewer false-positive alerts total",
                c1["total_fewer_fp_alerts"],
                [f"{c1['total_fewer_fp_alerts']:,}"],
                formats=pkg,
            ),
            KPI(
                "cat2",
                "Exposure scenario total (ASSUMPTION)",
                c2["total_usd"],
                fmt_money(c2["total_usd"]),
                True,
            ),
            KPI(
                "cat2_cases",
                "Additional positive examples total",
                c2["total_additional_cases_caught"],
                [f"{c2['total_additional_cases_caught']:,}"],
                True,
            ),
            KPI(
                "cat3_auto",
                "BP2 auto-typing (ASSUMPTION)",
                c3["auto_typing_efficiency_savings_usd"],
                fmt_money(c3["auto_typing_efficiency_savings_usd"]),
                formats=pkg + ("readme", "site"),
            ),
            KPI(
                "cat3_conf",
                "BP2 typology confirmation (ASSUMPTION)",
                c3["typology_confirmation_value_usd"],
                fmt_money(c3["typology_confirmation_value_usd"]),
                formats=pkg + ("readme", "site"),
            ),
            KPI("verdict", "Reconciliation verdict", "PASS", ["PASS"], True),
        ]
        + [
            KPI(
                f"{b.lower()}_fp",
                f"{b} FP-reduction line",
                c1[b.lower()],
                fmt_money(c1[b.lower()]),
                formats=pkg,
            )
            for b in ("BP1", "BP4", "BP5")
        ]
        + [
            KPI(f"{b.lower()}_tp", f"{b} exposure line", c2[b.lower()], fmt_money(c2[b.lower()]), formats=pkg)
            for b in ("BP1", "BP4", "BP5")
        ]
    )


def _gate_counts() -> dict[str, tuple[int, int]]:
    """(met, total) documented gate checks per unit, counted straight from each unit's primary saved report."""
    files = {
        "BP1": "bp1_notebook3_validation_report_li_medium.json",
        "BP2": "bp2_notebook3_validation_report_li_medium.json",
        "BP3": "bp3_notebook3_validation_report_li_medium.json",
        "BP4": "bp4_notebook3_validation_report_li_medium.json",
        "BP5": "bp5_notebook3_validation_report_li_medium.json",
        "BP6": "bp6_notebook3_platform_validation_report.json",
    }
    out = {}
    for bp, name in files.items():
        r = _load(f"{FOLDERS[bp]}/{name}")
        checks: dict = {}
        for k, v in r.items():
            if k.startswith(("gate1_", "gate2_")) and isinstance(v, dict) and k.endswith("_checks"):
                checks.update(v)
        out[bp] = (sum(bool(x) for x in checks.values()), len(checks))
    return out


def kpis_rollup() -> list[KPI]:
    """The executive roll-up's KPIs, with the truth taken from each unit's own saved results."""
    roll = _load(f"{FOLDERS['BP6']}/bp6_notebook3_platform_validation_report.json")["master_rollup"]
    gates = _gate_counts()
    met, total = sum(m for m, _ in gates.values()), sum(t for _, t in gates.values())
    pr = {bp: kpis_for(bp)[0] for bp in ("BP1", "BP4", "BP5")}
    allowed = sorted({a for k in pr.values() for a in [k.truth] + k.allowed if isinstance(a, (int, float))})
    f1, lift = kpis_for("BP2")[0], kpis_for("BP3")[0]
    c1, c2 = roll["benefit_category_1_fp_reduction_savings"], roll["benefit_category_2_tp_uplift_value"]
    out = [
        KPI("criteria", "Documented gate checks met", f"{met} of {total}", [f"{met} of {total}"], True),
        KPI("verdicts", "Unit verdicts PASS", "6 of 6", ["6 of 6"], True),
    ]
    for bp, k in pr.items():
        out.append(KPI(f"{bp}_pr", f"{bp} test PR-AUC", k.truth, k.renders, True, k.anchor, allowed))
    out.append(KPI("BP2_f1", "BP2 test macro-F1", f1.truth, f1.renders, True, f1.anchor, f1.allowed))
    out.append(
        KPI("BP3_lift", "BP3 network-lift ratio", lift.truth, lift.renders, True, lift.anchor, lift.allowed)
    )
    out.append(
        KPI(
            "cat1",
            "FP-reduction savings total (ASSUMPTION)",
            c1["total_usd"],
            fmt_money(c1["total_usd"]),
            True,
        )
    )
    out.append(
        KPI("cat2", "Exposure scenario total (ASSUMPTION)", c2["total_usd"], fmt_money(c2["total_usd"]), True)
    )
    return out


def pack_checks() -> list[tuple[str, bool, str]]:
    """Every format of a unit's pack carries one and the same feed hash, equal to the feed saved in artifacts/;
    the roll-up's per-unit figures equal each unit's own saved results."""
    out = []
    for unit, folder in PACK.items():
        art = ROOT / folder / "artifacts"
        if unit == "ROLLUP":
            feed_hash = json.loads((art / "99_Executive_Rollup_summary.json").read_text(encoding="utf-8"))[
                "feed_sha256"
            ]
        else:
            feed_hash = json.loads((art / f"{unit}_report_feed.json").read_text(encoding="utf-8"))[
                "feed_sha256"
            ]
        docs = pack_documents(unit)
        for kind in PACK_KINDS:
            found = set(re.findall(r"Same truth:?\s*(?:feed SHA-256\s*)?([0-9a-f]{16})", docs.get(kind, "")))
            out.append(
                (
                    f"{unit} {kind} carries only the feed hash {feed_hash[:16]}",
                    found == {feed_hash[:16]},
                    ", ".join(sorted(found)) or "no stamp",
                )
            )
    gates = _gate_counts()
    roll_dir = ROOT / PACK["ROLLUP"] / "artifacts"
    truth = {bp: kpis_for(bp)[0].truth for bp in ("BP1", "BP2", "BP3", "BP4", "BP5")}
    truth["BP6"] = "PASS"
    for bp in FOLDERS:
        rec = json.loads((roll_dir / f"{bp}_rollup.json").read_text(encoding="utf-8"))
        out.append(
            (
                f"roll-up {bp} headline == unit's saved result",
                rec["headline_raw"] == truth[bp],
                str(rec["headline_raw"]),
            )
        )
        out.append(
            (
                f"roll-up {bp} gate checks == unit's saved report",
                (rec["criteria_met"], rec["criteria_total"]) == gates[bp],
                f"{rec['criteria_met']}/{rec['criteria_total']} vs {gates[bp]}",
            )
        )
        own = json.loads(
            (ROOT / PACK[bp] / "artifacts" / f"{bp}_report_feed.json").read_text(encoding="utf-8")
        )
        out.append((f"roll-up {bp} feed hash == unit feed", rec["feed_sha256"] == own["feed_sha256"], ""))
    summ = json.loads((roll_dir / "99_Executive_Rollup_summary.json").read_text(encoding="utf-8"))
    met, total = sum(m for m, _ in gates.values()), sum(t for _, t in gates.values())
    out.append(
        (
            "roll-up total gate checks == sum of units",
            (summ["criteria_met"], summ["criteria_total"]) == (met, total),
            "",
        )
    )
    return out


# ------------------------------------------------------------------ documents per BP
def pack_documents(unit: str) -> dict[str, str]:
    """The unit's section-12 report pack (one feed -> every format)."""
    docs: dict[str, str] = {}
    base = ROOT / PACK[unit] / "reports"
    for kind, sub in PACK_DIRS.items():
        files = sorted((base / sub).glob("*")) if (base / sub).is_dir() else []
        files = [f for f in files if f.suffix.lower() in (".html", ".docx", ".pptx", ".xlsx", ".pdf")]
        if files:
            docs[kind] = extract(files[0])
    return docs


def documents(bp: str) -> dict[str, str]:
    if bp == "ROLLUP":
        return pack_documents(bp)
    folder = REPORTS / FOLDERS[bp]
    docs: dict[str, str] = pack_documents(bp)
    for f in sorted((folder / "executive_package").glob("*")):
        kind = f.suffix.lstrip(".").lower()
        if kind in ("html", "docx", "pptx", "xlsx", "pdf") and not f.name.startswith("_"):
            docs[kind] = extract(f)
    for card in ("MODEL_CARD.md", "RULE_CARD.md", "PLATFORM_CARD.md"):
        if (folder / card).exists():
            docs["card"] = (folder / card).read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    num = bp[-1]
    heading = "### [00 -- Executive Rollup Summary]" if bp == "BP6" else f"### [BP{num} --"
    section = ""
    if heading in readme:
        start = readme.index(heading)
        nxt = readme.find("\n### ", start + 5)
        section = readme[start : nxt if nxt > 0 else len(readme)]
    block = "\n".join(
        line
        for line in readme.splitlines()
        if line.startswith("|")
        and (f"BP{num}" in line or (bp == "BP6" and ("ASSUMPTION" in line or "BP6" in line)))
    )
    docs["readme"] = section + "\n" + block
    site = ROOT / "site" / "index.html"
    if site.exists():
        from bs4 import BeautifulSoup

        tiles = [
            t.get_text(" ")
            for t in BeautifulSoup(site.read_text(encoding="utf-8"), "html.parser").select("div.kpi")
        ]
        docs["site"] = " ".join(t for t in tiles if f"BP{num}" in t or (bp == "BP6" and "ASSUMPTION" in t))
    return docs


def check_kpi(kpi: KPI, text: str) -> tuple[str, list[str]]:
    hits = []
    if kpi.anchor:
        allowed = [kpi.truth] + kpi.allowed
        for m in re.finditer(kpi.anchor + f"({NUM})(?![\\w-])", text, flags=re.I):
            token = m.group(1).strip()
            if not any(agrees(token, float(a)) for a in allowed if isinstance(a, (int, float))):
                ctx = text[max(0, m.start() - 30) : m.end() + 10].replace("\n", " ")
                hits.append(f"'{token}' in \"...{ctx}...\"")
    if hits:
        return "CONFLICT", hits
    if any(r in text for r in kpi.renders):
        return "MATCH", []
    if isinstance(kpi.truth, (int, float)):
        for token in re.findall(NUM, text):
            if len(re.sub(r"\D", "", token)) >= 3 and agrees(token, float(kpi.truth)):
                return "MATCH", []
    return "MISSING", []


def rollup_checks() -> list[tuple[str, bool, str]]:
    """BP6's per-BP figures equal each BP's own saved results; the totals add up."""
    src = _load(f"{FOLDERS['BP6']}/bp6_platform_source_data.json")
    roll = _load(f"{FOLDERS['BP6']}/bp6_notebook3_platform_validation_report.json")["master_rollup"]
    out = []
    for bp in ("BP1", "BP4", "BP5"):
        own = _load(f"{FOLDERS[bp]}/{bp.lower()}_notebook3_validation_report_li_medium.json")
        rolled = src["bps"][bp]["variants"]["LI-Medium"]
        for k in ("pr_auc", "precision", "recall"):
            out.append(
                (
                    f"{bp} {k} (rollup == BP)",
                    rolled["test_metrics"][k] == own["test_metrics"][k],
                    f"{rolled['test_metrics'][k]} vs {own['test_metrics'][k]}",
                )
            )
        out.append((f"{bp} threshold (rollup == BP)", rolled["threshold"] == own["selected_threshold"], ""))
        out.append(
            (
                f"{bp} verdict (rollup == BP)",
                roll["all_bps_verdict_summary"][bp] == own["overall_verdict"],
                "",
            )
        )
        card = (REPORTS / FOLDERS[bp] / "MODEL_CARD.md").read_text(encoding="utf-8")
        fin = src["bps"][bp]["financial"]
        out.append(
            (
                f"{bp} FP savings in rollup appear in the BP's own model card",
                f"${fin['fp_dollar_savings']:,}" in card,
                f"${fin['fp_dollar_savings']:,}",
            )
        )
        out.append(
            (
                f"{bp} exposure scenario in rollup appears in the BP's own model card",
                f"${fin['tp_dollar_illustrative']:,}" in card,
                f"${fin['tp_dollar_illustrative']:,}",
            )
        )
    own2 = _load(f"{FOLDERS['BP2']}/bp2_notebook3_validation_report_li_medium.json")
    out.append(
        (
            "BP2 macro-F1 (rollup == BP)",
            src["bps"]["BP2"]["variants"]["LI-Medium"]["test_metrics"]["macro_f1"]
            == own2["test_metrics"]["macro_f1"],
            "",
        )
    )
    own3 = _load(f"{FOLDERS['BP3']}/bp3_notebook3_validation_report_li_medium.json")
    out.append(
        (
            "BP3 lift (rollup == BP)",
            src["bps"]["BP3"]["variants"]["LI-Medium"]["test_metrics"]["lift_ratio"]
            == own3["test_metrics"]["lift_ratio"],
            "",
        )
    )
    out.append(
        (
            "BP3 graph size (rollup == BP)",
            roll["portfolio_scale"]["bp3_n_nodes"] == own3["n_nodes"]
            and roll["portfolio_scale"]["bp3_n_edges"] == own3["n_distinct_edges"],
            "",
        )
    )
    for b in ("BP2", "BP3"):
        own = own2 if b == "BP2" else own3
        out.append(
            (f"{b} verdict (rollup == BP)", roll["all_bps_verdict_summary"][b] == own["overall_verdict"], "")
        )
    c1, c2 = roll["benefit_category_1_fp_reduction_savings"], roll["benefit_category_2_tp_uplift_value"]
    out.append(("Category 1 total = BP1+BP4+BP5", c1["total_usd"] == c1["bp1"] + c1["bp4"] + c1["bp5"], ""))
    out.append(("Category 2 total = BP1+BP4+BP5", c2["total_usd"] == c2["bp1"] + c2["bp4"] + c2["bp5"], ""))
    hours = sum(src["bps"][b]["financial"]["investigator_hours_saved"] for b in ("BP1", "BP4", "BP5"))
    out.append(("Category 1 hours = sum of BP hours", c1["total_investigator_hours_saved"] == hours, ""))
    cases = sum(src["bps"][b]["financial"]["additional_real_cases_caught"] for b in ("BP1", "BP4", "BP5"))
    out.append(("Category 2 cases = sum of BP cases", c2["total_additional_cases_caught"] == cases, ""))
    return out


def run() -> tuple[str, int, dict]:
    lines = [
        "# Cross-format consistency report",
        "",
        "Generated by `scripts/check_report_consistency.py` from the saved results (source of truth). "
        "MATCH = value present as the reports format it; MISSING = not present; CONFLICT = a different number "
        "written next to the KPI's label. Headline KPIs (H) must not be MISSING from the BP's own executive "
        "package; nothing may CONFLICT.",
        "",
    ]
    failures = 0
    summary: dict[str, dict[str, int]] = {}
    details: list[str] = []
    for bp in list(FOLDERS) + ["ROLLUP"]:
        docs = documents(bp)
        kpis = kpis_rollup() if bp == "ROLLUP" else kpis_for(bp)
        kinds = [k for k in ALL_KINDS if k in docs]
        lines += [
            f"## {bp}",
            "",
            "| KPI | Saved value | " + " | ".join(kinds) + " |",
            "|---|---|" + "---|" * len(kinds),
        ]
        counts = {"MATCH": 0, "MISSING": 0, "CONFLICT": 0}
        for kpi in kpis:
            cells = []
            for kind in kinds:
                if (kind not in kpi.formats) and not (kind in PACK_KINDS and kpi.pack):
                    cells.append("-")
                    continue
                status, hits = check_kpi(kpi, docs[kind])
                counts[status] += 1
                package = kind in ("html", "docx", "pptx", "xlsx", "pdf", "card") + PACK_KINDS
                if status == "CONFLICT" or (status == "MISSING" and kpi.headline and package):
                    failures += 1
                    details += [f"- **{bp} {kpi.label} / {kind}: {status}** {h}" for h in (hits or [""])]
                cells.append(status)
            shown = kpi.renders[0] if kpi.renders else kpi.truth
            lines.append(
                f"| {kpi.label}{' (H)' if kpi.headline else ''} | {shown} | " + " | ".join(cells) + " |"
            )
        summary[bp] = counts
        lines.append("")
    lines += [
        "## Roll-up reconciliation and same-truth stamps (BP6, executive roll-up and every pack)",
        "",
        "| Check | Result |",
        "|---|---|",
    ]
    for name, ok, note in rollup_checks() + pack_checks():
        lines.append(f"| {name} | {'PASS' if ok else 'FAIL ' + note} |")
        if not ok:
            failures += 1
            details.append(f"- **rollup: {name}** {note}")
    lines += ["", "## Summary", "", "| BP | MATCH | MISSING | CONFLICT |", "|---|---|---|---|"]
    lines += [f"| {bp} | {c['MATCH']} | {c['MISSING']} | {c['CONFLICT']} |" for bp, c in summary.items()]
    if details:
        lines += ["", "## Failures", ""] + details
    lines.append("")
    return "\n".join(lines), failures, summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--output", default=str(OUT))
    a = ap.parse_args()
    report, failures, summary = run()
    Path(a.output).write_text(report, encoding="utf-8")
    if not a.quiet:
        for bp, c in summary.items():
            print(f"{bp}: {c['MATCH']} match, {c['MISSING']} missing, {c['CONFLICT']} conflict")
    print(f"{'OK' if not failures else f'{failures} FAILURE(S)'} - details in {a.output}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
