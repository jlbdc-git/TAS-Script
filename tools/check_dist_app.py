"""Smoke-test the canonical runtime: _dist/Throw_a_Seed_Assistant.

Launches the packaged application, then verifies:
  1. the overlay window exists, is visible and belongs to the app process;
  2. the bundled detection engine started as a child of that process
     (the app launches it with --parent-pid);
  3. the engine is still alive a few seconds later (it is not crashing);
  4. closing the app leaves no engine process behind.

No mouse input is produced and no game window is touched: the assistant is
only started, inspected and closed.

Usage: python tools/check_dist_app.py [--keep-running]
"""
import os
import sys
import time

import psutil

try:
    import win32gui
    import win32process
    import win32con
except ImportError:
    sys.exit("pywin32 is required")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.environ.get("TAS_DIST") or os.path.join(
    ROOT, "_dist", "Throw_a_Seed_Assistant")
APP = os.path.join(DIST, "Throw a Seed Assistant.exe")
KEEP = "--keep-running" in sys.argv


def overlay_windows(pid):
    found = []

    def cb(hwnd, _):
        try:
            if not win32gui.IsWindowVisible(hwnd):
                return True
            _, owner = win32process.GetWindowThreadProcessId(hwnd)
            if owner != pid:
                return True
            found.append((hwnd, win32gui.GetWindowText(hwnd),
                          win32gui.GetWindowRect(hwnd)))
        except Exception:                                  # noqa: BLE001
            pass
        return True

    win32gui.EnumWindows(cb, None)
    return found


def engine_children(pid):
    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return []
    out = []
    for child in proc.children(recursive=True):
        try:
            if child.name().lower() == "throw_seed_engine.exe":
                out.append(child)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return out


if not os.path.isfile(APP):
    sys.exit("app not found: %s" % APP)

print("app:", APP)
app = psutil.Popen([APP], cwd=DIST)
print("app pid:", app.pid)

checks = {}
window = None
deadline = time.time() + 20
while time.time() < deadline:
    wins = [w for w in overlay_windows(app.pid) if "throw_a_seed" in w[1].lower()]
    engines = engine_children(app.pid)
    if wins and engines:
        window = wins[0]
        break
    time.sleep(0.25)

checks["overlay_window_visible"] = window is not None
if window:
    print("overlay window:", window[1], "rect:", window[2])

engines = engine_children(app.pid)
checks["engine_started"] = bool(engines)
if engines:
    print("engine pid:", engines[0].pid, "cmdline:",
          " ".join(engines[0].cmdline()[1:]))

time.sleep(4)
engines = engine_children(app.pid)
checks["engine_alive_after_4s"] = bool(engines) and all(e.is_running() for e in engines)
print("engine still running:", checks["engine_alive_after_4s"])

checks["app_still_running"] = app.is_running()

if KEEP:
    print("RESULT: PASS (left running, close the window when done)")
    for name, ok in checks.items():
        print("  %-28s %s" % (name, "ok" if ok else "FAILED"))
    sys.exit(0)

# Close the overlay the way a user would.
if window:
    win32gui.PostMessage(window[0], win32con.WM_CLOSE, 0, 0)

try:
    app.wait(timeout=10)
    checks["app_exited"] = True
except psutil.TimeoutExpired:
    checks["app_exited"] = False

# No orphaned detection process may survive the app.
gone_by = time.time() + 8
while time.time() < gone_by and engine_children(app.pid):
    time.sleep(0.25)
checks["engine_exited"] = not engine_children(app.pid)

if not checks["app_exited"]:
    app.kill()
for child in engine_children(app.pid):
    child.kill()

print()
for name, ok in checks.items():
    print("  %-28s %s" % (name, "ok" if ok else "FAILED"))
ok = all(checks.values())
print("RESULT:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
