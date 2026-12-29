"""K1 notebook runtime. One call at the top of every notebook:  rt = start(monitor=True)
 - thread cap at 92% of logical CPUs (env vars set BEFORE numpy/polars import), process priority raised one step (not realtime)
 - RAM guard: rt.check_ram() warns/waits if the process-plus-system RAM use reaches 92%
 - cooling hold: after each 10 minutes of continuous running, rt.tick() pauses 20 s ONLY if the hottest readable sensor is >= 50 C
   (skipped if all < 50 C or if no sensor can be read - then it says so, it does not guess)
 - no hold before or between operations otherwise."""
from __future__ import annotations
import os, sys, time, math
CPU_CAP, RAM_CAP, HOLD_EVERY_S, HOLD_S, HOLD_TEMP = 0.92, 0.92, 600, 20, 50.0

class Runtime:
    def __init__(self, threads, monitor):
        self.threads, self.t_last, self.holds, self.monitor = threads, time.time(), 0, monitor
        self.t0 = self.t_last
    def check_ram(self, wait_s=5, tries=6):
        import psutil
        for _ in range(tries):
            u = psutil.virtual_memory().percent / 100
            if u < RAM_CAP: return u
            print(f"[runtime] RAM {u:.0%} >= cap {RAM_CAP:.0%}: waiting {wait_s}s", flush=True); time.sleep(wait_s)
        return psutil.virtual_memory().percent / 100
    def tick(self, label=""):
        """call between major operations; holds 20 s if 10 min have passed AND a sensor reads >= 50 C"""
        if time.time() - self.t_last < HOLD_EVERY_S: return False
        self.t_last = time.time()
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from temp_sources import max_temp
            m = max_temp()
        except Exception: m = None
        if m is None: print("[runtime] 10-minute check: no temperature readable, no hold taken", flush=True); return False
        if m >= HOLD_TEMP:
            self.holds += 1; print(f"[runtime] 10-minute check {label}: hottest sensor {m:.1f} C >= {HOLD_TEMP:.0f} C: cooling hold {HOLD_S}s", flush=True); time.sleep(HOLD_S); return True
        print(f"[runtime] 10-minute check: hottest sensor {m:.1f} C < {HOLD_TEMP:.0f} C: no hold", flush=True); return False
    def summary(self): return f"runtime: threads {self.threads}, cooling holds taken {self.holds}, elapsed {time.time() - self.t0:.0f}s"

def start(monitor: bool = True) -> Runtime:
    n = max(1, int(math.floor((os.cpu_count() or 8) * CPU_CAP)))
    for k in ("POLARS_MAX_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMEXPR_MAX_THREADS", "RAYON_NUM_THREADS", "LOKY_MAX_CPU_COUNT"): os.environ.setdefault(k, str(n))
    try:
        import psutil; p = psutil.Process()
        if os.name == "nt": p.nice(psutil.ABOVE_NORMAL_PRIORITY_CLASS)
        cpus = list(range(os.cpu_count() or 1)); p.cpu_affinity(cpus[:n]) if hasattr(p, "cpu_affinity") and n < len(cpus) else None
    except Exception: pass
    if monitor:
        try:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from temp_monitor import launch_monitor; launch_monitor()
        except Exception as e: print("[runtime] monitor not started:", e)
    print(f"[runtime] thread cap {n} of {os.cpu_count()} (92%), RAM cap {RAM_CAP:.0%}, 20 s hold after each 10 min only if a sensor >= {HOLD_TEMP:.0f} C", flush=True)
    return Runtime(n, monitor)
