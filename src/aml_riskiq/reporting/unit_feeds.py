"""Report feeds for every unit (BP1-BP6) and the executive roll-up, built ONLY from saved results.

One feed per unit drives every format through ``exec_report.build_all`` (ADR 0008, after Corporate Credit RiskIQ's
ADR 0002). Each unit's feed reads only that unit's own saved files:

  BP1/BP4/BP5  reports/<bp>/<bp>_notebook3_validation_report_{li_medium,hi_small}.json + the unit's MODEL_CARD.md
               (financial ASSUMPTION lines; the same figures BP6 extracted into bp6_platform_source_data.json - the
               builder refuses to run if the two disagree)
  BP2          reports/bp2.../bp2_notebook3_validation_report_li_medium.json + MODEL_CARD.md
  BP3          reports/bp3.../bp3_notebook3_validation_report_li_medium.json
  BP6          reports/bp6.../bp6_notebook3_platform_validation_report.json + bp6_platform_source_data.json
  Roll-up      the six <unit>_rollup.json files written from the unit feeds (so roll-up figures equal the units')

Nothing is recomputed from raw data and no number is invented: every KPI, table row and chart series is a value
that a notebook saved. Dollar figures are the notebooks' own ASSUMPTION scenarios and are labelled as such.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

ROSE, FUCHSIA, TEAL, AMBER, INK = "#e11d48", "#c026d3", "#0d9488", "#d97706", "#4c0519"


@dataclass(frozen=True)
class Unit:
    code: str
    folder: str  # new per-unit folder at the repository root
    legacy: str  # existing reports/ models/ notebooks/ sub-folder
    title: str
    question: str
    card: str


UNITS = [
    Unit(
        "BP1",
        "BP1_Transaction_Monitoring",
        "bp1_transaction_monitoring_detection",
        "Transaction Monitoring & Suspicious Activity Detection",
        "Which transactions should an investigator review first?",
        "MODEL_CARD.md",
    ),
    Unit(
        "BP2",
        "BP2_Typology_RedFlag_Detection",
        "bp2_typology_redflag_detection",
        "Typology & Red-Flag Pattern Detection",
        "Which laundering typology does a flagged pattern follow?",
        "MODEL_CARD.md",
    ),
    Unit(
        "BP3",
        "BP3_Network_Graph_Intelligence",
        "bp3_network_graph_intelligence",
        "Transaction Network & Graph Intelligence",
        "Does an account's place in the payment network raise its risk?",
        "RULE_CARD.md",
    ),
    Unit(
        "BP4",
        "BP4_Structuring_Smurfing_Detection",
        "bp4_structuring_smurfing_detection",
        "Structuring & Smurfing Detection",
        "Which transactions look like structuring below reporting thresholds?",
        "MODEL_CARD.md",
    ),
    Unit(
        "BP5",
        "BP5_Correspondent_CrossBorder_Risk",
        "bp5_correspondent_banking_crossborder_risk",
        "Correspondent Banking & Cross-Border Wire Risk",
        "Which cross-border and correspondent payments carry laundering risk?",
        "MODEL_CARD.md",
    ),
    Unit(
        "BP6",
        "BP6_Enterprise_Compliance_Monitoring",
        "bp6_enterprise_compliance_monitoring",
        "Enterprise Compliance Monitoring (platform roll-up)",
        "Do BP1-BP5's results reconcile into one compliance view?",
        "PLATFORM_CARD.md",
    ),
]
BY_CODE = {u.code: u for u in UNITS}
ROLLUP_FOLDER = "99_Executive_Rollup"
FORMATS = ("html", "pdf", "word", "excel", "powerpoint", "powerbi")
REPO = "https://github.com/rnanda19/IBM_AML_RiskIQ_Enterprise_Suite"
PAGES = "https://rnanda19.github.io/IBM_AML_RiskIQ_Enterprise_Suite"


# ------------------------------------------------------------------------------------------- formatting helpers
def money(v: float) -> str:
    """$1.3K, $4.79M, $97.95M - the shorthand every report uses."""
    a = abs(v)
    if a >= 1e9:
        return f"${v / 1e9:.2f}B"
    if a >= 1e6:
        return f"${v / 1e6:.2f}M"
    if a >= 1e3:
        return f"${v / 1e3:.1f}K"
    return f"${v:,.0f}"


def _j(root: Path, rel: str) -> dict:
    return json.loads((root / rel).read_text(encoding="utf-8"))


def _rel(u: Unit, name: str) -> str:
    return f"reports/{u.legacy}/{name}"


def _tone(verdict: str) -> str:
    return "good" if verdict == "PASS" else "critical"


# ------------------------------------------------------------------------------------------- documented criteria
GATE_SOURCE = (
    "notebooks/{legacy}/03_statistical_validation_deployment_SINGLE_CELL.py (Gate 1 / Gate 2 section)"
)
BP6_GATE_SOURCE = "notebooks/bp6_enterprise_compliance_monitoring (platform validation, Gate 1 / Gate 2)"

THRESHOLD_TEXT = {
    "cv_coefficient_of_variation_under_0.60": "fold-to-fold coefficient of variation < 0.60",
    "cv_ci95_lower_bound_clears_random_baseline": "CV CI95 lower bound > random-baseline score",
    "cv_ci95_lower_bound_clears_real_before_baseline": "CV CI95 lower bound > single-typology baseline score",
    "stratification_preserved_within_20pct_relative": "test positive rate within 20% (relative) of train",
    "stratification_preserved_within_30pct_relative_per_class": "each class rate within 30% (relative) of train",
    "selected_threshold_is_finite_and_in_0_1": "saved decision threshold finite and in [0, 1]",
    "bootstrap_ci95_lower_bound_excludes_no_lift": "bootstrap CI95 lower bound > 1.0 (no-lift line)",
    "bootstrap_had_at_least_95pct_valid_resamples": "at least 95% of 2,000 bootstrap resamples valid",
}


def _criteria_rows(u: Unit, report: dict, variant: str) -> list[dict]:
    """One row per documented gate check saved in the validation report (no check is added or re-scored)."""
    rows = []
    gates = [("Gate 1 structural", report.get("gate1_structural_checks", {}))]
    g2 = report.get("gate2_statistical_robustness_checks") or report.get("gate2_reconciliation_checks") or {}
    gates.append(
        (
            (
                "Gate 2 statistical"
                if "gate2_statistical_robustness_checks" in report
                else "Gate 2 reconciliation"
            ),
            g2,
        )
    )
    cv = (report.get("stage_b_cv_results") or {}).get(report.get("champion_name", ""), {})
    for gate, checks in gates:
        for name, ok in checks.items():
            observed = "check recorded as passed" if ok else "check recorded as failed"
            if name.startswith("cv_coefficient") and cv:
                observed = f"CoV {cv['coeff_of_variation']:.4f}"
            elif name == "cv_ci95_lower_bound_clears_random_baseline" and cv:
                observed = f"CI95 low {cv['ci95_low']:.4f} vs baseline {report['random_baseline_pr_auc']:.4f}"
            elif name == "cv_ci95_lower_bound_clears_real_before_baseline" and cv:
                observed = f"CI95 low {cv['ci95_low']:.4f} vs baseline {report['before_macro_f1']:.4f}"
            elif name == "selected_threshold_is_finite_and_in_0_1":
                observed = f"threshold {report['selected_threshold']:.4f}"
            elif name == "bootstrap_ci95_lower_bound_excludes_no_lift":
                observed = f"CI95 low {report['bootstrap']['ci95_low']:.3f}"
            elif name == "bootstrap_had_at_least_95pct_valid_resamples":
                b = report["bootstrap"]
                observed = f"{b['n_resamples'] - b['n_invalid_resamples']:,} of {b['n_resamples']:,} valid"
            rows.append(
                {
                    "unit": u.code,
                    "variant": variant,
                    "gate": gate,
                    "criterion": name,
                    "threshold": THRESHOLD_TEXT.get(name, "must hold (structural check)"),
                    "observed": observed,
                    "result": "Pass" if ok else "Fail",
                    "source": BP6_GATE_SOURCE if u.code == "BP6" else GATE_SOURCE.format(legacy=u.legacy),
                }
            )
    return rows


def criteria(root: Path, u: Unit) -> pd.DataFrame:
    """Documented thresholds of a unit (all variants it saved), from its own validation report(s)."""
    rows: list[dict] = []
    if u.code == "BP6":
        rows += _criteria_rows(
            u, _j(root, _rel(u, "bp6_notebook3_platform_validation_report.json")), "Platform"
        )
    else:
        n = u.code.lower()
        rows += _criteria_rows(
            u, _j(root, _rel(u, f"{n}_notebook3_validation_report_li_medium.json")), "LI-Medium"
        )
        hi = root / _rel(u, f"{n}_notebook3_validation_report_hi_small.json")
        if hi.exists():
            rows += _criteria_rows(u, json.loads(hi.read_text(encoding="utf-8")), "HI-Small")
    return pd.DataFrame(rows)


def primary_variant(u: Unit) -> str:
    return "Platform" if u.code == "BP6" else "LI-Medium"


# ------------------------------------------------------------------------------------------- shared feed parts
def _data_source(u: Unit, extra_facts: list[dict], files: list[str]) -> dict:
    table = pd.DataFrame(
        [
            {
                "item": "Dataset",
                "detail": "IBM Transactions for Anti-Money Laundering (AML) - fully synthetic, generated by IBM "
                "Research's multi-agent simulator (Altman et al., NeurIPS 2023, arXiv:2306.16424); CDLA-Sharing-1.0. "
                "No real person, account or institution.",
            },
            {
                "item": "Source of every number",
                "detail": "; ".join(files)
                + ". The report pack is rendered from these saved results only - no "
                "model is re-run and no raw data is read.",
            },
            {
                "item": "Variants",
                "detail": "LI-Medium is the primary variant; HI-Small (where run) is shown side by side and never "
                "merged (each is an independent simulation).",
            },
            {
                "item": "Dollar figures",
                "detail": "ASSUMPTION scenarios computed by the unit's notebook 4 (e.g. $65 per investigator hour, an "
                "assumed value per additional case) - illustrative, not realised savings, never blended across lines.",
            },
            {
                "item": "Limitations",
                "detail": "Random rather than chronological splits and no explicit entity separation "
                "(docs/data/LEAKAGE_AUDIT.md); results are dataset-specific benchmarks, not live-bank performance.",
            },
        ]
    )
    return {
        "footer": f"{u.code} | IBM AML synthetic data | saved results only | dollar figures are ASSUMPTION scenarios",
        "about_title": "About the data",
        "about": "Every figure in this report was read from the unit's saved validation results on IBM's fully "
        "synthetic AML transaction data. Statistical results are dataset-specific benchmarks; dollar figures are "
        "labelled ASSUMPTION scenarios.",
        "facts": extra_facts,
        "table": table,
    }


def _criteria_kpi(crit: pd.DataFrame, u: Unit) -> tuple[int, int, dict]:
    p = crit[crit["variant"] == primary_variant(u)]
    met, total = int((p["result"] == "Pass").sum()), int(len(p))
    return (
        met,
        total,
        {
            "label": "Documented gate checks met",
            "value": f"{met} of {total}",
            "note": f"{primary_variant(u)}; documented thresholds, not pre-frozen criteria",
            "tone": "good" if met == total else "critical",
        },
    )


def _tables_payload(tables: dict) -> dict:
    out = {}
    for k, t in tables.items():
        d = t["df"].astype(object).where(t["df"].notna(), None)
        out[k] = {
            "title": t["title"],
            "cols": [str(c) for c in d.columns],
            "rows": json.loads(d.to_json(orient="records")),
        }
    return out


def _html(feed: dict, charts: list[dict], live: list[dict], filt: dict | None) -> dict:
    return {
        "title": feed["title"],
        "subtitle": feed["subtitle"],
        "verdict": feed["verdict"],
        "verdict_tone": feed["verdict_tone"],
        "meta": feed["meta"],
        "headline": feed["headline"],
        "footer": feed["footer"],
        "tables": _tables_payload(feed["tables"]),
        "table_order": list(feed["tables"]),
        "charts": charts,
        "live": live,
        "filter": filt,
    }


def _footer(u_code: str) -> list[str]:
    return [
        f"{u_code} report pack generated by scripts/build_report_pack.py from saved results; "
        "the same feed renders Word, Excel, PowerPoint, PDF, HTML and the Power BI pack.",
        "Independent portfolio project, not affiliated with IBM. Decision support for investigators, not final decisions.",
    ]


def _recs(u: Unit, items: list[tuple[str, ...]]) -> list[dict]:
    return [
        {
            "id": f"R{i}",
            "priority": p,
            "title": t,
            "specific": s,
            "measurable": m,
            "achievable": a,
            "relevant": r,
            "time_bound": tb,
            "deadline": tb,
            "owner": "Model owner (" + u.code + ")",
            "evidence": ev,
        }
        for i, (p, t, s, m, a, r, tb, ev) in enumerate(items, 1)
    ]


# ------------------------------------------------------------------------------------------- binary units
def feed_binary(root: Path, u: Unit) -> dict:
    n = u.code.lower()
    li = _j(root, _rel(u, f"{n}_notebook3_validation_report_li_medium.json"))
    hi_path = root / _rel(u, f"{n}_notebook3_validation_report_hi_small.json")
    hi = json.loads(hi_path.read_text(encoding="utf-8")) if hi_path.exists() else None
    src = _j(root, _rel(BY_CODE["BP6"], "bp6_platform_source_data.json"))["bps"][u.code]["financial"]
    card = (root / _rel(u, u.card)).read_text(encoding="utf-8")
    for key in ("fp_dollar_savings", "tp_dollar_illustrative"):
        if f"${src[key]:,}" not in card:
            raise ValueError(f"{u.code}: {key} {src[key]} is not in the unit's own {u.card}")
    if f"{src['investigator_hours_saved']:,}" not in card:
        raise ValueError(f"{u.code}: investigator hours are not in the unit's own {u.card}")
    tm = li["test_metrics"]
    champ = li["champion_name"]
    cv = li["stage_b_cv_results"][champ]
    lift = tm["pr_auc"] / li["random_baseline_pr_auc"]
    crit = criteria(root, u)
    met, total, ckpi = _criteria_kpi(crit, u)
    routing = li.get("alert_routing_policy", {})
    tiers = [
        {
            "tier": k.replace("_", " "),
            "alerts": v["n_alerts"],
            "precision_within_tier": v["real_precision_within_tier"],
        }
        for k, v in routing.items()
        if isinstance(v, dict) and "n_alerts" in v
    ]
    variants = []
    for name, r in (("LI-Medium", li), ("HI-Small", hi)):
        if r:
            t = r["test_metrics"]
            variants.append(
                {
                    "variant": name,
                    "champion": r["champion_name"],
                    "threshold": r["selected_threshold"],
                    "pr_auc": t["pr_auc"],
                    "precision": t["precision"],
                    "recall": t["recall"],
                    "f2_score": t["f2"],
                    "random_baseline": r["random_baseline_pr_auc"],
                    "verdict": r["overall_verdict"],
                }
            )
    stage_a = pd.DataFrame(
        [
            {"variant": "LI-Medium", "candidate": s["name"], "test_pr_auc": s["pr_auc"]}
            for s in li["stage_a_ranking"]
        ]
    )
    folds: dict[int, dict[str, Any]] = {}
    for model, res in li["stage_b_cv_results"].items():
        for i, v in enumerate(res["fold_pr_aucs"], 1):
            folds.setdefault(i, {"variant": "LI-Medium", "fold": f"Fold {i}"})[model] = v
    cv_df = pd.DataFrame(list(folds.values()))
    shap = pd.DataFrame(
        [{"feature": k, "mean_abs_shap": v} for k, v in li["shap_mean_abs_importance"].items()][:10]
    )
    fin = pd.DataFrame(
        [
            {"line": "False-positive reduction savings (ASSUMPTION)", "value_usd": src["fp_dollar_savings"]},
            {"line": "Regulatory-exposure scenario (ASSUMPTION)", "value_usd": src["tp_dollar_illustrative"]},
        ]
    )
    fin_counts = pd.DataFrame(
        [
            {"measure": "Fewer false-positive alerts", "count": src["fewer_fp_alerts"]},
            {"measure": "Investigator hours (ASSUMPTION)", "count": src["investigator_hours_saved"]},
            {
                "measure": "Additional positive-labelled examples",
                "count": src["additional_real_cases_caught"],
            },
        ]
    )
    tables = {
        "criteria": {"title": "Documented gate checks", "df": crit},
        "variants": {"title": "Test results by dataset variant", "df": pd.DataFrame(variants)},
        "stage_a": {"title": "Stage A candidate ranking", "df": stage_a},
        "cv_folds": {"title": "Stage B cross-validation by fold", "df": cv_df},
        "shap": {"title": "Top 10 drivers (mean absolute SHAP)", "df": shap},
        "financial": {"title": "Financial scenario lines (ASSUMPTION)", "df": fin},
        "financial_counts": {"title": "Operational counts behind the scenarios", "df": fin_counts},
    }
    if tiers:
        tables["routing"] = {"title": "Alert routing tiers (test set)", "df": pd.DataFrame(tiers)}
    kpis = [
        {
            "label": "Test PR-AUC",
            "value": f"{tm['pr_auc']:.4f}",
            "note": f"{champ}; {lift:,.0f}x the random baseline",
            "tone": _tone(li["overall_verdict"]),
        },
        {
            "label": "Precision",
            "value": f"{tm['precision']:.1%}",
            "note": f"at the saved threshold {li['selected_threshold']:.4f}",
        },
        {
            "label": "Recall",
            "value": f"{tm['recall']:.1%}",
            "note": "share of positive-labelled test rows flagged",
        },
        {
            "label": "Two-gate verdict",
            "value": li["overall_verdict"],
            "note": "Gate 1 structural + Gate 2 statistical",
            "tone": _tone(li["overall_verdict"]),
        },
        ckpi,
        {
            "label": "FP-reduction savings (ASSUMPTION)",
            "value": money(src["fp_dollar_savings"]),
            "note": f"${src['fp_dollar_savings']:,}; {src['investigator_hours_saved']:,} investigator hours",
            "tone": "warning",
        },
        {
            "label": "Exposure scenario (ASSUMPTION)",
            "value": money(src["tp_dollar_illustrative"]),
            "note": f"${src['tp_dollar_illustrative']:,}; +{src['additional_real_cases_caught']:,} additional positive examples",
            "tone": "warning",
        },
        {
            "label": "Investigator hours (ASSUMPTION)",
            "value": f"{src['investigator_hours_saved']:,}",
            "note": f"{src['fewer_fp_alerts']:,} fewer false-positive alerts",
        },
    ]
    files = [_rel(u, f"{n}_notebook3_validation_report_li_medium.json")]
    if hi:
        files.append(_rel(u, f"{n}_notebook3_validation_report_hi_small.json"))
    files.append(_rel(u, u.card) + " (financial ASSUMPTION lines)")
    sections = [
        {
            "title": "Detection result",
            "bullets": [
                f"Champion {champ}: test PR-AUC {tm['pr_auc']:.4f} on LI-Medium, {lift:,.0f}x the random baseline "
                f"{li['random_baseline_pr_auc']:.4f}.",
                f"At the saved threshold {li['selected_threshold']:.4f}: precision {tm['precision']:.1%}, "
                f"recall {tm['recall']:.1%}.",
                f"Stage B cross-validation mean {cv['mean_pr_auc']:.4f} (95% interval {cv['ci95_low']:.4f} to "
                f"{cv['ci95_high']:.4f}); fold-to-fold CoV {cv['coeff_of_variation']:.4f}.",
            ]
            + (
                [
                    f"HI-Small (independent simulation, never merged): test PR-AUC {hi['test_metrics']['pr_auc']:.4f}, "
                    f"verdict {hi['overall_verdict']}."
                ]
                if hi
                else []
            ),
            "charts": ["stage_a.png", "cv_folds.png"],
            "tables": ["variants", "stage_a", "cv_folds"],
        },
        {
            "title": "Documented gate checks",
            "bullets": [
                f"{met} of {total} documented gate checks met on LI-Medium (overall verdict {li['overall_verdict']}).",
                "Thresholds are the ones written in the unit's notebook 3 before scoring the test split; they are "
                "documented thresholds, not a separately frozen policy file.",
            ],
            "charts": [],
            "tables": ["criteria"],
        },
        {
            "title": "Drivers and alert routing",
            "bullets": [
                f"Largest driver by mean absolute SHAP: {shap.iloc[0]['feature']}.",
            ]
            + [
                f"{t['tier'].capitalize()}: {t['alerts']:,} alerts, {t['precision_within_tier']:.1%} labelled positive."
                for t in tiers
            ],
            "charts": ["shap.png"],
            "tables": ["shap"] + (["routing"] if tiers else []),
        },
        {
            "title": "Financial scenarios (ASSUMPTION)",
            "bullets": [
                f"False-positive reduction: {src['fewer_fp_alerts']:,} fewer false alerts, {src['investigator_hours_saved']:,} "
                f"investigator hours, {money(src['fp_dollar_savings'])} (${src['fp_dollar_savings']:,}) at the assumed rate.",
                f"Exposure scenario: +{src['additional_real_cases_caught']:,} additional positive-labelled examples, "
                f"{money(src['tp_dollar_illustrative'])} (${src['tp_dollar_illustrative']:,}) at the assumed value per case.",
                "The two lines are never added together (different bases).",
            ],
            "charts": ["financial.png"],
            "tables": ["financial", "financial_counts"],
        },
    ]
    feed: dict[str, Any] = {
        "code": u.code,
        "title": f"{u.code} - {u.title}",
        "subtitle": u.question,
        "verdict": f"{li['overall_verdict']} - {met} of {total} documented gate checks met",
        "verdict_tone": _tone(li["overall_verdict"]),
        "meta": [
            f"Champion {champ}",
            "Primary variant LI-Medium",
            f"Results saved {li['generated_at_utc'][:10]}",
            "IBM synthetic AML data",
        ],
        "headline": f"{champ} reaches a test PR-AUC of {tm['pr_auc']:.4f} ({lift:,.0f}x the random baseline) with "
        f"precision {tm['precision']:.1%} and recall {tm['recall']:.1%}; verdict {li['overall_verdict']}. The ASSUMPTION "
        f"scenarios are {money(src['fp_dollar_savings'])} of investigator capacity and a {money(src['tp_dollar_illustrative'])} "
        "exposure scenario - illustrative, on synthetic data.",
        "kpis": kpis,
        "sections": sections,
        "tables": tables,
        "assumptions": [
            "Synthetic data: dataset-specific benchmark, not evidence of live-bank performance.",
            "Dollar figures are the notebook's ASSUMPTION scenarios, not realised savings.",
            "Random rather than chronological splits; see docs/data/LEAKAGE_AUDIT.md.",
        ],
        "footer": _footer(u.code),
        "data_source": _data_source(
            u,
            [
                {"label": "Primary variant", "value": "LI-Medium"},
                {"label": "Features", "value": str(len(li["feature_cols"]))},
                {"label": "Champion", "value": champ},
                {"label": "Verdict", "value": li["overall_verdict"]},
            ],
            files,
        ),
        "recommendations": _recs(
            u,
            [
                (
                    "High",
                    "Re-validate on a chronological, entity-separated split",
                    "Re-run notebook 3 with the temporal/entity validation in src/aml_riskiq/validation.",
                    f"Report the new test PR-AUC next to today's {tm['pr_auc']:.4f} and the CV interval "
                    f"{cv['ci95_low']:.4f}-{cv['ci95_high']:.4f}.",
                    "The validation module and its tests already exist; only the laptop run is pending.",
                    "Closes the main limitation in docs/data/LEAKAGE_AUDIT.md.",
                    "Proposed: next model review cycle",
                    "docs/data/LEAKAGE_AUDIT.md; ROADMAP.md",
                ),
                (
                    "Medium",
                    "Watch the live alert rate against the validated operating point",
                    "Keep the Prometheus alert-rate drift rule for this service active in every environment.",
                    f"Alert when the FLAG rate runs above 5x the validated rate; recall at the saved threshold is "
                    f"{tm['recall']:.1%}.",
                    "Rule and promtool tests are committed (deploy/observability).",
                    "Detects drift before investigators lose trust in the queue.",
                    "Proposed: from first deployment",
                    "deploy/observability/alerts.yml",
                ),
            ],
        ),
    }
    pal = [ROSE, FUCHSIA, TEAL, AMBER]
    feed["chart_specs"] = [
        {
            "file": "stage_a.png",
            "table": "stage_a",
            "x": "candidate",
            "ys": ["test_pr_auc"],
            "type": "hbar",
            "title": "Stage A candidates - test PR-AUC",
        },
        {
            "file": "cv_folds.png",
            "table": "cv_folds",
            "x": "fold",
            "ys": [c for c in cv_df.columns if c not in ("variant", "fold")],
            "type": "line",
            "title": "Stage B cross-validation PR-AUC by fold",
        },
        {
            "file": "shap.png",
            "table": "shap",
            "x": "feature",
            "ys": ["mean_abs_shap"],
            "type": "hbar",
            "title": "Top 10 drivers (mean |SHAP|)",
        },
        {
            "file": "financial.png",
            "table": "financial",
            "x": "line",
            "ys": ["value_usd"],
            "type": "hbar",
            "title": "ASSUMPTION scenario lines (USD)",
        },
    ]
    feed["palette"] = pal
    feed["excel_charts"] = {
        "Stage A candidate ranking": {
            "type": "bar",
            "title": "Test PR-AUC by candidate",
            "series_cols": [3],
            "cat_col": 2,
        }
    }
    feed["live"] = [
        {
            "label": "Gate checks met (filtered rows)",
            "table": "criteria",
            "col": "result",
            "agg": "count_true",
        },
        {
            "label": "Best variant PR-AUC (filtered)",
            "table": "variants",
            "col": "pr_auc",
            "agg": "max",
            "fmt": "num",
        },
        {"label": "Variants shown", "table": "variants", "col": "variant", "agg": "count", "fmt": "int"},
    ]
    feed["filter"] = {
        "col": "variant",
        "label": "Dataset variant",
        "values": [v["variant"] for v in variants],
    }
    feed["rollup"] = {
        "headline_label": "Test PR-AUC",
        "headline_value": f"{tm['pr_auc']:.4f}",
        "headline_raw": tm["pr_auc"],
        "champion": champ,
        "verdict": li["overall_verdict"],
        "criteria_met": met,
        "criteria_total": total,
        "fp_savings_usd": src["fp_dollar_savings"],
        "exposure_usd": src["tp_dollar_illustrative"],
        "investigator_hours": src["investigator_hours_saved"],
        "fewer_fp_alerts": src["fewer_fp_alerts"],
        "additional_cases": src["additional_real_cases_caught"],
        "source_files": files,
    }
    return feed


# ------------------------------------------------------------------------------------------- BP2
def feed_bp2(root: Path) -> dict:
    u = BY_CODE["BP2"]
    r = _j(root, _rel(u, "bp2_notebook3_validation_report_li_medium.json"))
    src = _j(root, _rel(BY_CODE["BP6"], "bp6_platform_source_data.json"))["bps"]["BP2"]["financial"]
    card = (root / _rel(u, u.card)).read_text(encoding="utf-8")
    for key in ("auto_typing_efficiency_savings", "typology_confirmation_value"):
        if f"${src[key]:,}" not in card:
            raise ValueError(f"BP2: {key} is not in the unit's own MODEL_CARD.md")
    f1 = r["test_metrics"]["macro_f1"]
    champ = r["champion_name"]
    cv = r["stage_b_cv_results"][champ]
    crit = criteria(root, u)
    met, total, ckpi = _criteria_kpi(crit, u)
    rep = r["after_classification_report"]
    per_class = pd.DataFrame(
        [
            {
                "typology": c,
                "precision": rep[c]["precision"],
                "recall": rep[c]["recall"],
                "f1_score": rep[c]["f1-score"],
                "support": int(rep[c]["support"]),
                "baseline_recall": r["before_after_recall_by_class"][c]["before_recall"],
            }
            for c in r["class_names"]
        ]
    )
    counts = pd.DataFrame([{"typology": k, "labelled_patterns": v} for k, v in r["class_counts"].items()])
    stage_a = pd.DataFrame(
        [{"candidate": s["name"], "test_macro_f1": s["macro_f1"]} for s in r["stage_a_ranking"]]
    )
    folds: dict[int, dict[str, Any]] = {}
    for model, res in r["stage_b_cv_results"].items():
        for i, v in enumerate(res["fold_macro_f1s"], 1):
            folds.setdefault(i, {"fold": f"Fold {i}"})[model] = v
    cv_df = pd.DataFrame(list(folds.values()))
    shap = pd.DataFrame(
        [{"feature": k, "mean_abs_shap": v} for k, v in r["shap_mean_abs_importance"].items()][:10]
    )
    fin = pd.DataFrame(
        [
            {
                "line": "Auto-typing efficiency savings (ASSUMPTION)",
                "value_usd": src["auto_typing_efficiency_savings"],
            },
            {
                "line": "Typology confirmation value (ASSUMPTION)",
                "value_usd": src["typology_confirmation_value"],
            },
        ]
    )
    tables = {
        "criteria": {"title": "Documented gate checks", "df": crit},
        "per_class": {"title": "Per-typology test results", "df": per_class},
        "class_counts": {"title": "Labelled patterns by typology", "df": counts},
        "stage_a": {"title": "Stage A candidate ranking", "df": stage_a},
        "cv_folds": {"title": "Stage B cross-validation by fold", "df": cv_df},
        "shap": {"title": "Top 10 drivers (mean absolute SHAP)", "df": shap},
        "financial": {"title": "Financial scenario lines (ASSUMPTION)", "df": fin},
    }
    kpis = [
        {
            "label": "Test macro-F1",
            "value": f"{f1:.4f}",
            "note": f"{champ} over {len(r['class_names'])} typologies",
            "tone": _tone(r["overall_verdict"]),
        },
        {
            "label": "Single-typology baseline macro-F1",
            "value": f"{r['before_macro_f1']:.4f}",
            "note": f"always '{r['before_baseline_typology']}'",
        },
        {
            "label": "CV mean macro-F1",
            "value": f"{cv['mean_macro_f1']:.4f}",
            "note": f"95% interval {cv['ci95_low']:.4f} to {cv['ci95_high']:.4f}",
        },
        {
            "label": "Two-gate verdict",
            "value": r["overall_verdict"],
            "note": "Gate 1 structural + Gate 2 statistical",
            "tone": _tone(r["overall_verdict"]),
        },
        ckpi,
        {
            "label": "Auto-typing savings (ASSUMPTION)",
            "value": money(src["auto_typing_efficiency_savings"]),
            "note": f"${src['auto_typing_efficiency_savings']:,}; +{src['more_cases_auto_typed']:,} cases auto-typed",
            "tone": "warning",
        },
        {
            "label": "Typology confirmation value (ASSUMPTION)",
            "value": money(src["typology_confirmation_value"]),
            "note": f"${src['typology_confirmation_value']:,}; {src['cases_old_rule_missed']:,} cases the old rule missed",
            "tone": "warning",
        },
        {
            "label": "Test patterns",
            "value": f"{int(per_class['support'].sum()):,}",
            "note": "held-out labelled patterns",
        },
    ]
    files = [
        _rel(u, "bp2_notebook3_validation_report_li_medium.json"),
        _rel(u, u.card) + " (financial ASSUMPTION lines)",
    ]
    feed: dict[str, Any] = {
        "code": "BP2",
        "title": f"BP2 - {u.title}",
        "subtitle": u.question,
        "verdict": f"{r['overall_verdict']} - {met} of {total} documented gate checks met",
        "verdict_tone": _tone(r["overall_verdict"]),
        "meta": [
            f"Champion {champ}",
            "Variant LI-Medium",
            f"Results saved {r['generated_at_utc'][:10]}",
            "IBM synthetic AML data",
        ],
        "headline": f"{champ} classifies {len(r['class_names'])} laundering typologies with a test macro-F1 of {f1:.4f}, "
        f"against {r['before_macro_f1']:.4f} for the single-typology baseline; verdict {r['overall_verdict']}. ASSUMPTION "
        f"lines: {money(src['auto_typing_efficiency_savings'])} auto-typing and {money(src['typology_confirmation_value'])} "
        "typology confirmation, kept separate.",
        "kpis": kpis,
        "sections": [
            {
                "title": "Typology classification result",
                "bullets": [
                    f"Test macro-F1 {f1:.4f} vs {r['before_macro_f1']:.4f} for always guessing {r['before_baseline_typology']}.",
                    f"Cross-validation mean {cv['mean_macro_f1']:.4f} (95% interval {cv['ci95_low']:.4f} to {cv['ci95_high']:.4f}).",
                ]
                + [
                    f"{row.typology}: recall {row.recall:.1%} (baseline {row.baseline_recall:.0%}), support {row.support:,}."
                    for row in per_class.itertuples()
                ],
                "charts": ["per_class.png", "cv_folds.png"],
                "tables": ["per_class", "class_counts", "stage_a", "cv_folds"],
            },
            {
                "title": "Documented gate checks",
                "bullets": [
                    f"{met} of {total} documented gate checks met (overall verdict {r['overall_verdict']})."
                ],
                "charts": [],
                "tables": ["criteria"],
            },
            {
                "title": "Drivers",
                "bullets": [f"Largest driver by mean absolute SHAP: {shap.iloc[0]['feature']}."],
                "charts": ["shap.png"],
                "tables": ["shap"],
            },
            {
                "title": "Financial scenarios (ASSUMPTION)",
                "bullets": [
                    f"Auto-typing efficiency {money(src['auto_typing_efficiency_savings'])} (${src['auto_typing_efficiency_savings']:,}).",
                    f"Typology confirmation {money(src['typology_confirmation_value'])} (${src['typology_confirmation_value']:,}).",
                    "Kept on separate lines - different unit bases.",
                ],
                "charts": [],
                "tables": ["financial"],
            },
        ],
        "tables": tables,
        "assumptions": [
            "Synthetic data: dataset-specific benchmark, not evidence of live-bank performance.",
            "Dollar figures are the notebook's ASSUMPTION scenarios, not realised savings.",
        ],
        "footer": _footer("BP2"),
        "data_source": _data_source(
            u,
            [
                {"label": "Typologies", "value": str(len(r["class_names"]))},
                {"label": "Champion", "value": champ},
                {"label": "Verdict", "value": r["overall_verdict"]},
            ],
            files,
        ),
        "recommendations": _recs(
            u,
            [
                (
                    "High",
                    "Raise recall on the weakest typology",
                    "Add typology-specific features for the class with the lowest test recall.",
                    f"Lowest class recall today: {per_class['recall'].min():.1%}; report the new value per class.",
                    "Feature work only; the classifier and tests are in place.",
                    "Investigators rely on the typology label to route cases.",
                    "Proposed: next model review cycle",
                    _rel(u, "bp2_notebook3_validation_report_li_medium.json"),
                ),
            ],
        ),
    }
    feed["chart_specs"] = [
        {
            "file": "per_class.png",
            "table": "per_class",
            "x": "typology",
            "ys": ["recall", "baseline_recall"],
            "type": "bar",
            "title": "Recall by typology - model vs single-typology baseline",
        },
        {
            "file": "cv_folds.png",
            "table": "cv_folds",
            "x": "fold",
            "ys": [c for c in cv_df.columns if c != "fold"],
            "type": "line",
            "title": "Stage B cross-validation macro-F1 by fold",
        },
        {
            "file": "shap.png",
            "table": "shap",
            "x": "feature",
            "ys": ["mean_abs_shap"],
            "type": "hbar",
            "title": "Top 10 drivers (mean |SHAP|)",
        },
    ]
    feed["excel_charts"] = {
        "Per-typology test results": {
            "type": "bar",
            "title": "Recall by typology",
            "series_cols": [3, 6],
            "cat_col": 1,
        }
    }
    feed["live"] = [
        {"label": "Gate checks met", "table": "criteria", "col": "result", "agg": "count_true"},
        {"label": "Typologies", "table": "per_class", "col": "typology", "agg": "count", "fmt": "int"},
        {"label": "Test patterns", "table": "per_class", "col": "support", "agg": "sum", "fmt": "int"},
    ]
    feed["filter"] = None
    feed["rollup"] = {
        "headline_label": "Test macro-F1",
        "headline_value": f"{f1:.4f}",
        "headline_raw": f1,
        "champion": champ,
        "verdict": r["overall_verdict"],
        "criteria_met": met,
        "criteria_total": total,
        "auto_typing_usd": src["auto_typing_efficiency_savings"],
        "confirmation_usd": src["typology_confirmation_value"],
        "source_files": files,
    }
    return feed


# ------------------------------------------------------------------------------------------- BP3
def feed_bp3(root: Path) -> dict:
    u = BY_CODE["BP3"]
    r = _j(root, _rel(u, "bp3_notebook3_validation_report_li_medium.json"))
    lift = r["test_metrics"]["lift_ratio"]
    bs = r["bootstrap"]
    crit = criteria(root, u)
    met, total, ckpi = _criteria_kpi(crit, u)
    signals = pd.DataFrame(
        [
            {
                "signal": s["signal"],
                "threshold": s.get("threshold"),
                "test_flagged": s.get("n_test_flagged"),
                "flagged_exposed": s.get("n_test_flagged_exposed"),
                "exposure_rate": s.get("flagged_exposure_rate"),
                "lift_ratio": s.get("lift_ratio"),
            }
            for s in r["stage_results"]
        ]
    )
    graph = pd.DataFrame(
        [
            {"measure": "Accounts (graph nodes)", "value": r["n_nodes"]},
            {"measure": "Distinct edges", "value": r["n_distinct_edges"]},
            {"measure": "Transaction edges", "value": r["n_transaction_edges"]},
            {"measure": "Train accounts", "value": r["n_train_nodes"]},
            {"measure": "Test accounts", "value": r["n_test_nodes"]},
        ]
    )
    boot = pd.DataFrame(
        [
            {"statistic": "Resamples", "value": float(bs["n_resamples"])},
            {"statistic": "Invalid resamples", "value": float(bs["n_invalid_resamples"])},
            {"statistic": "Bootstrap mean", "value": bs["bootstrap_mean"]},
            {"statistic": "CI95 low", "value": bs["ci95_low"]},
            {"statistic": "CI95 high", "value": bs["ci95_high"]},
        ]
    )
    tables = {
        "criteria": {"title": "Documented gate checks", "df": crit},
        "signals": {"title": "Candidate structural signals (test split)", "df": signals},
        "bootstrap": {"title": "Bootstrap of the champion lift", "df": boot},
        "graph": {"title": "Graph scale", "df": graph},
    }
    kpis = [
        {
            "label": "Network-lift ratio",
            "value": f"{lift:.2f}x",
            "note": r["champion_name"],
            "tone": _tone(r["overall_verdict"]),
        },
        {
            "label": "Bootstrap 95% CI",
            "value": f"{bs['ci95_low']:.3f}x to {bs['ci95_high']:.3f}x",
            "note": f"{bs['n_resamples']:,} resamples, {bs['n_invalid_resamples']} invalid",
        },
        {
            "label": "Base rate",
            "value": f"{r['base_rate_all']:.3%}",
            "note": "accounts touching a laundering transaction",
        },
        {
            "label": "Two-gate verdict",
            "value": r["overall_verdict"],
            "note": "Gate 1 structural + Gate 2 bootstrap",
            "tone": _tone(r["overall_verdict"]),
        },
        ckpi,
        {"label": "Accounts (graph nodes)", "value": f"{r['n_nodes']:,}", "note": "LI-Medium payment graph"},
        {
            "label": "Distinct edges",
            "value": f"{r['n_distinct_edges']:,}",
            "note": f"{r['n_transaction_edges']:,} transaction edges",
        },
        {
            "label": "Dollar figure",
            "value": "None claimed",
            "note": "no sourced per-account investigation cost (RULE_CARD.md)",
        },
    ]
    files = [_rel(u, "bp3_notebook3_validation_report_li_medium.json")]
    best = signals.sort_values("lift_ratio", ascending=False).iloc[0]
    feed: dict[str, Any] = {
        "code": "BP3",
        "title": f"BP3 - {u.title}",
        "subtitle": u.question,
        "verdict": f"{r['overall_verdict']} - {met} of {total} documented gate checks met",
        "verdict_tone": _tone(r["overall_verdict"]),
        "meta": [
            "No trained model - structural rule",
            "Variant LI-Medium",
            f"Results saved {r['generated_at_utc'][:10]}",
            "IBM synthetic AML data",
        ],
        "headline": f"Accounts two hops from a train-flagged account are {lift:.2f}x as likely to touch laundering as the "
        f"{r['base_rate_all']:.3%} base rate (bootstrap 95% CI {bs['ci95_low']:.3f}x to {bs['ci95_high']:.3f}x) on a graph of "
        f"{r['n_nodes']:,} accounts and {r['n_distinct_edges']:,} edges; verdict {r['overall_verdict']}. No dollar figure is claimed.",
        "kpis": kpis,
        "sections": [
            {
                "title": "Network signal result",
                "bullets": [
                    f"Champion signal: {r['champion_name']}, network-lift ratio {lift:.2f}x.",
                    f"Strongest of {len(signals)} candidate signals on the test split ({best['signal']}).",
                    f"Train/test accounts: {r['n_train_nodes']:,} / {r['n_test_nodes']:,}.",
                ],
                "charts": ["signals.png"],
                "tables": ["signals", "bootstrap", "graph"],
            },
            {
                "title": "Documented gate checks",
                "bullets": [
                    f"{met} of {total} documented gate checks met (overall verdict {r['overall_verdict']})."
                ],
                "charts": [],
                "tables": ["criteria"],
            },
        ],
        "tables": tables,
        "assumptions": [
            "Synthetic data: dataset-specific benchmark, not evidence of live-bank performance.",
            "No dollar figure: no sourced per-account investigation-cost basis exists for this unit.",
        ],
        "footer": _footer("BP3"),
        "data_source": _data_source(
            u,
            [
                {"label": "Accounts", "value": f"{r['n_nodes']:,}"},
                {"label": "Edges", "value": f"{r['n_distinct_edges']:,}"},
                {"label": "Verdict", "value": r["overall_verdict"]},
            ],
            files,
        ),
        "recommendations": _recs(
            u,
            [
                (
                    "Medium",
                    "Route 2-hop neighbours of confirmed cases to the graph queue",
                    "Use the rule's ego-network output as a reserved investigation tier in case management.",
                    f"Track the confirmed-case rate in that tier against the {r['base_rate_all']:.3%} base rate.",
                    "The rule service and case-management ingestion already exist.",
                    "Investigators see connected accounts instead of isolated alerts.",
                    "Proposed: after the first case-management release",
                    _rel(u, "bp3_notebook3_validation_report_li_medium.json"),
                ),
            ],
        ),
    }
    feed["chart_specs"] = [
        {
            "file": "signals.png",
            "table": "signals",
            "x": "signal",
            "ys": ["lift_ratio"],
            "type": "hbar",
            "title": "Lift ratio by candidate signal (test split)",
        },
    ]
    feed["excel_charts"] = {
        "Candidate structural signals (test split)": {
            "type": "bar",
            "title": "Lift ratio by signal",
            "series_cols": [6],
            "cat_col": 1,
        }
    }
    feed["live"] = [
        {"label": "Gate checks met", "table": "criteria", "col": "result", "agg": "count_true"},
        {"label": "Best candidate lift", "table": "signals", "col": "lift_ratio", "agg": "max", "fmt": "x"},
        {"label": "Candidate signals", "table": "signals", "col": "signal", "agg": "count", "fmt": "int"},
    ]
    feed["filter"] = None
    feed["rollup"] = {
        "headline_label": "Network-lift ratio",
        "headline_value": f"{lift:.2f}x",
        "headline_raw": lift,
        "champion": r["champion_name"],
        "verdict": r["overall_verdict"],
        "criteria_met": met,
        "criteria_total": total,
        "n_nodes": r["n_nodes"],
        "n_edges": r["n_distinct_edges"],
        "source_files": files,
    }
    return feed


# ------------------------------------------------------------------------------------------- BP6
def feed_bp6(root: Path) -> dict:
    u = BY_CODE["BP6"]
    v = _j(root, _rel(u, "bp6_notebook3_platform_validation_report.json"))
    src = _j(root, _rel(u, "bp6_platform_source_data.json"))
    roll = v["master_rollup"]
    c1, c2 = roll["benefit_category_1_fp_reduction_savings"], roll["benefit_category_2_tp_uplift_value"]
    c3 = roll["benefit_category_3_bp2_typology_lines"]
    crit = criteria(root, u)
    met, total, ckpi = _criteria_kpi(crit, u)
    lines = pd.DataFrame(
        [
            {
                "unit": b,
                "fp_reduction_usd": c1[b.lower()],
                "exposure_scenario_usd": c2[b.lower()],
                "investigator_hours": src["bps"][b]["financial"]["investigator_hours_saved"],
                "fewer_fp_alerts": src["bps"][b]["financial"]["fewer_fp_alerts"],
                "additional_cases": src["bps"][b]["financial"]["additional_real_cases_caught"],
            }
            for b in ("BP1", "BP4", "BP5")
        ]
    )
    verdicts = pd.DataFrame(
        [
            {"unit": b, "name": src["bps"][b]["name"], "phase": src["bps"][b]["phase"], "verdict": vv}
            for b, vv in roll["all_bps_verdict_summary"].items()
        ]
    )
    cat = pd.DataFrame(
        [
            {"category": "1 False-positive reduction (BP1+BP4+BP5)", "value_usd": c1["total_usd"]},
            {"category": "2 Exposure scenario (BP1+BP4+BP5)", "value_usd": c2["total_usd"]},
            {"category": "3a BP2 auto-typing", "value_usd": c3["auto_typing_efficiency_savings_usd"]},
            {"category": "3b BP2 typology confirmation", "value_usd": c3["typology_confirmation_value_usd"]},
        ]
    )
    tables = {
        "criteria": {"title": "Documented gate checks", "df": crit},
        "lines": {"title": "Benefit lines by unit (ASSUMPTION)", "df": lines},
        "categories": {"title": "Benefit categories - never blended (ASSUMPTION)", "df": cat},
        "verdicts": {"title": "Unit verdicts", "df": verdicts},
    }
    passed = sum(x == "PASS" for x in roll["all_bps_verdict_summary"].values())
    kpis = [
        {
            "label": "FP-reduction savings total (ASSUMPTION)",
            "value": money(c1["total_usd"]),
            "note": f"${c1['total_usd']:,}; BP1+BP4+BP5",
            "tone": "warning",
        },
        {
            "label": "Investigator hours total",
            "value": f"{c1['total_investigator_hours_saved']:,}",
            "note": f"{c1['total_fewer_fp_alerts']:,} fewer false-positive alerts total",
        },
        {
            "label": "Exposure scenario total (ASSUMPTION)",
            "value": money(c2["total_usd"]),
            "note": f"${c2['total_usd']:,}; never added to the line above",
            "tone": "warning",
        },
        {
            "label": "Additional positive examples total",
            "value": f"{c2['total_additional_cases_caught']:,}",
            "note": "BP1+BP4+BP5",
        },
        {
            "label": "Reconciliation verdict",
            "value": v["overall_verdict"],
            "note": f"{passed} of {len(roll['all_bps_verdict_summary'])} unit verdicts PASS",
            "tone": _tone(v["overall_verdict"]),
        },
        ckpi,
        {
            "label": "BP2 auto-typing (ASSUMPTION)",
            "value": money(c3["auto_typing_efficiency_savings_usd"]),
            "note": f"${c3['auto_typing_efficiency_savings_usd']:,}; own line",
            "tone": "warning",
        },
        {
            "label": "BP2 typology confirmation (ASSUMPTION)",
            "value": money(c3["typology_confirmation_value_usd"]),
            "note": f"${c3['typology_confirmation_value_usd']:,}; own line",
            "tone": "warning",
        },
    ]
    files = [
        _rel(u, "bp6_notebook3_platform_validation_report.json"),
        _rel(u, "bp6_platform_source_data.json"),
    ]
    feed: dict[str, Any] = {
        "code": "BP6",
        "title": f"BP6 - {u.title}",
        "subtitle": u.question,
        "verdict": f"{v['overall_verdict']} - {met} of {total} documented gate checks met",
        "verdict_tone": _tone(v["overall_verdict"]),
        "meta": [
            "Pure roll-up of BP1-BP5",
            f"Results saved {v['generated_at_utc'][:10]}",
            "IBM synthetic AML data",
        ],
        "headline": f"BP1-BP5 reconcile exactly: {passed} of {len(roll['all_bps_verdict_summary'])} unit verdicts PASS. ASSUMPTION "
        f"scenarios, never blended: false-positive reduction {money(c1['total_usd'])} ({c1['total_investigator_hours_saved']:,} "
        f"investigator hours), exposure scenario {money(c2['total_usd'])} ({c2['total_additional_cases_caught']:,} additional "
        f"positive examples), BP2 lines {money(c3['auto_typing_efficiency_savings_usd'])} and "
        f"{money(c3['typology_confirmation_value_usd'])}.",
        "kpis": kpis,
        "sections": [
            {
                "title": "Benefit categories (ASSUMPTION)",
                "bullets": [
                    f"BP1 FP-reduction line {money(c1['bp1'])}, BP4 FP-reduction line {money(c1['bp4'])}, "
                    f"BP5 FP-reduction line {money(c1['bp5'])}.",
                    f"BP1 exposure line {money(c2['bp1'])}, BP4 exposure line {money(c2['bp4'])}, BP5 exposure line {money(c2['bp5'])}.",
                    "Categories are kept apart: different bases, never summed together.",
                ],
                "charts": ["lines.png"],
                "tables": ["categories", "lines"],
            },
            {
                "title": "Reconciliation and unit verdicts",
                "bullets": [
                    f"{met} of {total} documented gate checks met; every total equals the sum of its unit lines.",
                    "Cost context: not sourced, so no net figure is shown.",
                ],
                "charts": [],
                "tables": ["verdicts", "criteria"],
            },
        ],
        "tables": tables,
        "assumptions": [
            "Every dollar figure is an ASSUMPTION scenario carried unchanged from the unit that computed it.",
            "No cost basis is sourced, so no net benefit is stated.",
        ],
        "footer": _footer("BP6"),
        "data_source": _data_source(
            u,
            [
                {"label": "Units rolled up", "value": "BP1-BP5"},
                {"label": "Verdict", "value": v["overall_verdict"]},
            ],
            files,
        ),
        "recommendations": [],
    }
    feed["chart_specs"] = [
        {
            "file": "lines.png",
            "table": "lines",
            "x": "unit",
            "ys": ["fp_reduction_usd", "exposure_scenario_usd"],
            "type": "bar",
            "title": "ASSUMPTION benefit lines by unit (USD)",
        },
    ]
    feed["excel_charts"] = {
        "Benefit lines by unit (ASSUMPTION)": {
            "type": "bar",
            "title": "Benefit lines by unit",
            "series_cols": [2, 3],
            "cat_col": 1,
        }
    }
    feed["live"] = [
        {"label": "Gate checks met", "table": "criteria", "col": "result", "agg": "count_true"},
        {
            "label": "FP-reduction lines (sum of rows)",
            "table": "lines",
            "col": "fp_reduction_usd",
            "agg": "sum",
            "fmt": "usd",
        },
        {
            "label": "Exposure lines (sum of rows)",
            "table": "lines",
            "col": "exposure_scenario_usd",
            "agg": "sum",
            "fmt": "usd",
        },
    ]
    feed["filter"] = None
    feed["rollup"] = {
        "headline_label": "Reconciliation verdict",
        "headline_value": v["overall_verdict"],
        "headline_raw": v["overall_verdict"],
        "champion": "Pure roll-up (no model)",
        "verdict": v["overall_verdict"],
        "criteria_met": met,
        "criteria_total": total,
        "fp_total_usd": c1["total_usd"],
        "exposure_total_usd": c2["total_usd"],
        "hours_total": c1["total_investigator_hours_saved"],
        "cases_total": c2["total_additional_cases_caught"],
        "source_files": files,
    }
    return feed


def unit_feed(root: Path, code: str) -> dict:
    if code in ("BP1", "BP4", "BP5"):
        return feed_binary(root, BY_CODE[code])
    return {"BP2": feed_bp2, "BP3": feed_bp3, "BP6": feed_bp6}[code](root)


# ------------------------------------------------------------------------------------------- roll-up feed
def rollup_record(feed: dict, digest: str) -> dict:
    u = BY_CODE[feed["code"]]
    return {"unit": u.code, "title": u.title, "question": u.question, **feed["rollup"], "feed_sha256": digest}


def feed_rollup(records: list[dict]) -> dict:
    """Executive roll-up from the per-unit <unit>_rollup.json records only."""
    by = {r["unit"]: r for r in records}
    met = sum(r["criteria_met"] for r in records)
    total = sum(r["criteria_total"] for r in records)
    units = pd.DataFrame(
        [
            {
                "unit": r["unit"],
                "business_problem": r["title"],
                "question": r["question"],
                "champion": r["champion"],
                "headline_metric": r["headline_label"],
                "headline_value": r["headline_value"],
                "verdict": r["verdict"],
                "criteria_met": r["criteria_met"],
                "criteria_total": r["criteria_total"],
            }
            for r in records
        ]
    )
    b6 = by["BP6"]
    fin = pd.DataFrame(
        [
            {
                "unit": b,
                "fp_reduction_usd": by[b]["fp_savings_usd"],
                "exposure_scenario_usd": by[b]["exposure_usd"],
                "investigator_hours": by[b]["investigator_hours"],
                "additional_cases": by[b]["additional_cases"],
            }
            for b in ("BP1", "BP4", "BP5")
        ]
    )
    crit = pd.DataFrame(
        [{"unit": r["unit"], "met": r["criteria_met"], "total": r["criteria_total"]} for r in records]
    )
    tables = {
        "units": {"title": "The six business problems", "df": units},
        "criteria": {"title": "Documented gate checks by unit", "df": crit},
        "financial": {"title": "ASSUMPTION benefit lines by unit", "df": fin},
    }
    passes = sum(r["verdict"] == "PASS" for r in records)
    kpis = [
        {
            "label": "Documented gate checks met",
            "value": f"{met} of {total}",
            "note": "primary variant of every unit",
            "tone": "good" if met == total else "critical",
        },
        {
            "label": "Unit verdicts PASS",
            "value": f"{passes} of {len(records)}",
            "note": "BP1-BP6",
            "tone": "good" if passes == len(records) else "critical",
        },
        {"label": "BP1 test PR-AUC", "value": by["BP1"]["headline_value"], "note": by["BP1"]["champion"]},
        {"label": "BP2 test macro-F1", "value": by["BP2"]["headline_value"], "note": by["BP2"]["champion"]},
        {
            "label": "BP3 network-lift ratio",
            "value": by["BP3"]["headline_value"],
            "note": "2-hop proximity rule",
        },
        {"label": "BP4 test PR-AUC", "value": by["BP4"]["headline_value"], "note": by["BP4"]["champion"]},
        {"label": "BP5 test PR-AUC", "value": by["BP5"]["headline_value"], "note": by["BP5"]["champion"]},
        {
            "label": "FP-reduction savings total (ASSUMPTION)",
            "value": money(b6["fp_total_usd"]),
            "note": f"${b6['fp_total_usd']:,}; {b6['hours_total']:,} investigator hours",
            "tone": "warning",
        },
        {
            "label": "Exposure scenario total (ASSUMPTION)",
            "value": money(b6["exposure_total_usd"]),
            "note": f"${b6['exposure_total_usd']:,}; {b6['cases_total']:,} additional positive examples",
            "tone": "warning",
        },
    ]
    feed: dict[str, Any] = {
        "code": "ROLLUP",
        "title": "IBM AML RiskIQ - Executive roll-up",
        "subtitle": "Six AML business problems on IBM's synthetic transactions, in one view",
        "verdict": f"{passes} of {len(records)} units PASS - {met} of {total} documented gate checks met",
        "verdict_tone": "good" if passes == len(records) and met == total else "critical",
        "meta": ["BP1-BP6", "Read from each unit's roll-up feed", "IBM synthetic AML data"],
        "headline": f"All {len(records)} units are validated on their own saved results ({met} of {total} documented gate checks met). "
        f"BP1 test PR-AUC {by['BP1']['headline_value']}, BP2 test macro-F1 {by['BP2']['headline_value']}, BP3 network-lift ratio "
        f"{by['BP3']['headline_value']}, BP4 test PR-AUC {by['BP4']['headline_value']}, BP5 test PR-AUC {by['BP5']['headline_value']}; "
        f"BP6 reconciles them exactly. ASSUMPTION scenarios: {money(b6['fp_total_usd'])} false-positive reduction and "
        f"{money(b6['exposure_total_usd'])} exposure, never blended.",
        "kpis": kpis,
        "sections": [
            {
                "title": "Business problems",
                "bullets": [
                    f"{r['unit']} {r['title']}: {r['headline_label']} {r['headline_value']}, verdict {r['verdict']}."
                    for r in records
                ],
                "charts": ["criteria.png"],
                "tables": ["units", "criteria"],
            },
            {
                "title": "ASSUMPTION benefit lines",
                "bullets": [
                    f"False-positive reduction total {money(b6['fp_total_usd'])} (${b6['fp_total_usd']:,}).",
                    f"Exposure scenario total {money(b6['exposure_total_usd'])} (${b6['exposure_total_usd']:,}).",
                    "Both are illustrative scenarios on synthetic data, kept on separate lines.",
                ],
                "charts": ["financial.png"],
                "tables": ["financial"],
            },
        ],
        "tables": tables,
        "assumptions": [
            "Every figure is copied from a unit's own roll-up feed; the roll-up computes only sums and counts.",
            "Dollar figures are ASSUMPTION scenarios, not realised savings.",
        ],
        "footer": _footer("ROLLUP"),
        "data_source": {
            "footer": "ROLLUP | IBM AML synthetic data | read from the six unit roll-up feeds | dollar figures are ASSUMPTION scenarios",
            "about_title": "About the data",
            "about": "This roll-up reads only the six <unit>_rollup.json files in 99_Executive_Rollup/artifacts/, each written from "
            "that unit's saved results, so every figure equals the unit's own report.",
            "facts": [
                {"label": "Units", "value": str(len(records))},
                {"label": "Gate checks", "value": f"{met} of {total}"},
            ],
            "table": pd.DataFrame(
                [
                    {
                        "item": r["unit"],
                        "detail": "; ".join(r["source_files"]) + f" (feed {r['feed_sha256'][:16]})",
                    }
                    for r in records
                ]
            ),
        },
        "recommendations": [],
    }
    feed["chart_specs"] = [
        {
            "file": "criteria.png",
            "table": "criteria",
            "x": "unit",
            "ys": ["met", "total"],
            "type": "bar",
            "title": "Documented gate checks met by unit",
        },
        {
            "file": "financial.png",
            "table": "financial",
            "x": "unit",
            "ys": ["fp_reduction_usd", "exposure_scenario_usd"],
            "type": "bar",
            "title": "ASSUMPTION benefit lines by unit (USD)",
        },
    ]
    feed["excel_charts"] = {
        "Documented gate checks by unit": {
            "type": "bar",
            "title": "Gate checks by unit",
            "series_cols": [2, 3],
            "cat_col": 1,
        }
    }
    feed["live"] = [
        {
            "label": "Gate checks met (sum of rows)",
            "table": "criteria",
            "col": "met",
            "agg": "sum",
            "fmt": "int",
        },
        {"label": "Units", "table": "units", "col": "unit", "agg": "count", "fmt": "int"},
    ]
    feed["filter"] = None
    feed["summary"] = {
        "criteria_met": met,
        "criteria_total": total,
        "units_pass": passes,
        "units": len(records),
    }
    return feed


def slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")
