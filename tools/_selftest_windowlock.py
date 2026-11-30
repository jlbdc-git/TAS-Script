#!/usr/bin/env python3
"""Window Lock verification harness (no Roblox required, no clicking).

Creates a real Windows test window, locks onto it, and checks the behaviours
the lock exists for:

  1. window detected + captured while foreground
  2. window covered by another application -> PrintWindow still returns the
     target's own pixels, while a desktop grab of the same rectangle returns
     the covering window (proof the cover really was on top)
  3. window minimized -> reported as minimized, not as a capture failure
  4. window resized -> rect follows, capture size follows
  5. another application is foreground -> Clicker refuses to send input
  6. window destroyed/recreated -> lock reports lost and does NOT adopt the
     new window without explicit confirmation
  7. automation pauses while Roblox is not foreground, and STOP cancels all
     pending clicks

Run:  python -u _selftest_windowlock.py
Exit code 0 only when every check passes.
"""

import os
import sys
import time
import tkinter as tk

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv_module as cv  # noqa: E402

TITLE = "Window Lock Selftest Target"
COVER = "Window Lock Selftest Cover"
CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": detail})
    print("%s  %s%s" % ("PASS" if ok else "FAIL", name,
                        ("  (%s)" % detail) if detail else ""))


def find_window(title):
    try:
        hwnd = cv.win32gui.FindWindow(None, title)
        return int(hwnd) if hwnd else None
    except Exception:
        return None


def window_dict(hwnd):
    left, top, right, bottom = cv.win32gui.GetWindowRect(hwnd)
    _, pid = cv.win32process.GetWindowThreadProcessId(hwnd)
    return {
        "handle": int(hwnd),
        "pid": int(pid),
        "title": cv.win32gui.GetWindowText(hwnd),
        "cls": cv.win32gui.GetClassName(hwnd),
        "rect": [left, top, right - left, bottom - top],
        "minimized": bool(cv.win32gui.IsIconic(hwnd)),
    }


def patch_colour(frame, fy, fx):
    h, w = frame.shape[:2]
    y, x = int(h * fy), int(w * fx)
    patch = frame[max(0, y - 6):y + 6, max(0, x - 6):x + 6].reshape(-1, 3)
    return patch.mean(axis=0)


def is_red(bgr):
    return bgr[2] > 140 and bgr[1] < 90 and bgr[0] < 90


def is_green(bgr):
    return bgr[1] > 140 and bgr[2] < 90 and bgr[0] < 90


class RecordingClicker:
    """Stand-in for Clicker that records instead of sending input."""

    def __init__(self):
        self.calls = []
        self.enabled = True
        self.dry_run = False

    def click_screen(self, sx, sy, hwnd=None, hold_s=0.0, require_foreground=True,
                     fast=False):
        self.calls.append((sx, sy, hwnd))
        return True, None


class Clock:
    def __init__(self, start=1000.0):
        self.t = start

    def __call__(self):
        return self.t

    def tick(self, dt=0.05):
        self.t += dt
        return self.t


def gauge_frame():
    frame = np.zeros((720, 1280, 3), np.uint8)
    gauge = {"detected": True, "score": 0.9, "box": [500, 120, 300, 400],
             "green_zone": True, "green_band": [0.02, 0.21], "stable": True,
             "bar_detected": True, "bar_t": 0.05, "direction": 1,
             "speed": 1.5, "opportunity": True, "in_green": False,
             "eta_ms": 60}
    game = {"detected": True, "tap_box": None}
    no_results = {"detected": False, "confidence": 0.0, "click_box": None,
                  "text": {}, "button": None}
    return frame, game, gauge, no_results


