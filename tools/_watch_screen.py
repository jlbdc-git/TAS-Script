"""Record what the game shows and where the cursor is, from outside the engine."""
import ctypes
import json
import os
import sys
import time

import cv2

import cv_module as C

C.enable_dpi_awareness()
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "_diagnostics")
DURATION = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
user32 = ctypes.windll.user32

win = C.find_roblox_window([p for p, _ in C.find_roblox_processes()])
hwnd = win["handle"]
cap = C.ScreenCapture()
res_d = C.ResultsDetector()
tap_d = C.TapDetector()
an = C.Analyser()
an.reset()

rows = []
t0 = time.time()
shot_n = 0
prev = None
while time.time() - t0 < DURATION:
    frame, rect, err = cap.grab_target(hwnd, allow_screen_fallback=False)
    if frame is None:
        time.sleep(0.1)
        continue
    img = C.normalise(frame)
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    r = res_d.detect(g, img)
    t = tap_d.detect(g)
    try:
        cur = [int(v) for v in C.win32gui.GetCursorPos()]
    except Exception:
        cur = None
    fg = int(user32.GetForegroundWindow())
    rows.append({"t": round(time.time() - t0, 2), "res": r["detected"],
                 "score": r["confidence"], "box": r["button"], "tap": t["ok"],
                 "cursor": cur, "fg": fg})
    key = (r["detected"], t["ok"])
    if key != prev:
        cv2.imwrite(os.path.join(OUT, "watch_%03d_%s.png" % (
            shot_n, "res" if r["detected"] else ("tap" if t["ok"] else "none"))), img)
        shot_n += 1
        prev = key
    time.sleep(0.08)

with open(os.path.join(OUT, "watch.json"), "w", encoding="utf-8") as f:
    json.dump(rows, f)
print("frames", len(rows), "shots", shot_n)
