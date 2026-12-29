"""Model Context Protocol (MCP) server: lets AI agents use IBM AML RiskIQ through governed, read-only tools.

Agents never touch a model file: scoring tools call the deployed, authenticated FastAPI services (named API keys,
input validation, per-client rate limits, Prometheus metrics), so every agent request is metered and logged like
any other client. Result tools serve the notebooks' saved, validated outputs. No tool can change a model, a
threshold, an alert or a case status, and no tool writes to the case-management service.

    pip install -r requirements-ops.txt
    python agents/mcp_server.py                       # stdio transport (desktop and IDE agents)
    python agents/mcp_server.py --http --port 8010    # streamable HTTP transport at http://127.0.0.1:8010/mcp

Environment: AML_RISKIQ_AGENT_API_KEY (sent as X-API-Key to the scoring services), AML_RISKIQ_CASE_READ_KEY
(an analyst-role key for read-only case lookups), AML_RISKIQ_<BP>_URL (defaults: the docker compose ports).
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

ROOT = Path(os.environ.get("AML_RISKIQ_SUITE_ROOT", Path(__file__).resolve().parents[1]))
REPORTS = ROOT / "reports"
TIMEOUT = float(os.environ.get("AML_RISKIQ_MCP_TIMEOUT", "10"))
SERVICES = {
    "bp1": ("AML_RISKIQ_BP1_URL", "http://127.0.0.1:8000"),
    "bp2": ("AML_RISKIQ_BP2_URL", "http://127.0.0.1:8001"),
    "bp5": ("AML_RISKIQ_BP5_URL", "http://127.0.0.1:8002"),
    "bp3": ("AML_RISKIQ_BP3_URL", "http://127.0.0.1:8003"),
    "bp4": ("AML_RISKIQ_BP4_URL", "http://127.0.0.1:8004"),
    "case": ("AML_RISKIQ_CASE_URL", "http://127.0.0.1:8005"),
}
REPORT_FILES = {
    "bp1": "bp1_transaction_monitoring_detection/bp1_notebook3_validation_report_li_medium.json",
    "bp2": "bp2_typology_redflag_detection/bp2_notebook3_validation_report_li_medium.json",
    "bp3": "bp3_network_graph_intelligence/bp3_notebook3_validation_report_li_medium.json",
    "bp4": "bp4_structuring_smurfing_detection/bp4_notebook3_validation_report_li_medium.json",
    "bp5": "bp5_correspondent_banking_crossborder_risk/bp5_notebook3_validation_report_li_medium.json",
    "bp6": "bp6_enterprise_compliance_monitoring/bp6_notebook3_platform_validation_report.json",
}
READ_ONLY = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)

mcp = MCPServer(
    "aml-riskiq",
    title="IBM AML RiskIQ",
    version="1.2.0",
    instructions=(
        "Anti-money-laundering tools for investigators, compliance and model-validation teams. Scores come from "
        "models validated on IBM's SYNTHETIC AML transactions, not a bank's live data: present every score or "
        "alert as decision support for a human investigator, quote the model and threshold, never claim a case "
        "is laundering, and never file, close or escalate anything - those are human decisions."
    ),
)


def _url(service: str) -> str:
    env, default = SERVICES[service]
    return os.environ.get(env, default)


def _call(
    service: str, method: str, path: str, body: Any = None, key_env: str = "AML_RISKIQ_AGENT_API_KEY"
) -> Any:
    headers = {"X-API-Key": os.environ.get(key_env, "")}
    base = _url(service)
    try:
        r = httpx.request(method, base + path, json=body, headers=headers, timeout=TIMEOUT)
    except httpx.HTTPError as e:
        return {
            "error": f"{service} service unreachable at {base} ({type(e).__name__}) - start it with docker compose up"
        }
    if r.status_code != 200:
        return {"error": f"{service} service returned HTTP {r.status_code}", "detail": r.text[:500]}
    return r.json()


def _report(bp: str) -> dict:
    p = REPORTS / REPORT_FILES[bp]
    if not p.exists():
        raise FileNotFoundError(f"{REPORT_FILES[bp]} not found - run that BP's notebook 3 first")
    return json.loads(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- scoring (through the governed APIs)


@mcp.tool(annotations=READ_ONLY)
def score_transaction(business_problem: str, features: dict[str, float | None]) -> Any:
    """Score one transaction with BP1 (transaction monitoring), BP2 (typology), BP4 (structuring) or BP5
    (cross-border). features: the service's feature columns (see required_features). Returns the probability (or
    typology), the saved threshold and the champion name. Alerts are not dispatched for agent calls without an
    entity reference."""
    bp = business_problem.lower()
    if bp not in ("bp1", "bp2", "bp4", "bp5"):
        return {"error": "business_problem must be one of bp1, bp2, bp4, bp5 (use network_proximity for bp3)"}
    return _call(bp, "POST", "/score", features)


@mcp.tool(annotations=READ_ONLY)
def network_proximity(account_key: str) -> Any:
    """BP3 rule: is this account ("<bank>|<account>") within two hops of a TRAIN-flagged account in the committed
    graph? Unknown accounts are reported as not in the graph, never as clean."""
    return _call("bp3", "POST", "/score", {"account_key": account_key})


@mcp.tool(annotations=READ_ONLY)
def required_features(business_problem: str) -> Any:
    """The exact feature columns a scoring service expects (read from its OpenAPI schema)."""
    bp = business_problem.lower()
    if bp not in ("bp1", "bp2", "bp4", "bp5"):
        return {"error": "business_problem must be one of bp1, bp2, bp4, bp5"}
    spec = _call(bp, "GET", "/openapi.json")
    if "error" in spec:
        return spec
    schema = spec["components"]["schemas"]["TxnFeatures"]
    return {
        "required": schema.get("required", []),
        "optional": sorted(set(schema["properties"]) - set(schema.get("required", []))),
    }


@mcp.tool(annotations=READ_ONLY)
def service_health() -> dict:
    """Health and readiness of every service (model loaded and fingerprint verified, auth configured)."""
    return {name: _call(name, "GET", "/health") for name in SERVICES}


@mcp.tool(annotations=READ_ONLY)
def open_alerts(entity_ref: str | None = None) -> Any:
    """Read-only list of case-management alerts (optionally for one entity). Uses an analyst-role key."""
    path = "/alerts" + (f"?entity_ref={quote(entity_ref, safe='')}" if entity_ref else "")
    return _call("case", "GET", path, key_env="AML_RISKIQ_CASE_READ_KEY")


# ---------------------------------------------------------------- validated results (read-only)


@mcp.tool(annotations=READ_ONLY)
def headline_results() -> dict:
    """Each BP's champion and test metric with its verdict, exactly as the saved validation reports record them."""
    out: dict[str, Any] = {}
    for bp in ("bp1", "bp4", "bp5"):
        r = _report(bp)
        out[bp] = {
            "champion": r["champion_name"],
            "test_metrics": r["test_metrics"],
            "selected_threshold": r["selected_threshold"],
            "verdict": r["overall_verdict"],
        }
    r2 = _report("bp2")
    out["bp2"] = {
        "champion": r2["champion_name"],
        "macro_f1": r2["test_metrics"]["macro_f1"],
        "classes": r2["class_names"],
        "verdict": r2["overall_verdict"],
    }
    r3 = _report("bp3")
    out["bp3"] = {
        "signal": r3["champion_name"],
        "lift_ratio": r3["test_metrics"]["lift_ratio"],
        "ci95": [r3["bootstrap"]["ci95_low"], r3["bootstrap"]["ci95_high"]],
        "verdict": r3["overall_verdict"],
    }
    out["bp6"] = {"verdict": _report("bp6")["overall_verdict"]}
    return out


