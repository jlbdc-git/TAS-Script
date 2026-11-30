"""Live test: click the detected THROW AGAIN button and see if Roblox accepts it.

Waits for the label to be read on the real client, presses the centre of the
button that holds it, and then watches whether the words disappear (the modal
closing).  Several input paths can be tried on the same screen, one after
another, so a refused event can be separated from a detection mistake:

    sendinput   the production path: absolute move, relative steps, SendInput
    sendinput2  the same, two presses 80 ms apart
    hold350     the same, but with a 350 ms press
    mouse_event SetCursorPos + legacy mouse_event down/up
    jiggle      in-place small movement, then SendInput press

Usage:  python _live_text_click.py [modes,comma,separated]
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
WAIT_S = float(os.environ.get("WAIT_S", "90"))
MODES = (sys.argv[1].split(",") if len(sys.argv) > 1
         else ["sendinput", "sendinput2", "hold350", "mouse_event", "jiggle"])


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
        time.sleep(0.25)
    except Exception as exc:
        print("focus:", exc)
    return int(user32.GetForegroundWindow()) == int(hwnd)


def read(cap, hwnd, detector):
    frame, rect, err = cap.grab_target(hwnd, allow_screen_fallback=False)
    if frame is None:
        return None, None, None, err
    img = C.normalise(frame)
    res = detector.detect(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), img)
    return img, rect, res, None


def press(mode, sx, sy, hwnd, clicker):
    """Send one press with the requested path; returns a record dict."""
    rec = {"mode": mode, "screen": [round(sx, 1), round(sy, 1)]}
    if mode in ("sendinput", "sendinput2"):
        ok, err = clicker.click_screen(sx, sy, hwnd=hwnd, hold_s=0.12)
        rec.update(ok=ok, error=err, send=dict((clicker.last_record or {}).get("send") or {}))
        if mode == "sendinput2":
            time.sleep(0.08)
            ok2, err2 = clicker.click_screen(sx, sy, hwnd=hwnd, hold_s=0.12)
            rec.update(ok2=ok2, error2=err2,
                       send2=dict((clicker.last_record or {}).get("send") or {}))
    elif mode == "hold350":
        ok, err = clicker.click_screen(sx, sy, hwnd=hwnd, hold_s=0.35)
        rec.update(ok=ok, error=err)
    elif mode == "mouse_event":
        user32.SetCursorPos(int(sx), int(sy))
        time.sleep(0.20)
        rec["cursor"] = [int(v) for v in C.win32gui.GetCursorPos()] if C.win32gui else None
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        time.sleep(0.12)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        rec["ok"] = True
    elif mode == "jiggle":
        user32.SetCursorPos(int(sx), int(sy))
        time.sleep(0.05)
        user32.SetCursorPos(int(sx) + 3, int(sy) + 2)
        time.sleep(0.05)
        user32.SetCursorPos(int(sx), int(sy))
        time.sleep(0.12)
        ok, err = clicker.click_screen(sx, sy, hwnd=hwnd, hold_s=0.12)
        rec.update(ok=ok, error=err)
    else:
        rec["ok"] = False
    rec["foreground"] = int(user32.GetForegroundWindow())
    rec["foreground_ok"] = rec["foreground"] == int(hwnd)
    return rec


def main():
    procs = C.find_roblox_processes()
    win = C.find_roblox_window([p for p, _ in procs])
    if not win:
        print("NO ROBLOX WINDOW")
        return 2
    hwnd = win["handle"]
    print("hwnd", hwnd, "pid", C.window_pid(hwnd), "client", C.client_rect_screen(hwnd))
    print("focus:", focus(hwnd))

    cap = C.ScreenCapture()
    detector = C.ResultsDetector()
    clicker = C.Clicker()

    # ---- wait for the label to be readable -------------------------------
    t0 = time.time()
    img = rect = res = None
    while time.time() - t0 < WAIT_S:
        img, rect, res, err = read(cap, hwnd, detector)
        if res and res.get("detected"):
            break
        if not res:
            time.sleep(0.2)
            continue
        if int(time.time() - t0) % 5 == 0:
            print("waiting: %s (%.3f)" % (res.get("reason"), res.get("confidence")))
        time.sleep(0.25)
    if not (res and res.get("detected")):
        print("no THROW AGAIN label found in %.0fs: %s" % (
            WAIT_S, (res or {}).get("reason")))
        cv2.imwrite(os.path.join(OUT, "live_click_noscreen.png"), img)
        return 3

    print("detected on live client: score %.3f text=%s button=%s centre=%s" % (
        res["confidence"], res["text"]["box"], res["button"], res["click_point"]))
    print("checks:", res.get("checks"))
    cv2.imwrite(os.path.join(OUT, "live_click_before.png"), img)

    report = {"detected": True, "score": res["confidence"], "button_box": res["button"],
              "text_box": res["text"]["box"], "attempts": []}

    # let the modal finish animating, then re-read on the click frame
    time.sleep(1.2)
    img, rect, res2, err = read(cap, hwnd, detector)
    if not (res2 and res2.get("detected")):
        print("label gone before the click:", (res2 or {}).get("reason"))
        report["note"] = "label lost before clicking"
        return 4
    bx, by, bw, bh = res2["click_box"]
    cx, cy = bx + bw / 2.0, by + bh / 2.0
    left, top, sw, sh = rect
    ch, cw = img.shape[:2]
    sx = left + cx / float(cw) * sw
    sy = top + cy / float(ch) * sh
    print("click frame: score %.3f button=%s -> client fraction (%.3f, %.3f) screen (%.1f, %.1f)"
          % (res2["confidence"], res2["click_box"], cx / cw, cy / ch, sx, sy))
    print("client point", C.screen_to_client(hwnd, sx, sy))
    report["click_point"] = [round(sx, 1), round(sy, 1)]

    for mode in MODES:
        if not focus(hwnd):
            print("cannot focus; aborting")
            break
        rec = press(mode, sx, sy, hwnd, clicker)
        accepted = None
        samples = []
        for i in range(24):                      # ~2.4 s
            time.sleep(0.1)
            _img, _rect, r3, _e = read(cap, hwnd, detector)
            if r3 is None:
                continue
            samples.append(r3.get("detected"))
            if not r3.get("detected"):
                accepted = True
                break
        if accepted is None:
            accepted = not any(samples[-4:]) if samples else None
        rec["accepted"] = bool(accepted)
        rec["samples"] = samples[:6]
        report["attempts"].append(rec)
        print("  %-10s -> accepted=%s  send=%s" % (
            mode, rec["accepted"], rec.get("send") or "-"))
        if rec["accepted"]:
            _img, _rect, r4, _e = read(cap, hwnd, detector)
            cv2.imwrite(os.path.join(OUT, "live_click_after.png"), _img)
            print("  results modal closed; next screen detection: results=%s" % (
                (r4 or {}).get("detected")))
            break

    with open(os.path.join(OUT, "live_text_click.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    print("\nACCEPTED BY ROBLOX:",
          any(a.get("accepted") for a in report["attempts"]),
          "via", [a["mode"] for a in report["attempts"] if a.get("accepted")])
    return 0 if any(a.get("accepted") for a in report["attempts"]) else 5


if __name__ == "__main__":
    sys.exit(main())
