"""Build every unit's report pack (BP1-BP6) and the executive roll-up from the saved results.

One feed per unit (src/aml_riskiq/reporting/unit_feeds.py, reading only that unit's saved results) renders Word,
Excel, PowerPoint, PDF, interactive HTML and a Power BI pack (placeholder .pbix + CSV tables + build guide) through
src/aml_riskiq/reporting/exec_report.py (vendored from Corporate Credit RiskIQ). Every format carries the feed's
SHA-256 "same truth" stamp. The roll-up reads only the per-unit <unit>_rollup.json feeds it writes first.

Also writes the per-unit folder layout (README, config/ policy, artifacts/, docs/ unit card, models/ and notebooks/
pointers, reports/README.md with live links) and the roll-up summary JSON.

    python scripts/build_report_pack.py            # write everything (charts and binary reports included)
    python scripts/build_report_pack.py --check    # CI: text outputs current, every binary report stamped with its feed hash
    python scripts/build_report_pack.py --units BP1,BP3
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml_riskiq.reporting import exec_report as er  # noqa: E402
from aml_riskiq.reporting import unit_feeds as uf  # noqa: E402

FORMAT_DIRS = {"word": "docx", "excel": "xlsx", "powerpoint": "pptx", "pdf": "pdf", "html": "html"}
LABELS = {
    "html": "Interactive HTML",
    "pdf": "PDF",
    "word": "Word",
    "excel": "Excel",
    "powerpoint": "PowerPoint",
    "powerbi": "Power BI pack (placeholder .pbix)",
}


def unit_dir(code: str) -> Path:
    return ROOT / (uf.ROLLUP_FOLDER if code == "ROLLUP" else uf.BY_CODE[code].folder)


def report_name(code: str) -> str:
    return "Executive_Rollup_Report" if code == "ROLLUP" else f"{code}_Executive_Report"


def pages_dir(code: str) -> str:
    return f"reports/{code}"


def outputs(code: str) -> dict:
    rep = unit_dir(code) / "reports"
    name = report_name(code)
    return {
        "word": rep / "word" / f"{name}.docx",
        "excel": rep / "excel" / f"{name}.xlsx",
        "pptx": rep / "powerpoint" / f"{name}.pptx",
        "pdf": rep / "pdf" / f"{name}.pdf",
        "html": rep / "html" / f"{name}.html",
        "powerbi_dir": rep / "powerbi",
        "pbix_name": f"{code}_Power_BI_Dashboard.pbix",
    }


# ------------------------------------------------------------------------------------------- charts (PNG)
def render_charts(feed: dict, charts_dir: Path) -> dict[str, Path]:
    """One PNG per chart spec, drawn once from the feed's own tables (WARP: rendered once, reused by every format)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    charts_dir.mkdir(parents=True, exist_ok=True)
    pal = [uf.ROSE, uf.FUCHSIA, uf.TEAL, uf.AMBER]
    out = {}
    plt.rcParams["font.family"] = ["DejaVu Sans"]
    for spec in feed.get("chart_specs", []):
        df = feed["tables"][spec["table"]]["df"]
        cats = [str(c) for c in df[spec["x"]]]
        fig, ax = plt.subplots(figsize=(8.5, 4.8), dpi=110)
        n = len(spec["ys"])
        if spec["type"] == "line":
            for j, y in enumerate(spec["ys"]):
                ax.plot(cats, df[y].astype(float), marker="o", color=pal[j % 4], label=y, lw=2)
        elif spec["type"] == "hbar":
            ax.barh(cats[::-1], df[spec["ys"][0]].astype(float).tolist()[::-1], color=pal[0])
        else:
            w = 0.8 / n
            for j, y in enumerate(spec["ys"]):
                ax.bar(
                    [i + (j - (n - 1) / 2) * w for i in range(len(cats))],
                    df[y].astype(float),
                    w,
                    color=pal[j % 4],
                    label=y,
                )
            ax.set_xticks(range(len(cats)))
            ax.set_xticklabels(
                cats, rotation=20 if len(cats) > 4 else 0, ha="right" if len(cats) > 4 else "center"
            )
        if n > 1:
            ax.legend(frameon=False)
        ax.set_title(spec["title"], color=uf.INK, fontsize=12, fontweight="bold", loc="left")
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.grid(axis="x" if spec["type"] == "hbar" else "y", color="#eadfe6")
        ax.set_axisbelow(True)
        fig.text(
            0.01,
            0.01,
            "Source: the unit's saved results (synthetic IBM AML data)",
            fontsize=7.5,
            color="#6b6070",
        )
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        p = charts_dir / f"{feed['code']}_{spec['file']}"
        fig.savefig(p, metadata={"Software": None})
        plt.close(fig)
        out[spec["file"]] = p
    return out


