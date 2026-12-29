"""Operations layer: Prefect pipeline plan, MLflow registration summaries (alias follows the verdict, fingerprints
enforced), the MCP server's read-only tools, the generated site, and the deploy assets CI relies on."""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def load_module(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


flow = load_module("aml_pipeline_flow", "orchestration/pipeline_flow.py")
reg = load_module("aml_register_model", "mlops/register_model.py")


def test_pipeline_plan_covers_every_notebook_in_dependency_order():
    steps = flow.plan()
    assert [s[0] for s in steps][:4] == ["bp1-01", "bp1-02", "bp1-03", "bp1-04"]
    assert steps[-1][0] == "bp6"
    assert len(steps) == 21
    assert all(p.exists() for _, p, _ in steps)
    assert [s[0] for s in flow.select(steps, None, "bp6")] == ["bp6"]
    assert flow.select(steps, "bp5-03", None)[0][0] == "bp5-03"
    assert set(flow.MONITORING_STEPS) <= {s[0] for s in steps}


def test_single_cell_script_runs_as_one_cell_notebook():
    nb = flow.load_notebook(flow.plan()[0][1])
    assert len(nb.cells) == 1 and nb.cells[0].cell_type == "code"


@pytest.mark.parametrize("bp", sorted(reg.ENTRIES))
def test_registration_summary_reads_saved_results(bp):
    s = reg.summarise(bp)
    report = json.loads((ROOT / "reports" / s["report"]).read_text(encoding="utf-8"))
    assert s["validated"] is (report["overall_verdict"] == "PASS")
    assert s["params"]["champion"] == report["champion_name"]
    assert all(len(v) == 64 for k, v in s["params"].items() if k.startswith("sha256_"))


def test_registration_refuses_a_mismatched_fingerprint(tmp_path):
    art = tmp_path / "m.pkl"
    art.write_bytes(b"released")
    (tmp_path / "m.pkl.sha256").write_text("0" * 64 + "  m.pkl\n")
    with pytest.raises(RuntimeError, match="fingerprint mismatch"):
        reg.verified_sha256(art)
    (tmp_path / "m.pkl.sha256").unlink()
    with pytest.raises(RuntimeError, match="no .sha256 sidecar"):
        reg.verified_sha256(art)


def test_mcp_server_exposes_read_only_tools():
    pytest.importorskip("mcp")
    agent = load_module("aml_mcp_server", "agents/mcp_server.py")
    tools = {t.name: t for t in agent.mcp._tool_manager.list_tools()}
    assert {
        "score_transaction",
        "network_proximity",
        "headline_results",
        "platform_rollup",
        "open_alerts",
    } <= set(tools)
    assert all(t.annotations.read_only_hint for t in tools.values())
    head = agent.headline_results()
    assert head["bp3"]["verdict"] == "PASS" and round(head["bp1"]["test_metrics"]["pr_auc"], 4) == 0.1242
    assert "error" in agent.score_transaction("bp3", {})


def test_site_and_readme_are_current():
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_site.py"), "--check"], capture_output=True, text=True
    )
    assert out.returncode == 0, out.stdout + out.stderr


def test_pages_artifact_has_every_linked_file(tmp_path):
    target = tmp_path / "_site"
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_site.py"), "--deploy", str(target)],
        capture_output=True,
        text=True,
    )
    assert out.returncode == 0, out.stdout + out.stderr
    for rel in (
        "index.html",
        "404.html",
        ".nojekyll",
        "reports/index.html",
        "architecture.html",
        "bp1/BP1_Compliance_Impact_Dashboard.html",
        "bp6/BP6_Platform_Rollup_Report.pdf",
    ):
        assert (target / rel).exists(), rel
    shutil.rmtree(target)


def test_deploy_assets_present():
    for rel in (
        "loadtest/score_load.js",
        "scripts/smoke_test.py",
        "deploy/observability/alerts.yml",
        "deploy/observability/alerts_test.yml",
        "deploy/k8s/base/kustomization.yaml",
        "deploy/k8s/policies/verify-aml-riskiq-images.yaml",
        "docs/RUNBOOK.md",
        "SECURITY.md",
    ):
        assert (ROOT / rel).exists(), rel
