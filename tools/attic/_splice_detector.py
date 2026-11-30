"""Splice the text-based THROW AGAIN detector into cv_module.py."""
import io
import os
import re
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(HERE, "cv_module.py")

NEW_CONST = '''# Post-throw results screen.  The only positive evidence accepted there is the
# printed label "THROW AGAIN" inside its green button.  A dedicated grayscale
# template of that label is matched at several scales; the green button around
# it is then measured and validated before anything is clicked.  There is no
# blue GO BACK template and no green/blue pairing requirement -- GO BACK is
# simply never a target, because only a box built around that exact text is.
RESULT_TEXT_TEMPLATE = "results_throw_again_text"
RESULT_TEXT_ROI = (0.02, 0.52, 0.98, 1.00)   # bottom band holding both buttons
RESULT_TEXT_SCALES = (0.84, 0.88, 0.92, 0.96, 1.0, 1.04, 1.08, 1.12, 1.16)
RESULT_TEXT_THRESHOLD = 0.78   # real label >= 0.86, ordinary game text <= 0.62
RESULT_GREEN_MIN = 0.28        # green body fraction inside the button box

'''

NEW_CLASS = '''class ResultsDetector:
    """Find THROW AGAIN by reading its label, then the button around it.

    Detection is deliberately literal: the words "THROW AGAIN" are matched as an
    image at a handful of scales in the bottom band of the frame, and a button
    is only reported when that label sits inside a green control with sensible
    proportions.  Colour alone never identifies a button, the blue GO BACK
    control is never searched for, and anything less than a confident read means
    "wait and try again" rather than "click something plausible".
    """

    def __init__(self):
        self.template = None
        self.template_error = None
        self._load()

    def _load(self):
        self.template = None
        self.template_error = None
        path = os.path.join(TEMPLATE_DIR, RESULT_TEXT_TEMPLATE + ".png")
        if not os.path.isfile(path):
            self.template_error = "results label template missing: %s" % path
            print(self.template_error, file=sys.stderr)
            return
        img = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if img is None or img.size == 0:
            self.template_error = "results label template unreadable: %s" % path
            print(self.template_error, file=sys.stderr)
            return
        self.template = img

    # -- the words ----------------------------------------------------
    def _match_text(self, gray_frame):
        """Best match of the THROW AGAIN label, in canonical frame pixels."""
        empty = {"score": 0.0, "box": None, "scale": None}
        if self.template is None:
            return empty
        h, w = gray_frame.shape[:2]
        x0, y0, x1, y1 = roi_slice((h, w), RESULT_TEXT_ROI)
        roi = gray_frame[y0:y1, x0:x1]
        if roi.size == 0:
            return empty
        best = dict(empty)
        for scale in RESULT_TEXT_SCALES:
            tpl = cv2.resize(self.template, None, fx=float(scale), fy=float(scale),
                             interpolation=cv2.INTER_AREA)
            th, tw = tpl.shape[:2]
            if th >= roi.shape[0] or tw >= roi.shape[1]:
                continue
            res = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
            _, score, _, loc = cv2.minMaxLoc(res)
            if score > best["score"]:
                best = {"score": round(float(score), 4),
                        "box": [int(loc[0] + x0), int(loc[1] + y0), int(tw), int(th)],
                        "scale": round(float(scale), 3)}
        return best

    # -- the button around the words ----------------------------------
    @staticmethod
    def _button_around_text(frame_bgr, tbox):
        """Box of the control the label is printed on, tightened by its border.

        The button is drawn with a dark border.  Starting just outside the label
        and walking outwards, the first row (and column) that is nearly all dark
        across the label's span is the button's edge.  Measuring from the border
        keeps green scenery behind the modal out of the box, which a plain
        colour flood cannot do on grass or foliage.
        """
        h, w = frame_bgr.shape[:2]
        tx, ty, tw, th = [int(v) for v in tbox]
        val = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)[:, :, 2]
        x0, x1 = max(0, tx), min(w, tx + tw)
        if x1 - x0 < 8:
            return None

        def dark_row(y):
            return float((val[y, x0:x1] < 70).mean()) >= 0.55

        top = None
        for y in range(ty - 1, max(-1, ty - int(th * 1.2)), -1):
            if y < 0:
                break
            if dark_row(y):
                top = y
                break
        bottom = None
        for y in range(ty + th, min(h, ty + th + int(th * 1.2))):
            if dark_row(y):
                bottom = y + 1
                break
        if top is None or bottom is None or bottom - top < th:
            return None

        def dark_col(x):
            return float((val[top + 2:max(top + 3, bottom - 2), x] < 70).mean()) >= 0.55

        left = None
        for x in range(tx - 1, max(-1, tx - int(tw * 0.8)), -1):
            if x < 0:
                break
            if dark_col(x):
                left = x
                break
        right = None
        for x in range(tx + tw, min(w, tx + tw + int(tw * 0.8))):
            if dark_col(x):
                right = x + 1
                break
        if left is None or right is None or right - left < tw:
            return None
        return [int(left), int(top), int(right - left), int(bottom - top)]

    @staticmethod
    def _green_body(frame_bgr, tbox):
        """Fallback: the green blob the label sits on (no border readable)."""
        h, w = frame_bgr.shape[:2]
        tx, ty, tw, th = [int(v) for v in tbox]
        px, py = int(tw * 0.42), int(th * 0.95)
        x0, y0 = max(0, tx - px), max(0, ty - py)
        x1, y1 = min(w, tx + tw + px), min(h, ty + th + py)
        roi = frame_bgr[y0:y1, x0:x1]
        if roi.size == 0:
            return None
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, np.array([35, 90, 90]), np.array([95, 255, 255]))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        count, _labels, stats, _cent = cv2.connectedComponentsWithStats(mask, 8)
        cx, cy = tx + tw / 2.0 - x0, ty + th / 2.0 - y0
        best = None
        for i in range(1, count):
            bx, by, bw, bh, area = stats[i]
            if area < 400:
                continue
            if not (bx - 6 <= cx <= bx + bw + 6 and by - 6 <= cy <= by + bh + 6):
                continue
            if best is None or area > best[4]:
                best = (int(bx + x0), int(by + y0), int(bw), int(bh), int(area))
        return None if best is None else list(best[:4])

    @staticmethod
    def _validate(frame_bgr, tbox, button):
        """Is the label really printed inside a button of plausible size?"""
        h, w = frame_bgr.shape[:2]
        tx, ty, tw, th = [int(v) for v in tbox]
        bx, by, bw, bh = [int(v) for v in button]
        inside = bool(bx <= tx and by <= ty and tx + tw <= bx + bw and ty + th <= by + bh)
        patch = frame_bgr[max(0, by):max(1, by + bh), max(0, bx):max(1, bx + bw)]
        green = 0.0
        if patch.size:
            hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
            mask = cv2.inRange(hsv, np.array([35, 80, 80]), np.array([95, 255, 255]))
            green = float((mask > 0).mean())
        return {
            "text_inside": inside,
            "size": bool(0.03 * h <= bh <= 0.14 * h and 0.08 * w <= bw <= 0.50 * w),
            "aspect": bool(1.6 <= bw / float(max(1, bh)) <= 5.5),
            "label_fits": bool(0.55 <= tw / float(max(1, bw)) <= 0.95 and
                               1.05 <= bh / float(max(1, th)) <= 2.0),
            "green_body": bool(green >= RESULT_GREEN_MIN),
            "green_fraction": round(green, 3),
        }

    # -- public ------------------------------------------------------
    def detect(self, gray_frame, frame_bgr):
        """{detected, confidence, click_box, click_point, reason, text, button}."""
        match = self._match_text(gray_frame)
        out = {
            "detected": False,
            "confidence": float(match["score"]),
            "source": None,
            "reason": None,
            "text": match,
            "button": None,
            "click_box": None,
            "click_point": None,
        }
        if self.template is None:
            out["reason"] = self.template_error or "results label template not loaded"
            return out
        if match["box"] is None:
            out["reason"] = "no THROW AGAIN text in the button band"
            return out
        if match["score"] < RESULT_TEXT_THRESHOLD:
            out["reason"] = "THROW AGAIN text %.3f below %.2f" % (
                match["score"], RESULT_TEXT_THRESHOLD)
            return out
        text_box = match["box"]
        button = self._button_around_text(frame_bgr, text_box) or \\
            self._green_body(frame_bgr, text_box)
        if button is None:
            out["reason"] = "text found but no button body around it"
            return out
        checks = self._validate(frame_bgr, text_box, button)
        out["button"] = button
        out["checks"] = checks
        failed = [k for k in ("text_inside", "size", "aspect", "label_fits", "green_body")
                  if not checks.get(k)]
        if failed:
            out["reason"] = "button rejected: %s" % ", ".join(failed)
            return out
        out["detected"] = True
        out["source"] = "text"
        out["confidence"] = float(match["score"])
        out["click_box"] = button
        out["click_point"] = [button[0] + button[2] / 2.0, button[1] + button[3] / 2.0]
        return out

'''

src = io.open(SRC, encoding="utf-8").read()
orig = src

a1 = "# Post-throw results screen."
b1 = "# Automation timing."
i, j = src.find(a1), src.find(b1)
assert i > 0 and j > i, "const anchors not found"
src = src[:i] + NEW_CONST + src[j:]

a2 = "class ResultsDetector:"
b2 = "# --------------------------------------------------------------------------\n# Analyser"
i, j = src.find(a2), src.find(b2)
assert i > 0 and j > i, "class anchors not found"
src = src[:i] + NEW_CLASS + "\n" + src[j:]

io.open(SRC, "w", encoding="utf-8", newline="\n").write(src)
print("const block replaced:", orig.count(a1), "class replaced:", orig.count(a2))
print("new size", len(src), "old", len(orig))