def finish_feed(feed: dict, charts: dict[str, Path]) -> dict:
    """Attach chart paths, the HTML payload and the Power BI guide to a feed."""
    for sec in feed["sections"]:
        sec["charts"] = [str(charts[c]) for c in sec.get("charts", []) if c in charts]
    feed["html"] = uf._html(
        feed,
        [
            {
                "title": s["title"],
                "sub": "From the saved results",
                "type": s["type"],
                "table": s["table"],
                "x": s["x"],
                "ys": s["ys"],
            }
            for s in feed.get("chart_specs", [])
        ],
        feed.get("live", []),
        feed.get("filter"),
    )
    if feed.get("recommendations"):
        feed["html"]["recommendations"] = feed["recommendations"]
    feed["powerbi_guide"] = (
        f"# {feed['code']} - Power BI build guide\n\n"
        f"`{feed['code']}_Power_BI_Dashboard.pbix` is an **empty placeholder file**: open Power BI Desktop, build the "
        "report from the CSV tables in `data/` as below, and save it over the placeholder. No Power BI visual has been "
        "built or tested in this repository.\n\n"
        "## Tables (star schema)\n"
        f"- `{feed['code']}_kpis.csv` - one row per headline indicator (fact table for the KPI cards).\n"
        + "".join(f"- `{feed['code']}_{k}.csv` - {t['title']}.\n" for k, t in feed["tables"].items())
        + "\n## Pages\n1. Overview - KPI cards from the kpis table, verdict text, the criteria table.\n"
        "2. Detail - one visual per table above; slicer on `variant` where the column exists.\n"
    )
    return feed


def feed_json(feed: dict, digest: str) -> dict:
    """The machine-readable feed saved in the unit's artifacts/ folder (what every format was rendered from)."""
    return {
        "code": feed["code"],
        "title": feed["title"],
        "verdict": feed["verdict"],
        "headline": feed["headline"],
        "feed_sha256": digest,
        "kpis": feed["kpis"],
        "sections": [{"title": s["title"], "bullets": s["bullets"]} for s in feed["sections"]],
        "tables": {
            k: {"title": t["title"], "rows": json.loads(t["df"].to_json(orient="records"))}
            for k, t in feed["tables"].items()
        },
        "assumptions": feed["assumptions"],
    }


# ------------------------------------------------------------------------------------------- folder texts
def live_links(code: str) -> list[tuple[str, str, str]]:
    """(format key, label, url) for every published report of a unit."""
    name, base = report_name(code), f"{uf.PAGES}/{pages_dir(code)}"
    return [
        ("html", LABELS["html"], f"{base}/{name}.html"),
        ("pdf", LABELS["pdf"], f"{base}/{name}.pdf"),
        ("word", LABELS["word"], f"{base}/{name}.docx"),
        ("excel", LABELS["excel"], f"{base}/{name}.xlsx"),
        ("powerpoint", LABELS["powerpoint"], f"{base}/{name}.pptx"),
        ("powerbi", LABELS["powerbi"], f"{base}/{code}_Power_BI_Dashboard.pbix"),
    ]


