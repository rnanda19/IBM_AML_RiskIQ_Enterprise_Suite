# src/runtime - WARP notebook runtime and temperature monitor

Copied unchanged from the Corporate Credit RiskIQ Enterprise Platform (`src/runtime/`, the owner's own files from
BankHealth_IQ_K1). They are kept byte-for-byte, so the linters skip this folder (see `pyproject.toml` / `.flake8`).

| File | What it does |
|---|---|
| `nb_runtime.py` | `start(monitor=True)`: thread cap at 92% of logical CPUs (set before numpy imports), RAM guard at 92% (`check_ram()`), and `tick()` - a 20-second cooling hold after each 10 minutes of running, taken **only** if the hottest readable sensor is at or above 50 C |
| `temp_monitor.py` | Small always-on-top window: sensors by name, orange at 50 C or above, red blinking at 60 C or above, grey when nothing is readable |
| `temp_sources.py` | Reads whatever the laptop exposes (psutil, LibreHardwareMonitor, Windows thermal zones, nvidia-smi); never invents a value |

Use at the top of a notebook (optional - the committed notebooks were not re-executed, so their outputs are unchanged):

```python
try:
    import sys; sys.path.insert(0, str(PROJECT_ROOT / "src" / "runtime"))
    import nb_runtime
    rt = nb_runtime.start(monitor=True)
except Exception as exc:  # the runtime is a laptop convenience; a notebook never depends on it
    print("runtime not started:", exc)
...
rt.tick("after stage X")
print(rt.summary())
```

This complements the existing `src/aml_riskiq/utils/performance_setup.py` / `configs/resource_limits.yaml` (WARP
ceilings) that the notebooks already call.
