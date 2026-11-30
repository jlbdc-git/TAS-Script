"""Offline evaluation: text-template vs OCR-style approaches for THROW AGAIN.

Builds a dedicated "THROW AGAIN" text template from one saved results
screenshot, then measures how it scores on the other saved screenshots
(the dark BLACK HOLE BLOOM backdrop and the light UFO MUSHROOM one) plus a
set of non-results frames that must NOT match.
"""
import glob
import json
import os
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CANON_H = 720
DIAG = os.path.join(HERE, "_diagnostics")
CASES = os.path.join(HERE, "_test_cases")
OUT = os.path.join(DIAG, "text_template.png")

# bottom band of the canonical frame where the two buttons live
ROI = (0.02, 0.55, 0.98, 1.00)


def canon(img):
    h, w = img.shape[:2]
    f = CANON_H / float(h)
    return cv2.resize(img, (max(1, int(round(w * f))), CANON_H),
                      interpolation=cv2.INTER_AREA)


def load(path):
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    return None if img is None else canon(img)


def match_text(gray, tpl, roi=ROI, scales=np.arange(0.86, 1.19, 0.03)):
    H, W = gray.shape[:2]
    x0, y0 = int(W * roi[0]), int(H * roi[1])
    x1, y1 = int(W * roi[2]), int(H * roi[3])
    sub = gray[y0:y1, x0:x1]
    best = {"score": -1.0, "box": None, "scale": None}
    for s in scales:
        t = cv2.resize(tpl, None, fx=float(s), fy=float(s),
                       interpolation=cv2.INTER_AREA)
        th, tw = t.shape[:2]
        if th >= sub.shape[0] or tw >= sub.shape[1]:
            continue
        r = cv2.matchTemplate(sub, t, cv2.TM_CCOEFF_NORMED)
        _, mx, _, ml = cv2.minMaxLoc(r)
        if mx > best["score"]:
            best = {"score": round(float(mx), 4),
                    "box": [int(ml[0] + x0), int(ml[1] + y0), int(tw), int(th)],
                    "scale": round(float(s), 3)}
    return best


def green_blob_around(img, tbox, tol=0.5):
    """Green button body that geometrically surrounds `tbox`."""
    H, W = img.shape[:2]
    tx, ty, tw, th = tbox
    pad_x, pad_y = int(tw * 0.35), int(th * 1.2)
    x0, y0 = max(0, tx - pad_x), max(0, ty - pad_y)
    x1, y1 = min(W, tx + tw + pad_x), min(H, ty + th + pad_y)
    roi = img[y0:y1, x0:x1]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([35, 90, 90]), np.array([95, 255, 255]))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for c in contours:
        bx, by, bw, bh = cv2.boundingRect(c)
        gx, gy = bx + x0, by + y0
        # the text box centre must be inside the blob
        cx, cy = tx + tw / 2.0, ty + th / 2.0
        if not (gx <= cx <= gx + bw and gy <= cy <= gy + bh):
            continue
        # and the text must sit inside with margin (no edge-clipping)
        if not (tx >= gx - 2 and tx + tw <= gx + bw + 2):
            continue
        if best is None or bw * bh > best[2] * best[3]:
            best = [gx, gy, bw, bh]
    return best


def checks(img, tbox, gbox):
    H, W = img.shape[:2]
    tx, ty, tw, th = tbox
    gx, gy, gw, gh = gbox
    return {
        "text_inside_button": bool(gx <= tx and tx + tw <= gx + gw and
                                   gy <= ty and ty + th <= gy + gh),
        "button_aspect": round(gw / float(max(1, gh)), 2),
        "button_h_frac": round(gh / float(H), 3),
        "button_w_frac": round(gw / float(W), 3),
        "reasonable": bool(1.6 <= gw / float(max(1, gh)) <= 6.0 and
                           0.02 * H <= gh <= 0.18 * H and
                           0.06 * W <= gw <= 0.45 * W),
    }


def main():
    dark_path = os.path.join(DIAG, "fresh_res.png")
    light_path = os.path.join(DIAG, "light_res.png")
    dark, light = load(dark_path), load(light_path)
    print("dark", dark.shape, "light", light.shape)

    # --- build the text template from the DARK screenshot -----------------
    # button ~ [144,628,193,52]; white label sits inside it.
    tg = cv2.cvtColor(dark, cv2.COLOR_BGR2GRAY)
    tpl = tg[637:674, 156:327]
    cv2.imwrite(OUT, tpl)
    print("template", tpl.shape, "->", OUT)

    report = {}
    for name, img in (("dark(black hole bloom)", dark), ("light(ufo mushroom)", light)):
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        r = match_text(gray, tpl)
        g = green_blob_around(img, r["box"]) if r["box"] else None
        entry = {"match": r, "green": g}
        if g:
            entry["checks"] = checks(img, r["box"], g)
            entry["center"] = [g[0] + g[2] / 2.0, g[1] + g[3] / 2.0]
        report[name] = entry
        print("\n== %s ==" % name)
        print(" text match ", r)
        print(" green box  ", g)
        print(" checks     ", entry.get("checks"))
        print(" center     ", entry.get("center"))

    # --- false positives: every other saved frame -------------------------
    skip = {os.path.abspath(dark_path), os.path.abspath(light_path)}
    paths = sorted(glob.glob(os.path.join(DIAG, "*.png")) +
                   glob.glob(os.path.join(CASES, "*.png")))
    fps = []
    for p in paths:
        if os.path.abspath(p) in skip:
            continue
        img = load(p)
        if img is None:
            continue
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        r = match_text(gray, tpl)
        if r["box"] is None:
            continue
        g = green_blob_around(img, r["box"])
        passed = bool(g and checks(img, r["box"], g)["reasonable"])
        fps.append((os.path.basename(p), r["score"],
                    "ACCEPT" if passed else "-"))
    fps.sort(key=lambda t: -t[1])
    print("\n== non-results frames (text score / verdict) ==")
    for name, score, verdict in fps[:15]:
        print("  %-30s %.3f %s" % (name, score, verdict))
    accepted = [f for f in fps if f[2] == "ACCEPT"]
    print("\nfalse accepts:", len(accepted), accepted)

    report["false_accepts"] = accepted
    report["all_scores"] = fps
    with open(os.path.join(DIAG, "text_detect.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