def reports_readme(code: str, title: str) -> str:
    name = report_name(code)
    rel = {
        "html": f"html/{name}.html",
        "pdf": f"pdf/{name}.pdf",
        "word": f"word/{name}.docx",
        "excel": f"excel/{name}.xlsx",
        "powerpoint": f"powerpoint/{name}.pptx",
        "powerbi": f"powerbi/{code}_Power_BI_Dashboard.pbix",
    }
    links = live_links(code)
    lines = [
        f"# {title} - reports",
        "",
        f"**[Open the live interactive report]({links[0][2]})**  ",
        "GitHub shows HTML files as source code, so open the live report from the link above.",
        "",
        "| Format | File in this repository | On the live site |",
        "|---|---|---|",
    ]
    for key, label, url in links:
        act = "open" if key in ("html", "pdf") else "download"
        lines.append(f"| {label} | [{rel[key]}]({rel[key]}) | [{act}]({url}) |")
    lines += [
        "",
        "All formats come from one report feed and show the same numbers; each carries the feed's SHA-256 "
        '("Same truth" line). Charts are in `charts/`; the Power BI `.pbix` is an empty placeholder - build it in Power BI '
        "Desktop from `powerbi/data/` with the guide in `powerbi/`.",
        "",
        "Regenerate: `python scripts/build_report_pack.py`.",
        "",
    ]
    return "\n".join(lines)


def policy_json(root: Path, u: uf.Unit, crit) -> dict:
    p = crit[crit["variant"] == uf.primary_variant(u)]
    return {
        "unit": u.code,
        "title": u.title,
        "status": "documented thresholds - written in the unit's notebook 3 before the test split was scored; not a "
        "separately frozen policy file",
        "primary_variant": uf.primary_variant(u),
        "random_seed": 42,
        "criteria": [
            {"gate": r.gate, "criterion": r.criterion, "threshold": r.threshold, "source": r.source}
            for r in p.itertuples()
        ],
        "source_of_truth": [f"reports/{u.legacy}/"],
    }


def unit_readme(u: uf.Unit, feed: dict, rec: dict) -> str:
    links = live_links(u.code)
    lines = [
        f"# {u.code} - {u.title}",
        "",
        f"**Question.** {u.question}",
        "",
        f"**Status: {feed['verdict']}.** {feed['headline']}",
        "",
        "## Headline indicators",
        "",
        "| Indicator | Value | Note |",
        "|---|---|---|",
    ]
    lines += [f"| {k['label']} | **{k['value']}** | {k.get('note', '')} |" for k in feed["kpis"]]
    lines += [
        "",
        "## Live reports",
        "",
        " · ".join(f"[{label}]({url})" for _k, label, url in links),
        "",
        "## Folder layout (mapping to the original paths, which keep working)",
        "",
        "| Folder | Contents |",
        "|---|---|",
        f"| `config/` | `{u.code.lower()}_policy.json` - the documented gate thresholds |",
        f"| `artifacts/` | `{u.code}_report_feed.json` (the feed every format is rendered from) and `{u.code}_criteria.csv`; the saved "
        f"results themselves stay in [`reports/{u.legacy}/`](../reports/{u.legacy}/) |",
        f"| `docs/` | `{u.code}_unit_card.md`; the full card is [`reports/{u.legacy}/{u.card}`](../reports/{u.legacy}/{u.card}) |",
        f"| `models/` | pointer to [`models/{u.legacy}/`](../models/{u.legacy}/) |",
        f"| `notebooks/` | pointer to [`notebooks/{u.legacy}/`](../notebooks/{u.legacy}/) |",
        "| `reports/` | `word/ excel/ powerpoint/ pdf/ html/ powerbi/ charts/` - this unit's report pack |",
        "",
        f"Feed SHA-256: `{rec['feed_sha256']}`",
        "",
    ]
    return "\n".join(lines)


