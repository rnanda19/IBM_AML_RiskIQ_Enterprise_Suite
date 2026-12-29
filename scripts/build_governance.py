"""Build the governance pack (governance/) and the platform config (config/) from what the repository contains.

Every row comes from a committed file: the saved validation reports, the unit report feeds, the committed model
artifacts and their SHA-256 sidecars, docs/audit/DEFECT_REGISTER.md, the notebooks' documented input schema, the
pinned requirements and the recorded corrections. Nothing is invented; anything that needs the raw data (file sizes
and hashes of the raw CSVs, data-quality results) is marked "pending laptop run" with the generator named.

    python scripts/build_governance.py           # write governance/ and config/
    python scripts/build_governance.py --check   # CI: fail if anything is out of date
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from aml_riskiq.reporting import unit_feeds as uf  # noqa: E402

GOV, CFG = ROOT / "governance", ROOT / "config"
PENDING = "pending laptop run"
SOURCE_URL = "https://www.kaggle.com/datasets/ealtman2019/ibm-transactions-for-anti-money-laundering-aml"

# The input schema the notebooks document (notebooks/bp1_transaction_monitoring_detection/
# 01_business_understanding_policy_SINGLE_CELL.py, TRANS_DTYPES, header row inspected 2026-09-29).
RAW_COLUMNS = [
    ("Timestamp", "string", "Transaction date and time"),
    ("From Bank", "string", "Sending bank identifier"),
    ("Account", "string", "Sending account identifier"),
    ("To Bank", "string", "Receiving bank identifier"),
    ("Account.1", "string", "Receiving account identifier (pandas renames the duplicate 'Account' header)"),
    ("Amount Received", "float64", "Amount received, in the receiving currency"),
    ("Receiving Currency", "category", "Currency of the amount received"),
    ("Amount Paid", "float64", "Amount paid, in the payment currency"),
    ("Payment Currency", "category", "Currency of the amount paid"),
    ("Payment Format", "category", "Payment channel (e.g. wire, ACH, cheque) as recorded by the simulator"),
    ("Is Laundering", "int8", "Ground-truth label: 1 = part of a simulated laundering pattern, 0 = not"),
]

# Figures corrected during the section 1 / 11 passes (PR #44 and #45), as recorded in CHANGELOG.md and MODEL_REGISTRY.md.
CORRECTIONS = [
    (
        "2026-12-29",
        "#44",
        "MODEL_REGISTRY.md",
        "BP2 champion artifact size / SHA-256",
        "24,723,702 bytes / ce0d4b01...",
        "24,723,780 bytes / 138fc594...",
        "The listed size and hash did not match the committed file; the SHA-256 sidecar and tests verify the new value.",
    ),
    (
        "2026-12-29",
        "#44",
        "README.md badge",
        "Supported Python versions",
        "3.10 | 3.11",
        "3.11 | 3.12",
        "CI runs the tests on Python 3.11 and 3.12 (pyproject requires >= 3.11).",
    ),
    (
        "2026-12-29",
        "#44",
        "README.md / architecture",
        "Test count",
        "296 tests",
        "481 tests",
        "The suite had grown; the count is now the real pytest count at that commit.",
    ),
]


def _csv(rows: list[dict], cols: list[str]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c, "") for c in cols})
    return buf.getvalue()


def _j(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _reports(u: uf.Unit) -> list[tuple[str, str]]:
    """(variant, relative path) of every saved validation report of a unit."""
    if u.code == "BP6":
        return [("Platform", f"reports/{u.legacy}/bp6_notebook3_platform_validation_report.json")]
    out = []
    for variant, tag in (("LI-Medium", "li_medium"), ("HI-Small", "hi_small")):
        rel = f"reports/{u.legacy}/{u.code.lower()}_notebook3_validation_report_{tag}.json"
        if (ROOT / rel).exists():
            out.append((variant, rel))
    return out


def model_inventory() -> dict:
    models = []
    for u in uf.UNITS:
        (_v, rel), *_ = _reports(u)
        r = _j(rel)
        arts = []
        mdir = ROOT / "models" / u.legacy
        for f in sorted(mdir.glob("*")) if mdir.is_dir() else []:
            if f.suffix in (".pkl", ".json", ".parquet") and (mdir / (f.name + ".sha256")).exists():
                recorded = (mdir / (f.name + ".sha256")).read_text(encoding="utf-8").split()[0]
                arts.append(
                    {
                        "path": f"models/{u.legacy}/{f.name}",
                        "bytes": f.stat().st_size,
                        "sha256_sidecar": recorded,
                        "sidecar_matches_file": recorded == _sha(f),
                    }
                )
        models.append(
            {
                "model_id": f"AML-{u.code}-001",
                "name": u.title,
                "business_problem": u.code,
                "question": u.question,
                "owner": "Model owner (portfolio)",
                "champion": r.get("champion_name", "Pure roll-up (no model)"),
                "primary_variant": uf.primary_variant(u),
                "decision_threshold": r.get("selected_threshold"),
                "validation_verdict": r["overall_verdict"],
                "gate1_verdict": r.get("gate1_verdict"),
                "gate2_verdict": r.get("gate2_verdict"),
                "results_generated_utc": r["generated_at_utc"],
                "validation_reports": [p for _v2, p in _reports(u)],
                "policy_file": f"{u.folder}/config/{u.code.lower()}_policy.json",
                "card": f"reports/{u.legacy}/{u.card}",
                "artifacts": arts,
            }
        )
    return {
        "generated_from": "saved validation reports + committed artifacts and SHA-256 sidecars",
        "models": models,
    }


def findings() -> list[dict]:
    text = (ROOT / "docs/audit/DEFECT_REGISTER.md").read_text(encoding="utf-8")
    rows = []
    for m in re.finditer(
        r"^## (DEF-\d+) -- (.+?) \((Critical|High|Medium|Low)([^)]*)\)(?: -- (.+))?$", text, flags=re.M
    ):
        status = (m.group(5) or m.group(4).strip(" ,")).strip()
        rows.append(
            {
                "finding_id": m.group(1),
                "title": m.group(2).strip(),
                "severity": m.group(3),
                "status_as_recorded": status or "no status in the heading - see the register entry",
                "source": "docs/audit/DEFECT_REGISTER.md",
            }
        )
    return rows


def evidence() -> list[dict]:
    rows = []
    for u in uf.UNITS:
        feed = _j(f"{u.folder}/artifacts/{u.code}_report_feed.json")
        rec = _j(f"{uf.ROLLUP_FOLDER}/artifacts/{u.code}_rollup.json")
        for k in feed["kpis"]:
            rows.append(
                {
                    "unit": u.code,
                    "indicator": k["label"],
                    "value": k["value"],
                    "source_files": "; ".join(rec["source_files"]),
                    "feed": f"{u.folder}/artifacts/{u.code}_report_feed.json",
                    "feed_sha256": feed["feed_sha256"],
                }
            )
    summ = _j(f"{uf.ROLLUP_FOLDER}/artifacts/99_Executive_Rollup_summary.json")
    rows.append(
        {
            "unit": "ROLLUP",
            "indicator": "Documented gate checks met",
            "value": f"{summ['criteria_met']} of {summ['criteria_total']}",
            "source_files": "99_Executive_Rollup/artifacts/BP1-BP6_rollup.json",
            "feed": f"{uf.ROLLUP_FOLDER}/artifacts/99_Executive_Rollup_summary.json",
            "feed_sha256": summ["feed_sha256"],
        }
    )
    return rows


def data_dictionary() -> list[dict]:
    rows = [
        {
            "column": c,
            "level": "raw input",
            "dtype": t,
            "used_by": "BP1-BP5 notebooks",
            "description": d,
            "mean_abs_shap": "",
            "source": "notebooks/bp1_transaction_monitoring_detection/01_business_understanding_policy_SINGLE_CELL.py",
        }
        for c, t, d in RAW_COLUMNS
    ]
    for u in uf.UNITS[:5]:
        if u.code == "BP3":
            continue
        (_v, rel), *_ = _reports(u)
        r = _j(rel)
        shap = r.get("shap_mean_abs_importance", {})
        for c in r.get("feature_cols", []):
            rows.append(
                {
                    "column": c,
                    "level": "model feature",
                    "dtype": "",
                    "used_by": u.code,
                    "description": (
                        "engineered feature"
                        if c not in dict((x[0], 1) for x in RAW_COLUMNS)
                        else "raw column used as a feature"
                    ),
                    "mean_abs_shap": shap.get(c, ""),
                    "source": rel,
                }
            )
    return rows


def provenance() -> list[dict]:
    rows = []
    for u in uf.UNITS:
        for variant, rel in _reports(u):
            r = _j(rel)
            rows.append(
                {
                    "unit": u.code,
                    "saved_result": rel,
                    "generated_utc": r["generated_at_utc"],
                    "dataset_variant": variant,
                    "raw_files": (
                        "BP1-BP5 saved results (no raw file)"
                        if variant == "Platform"
                        else f"{variant}_Trans.csv; {variant}_Patterns.txt"
                    ),
                    "raw_bytes": "n/a" if variant == "Platform" else PENDING,
                    "raw_sha256": "n/a" if variant == "Platform" else PENDING,
                    "source_url": "" if variant == "Platform" else SOURCE_URL,
                    "status": (
                        "derived"
                        if variant == "Platform"
                        else "raw data not committed (CDLA-Sharing-1.0, large); hash on the laptop"
                    ),
                }
            )
    return rows


def policy_log() -> list[dict]:
    rows = []
    for u in uf.UNITS:
        p = ROOT / u.folder / "config" / f"{u.code.lower()}_policy.json"
        rows.append(
            {
                "policy": f"{u.folder}/config/{p.name}",
                "old_version": "",
                "new_version": "1.0.0",
                "new_sha256": _sha(p),
                "thresholds_changed": False,
                "reason": "Policy file created from the gate thresholds already documented in the unit's notebook 3; no "
                "threshold changed and no result re-scored.",
            }
        )
    return rows


def environment() -> list[dict]:
    rows = []
    for req in (
        "requirements.txt",
        "requirements-service.txt",
        "requirements-ops.txt",
        "requirements-dev.txt",
    ):
        for line in (ROOT / req).read_text(encoding="utf-8").splitlines():
            m = re.match(r"^([A-Za-z0-9_.\-\[\]]+)==([^\s;]+)", line.strip())
            if m:
                rows.append({"file": req, "package": m.group(1), "version": m.group(2)})
    return rows


def pipeline_config() -> dict:
    res = (ROOT / "configs/resource_limits.yaml").read_text(encoding="utf-8")
    grab = {k: re.search(rf"{k}:\s*([\d.]+)", res).group(1) for k in ("max_ram_fraction", "n_splits", "random_state")}  # type: ignore[union-attr]
    return {
        "platform": "IBM AML RiskIQ Enterprise Suite",
        "random_seed": int(grab["random_state"]),
        "cv_splits": int(grab["n_splits"]),
        "warp": {
            "max_ram_fraction": float(grab["max_ram_fraction"]),
            "runtime": "src/runtime/nb_runtime.py (92% CPU/RAM caps, "
            "20 s hold after 10 min only if a sensor >= 50 C)",
            "resource_limits": "configs/resource_limits.yaml",
        },
        "dataset_variants": {
            "primary": "LI-Medium",
            "secondary": "HI-Small (BP1, BP4, BP5)",
            "rule": "never merged",
        },
        "units": [
            {
                "unit": u.code,
                "title": u.title,
                "folder": u.folder,
                "notebooks": sorted(
                    f.name for f in (ROOT / "notebooks" / u.legacy).glob("*") if f.suffix in (".py", ".ipynb")
                ),
                "saved_results": [p for _v, p in _reports(u)],
                "report_pack": f"{u.folder}/reports/",
                "per_unit_config": f"configs/{u.legacy}.yaml",
            }
            for u in uf.UNITS
        ],
        "report_pack_builder": "scripts/build_report_pack.py",
        "executive_rollup": f"{uf.ROLLUP_FOLDER}/",
    }


def data_contract() -> dict:
    return {
        "dataset": "IBM Transactions for Anti-Money Laundering (AML) - *_Trans.csv",
        "source": SOURCE_URL,
        "license": "CDLA-Sharing-1.0",
        "documented_in": "notebooks/bp1_transaction_monitoring_detection/01_business_understanding_policy_SINGLE_CELL.py (TRANS_DTYPES)",
        "columns": [
            {
                "name": c,
                "dtype": t,
                "description": d,
                **({"allowed_values": [0, 1]} if c == "Is Laundering" else {}),
            }
            for c, t, d in RAW_COLUMNS
        ],
        "patterns_file": "*_Patterns.txt - laundering attempts with their typology, same row layout as *_Trans.csv without a header",
        "ranges_note": "Only ranges the repository documents are stated; numeric ranges of amounts are checked at run time against "
        "the training baseline by src/aml_riskiq/monitoring/data_quality.py (out_of_range_report).",
    }


def dq_rules() -> dict:
    return {
        "implemented_in": "src/aml_riskiq/monitoring/data_quality.py and drift_monitor.py",
        "rules": [
            {
                "id": "DQ01",
                "check": "validate_input_schema",
                "rule": "every expected column present with the expected dtype",
            },
            {"id": "DQ02", "check": "missing_value_report", "rule": "per-column missing-value rate reported"},
            {
                "id": "DQ03",
                "check": "out_of_range_report",
                "rule": "numeric values outside the baseline's [1st, 99th] percentile band",
            },
            {
                "id": "DQ04",
                "check": "feature_drift_report",
                "rule": "PSI < 0.10 no shift; 0.10-0.25 moderate; > 0.25 significant",
            },
            {
                "id": "DQ05",
                "check": "alert_volume_report",
                "rule": "current/baseline alert ratio outside [0.5x, 2x] is anomalous",
            },
        ],
        "results": f"{PENDING}: the rules need the raw transaction files, which are not committed; run them on the laptop.",
    }


def outputs() -> dict[Path, str]:
    t: dict[Path, str] = {}
    t[GOV / "model_inventory.json"] = json.dumps(model_inventory(), indent=1) + "\n"
    t[GOV / "model_findings.csv"] = _csv(
        findings(), ["finding_id", "title", "severity", "status_as_recorded", "source"]
    )
    t[GOV / "evidence_ledger.csv"] = _csv(
        evidence(), ["unit", "indicator", "value", "source_files", "feed", "feed_sha256"]
    )
    t[GOV / "data_dictionary.csv"] = _csv(
        data_dictionary(), ["column", "level", "dtype", "used_by", "description", "mean_abs_shap", "source"]
    )
    t[GOV / "data_provenance_log.csv"] = _csv(
        provenance(),
        [
            "unit",
            "saved_result",
            "generated_utc",
            "dataset_variant",
            "raw_files",
            "raw_bytes",
            "raw_sha256",
            "source_url",
            "status",
        ],
    )
    t[GOV / "policy_change_log.csv"] = _csv(
        policy_log(), ["policy", "old_version", "new_version", "new_sha256", "thresholds_changed", "reason"]
    )
    t[GOV / "correction_register.csv"] = _csv(
        [dict(zip(["date", "pull_request", "where", "figure", "old", "new", "why"], c)) for c in CORRECTIONS],
        ["date", "pull_request", "where", "figure", "old", "new", "why"],
    )
    t[GOV / "environment_packages.csv"] = _csv(environment(), ["file", "package", "version"])
    t[CFG / "pipeline_config.json"] = json.dumps(pipeline_config(), indent=1) + "\n"
    t[CFG / "data_contract.json"] = json.dumps(data_contract(), indent=1) + "\n"
    t[CFG / "dq_rules.json"] = json.dumps(dq_rules(), indent=1) + "\n"
    return t


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    t = outputs()
    stale = [p for p, v in t.items() if not p.exists() or p.read_text(encoding="utf-8") != v]
    if a.check:
        if stale:
            print("out of date:", ", ".join(str(p.relative_to(ROOT)) for p in stale))
            print("run: python scripts/build_governance.py")
            return 1
        print(f"governance and config current ({len(t)} files)")
        return 0
    for p, v in t.items():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(v, encoding="utf-8")
    print(f"wrote {len(t)} files ({len(stale)} changed)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
