"""Uninterrupted live test of the production automation loop.

Starts cv_module.py exactly as the Flutter app does, locks the real Roblox
window, starts monitoring once, and then leaves it alone: every throw, results
screen, THROW AGAIN click and next gauge is produced by the engine itself.

Counts complete cycles (throw click -> results detected -> THROW AGAIN clicked
-> next gauge tracked) in one continuous run and never stops at a stage
boundary.  Errors are recorded, not treated as the end of the test.
"""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time

import cv_module as cm

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "_diagnostics")
os.makedirs(OUT, exist_ok=True)
PY = sys.executable
user32 = ctypes.windll.user32
cm.enable_dpi_awareness()

DEADLINE = float(os.environ.get("LOOP_SECONDS", "300"))
TARGET_CYCLES = int(os.environ.get("LOOP_TARGET", "3"))


def focus_window(hwnd):
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)
        fg = user32.GetForegroundWindow()
        if fg != hwnd:
            tid_fg = user32.GetWindowThreadProcessId(fg, None)
            tid_me = ctypes.windll.kernel32.GetCurrentThreadId()
            user32.AttachThreadInput(tid_me, tid_fg, True)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.AttachThreadInput(tid_me, tid_fg, False)
        time.sleep(0.2)
    except Exception as exc:
        print("focus error:", exc)
    return int(user32.GetForegroundWindow()) == int(hwnd)


procs = cm.find_roblox_processes()
win = cm.find_roblox_window([p for p, _ in procs])
if not win:
    print("NO ROBLOX WINDOW")
    raise SystemExit(1)
hwnd = win["handle"]
print("target hwnd=%s pid=%s client=%s" % (hwnd, cm.window_pid(hwnd),
                                           cm.client_rect_screen(hwnd)))
print("focus:", focus_window(hwnd))

debug_dir = os.path.join(OUT, "engine")
os.makedirs(debug_dir, exist_ok=True)
for name in ("transitions.jsonl", "gauge_log.jsonl"):
    try:
        os.remove(os.path.join(debug_dir, name))
    except OSError:
        pass
logp = os.path.join(OUT, "engine_status.jsonl")
open(logp, "w").close()

# ENGINE_EXE points this test at the packaged engine instead of the source.
ENGINE_EXE = os.environ.get("ENGINE_EXE")
cmd = ([ENGINE_EXE] if ENGINE_EXE else [PY, "-u", os.path.join(HERE, "cv_module.py")])
cmd += ["--debug-out", debug_dir]

proc = subprocess.Popen(cmd,
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, text=True, encoding="utf-8",
                        errors="replace", cwd=HERE)
statuses = []


def reader():
    for line in proc.stdout:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            st = json.loads(line)
        except Exception:
            continue
        statuses.append(st)
        with open(logp, "a", encoding="utf-8") as f:
            f.write(line + "\n")


threading.Thread(target=reader, daemon=True).start()


def send(obj):
    try:
        proc.stdin.write(json.dumps(obj) + "\n")
        proc.stdin.flush()
    except Exception as exc:
        print("send failed", exc)


def latest():
    return statuses[-1] if statuses else {}


time.sleep(1.0)
send({"action": "lock_window"})
t0 = time.time()
while time.time() - t0 < 8 and not latest().get("locked"):
    time.sleep(0.1)
if not latest().get("locked"):
    print("LOCK FAILED")
    proc.terminate()
    raise SystemExit(2)
print("locked; capture:", latest().get("capture_method"),
      "verified:", latest().get("capture_verified"))

send({"action": "start_monitoring"})
focus_window(hwnd)

start = time.time()
last_focus = 0.0
last_print = 0.0
prev_state = None
prev_results = False
prev_again = 0
cycle = None          # dict describing the cycle in progress
cycles = []
recoveries = 0
errors = []
last_seq = 0
transitions = []

