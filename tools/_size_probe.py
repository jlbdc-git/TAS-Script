"""Measure results / TAP TO THROW detection across Roblox client sizes.

Read-only apart from resizing the Roblox window.  Uses the engine's own
detectors on the engine's own capture, exactly as the app does.
"""
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv_module as E  # noqa: E402

import _scale_probe as P  # noqa: E402

E.enable_dpi_awareness()
OUT = os.path.join(E.SCRIPT_DIR, "_diagnostics", "scale")
os.makedirs(OUT, exist_ok=True)

def _fmt(v):
    return "%s" % (round(v, 3) if isinstance(v, float) else v)


def run(label, hwnd, samples=5):
    """Full engine pipeline on live frames; reports how many frames matched."""
    analyser = E.Analyser()
    rows = []
    for i in range(samples):
        frame, rect, err, method = P.capture(hwnd)
        if frame is None:
            print("%-10s capture failed: %s" % (label, err))
            return
        out = analyser.analyse(frame)
        rows.append((out, frame, rect, method))
        time.sleep(0.55)
    games = sum(1 for r in rows if r[0]["game"]["detected"])
    res = sum(1 for r in rows if r[0]["results"].get("detected"))
    gauges = sum(1 for r in rows if r[0]["gauge"]["detected"])
    bars = sum(1 for r in rows if r[0]["gauge"]["bar_detected"])
    out, frame, rect, method = rows[-1]
    print("%-10s client=%dx%d ui_scale=%.2f cap=%s  frames=%d"
          % (label, rect[2], rect[3], out["ui_scale"], method, samples))
    print("    GAME     %d/%d   primary best=%.3f secondary=%.3f"
          % (games, samples,
             max(r[0]["game"]["primary_best"] for r in rows),
             max(r[0]["game"]["secondary_best"] for r in rows)))
    print("    RESULTS  %d/%d   best conf=%.3f"
          % (res, samples, max(r[0]["results"].get("confidence") or 0.0 for r in rows)))
    print("    GAUGE    %d/%d   bar %d/%d  best score=%.3f"
          % (gauges, samples, bars, samples,
             max(r[0]["gauge"]["score"] for r in rows)))
    cv2.imwrite(os.path.join(OUT, "res_" + label + ".png"), frame)


def main():
    hit = P.roblox_hwnd()
    if hit is None:
        print("no Roblox window")
        return
    _, hwnd, cls, rect = hit
    was_max = bool(P.USER32.IsZoomed(hwnd))
    print("hwnd=%s class=%s" % (hwnd, cls))
    try:
        run("current", hwnd)
        for cw, ch in [(1600, 900), (1400, 900), (1200, 800), (1000, 700),
                       (960, 540), (800, 600)]:
            P.resize_client(hwnd, cw, ch)
            time.sleep(2.0)
            run("%dx%d" % (cw, ch), hwnd)
    finally:
        if was_max:
            P.USER32.ShowWindow(hwnd, 3)
        print("window restored")


if __name__ == "__main__":
    main()
