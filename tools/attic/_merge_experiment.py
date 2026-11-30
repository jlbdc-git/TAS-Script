"""Full pill box by unioning vivid + white bar + dark outline inside the x band."""
import glob
import os

import cv2
import numpy as np


def seed_boxes(frame):
    H, W = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    S, V = hsv[:, :, 1], hsv[:, :, 2]
    mask = ((S > 120) & (V > 120)).astype(np.uint8)
    mask[:, :int(W * 0.15)] = 0
    mask[:, int(W * 0.85):] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, _l, stats, _c = cv2.connectedComponentsWithStats(mask, 8)
    out = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in stats[i])
        if h < H * 0.08 or w < 6 or w > W * 0.15:
            continue
        if not (0.5 <= h / float(w) <= 12.0):
            continue
        if area / float(max(1, w * h)) < 0.5:
            continue
        if abs((x + w / 2.0) - W / 2.0) > W * 0.14:
            continue
        out.append((area, [x, y, w, h]))
    out.sort(reverse=True)
    return [b for _a, b in out]


def full_pill(frame, seed):
    x, y, w, h = seed
    H, W = frame.shape[:2]
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    S, V = hsv[:, :, 1], hsv[:, :, 2]
    union = (((S > 120) & (V > 120)) | ((S < 95) & (V > 175)) | (V < 85)).astype(np.uint8)
    band = np.zeros((H, W), np.uint8)
    band[:, max(0, x - int(w * 0.3)):min(W, x + w + int(w * 0.3))] = 1
    mask = (union & band)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    n, labels, stats, _c = cv2.connectedComponentsWithStats(mask, 8)
    lab = labels[min(H - 1, y + h // 2), min(W - 1, x + w // 2)]
    if lab <= 0:
        return seed
    _sx, sy, _sw, sh, _a = (int(v) for v in stats[lab])
    top = max(sy, y - int(w * 1.5))
    bottom = min(sy + sh, y + h + int(w * 1.5))
    if bottom - top < w * 2:
        return seed
    return [x, top, w, bottom - top]


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
print("=== live frames ===")
rows = []
for p in sorted(glob.glob(os.path.join(HERE, "_diagnostics", "livecheck_[0-9][0-9].png"))):
    img = cv2.imread(p)
    H, W = img.shape[:2]
    canon = cv2.resize(img, (int(round(W * 720.0 / H)), 720), interpolation=cv2.INTER_AREA)
    seeds = seed_boxes(canon)
    box = full_pill(canon, seeds[0]) if seeds else None
    rows.append(box)
    print(os.path.basename(p), "seed", seeds[0] if seeds else None, "->", box)

valid = [b for b in rows if b]
if valid:
    a = np.array(valid, dtype=float)
    print("\nfound %d/%d mean w=%.1f h=%.1f std h=%.2f | y %d..%d bottom %d..%d" % (
        len(valid), len(rows), a[:, 2].mean(), a[:, 3].mean(), a[:, 3].std(),
        a[:, 1].min(), a[:, 1].max(), (a[:, 1] + a[:, 3]).min(), (a[:, 1] + a[:, 3]).max()))

print("\n=== reference frames ===")
for p in sorted(glob.glob(os.path.join(HERE, "_test_cases", "*.png"))):
    img = cv2.imread(p)
    H, W = img.shape[:2]
    canon = cv2.resize(img, (int(round(W * 720.0 / H)), 720), interpolation=cv2.INTER_AREA)
    seeds = seed_boxes(canon)
    print(os.path.basename(p), seeds[:1], "->", full_pill(canon, seeds[0]) if seeds else None)
