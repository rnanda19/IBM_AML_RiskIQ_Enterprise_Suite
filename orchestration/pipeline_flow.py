"""Orchestrate the IBM AML RiskIQ pipeline with Prefect: BP1-BP5 notebooks 01-04, then the BP6 executive rollup.

Each notebook runs as a Prefect task (logs, run history, timings) in dependency order. BP1-BP5 notebooks are
single-cell scripts (``0N_*_SINGLE_CELL.py``) written to run as one Jupyter cell, so each is executed exactly that
way - wrapped in a one-cell notebook and run by nbclient; BP6 is a real ``.ipynb``. Notebooks run one at a time on
purpose: each already caps itself to the machine's cores and RAM (WARP resource governance). Executed copies go to
orchestration/runs/<timestamp>/; the notebooks in the repository are never modified.

    pip install -r requirements-ops.txt
    python orchestration/pipeline_flow.py --plan               # show the order, run nothing
    python orchestration/pipeline_flow.py --only bp6           # rebuild only the executive rollup
    python orchestration/pipeline_flow.py --from bp4-01        # resume from one step
    python orchestration/pipeline_flow.py --serve-monitoring   # monthly drift check (notebook 03 of BP1, BP4, BP5)
    prefect server start  (optional)                           # dashboard of runs at http://127.0.0.1:4200

The raw IBM AML files must be in data/raw/ (see DATA_PRIVACY.md); AML_RISKIQ_SUITE_ROOT overrides the project root.
"""

from __future__ import annotations

import argparse
import datetime
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PREFECT_SERVER_ANALYTICS_ENABLED", "false")  # no usage data leaves the institution
NB_DIR = ROOT / "notebooks"
BP_DIRS = {
    "bp1": "bp1_transaction_monitoring_detection",
    "bp2": "bp2_typology_redflag_detection",
    "bp3": "bp3_network_graph_intelligence",
    "bp4": "bp4_structuring_smurfing_detection",
    "bp5": "bp5_correspondent_banking_crossborder_risk",
}
STAGES = {
    "01": "business_understanding_policy",
    "02": "feature_engineering_modeling",
    "03": "statistical_validation_deployment",
    "04": "compliance_impact_reporting_packaging",
}
BP6_NOTEBOOK = (
    NB_DIR
    / "bp6_enterprise_compliance_monitoring"
    / "IBM AML RiskIQ Enterprise Suite 00_Executive_Rollup_Report.ipynb"
)
# Notebook 3 of each binary BP re-scores the test split and compares it with the saved score baseline (PSI drift)
MONITORING_STEPS = ("bp1-03", "bp4-03", "bp5-03")
MONITORING_CRON = "0 7 1 * *"  # 07:00 on the 1st of every month (machine's local time)


def plan() -> list[tuple[str, Path, str]]:
    """(step id, notebook path, group) in dependency order: every BP's 01 -> 04, then the BP6 rollup."""
    steps = []
    for bp, folder in BP_DIRS.items():
        for num, stem in STAGES.items():
            steps.append((f"{bp}-{num}", NB_DIR / folder / f"{num}_{stem}_SINGLE_CELL.py", bp))
    steps.append(("bp6", BP6_NOTEBOOK, "bp6"))
    return steps


def select(steps, start: str | None, only: str | None):
    if only:
        steps = [s for s in steps if s[0] == only or s[2] == only]
    if start:
        ids = [s[0] for s in steps]
        if start not in ids:
            raise SystemExit(f"--from {start}: not a step id ({', '.join(ids)})")
        steps = steps[ids.index(start) :]
    if not steps:
        raise SystemExit("nothing to run")
    return steps


def load_notebook(path: Path):
    """A real .ipynb as-is; a SINGLE_CELL .py script as a one-cell notebook (how it is meant to be run)."""
    import nbformat

    if path.suffix == ".ipynb":
        return nbformat.read(path, as_version=4)
    nb = nbformat.v4.new_notebook()
    nb.cells.append(nbformat.v4.new_code_cell(path.read_text(encoding="utf-8")))
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    return nb


def run_notebook(nb_path: str, out_dir: str, kernel: str, timeout_s: int) -> dict:
    """Execute one notebook with its own folder as the working directory; save the executed copy."""
    import nbformat
    from nbclient import NotebookClient

    p = Path(nb_path)
    os.environ.setdefault("AML_RISKIQ_SUITE_ROOT", str(ROOT))  # notebooks write to this repository's reports/
    nb = load_notebook(p)
    t0 = time.perf_counter()
    client = NotebookClient(
        nb, timeout=timeout_s, kernel_name=kernel, resources={"metadata": {"path": str(p.parent)}}
    )
    try:
        client.execute()
    finally:
        out = Path(out_dir) / (p.stem + ".ipynb")
        out.parent.mkdir(parents=True, exist_ok=True)
        nbformat.write(nb, out)
    return {"notebook": p.name, "seconds": round(time.perf_counter() - t0, 1), "executed_copy": str(out)}


def as_params(steps) -> list[list[str]]:
    """JSON-safe flow parameters (a scheduled run stores them on the Prefect server)."""
    return [[sid, str(nb), group] for sid, nb, group in steps]


def build_flow():
    from prefect import flow, get_run_logger, task

    nb_task = task(run_notebook, name="run-notebook", retries=0, log_prints=True)

    @flow(name="aml-riskiq-pipeline", log_prints=True)
    def pipeline(steps: list, kernel: str = "python3", timeout_s: int = 14400) -> list:
        log = get_run_logger()
        run_dir = ROOT / "orchestration" / "runs" / datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        results = []
        for sid, nb, group in steps:
            log.info(f"{sid} ({group}) -> {Path(nb).name}")
            results.append(nb_task.with_options(name=sid)(str(nb), str(run_dir), kernel, timeout_s))
        log.info(f"{len(results)} notebooks run; executed copies in {run_dir}")
        return results

    return pipeline


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", action="store_true", help="print the run order and exit")
    ap.add_argument("--from", dest="start", help="step id to resume from, e.g. bp4-01")
    ap.add_argument("--only", help="one step (e.g. bp1-03) or one business problem (bp1 ... bp6)")
    ap.add_argument("--kernel", default=os.environ.get("AML_RISKIQ_KERNEL", "python3"))
    ap.add_argument("--timeout", type=int, default=14400, help="seconds per notebook")
    ap.add_argument("--serve-monitoring", action="store_true", help="schedule the monthly drift check")
    ap.add_argument(
        "--cron", default=MONITORING_CRON, help=f"schedule for --serve-monitoring (default {MONITORING_CRON})"
    )
    args = ap.parse_args()
    steps = select(plan(), args.start, args.only)
    missing = [str(s[1].relative_to(ROOT)) for s in steps if not s[1].exists()]
    if missing:
        raise SystemExit("missing notebooks: " + ", ".join(missing))
    if args.plan:
        for i, (sid, nb, group) in enumerate(steps, 1):
            print(f"{i:2d}. {sid:<8} {group:<4} {nb.relative_to(ROOT)}")
        return
    if args.serve_monitoring:
        monitoring = [s for s in plan() if s[0] in MONITORING_STEPS]
        build_flow().serve(
            name="aml-riskiq-monthly-drift-check",
            cron=args.cron,
            parameters={"steps": as_params(monitoring), "kernel": args.kernel},
            tags=["aml-riskiq", "monitoring"],
        )
        return
    build_flow()(as_params(steps), kernel=args.kernel, timeout_s=args.timeout)


if __name__ == "__main__":
    main()
