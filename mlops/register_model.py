"""Register the IBM AML RiskIQ champion artifacts in an MLflow model registry, from the notebooks' saved results.

Reads only what the notebooks already produced (each BP's notebook-3 validation report and the committed,
SHA-256-fingerprinted artifacts), so it re-estimates nothing. For every BP it records one MLflow run with the
test metrics, the saved threshold, the gate verdicts as tags and the artifact (plus its .sha256 sidecar), then
creates a registry version whose alias follows the governance verdict: "champion" only when BOTH validation gates
passed (overall_verdict PASS), otherwise "conditional". A fingerprint mismatch stops the registration.

    pip install -r requirements-ops.txt
    python mlops/register_model.py                              # local registry: mlops/mlflow.db
    python mlops/register_model.py --only bp3 --dry-run         # print what would be registered
    mlflow ui --backend-store-uri sqlite:///mlops/mlflow.db      # browse at http://127.0.0.1:5000

Set MLFLOW_TRACKING_URI to use a shared tracking server instead (Databricks, Azure ML, SageMaker or self-hosted).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORTS = ROOT / "reports"
MODELS = ROOT / "models"
os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")  # no usage data leaves the institution
os.environ.setdefault("DO_NOT_TRACK", "1")

# bp -> (registered name, report, artifacts)
ENTRIES = {
    "bp1": (
        "aml-riskiq-bp1-transaction-monitoring",
        "bp1_transaction_monitoring_detection/bp1_notebook3_validation_report_li_medium.json",
        ["bp1_transaction_monitoring_detection/bp1_notebook3_champion_li_medium.pkl"],
    ),
    "bp2": (
        "aml-riskiq-bp2-typology",
        "bp2_typology_redflag_detection/bp2_notebook3_validation_report_li_medium.json",
        [
            "bp2_typology_redflag_detection/bp2_notebook3_champion_li_medium.pkl",
            "bp2_typology_redflag_detection/bp2_notebook3_label_encoder_li_medium.pkl",
        ],
    ),
    "bp3": (
        "aml-riskiq-bp3-network-rule",
        "bp3_network_graph_intelligence/bp3_notebook3_validation_report_li_medium.json",
        [
            "bp3_network_graph_intelligence/bp3_notebook3_champion_rule_li_medium.json",
            "bp3_network_graph_intelligence/bp3_notebook3_near_train_flagged_lookup_li_medium.parquet",
        ],
    ),
    "bp4": (
        "aml-riskiq-bp4-structuring",
        "bp4_structuring_smurfing_detection/bp4_notebook3_validation_report_li_medium.json",
        ["bp4_structuring_smurfing_detection/bp4_notebook3_champion_li_medium.pkl"],
    ),
    "bp5": (
        "aml-riskiq-bp5-cross-border",
        "bp5_correspondent_banking_crossborder_risk/bp5_notebook3_validation_report_li_medium.json",
        ["bp5_correspondent_banking_crossborder_risk/bp5_li_medium_model_v1.pkl"],
    ),
}


def _load(rel: str) -> dict:
    p = REPORTS / rel
    if not p.exists():
        raise FileNotFoundError(f"{rel} missing - run that BP's notebook 3 first")
    return json.loads(p.read_text(encoding="utf-8"))


def verified_sha256(path: Path) -> str:
    """SHA-256 of the artifact, refused unless it matches the committed sidecar."""
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.exists():
        raise RuntimeError(
            f"{path.name}: no .sha256 sidecar - refusing to register an unfingerprinted artifact"
        )
    expected = sidecar.read_text(encoding="utf-8").split()[0]
    if actual != expected:
        raise RuntimeError(f"{path.name}: fingerprint mismatch - refusing to register")
    return actual


def summarise(bp: str) -> dict:
    name, report_rel, artifacts = ENTRIES[bp]
    r = _load(report_rel)
    tm = r.get("test_metrics", {})
    metrics = {f"test_{k}": float(v) for k, v in tm.items() if isinstance(v, (int, float))}
    if r.get("selected_threshold") is not None:
        metrics["selected_threshold"] = float(r["selected_threshold"])
    if "bootstrap" in r:
        metrics["lift_ci95_low"] = float(r["bootstrap"]["ci95_low"])
        metrics["lift_ci95_high"] = float(r["bootstrap"]["ci95_high"])
    validated = (
        r.get("overall_verdict") == "PASS"
        and r.get("gate1_verdict") == "PASS"
        and r.get("gate2_verdict") == "PASS"
    )
    params = {
        "champion": r["champion_name"],
        "dataset_variant": r.get("dataset_variant", ""),
        "random_seed": r.get("random_seed", ""),
        "report_generated_at_utc": r.get("generated_at_utc", ""),
    }
    for rel in artifacts:
        params[f"sha256_{Path(rel).name}"[:250]] = verified_sha256(MODELS / rel)
    tags = {
        "verdict": (
            f"gate 1 {r.get('gate1_verdict')} / gate 2 {r.get('gate2_verdict')} / overall {r.get('overall_verdict')}"
        ),
        "validated": str(validated).lower(),
        "governance": "SR 11-7 model risk management framing; two-gate validation in notebook 3",
        "data": "IBM Transactions for Anti-Money Laundering - fully synthetic (LI-Medium tier)",
    }
    return {
        "name": name,
        "params": params,
        "metrics": metrics,
        "tags": tags,
        "validated": validated,
        "artifacts": artifacts,
        "report": report_rel,
    }


def register(tracking_uri: str, bps: list[str], experiment: str = "aml-riskiq") -> list[dict]:
    import mlflow
    from mlflow.tracking import MlflowClient

    mlflow.set_tracking_uri(tracking_uri)
    if mlflow.get_experiment_by_name(experiment) is None:
        mlflow.create_experiment(experiment, artifact_location=(ROOT / "mlops" / "mlruns").as_uri())
    mlflow.set_experiment(experiment)
    client = MlflowClient()
    out = []
    for bp in bps:
        s = summarise(bp)
        with mlflow.start_run(run_name=f"{bp} {s['params']['champion']}") as run:
            mlflow.log_params(s["params"])
            mlflow.log_metrics(s["metrics"])
            mlflow.set_tags(s["tags"])
            for rel in s["artifacts"]:
                mlflow.log_artifact(str(MODELS / rel), artifact_path="model")
                mlflow.log_artifact(str(MODELS / (rel + ".sha256")), artifact_path="model")
            mlflow.log_artifact(str(REPORTS / s["report"]), artifact_path="governance")
            source = f"{run.info.artifact_uri}/model"
        try:
            client.create_registered_model(s["name"], description=f"IBM AML RiskIQ {bp.upper()} champion")
        except Exception:  # noqa: BLE001 - already registered on a previous run
            pass
        mv = client.create_model_version(s["name"], source=source, run_id=run.info.run_id, tags=s["tags"])
        alias = "champion" if s["validated"] else "conditional"
        client.set_registered_model_alias(s["name"], alias, mv.version)
        print(f"{s['name']} v{mv.version} @{alias} - {s['tags']['verdict']}")
        out.append({"model": s["name"], "version": mv.version, "alias": alias})
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    default = os.environ.get("MLFLOW_TRACKING_URI", f"sqlite:///{(ROOT / 'mlops' / 'mlflow.db').as_posix()}")
    ap.add_argument("--tracking-uri", default=default)
    ap.add_argument("--only", choices=sorted(ENTRIES), help="register one business problem")
    ap.add_argument("--dry-run", action="store_true", help="print the summaries, register nothing")
    a = ap.parse_args()
    bps = [a.only] if a.only else sorted(ENTRIES)
    if a.dry_run:
        for bp in bps:
            s = summarise(bp)
            print(json.dumps({k: s[k] for k in ("name", "metrics", "tags", "validated")}, indent=2))
        return
    register(a.tracking_uri, bps)


if __name__ == "__main__":
    main()
