"""Section 12 report pack: one feed per unit renders every format with the same truth;
the roll-up equals the units."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from aml_riskiq.reporting import exec_report as er  # noqa: E402
from aml_riskiq.reporting import unit_feeds as uf  # noqa: E402


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


pack = _load("build_report_pack")
crc = _load("check_report_consistency")
gov = _load("build_governance")


@pytest.mark.parametrize("code", ["BP3", "ROLLUP"])
def test_every_format_is_written_and_carries_the_same_hash(tmp_path, code):
    if code == "ROLLUP":
        records = [
            uf.rollup_record(f, er.feed_hash(f)) for f in (uf.unit_feed(ROOT, u.code) for u in uf.UNITS)
        ]
        feed = uf.feed_rollup(records)
    else:
        feed = uf.unit_feed(ROOT, code)
    digest = er.feed_hash(feed)
    feed = pack.finish_feed(feed, pack.render_charts(feed, tmp_path / "charts"))
    out = {
        "word": tmp_path / "r.docx",
        "excel": tmp_path / "r.xlsx",
        "pptx": tmp_path / "r.pptx",
        "pdf": tmp_path / "r.pdf",
        "html": tmp_path / "r.html",
        "powerbi_dir": tmp_path / "powerbi",
        "pbix_name": "x.pbix",
    }
    paths = er.build_all(feed, out, None, feed.get("excel_charts"))
    assert paths["feed_sha256"] == digest
    for key in ("word", "excel", "pptx", "pdf", "html"):
        assert out[key].stat().st_size > 0
        found = set(
            crc.re.findall(r"Same truth:?\s*(?:feed SHA-256\s*)?([0-9a-f]{16})", crc.extract(out[key]))
        )
        assert found == {digest[:16]}, key
    assert (out["powerbi_dir"] / "x.pbix").exists()
    assert digest in (out["powerbi_dir"] / f"{feed['code']}_PowerBI_build_guide.md").read_text(
        encoding="utf-8"
    )
    kpis = (out["powerbi_dir"] / "data" / f"{feed['code']}_kpis.csv").read_text(encoding="utf-8")
    assert digest in kpis


def test_feed_hash_depends_on_numbers_not_on_chart_paths():
    feed = uf.unit_feed(ROOT, "BP1")
    h = er.feed_hash(feed)
    moved = dict(feed, sections=[dict(s, charts=["/elsewhere/x.png"]) for s in feed["sections"]])
    assert er.feed_hash(moved) == h
    changed = dict(feed, kpis=[dict(feed["kpis"][0], value="0.9999")] + feed["kpis"][1:])
    assert er.feed_hash(changed) != h


def test_rollup_equals_each_unit():
    records = [uf.rollup_record(f, er.feed_hash(f)) for f in (uf.unit_feed(ROOT, u.code) for u in uf.UNITS)]
    roll = uf.feed_rollup(records)
    by = {r["unit"]: r for r in records}
    tables = roll["tables"]["units"]["df"].set_index("unit")
    for code, r in by.items():
        assert tables.loc[code, "headline_value"] == r["headline_value"]
        assert tables.loc[code, "criteria_met"] == r["criteria_met"]
    assert roll["summary"]["criteria_met"] == sum(r["criteria_met"] for r in records)
    v = json.loads(
        (
            ROOT
            / "reports/bp1_transaction_monitoring_detection/bp1_notebook3_validation_report_li_medium.json"
        ).read_text()
    )
    assert by["BP1"]["headline_raw"] == v["test_metrics"]["pr_auc"]


def test_committed_pack_governance_and_config_are_current(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["build_report_pack.py", "--check"])
    assert pack.main() == 0
    monkeypatch.setattr(sys, "argv", ["build_governance.py", "--check"])
    assert gov.main() == 0


def test_pack_checks_pass():
    failed = [(n, note) for n, ok, note in crc.pack_checks() if not ok]
    assert not failed, failed


def test_gate_checks_count_only_saved_checks():
    crit = uf.criteria(ROOT, uf.BY_CODE["BP1"])
    li = crit[crit["variant"] == "LI-Medium"]
    v = json.loads(
        (
            ROOT
            / "reports/bp1_transaction_monitoring_detection/bp1_notebook3_validation_report_li_medium.json"
        ).read_text()
    )
    assert len(li) == len(v["gate1_structural_checks"]) + len(v["gate2_statistical_robustness_checks"])
    assert set(li["result"]) == {"Pass"}