try:
    while time.time() - start < DEADLINE:
        st = latest()
        if not st:
            time.sleep(0.05)
            continue
        if proc.poll() is not None:
            print("ENGINE EXITED")
            break
        now = time.time()
        if not st.get("foreground") and now - last_focus > 1.5:
            last_focus = now
            focus_window(hwnd)
        auto = st.get("auto") or {}
        state = auto.get("state")
        again = auto.get("results_clicked") or 0
        recoveries = max(recoveries, auto.get("recoveries") or 0)
        err = st.get("error")
        if err and (not errors or errors[-1][1] != err):
            errors.append((round(now - start, 2), err))
        for e in auto.get("events") or []:
            if e.get("seq", 0) > last_seq:
                last_seq = e["seq"]
                transitions.append(e)
                if e.get("error"):
                    print("   [%7.2f] %-22s -> %-22s %s" % (
                        now - start, e.get("from"), e.get("to"), e["error"]))

        if now - last_print > 2.0:
            last_print = now
            print("t=%6.1f state=%-22s gauge=%-5s res=%-5s bar=%s dir=%s thr=%s "
                  "again=%s rec=%s err=%s" % (
                      now - start, state, st.get("gauge_detected"),
                      st.get("results_detected"), st.get("bar_t"),
                      st.get("direction"), auto.get("throws"), again,
                      recoveries, (err or "")[:34]))

        # --- cycle bookkeeping (one cycle = throw -> results -> again -> gauge)
        if state == "THROW_ACTION" and prev_state != "THROW_ACTION":
            if cycle is None:
                cycle = {"throw_at": round(now - start, 2),
                         "throw_click": st.get("click"),
                         "results_at": None, "results_conf": None,
                         "again_at": None, "again_click": None,
                         "next_gauge_at": None, "closed": False}
                print(">>> CYCLE %d THROW t=%.2f" % (len(cycles) + 1, now - start))
        if cycle and not cycle["results_at"] and st.get("results_detected"):
            cycle["results_at"] = round(now - start, 2)
            cycle["results_conf"] = st.get("results_confidence")
            print(">>> CYCLE %d RESULTS conf=%s t=%.2f" % (
                len(cycles) + 1, st.get("results_confidence"), now - start))
        if cycle and again > prev_again:
            action = auto.get("last_action") or {}
            if action.get("kind") == "throw_again":
                cycle["again_at"] = round(now - start, 2)
                cycle["again_click"] = action.get("click")
                print(">>> CYCLE %d THROW AGAIN t=%.2f client=%s" % (
                    len(cycles) + 1, now - start, (action.get("click") or {}).get("client")))
        if cycle and cycle["again_at"] and not cycle["next_gauge_at"] and \
                state == "TRACKING_POWER" and st.get("gauge_detected"):
            cycle["next_gauge_at"] = round(now - start, 2)
            cycle["closed"] = True
            cycle["results_gone"] = not st.get("results_detected")
            cycles.append(cycle)
            print(">>> CYCLE %d NEXT GAUGE t=%.2f  (complete)" % (
                len(cycles), now - start))
            cycle = None
        prev_again = again
        prev_state = state
        if len(cycles) >= TARGET_CYCLES:
            print("reached %d cycles" % len(cycles))
            break
        time.sleep(0.05)
finally:
    send({"action": "stop"})
    time.sleep(0.3)
    send({"action": "quit"})
    time.sleep(0.3)
    try:
        proc.terminate()
    except Exception:
        pass

summary = {
    "seconds": round(time.time() - start, 1),
    "cycles": cycles,
    "cycle_count": len(cycles),
    "recoveries": recoveries,
    "errors": errors,
    "transitions": transitions[-80:],
    "final_auto": (latest().get("auto") or {}),
}
print("\n=== SUMMARY ===")
print("complete cycles:", len(cycles), "of target", TARGET_CYCLES,
      "in", summary["seconds"], "s; recoveries:", recoveries)
for i, c in enumerate(cycles, 1):
    print("  cycle %d: throw %.2f -> results %s (conf %s) -> again %s -> gauge %s" % (
        i, c["throw_at"], c["results_at"], c["results_conf"],
        c["again_at"], c["next_gauge_at"]))
if errors:
    print("errors:", json.dumps(errors[-6:], indent=1))
with open(os.path.join(OUT, "live_loop.json"), "w", encoding="utf-8") as f:
    json.dump(summary, f, indent=2, default=str)
print("\nlogs:", logp, os.path.join(debug_dir, "transitions.jsonl"))
raise SystemExit(0 if len(cycles) >= TARGET_CYCLES else 3)
