"""Per-frame gauge measurement/indicator log on the reference recording."""
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv_module as C

video = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "references", "Recording 2026-11-25 012157.mp4")

an = C.Analyser()
an.reset()
cap = cv2.VideoCapture(video)
fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
print("video", video, "fps", fps)
i = 0
accepted = 0
stable_frames = 0
bar_frames = 0
opp = 0
rows = []
while True:
    ok, frame = cap.read()
    if not ok:
        break
    t = i / fps
    res = an.analyse(frame, now=t)
    d = res["gauge"]
    rows.append({"i": i, "t": round(t, 2),
                 "measured": d.get("measured_box"), "box": d.get("box"),
                 "stable": d.get("stable"), "reject": d.get("reject"),
                 "bar": d.get("bar_t"), "dir": d.get("direction"),
                 "speed": d.get("speed"), "in_green": d.get("in_green"),
                 "opp": d.get("opportunity"), "eta": d.get("eta_ms"),
                 "band": d.get("green_band")})
    if d.get("box"):
        accepted += 1
    if d.get("stable"):
        stable_frames += 1
    if d.get("bar_t") is not None:
        bar_frames += 1
    if d.get("opportunity"):
        opp += 1
    if i < 400 and i % 6 == 0:
        print("%4d t=%5.2f meas=%s box=%s stable=%s rej=%s band=%s bar=%s dir=%s opp=%s eta=%s" % (
            i, t, d.get("measured_box"), d.get("box"), d.get("stable"),
            d.get("reject"), d.get("green_band"), d.get("bar_t"),
            d.get("direction"), d.get("opportunity"), d.get("eta_ms")))
    i += 1
cap.release()
print("\nframes=%d box=%d stable=%d bar=%d opportunity=%d" % (i, accepted, stable_frames, bar_frames, opp))
wh = [r["box"][3] for r in rows if r["box"]]
print("box height values:", sorted(set(wh)))
print("measured height values:", sorted({r["measured"][3] for r in rows if r["measured"]}))
