#!/usr/bin/env python3
"""Throw a Seed Assistant - detection engine.

Four independent detection stages, each reported separately:

  1. Roblox Player process  - is RobloxPlayerBeta.exe running?        (psutil)
  2. Roblox Player window   - is there a visible, capturable window?  (win32gui)
  3. Throw a Seed game      - is the game on screen?    (HUD reference matching)
  4. Power gauge            - is the gauge visible now? (template + colour + motion)

Nothing is tied to one screen resolution: every search region is a fraction of
the captured frame, and every reference image is compared against a frame that
has been normalised to a canonical 720-pixel height.

Protocol
--------
stdout: one JSON object per line (status, ~8 Hz)
stdin : one JSON object per line (command)

    {"action": "set_sensitivity", "value": 0.5}
    {"action": "start_monitoring"}
    {"action": "stop"}
    {"action": "quit"}

Offline modes (used by the test script, no screen capture):

    python cv_module.py --image shot.png
    python cv_module.py --dir  folder
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import sys
import threading
import time
from collections import deque
from enum import Enum

import cv2
import numpy as np

try:
    import mss
except ImportError:  # pragma: no cover
    mss = None

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

try:
    import win32gui
    import win32process
    import win32ui
    import win32con
    import win32api
except ImportError:  # pragma: no cover
    win32gui = None
    win32process = None
    win32ui = None
    win32con = None
    win32api = None


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

CANON_H = 720.0

# Roblox stops shrinking its CoreGui below roughly this client height: at small
# window sizes the UI keeps the pixel size it has on a ~1080p client instead of
# scaling with the viewport.  Because frames are normalised to CANON_H, the UI
# then appears *larger* than the reference images.  Measured on a live client:
#   height 1000 -> 1.00   900 -> 1.10   800 -> 1.25   700 -> 1.45   599 -> 1.65
# Every template match multiplies its scale sweep by this factor, and the ROIs
# that were tuned on a 1080p client are opened up by the same amount.
UI_REFERENCE_HEIGHT = 1008.0
UI_SCALE_MAX = 2.2


def _runtime_dir():
    """Folder holding the engine's own files, frozen (exe) or from source."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _find_templates():
    """Templates may travel inside the exe bundle or beside it."""
    roots = [getattr(sys, "_MEIPASS", "") or "", SCRIPT_DIR]
    for root in roots:
        path = os.path.join(root, "assets", "templates")
        if root and os.path.isdir(path):
            return path
    return os.path.join(SCRIPT_DIR, "assets", "templates")


SCRIPT_DIR = _runtime_dir()
TEMPLATE_DIR = _find_templates()

# Only the actual player client counts.  RobloxPlayerLauncher.exe (the updater)
# and RobloxCrashHandler.exe never mean "the game is running".
ROBLOX_PLAYER_PROCESSES = {"robloxplayerbeta.exe", "windows10universal.exe"}
ROBLOX_WINDOW_CLASSES = {"windowclient"}

GAUGE_MATCH_THRESHOLD = 0.60

# Tiered game evidence.
#   primary   : GUI that only Throw a Seed draws (hotbar, Index/Shop, Plants,
#               "TAP TO THROW", area banners).  Enough on its own.
#   secondary : small top-left HUD pills.  Ambiguous on their own, so they can
#               only confirm a weak primary hit.
GAME_PRIMARY_STRONG = 0.62
GAME_PRIMARY_WEAK = 0.45
GAME_SECONDARY_STRONG = 0.75

# kind : which detector this reference feeds
# tier : primary / secondary evidence for the game detector
# roi  : (x0, y0, x1, y1) as fractions of the frame
# scales: template scale sweep (UI size varies with window size / UI scale)
MARKERS = {
    # --- Throw a Seed specific GUI ------------------------------------
    "ui_hotbar":       {"kind": "game", "tier": "primary",   "roi": (0.06, 0.70, 0.94, 1.00),
                        "scales": (0.86, 0.92, 0.98, 1.04)},
    "ui_index":        {"kind": "game", "tier": "primary",   "roi": (0.00, 0.24, 0.18, 0.86),
                        "scales": (0.88, 0.95, 1.02, 1.09)},
    "ui_plants":       {"kind": "game", "tier": "primary",   "roi": (0.78, 0.24, 1.00, 0.86),
                        "scales": (0.88, 0.95, 1.02, 1.09)},
    "ui_tapthrow":     {"kind": "game", "tier": "primary",   "roi": (0.24, 0.52, 0.76, 0.95),
                        "scales": (0.90, 0.96, 1.0, 1.06, 1.12)},
    "ui_luckbanner_a": {"kind": "game", "tier": "primary",   "roi": (0.18, 0.06, 0.82, 0.54),
                        "scales": (0.90, 0.96, 1.0, 1.06)},
    "ui_luckbanner_b": {"kind": "game", "tier": "primary",   "roi": (0.18, 0.06, 0.82, 0.54),
                        "scales": (0.90, 0.96, 1.0, 1.06)},
    # the "Free Luck" boost pill stays in the corner in every area, including
    # the sparse ones where no hotbar or shop buttons are drawn
    "ui_freeluck_pill": {"kind": "game", "tier": "secondary", "roi": (0.00, 0.00, 0.60, 0.13),
                        "scales": (0.88, 0.94, 1.0, 1.06, 1.12, 1.18)},
    # --- top-left HUD pills (small, ambiguous) -------------------------
    "ui_freeluck":     {"kind": "game", "tier": "secondary", "roi": (0.00, 0.00, 0.60, 0.11),
                        "scales": (0.92, 0.98, 1.04, 1.10)},
    "ui_freeluck_alt": {"kind": "game", "tier": "secondary", "roi": (0.00, 0.00, 0.60, 0.11),
                        "scales": (0.92, 0.98, 1.04, 1.10)},
    "ui_rewards":      {"kind": "game", "tier": "secondary", "roi": (0.00, 0.00, 0.60, 0.11),
                        "scales": (0.92, 0.98, 1.04, 1.10)},
    # --- the power gauge ----------------------------------------------
    "gauge_top":       {"kind": "gauge", "tier": None, "roi": (0.24, 0.03, 0.76, 0.98),
                        "scales": (0.88, 0.94, 1.0, 1.06, 1.12)},
    "gauge_bot":       {"kind": "gauge", "tier": None, "roi": (0.24, 0.03, 0.76, 0.98),
                        "scales": (0.88, 0.94, 1.0, 1.06, 1.12)},
    # Bar-free slices of the gauge, used to find it cheaply on a down-scaled
    # frame before the full template is verified.  The bar sits at the top or
    # the bottom, so one of the two anchors is always clear of it.
    "gauge_head_top":  {"kind": "gauge_head", "anchor": "top", "body": "gauge_bot",
                        "tier": None, "roi": (0.24, 0.03, 0.76, 0.98),
                        "scales": (0.80, 0.88, 0.96, 1.04, 1.12)},
    "gauge_head_bot":  {"kind": "gauge_head", "anchor": "bottom", "body": "gauge_top",
                        "tier": None, "roi": (0.24, 0.03, 0.76, 0.98),
                        "scales": (0.80, 0.88, 0.96, 1.04, 1.12)},
}

GAUGE_BODY_RATIO = 303.0 / 84.0     # full gauge height / gauge width
GAUGE_HEAD_THRESHOLD = 0.50         # cheap hint; the full template decides
QUICK_SCALES = (0.96, 1.0, 1.04)

# Post-throw results screen.  The only positive evidence accepted there is the
# printed label "THROW AGAIN" inside its green button.  A dedicated grayscale
# template of that label is matched at several scales; the green button around
# it is then measured and validated before anything is clicked.  There is no
# blue GO BACK template and no green/blue pairing requirement -- GO BACK is
# simply never a target, because only a box built around that exact text is.
RESULT_TEXT_TEMPLATE = "results_throw_again_text"
RESULT_TEXT_ROI = (0.17, 0.845, 0.53, 0.99)   # the strip that holds the button
RESULT_TEXT_SCALES = (0.84, 0.88, 0.92, 0.96, 1.0, 1.04, 1.08, 1.12)
RESULT_TEXT_THRESHOLD = 0.78   # real label >= 0.86, ordinary game text <= 0.62
RESULT_GREEN_MIN = 0.28        # green body fraction inside the button box

# The throw screen's own label, read in its own fixed strip.  Timing the tap
# needs this: after THROW AGAIN the game returns to TAP TO THROW, and without
# pressing it the gauge never comes back.
TAP_TEXT_TEMPLATE = "tap_to_throw_text"
TAP_TEXT_ROI = (0.28, 0.60, 0.74, 0.75)       # strip that holds TAP TO THROW!
TAP_TEXT_SCALES = (0.88, 0.94, 1.0, 1.06, 1.12)
TAP_TEXT_THRESHOLD = 0.80     # the label scores 1.00; any other text <= 0.17

# Automation timing.  All clicks are ordinary SendInput mouse events.
THROW_COOLDOWN_S = 0.90          # ignore throw opportunities for this long after a click
RESULTS_CLICK_COOLDOWN_S = 1.20  # one THROW AGAIN click, then wait
RESULTS_DISAPPEAR_S = 0.60       # results must be gone this long before we arm next gauge
GAUGE_APPEAR_S = 0.20            # gauge must be present this long before tracking throw
THROW_ARM_TIMEOUT_S = 12.0       # if gauge never gives an opportunity, do not click blindly
RESULTS_CONFIRM_S = 4.0          # after THROW AGAIN the results must go away this fast
RESULTS_ARM_S = 1.2              # let the modal finish animating in
FOREGROUND_SETTLE_S = 0.5        # let the game own the focus before the first click
GAME_LOST_GRACE_S = 4.0          # reward animations hide the HUD for seconds
RESULTS_CLICK_HOLD_S = 0.12      # the modal ignores a 20 ms tap
RESULT_TIMEOUT_S = 20.0          # if results never appear after throw, report error
NEXT_GAUGE_TIMEOUT_S = 20.0      # if gauge never returns after THROW AGAIN, report error
CLICK_HOLD_S = 0.035             # human-like button hold
PLUS20_TOP_T = 0.09              # +20 is the top cap: press so the bar lands here
TAP_FALLBACK_S = 3.0             # no gauge this long -> one tap starts the round
MIN_THROW_CONFIDENCE = 0.60      # gauge template score required before timing a throw
MIN_RESULT_CONFIDENCE = 0.72     # result button/template score required before clicking


def watch_parent(pid):
    """Stop the engine within a second of the launching app going away."""
    def run():
        while True:
            time.sleep(1.0)
            try:
                if psutil is not None and not psutil.pid_exists(int(pid)):
                    os._exit(0)
            except Exception:
                return

    threading.Thread(target=run, name="parent-watch", daemon=True).start()


