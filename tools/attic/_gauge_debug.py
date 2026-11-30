"""Why does the gauge template miss the live Roblox frame?  Every scale, in order."""
import json
import os
import sys

import cv2
import numpy as np

import cv_module as cm

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(HERE, "_diagnostics")

print("GAUGE_MATCH_THRESHOLD =", cm.GAUGE_MATCH_THRESHOLD)
print("CANON_H =", cm.CANON_H)

frames = []
for name in ("live_A_00.png", "live_B_00.png"):
    p = os.path.join(OUT, name)
    if os.path.isfile(p):
        frames.append((name, cv2.imread(p)))
if not frames:
    for n in sorted(os.listdir(os.path.join(HERE, "_test_cases"))):
        if n.endswith(".png"):
            frames.append(("case:" + n, cv2.imread(os.path.join(HERE, "_test_cases", n))))

markers = cm.load_markers(verbose=False)
gauge_markers = [m for m in markers if m.kind in ("gauge", "gauge_head")]

for name, raw in frames:
    canon = cm.normalise(raw)
    gray = cm.to_gray(canon)
    small = cv2.resize(gray, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    print("\n==", name, "raw", raw.shape, "canon", canon.shape)
    # head acquisition on half frame
    for m in [x for x in gauge_markers if x.kind == "gauge_head"]:
        s, box = cm.match_marker(small, m, half=True)
        print("  head %-16s half score %.3f box %s" % (m.name, s, box))
    # full-res body over wide scale range
    for m in [x for x in gauge_markers if x.kind == "gauge"]:
        best = (-1, None, None)
        for sc in [round(0.5 + 0.05 * i, 2) for i in range(0, 33)]:
            s, b = cm.match_marker(gray, m, scales=(sc,))
            if s > best[0]:
                best = (s, sc, b)
        print("  body %-16s best %.3f at scale %.2f box %s" % (m.name, best[0], best[1], best[2]))
        # also try its configured scales
        s, b = cm.match_marker(gray, m)
        print("  body %-16s configured  %.3f box %s" % (m.name, s, b))
    # the actual locate() path
    tracker = cm.GaugeTracker()
    s, box = tracker.locate(gray, markers, quick=False)
    print("  locate() -> score %.3f box %s" % (s, box))
    if box:
        band = tracker.green_band_of(canon, box)
        print("  green_band", band, "bar", tracker.find_bar(canon, box))
