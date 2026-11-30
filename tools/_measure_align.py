"""Where in a PrintWindow(window rect) image does the game's client area land?

Determines whether the current capture+click mapping (which uses the window
rect) is offset by the title bar / borders, and whether a client-only capture
carries identical pixels.
"""
import ctypes
import json
import os

import numpy as np
import cv2

import win32gui
import cv_module as cm
from _live_probe import client_capture  # reuses the same PrintWindow variant

cm.enable_dpi_awareness()
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_diagnostics")
os.makedirs(OUT, exist_ok=True)

procs = cm.find_roblox_processes()
win = cm.find_roblox_window([p for p, _ in procs])
hwnd = win["handle"]
left, top, w, h = win["rect"]
cl, ct, cr, cb = win32gui.GetClientRect(hwnd)
cw, ch = cr - cl, cb - ct
cs = win32gui.ClientToScreen(hwnd, (0, 0))
print(json.dumps({
    "window_rect": win["rect"], "client_w_h": [cw, ch],
    "client_origin_screen": list(cs),
    "expected_offset_in_window_image": [cs[0] - left, cs[1] - top],
}, indent=2))

cap = cm.ScreenCapture()
A, err = cap.grab_window(hwnd, win["rect"], allow_screen_fallback=False)
print("A capture:", cap.last_method, cap.last_printwindow_ret, None if A is None else A.shape, err)
B, ret = client_capture(hwnd)
print("B client capture: ret", ret, None if B is None else B.shape)
if A is None or B is None:
    raise SystemExit("capture failed")

cv2.imwrite(os.path.join(OUT, "align_A_window.png"), A)
cv2.imwrite(os.path.join(OUT, "align_B_client.png"), B)

# find B inside A
if B.shape[0] <= A.shape[0] and B.shape[1] <= A.shape[1]:
    res = cv2.matchTemplate(A, B, cv2.TM_CCOEFF_NORMED)
    _, maxv, _, maxloc = cv2.minMaxLoc(res)
    print("B located in A at", maxloc, "score", round(float(maxv), 4))

# expected crop of A at the client offset
ox, oy = cs[0] - left, cs[1] - top
if 0 <= oy and oy + ch <= A.shape[0] and 0 <= ox and ox + cw <= A.shape[1]:
    crop = A[oy:oy + ch, ox:ox + cw]
    if crop.shape == B.shape:
        print("crop[A@%s] vs B mean abs diff:" % ((ox, oy),),
              round(float(np.abs(crop.astype(np.int16) - B.astype(np.int16)).mean()), 2))
    cv2.imwrite(os.path.join(OUT, "align_crop.png"), crop)

# column/row profile: where does the title bar end?
row_means = A.mean(axis=(1, 2))
print("first 40 row means:", [round(float(v), 1) for v in row_means[:40]])
col_means = A.mean(axis=(0, 2))
print("first 20 col means:", [round(float(v), 1) for v in col_means[:20]])
print("last 20 col means:", [round(float(v), 1) for v in col_means[-20:]])

# Does the client capture look like the same scene? compare structural stats
for name, img in (("A", A), ("B", B)):
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    print(name, "shape", img.shape, "mean", round(float(g.mean()), 1),
          "std", round(float(g.std()), 1))
