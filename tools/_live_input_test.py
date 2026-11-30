"""Controlled live test of the THROW AGAIN press.

The probe drives the game itself: it presses TAP TO THROW, times one throw on
the gauge, then waits for the THROW AGAIN label and presses it with several
input paths, checking after each press whether the label disappeared.

    sendinput   absolute move + relative approach + SendInput (production path)
    mouse_event SetCursorPos + legacy mouse_event down/up
    greenstrip  SendInput, but on the green body below the label
    hold350     SendInput with a 350 ms press
    double      two SendInput presses 90 ms apart
"""
import ctypes
import json
import os
import sys
import time

import cv2

import cv_module as C

C.enable_dpi_awareness()
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "_diagnostics")
user32 = ctypes.windll.user32
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MODES = sys.argv[1].split(",") if len(sys.argv) > 1 else \
    ["sendinput", "mouse_event", "greenstrip", "hold350", "double"]


def focus(hwnd):
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)
        fg = user32.GetForegroundWindow()
        if fg != hwnd:
            tid_fg = user32.GetWindowThreadProcessId(fg, None)
            tid_me = ctypes.windll.kernel32.GetCurrentThreadId()
            user32.AttachThreadInput(tid_me, tid_fg, True)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.AttachThreadInput(tid_me, tid_fg, False)
        time.sleep(0.2)
    except Exception:
        pass
    return int(user32.GetForegroundWindow()) == int(hwnd)


def main():
    win = C.find_roblox_window([p for p, _ in C.find_roblox_processes()])
    if not win:
        print("NO ROBLOX WINDOW")
        return 2
    hwnd = win["handle"]
    print("hwnd", hwnd, "pid", C.window_pid(hwnd), "focus", focus(hwnd))
    cap = C.ScreenCapture()
    clicker = C.Clicker()
    tap_d = C.TapDetector()
    res_d = C.ResultsDetector()
    analyser = C.Analyser()
    analyser.reset()

    def grab():
        frame, rect, err = cap.grab_target(hwnd, allow_screen_fallback=False)
        if frame is None:
            return None, None, None
        img = C.normalise(frame)
        return frame, rect, img

    def to_screen(rect, img, cx, cy):
        left, top, sw, sh = rect
        ch, cw = img.shape[:2]
        return left + cx / float(cw) * sw, top + cy / float(ch) * sh

    # ---- 1. get a gauge: press TAP TO THROW if the throw screen is up -----
    t0 = time.time()
    threw = False
    while time.time() - t0 < 40:
        frame, rect, img = grab()
        if img is None:
            time.sleep(0.2)
            continue
        g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        hit = tap_d.detect(g)
        if hit["ok"]:
            bx, by, bw, bh = hit["box"]
            sx, sy = to_screen(rect, img, bx + bw / 2.0, by + bh / 2.0)
            print("TAP TO THROW (%.3f) -> press" % hit["score"])
            focus(hwnd)
            clicker.click_screen(sx, sy, hwnd=hwnd, hold_s=0.05)
            time.sleep(1.2)
            break
        # already on a gauge?
        r = analyser.analyse(frame, time.time())
        if r["gauge"].get("detected"):
            break
        time.sleep(0.25)

    # ---- 2. time one throw: click when the bar is in the green -------------
    t1 = time.time()
    while time.time() - t1 < 30:
        frame, rect, img = grab()
        if img is None:
            time.sleep(0.1)
            continue
        r = analyser.analyse(frame, time.time())
        gauge = r["gauge"]
        force = os.environ.get("GAUGE_CLICK") == "1"
        if gauge.get("detected") and (force or gauge.get("opportunity") or
                                      (gauge.get("in_green") and gauge.get("direction") == 1)):
            box = gauge.get("box")
            sx, sy = to_screen(rect, img, box[0] + box[2] / 2.0, box[1] + box[3] / 2.0)
            print("THROW click at gauge (green_zone=%s dir=%s)" % (
                gauge.get("green_zone"), gauge.get("direction")))
            focus(hwnd)
            clicker.click_screen(sx, sy, hwnd=hwnd)
            threw = True
            break
        time.sleep(0.05)
    if not threw:
        print("could not get a timed throw (no gauge opportunity)")

    # ---- 3. wait for THROW AGAIN ------------------------------------------
    t2 = time.time()
    det = None
    while time.time() - t2 < 40:
        frame, rect, img = grab()
        if img is None:
            time.sleep(0.2)
            continue
        det = res_d.detect(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), img)
        if det["detected"]:
            break
        time.sleep(0.2)
    if not (det and det["detected"]):
        print("THROW AGAIN never appeared:", (det or {}).get("reason"))
        return 3
    print("THROW AGAIN detected: score %.3f button=%s" % (det["confidence"], det["button"]))
    time.sleep(1.0)

    frame, rect, img = grab()
    det = res_d.detect(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), img)
    if not det["detected"]:
        print("label lost before pressing:", det.get("reason"))
        return 4
    bx, by, bw, bh = det["button"]
    print("press frame: raw=%s normalised=%s" % (frame.shape, img.shape))
    report = {"button": det["button"], "score": det["confidence"], "attempts": []}

    for mode in MODES:
        pts = [(bx + bw / 2.0, by + bh / 2.0)]
        if mode == "greenstrip":
            pts = [(bx + bw / 2.0, by + bh * 0.86)]
        cx, cy = pts[0]
        sx, sy = to_screen(rect, img, cx, cy)
        focus(hwnd)
        rec = {"mode": mode, "screen": [round(sx, 1), round(sy, 1)],
               "client": C.screen_to_client(hwnd, sx, sy)}
        if mode == "mouse_event":
            user32.SetCursorPos(int(sx), int(sy))
            time.sleep(0.2)
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            time.sleep(0.12)
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            rec["ok"] = True
        elif mode == "hold350":
            ok, err = clicker.click_screen(sx, sy, hwnd=hwnd, hold_s=0.35)
            rec.update(ok=ok, error=err)
        elif mode == "double":
            for _ in range(2):
                ok, err = clicker.click_screen(sx, sy, hwnd=hwnd, hold_s=0.10)
                time.sleep(0.09)
            rec.update(ok=ok, error=err)
        else:
            ok, err = clicker.click_screen(sx, sy, hwnd=hwnd, hold_s=0.12)
            rec.update(ok=ok, error=err, send=dict((clicker.last_record or {}).get("send") or {}),
                       cursor_error=(clicker.last_record or {}).get("cursor_error"),
                       foreground_ok=(clicker.last_record or {}).get("foreground_ok"))

        accepted = False
        samples = []
        for i in range(20):                     # ~2 s
            time.sleep(0.1)
            f2, r2, i2 = grab()
            if i2 is None:
                continue
            d2 = res_d.detect(cv2.cvtColor(i2, cv2.COLOR_BGR2GRAY), i2)
            samples.append(round(d2["confidence"], 2))
            if not d2["detected"]:
                accepted = True
                break
        rec["accepted"] = accepted
        rec["scores"] = samples[:8]
        report["attempts"].append(rec)
        print("  %-11s accepted=%-5s scores=%s" % (mode, accepted, rec["scores"][:6]))
        if accepted:
            cv2.imwrite(os.path.join(OUT, "input_after_%s.png" % mode), i2)
            break
        time.sleep(0.5)

    with open(os.path.join(OUT, "live_input_test.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    ok_modes = [a["mode"] for a in report["attempts"] if a["accepted"]]
    print("\nACCEPTED BY ROBLOX:", bool(ok_modes), "via", ok_modes)
    return 0 if ok_modes else 5


if __name__ == "__main__":
    sys.exit(main())