def unit_card(u: uf.Unit, feed: dict, crit) -> str:
    p = crit[crit["variant"] == uf.primary_variant(u)]
    lines = [
        f"# {u.code} unit card",
        "",
        f"{feed['headline']}",
        "",
        "## Documented gate checks",
        "",
        "| Gate | Criterion | Threshold | Observed | Result |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {r.gate} | `{r.criterion}` | {r.threshold} | {r.observed} | {r.result} |" for r in p.itertuples()
    ]
    lines += ["", f"Full card: [`reports/{u.legacy}/{u.card}`](../../reports/{u.legacy}/{u.card}).", ""]
    return "\n".join(lines)


def pointer(kind: str, u: uf.Unit, root: Path) -> str:
    target = root / kind / u.legacy
    files = (
        sorted(f.name for f in target.iterdir() if f.is_file() and f.name != ".gitkeep")
        if target.is_dir()
        else []
    )
    lines = [
        f"# {u.code} {kind}",
        "",
        f"The {kind} of this unit live in [`{kind}/{u.legacy}/`](../../{kind}/{u.legacy}/) "
        "(kept there so services, Dockerfiles, tests and notebooks keep their paths).",
        "",
    ]
    lines += [f"- `{f}`" for f in files]
    if kind == "models" and u.code == "BP6":
        lines += ["", "BP6 is a pure roll-up: it has no model artifact."]
    return "\n".join(lines) + "\n"


def rollup_readme(summary: dict, records: list[dict]) -> str:
    links = live_links("ROLLUP")
    lines = [
        "# 99 - Executive roll-up",
        "",
        f"**{summary['units_pass']} of {summary['units']} units PASS - {summary['criteria_met']} of {summary['criteria_total']} "
        "documented gate checks met.** Read only from the per-unit roll-up feeds in `artifacts/`, each written from that "
        "unit's saved results by `scripts/build_report_pack.py`, so every figure equals the unit's own report.",
        "",
        "| Unit | Headline | Verdict | Gate checks | Feed |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {r['unit']} {r['title']} | {r['headline_label']} **{r['headline_value']}** | {r['verdict']} | "
        f"{r['criteria_met']} of {r['criteria_total']} | `{r['feed_sha256'][:16]}` |"
        for r in records
    ]
    lines += [
        "",
        "Live reports: " + " · ".join(f"[{label}]({url})" for _k, label, url in links),
        "",
        "Folders: `artifacts/` (BP1-BP6 `_rollup.json` + `99_Executive_Rollup_summary.json`), `notebooks/` (the roll-up "
        "script), `reports/` (all formats).",
        "",
    ]
    return "\n".join(lines)


