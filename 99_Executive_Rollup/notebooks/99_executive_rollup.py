"""99 - Executive roll-up (script form of the roll-up notebook).

Reads only the six per-unit feeds in 99_Executive_Rollup/artifacts/<unit>_rollup.json (each written from that unit's
saved results) and renders the roll-up in every format (Word, Excel, PowerPoint, PDF, interactive HTML, Power BI pack).
The unit feeds are refreshed first, so the roll-up's figures always equal each unit's own report.

    python 99_Executive_Rollup/notebooks/99_executive_rollup.py
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

if __name__ == "__main__":
    sys.exit(subprocess.call([sys.executable, str(ROOT / "scripts" / "build_report_pack.py"), "--units", "ROLLUP"]))
