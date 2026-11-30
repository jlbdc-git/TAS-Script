"""Standalone test of the extracted package in a Python-free environment.

Runs from the extracted ZIP only:
  * the bundled engine analyses a screenshot (assets + dependencies resolve)
  * the application starts, shows its window, and spawns THAT engine
  * no python.exe is involved
  * closing the app leaves no engine behind
"""
import json
import os
import subprocess
import sys
import time

import psutil
import win32gui
import win32process

DIST = os.path.join(os.environ["TEMP"], "tas_clean", "Throw_a_Seed_Assistant")
EXE = os.path.join(DIST, "Throw a Seed Assistant.exe")
ENGINE = os.path.join(DIST, "engine", "throw_seed_engine.exe")
SHOT = r"C:\Users\John Lloyd\Desktop\Throw a seed\throw_a_seed_assistant\_test_cases\08_live_client_idle.png"

KEEP = ("SystemRoot", "windir", "TEMP", "TMP", "USERPROFILE", "APPDATA",
        "LOCALAPPDATA", "ProgramData", "HOMEDRIVE", "HOMEPATH", "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE", "USERNAME", "USERDOMAIN", "COMPUTERNAME")
ENV = {k: os.environ[k] for k in KEEP if k in os.environ}
ENV["PATH"] = r"C:\Windows\System32;C:\Windows"
ENV["PYTHONHOME"] = r"C:\definitely-not-a-python"
ENV["PYTHONPATH"] = r"C:\definitely-not-a-python"

results = {}


def note(k, v):
    results[k] = v
    print("%-28s %s" % (k, v))


print("dist:", DIST)
note("files_present", all(os.path.isfile(p) for p in
                          (EXE, ENGINE,
                           os.path.join(DIST, "engine", "assets", "templates", "ui_hotbar.png"),
                           os.path.join(DIST, "flutter_windows.dll"),
                           os.path.join(DIST, "data", "app.so"))))
note("path_has_python", os.path.isfile(os.path.join(ENV["PATH"].split(";")[0], "python.exe")))

# ---------------------------------------------------------------- engine
t0 = time.time()
proc = subprocess.run([ENGINE, "--image", SHOT], capture_output=True, text=True,
                      encoding="utf-8", errors="replace", cwd=os.path.dirname(ENGINE),
                      env=ENV, timeout=120)
note("engine_image_exit", proc.returncode)
note("engine_image_seconds", round(time.time() - t0, 1))
try:
    info = json.loads(proc.stdout.strip().splitlines()[-1])
    note("engine_templates_loaded", len(info.get("game_scores") or {}))
    note("engine_game_detected", info.get("game_detected"))
    note("engine_game_score", info.get("game_score"))
    note("engine_gauge_detected", info.get("gauge_detected"))
except Exception as exc:
    note("engine_image_parse_error", "%s / %s" % (exc, proc.stdout[:200]))
note("engine_stderr", proc.stderr.strip()[:160])

# ---------------------------------------------------------------- app
app = subprocess.Popen([EXE], cwd=DIST, env=ENV)
note("app_pid", app.pid)

win = []
for _ in range(60):
    time.sleep(0.25)
    def cb(hwnd, _):
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid == app.pid and win32gui.IsWindowVisible(hwnd):
                win.append((hwnd, win32gui.GetWindowText(hwnd),
                            win32gui.GetWindowRect(hwnd)))
        except Exception:
            pass
        return True
    win32gui.EnumWindows(cb, None)
    if win:
        break
note("window_found", bool(win))
if win:
    note("window_title", win[0][1])
    note("window_rect", list(win[0][2]))

time.sleep(7)
children = []
try:
    children = psutil.Process(app.pid).children(recursive=True)
except Exception as exc:
    note("children_error", exc)
note("child_processes", [(c.name(), c.pid) for c in children])
note("child_is_bundled_engine",
     any(c.name().lower() == "throw_seed_engine.exe" for c in children))
note("child_python_spawned", any(c.name().lower().startswith("python") for c in children))
for c in children:
    try:
        note("child_exe", c.exe())
    except Exception:
        pass

# screenshot of the overlay window, to prove it actually rendered
if win:
    try:
        import mss
        import numpy as np
        import cv2
        l, t, r, b = win[0][2]
        with mss.mss() as sct:
            raw = np.array(sct.grab({"left": l, "top": t, "width": r - l, "height": b - t}))
        img = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)
        out = os.path.join(os.environ["TEMP"], "tas_clean_overlay.png")
        cv2.imwrite(out, img)
        hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        note("overlay_screenshot", out)
        note("overlay_pixel_std", round(float(img.std()), 1))
        note("overlay_coloured_pixels_pct",
             round(float(((hsv[:, :, 1] > 60) & (hsv[:, :, 2] > 60)).mean() * 100), 2))
    except Exception as exc:
        note("screenshot_error", exc)

# ---------------------------------------------------------------- lifecycle
app.kill()
app.wait(timeout=20)
note("app_exit_code", app.returncode)
gone_at = None
for i in range(40):
    time.sleep(0.25)
    alive = [c for c in children if c.is_running() and c.status() != psutil.STATUS_ZOMBIE]
    if not alive:
        gone_at = round((i + 1) * 0.25, 2)
        break
note("engine_gone_after_kill_s", gone_at)
note("orphan_engine_processes", [p.info["pid"] for p in psutil.process_iter(["pid", "name"])
                                 if (p.info.get("name") or "").lower() == "throw_seed_engine.exe"])

with open(os.path.join(os.environ["TEMP"], "tas_clean_result.json"), "w",
          encoding="utf-8") as f:
    json.dump(results, f, indent=2, default=str)
print("\nresults:", os.path.join(os.environ["TEMP"], "tas_clean_result.json"))
