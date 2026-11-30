"""Structural gauge pill detector vs. the template path, on every available frame."""
import os

import cv2
import numpy as np


def pill_candidates(frame_bgr):
    H, W = frame_bgr.shape[:2]
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    S, V = hsv[:, :, 1], hsv[:, :, 2]
    vivid = ((S > 120) & (V > 120)).astype(np.uint8)
    vivid[:, :int(W * 0.15)] = 0
    vivid[:, int(W * 0.85):] = 0
    vivid = cv2.morphologyEx(vivid, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, labels, stats, _cent = cv2.connectedComponentsWithStats(vivid, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if h < H * 0.12 or w < 6 or w > W * 0.12:
            continue
        ar = h / float(w)
        if not (2.2 <= ar <= 9.0):
            continue
        fill = area / float(w * h)
        if fill < 0.55:
            continue
        if abs((x + w / 2.0) - W / 2.0) > W * 0.14:
            continue
        out.append({"box": [x, y, w, h], "area": area, "ar": round(ar, 2),
                    "fill": round(fill, 2)})
    out.sort(key=lambda c: c["area"], reverse=True)
    return out


def check(path):
    frame = cv2.imread(path)
    if frame is None:
        return
    H, W = frame.shape[:2]
    canon = cv2.resize(frame, (max(1, int(round(W * 720.0 / H))), 720),
                       interpolation=cv2.INTER_AREA)
    cands = pill_candidates(canon)
    print("\n%s  raw %dx%d canon %dx%d" % (os.path.basename(path), W, H,
                                          canon.shape[1], canon.shape[0]))
    for c in cands[:4]:
        print("   pill", c)
    vis = canon.copy()
    for c in cands[:3]:
        x, y, w, h = c["box"]
        cv2.rectangle(vis, (x, y), (x + w, y + h), (0, 255, 255), 2)
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "_diagnostics",
                       "pill_" + os.path.basename(path))
    cv2.imwrite(out, cv2.resize(vis, (700, int(vis.shape[0] * 700 / vis.shape[1]))))
    print("   ->", out)


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for p in [os.path.join(HERE, "_diagnostics", "live_A_00.png"),
          os.path.join(HERE, "_diagnostics", "live_B_00.png")]:
    if os.path.isfile(p):
        check(p)
for n in sorted(os.listdir(os.path.join(HERE, "_test_cases"))):
    if n.endswith(".png"):
        check(os.path.join(HERE, "_test_cases", n))