def test_automation_focus_and_stop():
    frame, game, gauge, no_results = gauge_frame()
    rec = RecordingClicker()
    clock = Clock()
    auto = cv.Automation(rec, clock=clock)

    auto.start()
    auto.update(True, game, gauge, no_results, frame, 4242, [0, 0, 1280, 720],
                foreground_ok=False)
    check("automation pauses when Roblox is not foreground",
          auto.state == cv.AutoState.WAITING_FOR_FOCUS and not rec.calls,
          "state=%s clicks=%d" % (auto.state.value, len(rec.calls)))

    auto.update(True, game, gauge, no_results, frame, 4242, [0, 0, 1280, 720],
                foreground_ok=True)
    check("automation re-arms from the gauge when focus returns",
          auto.state == cv.AutoState.WAITING_FOR_GAUGE and not rec.calls,
          "state=%s" % auto.state.value)

    # gauge appears, then is tracked, then a throw click is sent once
    auto.update(True, game, gauge, no_results, frame, 4242, [0, 0, 1280, 720])
    clock.tick(0.25)
    auto.update(True, game, gauge, no_results, frame, 4242, [0, 0, 1280, 720])
    clock.tick()
    auto.update(True, game, gauge, no_results, frame, 4242, [0, 0, 1280, 720])
    clock.tick()
    auto.update(True, game, gauge, no_results, frame, 4242, [0, 0, 1280, 720])
    check("one throw click is sent while foreground",
          len(rec.calls) == 1 and rec.calls[0][2] == 4242,
          "clicks=%d hwnd=%s" % (len(rec.calls), rec.calls[0][2] if rec.calls else None))

    auto.stop()
    clock.tick(5.0)
    auto.update(True, game, gauge, no_results, frame, 4242, [0, 0, 1280, 720])
    check("STOP cancels pending automation immediately",
          auto.state == cv.AutoState.STOPPED and len(rec.calls) == 1,
          "state=%s clicks=%d" % (auto.state.value, len(rec.calls)))


