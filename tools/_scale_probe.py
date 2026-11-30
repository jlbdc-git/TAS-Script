"""Measure how Roblox's UI scales with the client area.

Read-only apart from resizing the Roblox window.  For each size it captures
the client area the engine would capture, normalises it exactly like the
engine, and reports:

  * the production game-recognition score (recognise_game)
  * the best template scale for a few markers over a wide sweep

Usage: python _scale_probe.py [--keep]
"""
import ctypes
import os
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv_module as E  # noqa: E402
import win32gui  # noqa: E402
import win32process  # noqa: E402

E.enable_dpi_awareness()
OUT = os.path.join(E.SCRIPT_DIR, "_diagnostics", "scale")
os.makedirs(OUT, exist_ok=True)

USER32 = ctypes.windll.user32
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010


def roblox_hwnd():
    pids = {p for p, _ in E.find_roblox_processes()}
    found = []

    def cb(hwnd, _):
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid in pids and win32gui.IsWindowVisible(hwnd):
                cls = win32gui.GetClassName(hwnd)
                l, t, r, b = win32gui.GetWindowRect(hwnd)
                found.append(((r - l) * (b - t), hwnd, cls, (l, t, r, b)))
        except Exception:
            pass
        return True

    win32gui.EnumWindows(cb, None)
    found.sort(reverse=True)
    return found[0] if found else None


def client_size(hwnd):
    _l, _t, r, b = win32gui.GetWindowRect(hwnd)
    cl, ct = win32gui.ClientToScreen(hwnd, (0, 0))
    cw, ch = win32gui.GetClientRect(hwnd)[2:]
    return (r - _l - cw, b - _t - ch), (cw, ch)


def resize_client(hwnd, cw, ch):
    """Resize so the *client* area is cw x ch, without activating."""
    extra, _ = client_size(hwnd)
    l, t, _, _ = win32gui.GetWindowRect(hwnd)
    USER32.SetWindowPos(hwnd, 0, int(l), int(t), int(cw + extra[0]),
                        int(ch + extra[1]), SWP_NOZORDER | SWP_NOACTIVATE)


def capture(hwnd):
    cap = E.ScreenCapture()
    frame, rect, err = cap.grab_target(hwnd)
    return frame, rect, err, cap.last_method


def best_scale(norm_gray, tmpl_gray, scales):
    """Best (score, scale) of a template over a wide scale sweep."""
    best = (-1.0, None)
    for s in scales:
        tw = max(8, int(round(tmpl_gray.shape[1] * s)))
        th = max(8, int(round(tmpl_gray.shape[0] * s)))
        if th >= norm_gray.shape[0] or tw >= norm_gray.shape[1]:
            continue
        tpl = cv2.resize(tmpl_gray, (tw, th),
                         interpolation=cv2.INTER_AREA if s <= 1.0 else cv2.INTER_LINEAR)
        res = cv2.matchTemplate(norm_gray, tpl, cv2.TM_CCOEFF_NORMED)
        _, score, _, _ = cv2.minMaxLoc(res)
        if score > best[0]:
            best = (float(score), s)
    return best


def probe(label, hwnd, markers):
    frame, rect, err, method = capture(hwnd)
    if frame is None:
        print("%-14s capture failed: %s" % (label, err))
        return
    norm = E.normalise(frame)
    gray = E.to_gray(norm)
    rec = E.recognise_game(gray, markers)
    print("%-14s client=%dx%d cap=%s norm=%dx%d method=%s"
          % (label, rect[2], rect[3], "%dx%d" % (frame.shape[1], frame.shape[0]),
             norm.shape[1], norm.shape[0], method))
    print("   production: game=%s primary=%.3f secondary=%.3f best=%s(%.3f)"
          % (rec["detected"], rec["primary_best"], rec["secondary_best"],
             rec["marker"], rec["score"]))
    for name in ("ui_hotbar", "ui_index", "ui_plants", "gauge_top"):
        path = os.path.join(E.TEMPLATE_DIR, name + ".png")
        bgr = cv2.imread(path, cv2.IMREAD_COLOR)
        if bgr is None:
            continue
        tg = E.to_gray(bgr)
        score, scale = best_scale(gray, tg, [round(0.50 + 0.05 * i, 2) for i in range(0, 41)])
        print("   %-11s best scale %.2f  score %.3f  (template %dx%d)"
              % (name, scale or -1, score, bgr.shape[1], bgr.shape[0]))
    cv2.imwrite(os.path.join(OUT, label + "_client.png"), frame)
    cv2.imwrite(os.path.join(OUT, label + "_norm.png"), norm)


def main():
    hit = roblox_hwnd()
    if hit is None:
        print("no Roblox window")
        return
    _, hwnd, cls, rect = hit
    print("hwnd=%s class=%s rect=%s" % (hwnd, cls, rect))
    was_max = bool(USER32.IsZoomed(hwnd))
    markers = E.load_markers(verbose=True)

    sizes = [(0, 0, "current"), (1400, 900, "1400x900"), (1200, 800, "1200x800"),
             (1000, 700, "1000x700"), (960, 540, "960x540"), (800, 600, "800x600")]
    try:
        for cw, ch, label in sizes:
            if label == "current":
                probe(label, hwnd, markers)
                continue
            resize_client(hwnd, cw, ch)
            time.sleep(1.1)
            probe(label, hwnd, markers)
    finally:
        if was_max:
            USER32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
        else:
            resize_client(hwnd, 1280, 800)
        print("window restored")


if __name__ == "__main__":
    main()
