"""Gauge pill from its thick black outline: stable across frames?"""
import glob
import os

import cv2
import numpy as np


def outline_pills(frame_bgr):
    H, W = frame_bgr.shape[:2]
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    S, V = hsv[:, :, 1], hsv[:, :, 2]
    dark = (V < 75).astype(np.uint8)
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    xlo, xhi = int(W * 0.15), int(W * 0.85)
    dark[:, :xlo] = 0
    dark[:, xhi:] = 0
    contours, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    vivid = ((S > 120) & (V > 120))
    out = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if w < 8 or w > W * 0.15 or h < H * 0.12:
            continue
        ar = h / float(w)
        if not (2.0 <= ar <= 9.0):
            continue
        if abs((x + w / 2.0) - W / 2.0) > W * 0.14:
            continue
        inner = vivid[y + int(h * 0.08):y + int(h * 0.92),
                      x + int(w * 0.22):x + int(w * 0.78)]
        if inner.size == 0:
            continue
        vfrac = float(inner.mean())
        if vfrac < 0.45:
            continue
        out.append({"box": [x, y, w, h], "area": float(cv2.contourArea(c)),
                    "aspect": round(ar, 2), "vivid": round(vfrac, 2)})
    out.sort(key=lambda d: d["area"], reverse=True)
    return out


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
print("=== live frames (same static gauge, box must not move) ===")
boxes = []
for p in sorted(glob.glob(os.path.join(HERE, "_diagnostics", "livecheck_frame0.png")) +
                glob.glob(os.path.join(HERE, "_diagnostics", "livecheck_[0-9][0-9].png"))):
    img = cv2.imread(p)
    if img is None or "frame0" in p:
        continue
    H, W = img.shape[:2]
    canon = cv2.resize(img, (int(round(W * 720.0 / H)), 720), interpolation=cv2.INTER_AREA)
    c = outline_pills(canon)
    boxes.append(c[0]["box"] if c else None)
    print(os.path.basename(p), c[:2])

valid = [b for b in boxes if b]
if valid:
    arr = np.array(valid, dtype=float)
    print("found %d/%d  mean w=%.1f h=%.1f  std w=%.2f h=%.2f  y range %d..%d" % (
        len(valid), len(boxes), arr[:, 2].mean(), arr[:, 3].mean(),
        arr[:, 2].std(), arr[:, 3].std(), arr[:, 1].min(), arr[:, 1].max()))

print("\n=== reference frames ===")
for p in sorted(glob.glob(os.path.join(HERE, "_test_cases", "*.png"))):
    img = cv2.imread(p)
    H, W = img.shape[:2]
    canon = cv2.resize(img, (int(round(W * 720.0 / H)), 720), interpolation=cv2.INTER_AREA)
    print(os.path.basename(p), outline_pills(canon)[:2])
