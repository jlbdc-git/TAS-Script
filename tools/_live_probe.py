"""Live, click-free probe: run the real detection pipeline on the real Roblox window.

Compares two capture framings:
  A) PrintWindow of the whole window rect        (what cv_module does now)
  B) PrintWindow of the client area only         (game pixels, no chrome)

and reports what the analyser sees for each, saving the frames so the
difference can be inspected.
"""
import ctypes
import json
import os
import sys
import time

import numpy as np
import cv2

import cv_module as cm

cm.enable_dpi_awareness()

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "_diagnostics")
os.makedirs(OUT, exist_ok=True)

user32 = ctypes.windll.user32


def client_capture(hwnd):
    """PrintWindow(PW_CLIENTONLY|PW_RENDERFULLCONTENT) into a client-sized bitmap."""
    import win32gui
    import win32ui
    cl, ct, cr, cb = win32gui.GetClientRect(hwnd)
    w, h = cr - cl, cb - ct
    hwnd_dc = mfc_dc = save_dc = bmp = None
    try:
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(mfc_dc, w, h)
        save_dc.SelectObject(bmp)
        ret = int(user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 3))
        raw = bmp.GetBitmapBits(True)
        frame = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4)
        return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR), ret
    finally:
        try:
            if bmp is not None:
                win32gui.DeleteObject(bmp.GetHandle())
        except Exception:
            pass
        for dc in (save_dc, mfc_dc):
            try:
                if dc is not None:
                    dc.DeleteDC()
            except Exception:
                pass
        try:
            if hwnd_dc is not None:
                win32gui.ReleaseDC(hwnd, hwnd_dc)
        except Exception:
            pass


procs = cm.find_roblox_processes()
print("procs:", procs)
if not procs:
    print("NO ROBLOX")
    sys.exit(1)
win = cm.find_roblox_window([p for p, _ in procs])
print("window:", json.dumps(win))

lock = cm.WindowLock()
lock.lock(win)
probe = lock.probe()
print("probe:", probe)
print("lock:", json.dumps(lock.snapshot()))

cap = cm.ScreenCapture()
an = cm.Analyser()
an.reset()

report = []
N = int(os.environ.get("PROBE_FRAMES", "25"))
for i in range(N):
    cycle = time.time()
    probe = lock.probe()
    if not probe["ok"]:
        print("probe lost:", probe)
        break
    frame, err = cap.grab_window(win["handle"], probe["rect"],
                                 allow_screen_fallback=False)
    row = {"i": i}
    if frame is None:
        row["capture"] = "FAILED: %s" % err
        print(json.dumps(row))
        time.sleep(0.15)
        continue
    row["capture"] = {"method": cap.last_method,
                      "ret": cap.last_printwindow_ret,
                      "shape": list(frame.shape),
                      "std": round(float(frame.std()), 2)}
    res = an.analyse(frame, cycle)
    g, ga, r = res["game"], res["gauge"], res["results"]
    row["A_window_rect"] = {
        "game": bool(g["detected"]), "score": round(float(g["score"]), 3),
        "marker": g.get("marker"), "primary": round(float(g.get("primary_best") or 0), 3),
        "gauge": bool(ga["detected"]), "gauge_score": round(float(ga["score"]), 3),
        "green": bool(ga.get("green_zone")), "bar": bool(ga.get("bar_detected")),
        "results": bool(r.get("detected")),
        "results_conf": round(float(r.get("confidence") or 0), 3),
    }
    cf, cret = client_capture(win["handle"])
    if cf is not None:
        an.reset()
        res2 = an.analyse(cf, cycle)
        g2, ga2, r2 = res2["game"], res2["gauge"], res2["results"]
        row["B_client"] = {
            "shape": list(cf.shape), "std": round(float(cf.std()), 2),
            "game": bool(g2["detected"]), "score": round(float(g2["score"]), 3),
            "marker": g2.get("marker"), "primary": round(float(g2.get("primary_best") or 0), 3),
            "gauge": bool(ga2["detected"]), "gauge_score": round(float(ga2["score"]), 3),
            "green": bool(ga2.get("green_zone")), "bar": bool(ga2.get("bar_detected")),
            "results": bool(r2.get("detected")),
            "results_conf": round(float(r2.get("confidence") or 0), 3),
        }
    row["scores_A"] = {k: round(float(v), 3) for k, v in (g.get("scores") or {}).items()}
    row["scores_B"] = ({k: round(float(v), 3) for k, v in (g2.get("scores") or {}).items()}
                       if cf is not None else {})
    print(json.dumps(row))
    report.append(row)
    if i in (0, 1, 2, 5) or i == N - 1:
        cv2.imwrite(os.path.join(OUT, "live_A_%02d.png" % i), frame)
        if cf is not None:
            cv2.imwrite(os.path.join(OUT, "live_B_%02d.png" % i), cf)
    an.reset()
    time.sleep(0.12)

with open(os.path.join(OUT, "live_probe.json"), "w", encoding="utf-8") as f:
    json.dump(report, f, indent=2)
print("saved", os.path.join(OUT, "live_probe.json"))
