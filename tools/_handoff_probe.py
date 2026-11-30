"""Watch the results -> throw screen handoff frame by frame.

Run:  python -u _handoff_probe.py observe   (no clicks, 8 s)
      python -u _handoff_probe.py handoff   (press THROW AGAIN once, watch 25 s)

Every frame records what the engine sees: gauge score/box/stable/bar, the
TAP TO THROW score and box, and whether the results screen is still up.  A few
frames are saved so the real throw screen can be inspected.
"""
import json
import os
import sys
import time

import cv2

import cv_module as m

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_diagnostics")
os.makedirs(OUT, exist_ok=True)


def find_win():
    procs = m.find_roblox_processes()
    if not procs:
        return None
    return m.find_roblox_window([p for p, _ in procs])


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "observe"
    seconds = 25.0 if mode == "handoff" else 8.0

    win = find_win()
    if win is None:
        print("no Roblox window")
        return 2
    print("window", win["handle"], "pid", win.get("pid"), "rect", win["rect"])

    capture = m.ScreenCapture()
    an = m.Analyser(sensitivity=0.5)
    clicker = m.Clicker()
    tap_det = m.TapDetector()
    frame, client, err = capture.grab_target(win["handle"], allow_screen_fallback=True)
    if frame is None:
        print("capture failed:", err)
        return 2
    print("client", client, "frame", frame.shape)

    fg = m.Clicker.foreground_hwnd()
    print("foreground", fg, "match", int(fg or 0) == int(win["handle"]))

    if mode == "handoff":
        res = an.results.detect(cv2.cvtColor(m.normalise(frame), cv2.COLOR_BGR2GRAY),
                               m.normalise(frame))
        print("results at start:", res["detected"], res.get("confidence"), res.get("reason"))
        if not res.get("detected") or not res.get("click_box"):
            print("no THROW AGAIN on screen - start from the results screen")
            return 3
        box = res["click_box"]
        # detection boxes are in the canonical (720 px tall) frame, so the
        # screen mapping has to use the same shape
        h, w = m.normalise(frame).shape[:2]
        left, top, cw, ch = client
        sx = left + (box[0] + box[2] / 2.0) / w * cw
        sy = top + (box[1] + box[3] / 2.0) / h * ch
        ok, cerr = clicker.click_screen(sx, sy, hwnd=win["handle"], hold_s=0.06)
        print("THROW AGAIN press:", ok, cerr, "at", (round(sx), round(sy)))

    rows = []
    saved = 0
    start = time.time()
    n = 0
    while time.time() - start < seconds:
        n += 1
        frame, client, err = capture.grab_target(win["handle"], allow_screen_fallback=True)
        if frame is None:
            time.sleep(0.08)
            continue
        now = time.time() - start
        out = an.analyse(frame, time.time())
        g = out["gauge"]
        r = out["results"]
        tap = tap_det.detect(cv2.cvtColor(out["frame"], cv2.COLOR_BGR2GRAY))
        row = {
            "t": round(now, 2),
            "gauge": bool(g["detected"]),
            "gscore": round(float(g.get("score") or 0.0), 3),
            "gbox": g.get("box"),
            "stable": g.get("stable"),
            "reject": g.get("reject"),
            "bar": g.get("bar_t"),
            "bar_px": g.get("bar_px"),
            "dir": g.get("direction"),
            "green": g.get("green_band_px"),
            "res": bool(r["detected"]),
            "tap": round(float(tap.get("score") or 0.0), 3),
            "tapbox": tap.get("box"),
        }
        rows.append(row)
        print("t=%6.2f gauge=%d %.3f %s stable=%s bar=%s px=%s dir=%s green=%s res=%d tap=%.3f %s"
              % (now, row["gauge"], row["gscore"], row["gbox"], row["stable"], row["bar"],
                 row["bar_px"], row["dir"], row["green"], row["res"], row["tap"], row["tapbox"]),
              flush=True)
        if saved < 8 and (tap.get("ok") or g["detected"]):
            saved += 1
            cv2.imwrite(os.path.join(OUT, "handoff_%02d.png" % saved), out["frame"])
            print("   saved handoff_%02d.png" % saved, flush=True)
        time.sleep(0.10)

    with open(os.path.join(OUT, "handoff.json"), "w") as fh:
        json.dump(rows, fh, indent=1)
    print("\nframes", n, "gauge frames", sum(1 for r in rows if r["gauge"]),
          "tap frames", sum(1 for r in rows if r["tap"] >= 0.8))
    return 0


if __name__ == "__main__":
    sys.exit(main())
