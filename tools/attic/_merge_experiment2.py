"""Pill box = merge of the dark-outline fragments that the white bar splits."""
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
        if h < H * 0.06 or w < 6 or w > W * 0.15:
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


def merge_outline(frame, seed):
    x, y, w, h = seed
    H, W = frame.shape[:2]
    V = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)[:, :, 2]
    dark = (V < 85).astype(np.uint8)
    dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    cx = x + w / 2.0
    xlo = int(max(0, cx - w * 1.4))
    xhi = int(min(W, cx + w * 1.4))
    ylo = int(max(0, y - h * 0.9))
    yhi = int(min(H, y + h + h * 0.9))
    patch = dark[ylo:yhi, xlo:xhi]
    contours, _ = cv2.findContours(patch, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for c in contours:
        bx, by, bw, bh = cv2.boundingRect(c)
        if bw < w * 0.9 or bw > w * 2.4:
            continue
        if abs((bx + bw / 2.0) - (cx - xlo)) > w * 0.7:
            continue
        boxes.append([bx + xlo, by + ylo, bw, bh])
    if not boxes:
        return seed, []
    top = min(b[1] for b in boxes)
    bottom = max(b[1] + b[3] for b in boxes)
    left = min(b[0] for b in boxes)
    right = max(b[0] + b[2] for b in boxes)
    if not (w * 2.0 <= bottom - top <= w * 8.0):
        return seed, boxes
    return [int(left), int(top), int(right - left), int(bottom - top)], boxes


HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
print("=== live frames ===")
rows = []
for p in sorted(glob.glob(os.path.join(HERE, "_diagnostics", "livecheck_[0-9][0-9].png"))):
    img = cv2.imread(p)
    H, W = img.shape[:2]
    canon = cv2.resize(img, (int(round(W * 720.0 / H)), 720), interpolation=cv2.INTER_AREA)
    seeds = seed_boxes(canon)
    box, parts = merge_outline(canon, seeds[0]) if seeds else (None, [])
    rows.append(box)
    print(os.path.basename(p), "seed", seeds[0] if seeds else None, "->", box, "parts", parts)

valid = [b for b in rows if b]
a = np.array(valid, dtype=float)
print("\nfound %d/%d  mean w=%.1f h=%.1f std h=%.2f | top %d..%d bottom %d..%d" % (
    len(valid), len(rows), a[:, 2].mean(), a[:, 3].mean(), a[:, 3].std(),
    a[:, 1].min(), a[:, 1].max(), (a[:, 1] + a[:, 3]).min(), (a[:, 1] + a[:, 3]).max()))

print("\n=== reference frames ===")
for p in sorted(glob.glob(os.path.join(HERE, "_test_cases", "*.png"))):
    img_path = p
    img = cv2.imread(img_path)
    H, W = img.shape[:2]
    canon = cv2.resize(img, (int(round(W * 720.0 / H)), 720), interpolation=cv2.INTER_AREA)
    seeds = seed_boxes(canon)
    print(os.path.basename(p), seeds[:1], "->", merge_outline(canon, seeds[0])[0] if seeds else None)