# ------------------------------------------------------------------------------------------- build
def text_outputs(root: Path, codes: list[str]) -> tuple[dict[Path, str], list[dict], dict]:
    """Every JSON / CSV / Markdown output (deterministic) plus the feeds (for rendering)."""
    texts: dict[Path, str] = {}
    feeds: list[dict] = []
    records: list[dict] = []
    for code in [u.code for u in uf.UNITS]:
        u = uf.BY_CODE[code]
        feed = uf.unit_feed(root, code)
        digest = er.feed_hash(feed)
        rec = uf.rollup_record(feed, digest)
        records.append(rec)
        if code not in codes:
            continue
        crit = uf.criteria(root, u)
        d = unit_dir(code)
        texts[d / "artifacts" / f"{code}_report_feed.json"] = (
            json.dumps(feed_json(feed, digest), indent=1) + "\n"
        )
        texts[d / "artifacts" / f"{code}_criteria.csv"] = crit.to_csv(index=False)
        texts[d / "config" / f"{code.lower()}_policy.json"] = (
            json.dumps(policy_json(root, u, crit), indent=1) + "\n"
        )
        texts[d / "README.md"] = unit_readme(u, feed, rec)
        texts[d / "docs" / f"{code}_unit_card.md"] = unit_card(u, feed, crit)
        texts[d / "models" / "README.md"] = pointer("models", u, root)
        texts[d / "notebooks" / "README.md"] = pointer("notebooks", u, root)
        texts[d / "reports" / "README.md"] = reports_readme(code, f"{code} - {u.title}")
        feeds.append(feed)
    roll_dir = ROOT / uf.ROLLUP_FOLDER
    for rec in records:
        texts[roll_dir / "artifacts" / f"{rec['unit']}_rollup.json"] = json.dumps(rec, indent=1) + "\n"
    rfeed = uf.feed_rollup(records)
    summary = {
        **rfeed["summary"],
        "feed_sha256": er.feed_hash(rfeed),
        "units_detail": [
            {
                k: r[k]
                for k in (
                    "unit",
                    "headline_label",
                    "headline_value",
                    "verdict",
                    "criteria_met",
                    "criteria_total",
                    "feed_sha256",
                )
            }
            for r in records
        ],
        "criteria_label": "documented thresholds (gate checks written in each unit's notebook 3), not pre-frozen criteria",
    }
    texts[roll_dir / "artifacts" / "99_Executive_Rollup_summary.json"] = json.dumps(summary, indent=1) + "\n"
    texts[roll_dir / "README.md"] = rollup_readme(summary, records)
    texts[roll_dir / "reports" / "README.md"] = reports_readme("ROLLUP", "Executive roll-up")
    if "ROLLUP" in codes:
        feeds.append(rfeed)
    return texts, feeds, summary


def render(feed: dict) -> dict:
    code = feed["code"]
    charts = render_charts(feed, unit_dir(code) / "reports" / "charts")
    feed = finish_feed(feed, charts)
    out = outputs(code)
    for k in ("word", "excel", "pptx", "pdf", "html"):
        out[k].parent.mkdir(parents=True, exist_ok=True)
    charts_x = feed.get("excel_charts")
    return er.build_all(feed, out, None, charts_x)


def stamped(path: Path, digest: str) -> bool:
    """True when a written report carries the feed's same-truth stamp (first 16 hex characters of the hash)."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from check_report_consistency import extract  # noqa: E402

    return digest[:16] in extract(path)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--units", default="BP1,BP2,BP3,BP4,BP5,BP6,ROLLUP")
    a = ap.parse_args()
    codes = [c.strip().upper() for c in a.units.split(",") if c.strip()]
    texts, feeds, summary = text_outputs(ROOT, codes)
    if a.check:
        stale = [p for p, t in texts.items() if not p.exists() or p.read_text(encoding="utf-8") != t]
        unstamped = []
        for feed in feeds:
            digest = er.feed_hash(feed)
            out = outputs(feed["code"])
            for k in ("word", "excel", "pptx", "pdf", "html"):
                if not out[k].exists() or not stamped(out[k], digest):
                    unstamped.append(str(out[k].relative_to(ROOT)))
            guide = out["powerbi_dir"] / f"{feed['code']}_PowerBI_build_guide.md"
            if not guide.exists() or digest not in guide.read_text(encoding="utf-8"):
                unstamped.append(str(guide.relative_to(ROOT)))
        if stale or unstamped:
            print("out of date:", ", ".join(str(p.relative_to(ROOT)) for p in stale) or "-")
            print("not stamped with the current feed hash:", ", ".join(unstamped) or "-")
            print("run: python scripts/build_report_pack.py")
            return 1
        print(
            f"report pack current: {len(texts)} text files, {len(feeds)} units x 6 formats stamped "
            f"({summary['criteria_met']} of {summary['criteria_total']} documented gate checks met)"
        )
        return 0
    for p, t in texts.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t, encoding="utf-8")
    for feed in feeds:
        paths = render(feed)
        print(
            f"{feed['code']}: {len([k for k in paths if k != 'feed_sha256'])} files, feed {paths['feed_sha256'][:16]}"
        )
    print(
        f"wrote {len(texts)} text files; {summary['criteria_met']} of {summary['criteria_total']} documented gate checks met"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