@mcp.tool(annotations=READ_ONLY)
def platform_rollup() -> dict:
    """BP6 executive rollup: the three benefit categories (each an ASSUMPTION scenario on synthetic data, never
    blended) and the reconciliation checks."""
    r = _report("bp6")
    return {
        "master_rollup": r["master_rollup"],
        "gate2_reconciliation_checks": r["gate2_reconciliation_checks"],
        "overall_verdict": r["overall_verdict"],
        "note": "dollar figures are ASSUMPTION scenarios, not savings",
    }


@mcp.tool(annotations=READ_ONLY)
def validation_report(business_problem: str) -> dict:
    """The full saved notebook-3 validation report for one BP (bp1-bp6)."""
    bp = business_problem.lower()
    if bp not in REPORT_FILES:
        return {"error": f"business_problem must be one of {sorted(REPORT_FILES)}"}
    return _report(bp)


@mcp.resource("aml-riskiq://model-card/{business_problem}")
def model_card(business_problem: str) -> str:
    """A BP's model card (rule card for BP3, platform card for BP6) as Markdown."""
    folder = REPORT_FILES[business_problem.lower()].split("/")[0]
    for name in ("MODEL_CARD.md", "RULE_CARD.md", "PLATFORM_CARD.md"):
        p = REPORTS / folder / name
        if p.exists():
            return p.read_text(encoding="utf-8")
    return "no card found"


@mcp.prompt()
def alert_triage(account_key: str) -> str:
    """Prompt template: prepare an investigator's triage note for one account."""
    return (
        f"Prepare a triage note for account {account_key}. Use network_proximity, open_alerts and headline_results. "
        "State which signals fired and the validated performance of each model (on synthetic data), list what the "
        "investigator should check next, and do not conclude that laundering occurred - the investigator decides."
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="IBM AML RiskIQ MCP server")
    ap.add_argument("--http", action="store_true", help="serve streamable HTTP instead of stdio")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8010)
    a = ap.parse_args()
    if a.http:
        mcp.run(transport="streamable-http", host=a.host, port=a.port)
    else:
        mcp.run()


if __name__ == "__main__":
    main()
