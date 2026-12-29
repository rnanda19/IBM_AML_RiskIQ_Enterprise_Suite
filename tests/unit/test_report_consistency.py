"""Every BP's headline numbers agree across the saved results, the executive packages (HTML, Word, PowerPoint,
Excel, PDF), the model cards, the README and the site - and the BP6 roll-up equals each BP's own results."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "check_report_consistency", ROOT / "scripts" / "check_report_consistency.py"
)
crc = importlib.util.module_from_spec(spec)
assert spec.loader is not None
sys.modules["check_report_consistency"] = crc
spec.loader.exec_module(crc)


def test_no_conflict_and_no_missing_headline_kpi(tmp_path):
    report, failures, summary = crc.run()
    assert failures == 0, report[report.find("## Failures") :]
    assert set(summary) == {"BP1", "BP2", "BP3", "BP4", "BP5", "BP6", "ROLLUP"}
    assert all(c["CONFLICT"] == 0 for c in summary.values())


def test_rollup_reconciles_with_each_bp():
    assert all(ok for _, ok, _ in crc.rollup_checks())


def test_conflicting_value_next_to_a_label_is_detected():
    pr_auc = crc.kpis_for("BP1")[0]
    assert crc.check_kpi(pr_auc, "Real test PR-AUC: 0.1342 (wrong)")[0] == "CONFLICT"
    assert crc.check_kpi(pr_auc, "Real test PR-AUC: 0.124 (rounded)")[0] == "MATCH"
    assert crc.check_kpi(pr_auc, "no number here")[0] == "MISSING"


def test_number_rendering_rules():
    assert crc.agrees("14.2%", 0.14178)
    assert crc.agrees("$4.79M", 4_792_239)
    assert crc.agrees("2,032,095", 2_032_095)
    assert crc.agrees("3.19x", 3.18816)
    assert not crc.agrees("$4.80M", 4_792_239)