class AutoState(str, Enum):
    STOPPED = "STOPPED"
    WAITING_FOR_GAUGE = "WAITING_FOR_GAUGE"
    TRACKING_POWER = "TRACKING_POWER"
    OPTIMAL_TIMING = "OPTIMAL_TIMING"
    THROW_ACTION = "THROW_ACTION"
    WAITING_FOR_RESULTS = "WAITING_FOR_RESULTS"
    RESULTS_DETECTED = "RESULTS_DETECTED"
    CLICKING_THROW_AGAIN = "CLICKING_THROW_AGAIN"
    WAITING_FOR_NEXT_GAUGE = "WAITING_FOR_NEXT_GAUGE"
    WAITING_FOR_FOCUS = "WAITING_FOR_FOCUS"
    ERROR = "ERROR"


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def enable_dpi_awareness() -> None:
    """Make GetWindowRect and mss agree on physical pixels."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def to_gray(frame: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)


def normalise(frame: np.ndarray) -> np.ndarray:
    """Resize so the frame is CANON_H tall, keeping the aspect ratio."""
    h, w = frame.shape[:2]
    if h == 0 or w == 0:
        return frame
    f = CANON_H / float(h)
    return cv2.resize(frame, (max(1, int(round(w * f))), int(round(CANON_H))),
                      interpolation=cv2.INTER_AREA)


def roi_slice(shape, roi):
    h, w = shape[:2]
    x0, y0, x1, y1 = roi
    return (max(0, int(w * x0)), max(0, int(h * y0)),
            min(w, int(round(w * x1))), min(h, int(round(h * y1))))

def ui_scale_for(frame_height):
    """How much larger the game UI is, compared with the reference images.

    `frame_height` is the height of the *captured client area*, before
    normalisation.  Returns 1.0 on a large window and grows as the client gets
    shorter than UI_REFERENCE_HEIGHT, matching the measured clamp.
    """
    try:
        h = float(frame_height)
    except (TypeError, ValueError):
        return 1.0
    if h <= 0:
        return 1.0
    return float(min(UI_SCALE_MAX, max(1.0, UI_REFERENCE_HEIGHT / h)))

def expand_roi(roi, factor, limit=0.10):
    """Open a fractional ROI by `factor` so scaled-up UI is not clipped.

    The regions were tuned on a 1080p client.  Once the game stops shrinking
    its UI, the results button and the hotbar drift out of those tight strips
    (the THROW AGAIN label sits just above the old top edge at 540p), so the
    search area grows with the same factor as the templates.
    """
    if factor <= 1.005:
        return roi
    pad = min(limit, (factor - 1.0) * 0.13)
    return (max(0.0, roi[0] - pad), max(0.0, roi[1] - pad),
            min(1.0, roi[2] + pad), min(1.0, roi[3] + pad))


# --------------------------------------------------------------------------
# Windows input (ordinary SendInput, no injection/hooks)
# --------------------------------------------------------------------------

if sys.platform == "win32":
    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long),
                    ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong),
                    ("time", ctypes.c_ulong), ("dwExtraInfo", ULONG_PTR)]

    class INPUT(ctypes.Structure):
        class _I(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT)]
        _anonymous_ = ("i",)
        _fields_ = [("type", ctypes.c_ulong), ("i", _I)]

    MOUSEEVENTF_MOVE = 0x0001
    MOUSEEVENTF_ABSOLUTE = 0x8000
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
else:
    MOUSEINPUT = INPUT = None
    ULONG_PTR = ctypes.c_ulong
    MOUSEEVENTF_MOVE = MOUSEEVENTF_ABSOLUTE = MOUSEEVENTF_LEFTDOWN = MOUSEEVENTF_LEFTUP = 0


class Clicker:
    """Ordinary Windows mouse input.  Never clicks without explicit confirmation."""

    def __init__(self):
        self.enabled = True
        self.dry_run = False  # report the decision, send no input
        self._lock = threading.Lock()
        self.last_click_at = 0.0
        self.last_click_target = None
        self.last_error = None

    @staticmethod
    def foreground_hwnd():
        if win32gui is None:
            return None
        try:
            return int(win32gui.GetForegroundWindow())
        except Exception:
            return None

    @staticmethod
    def _screen_size():
        user32 = ctypes.windll.user32
        return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))

    def click_screen(self, sx, sy, hwnd=None, hold_s=CLICK_HOLD_S, require_foreground=True,
                     fast=False):
        """Move cursor and left-click at screen coordinates (sx, sy).

        Every attempt is recorded in ``last_record``: the target window and
        process, the foreground window at the time, the intended screen point
        and its client-relative equivalent, each SendInput return value, the
        mouse down/up timestamps and where the pointer actually ended up.  A
        refused or failed click is never retried here -- the caller decides.
        """
        rec = {
            "ts": round(time.time(), 3),
            "hwnd": int(hwnd) if hwnd is not None else None,
            "pid": None,
            "foreground": None,
            "foreground_ok": None,
            "required": bool(require_foreground and hwnd is not None),
            "screen": [int(sx), int(sy)],
            "client": None,
            "inside_client": None,
            "cursor_before": None,
            "cursor_after": None,
            "cursor_error": None,
            "ts_move": None,
            "ts_down": None,
            "ts_up": None,
            "send": {},
            "result": None,
            "error": None,
        }
        with self._lock:
            self.last_record = rec
            if hwnd is not None:
                rec["pid"] = window_pid(int(hwnd))
                rec["client"] = screen_to_client(int(hwnd), int(sx), int(sy))
                rect = client_rect_screen(int(hwnd))
                if rect and rec["client"] is not None:
                    cl, ct = rec["client"]
                    rec["inside_client"] = bool(0 <= cl < rect[2] and 0 <= ct < rect[3])
            # Which window is actually under the target point?  If it is not
            # the game, the press cannot reach the button whatever the
            # detection said.
            try:
                class _Pt(ctypes.Structure):
                    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
                at = int(ctypes.windll.user32.WindowFromPoint(_Pt(int(sx), int(sy))))
                rec["window_at"] = at
                rec["window_at_pid"] = window_pid(at) if at else None
            except Exception:
                rec["window_at"] = None
            fg = self.foreground_hwnd()
            rec["foreground"] = fg
            rec["foreground_ok"] = bool(hwnd is not None and fg == int(hwnd))
            if not self.enabled:
                # dry run: the state machine still walks the cycle (so the user
                # can watch it decide) but nothing reaches the mouse
                rec["result"] = "dry-run"
                return (True, None) if self.dry_run else (False, "clicker disabled")
            if sys.platform != "win32":
                rec["result"] = "unsupported"
                return False, "SendInput is only implemented on Windows"
            if require_foreground and hwnd is not None:
                if fg != int(hwnd):
                    self.last_error = "Roblox window is not foreground (fg=%s)" % fg
                    rec["result"] = "refused"
                    rec["error"] = self.last_error
                    return False, self.last_error
            if rec["inside_client"] is False:
                self.last_error = "click point is outside the Roblox client area"
                rec["result"] = "refused"
                rec["error"] = self.last_error
                return False, self.last_error
            try:
                try:
                    rec["cursor_before"] = [int(v) for v in win32gui.GetCursorPos()]
                except Exception:
                    pass
                sw, sh = self._screen_size()
                sx = max(0, min(sw - 1, int(sx)))
                sy = max(0, min(sh - 1, int(sy)))
                # Absolute move uses a 0..65535 virtual desktop coordinate space.
                ax = int(round(sx * 65535 / max(1, sw - 1)))
                ay = int(round(sy * 65535 / max(1, sh - 1)))
                def send(flags, dx=0, dy=0, name=""):
                    inp = INPUT(type=0)
                    inp.mi = MOUSEINPUT(dx=dx, dy=dy, mouseData=0, dwFlags=flags, time=0, dwExtraInfo=0)
                    n = ctypes.windll.user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
                    rec["send"][name] = int(n)
                    if n != 1:
                        raise OSError("SendInput(%s) returned %s" % (name, n))
                send(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, ax, ay, "move")
                # Roblox updates its own pointer from raw *relative* deltas, so
                # an absolute jump can leave the game's cursor elsewhere and
                # the press then lands on nothing.  Replay the same movement as
                # relative steps, then correct the OS cursor exactly.
                # The approach always starts from an offset: when the cursor is
                # already resting on the target every step is 0 px, the game
                # sees no motion at all, its pointer never arrives on the
                # control and the press is dropped.  That is why a repeated
                # click on the same button could be ignored.
                try:
                    off_x = sx - 14 if sx - 14 > 0 else sx + 14
                    off_y = sy - 10 if sy - 10 > 0 else sy + 10
                    ao_x = int(round(off_x * 65535 / max(1, sw - 1)))
                    ao_y = int(round(off_y * 65535 / max(1, sh - 1)))
                    send(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, ao_x, ao_y, "approach")
                    # "fast" is the timing-critical path: the power indicator is
                    # still moving, so every preparatory step is shortened to
                    # keep the press within ~10 ms of the decision.
                    time.sleep(0.008 if fast else 0.03)
                    cx, cy = win32gui.GetCursorPos()
                    dx, dy = int(sx) - int(cx), int(sy) - int(cy)
                    steps = 4 if fast else 12
                    prev_x = prev_y = 0
                    for i in range(steps):
                        step_x = int(round(dx * (i + 1) / steps))
                        step_y = int(round(dy * (i + 1) / steps))
                        mx, my = step_x - prev_x, step_y - prev_y
                        prev_x, prev_y = step_x, step_y
                        if mx or my:
                            send(MOUSEEVENTF_MOVE, mx, my, "rmove")
                            time.sleep(0.004 if fast else 0.012)
                    send(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE, ax, ay, "settle")
                except Exception:
                    pass
                rec["ts_move"] = round(time.time(), 4)
                time.sleep(0.010 if fast else 0.25)
                send(MOUSEEVENTF_LEFTDOWN, name="down")
                rec["ts_down"] = round(time.time(), 4)
                time.sleep(max(0.01, float(hold_s)))
                send(MOUSEEVENTF_LEFTUP, name="up")
                rec["ts_up"] = round(time.time(), 4)
                try:
                    rec["cursor_after"] = [int(v) for v in win32gui.GetCursorPos()]
                    rec["cursor_error"] = [rec["cursor_after"][0] - int(sx),
                                           rec["cursor_after"][1] - int(sy)]
                except Exception as exc:
                    rec["cursor_error"] = "unavailable: %s" % exc
                self.last_click_at = time.time()
                self.last_click_target = (sx, sy)
                self.last_error = None
                rec["result"] = "sent"
                return True, None
            except Exception as exc:
                self.last_error = str(exc)
                rec["result"] = "error"
                rec["error"] = self.last_error
                return False, self.last_error


# --------------------------------------------------------------------------
# Stage 1: Roblox Player process
# --------------------------------------------------------------------------

def find_roblox_processes():
    """[(pid, name)] for every running Roblox *player* process."""
    if psutil is None:
        return []
    found = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            name = (proc.info.get("name") or "").lower()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if name in ROBLOX_PLAYER_PROCESSES:
            found.append((proc.info["pid"], proc.info["name"]))
    return found


# --------------------------------------------------------------------------
# Stage 2: Roblox Player window
# --------------------------------------------------------------------------

def find_roblox_window(pids):
    """Find the visible Roblox player window owned by one of `pids`."""
    if win32gui is None or win32process is None:
        return None

    pid_set = set(pids)
    candidates = []

    def _cb(hwnd, _):
        try:
            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            if pid not in pid_set:
                return True
            if not win32gui.IsWindowVisible(hwnd):
                return True
            cls = win32gui.GetClassName(hwnd)
            title = win32gui.GetWindowText(hwnd)
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        except Exception:
            return True
        w, h = right - left, bottom - top
        if w < 200 or h < 200:
            return True
        score = 2 if cls.lower() in ROBLOX_WINDOW_CLASSES else 0
        if "roblox" in title.lower():
            score += 1
        candidates.append({
            "score": score, "area": w * h, "handle": int(hwnd), "cls": cls,
            "pid": int(pid), "title": title, "rect": [left, top, w, h],
            "minimized": bool(win32gui.IsIconic(hwnd)),
        })
        return True

    try:
        win32gui.EnumWindows(_cb, None)
    except Exception:
        return None

    if not candidates:
        return None
    candidates.sort(key=lambda c: (c["score"], c["area"]), reverse=True)
    return candidates[0]


def window_identity(hwnd, pid):
    """(ok, reason): does `hwnd` still belong to the expected process?"""
    if win32gui is None or win32process is None:
        return False, "pywin32 is not installed"
    try:
        if not win32gui.IsWindow(hwnd):
            return False, "window no longer exists"
        _, actual = win32process.GetWindowThreadProcessId(hwnd)
    except Exception as exc:
        return False, "cannot query window: %s" % exc
    if pid and int(actual) != int(pid):
        return False, ("window now belongs to process %s, not the locked %s"
                       % (actual, pid))
    return True, None


def window_pid(hwnd):
    """Owning process of a window, or None."""
    if win32process is None:
        return None
    try:
        return int(win32process.GetWindowThreadProcessId(int(hwnd))[1])
    except Exception:
        return None


def client_rect_screen(hwnd):
    """[left, top, w, h] of the client area in screen coordinates.

    Clicks are expressed relative to the client area, so the title bar and
    borders can never shift them, whatever the DPI or window style.
    """
    if win32gui is None:
        return None
    try:
        l, t, r, b = win32gui.GetClientRect(int(hwnd))
        ox, oy = win32gui.ClientToScreen(int(hwnd), (l, t))
        return [int(ox), int(oy), int(r - l), int(b - t)]
    except Exception:
        return None


def screen_to_client(hwnd, sx, sy):
    """Screen point -> client-relative point for `hwnd`."""
    if win32gui is None:
        return None
    try:
        cx, cy = win32gui.ScreenToClient(int(hwnd), (int(sx), int(sy)))
        return [int(cx), int(cy)]
    except Exception:
        return None


def window_rect_of(hwnd):
    """[left, top, w, h] of the whole window in screen coordinates."""
    if win32gui is None:
        return None
    try:
        l, t, r, b = win32gui.GetWindowRect(int(hwnd))
        return [int(l), int(t), int(r - l), int(b - t)]
    except Exception:
        return None


class WindowLock:
    """Pins every capture and click to one specific Roblox window.

    A lock is deliberately one-way.  If the handle disappears, is reused, or
    stops belonging to the locked process, the lock reports ``lost`` and stays
    there until the user explicitly confirms a new target.  It never follows a
    different Roblox window on its own and never falls back to the foreground
    window.
    """

    def __init__(self):
        self.hwnd = None
        self.pid = None
        self.title = None
        self.cls = None
        self.locked_at = None
        self.lost = False
        self.lost_reason = None

    @property
    def active(self):
        return self.hwnd is not None and not self.lost

    def lock(self, win):
        """Lock to a window dict as returned by find_roblox_window()."""
        self.hwnd = int(win["handle"])
        self.pid = int(win.get("pid") or 0)
        self.title = win.get("title") or ""
        self.cls = win.get("cls") or ""
        self.locked_at = time.time()
        self.lost = False
        self.lost_reason = None
        return self.snapshot()

    def unlock(self):
        self.hwnd = None
        self.pid = None
        self.title = None
        self.cls = None
        self.locked_at = None
        self.lost = False
        self.lost_reason = None

    def lose(self, reason):
        self.lost = True
        self.lost_reason = reason

    def probe(self):
        """Validate the locked handle.  Never resolves to a different window."""
        if self.lost:
            return {"ok": False, "state": "lost", "reason": self.lost_reason,
                    "rect": None}
        if self.hwnd is None:
            return {"ok": False, "state": "unlocked", "reason": None,
                    "rect": None}
        if win32gui is None:
            return {"ok": False, "state": "failed",
                    "reason": "pywin32 is not installed", "rect": None}
        try:
            if not win32gui.IsWindow(self.hwnd):
                self.lose("locked Roblox window no longer exists")
            elif win32gui.IsIconic(self.hwnd):
                return {"ok": False, "state": "minimized",
                        "reason": "locked window is minimized", "rect": None}
            else:
                _, pid = win32process.GetWindowThreadProcessId(self.hwnd)
                cls = win32gui.GetClassName(self.hwnd)
                if self.pid and int(pid) != self.pid:
                    self.lose("window handle was reused by another process")
                elif self.cls and cls != self.cls:
                    self.lose("window handle was reused by another window")
        except Exception as exc:
            self.lose("cannot query the locked window: %s" % exc)
        if self.lost:
            return {"ok": False, "state": "lost", "reason": self.lost_reason,
                    "rect": None}
        try:
            left, top, right, bottom = win32gui.GetWindowRect(self.hwnd)
            title = win32gui.GetWindowText(self.hwnd)
            minimized = bool(win32gui.IsIconic(self.hwnd))
        except Exception as exc:
            return {"ok": False, "state": "failed",
                    "reason": "cannot read window rectangle: %s" % exc, "rect": None}
        if minimized:
            return {"ok": False, "state": "minimized",
                    "reason": "locked window is minimized", "rect": None}
        w, h = right - left, bottom - top
        if w < 64 or h < 64:
            return {"ok": False, "state": "failed",
                    "reason": "locked window is too small (%dx%d)" % (w, h),
                    "rect": None}
        # The title changes as the game moves between screens; keep the stored
        # one for the UI but never re-target because of it.
        if title:
            self.title = title
        return {"ok": True, "state": "ok", "reason": None,
                "rect": [left, top, w, h]}

    def snapshot(self):
        return {
            "locked": bool(self.active),
            "hwnd": self.hwnd,
            "pid": self.pid,
            "title": self.title,
            "lost": bool(self.lost),
            "lost_reason": self.lost_reason,
            "needs_confirmation": bool(self.lost),
            "locked_at": round(self.locked_at, 3) if self.locked_at else None,
        }


# --------------------------------------------------------------------------
# Reference templates
# --------------------------------------------------------------------------

class Marker:
    """One reference image plus the scales it should be matched at."""

    def __init__(self, name, path, kind, tier, roi, scales, body=None, anchor=None):
        self.name = name
        self.kind = kind
        self.tier = tier
        self.roi = roi
        self.scales = scales
        self.body = body
        self.anchor = anchor
        bgr = cv2.imread(path, cv2.IMREAD_COLOR)
        if bgr is None:
            raise IOError("cannot read template: %s" % path)
        self.size = (bgr.shape[1], bgr.shape[0])
        gray = to_gray(bgr)
        self.gray = gray
        self._scaled = None
        # Pre-build every scale.  Templates stay in grayscale (not edges):
        # Canny maps lose correlation for even a 2% resize, while grayscale
        # matching still scores >0.9 there.
        self.variants = []
        for scale in scales:
            tw = max(8, int(round(self.size[0] * scale)))
            th = max(8, int(round(self.size[1] * scale)))
            interp = cv2.INTER_AREA if scale <= 1.0 else cv2.INTER_LINEAR
            self.variants.append((scale, tw, th, cv2.resize(gray, (tw, th), interpolation=interp)))
        # Half-resolution copies: the game scan runs on a down-scaled frame so
        # the UI is still checked several times a second.
        self.variants_half = []
        for scale, tw, th, _ in self.variants:
            hw = max(6, tw // 2)
            hh = max(6, th // 2)
            if hw < 6 or hh < 6:
                continue
            self.variants_half.append(
                (scale, hw, hh, cv2.resize(gray, (hw, hh), interpolation=cv2.INTER_AREA)))

    def variants_at(self, ui_scale=1.0, half=False):
        """Variants for a capture whose UI is `ui_scale` times the reference.

        Small clients are common (Roblox clamps its UI size below ~1008 px of
        client height), and then the label or HUD element is up to 1.7x bigger
        than any pre-built variant.  The scaled set is built once per size and
        reused; only the latest size is kept, because a window drag changes it
        continuously.
        """
        try:
            factor = float(ui_scale)
        except (TypeError, ValueError):
            factor = 1.0
        if abs(factor - 1.0) < 0.02:
            return self.variants_half if half else self.variants
        cache = self._scaled
        if (cache is not None and cache[0] == bool(half)
                and abs(cache[1] - factor) < 0.005):
            return cache[2]
        out = []
        for scale in self.scales:
            eff = float(scale) * factor
            tw = max(6, int(round(self.size[0] * eff)))
            th = max(6, int(round(self.size[1] * eff)))
            if half:
                tw, th = max(6, tw // 2), max(6, th // 2)
            interp = cv2.INTER_AREA if eff <= 1.0 else cv2.INTER_LINEAR
            out.append((eff, tw, th,
                        cv2.resize(self.gray, (tw, th), interpolation=interp)))
        self._scaled = (bool(half), factor, out)
        return out


def load_markers(verbose=False):
    markers = []
    if not os.path.isdir(TEMPLATE_DIR):
        print("template folder missing: %s" % TEMPLATE_DIR, file=sys.stderr)
        return markers
    for name, cfg in MARKERS.items():
        path = os.path.join(TEMPLATE_DIR, name + ".png")
        if not os.path.isfile(path):
            if verbose:
                print("missing template %s" % path, file=sys.stderr)
            continue
        try:
            markers.append(Marker(name, path, cfg["kind"], cfg["tier"],
                                  cfg["roi"], cfg["scales"],
                                  body=cfg.get("body"), anchor=cfg.get("anchor")))
        except Exception as exc:
            if verbose:
                print("bad template %s: %s" % (name, exc), file=sys.stderr)
    if verbose and not markers:
        print("no reference templates loaded from %s" % TEMPLATE_DIR,
              file=sys.stderr)
    return markers


def match_marker(gray_frame, marker, roi=None, half=False, scales=None, ui_scale=1.0):
    """Best normalised correlation of `marker` inside its ROI -> (score, box)."""
    region = roi if roi is not None else expand_roi(marker.roi, ui_scale)
    x0, y0, x1, y1 = roi_slice(gray_frame.shape, region)
    panel = gray_frame[y0:y1, x0:x1]
    if panel.size == 0:
        return -1.0, None

    variants = marker.variants_at(ui_scale, half)
    best_score, best_box = -1.0, None
    for scale, tw, th, tmpl in variants:
        if scales is not None and not any(abs(scale - s) < 1e-6 for s in scales):
            continue
        if th >= panel.shape[0] or tw >= panel.shape[1] or th < 8 or tw < 8:
            continue
        res = cv2.matchTemplate(panel, tmpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if max_val > best_score:
            best_score = float(max_val)
            best_box = (max_loc[0] + x0, max_loc[1] + y0, tw, th)
    return best_score, best_box


# --------------------------------------------------------------------------
# Stage 3: game recognition
# --------------------------------------------------------------------------

def recognise_game(gray_frame, markers, cache=None, ui_scale=1.0):
    """Match every game marker on a half-scale copy of the frame.

    `cache` (dict) keeps scores between calls so a pass can be spread over a
    few frames without ever reporting a stale "not detected".
    """
    small = cv2.resize(gray_frame, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    scores = dict(cache or {})
    tiers = {}
    for marker in markers:
        if marker.kind != "game":
            continue
        score, _box = match_marker(small, marker, half=True, ui_scale=ui_scale)
        scores[marker.name] = round(score, 4)
        tiers[marker.name] = marker.tier
    if cache is not None:
        cache.clear()
        cache.update(scores)

    best = {"name": None, "score": -1.0, "box": None, "tier": None}
    for marker in markers:
        if marker.kind != "game":
            continue
        if scores.get(marker.name, -1.0) > best["score"]:
            best = {"name": marker.name, "score": scores[marker.name],
                    "box": None, "tier": marker.tier}

    # where on screen the winning marker was, for the debug overlay, plus the
    # tap-to-throw control when it happens to be visible
    tap_box = None
    if best["name"]:
        for marker in markers:
            if marker.name == best["name"]:
                _s, box = match_marker(small, marker, half=True, ui_scale=ui_scale)
                if box:
                    best["box"] = tuple(int(v * 2) for v in box[:2]) + (box[2] * 2, box[3] * 2)
                break
    for marker in markers:
        if marker.name == "ui_tapthrow" and scores.get("ui_tapthrow", -1.0) >= 0.70:
            _s, box = match_marker(small, marker, half=True, ui_scale=ui_scale)
            if box:
                tap_box = [int(box[0] * 2), int(box[1] * 2), int(box[2] * 2), int(box[3] * 2)]
            break

    primary = [v for k, v in scores.items() if tiers.get(k) == "primary"]
    secondary = [v for k, v in scores.items() if tiers.get(k) == "secondary"]
    primary_best = max(primary) if primary else -1.0
    secondary_best = max(secondary) if secondary else -1.0

    detected = (primary_best >= GAME_PRIMARY_STRONG) or \
               (primary_best >= GAME_PRIMARY_WEAK and secondary_best >= GAME_SECONDARY_STRONG)

    return {
        "detected": bool(detected),
        "score": round(best["score"], 4),
        "marker": best["name"],
        "tier": best["tier"],
        "box": best["box"],
        "primary_best": round(primary_best, 4),
        "secondary_best": round(secondary_best, 4),
        "tap_box": tap_box,
        "scores": scores,
    }


# --------------------------------------------------------------------------
# Stage 4: gauge + green band + moving white indicator
# --------------------------------------------------------------------------

class GaugeTracker:
    # A box is only trusted after this many consecutive measurements agree;
    # a genuine resize must also hold for several frames before it is adopted.
    AGREE_FRAMES = 2
    AGREE_TOL = 0.05
    CHANGE_FRAMES = 5
    MISS_UNLOCK = 8

    def __init__(self):
        self.history = deque(maxlen=12)
        self.cached_box = None      # the *locked* gauge geometry
        self.cached_score = 0.0
        self.miss_count = 0
        self.bar_misses = 0
        self.green_band = None      # (t0, t1), fractions of gauge height
        self.direction = 0          # +1 up, -1 down, 0 still
        self.speed = 0.0            # gauge-heights per second
        self.bar_t = None
        self.bar_px = None
        # acquisition bookkeeping
        self.pending_box = None
        self.pending_count = 0
        self.change_box = None
        self.change_count = 0
        self.stable = False
        self.reject_reason = None

    @staticmethod
    def _roi_around(H, W, x, y, w, h, pad_x, pad_y):
        return (max(0, x - pad_x) / W, max(0, y - pad_y) / H,
                min(W, x + w + pad_x) / W, min(H, y + h + pad_y) / H)

    # -- structural pill detection (resolution independent) -------------
    # The game draws the gauge as a tall, vivid, rounded pill with a thick
    # black outline.  Templates cut from one resolution fail as soon as the
    # player's window has a different shape (the pill's proportions change),
    # so the gauge is located from colour + geometry instead and the templates
    # are kept only as a fallback.
    @staticmethod
    def _vivid_mask(frame_bgr, bounds=True):
        hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        S, V = hsv[:, :, 1], hsv[:, :, 2]
        mask = ((S > 120) & (V > 120)).astype(np.uint8)
        H, W = mask.shape[:2]
        if bounds:
            mask[:, :int(W * 0.15)] = 0
            mask[:, int(W * 0.85):] = 0
        return cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))

    @classmethod
    def _pill_boxes(cls, frame_bgr, roi=None):
        """Vertical vivid pills: the gauge and nothing else in normal play."""
        if roi is not None:
            x0, y0, x1, y1 = [int(v) for v in roi]
            crop = frame_bgr[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]
            ox, oy = max(0, x0), max(0, y0)
        else:
            crop, ox, oy = frame_bgr, 0, 0
        if crop.size == 0:
            return []
        mask = cls._vivid_mask(crop, bounds=(roi is None))
        ch, cw = mask.shape[:2]
        n, _labels, stats, _c = cv2.connectedComponentsWithStats(mask, 8)
        out = []
        for i in range(1, n):
            x, y, w, h, area = (int(v) for v in stats[i])
            if h < ch * 0.05 or w < 6 or w > cw * 0.15:
                continue
            aspect = h / float(w)
            # a gauge fragment is always taller than it is wide; horizontal
            # blobs in the scenery are rejected here, before the outline merge
            # could join them into something tall
            if not (0.9 <= aspect <= 12.0):
                continue
            fill = area / float(max(1, w * h))
            if fill < 0.50:
                continue
            if roi is None and abs((x + w / 2.0) - cw / 2.0) > cw * 0.14:
                continue
            out.append({"box": [x + ox, y + oy, w, h], "area": area,
                        "fill": fill, "aspect": aspect})
        out.sort(key=lambda c: c["area"], reverse=True)
        return out

    @classmethod
    def _outline_box(cls, frame_bgr, seed):
        """Whole pill from its black outline, independent of the indicator.

        The white indicator crosses the pill and cuts its outline into an upper
        and a lower fragment.  Both fragments share the pill's columns, so the
        whole outline is collected over the full column band -- never from the
        fragment's own top or bottom, which the indicator would move.
        """
        x, y, w, h = seed
        H, W = frame_bgr.shape[:2]
        V = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)[:, :, 2]
        dark = (V < 85).astype(np.uint8)
        dark = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        dark = cv2.morphologyEx(dark, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        cx = x + w / 2.0
        cy = y + h / 2.0
        xlo = int(max(0, cx - w * 1.4))
        xhi = int(min(W, cx + w * 1.4))
        # the pill is at most ~6 widths tall; the caps are generous but refuse
        # to follow unrelated dark scenery far away from the seed
        ylo = int(max(0, cy - w * 5.0))
        yhi = int(min(H, cy + w * 5.0))
        patch = dark[ylo:yhi, xlo:xhi]
        contours, _ = cv2.findContours(patch, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        parts = []
        for c in contours:
            bx, by, bw, bh = cv2.boundingRect(c)
            if not (w * 0.85 <= bw <= w * 1.7):
                continue
            if abs((bx + bw / 2.0) - (cx - xlo)) > w * 0.35:
                continue
            parts.append([bx + xlo, by + ylo, bw, bh])
        if not parts:
            return seed
        top = min(p[1] for p in parts)
        bottom = max(p[1] + p[3] for p in parts)
        left = min(p[0] for p in parts)
        right = max(p[0] + p[2] for p in parts)
        new_h = bottom - top
        if not (w * 2.5 <= new_h <= w * 7.0):
            return seed
        if not (w * 0.85 <= right - left <= w * 1.7):
            return seed
        # the seed must sit inside the merged pill: the indicator can split the
        # outline but it can never move the gauge away from where its colour is
        seed_cy = y + h / 2.0
        if abs((top + bottom) / 2.0 - seed_cy) > 0.25 * new_h:
            return seed
        if not (top <= seed_cy <= bottom):
            return seed
        return [int(left), int(top), int(right - left), int(new_h)]

    @staticmethod
    def _contained(a, b):
        """Is `a` vertically inside `b`, with the same columns?"""
        if a is None or b is None:
            return False
        aw = max(1, a[2])
        bw = max(1, b[2])
        bh = max(1, b[3])
        if abs((a[0] + aw / 2.0) - (b[0] + bw / 2.0)) > 0.08 * bw:
            return False
        # A fragment can be narrower than the pill it belongs to (the black
        # outline merges with the indicator), but never wider: a narrower box
        # inside the locked gauge is the same gauge, not a new geometry.
        if aw > bw + 0.10 * bw:
            return False
        return bool(a[1] >= b[1] - 0.04 * bh and
                    a[1] + a[3] <= b[1] + bh + 0.04 * bh)

    @staticmethod
    def _agree(a, b):
        """Do two measured boxes describe the same pill?

        The outline width carries a couple of pixels of noise (rounded caps,
        the indicator's own border), so width is the loose dimension while the
        height and the centre -- what the timing depends on -- stay tight.
        """
        if a is None or b is None:
            return False
        aw, ah = max(1, a[2]), max(1, a[3])
        bw, bh = max(1, b[2]), max(1, b[3])
        if not (abs(aw - bw) <= 0.10 * aw and
                abs(ah - bh) <= 0.05 * ah and
                abs((a[0] + aw / 2.0) - (b[0] + bw / 2.0)) <= 0.06 * aw and
                abs((a[1] + ah / 2.0) - (b[1] + bh / 2.0)) <= 0.05 * ah):
            return False
        # the new box must actually cover the old one's middle: two unrelated
        # pills of the same size must never validate each other
        acx, acy = a[0] + aw / 2.0, a[1] + ah / 2.0
        return bool(b[0] <= acx <= b[0] + bw and b[1] <= acy <= b[1] + bh)

    def observe(self, box, frame_bgr=None):
        """Offer one measurement; -> box to use, or None to reject the frame.

        A box that jumps between frames is never used for a click.  The lock is
        released only when the gauge really is gone, and a genuine size change
        (window resized) has to hold for several consecutive frames.
        """
        box = [int(v) for v in box]
        if self.cached_box is None:
            candidate = None
            if self.pending_box is not None:
                if self._agree(self.pending_box, box):
                    candidate = box
                elif (self._contained(box, self.pending_box) or
                      self._contained(self.pending_box, box)):
                    # one measurement is a piece of the other (the indicator cut
                    # the outline): the taller one is the whole gauge
                    candidate = box if box[3] >= self.pending_box[3] else self.pending_box
            if candidate is not None:
                self.cached_box = candidate
                self.pending_box = None
                self.pending_count = 0
                self.change_count = 0
                self.stable = True
                self.reject_reason = None
                if frame_bgr is not None:
                    self.green_band = self.green_band_of(frame_bgr, candidate)
                return self.cached_box
            self.pending_box = box
            self.pending_count += 1
            self.stable = False
            self.reject_reason = "waiting for a second agreeing measurement"
            return None

        if self._agree(self.cached_box, box):
            # keep the locked geometry: the moving indicator must never be able
            # to alter the gauge's boundaries
            self.change_count = 0
            self.stable = True
            self.reject_reason = None
            return self.cached_box

        if self._contained(box, self.cached_box):
            # The indicator cut the outline and this frame only shows part of
            # the pill.  That is not a new measurement: the locked geometry is
            # unchanged and the indicator is tracked against it.
            self.change_count = 0
            self.stable = True
            self.reject_reason = None
            return self.cached_box

        # A different measurement is never blended into the lock.  If it keeps
        # disagreeing the gauge really has moved or been resized, so the lock is
        # dropped and the gauge is acquired again from scratch -- which is what
        # re-measures the green target for the new dimensions.
        self.change_count += 1
        self.stable = False
        self.reject_reason = "measurement disagrees with the locked gauge"
        if self.change_count >= self.CHANGE_FRAMES:
            self.cached_box = None
            self.cached_score = 0.0
            self.green_band = None
            self.pending_box = None
            self.change_count = 0
            self.reset()
            self.reject_reason = "gauge geometry changed; re-acquiring"
        return None

    def locate_pill(self, frame_bgr, roi=None):
        """(score, box) for a structurally verified gauge pill."""
        cands = self._pill_boxes(frame_bgr, roi=roi)
        if not cands:
            return -1.0, None
        best = cands[0]
        box = self._outline_box(frame_bgr, best["box"])
        x, y, w, h = box
        H, W = frame_bgr.shape[:2]
        if h < w * 2.0 or h > w * 8.0:
            return -1.0, None
        # The gauge occupies a fixed share of the screen: about 5-9% of the
        # width and 25-45% of the height.  Small vivid slivers (sky gaps, glow
        # streaks, foliage edges) are rejected before they can become a lock.
        if not (0.020 * W <= w <= 0.130 * W):
            return -1.0, None
        if not (0.15 * H <= h <= 0.75 * H):
            return -1.0, None
        return round(min(0.99, 0.70 + 0.30 * min(1.0, best["fill"])), 3), [int(v) for v in box]

    def locate(self, gray_frame, markers, quick=False, frame_bgr=None, ui_scale=1.0):
        """(score, box) of the gauge, or (-1, None) when it is not on screen."""
        H, W = gray_frame.shape[:2]

        if frame_bgr is not None:
            # Always measured over the whole frame: a cropped re-check saw the
            # gauge's glow and text as separate pills and returned boxes that
            # did not describe the gauge at all.
            score, box = self.locate_pill(frame_bgr)
            if box is not None:
                return score, box
            if quick:
                return -1.0, None

        gauge_markers = [m for m in markers if m.kind == "gauge"]

        # --- tracking: the gauge hardly moves, so re-check a small window
        if quick and self.cached_box is not None:
            x, y, w, h = self.cached_box
            roi = self._roi_around(H, W, x, y, w, h, int(w * 0.40), int(h * 0.06))
            best_score, best_box = -1.0, None
            quick_scales = tuple(round(s * ui_scale, 3) for s in QUICK_SCALES)
            for marker in gauge_markers:
                score, box = match_marker(gray_frame, marker, roi=roi,
                                          scales=quick_scales, ui_scale=ui_scale)
                if score > best_score:
                    best_score, best_box = score, box
            return best_score, best_box

        # --- acquisition: locate a bar-free anchor on a half-scale frame, then
        # confirm the whole gauge with its full template at full resolution
        small = cv2.resize(gray_frame, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        pairs = {m.name: m for m in markers}
        best_score, best_box = -1.0, None
        for head in [m for m in markers if m.kind == "gauge_head"]:
            head_score, head_box = match_marker(small, head, half=True, ui_scale=ui_scale)
            if head_box is None or head_score < GAUGE_HEAD_THRESHOLD:
                continue
            gx, gy, gw = head_box[0] * 2, head_box[1] * 2, head_box[2] * 2
            gh = int(round(gw * GAUGE_BODY_RATIO))
            if head.anchor == "bottom":
                gy -= gh - head_box[3] * 2
            gy = max(0, gy)
            roi = self._roi_around(H, W, gx, gy, gw, gh, int(gw * 0.25), int(gh * 0.06))
            body = pairs.get(head.body)
            if body is None:
                continue
            score, box = match_marker(gray_frame, body, roi=roi, ui_scale=ui_scale)
            if score > best_score:
                best_score, best_box = score, box
        return best_score, best_box

    @staticmethod
    def _inner_box(box):
        x, y, w, h = box
        inset_l, inset_r = int(w * 0.26), int(w * 0.16)
        inset_t, inset_b = int(h * 0.02), int(h * 0.02)
        return (x + inset_l, y + inset_t, w - inset_l - inset_r, h - inset_t - inset_b)

    @classmethod
    def dividers_of(cls, frame, box):
        """Fractions (of gauge height) of the thin separator lines inside the pill.

        The gauge is a stack of colour bands.  Their dividers are thin lines a
        little darker than the gradient around them, which is far more stable
        than trying to threshold the colours themselves (the gradient slides
        from green into lime from frame to frame).
        """
        ix, iy, iw, ih = cls._inner_box(box)
        crop = frame[max(0, iy):iy + ih, max(0, ix):ix + iw]
        if crop.size == 0 or crop.shape[0] < 20:
            return []
        val = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)[:, :, 2].astype(float)
        prof = np.median(val, axis=1)
        k = 7
        smooth = np.convolve(prof, np.ones(k) / k, mode="same")
        found = []
        for r in range(k, len(prof) - k):
            if prof[r] > prof[r - 1] or prof[r] >= prof[r + 1]:
                continue
            if smooth[r - 1] - prof[r] < 6:
                continue
            if prof[r] < 60:            # black outline / the bar, not a divider
                continue
            found.append(r)
        # merge neighbours, keep the darkest of each cluster
        out = []
        for r in found:
            if out and r - out[-1][-1] <= 3:
                out[-1].append(r)
            else:
                out.append([r])
        y0 = box[1]
        return [round((iy - y0 + int(np.mean(cluster))) / float(box[3]), 4) for cluster in out]

    @classmethod
    def green_band_of(cls, frame, box):
        """The green target: the first band of the gauge, from its top edge."""
        x, y, w, h = box
        ix, iy, iw, ih = cls._inner_box(box)
        top = max(0.0, (iy - y) / float(h))

        dividers = cls.dividers_of(frame, box)
        candidates = [d for d in dividers if top + 0.05 <= d <= top + 0.45]
        if candidates:
            return (round(top, 4), round(candidates[0], 4))

        # fallback: contiguous strongly-green rows from the top of the pill
        crop = frame[max(0, iy):iy + ih, max(0, ix):ix + iw]
        if crop.size == 0:
            return None
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        hue, sat, val = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
        green = (hue >= 30) & (hue <= 95) & (sat >= 90) & (val >= 90)
        rows = green.mean(axis=1)
        if len(rows) < 5:
            return None
        run_start = run_end = None
        for i, frac in enumerate(rows):
            if frac >= 0.45:
                if run_start is None:
                    run_start = i
                run_end = i
            elif run_start is not None:
                break
        if run_start is None:
            return None
        t0 = (iy - y + run_start) / float(h)
        t1 = (iy - y + run_end) / float(h)
        if t1 - t0 < 0.02:
            return None
        return (round(float(t0), 4), round(float(t1), 4))

    @staticmethod
    def find_bar(frame, box):
        """The wide white horizontal indicator inside/around the gauge."""
        x, y, w, h = box
        mx, my = int(w * 0.35), int(h * 0.04)
        x0, y0 = max(0, x - mx), max(0, y - my)
        x1, y1 = min(frame.shape[1], x + w + mx), min(frame.shape[0], y + h + my)
        roi = frame[y0:y1, x0:x1]
        if roi.size == 0:
            return None

        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, np.array([0, 0, 175]), np.array([180, 45, 255]))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        gauge_cx = x + w / 2.0
        roi_h = roi.shape[0]
        cands = []
        for contour in contours:
            bx, by, bw, bh = cv2.boundingRect(contour)
            if bw < w * 0.55 or bw > w * 1.45:      # bar is about gauge width
                continue
            if bh < max(4, w * 0.06) or bh > w * 0.45:
                continue
            if bw < bh * 2.5:                        # must be horizontal
                continue
            if bx <= 1 and bx + bw >= roi.shape[1] - 1:
                continue                             # background, spans the panel
            if abs((bx + bw / 2.0 + x0) - gauge_cx) > w * 0.28:
                continue                             # not centred on the gauge
            cands.append((bw * bh, by, bh, bx + x0))

        if not cands:
            # Fallback: the bar is drawn with a thick black outline, so its top
            # and bottom show up as pairs of very dark rows spanning the pill.
            val = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)[:, :, 2]
            dark = (val < 60).mean(axis=1)
            rows = [i for i, f in enumerate(dark) if f > 0.60]
            groups = []
            for i in rows:
                if groups and i - groups[-1][-1] <= 2:
                    groups[-1].append(i)
                else:
                    groups.append([i])
            centres = [int(np.mean(gp)) for gp in groups]
            for a, b in zip(centres, centres[1:]):
                gap = b - a
                if max(4, w * 0.06) <= gap <= w * 0.45:
                    mid = (a + b) / 2.0
                    t = ((mid + y0) - y) / float(h)
                    if 0.0 <= t <= 1.0:
                        return {"t": t, "y": int(mid + y0), "h": gap, "x": x}
            return None
        cands.sort(reverse=True)
        _, by, bh, bx = cands[0]
        t = ((by + bh / 2.0 + y0) - y) / float(h)
        return {"t": t, "y": by + y0, "h": bh, "x": bx}

    def update_motion(self, t, now):
        self.bar_t = t
        self.history.append((now, t))
        # Direction and speed are measured over the last ~0.35 s only.  The
        # indicator bounces up and down once per second, so a fit across the
        # whole history averages a rise and a fall to zero and the loop could
        # never see the bar moving towards +20.
        recent = [(a, b) for a, b in self.history if now - a <= 0.35]
        if len(recent) < 3:
            self.direction, self.speed = 0, 0.0
            return
        ts = np.array([p[0] for p in recent]) - recent[0][0]
        vs = np.array([p[1] for p in recent])
        if ts[-1] <= 1e-6:
            return
        slope = float(np.polyfit(ts, vs, 1)[0])   # gauge-heights per second
        self.speed = abs(slope)
        if slope < -0.08:
            self.direction = 1      # t falls -> bar rising toward the green band
        elif slope > 0.08:
            self.direction = -1
        else:
            self.direction = 0

    def reset(self):
        self.history.clear()
        self.direction, self.speed, self.bar_t = 0, 0.0, None


# --------------------------------------------------------------------------
# Stage 5: post-throw results screen
# --------------------------------------------------------------------------

class ResultsDetector:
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
    def _match_text(self, gray_frame, ui_scale=1.0):
        """Best match of the THROW AGAIN label, in canonical frame pixels."""
        empty = {"score": 0.0, "box": None, "scale": None}
        if self.template is None:
            return empty
        h, w = gray_frame.shape[:2]
        x0, y0, x1, y1 = roi_slice((h, w), expand_roi(RESULT_TEXT_ROI, ui_scale))
        roi = gray_frame[y0:y1, x0:x1]
        if roi.size == 0:
            return empty
        best = dict(empty)
        for base in RESULT_TEXT_SCALES:
            scale = float(base) * float(ui_scale)
            tpl = cv2.resize(self.template, None, fx=scale, fy=scale,
                             interpolation=cv2.INTER_AREA)
            th, tw = tpl.shape[:2]
            if th >= roi.shape[0] or tw >= roi.shape[1]:
                continue
            res = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
            _, score, _, loc = cv2.minMaxLoc(res)
            if score > best["score"]:
                best = {"score": round(float(score), 4),
                        "box": [int(loc[0] + x0), int(loc[1] + y0), int(tw), int(th)],
                        "scale": round(scale, 3)}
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
    def _green_extent(frame_bgr, tbox):
        """Grow the label outwards while the pixels stay green.

        Scanning starts just outside the letters, so the glyphs themselves never
        interrupt the walk, and stops at the first non-green row or column.  The
        result is the button the text is printed on, and nothing else.
        """
        h, w = frame_bgr.shape[:2]
        tx, ty, tw, th = [int(v) for v in tbox]
        hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
        green = cv2.inRange(hsv, np.array([35, 80, 80]), np.array([95, 255, 255])) > 0
        x0, x1 = max(0, tx - 1), min(w, tx + tw + 1)
        if x1 - x0 < 8:
            return None

        def row_ok(y):
            return float(green[y, x0:x1].mean()) >= 0.45

        top = ty
        while top - 1 >= 0 and ty - top < th * 1.6 and row_ok(top - 1):
            top -= 1
        bottom = ty + th
        while bottom < h and bottom - (ty + th) < th * 1.6 and row_ok(bottom):
            bottom += 1
        if bottom - top < th:
            return None

        def col_ok(x):
            return float(green[top:bottom, x].mean()) >= 0.45

        left = tx
        while left - 1 >= 0 and tx - left < tw * 0.6 and col_ok(left - 1):
            left -= 1
        right = tx + tw
        while right < w and right - (tx + tw) < tw * 0.6 and col_ok(right):
            right += 1
        if right - left < tw:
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
    def detect(self, gray_frame, frame_bgr, ui_scale=1.0):
        """{detected, confidence, click_box, click_point, reason, text, button}."""
        match = self._match_text(gray_frame, ui_scale=ui_scale)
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
        button = self._green_extent(frame_bgr, text_box) or \
            self._button_around_text(frame_bgr, text_box)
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


class TapDetector:
    """Read the "TAP TO THROW!" label in its own fixed strip.

    Same idea as the results button: one small region of the frame, one text
    template, no colour search.  It is what tells the loop that a throw can be
    started, so a throw screen is never mistaken for a dead one.
    """

    def __init__(self):
        self.template = None
        self.template_error = None
        path = os.path.join(TEMPLATE_DIR, TAP_TEXT_TEMPLATE + ".png")
        if os.path.isfile(path):
            self.template = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
        if self.template is None or self.template.size == 0:
            self.template = None
            self.template_error = "tap label template missing: %s" % path
            print(self.template_error, file=sys.stderr)

    def detect(self, gray_frame, ui_scale=1.0):
        out = {"ok": False, "score": 0.0, "box": None, "point": None}
        if self.template is None:
            return out
        h, w = gray_frame.shape[:2]
        x0, y0, x1, y1 = roi_slice((h, w), expand_roi(TAP_TEXT_ROI, ui_scale))
        roi = gray_frame[y0:y1, x0:x1]
        if roi.size == 0:
            return out
        best = (0.0, None)
        for base in TAP_TEXT_SCALES:
            scale = float(base) * float(ui_scale)
            tpl = cv2.resize(self.template, None, fx=scale, fy=scale,
                             interpolation=cv2.INTER_AREA)
            th, tw = tpl.shape[:2]
            if th >= roi.shape[0] or tw >= roi.shape[1]:
                continue
            res = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
            _, score, _, loc = cv2.minMaxLoc(res)
            if score > best[0]:
                best = (float(score),
                        [int(loc[0] + x0), int(loc[1] + y0), int(tw), int(th)])
        out["score"] = round(best[0], 4)
        out["box"] = best[1]
        out["ok"] = bool(best[1] is not None and best[0] >= TAP_TEXT_THRESHOLD)
        if out["ok"]:
            out["point"] = [best[1][0] + best[1][2] / 2.0,
                            best[1][1] + best[1][3] / 2.0]
        return out


# --------------------------------------------------------------------------
# Analyser
# --------------------------------------------------------------------------

class Analyser:
    def __init__(self, sensitivity=0.5):
        self.markers = load_markers(verbose=True)
        self.gauge = GaugeTracker()
        self.results = ResultsDetector()
        self.sensitivity = sensitivity
        self._last_game = {"detected": False, "score": 0.0, "marker": None, "tier": None,
                           "box": None, "primary_best": 0.0, "secondary_best": 0.0,
                           "scores": {}}
        self._last_game_ts = 0.0
        self._last_gauge_ts = 0.0
        self._game_cache = {}
        self._last_results = {"detected": False, "confidence": 0.0, "text": {},
                              "button": None, "click_box": None, "reason": None}
        self._last_results_ts = 0.0

    def reset(self):
        """Forget per-frame state (used between independent images)."""
        self.gauge = GaugeTracker()
        self._last_game_ts = 0.0
        self._last_gauge_ts = 0.0
        self._game_cache = {}
        self._last_game = {"detected": False, "score": 0.0, "marker": None, "tier": None,
                           "box": None, "primary_best": 0.0, "secondary_best": 0.0,
                           "scores": {}}
        self._last_results = {"detected": False, "confidence": 0.0, "text": {},
                              "button": None, "click_box": None, "reason": None}
        self._last_results_ts = 0.0
        self.last_gauge_debug = {}

    @property
    def game_threshold(self):
        # sensitivity 0 -> strict (0.70), 1 -> permissive (0.60).  The floor is
        # deliberately above what the untouched Roblox home screen scores
        # (~0.51), so no slider position can make it look like the game.
        return 0.70 - 0.10 * float(np.clip(self.sensitivity, 0.0, 1.0))

    def analyse(self, frame_bgr, now=None):
        # `now=0.0` is a valid timestamp (replays start at zero), so only a
        # missing value falls back to the wall clock.
        now = time.time() if now is None else float(now)
        frame = normalise(frame_bgr)
        gray = to_gray(frame)
        # How much bigger Roblox draws its UI on this client (see
        # UI_REFERENCE_HEIGHT); every template match below uses it.
        ui_scale = ui_scale_for(frame_bgr.shape[0])

        # ---- stage 3: game identity (2 Hz; changes only on load/leave)
        if now - self._last_game_ts > 0.40:
            self._last_game = recognise_game(gray, self.markers, cache=self._game_cache,
                                             ui_scale=ui_scale)
            self._last_game_ts = now
        game = dict(self._last_game)
        # user sensitivity only relaxes the *primary* bar; the secondary
        # confirmation rule always applies
        game["detected"] = bool(
            game["primary_best"] >= max(GAME_PRIMARY_WEAK, self.game_threshold)
            or (game["primary_best"] >= GAME_PRIMARY_WEAK
                and game["secondary_best"] >= GAME_SECONDARY_STRONG)
        )

        # ---- stage 4: gauge
        gauge_out = {"detected": False, "score": 0.0, "box": None,
                     "green_zone": False, "green_band": self.gauge.green_band,
                     "bar_detected": False, "bar_t": None, "direction": 0,
                     "speed": 0.0, "opportunity": False, "eta_ms": None,
                     "in_green": False}

        quick = self.gauge.cached_box is not None
        measured = None
        if now - self._last_gauge_ts > (0.03 if quick else 0.30):
            score, box = self.gauge.locate(gray, self.markers, quick=quick,
                                           frame_bgr=frame, ui_scale=ui_scale)
            self._last_gauge_ts = now
            if box is not None and score >= GAUGE_MATCH_THRESHOLD:
                measured = [int(v) for v in box]
                accepted = self.gauge.observe(measured, frame)
                # Seeing the pill at all is not a miss: a frame that measured
                # the gauge must never wipe the candidate while it waits for
                # its second agreeing measurement.
                self.gauge.miss_count = 0
                if accepted is not None:
                    self.gauge.cached_score = score
            else:
                self.gauge.miss_count += 1
            # A locked gauge is dropped after a handful of misses.  A gauge that
            # is still being acquired is given far longer: the moving indicator
            # cuts the pill's outline, so its measurement succeeds on maybe one
            # frame in three, and the "two agreeing measurements" rule needs two
            # of them.  Wiping the pending candidate between them made the gauge
            # undetectable on the throw screen entirely.
            acquire_patience = 24 if self.gauge.cached_box is None else self.gauge.MISS_UNLOCK
            if self.gauge.miss_count >= acquire_patience:
                self.gauge.cached_box = None
                self.gauge.cached_score = 0.0
                self.gauge.green_band = None
                self.gauge.stable = False
                self.gauge.pending_box = None
                self.gauge.change_box = None
                self.gauge.change_count = 0
                self.gauge.reset()

        gauge_out["score"] = round(self.gauge.cached_score, 4)
        gauge_out["measured_box"] = measured
        gauge_out["stable"] = bool(self.gauge.stable and self.gauge.cached_box is not None)
        gauge_out["reject"] = self.gauge.reject_reason
        if self.gauge.cached_box is not None:
            box = self.gauge.cached_box
            gauge_out["detected"] = True
            gauge_out["box"] = list(box)
            gauge_out["green_band"] = self.gauge.green_band
            gauge_out["green_zone"] = self.gauge.green_band is not None
            if self.gauge.green_band:
                t0, t1 = self.gauge.green_band
                gauge_out["green_band_px"] = [int(round(box[1] + t0 * box[3])),
                                              int(round(box[1] + t1 * box[3]))]

            bar = self.gauge.find_bar(frame, box)
            if bar is not None:
                self.gauge.bar_misses = 0
                self.gauge.update_motion(bar["t"], now)
                gauge_out["bar_detected"] = True
                gauge_out["bar_t"] = round(bar["t"], 4)
                gauge_out["bar_px"] = int(bar["y"])
                gauge_out["direction"] = self.gauge.direction
                gauge_out["speed"] = round(self.gauge.speed, 4)

                band = self.gauge.green_band
                if band:
                    t0, t1 = band
                    gauge_out["in_green"] = bool(t0 <= bar["t"] <= t1)
                    if self.gauge.direction == 1:
                        eta = None
                        if bar["t"] > t1 and self.gauge.speed > 0.02:
                            eta = (bar["t"] - t1) / self.gauge.speed
                            gauge_out["eta_ms"] = int(round(eta * 1000))
                        if gauge_out["stable"] and (
                                gauge_out["in_green"] or
                                (eta is not None and eta <= 0.20)):
                            gauge_out["opportunity"] = True
            else:
                # A single frame without the bar (glow, the bar crossing the
                # outline) must not erase the motion history: direction and
                # speed need several samples in a row.
                self.gauge.bar_misses += 1
                if self.gauge.bar_misses >= 4:
                    self.gauge.reset()

        # ---- stage 5: post-throw results screen (2 Hz; modal)
        if now - self._last_results_ts > 0.35:
            self._last_results = self.results.detect(gray, frame, ui_scale=ui_scale)
            self._last_results_ts = now
        results = dict(self._last_results)

        # ---- per-frame log of everything the timing depends on
        self.last_gauge_debug = {
            "ts": round(float(now), 4),
            "detected": bool(gauge_out["detected"]),
            "stable": bool(gauge_out["stable"]),
            "box": gauge_out["box"],
            "measured_box": gauge_out["measured_box"],
            "w": gauge_out["box"][2] if gauge_out["box"] else None,
            "h": gauge_out["box"][3] if gauge_out["box"] else None,
            "green_band": gauge_out["green_band"],
            "green_band_px": gauge_out.get("green_band_px"),
            "bar_t": gauge_out["bar_t"],
            "bar_px": gauge_out.get("bar_px"),
            "direction": gauge_out["direction"],
            "speed": gauge_out["speed"],
            "in_green": gauge_out["in_green"],
            "eta_ms": gauge_out["eta_ms"],
            "opportunity": gauge_out["opportunity"],
            "reject": gauge_out["reject"],
            "game": bool(game["detected"]),
            "results": bool(results.get("detected")),
        }

        return {"game": game, "gauge": gauge_out, "results": results,
                "frame": frame, "gauge_debug": self.last_gauge_debug,
                "ui_scale": ui_scale}


# --------------------------------------------------------------------------
# Screen capture
# --------------------------------------------------------------------------

def _blank(frame):
    """True if a capture is empty/uniform (PrintWindow gave nothing)."""
    return frame is None or frame.size == 0 or float(frame.std()) < 3.0


class ScreenCapture:
    """Capture the Roblox window itself, not the screen area it happens to cover.

    Grabbing the window rectangle off the desktop (mss) returns whatever window
    is on top, so a single browser over the game silently produced "the game is
    not on screen".  PrintWindow renders the window's own content even while it
    is covered; mss stays as a fallback for drivers that refuse to render.
    """

    def __init__(self):
        self._sct = None
        self.last_method = None
        self.last_printwindow_ret = None

    def grab_target(self, hwnd, allow_screen_fallback=True):
        """Capture the window's *client area*; -> (frame, client_rect, err).

        Game pixels only: no title bar, no borders.  The client rectangle is
        returned alongside the frame so a detected pixel can be mapped to a
        screen point exactly (and so clicks can be expressed client-relative).

        Order of methods:
          1. PrintWindow(PW_CLIENTONLY|PW_RENDERFULLCONTENT) sized to the client
          2. PrintWindow(full window) cropped by the measured chrome offset
          3. desktop grab of the client rect, only when no lock is held
        """
        rect = client_rect_screen(hwnd)
        if rect is None:
            return None, None, "cannot read the client area"
        left, top, w, h = rect
        if w < 64 or h < 64:
            return None, rect, "client area is too small (%dx%d)" % (w, h)

        frame, err = self._print_window_client(hwnd, w, h)
        if not _blank(frame):
            self.last_method = "printwindow-client"
            return frame, rect, None

        win_rect = window_rect_of(hwnd)
        if win_rect is not None:
            wleft, wtop, ww, wh = win_rect
            wframe, werr = self._print_window(hwnd, win_rect)
            if not _blank(wframe):
                ox, oy = left - wleft, top - wtop
                crop = wframe[oy:oy + h, ox:ox + w]
                if crop.shape[0] == h and crop.shape[1] == w and not _blank(crop):
                    self.last_method = "printwindow-crop"
                    return crop, rect, None
            err = err or werr

        if not allow_screen_fallback:
            return None, rect, err or "PrintWindow returned an empty image"
        frame2, err2 = self._screen_region(rect)
        if not _blank(frame2):
            self.last_method = "screen"
            return frame2, rect, None
        return None, rect, err or err2 or "capture returned an empty image"

    def grab_window(self, hwnd, rect, allow_screen_fallback=True):
        """Capture `hwnd` itself.  The desktop region is never the target.

        `allow_screen_fallback=False` is used while a window is locked: a
        screen grab of the window rectangle would return whatever application
        is on top of it, so a locked capture either comes from PrintWindow or
        reports a failure.
        """
        frame, err = self._print_window(hwnd, rect)
        if not _blank(frame):
            self.last_method = "printwindow"
            return frame, None
        if not allow_screen_fallback:
            return None, (err or "PrintWindow returned an empty image")
        frame2, err2 = self._screen_region(rect)
        if not _blank(frame2):
            self.last_method = "screen"
            return frame2, None
        return None, err or err2 or "capture returned an empty image"

    def _print_window_client(self, hwnd, w, h):
        """PrintWindow with PW_CLIENTONLY|PW_RENDERFULLCONTENT (flag 3)."""
        if win32gui is None or win32ui is None:
            return None, "pywin32 is not installed"
        hwnd_dc = mfc_dc = save_dc = bmp = None
        try:
            hwnd_dc = win32gui.GetWindowDC(hwnd)
            mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
            save_dc = mfc_dc.CreateCompatibleDC()
            bmp = win32ui.CreateBitmap()
            bmp.CreateCompatibleBitmap(mfc_dc, w, h)
            save_dc.SelectObject(bmp)
            ret = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 3)
            self.last_printwindow_ret = int(ret)
            raw = bmp.GetBitmapBits(True)
            frame = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4)
            return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR), None
        except Exception as exc:
            return None, "PrintWindow(client) failed: %s" % exc
        finally:
            try:
                if bmp is not None:
                    win32gui.DeleteObject(bmp.GetHandle())
            except Exception:
                pass
            for dc in (save_dc, mfc_dc):
                try:
                    if dc is not None:
                        dc.DeleteDC()
                except Exception:
                    pass
            try:
                if hwnd_dc is not None:
                    win32gui.ReleaseDC(hwnd, hwnd_dc)
            except Exception:
                pass

    def _print_window(self, hwnd, rect):
        if win32gui is None or win32ui is None:
            return None, "pywin32 is not installed"
        _, _, w, h = rect
        if w < 64 or h < 64:
            return None, "window too small to capture (%dx%d)" % (w, h)
        hwnd_dc = mfc_dc = save_dc = bmp = None
        try:
            hwnd_dc = win32gui.GetWindowDC(hwnd)
            mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
            save_dc = mfc_dc.CreateCompatibleDC()
            bmp = win32ui.CreateBitmap()
            bmp.CreateCompatibleBitmap(mfc_dc, w, h)
            save_dc.SelectObject(bmp)
            # 2 == PW_RENDERFULLCONTENT: required for DirectX/Chromium windows
            ret = ctypes.windll.user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), 2)
            self.last_printwindow_ret = int(ret)
            raw = bmp.GetBitmapBits(True)
            frame = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4)
            return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR), None
        except Exception as exc:
            return None, "PrintWindow failed: %s" % exc
        finally:
            try:
                if bmp is not None:
                    win32gui.DeleteObject(bmp.GetHandle())
            except Exception:
                pass
            for dc in (save_dc, mfc_dc):
                try:
                    if dc is not None:
                        dc.DeleteDC()
                except Exception:
                    pass
            try:
                if hwnd_dc is not None:
                    win32gui.ReleaseDC(hwnd, hwnd_dc)
            except Exception:
                pass

    def _screen_region(self, rect):
        if mss is None:
            return None, "mss is not installed"
        left, top, w, h = rect
        if w < 64 or h < 64:
            return None, "window too small to capture (%dx%d)" % (w, h)
        try:
            if self._sct is None:
                self._sct = mss.MSS() if hasattr(mss, "MSS") else mss.mss()
            raw = np.array(self._sct.grab({"left": int(left), "top": int(top),
                                           "width": int(w), "height": int(h)}))
            if raw.size == 0:
                return None, "screen capture returned no pixels"
            if raw.ndim == 3 and raw.shape[2] == 4:
                return cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR), None
            return raw, None
        except Exception as exc:
            return None, "screen capture failed: %s" % exc

    def grab(self, rect):
        return self._screen_region(rect)


# --------------------------------------------------------------------------
# Stage 6: automation cycle (throw -> results -> throw again)
# --------------------------------------------------------------------------

class Automation:
    """State machine that turns detection into at most one click per event.

    Every click is gated on positive, recent evidence and is one-shot: a state
    change is required before another click can happen, so a results screen or
    gauge that stays on screen for seconds can never be clicked twice.
    """

    def __init__(self, clicker, clock=None):
        self.clicker = clicker
        self.clock = clock or time.time
        self.results_detector = ResultsDetector()
        self.tap_detector = TapDetector()
        self.state = AutoState.STOPPED
        self.state_since = self.clock()
        self.error = None
        self.window_handle = None
        self.window_rect = None

        self.armed = False
        self.ui_scale = 1.0
        self._gauge_seen_at = None
        self._results_seen_at = None
        self._results_gone_at = None
        self._last_throw_click = 0.0
        self._last_results_click = 0.0
        self._thrown_this_gauge = False
        self._game_lost_since = None
        self._results_frames = 0

        # counters for the report
        self.throws = 0
        self.results_clicked = 0
        self.duplicate_blocked = 0
        self.low_confidence_blocked = 0
        self.click_errors = 0
        self.focus_waits = 0
        self.last_click_latency_ms = None
        self.last_throw_at = None
        self.last_action = None
        self._foreground_since = None
        self._results_retries = 0
        self.recoveries = 0
        self._event_seq = 0
        # clicking a modal that ignores input must back off, never spam
        self._results_backoff = 0.0
        self._results_block_until = 0.0
        self._last_tap_click = 0.0
        self._tap_clicks = 0
        self._tap_fallback_used = False
        # every transition is kept so the report shows the whole loop
        self.events = deque(maxlen=600)

    # -- lifecycle ----------------------------------------------------
    def start(self):
        self.armed = True
        self.error = None
        self._gauge_seen_at = None
        self._results_seen_at = None
        self._results_gone_at = None
        self._thrown_this_gauge = False
        self._last_throw_click = 0.0
        self._last_results_click = 0.0
        self._set(AutoState.WAITING_FOR_GAUGE)

    def stop(self):
        # Stop issuing clicks immediately; pending deadlines are dropped with
        # the state change and nothing is left queued anywhere.
        self.armed = False
        self._set(AutoState.STOPPED)

    def _set(self, state, error=None):
        if state != self.state or error:
            self._event_seq += 1
            self.events.append({
                "seq": self._event_seq,
                "ts": round(self.clock(), 3),
                "from": self.state.value,
                "to": state.value,
                "error": error,
                "throws": self.throws,
                "results_clicked": self.results_clicked,
            })
        if state != self.state:
            self._tap_fallback_used = False
        self.state = state
        self.state_since = self.clock()
        self.error = error

    def _recover(self, reason):
        """Drop every observation and wait for fresh evidence.

        A missing gauge, a late results screen or a refused click never ends
        the run: the loop re-arms and continues as soon as the game shows a
        valid screen again.  Nothing is clicked without a fresh detection.
        """
        self.recoveries += 1
        if "not accepted" in (reason or "") or "not clicked" in (reason or ""):
            self._results_backoff = min(8.0, max(2.0, self._results_backoff * 2.0))
            self._results_block_until = self.clock() + self._results_backoff
        self._gauge_seen_at = None
        self._results_seen_at = None
        self._results_gone_at = None
        self._results_frames = 0
        self._game_lost_since = None
        self._thrown_this_gauge = False
        self._set(AutoState.WAITING_FOR_GAUGE, reason)

    def _age(self):
        return self.clock() - self.state_since

    # -- helpers ------------------------------------------------------
    def _click_lead_s(self):
        """Seconds from this decision until the mouse button goes down."""
        if self.last_click_latency_ms:
            return min(0.30, max(0.045, self.last_click_latency_ms / 1000.0))
        return 0.045

    def _click_gauge(self, gauge, tap, frame):
        """Press TAP TO THROW at the +20 moment.

        The detected TAP TO THROW! label is the control that throws, so the
        press goes to its centre; the gauge itself is only the power readout.
        """
        now = self.clock()
        if now - self._last_throw_click < THROW_COOLDOWN_S:
            self.duplicate_blocked += 1
            return False
        if self._thrown_this_gauge:
            self.duplicate_blocked += 1
            return False
        box = gauge.get("box")
        if not box:
            self.low_confidence_blocked += 1
            return False
        if gauge.get("stable") is False:
            # the gauge's own geometry is still settling: any coordinate taken
            # from it could be wrong, so this opportunity is skipped entirely
            self.low_confidence_blocked += 1
            return False
        tx, ty, tw, th = box
        if tap:
            tx, ty, tw, th = tap
        sx, sy = self._to_screen(tx + tw / 2.0, ty + th / 2.0, frame.shape)
        t0 = self.clock()
        # fast=True keeps the press within a few milliseconds of this decision;
        # the indicator does not wait for the cursor to be positioned.
        ok, err = self.clicker.click_screen(sx, sy, hwnd=self.window_handle, fast=True)
        self.last_click_latency_ms = int(round((self.clock() - t0) * 1000))
        if not ok:
            self.click_errors += 1
            self._set(AutoState.ERROR, "throw click failed: %s" % err)
            return False
        self._last_throw_click = self.clock()
        self.last_throw_at = self._last_throw_click
        self._thrown_this_gauge = True
        self.throws += 1
        self.last_action = {
            "kind": "throw",
            "gauge_box": [int(v) for v in box],
            "expected": "gauge disappears and the results screen appears",
            "confirmed": False,
            "observed": None,
            "sent_at": round(self._last_throw_click, 3),
            "click": getattr(self.clicker, "last_record", None),
        }
        return True

    def _tap_label(self, frame):
        """Box of the throw screen's label, only once two frames agree."""
        if frame is None:
            return None
        hit = self.tap_detector.detect(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY),
                                       ui_scale=getattr(self, "ui_scale", 1.0))
        if not hit.get("ok"):
            self._tap_streak = 0
            return None
        self._tap_streak = getattr(self, "_tap_streak", 0) + 1
        return hit["box"] if self._tap_streak >= 2 else None

    def _click_tap(self, tap, frame):
        """Press the TAP TO THROW control so the power gauge appears."""
        now = self.clock()
        self._last_tap_click = now
        self._tap_clicks += 1
        tx, ty, tw, th = tap
        sx, sy = self._to_screen(tx + tw / 2.0, ty + th / 2.0, frame.shape)
        ok, err = self.clicker.click_screen(sx, sy, hwnd=self.window_handle)
        self.last_action = {
            "kind": "tap_to_throw",
            "tap_box": [int(tx), int(ty), int(tw), int(th)],
            "expected": "the power gauge appears",
            "confirmed": False,
            "observed": None,
            "sent_at": round(now, 3),
            "click": getattr(self.clicker, "last_record", None),
        }
        if not ok:
            self.click_errors += 1
            self.last_action["error"] = err
        return ok

    def _click_throw_again(self, results, frame, gauge):
        now = self.clock()
        if now - self._last_results_click < RESULTS_CLICK_COOLDOWN_S:
            self.duplicate_blocked += 1
            return False
        if self._results_frames < 2:
            # one frame of evidence is never enough to click
            self.low_confidence_blocked += 1
            return False
        if gauge.get("detected"):
            # a gauge on screen means this is not the results screen
            self.low_confidence_blocked += 1
            return False
        # Read the label again on this very frame.  The analyser caches its
        # verdict for a third of a second and the modal animates, so a cached box
        # can point at where the button was rather than where it is.  Only a
        # confident read of the words "THROW AGAIN" leads to a press.
        try:
            fresh = self.results_detector.detect(
                cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), frame,
                ui_scale=getattr(self, "ui_scale", 1.0))
        except Exception as exc:
            fresh = {"detected": False, "reason": "detector error: %s" % exc}
        if not fresh.get("detected") or not fresh.get("click_box"):
            # No confident label: wait and look again.  Nothing is guessed and
            # no other button on the screen is ever a candidate.
            self.low_confidence_blocked += 1
            self._results_note = fresh.get("reason") or "no THROW AGAIN text"
            return False
        if float(fresh.get("confidence", 0.0)) < MIN_RESULT_CONFIDENCE:
            self.low_confidence_blocked += 1
            self._results_note = "label confidence %.3f below %.2f" % (
                float(fresh.get("confidence", 0.0)), MIN_RESULT_CONFIDENCE)
            return False
        box = [int(v) for v in fresh["click_box"]]
        # The press goes to the centre of the button the label sits in, never to
        # a bare colour blob: the box is built around the text and validated.
        cx = int(box[0] + box[2] / 2.0)
        cy = int(box[1] + box[3] / 2.0)
        sx, sy = self._to_screen(cx, cy, frame.shape)
        ok, err = self.clicker.click_screen(sx, sy, hwnd=self.window_handle,
                                            hold_s=RESULTS_CLICK_HOLD_S)
        if not ok:
            self.click_errors += 1
            self._set(AutoState.ERROR, "THROW AGAIN click failed: %s" % err)
            return False
        self._last_results_click = self.clock()
        self.results_clicked += 1
        self.last_action = {
            "kind": "throw_again",
            "button_box": box,
            "text_box": [int(v) for v in (fresh.get("text") or {}).get("box") or []],
            "text_score": round(float(fresh.get("confidence", 0.0)), 4),
            "expected": "results screen disappears and the next gauge appears",
            "confirmed": False,
            "observed": None,
            "sent_at": round(self._last_results_click, 3),
            "click": getattr(self.clicker, "last_record", None),
        }
        return True

    def _mark_confirmed(self, evidence):
        """Record that the game actually reacted to the last input."""
        if self.last_action is not None and not self.last_action.get("confirmed"):
            self.last_action["confirmed"] = True
            self.last_action["observed"] = evidence

    def _to_screen(self, x_canon, y_canon, frame_shape):
        """Canonical frame pixels (720 px tall) -> screen coordinates."""
        ch = float(frame_shape[0])
        cw = float(frame_shape[1])
        left, top, w, h = self.window_rect or (0, 0, int(cw), int(ch))
        sx = left + (x_canon / max(1e-6, cw)) * w
        sy = top + (y_canon / max(1e-6, ch)) * h
        return sx, sy

    # -- main step ----------------------------------------------------
    def update(self, game_ok, game, gauge, results, frame, window_handle, window_rect,
               foreground_ok=True, ui_scale=1.0):
        if not self.armed:
            return
        self.window_handle = window_handle
        self.window_rect = window_rect
        self.ui_scale = float(ui_scale or 1.0)
        now = self.clock()

        # Input safety: a click only ever goes to the locked Roblox window, so
        # automation must pause the moment another application has the
        # foreground.  Nothing is clicked, and no focus is stolen.
        if not foreground_ok:
            # Windows swallows the click that activates a window, so a focus
            # change always restarts the settle timer.
            self._foreground_since = None
            if self.state not in (AutoState.ERROR, AutoState.STOPPED,
                                  AutoState.WAITING_FOR_FOCUS):
                self.focus_waits += 1
                self._set(AutoState.WAITING_FOR_FOCUS)
            return
        if self._foreground_since is None:
            self._foreground_since = now
        if self.state == AutoState.WAITING_FOR_FOCUS:
            # Resume only on fresh evidence: drop everything observed while
            # another window was in front, and re-arm from the gauge.
            self._gauge_seen_at = None
            self._results_seen_at = None
            self._results_gone_at = None
            self._results_frames = 0
            self._thrown_this_gauge = False
            self._set(AutoState.WAITING_FOR_GAUGE)
            return

        gauge_visible = bool(gauge.get("detected")) and \
            float(gauge.get("score", 0.0)) >= MIN_THROW_CONFIDENCE
        results_visible = bool(results.get("detected"))

        if gauge_visible:
            if self._gauge_seen_at is None:
                self._gauge_seen_at = now
        else:
            self._gauge_seen_at = None
        if results_visible:
            if self._results_seen_at is None:
                self._results_seen_at = now
            self._results_gone_at = None
            self._results_frames += 1
        else:
            self._results_seen_at = None
            # stamp only the moment results disappear: the "wait" deadline must
            # not be pushed forward on every frame that they stay away
            if self._results_gone_at is None:
                self._results_gone_at = now
            self._results_frames = 0

        # The press is only counted as accepted when the label it was aimed at
        # is no longer on screen: that is the results modal actually closing.
        if not results_visible and self.last_action is not None \
                and self.last_action.get("kind") == "throw_again" \
                and not self.last_action.get("confirmed"):
            self._mark_confirmed("THROW AGAIN text is no longer on screen")

        # Game recognition can dip for a frame or two (open menus, motion
        # blur).  Only a sustained loss stops the cycle; nothing is clicked
        # while recognition is down because every click below needs fresh
        # gauge/results evidence from the same frame.
        # A results screen replaces most of the game's HUD, so recognition can
        # dip exactly when THROW AGAIN has to be clicked.  The results layout is
        # itself positive evidence that we are still in this game.
        if game_ok or results_visible or gauge_visible:
            self._game_lost_since = None
        else:
            if self._game_lost_since is None:
                self._game_lost_since = now
            if now - self._game_lost_since > GAME_LOST_GRACE_S:
                # Recoverable: loading screens and reward animations hide every
                # marker for a while.  Nothing can be clicked without fresh
                # gauge evidence, so the cycle simply re-arms.
                self._recover("Throw a Seed is not recognised right now")
                return

        state = self.state

        if state == AutoState.WAITING_FOR_GAUGE:
            # Only the "TAP TO THROW!" text locates the press.  The old
            # template hint matched unrelated UI and sent clicks to the middle
            # of the screen.
            tap = self._tap_label(frame)
            settled = self._foreground_since is not None and \
                now - self._foreground_since >= FOREGROUND_SETTLE_S
            # The throw screen shows TAP TO THROW! and the moving power gauge at
            # the same time, and the label is the control that throws.  Pressing
            # it as soon as it appears throws with no power and skips +20, so
            # the tap is only a fallback: once per state entry, and only after
            # the gauge has genuinely failed to show up.
            if not gauge_visible and tap and settled and \
                    not self._tap_fallback_used and \
                    self._age() > TAP_FALLBACK_S and self._tap_clicks < 60:
                self._tap_fallback_used = True
                self._click_tap(tap, frame)
                return
            if gauge_visible and now - self._gauge_seen_at >= GAUGE_APPEAR_S:
                self._thrown_this_gauge = False
                self._results_retries = 0
                self._results_backoff = 0.0
                self._results_block_until = 0.0
                self._set(AutoState.TRACKING_POWER)
            elif results_visible:
                # a results screen left over from before we started
                self._set(AutoState.RESULTS_DETECTED)
            return

        if state == AutoState.TRACKING_POWER:
            if not gauge_visible:
                if results_visible:
                    self._set(AutoState.RESULTS_DETECTED)
                elif self._gauge_seen_at is None and self._age() > THROW_ARM_TIMEOUT_S:
                    self._set(AutoState.WAITING_FOR_GAUGE)
                return
            if gauge.get("bar_detected") and gauge.get("green_zone") and \
                    gauge.get("direction") == 1:
                self._set(AutoState.OPTIMAL_TIMING)
            return

        if state == AutoState.OPTIMAL_TIMING:
            if not gauge_visible:
                self._set(AutoState.RESULTS_DETECTED if results_visible else AutoState.WAITING_FOR_GAUGE)
                return
            # +20 is the uppermost cap of the gauge, so the press is timed to
            # land while the indicator is at the top -- not merely while it is
            # somewhere in the green.  The indicator is still moving when the
            # decision is made, so its position is projected forward by the
            # time the mouse button actually goes down.
            t = gauge.get("bar_t")
            if t is not None and gauge.get("direction") == 1 and gauge.get("stable"):
                speed = float(gauge.get("speed") or 0.0)
                predicted = float(t) - speed * self._click_lead_s()
                if predicted <= PLUS20_TOP_T and float(t) >= -0.03:
                    if self._click_gauge(gauge, self._tap_label(frame), frame):
                        self._set(AutoState.THROW_ACTION)
            return

        if state == AutoState.THROW_ACTION:
            # one click has gone out; wait for the gauge to start disappearing.
            # Nothing is clicked again: an unconfirmed throw is reported by the
            # results timeout instead of being retried.
            if not gauge_visible:
                self._mark_confirmed("gauge disappeared")
                self._set(AutoState.WAITING_FOR_RESULTS)
            elif self._age() > 3.0:
                self._set(AutoState.WAITING_FOR_RESULTS)
            return

        if state == AutoState.WAITING_FOR_RESULTS:
            if results_visible:
                self._mark_confirmed("results screen appeared")
                self._set(AutoState.RESULTS_DETECTED)
            elif gauge_visible and self._age() > 2.5:
                # gauge came back without a results screen: allow another throw
                self._thrown_this_gauge = False
                self._set(AutoState.TRACKING_POWER)
            elif self._age() > RESULT_TIMEOUT_S:
                self._recover("results screen did not appear")
            return

        if state == AutoState.RESULTS_DETECTED:
            if not results_visible:
                self._set(AutoState.WAITING_FOR_NEXT_GAUGE)
            elif self._age() >= RESULTS_ARM_S and self._results_frames >= 2 \
                    and now >= self._results_block_until:
                # The results modal animates in and swallows clicks while it is
                # still appearing, so the button is only pressed once the screen
                # has been steadily visible for a moment.
                self._set(AutoState.CLICKING_THROW_AGAIN)
            return

        if state == AutoState.CLICKING_THROW_AGAIN:
            if self._click_throw_again(results, frame, gauge):
                self._set(AutoState.WAITING_FOR_NEXT_GAUGE)
            elif self.state == AutoState.CLICKING_THROW_AGAIN and self._age() > 1.5:
                note = getattr(self, "_results_note", None)
                self._results_note = None
                self._recover(note or self.error or "THROW AGAIN was not clicked")
            return

        if state == AutoState.WAITING_FOR_NEXT_GAUGE:
            tap = self._tap_label(frame)
            if not results_visible and tap and self._age() > RESULTS_DISAPPEAR_S:
                # The results modal really closed and the throw screen is back.
                # Press it now so the next gauge appears immediately instead of
                # idling until the "next gauge" deadline.
                self._mark_confirmed("results closed; throw screen is back")
                self._set(AutoState.WAITING_FOR_GAUGE)
                return
            if results_visible and self._age() > RESULTS_CONFIRM_S:
                # The click went out but the modal never moved.  One retry is
                # allowed after the cooldown, then the loop re-arms instead of
                # hammering the same button.
                if self._results_retries < 1:
                    self._results_retries += 1
                    self._results_gone_at = None
                    self._set(AutoState.RESULTS_DETECTED,
                              "THROW AGAIN not accepted yet; retrying once")
                else:
                    self._recover("THROW AGAIN was not accepted by the game")
                return
            gone_long_enough = self._results_gone_at is not None and \
                now - self._results_gone_at >= RESULTS_DISAPPEAR_S
            if gone_long_enough and gauge_visible:
                self._mark_confirmed("next gauge appeared")
                self._thrown_this_gauge = False
                self._results_seen_at = None
                self._set(AutoState.TRACKING_POWER)
            elif self._age() > NEXT_GAUGE_TIMEOUT_S:
                self._recover("next power gauge did not appear")
            return

        if state == AutoState.ERROR:
            # stay latched until the user restarts; no clicks in ERROR
            return

    def snapshot(self):
        return {
            "state": self.state.value,
            "state_age_ms": int(round(self._age() * 1000)),
            "error": self.error,
            "throws": self.throws,
            "results_clicked": self.results_clicked,
            "duplicate_blocked": self.duplicate_blocked,
            "low_confidence_blocked": self.low_confidence_blocked,
            "click_errors": self.click_errors,
            "focus_waits": self.focus_waits,
            "paused": self.state == AutoState.WAITING_FOR_FOCUS,
            "recoveries": self.recoveries,
            "results_note": getattr(self, "_results_note", None),
            "events": list(self.events)[-25:],
            "click_latency_ms": self.last_click_latency_ms,
            "last_action": self.last_action,
        }


