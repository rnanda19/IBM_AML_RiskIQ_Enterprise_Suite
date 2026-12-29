"""Draw docs/architecture/system_architecture.svg (and a 3200-px PNG when Playwright is installed).

The diagram is generated, not hand-drawn, so every figure in it is read from the notebooks' saved results.
    python docs/architecture/build_architecture.py
Colour identity: IBM AML RiskIQ = Crimson (rose #f43f5e -> fuchsia #e879f9) on the portfolio's dark navy.
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
W, H = 1600, 1000
ROSE, FUCHSIA = "#f43f5e", "#e879f9"


def _r(rel: str) -> dict:
    return json.loads((ROOT / "reports" / rel).read_text("utf-8"))


def facts() -> dict:
    bp1 = _r("bp1_transaction_monitoring_detection/bp1_notebook3_validation_report_li_medium.json")
    bp2 = _r("bp2_typology_redflag_detection/bp2_notebook3_validation_report_li_medium.json")
    bp3 = _r("bp3_network_graph_intelligence/bp3_notebook3_validation_report_li_medium.json")
    bp4 = _r("bp4_structuring_smurfing_detection/bp4_notebook3_validation_report_li_medium.json")
    bp5 = _r("bp5_correspondent_banking_crossborder_risk/bp5_notebook3_validation_report_li_medium.json")
    bp6 = _r("bp6_enterprise_compliance_monitoring/bp6_notebook3_platform_validation_report.json")
    return {
        "bp1": (bp1["champion_name"], bp1["test_metrics"]["pr_auc"]),
        "bp2": (bp2["champion_name"], bp2["test_metrics"]["macro_f1"], len(bp2["class_names"])),
        "bp3": (
            bp3["test_metrics"]["lift_ratio"],
            bp3["n_nodes"],
            bp3["n_distinct_edges"],
            bp3["n_transaction_edges"],
        ),
        "bp4": (bp4["champion_name"], bp4["test_metrics"]["pr_auc"]),
        "bp5": (bp5["champion_name"], bp5["test_metrics"]["pr_auc"]),
        "bp6": bp6["overall_verdict"],
    }


def t(x, y, s, size=13, fill="#e7ecff", weight=400, anchor="start"):
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" '
        f'text-anchor="{anchor}">{escape(s)}</text>'
    )


def box(x, y, w, h, fill, stroke, dash=False, rx=10):
    d = ' stroke-dasharray="6 5"' if dash else ""
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}" stroke="{stroke}" stroke-width="1.4"{d}/>'


def card(x, y, w, h, title, lines, fill, stroke, dash=False):
    out = [box(x, y, w, h, fill, stroke, dash), t(x + 12, y + 21, title, 13.5, "#ffffff", 700)]
    for i, ln in enumerate(lines):
        out.append(t(x + 12, y + 39 + i * 15, ln, 11.2, "#d6dbef"))
    return "".join(out)


def arrow(x1, y1, x2, y2, col="#fb7185"):
    return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{col}" stroke-width="1.8" marker-end="url(#ah)"/>'


def build() -> str:
    f = facts()
    g = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
        'font-family="Segoe UI, Inter, Helvetica, Arial, sans-serif">'
        "<title>IBM AML RiskIQ system architecture</title>"
        '<defs><marker id="ah" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto">'
        '<path d="M0,0 L9,4.5 L0,9 z" fill="#fb7185"/></marker>'
        f'<linearGradient id="tg" x1="0" x2="1"><stop offset="0" stop-color="{ROSE}"/>'
        f'<stop offset="1" stop-color="{FUCHSIA}"/></linearGradient></defs>',
        f'<rect width="{W}" height="{H}" fill="#0b1220"/>',
        '<text x="40" y="52" font-size="30" font-weight="800" fill="url(#tg)">IBM AML RiskIQ - system architecture</text>',
        t(
            40,
            78,
            "Anti-money-laundering detection from synthetic transactions to secured scoring, alerting and case "
            "management. Solid = built and tested here; dashed = production target state.",
            14,
            "#a3adc8",
        ),
    ]
    heads = [
        (40, "1 · SOURCE"),
        (250, "2 · NOTEBOOKS (BP1-BP5: 01-04)"),
        (590, "3 · FINGERPRINTED ARTIFACTS"),
        (870, "4 · SECURED SERVICES"),
        (1240, "5 · CONSUMPTION"),
    ]
    for x, h in heads:
        g.append(t(x, 118, h, 12, "#fda4af", 700))
    nodes, tx = f["bp3"][1], f["bp3"][3]
    g.append(
        card(
            40,
            132,
            190,
            136,
            "IBM AML-Data",
            [
                "Transactions for AML (synthetic)",
                "LI-Medium validation tier",
                f"{tx:,} transactions",
                f"{nodes:,} accounts",
                "Patterns.txt typologies",
            ],
            "#2a1220",
            ROSE,
        )
    )
    g.append(
        card(
            40,
            284,
            190,
            92,
            "Regulatory framing",
            ["BSA · 31 U.S.C. 5324", "FFIEC manual · FinCEN", "SR 11-7 model risk"],
            "#2a1220",
            ROSE,
        )
    )
    g.append(
        card(
            40,
            392,
            190,
            76,
            "Bank core systems",
            ["live payments, KYC,", "SAR filing (target)"],
            "#141a2b",
            "#64748b",
            dash=True,
        )
    )
    g.append(box(250, 132, 320, 336, "#2a1430", FUCHSIA))
    steps = [
        ("01 Business understanding", "policy, label audit, leakage register"),
        ("02 Features + Stage A screen", "point-in-time account features"),
        ("03 Stage B CV + two-gate validation", "bootstrap CIs, SHAP, LIME, calibration"),
        ("04 Compliance-impact reporting", "Word · Excel · PowerPoint · HTML"),
        ("BP6 executive rollup", f"reconciliation gate {f['bp6']}"),
        ("Drift + data-quality monitors", "PSI / KS, schema, volume"),
    ]
    for i, (a, b) in enumerate(steps):
        y = 146 + i * 53
        g.append(box(264, y, 292, 45, "#3b1a45", "#c084fc", rx=8))
        g.append(t(276, y + 19, a, 12.5, "#ffffff", 600))
        g.append(t(276, y + 36, b, 11, "#ead5f7"))
    arts = [
        ("BP1 champion", f"{f['bp1'][0]} · PR-AUC {f['bp1'][1]:.4f}"),
        ("BP2 champion", f"{f['bp2'][0]} · macro-F1 {f['bp2'][1]:.4f}"),
        ("BP3 rule + lookup", f"2-hop proximity · lift {f['bp3'][0]:.2f}x"),
        ("BP4 champion", f"{f['bp4'][0]} · PR-AUC {f['bp4'][1]:.4f}"),
        ("BP5 champion", f"{f['bp5'][0]} · PR-AUC {f['bp5'][1]:.4f}"),
    ]
    for i, (a, b) in enumerate(arts):
        g.append(card(590, 132 + i * 68, 260, 60, a, [b + " · .sha256"], "#33121d", "#fb7185"))
    g.append(box(870, 132, 350, 336, "#2b0f1b", ROSE))
    g.append(box(884, 146, 322, 48, "#3d1526", "#fb7185", rx=8))
    g.append(t(896, 166, "Kubernetes · TLS ingress · NetworkPolicy", 12.5, "#ffffff", 600))
    g.append(t(896, 183, "HPA · PDB · restricted Pod Security · Kyverno", 11, "#fecdd3"))
    svc = [
        ("bp1 :8000  bp2 :8001  bp5 :8002", "/score · /score/batch · /ready · /metrics"),
        ("bp3 :8003  bp4 :8004", "SHA-256 checked before load (503 if refused)"),
        ("Gateway (every service)", "named rotatable keys · per-client 429 · headers"),
        ("case-management :8005", "4 RBAC roles · hash-chained audit trail"),
        ("Idempotent alert dispatch", "POST /alerts/ingest · durable outbox"),
    ]
    for i, (a, b) in enumerate(svc):
        y = 204 + i * 52
        g.append(box(884, y, 322, 44, "#4a1830", "#f472b6", rx=8))
        g.append(t(896, y + 18, a, 12.5, "#ffffff", 600))
        g.append(t(896, y + 34, b, 11, "#fecdd3"))
    cons = [
        ("Investigators", ["case queue, notes, evidence export"], False),
        ("Executive reports", ["5 formats per BP + BP6 PDF rollup"], False),
        ("GitHub Pages site", ["dashboards read from saved results"], False),
        ("AI agents (MCP)", ["read-only tools over the secured APIs"], False),
        ("SAR / regulator filing", ["e-filing integration (target)"], True),
    ]
    for i, (a, ls, dash) in enumerate(cons):
        y = 132 + i * 68
        g.append(
            card(
                1240,
                y,
                320,
                60,
                a,
                ls,
                "#3a2a0c" if not dash else "#1c1a12",
                "#fbbf24" if not dash else "#8a7a3a",
                dash,
            )
        )
    g += [
        arrow(230, 200, 248, 200),
        arrow(230, 330, 248, 330),
        arrow(570, 300, 588, 300),
        arrow(850, 300, 868, 300),
        arrow(1220, 300, 1238, 300),
    ]
    g.append(
        t(
            250,
            494,
            "Downstream code reads the notebooks' saved validation reports and refuses missing or mismatched "
            "artifacts - nothing in serving recomputes or guesses a threshold.",
            12,
            "#a3adc8",
        )
    )
    g.append(t(40, 536, "6 · CROSS-CUTTING CONTROLS (ALL LAYERS)", 12, "#fda4af", 700))
    ctr = [
        (
            "Model risk governance",
            FUCHSIA,
            [
                "SR 11-7 framing · evidence ledger",
                "two-gate validation per BP",
                "MLflow alias follows the verdict",
                "model / rule / platform cards",
                "ASSUMPTION labels on every dollar",
            ],
            "dashed target: independent validation",
        ),
        (
            "CI/CD · DevSecOps",
            ROSE,
            [
                "lint · type-check · tests on real models",
                "notebook syntax · site current",
                "CodeQL · Trivy · pip-audit · SBOM · ZAP",
                "k6 per service (p95 < 50 ms)",
                "signed images · staged deploy · rollback",
            ],
            "built: Prefect flow over the notebooks",
        ),
        (
            "Monitoring & observability",
            "#fb7185",
            [
                "alert-rate drift vs validated rate",
                "p95 latency vs 50 ms",
                "rules with promtool unit tests",
                "Alertmanager · Grafana · runbook",
                "JSON logs · request ids",
            ],
            "built: scheduled drift-monitor run",
        ),
        (
            "Security & privacy",
            "#fbbf24",
            [
                "SHA-256 sidecar before unpickling",
                "constant-time key compare",
                "non-root 10001 · read-only · drop ALL",
                "no identity or features in logs",
                "synthetic data only",
            ],
            "dashed target: OAuth 2.0 · secrets vault",
        ),
    ]
    for i, (title, col, lines, foot) in enumerate(ctr):
        x = 40 + i * 385
        g.append(box(x, 550, 370, 172, "#141a2b", "#2a3350"))
        g.append(f'<rect x="{x}" y="550" width="5" height="172" fill="{col}"/>')
        g.append(t(x + 18, 576, title, 15, "#ffffff", 700))
        for j, ln in enumerate(lines):
            g.append(t(x + 18, 600 + j * 19, "• " + ln, 12.2, "#d6dbef"))
        g.append(t(x + 18, 712, foot, 10.5, "#97a1c0"))
    g.append(box(40, 744, 1520, 78, "#0f172a", "#1e293b"))
    g.append(t(60, 768, "TECHNOLOGY STACK", 11.5, "#a3adc8", 700))
    chips = [
        "Python",
        "pandas · Polars · DuckDB",
        "XGBoost · scikit-learn",
        "SHAP · LIME",
        "networkx · igraph",
        "FastAPI",
        "SQLite case store",
        "Docker · Kubernetes",
        "Prometheus · Grafana",
        "MLflow · Prefect",
        "MCP agents",
        "GitHub Actions",
    ]
    widths = [len(c) * 6.3 + 20 for c in chips]
    gap = (1480 - sum(widths)) / (len(chips) - 1)
    x = 60.0
    for c, w in zip(chips, widths):
        g.append(f'<rect x="{x:.0f}" y="780" width="{w:.0f}" height="28" rx="14" fill="#3a1424"/>')
        g.append(t(round(x + w / 2), 798, c, 12, "#ffe4e6", 400, "middle"))
        x += w + gap
    g.append(box(40, 842, 34, 16, "#2a1430", FUCHSIA, rx=4))
    g.append(t(82, 855, "built and tested in this repository", 12, "#d6dbef"))
    g.append(box(330, 842, 34, 16, "#141a2b", "#64748b", dash=True, rx=4))
    g.append(t(372, 855, "production target state (not in this repository)", 12, "#d6dbef"))
    abbr = [
        "AML anti-money laundering · PR-AUC area under the precision-recall curve · CV cross-validation · SHAP SHapley "
        "Additive exPlanations · LIME Local Interpretable Model-agnostic Explanations",
        "BSA Bank Secrecy Act · FFIEC Federal Financial Institutions Examination Council · FinCEN Financial Crimes Enforcement "
        "Network · SAR Suspicious Activity Report · SR 11-7 US model risk guidance",
        "RBAC role-based access control · HPA Horizontal Pod Autoscaler · PDB PodDisruptionBudget · MCP Model Context Protocol · "
        "SBOM software bill of materials · TLS Transport Layer Security · OAuth Open Authorization",
    ]
    for i, ln in enumerate(abbr):
        g.append(t(40, 896 + i * 18, ln, 11, "#97a1c0"))
    g.append(
        t(
            40,
            972,
            "IBM's synthetic research data - no real person, account or institution. Independent portfolio project, "
            "not affiliated with IBM. Dollar figures elsewhere are labelled ASSUMPTION scenarios.",
            11.5,
            "#97a1c0",
        )
    )
    g.append("</svg>")
    return "".join(g)


def main() -> None:
    svg = build()
    (OUT / "system_architecture.svg").write_text(svg, encoding="utf-8")
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=2)
            pg.set_content(f"<html><body style='margin:0;background:#0b1220'>{svg}</body></html>")
            pg.locator("svg").screenshot(path=str(OUT / "system_architecture.png"))
            b.close()
    except ImportError:
        print("Playwright not installed - SVG written, PNG skipped")
    print("written", OUT / "system_architecture.svg")


if __name__ == "__main__":
    main()
