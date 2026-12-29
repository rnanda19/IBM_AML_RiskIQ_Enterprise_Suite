"""K1 temperature monitor: small always-on-top window. Orange at >= 50 C, red blinking at >= 60 C, grey = no reading.
Launch with launch_monitor() (separate process). Closing the window never stops your notebook."""
from __future__ import annotations
import sys, os, subprocess
WARN, CRIT, POLL_MS = 50.0, 60.0, 2000

def launch_monitor():
    try:
        return subprocess.Popen([sys.executable, os.path.abspath(__file__)], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if False else 0)
    except Exception as e:
        print("temperature monitor could not start:", e); return None

def _run():
    import tkinter as tk
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from temp_sources import read_temps
    root = tk.Tk(); root.title("K1 temps"); root.attributes("-topmost", True); root.geometry("+20+20"); root.resizable(False, False)
    box = tk.Frame(root, bg="#111"); box.pack(fill="both", expand=True)
    import threading
    labels, state = {}, {"blink": False, "temps": {}}
    def reader():                        # sensor reads run off the window thread, so the window never freezes
        import time
        while True:
            try: state["temps"] = read_temps()
            except Exception: state["temps"] = {}
            time.sleep(POLL_MS / 1000.0)
    threading.Thread(target=reader, daemon=True).start()
    def tick():
        t = state["temps"]; state["blink"] = not state["blink"]
        for w in list(box.children.values()): w.destroy()
        if not t: tk.Label(box, text="no sensor readable", fg="#aaa", bg="#111", font=("Segoe UI", 10), padx=8, pady=4).pack()
        for n, v in sorted(t.items(), key=lambda kv: -kv[1])[:8]:
            col = "#2ecc71" if v < WARN else ("#ff9f1a" if v < CRIT else ("#ff3b30" if state["blink"] else "#7a1a14"))
            tk.Label(box, text=f"{n[:26]:<26} {v:5.1f} C", fg=col, bg="#111", font=("Consolas", 10), anchor="w", padx=8).pack(fill="x")
        root.after(POLL_MS, tick)
    tick(); root.mainloop()
if __name__ == "__main__": _run()
