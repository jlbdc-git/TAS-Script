"""Click-free live check with the new client capture + structural gauge path."""
import json
import os
import time

import cv2

import cv_module as cm

cm.enable_dpi_awareness()
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "_diagnostics")
os.makedirs(OUT, exist_ok=True)

procs = cm.find_roblox_processes()
win = cm.find_roblox_window([p for p, _ in procs])
if not win:
    print("no roblox window")
    raise SystemExit(1)
print("window", json.dumps(win))
print("client", cm.client_rect_screen(win["handle"]))
print("foreground", cm.Clicker.foreground_hwnd(), "target", win["handle"])

lock = cm.WindowLock()
lock.lock(win)
cap = cm.ScreenCapture()
an = cm.Analyser()
an.reset()

N = int(os.environ.get("CHECK_FRAMES", "40"))
rows = []
for i in range(N):
    probe = lock.probe()
    if not probe["ok"]:
        print("lock:", probe)
        break
    frame, rect, err = cap.grab_target(win["handle"], allow_screen_fallback=False)
    if frame is None:
        print("capture failed:", err)
        time.sleep(0.1)
        continue
    res = an.analyse(frame, time.time())
    g, ga, r = res["game"], res["gauge"], res["results"]
    row = {
        "i": i, "method": cap.last_method, "ret": cap.last_printwindow_ret,
        "shape": list(frame.shape),
        "game": bool(g["detected"]), "gscore": round(float(g["score"]), 2),
        "gauge": bool(ga["detected"]), "box": ga.get("box"),
        "band": ga.get("green_band"), "bar": ga.get("bar_t"),
        "dir": ga.get("direction"), "in_green": ga.get("in_green"),
        "opp": ga.get("opportunity"), "eta": ga.get("eta_ms"),
        "results": bool(r.get("detected")), "rconf": r.get("confidence"),
        "rsrc": r.get("source"),
    }
    row["gauge_debug"] = res.get("gauge_debug")
    rows.append(row)
    print(json.dumps(row))
    with open(os.path.join(OUT, "live_gauge_log.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(row.get("gauge_debug") or {}, default=str) + "\n")
    cv2.imwrite(os.path.join(OUT, "raw_%02d.png" % i), frame)
    if ga.get("box"):
        vis = frame.copy()
        x, y, w, h = [int(v) for v in ga["box"]]
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 255, 255), 2)
        band = ga.get("green_band")
        if band:
            cv2.line(vis, (x - 6, int(y + band[0] * h)), (x + w + 6, int(y + band[0] * h)), (255, 0, 0), 2)
            cv2.line(vis, (x - 6, int(y + band[1] * h)), (x + w + 6, int(y + band[1] * h)), (255, 0, 0), 2)
        if ga.get("bar_t") is not None:
            cv2.line(vis, (x - 20, int(y + ga["bar_t"] * h)), (x + w + 20, int(y + ga["bar_t"] * h)), (0, 255, 0), 2)
        cv2.imwrite(os.path.join(OUT, "livecheck_%02d.png" % i), vis)
    if i == 0:
        cv2.imwrite(os.path.join(OUT, "livecheck_frame0.png"), frame)
    time.sleep(0.1)

with open(os.path.join(OUT, "live_check.json"), "w", encoding="utf-8") as f:
    json.dump(rows, f, indent=2)
gauge_rows = [r for r in rows if r["gauge"]]
print("\nSUMMARY: frames=%d gauge_seen=%d green=%d bar=%d results=%d" % (
    len(rows), len(gauge_rows),
    sum(1 for r in gauge_rows if r["band"]),
    sum(1 for r in gauge_rows if r["bar"] is not None),
    sum(1 for r in rows if r["results"])))
if gauge_rows:
    print("box example:", gauge_rows[0]["box"], "band:", gauge_rows[0]["band"])