# --------------------------------------------------------------------------
# Live loop
# --------------------------------------------------------------------------

class App:
    def __init__(self, sensitivity=0.5, debug_dir=None, allow_click=True):
        self.analyser = Analyser(sensitivity=sensitivity)
        self.capture = ScreenCapture()
        self.clicker = Clicker()
        self.clicker.enabled = bool(allow_click)
        self.clicker.dry_run = not allow_click
        self.automation = Automation(self.clicker)
        self.debug_dir = debug_dir
        self.monitoring = False
        self.running = True
        self._cmd_queue = deque()
        self._cmd_lock = threading.Lock()
        self._last_proc_poll = 0.0
        self._roblox_procs = []
        self._fps_ema = 0.0
        self._last_frame_ts = 0.0
        self._debug_index = 0
        self._last_window = None
        self._transitions_written = 0
        self.lock = WindowLock()

    def _read_stdin(self):
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                cmd = json.loads(line)
            except Exception:
                continue
            with self._cmd_lock:
                self._cmd_queue.append(cmd)
            if cmd.get("action") == "quit":
                self.running = False
                break

    def _apply_commands(self):
        with self._cmd_lock:
            cmds = list(self._cmd_queue)
            self._cmd_queue.clear()
        for cmd in cmds:
            action = cmd.get("action")
            if action == "set_sensitivity":
                try:
                    self.analyser.sensitivity = float(cmd.get("value", 0.5))
                except (TypeError, ValueError):
                    pass
            elif action == "start_monitoring":
                self.monitoring = True
                self.automation.start()
            elif action == "stop":
                self.monitoring = False
                self.automation.stop()
            elif action == "reset_error":
                self.automation.error = None
                if self.monitoring:
                    self.automation.start()
                else:
                    self.automation.stop()
            elif action == "lock_window":
                # Lock the Roblox window that is detected right now.  A lost
                # lock never relocks here: that needs confirm_relock.
                if not self.lock.active and not self.lock.lost:
                    win = self._current_roblox_window()
                    if win is not None:
                        self.lock.lock(win)
                        self.monitoring = False
                        self.automation.stop()
            elif action == "unlock_window":
                self.lock.unlock()
                self.monitoring = False
                self.automation.stop()
            elif action == "confirm_relock":
                # Explicit user confirmation to follow the window that exists
                # now, after the previously locked one disappeared.
                if self.lock.lost:
                    win = self._current_roblox_window()
                    if win is not None:
                        self.lock.lock(win)
                        self.monitoring = False
                        self.automation.stop()
            elif action == "click_test":
                # explicit calibration click at the centre of the Roblox window
                w = self._last_window
                if w:
                    rect = client_rect_screen(w["handle"]) or w["rect"]
                    left, top, ww, hh = rect
                    self.clicker.click_screen(left + ww / 2.0, top + hh / 2.0,
                                              hwnd=w["handle"], require_foreground=True)
            elif action == "quit":
                self.running = False

    def _current_roblox_window(self):
        pids = [p for p, _ in self._roblox_procs]
        if not pids:
            self._roblox_procs = find_roblox_processes()
            pids = [p for p, _ in self._roblox_procs]
        if not pids:
            return None
        return find_roblox_window(pids)

    def run(self):
        threading.Thread(target=self._read_stdin, daemon=True).start()
        print("detection engine ready (%d reference markers)" % len(self.analyser.markers),
              file=sys.stderr)

        while self.running:
            cycle = time.time()
            self._apply_commands()

            status = {
                "type": "status", "ts": round(cycle, 3),
                "monitoring": self.monitoring,
                "sensitivity": round(self.analyser.sensitivity, 3),
                "roblox_process": False, "roblox_pids": [],
                "window_found": False, "window_state": "not_found",
                "window_rect": None, "window_title": None, "window_handle": None,
                "capture_ok": False, "capture_error": None, "capture_method": None,
                "capture_state": "idle", "capture_verified": False,
                "client_rect": None, "click": None,
                "locked": False, "foreground": False, "input_state": "waiting",
                "automation": "stopped",
                "game_detected": False, "game_score": 0.0, "game_marker": None,
                "game_primary": 0.0, "game_secondary": 0.0,
                "gauge_detected": False, "gauge_score": 0.0,
                "green_zone": False, "bar_detected": False, "bar_t": None,
                "direction": 0, "speed": 0.0, "opportunity": False, "eta_ms": None,
                "results_detected": False, "results_confidence": 0.0,
                "throw_again_score": 0.0, "throw_again_box": None,
                "throw_again_reason": None,
                "fps": round(self._fps_ema, 1), "error": None,
            }
            # the cycle state is reported even when the game is gone, so the
            # UI can always show where automation stands
            status["auto"] = self.automation.snapshot()
            status["lock"] = self.lock.snapshot()
            status["locked"] = bool(self.lock.active)

            # stage 1 - process
            if cycle - self._last_proc_poll > 0.5:
                self._roblox_procs = find_roblox_processes()
                self._last_proc_poll = cycle
            status["roblox_pids"] = [p for p, _ in self._roblox_procs]
            status["roblox_process"] = bool(self._roblox_procs)

            if not status["roblox_process"]:
                status["window_state"] = "not_found"
                status["capture_state"] = "idle"
                if self.lock.active:
                    self.lock.lose("Roblox process exited")
                    status["lock"] = self.lock.snapshot()
                    status["locked"] = False
                if self.monitoring:
                    self.monitoring = False
                    self.automation.stop()
                    status["error"] = "Roblox is not running - automation stopped"
                self._emit(status)
                time.sleep(0.25)
                continue

            # stage 2 - the window.  With a lock, the locked handle is the only
            # window ever captured; without one, the player window is found
            # afresh each cycle.
            win = None
            probe = None
            if self.lock.active or self.lock.lost:
                probe = self.lock.probe()
                status["lock"] = self.lock.snapshot()
                status["locked"] = bool(self.lock.active)
                if probe["state"] == "minimized":
                    status["window_found"] = True
                    status["window_title"] = self.lock.title
                    status["window_handle"] = self.lock.hwnd
                    status["window_state"] = "minimized"
                    status["capture_state"] = "minimized"
                    status["automation"] = "paused" if self.monitoring else "stopped"
                    self._emit(status)
                    time.sleep(0.2)
                    continue
                if not probe["ok"]:
                    status["window_state"] = "lost" if probe["state"] == "lost" else "not_found"
                    status["capture_state"] = "lost" if probe["state"] == "lost" else "idle"
                    if probe["state"] == "lost":
                        if self.monitoring:
                            self.monitoring = False
                            self.automation.stop()
                        status["error"] = (
                            "locked Roblox window is gone (%s) - relock explicitly"
                            % (self.lock.lost_reason or "unknown"))
                    self._emit(status)
                    time.sleep(0.2)
                    continue
                win = {"handle": self.lock.hwnd, "pid": self.lock.pid,
                       "title": self.lock.title, "cls": self.lock.cls,
                       "rect": probe["rect"], "minimized": False}
            else:
                win = find_roblox_window(status["roblox_pids"])
                if win is None:
                    status["window_state"] = "not_found"
                    status["capture_state"] = "idle"
                    if self.monitoring:
                        self.monitoring = False
                        self.automation.stop()
                        status["error"] = "Roblox window not found - automation stopped"
                    self._emit(status)
                    time.sleep(0.15)
                    continue
                if win["minimized"]:
                    status["window_found"] = True
                    status["window_title"] = win["title"]
                    status["window_handle"] = win["handle"]
                    status["window_rect"] = win["rect"]
                    status["window_state"] = "minimized"
                    status["capture_state"] = "minimized"
                    status["automation"] = "paused" if self.monitoring else "stopped"
                    self._emit(status)
                    time.sleep(0.2)
                    continue

            self._last_window = win
            status["window_found"] = True
            status["window_title"] = win["title"]
            status["window_handle"] = win["handle"]
            status["window_rect"] = win["rect"]
            status["window_state"] = "ok"

            # stage 2b - capture the window itself, never the desktop area it
            # happens to cover.  A locked window never falls back to a screen
            # grab, because that could show whatever application is on top.
            frame, client_rect, err = self.capture.grab_target(
                win["handle"], allow_screen_fallback=not self.lock.active)
            status["capture_method"] = self.capture.last_method
            status["client_rect"] = client_rect
            identity_ok, identity_err = window_identity(win["handle"], win.get("pid"))
            if frame is None:
                status["capture_error"] = err
                status["window_state"] = "capture_failed"
                status["capture_state"] = "failed"
                status["automation"] = "paused" if self.monitoring else "stopped"
                self._emit(status)
                time.sleep(0.2)
                continue
            if not identity_ok:
                # The pixels cannot be proven to come from the locked window,
                # so they are discarded and nothing is analysed or clicked.
                status["capture_error"] = identity_err
                status["capture_state"] = "failed"
                if self.lock.active:
                    self.lock.lose(identity_err)
                    if self.monitoring:
                        self.monitoring = False
                        self.automation.stop()
                    status["error"] = "%s - relock explicitly" % identity_err
                status["lock"] = self.lock.snapshot()
                status["locked"] = bool(self.lock.active)
                self._emit(status)
                time.sleep(0.2)
                continue
            status["capture_ok"] = True
            status["capture_verified"] = bool(
                self.capture.last_method in ("printwindow-client", "printwindow-crop")
                and self.capture.last_printwindow_ret not in (None, 0))
            status["capture_state"] = "active" if status["capture_verified"] else "unverified"

            # Input safety: SendInput goes only to the locked window, and only
            # while it is the foreground window.  Automation pauses otherwise.
            fg = Clicker.foreground_hwnd()
            foreground_ok = fg is not None and int(fg) == int(win["handle"])
            status["foreground"] = bool(foreground_ok)
            status["input_state"] = "ready" if foreground_ok else "waiting"

            # stages 3 + 4
            try:
                result = self.analyser.analyse(frame, cycle)
            except Exception as exc:
                status["error"] = "analysis failed: %s" % exc
                self._emit(status)
                time.sleep(0.1)
                continue

            game, gauge = result["game"], result["gauge"]
            results = result["results"]
            gauge_visible = bool(gauge.get("detected"))
            results_visible = bool(results.get("detected"))
            # A visible gauge or results screen is unambiguous Throw a Seed
            # evidence: the HUD marker dips behind the reward modal even though
            # the game is right there.
            recognised = (bool(game["detected"]) or gauge_visible
                          or results_visible
                          or float(game.get("primary_best") or 0.0) >= 0.70)
            if not recognised and self.monitoring:
                status["error"] = "Throw a Seed recognition is weak"
            elif status.get("error") == "Throw a Seed recognition is weak":
                status["error"] = None
            status.update({
                "game_detected": game["detected"],
                "game_score": game["score"],
                "game_marker": game["marker"],
                "game_primary": game["primary_best"],
                "game_secondary": game["secondary_best"],
                "gauge_detected": gauge["detected"],
                "gauge_score": gauge["score"],
                "green_zone": gauge["green_zone"],
                "gauge_stable": gauge.get("stable"),
                "gauge_reject": gauge.get("reject"),
                "green_band_px": gauge.get("green_band_px"),
                "bar_px": gauge.get("bar_px"),
                "bar_detected": gauge["bar_detected"],
                "bar_t": gauge["bar_t"],
                "direction": gauge["direction"],
                "speed": gauge["speed"],
                "opportunity": gauge["opportunity"],
                "eta_ms": gauge["eta_ms"],
                "results_detected": bool(results.get("detected")),
                "results_confidence": float(results.get("confidence") or 0.0),
                "throw_again_score": float((results.get("text") or {}).get("score") or 0.0),
                "throw_again_box": (results.get("button") or None),
                "throw_again_reason": results.get("reason"),
            })

            # stage 6 - automation cycle
            try:
                self.automation.update(
                    game_ok=bool(game["detected"]),
                    game=game,
                    gauge=gauge,
                    results=results,
                    frame=result["frame"],
                    window_handle=win["handle"],
                    window_rect=client_rect or win["rect"],
                    foreground_ok=foreground_ok,
                    ui_scale=result.get("ui_scale", 1.0),
                )
            except Exception as exc:
                self.automation._set(AutoState.ERROR, "automation failed: %s" % exc)
            status["auto"] = self.automation.snapshot()
            status["click"] = self.automation.last_action
            self._log_transitions()
            auto_state = self.automation.state
            status["automation"] = (
                "stopped" if not self.automation.armed else
                "paused" if auto_state in (AutoState.WAITING_FOR_FOCUS,
                                           AutoState.ERROR) else
                "running")
            if self.automation.state == AutoState.ERROR and self.monitoring:
                # latch the failure: no further clicks until the user reacts
                self.monitoring = False
                self.automation.armed = False
                status["error"] = self.automation.error
            status["monitoring"] = self.monitoring

            if self.debug_dir:
                self._write_debug(result["frame"], game, gauge)
                self._log_gauge(result.get("gauge_debug") or {}, gauge, win)

            if self._last_frame_ts:
                dt = max(1e-6, cycle - self._last_frame_ts)
                inst = 1.0 / dt
                self._fps_ema = inst if self._fps_ema == 0 else 0.85 * self._fps_ema + 0.15 * inst
            self._last_frame_ts = cycle
            status["fps"] = round(self._fps_ema, 1)

            self._emit(status)
            # Capture as fast as the machine allows while a throw is being timed;
            # idle states do not need the extra CPU.
            tracking = self.automation.state in (AutoState.TRACKING_POWER,
                                                 AutoState.OPTIMAL_TIMING)
            time.sleep(0.0 if tracking else 0.02)

    def _emit(self, status):
        try:
            sys.stdout.write(json.dumps(status) + "\n")
            sys.stdout.flush()
        except Exception:
            self.running = False

    def _log_transitions(self):
        """Append every new automation transition to the on-disk trace."""
        if not self.debug_dir:
            return
        events = self.automation.events
        new = [e for e in events if e.get("seq", 0) > self._transitions_written]
        if not new:
            return
        try:
            os.makedirs(self.debug_dir, exist_ok=True)
            path = os.path.join(self.debug_dir, "transitions.jsonl")
            with open(path, "a", encoding="utf-8") as f:
                for e in new:
                    f.write(json.dumps(e) + "\n")
            self._transitions_written = new[-1].get("seq", self._transitions_written)
        except Exception:
            pass

    def _log_gauge(self, gdbg, gauge, win):
        """Append one JSON line per frame: geometry, indicator, timing."""
        try:
            os.makedirs(self.debug_dir, exist_ok=True)
            row = dict(gdbg)
            row.update({
                "hwnd": win.get("handle"), "pid": win.get("pid"),
                "client_rect": self.automation.window_rect,
                "click": self.automation.last_action,
                "fps": round(self._fps_ema, 1),
            })
            path = os.path.join(self.debug_dir, "gauge_log.jsonl")
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, default=str) + "\n")
        except Exception as exc:
            print("gauge log failed: %s" % exc, file=sys.stderr)

    def _write_debug(self, frame, game, gauge):
        img = frame.copy()
        if game.get("box"):
            x, y, w, h = [int(v) for v in game["box"]]
            colour = (0, 255, 0) if game["detected"] else (0, 0, 255)
            cv2.rectangle(img, (x, y), (x + w, y + h), colour, 2)
            cv2.putText(img, "%s %.2f" % (game["marker"], game["score"]),
                        (x, max(14, y - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, colour, 1)
        if gauge.get("box"):
            x, y, w, h = [int(v) for v in gauge["box"]]
            cv2.rectangle(img, (x, y), (x + w, y + h), (0, 255, 255), 2)
            band = gauge.get("green_band")
            if band:
                cv2.line(img, (x - 4, int(y + band[0] * h)), (x + w + 4, int(y + band[0] * h)),
                         (255, 0, 0), 1)
                cv2.line(img, (x - 4, int(y + band[1] * h)), (x + w + 4, int(y + band[1] * h)),
                         (255, 0, 0), 1)
            if gauge.get("bar_t") is not None:
                cv2.putText(img, "t=%.2f d=%d" % (gauge["bar_t"], gauge["direction"]),
                            (x + w + 6, int(y + gauge["bar_t"] * h) + 4),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
        try:
            os.makedirs(self.debug_dir, exist_ok=True)
            cv2.imwrite(os.path.join(self.debug_dir, "frame_%06d.png" % self._debug_index), img)
            self._debug_index = (self._debug_index + 1) % 50
        except Exception as exc:
            print("debug write failed: %s" % exc, file=sys.stderr)


# --------------------------------------------------------------------------
# Offline analysis (tests)
# --------------------------------------------------------------------------

def analyse_image(path, analyser):
    frame = cv2.imread(path, cv2.IMREAD_COLOR)
    # (two passes below: a box is only trusted once two measurements agree)
    if frame is None:
        return {"file": os.path.basename(path), "error": "cannot read image"}
    analyser.reset()
    # A gauge box is only trusted once two consecutive measurements agree, so a
    # single still image is analysed twice: the second pass confirms the first.
    analyser.analyse(frame, 1.0)
    result = analyser.analyse(frame, 2.0)
    game, gauge = result["game"], result["gauge"]
    return {
        "file": os.path.basename(path),
        "size": [frame.shape[1], frame.shape[0]],
        "game_detected": game["detected"],
        "game_score": game["score"],
        "game_marker": game["marker"],
        "game_primary": game["primary_best"],
        "game_secondary": game["secondary_best"],
        "gauge_detected": gauge["detected"],
        "gauge_score": gauge["score"],
        "green_zone": gauge["green_zone"],
        "green_band": gauge["green_band"],
        "bar_detected": gauge["bar_detected"],
        "bar_t": gauge["bar_t"],
        "game_scores": game["scores"],
        "error": None,
    }


def main():
    parser = argparse.ArgumentParser(description="Throw a Seed detection engine")
    parser.add_argument("--sensitivity", type=float, default=0.5)
    parser.add_argument("--image", help="analyse one image and exit")
    parser.add_argument("--dir", help="analyse every image in a folder and exit")
    parser.add_argument("--debug-out", help="write annotated frames here while running")
    parser.add_argument("--no-click", action="store_true",
                        help="detect only: never send mouse input")
    parser.add_argument("--parent-pid", type=int, default=0,
                        help="exit when this process disappears (the UI that "
                             "launched us); keeps no orphaned engine running")
    args = parser.parse_args()

    enable_dpi_awareness()
    if args.parent_pid:
        watch_parent(args.parent_pid)

    if args.image or args.dir:
        analyser = Analyser(sensitivity=args.sensitivity)
        paths = [args.image] if args.image else [
            os.path.join(args.dir, n) for n in sorted(os.listdir(args.dir))
            if n.lower().endswith((".png", ".jpg", ".jpeg", ".bmp"))]
        for path in paths:
            print(json.dumps(analyse_image(path, analyser)))
        return 0

    App(sensitivity=args.sensitivity, debug_dir=args.debug_out,
        allow_click=not args.no_click).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