def main():
    cv.enable_dpi_awareness()
    if cv.win32gui is None:
        print("FAIL  pywin32 is not installed")
        return 1

    root = tk.Tk()
    root.title(TITLE)
    root.geometry("640x480+160+160")
    canvas = tk.Canvas(root, bg="black", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    canvas.create_rectangle(40, 40, 600, 200, fill="#ff0000", outline="")
    canvas.create_rectangle(40, 220, 600, 440, fill="#00ff00", outline="")
    for _ in range(6):
        root.update()
        time.sleep(0.06)

    hwnd = find_window(TITLE)
    check("test window is detected", hwnd is not None, "hwnd=%s" % hwnd)
    if hwnd is None:
        root.destroy()
        return 1
    win = window_dict(hwnd)

    lock = cv.WindowLock()
    lock.lock(win)
    probe = lock.probe()
    check("lock reports LOCKED for the selected window",
          lock.active and probe["ok"], "state=%s" % probe["state"])

    cap = cv.ScreenCapture()
    frame, err = cap.grab_window(hwnd, probe["rect"], allow_screen_fallback=False)
    ok_capture = frame is not None and cap.last_method == "printwindow"
    check("foreground capture uses PrintWindow", ok_capture,
          "method=%s err=%s ret=%s" % (cap.last_method, err, cap.last_printwindow_ret))
    baseline = frame.copy()
    red_ok = is_red(patch_colour(baseline, 0.30, 0.50))
    green_ok = is_green(patch_colour(baseline, 0.75, 0.50))
    check("captured pixels belong to the locked window",
          red_ok and green_ok,
          "red=%.0f,%.0f,%.0f green=%.0f,%.0f,%.0f" % (
              *patch_colour(baseline, 0.30, 0.50), *patch_colour(baseline, 0.75, 0.50)))

    # --- 2. covered by another window ---------------------------------
    left, top, w, h = probe["rect"]
    cover = tk.Toplevel(root)
    cover.title(COVER)
    cover.overrideredirect(True)
    cover.geometry("%dx%d+%d+%d" % (w, h, left, top))
    cover.configure(bg="#0000ff")
    cover.attributes("-topmost", True)
    cover.lift()
    cover.focus_force()
    for _ in range(6):
        root.update()
        time.sleep(0.06)

    frame_cov, err_cov = cap.grab_window(hwnd, probe["rect"], allow_screen_fallback=False)
    cover_red = is_red(patch_colour(frame_cov, 0.30, 0.50)) if frame_cov is not None else False
    cover_green = is_green(patch_colour(frame_cov, 0.75, 0.50)) if frame_cov is not None else False
    check("locked window is still captured while covered",
          frame_cov is not None and cover_red and cover_green,
          "method=%s err=%s" % (cap.last_method, err_cov))

    desktop, _desk_err = cap._screen_region(probe["rect"])
    desk_blue = False
    if desktop is not None and desktop.size:
        bgr = patch_colour(desktop, 0.50, 0.50)
        desk_blue = bgr[0] > 140 and bgr[1] < 90 and bgr[2] < 90
    check("desktop grab of the same rectangle shows the covering window",
          desk_blue, "center=%s" % (None if desktop is None else
                                    np.round(patch_colour(desktop, 0.50, 0.50)).tolist()))
    check("locked capture is not the desktop capture",
          frame_cov is not None and desktop is not None and
          float(np.abs(frame_cov.astype(int) - desktop.astype(int)).mean()) > 20,
          "mean abs diff")

    # --- 5. input safety while another app is foreground --------------
    fg = cv.Clicker.foreground_hwnd()
    real = cv.Clicker()
    ok_click, err_click = real.click_screen(10, 10, hwnd=hwnd, hold_s=0.01)
    check("click refused while another window is foreground",
          ok_click is False and "not foreground" in (err_click or "") and fg != hwnd,
          "fg=%s err=%s" % (fg, err_click))

    test_automation_focus_and_stop()

    # --- 3. minimized -------------------------------------------------
    cover.destroy()
    root.update()
    root.iconify()
    for _ in range(6):
        root.update()
        time.sleep(0.06)
    probe_min = lock.probe()
    check("minimized window is reported as minimized",
          probe_min["state"] == "minimized" and not probe_min["ok"],
          "state=%s" % probe_min["state"])

    # --- 4. resized ---------------------------------------------------
    root.deiconify()
    root.geometry("520x420+140+140")
    for _ in range(8):
        root.update()
        time.sleep(0.06)
    probe_resized = lock.probe()
    frame_resized, err_resized = cap.grab_window(
        hwnd, probe_resized["rect"], allow_screen_fallback=False)
    resized_ok = (
        probe_resized["ok"]
        and probe_resized["rect"][2:4] != [w, h]
        and frame_resized is not None
        and frame_resized.shape[1] == probe_resized["rect"][2]
        and frame_resized.shape[0] == probe_resized["rect"][3]
    )
    check("resized window follows the new rectangle",
          resized_ok,
          "rect=%s frame=%s" % (probe_resized["rect"],
                               None if frame_resized is None else frame_resized.shape[:2]))

    # --- 6. recreation ------------------------------------------------
    old = lock.hwnd
    root.destroy()
    time.sleep(0.4)
    probe_dead = lock.probe()
    check("destroyed window puts the lock in LOST",
          probe_dead["state"] == "lost" and not lock.active,
          "state=%s reason=%s" % (probe_dead["state"], lock.lost_reason))

    root2 = tk.Tk()
    root2.title(TITLE)
    root2.geometry("640x480+200+200")
    tk.Canvas(root2, bg="#ff00ff", highlightthickness=0).pack(fill="both", expand=True)
    for _ in range(6):
        root2.update()
        time.sleep(0.06)
    new_hwnd = find_window(TITLE)
    check("a recreated Roblox window is found",
          new_hwnd is not None and new_hwnd != old, "old=%s new=%s" % (old, new_hwnd))

    probe_after = lock.probe()
    check("lock does not adopt the recreated window on its own",
          probe_after["state"] == "lost" and not lock.active and lock.hwnd == old,
          "state=%s hwnd=%s" % (probe_after["state"], lock.hwnd))

    lock.lock(window_dict(new_hwnd))
    check("explicit relock adopts the current window",
          lock.active and lock.probe()["ok"] and lock.hwnd == new_hwnd,
          "hwnd=%s" % lock.hwnd)

    lock.unlock()
    check("unlock releases the window",
          not lock.active and not lock.lost and lock.probe()["state"] == "unlocked")

    root2.destroy()

    failed = [c for c in CHECKS if not c["ok"]]
    print("\n%d/%d checks passed" % (len(CHECKS) - len(failed), len(CHECKS)))
    if failed:
        print("FAILED: " + ", ".join(c["name"] for c in failed))
        return 1
    print("WINDOW LOCK: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
