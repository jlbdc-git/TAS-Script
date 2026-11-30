"""Live verification of the production engine against the real Roblox game.

Starts `cv_module.py` exactly as the Flutter app does, locks the real window,
starts automation and records every status line: the throw click, the results
screen, the THROW AGAIN click and the next gauge.

Sends at most what the engine itself decides to click (it is the production
automation); nothing is injected here.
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
        time.sleep(0.3)
    except Exception as exc:
        print("focus error:", exc)
    return int(user32.GetForegroundWindow()) == int(hwnd)


procs = cm.find_roblox_processes()
win = cm.find_roblox_window([p for p, _ in procs])
if not win:
    print("NO ROBLOX WINDOW")
    raise SystemExit(1)
hwnd = win["handle"]
print("target hwnd=%s pid=%s title=%r client=%s" % (
    hwnd, cm.window_pid(hwnd), win["title"], cm.client_rect_screen(hwnd)))
print("focus:", focus_window(hwnd))

debug_dir = os.path.join(OUT, "engine")
os.makedirs(debug_dir, exist_ok=True)
logp = os.path.join(OUT, "engine_status.jsonl")
open(logp, "w").close()

proc = subprocess.Popen([PY, "-u", os.path.join(HERE, "cv_module.py"),
                         "--debug-out", debug_dir],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, text=True, encoding="utf-8",
                        errors="replace", cwd=HERE)
statuses = []
stop = threading.Event()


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
        if stop.is_set():
            break


def err_reader():
    for line in proc.stderr:
        if "Traceback" in line or "Error" in line or "error" in line:
            print("ENGINE STDERR:", line.rstrip())


threading.Thread(target=reader, daemon=True).start()
threading.Thread(target=err_reader, daemon=True).start()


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
locked = None
while time.time() - t0 < 6:
    st = latest()
    if st.get("locked"):
        locked = st
        break
    time.sleep(0.1)
print("locked:", bool(locked), json.dumps((locked or {}).get("lock")) if locked else "")

if not locked:
    print("LOCK FAILED")
    send({"action": "quit"})
    proc.terminate()
    raise SystemExit(2)

print("capture:", latest().get("capture_method"), "verified:", latest().get("capture_verified"),
      "state:", latest().get("capture_state"))
send({"action": "start_monitoring"})

# The engine pauses whenever Roblox is not the foreground window.  This test
# brings it forward (once per check) so the click path can be exercised; the
# engine itself never steals focus.
print("focus before monitoring:", focus_window(hwnd))
last_focus_try = 0.0

DEADLINE = float(os.environ.get("CYCLE_TIMEOUT", "150"))
start = time.time()
last_print = 0.0
saw = {"throw_click": None, "results": None, "throw_again_click": None,
       "next_gauge": None, "error": None}
prev_state = None
gauge_seen = False
try:
    while time.time() - start < DEADLINE:
        st = latest()
        if not st:
            time.sleep(0.05)
            continue
        auto = st.get("auto") or {}
        state = auto.get("state")
        now = time.time()
        if not st.get("foreground") and now - last_focus_try > 1.5:
            last_focus_try = now
            focus_window(hwnd)
        if now - last_print > 0.5:
            last_print = now
            print("t=%5.1f cap=%-18s gauge=%-5s stable=%-5s band=%s bar=%s dir=%s opp=%-5s "
                  "state=%-18s fg=%-5s auto=%-7s err=%s" % (
                      now - start, st.get("capture_method"),
                      st.get("gauge_detected"), st.get("gauge_stable"),
                      st.get("green_zone"), st.get("bar_t"), st.get("direction"),
                      st.get("opportunity"), state, st.get("foreground"),
                      st.get("automation"), (st.get("error") or "")[:40]))
        if st.get("gauge_detected") and not gauge_seen:
            gauge_seen = True
        if state == "THROW_ACTION" and saw["throw_click"] is None:
            saw["throw_click"] = st.get("click")
            print(">>> THROW CLICK", json.dumps(st.get("click"))[:400])
        if st.get("results_detected") and saw["results"] is None:
            saw["results"] = {"confidence": st.get("results_confidence"),
                              "source": None, "at": round(now - start, 2)}
            print(">>> RESULTS SCREEN DETECTED conf=%s at t=%.2f" % (
                st.get("results_confidence"), now - start))
        if auto.get("results_clicked") and saw["throw_again_click"] is None:
            action = auto.get("last_action") or {}
            if action.get("kind") == "throw_again":
                saw["throw_again_click"] = action
                print(">>> THROW AGAIN CLICK", json.dumps(action)[:400])
        if state == "TRACKING_POWER" and prev_state in (
                "RESULTS_DETECTED", "CLICKING_THROW_AGAIN", "WAITING_FOR_NEXT_GAUGE"):
            if saw["next_gauge"] is None:
                saw["next_gauge"] = {"state": state, "at": round(now - start, 2),
                                     "gauge": st.get("gauge_detected"),
                                     "box": (st.get("auto") or {}).get("last_action")}
                print(">>> NEXT GAUGE at t=%.2f" % (now - start))
        if st.get("error"):
            saw["error"] = st.get("error")
            print(">>> ENGINE ERROR:", st.get("error"))
            if "did not accept" in (st.get("error") or "") or "not registered" in (
                    st.get("error") or ""):
                break
        prev_state = state
        if saw["next_gauge"]:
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

print("\nfinal status:", json.dumps({
    "capture_method": latest().get("capture_method"),
    "capture_state": latest().get("capture_state"),
    "capture_verified": latest().get("capture_verified"),
    "gauge": latest().get("gauge_detected"),
    "results": latest().get("results_detected"),
    "auto": latest().get("auto"),
}, indent=2)[:1500])
print("\nobserved:", json.dumps(saw, indent=2, default=str)[:2500])
with open(os.path.join(OUT, "live_cycle.json"), "w", encoding="utf-8") as f:
    json.dump({"window": win, "saw": saw}, f, indent=2, default=str)
print("\nstatus log:", logp)
print("gauge log:", os.path.join(debug_dir, "gauge_log.jsonl"))
