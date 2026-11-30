"""Inspect structural gauge candidates on the video and on tricky stills."""
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import cv_module as C

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
video = os.path.join(os.path.dirname(HERE), "references", "Recording 2026-11-25 012157.mp4")

cap = cv2.VideoCapture(video)
print("video size", cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT),
      "fps", cap.get(cv2.CAP_PROP_FPS))
frames = {}
for idx in (0, 12, 20, 60, 120):
    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
    ok, fr = cap.read()
    if ok:
        frames["video_%d" % idx] = fr
cap.release()

for name in ("03_game_gauge_top.png", "04_game_gauge_bottom.png", "06_game_nogauge.png",
             "05_game_nogauge_bamboo.png"):
    p = os.path.join(HERE, "_test_cases", name)
    if os.path.isfile(p):
        frames[name] = cv2.imread(p)

for name, raw in frames.items():
    canon = C.normalise(raw)
    H, W = canon.shape[:2]
    cands = C.GaugeTracker._pill_boxes(canon)
    print("\n== %s raw=%s canon=%dx%d" % (name, raw.shape, W, H))
    for c in cands[:3]:
        ob = C.GaugeTracker._outline_box(canon, c["box"])
        print("   seed", c["box"], "area", c["area"], "fill", round(c["fill"], 2),
              "aspect", round(c["aspect"], 2), "-> outline", ob,
              "ratio", round(ob[3] / float(max(1, ob[2])), 2))
    score, box = C.GaugeTracker().locate_pill(canon)
    print("   locate_pill ->", score, box)
