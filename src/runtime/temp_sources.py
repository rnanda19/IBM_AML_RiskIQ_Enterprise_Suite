"""K1 temperature sources. Reads whatever the laptop exposes; never invents a value.
Returns {sensor_name: degrees_C}. Sources tried: psutil (Linux/mac), LibreHardwareMonitor / OpenHardwareMonitor WMI
(Windows, needs that app running), LibreHardwareMonitor Remote Web Server (http://localhost:8085/data.json, Options ->
Remote Web Server -> Run; override with env LHM_URL), Windows "Thermal Zone Information" performance counter (no admin
needed), Windows ACPI thermal zone (needs admin), nvidia-smi (GPU). A missing source is skipped silently.
Run `python temp_sources.py` to see which source works on this laptop."""
from __future__ import annotations
import subprocess, shutil, json, sys

def _psutil():
    out = {}
    try:
        import psutil
        for chip, arr in (getattr(psutil, "sensors_temperatures", lambda: {})() or {}).items():
            for i, t in enumerate(arr):
                if t.current is not None: out[f"{chip}:{t.label or i}"] = float(t.current)
    except Exception: pass
    return out

def _ps(cmd, timeout=6):
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout.strip()
    except Exception: return ""

def _lhm():
    out = {}
    for ns in ("root\\LibreHardwareMonitor", "root\\OpenHardwareMonitor"):
        s = _ps(f"Get-CimInstance -Namespace {ns} -ClassName Sensor -ErrorAction SilentlyContinue | Where-Object {{$_.SensorType -eq 'Temperature'}} | Select-Object Name,Value | ConvertTo-Json -Compress")
        if s:
            try:
                d = json.loads(s); d = d if isinstance(d, list) else [d]
                for r in d:
                    if r.get("Value") is not None: out[str(r["Name"])] = float(r["Value"])
            except Exception: pass
        if out: break
    return out

def _lhm_http():
    import os, re, urllib.request
    url = os.environ.get("LHM_URL", "http://localhost:8085/data.json")
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # localhost: never via a proxy
        with opener.open(url, timeout=1.5) as r:
            root = json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return {}
    out = {}
    def walk(node, path):
        text = str(node.get("Text", "")).strip()
        val = str(node.get("Value", ""))
        kids = node.get("Children") or []
        is_temp = node.get("Type") == "Temperature" or val.rstrip().endswith(("\u00b0C", "C")) and "\u00b0" in val
        if not kids and is_temp:
            m = re.search(r"-?\d+(?:[.,]\d+)?", val)
            if m:
                hw = path[-2] if len(path) >= 2 and path[-1] == "Temperatures" else (path[-1] if path else "")
                out[f"{hw} {text}".strip()] = float(m.group(0).replace(",", "."))
        for k in kids:
            walk(k, path + [text])
    walk(root, [])
    return out

def _perfcounter():
    s = _ps("(Get-Counter '\\Thermal Zone Information(*)\\Temperature' -ErrorAction SilentlyContinue).CounterSamples | "
            "Select-Object InstanceName,CookedValue | ConvertTo-Json -Compress", timeout=10)
    out = {}
    try:
        if s:
            d = json.loads(s); d = d if isinstance(d, list) else [d]
            for r in d:
                k = float(r["CookedValue"])
                if k > 200: out[f"Laptop thermal zone ({str(r['InstanceName']).split('.')[-1]})"] = k - 273.15
    except Exception: pass
    return out

def _acpi():
    s = _ps("Get-CimInstance -Namespace root/wmi -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction SilentlyContinue | Select-Object InstanceName,CurrentTemperature | ConvertTo-Json -Compress")
    out = {}
    try:
        if s:
            d = json.loads(s); d = d if isinstance(d, list) else [d]
            for i, r in enumerate(d): out[f"Laptop thermal zone {i}"] = float(r["CurrentTemperature"]) / 10.0 - 273.15
    except Exception: pass
    return out

def _gpu():
    exe = shutil.which("nvidia-smi")
    if not exe: return {}
    try:
        r = subprocess.run([exe, "--query-gpu=name,temperature.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=6, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return {f"GPU {l.split(',')[0].strip()}": float(l.split(',')[1]) for l in r.stdout.strip().splitlines() if "," in l}
    except Exception: return {}

_SOURCES = (_psutil, _lhm, _lhm_http, _perfcounter, _acpi, _gpu)
_WORKING: list = []          # sources that returned data at the last full scan
_LAST_SCAN = [0.0]
RESCAN_S = 60.0              # re-try every source once a minute; in between, call only the working ones (WARP: no idle PowerShell spawns)

def read_temps() -> dict:
    import time
    now = time.monotonic()
    full = not _WORKING or now - _LAST_SCAN[0] >= RESCAN_S
    out, working = {}, []
    for f in (_SOURCES if full else tuple(_WORKING)):
        try:
            r = f()
        except Exception:
            r = {}
        if r:
            out.update(r); working.append(f)
    if full:
        _WORKING[:] = working; _LAST_SCAN[0] = now
    elif not out:            # a working source went quiet: force a full scan next call
        _WORKING.clear()
    return {k: round(v, 1) for k, v in out.items() if -20 < v < 130}

def max_temp(temps: dict | None = None):
    t = temps if temps is not None else read_temps()
    return max(t.values()) if t else None

def diagnose() -> None:
    """Print what each source returns, so the working one on this laptop is visible."""
    for f in _SOURCES:
        try: r = f()
        except Exception as e: r = f"error: {type(e).__name__}"
        print(f"{f.__name__:13s}: {r if r else 'nothing'}")

if __name__ == "__main__":
    diagnose()
    print("read_temps():", read_temps() or "no temperature sensor readable (start LibreHardwareMonitor as administrator)")
