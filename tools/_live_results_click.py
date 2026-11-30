"""One measured THROW AGAIN click on the live results screen, with diagnostics."""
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
user32 = ctypes.windll.user32


def focus(hwnd):
    try:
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
        print("focus:", exc)
    return int(user32.GetForegroundWindow()) == int(hwnd)


HOLD = float(os.environ.get("HOLD", "0.08"))
WAIT = float(os.environ.get("WAIT", "1.5"))

procs = C.find_roblox_processes()
win = C.find_roblox_window([p for p, _ in procs])
hwnd = win["handle"]
print("focus:", focus(hwnd))
cap = C.ScreenCapture()
an = C.Analyser()
an.reset()
clicker = C.Clicker()

frame, rect, err = cap.grab_target(hwnd, allow_screen_fallback=False)
res = an.analyse(frame, time.time())
rs = res["results"]
print("results detected:", rs.get("detected"), "conf:", rs.get("confidence"),
      "source:", rs.get("source"))
if not rs.get("detected") or not rs.get("click_box"):
    print("no results screen right now")
    raise SystemExit(1)
bx, by, bw, bh = [int(v) for v in rs["click_box"]]
print("button box", [bx, by, bw, bh],
      "text box", (rs.get("text") or {}).get("box"),
      "label score", (rs.get("text") or {}).get("score"))

print("waiting %.2fs before clicking (button appears after the reward animation)" % WAIT)
time.sleep(WAIT)
frame2, rect2, _ = cap.grab_target(hwnd, allow_screen_fallback=False)
res2 = an.analyse(frame2, time.time())
rs2 = res2["results"]
print("still visible:", rs2.get("detected"), rs2.get("confidence"))
box = rs2.get("click_box") or [bx, by, bw, bh]
bx, by, bw, bh = [int(v) for v in box]
cx, cy = bx + bw / 2.0, by + bh / 2.0
canon = C.normalise(frame2)
ch, cw = canon.shape[:2]          # click_box is in canonical pixels
left, top, sw, sh = rect2
sx = left + cx / float(cw) * sw
sy = top + cy / float(ch) * sh
print("canon %dx%d -> client fraction (%.3f, %.3f)" % (cw, ch, cx / cw, cy / ch))
print("clicking screen (%.1f, %.1f) client %s" % (sx, sy, C.screen_to_client(hwnd, sx, sy)))
ok, cerr = clicker.click_screen(sx, sy, hwnd=hwnd, require_foreground=True, hold_s=HOLD)
print("click:", ok, cerr)
print("record:", json.dumps(clicker.last_record, indent=1))

samples = []
for i in range(25):
    f3, r3, e3 = cap.grab_target(hwnd, allow_screen_fallback=False)
    if f3 is None:
        time.sleep(0.1)
        continue
    r3res = an.analyse(f3, time.time())
    samples.append({"i": i, "results": r3res["results"].get("detected"),
                    "gauge": r3res["gauge"].get("detected"),
                    "rconf": r3res["results"].get("confidence")})
    if not r3res["results"].get("detected") and r3res["gauge"].get("detected"):
        cv2.imwrite(os.path.join(OUT, "after_throw_again.png"), f3)
        break
    time.sleep(0.1)
print("samples:", json.dumps(samples))
gone = [s for s in samples if not s["results"]]
print("results gone in %d/%d frames" % (len(gone), len(samples)))
