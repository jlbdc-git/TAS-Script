"""Read-only live diagnosis of the real Roblox Player window.

Sends no input at all.  Answers:
  * which window/pid/class/rect we are talking about
  * whether this process is DPI aware (and what that does to the rects)
  * client-area rect vs window rect (border/title offsets)
  * which capture API actually returns gameplay pixels
  * how client pixels map to screen pixels for SendInput
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import sys
import time

import numpy as np

try:
    import win32gui
    import win32ui
    import win32process
    import win32api
    import win32con
except Exception as exc:  # pragma: no cover
    print("pywin32 import failed:", exc)
    raise

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_diagnostics")
os.makedirs(OUT, exist_ok=True)

REPORT = {}


def say(key, value):
    REPORT[key] = value
    print("%-28s %s" % (key, value))


user32 = ctypes.windll.user32
try:
    shcore = ctypes.windll.shcore
except Exception:
    shcore = None


# ------------------------------------------------------------------ process DPI
def process_dpi():
    info = {}
    try:
        val = ctypes.c_int(0)
        shcore.GetProcessDpiAwareness(None, ctypes.byref(val))
        info["awareness"] = {0: "unaware", 1: "system", 2: "per-monitor"}.get(val.value, val.value)
    except Exception as exc:
        info["awareness"] = "err:%s" % exc
    try:
        user32.SetProcessDPIAware  # exists
        info["has_setprocessdpiaware"] = True
    except Exception:
        info["has_setprocessdpiaware"] = False
    info["GetSystemMetrics(0)"] = int(user32.GetSystemMetrics(0))
    info["GetSystemMetrics(1)"] = int(user32.GetSystemMetrics(1))
    info["SM_CXVIRTUALSCREEN"] = int(user32.GetSystemMetrics(78))
    info["SM_CYVIRTUALSCREEN"] = int(user32.GetSystemMetrics(79))
    info["SM_XVIRTUALSCREEN"] = int(user32.GetSystemMetrics(76))
    info["SM_YVIRTUALSCREEN"] = int(user32.GetSystemMetrics(77))
    info["SM_CMONITORS"] = int(user32.GetSystemMetrics(80))
    return info


print("=" * 70)
print("PROCESS / SCREEN")
print("=" * 70)
dpi = process_dpi()
for k, v in dpi.items():
    say("dpi." + k, v)

# ------------------------------------------------------------------ the window
ROBLOX = {"robloxplayerbeta.exe", "robloxplayerlauncher.exe", "roblox.exe"}
pids = []
import psutil  # noqa: E402
for p in psutil.process_iter(["pid", "name"]):
    try:
        nm = (p.info.get("name") or "").lower()
    except Exception:
        continue
    if nm in ROBLOX:
        pids.append((p.info["pid"], p.info["name"]))
say("roblox_pids", pids)

cands = []


def _cb(hwnd, _):
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid not in {p for p, _ in pids}:
            return True
        cls = win32gui.GetClassName(hwnd)
        title = win32gui.GetWindowText(hwnd)
        rect = win32gui.GetWindowRect(hwnd)
        vis = win32gui.IsWindowVisible(hwnd)
        iconic = win32gui.IsIconic(hwnd)
        client = win32gui.GetClientRect(hwnd)
        dpiw = 0
        try:
            dpiw = int(user32.GetDpiForWindow(hwnd))
        except Exception:
            pass
        cands.append({
            "hwnd": int(hwnd), "pid": int(pid), "cls": cls, "title": title,
            "rect": list(rect), "visible": bool(vis), "minimized": bool(iconic),
            "client": list(client), "dpi": dpiw,
        })
    except Exception:
        pass
    return True


win32gui.EnumWindows(_cb, None)
print()
print("=" * 70)
print("CANDIDATE WINDOWS")
print("=" * 70)
for c in cands:
    print(json.dumps(c, ensure_ascii=False))

if not cands:
    REPORT["result"] = "no roblox window"
    with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as f:
        json.dump(REPORT, f, indent=2, default=str)
    print("\nNO ROBLOX WINDOW FOUND")
    sys.exit(0)

cands.sort(key=lambda c: ((c["cls"].lower() in ("wndsdk", "roblox")), (c["rect"][2] - c["rect"][0]) * (c["rect"][3] - c["rect"][1])), reverse=True)
W = cands[0]
hwnd, pid = W["hwnd"], W["pid"]
say("target_hwnd", hwnd)
say("target_hwnd_hex", hex(hwnd))
say("target_pid", pid)
say("target_class", W["cls"])
say("target_title", W["title"])
say("target_rect", W["rect"])
say("target_client", W["client"])
say("target_dpi_for_window", W["dpi"])
say("target_minimized", W["minimized"])

# geometry: window rect vs client rect vs ClientToScreen
left, top, right, bottom = W["rect"]
cw, ch = W["client"][2], W["client"][3]
say("border_offset_lr", [0 - left + 0, right])
cs_tl = win32gui.ClientToScreen(hwnd, (0, 0))
cs_br = win32gui.ClientToScreen(hwnd, (cw - 1, ch - 1))
say("client_to_screen_topleft", list(cs_tl))
say("client_to_screen_bottomright", list(cs_br))
say("window_rect_w_h", [right - left, bottom - top])
say("client_w_h", [cw, ch])
say("title_bar_h", cs_tl[1] - top)
say("left_border_w", cs_tl[0] - left)
say("right_border_w", right - (cs_br[0] + 1))
say("bottom_border_h", bottom - (cs_br[1] + 1))
try:
    say("foreground_hwnd", int(win32gui.GetForegroundWindow()))
    say("foreground_is_target", int(win32gui.GetForegroundWindow()) == hwnd)
except Exception as exc:
    say("foreground_err", exc)
say("cursor_pos", list(win32gui.GetCursorPos()))

# ------------------------------------------------------------------ captures
def _save(name, frame):
    path = os.path.join(OUT, name)
    if frame is not None and frame.size:
        cv2_ok = True
        try:
            import cv2
            cv2.imwrite(path, frame)
        except Exception:
            cv2_ok = False
        if not cv2_ok:
            try:
                from PIL import Image
                Image.fromarray(frame[:, :, ::-1]).save(path)
            except Exception as exc:
                print("cannot save", name, exc)
                return None
        return path
    return None


def stats(frame):
    if frame is None or frame.size == 0:
        return {"ok": False}
    g = frame[:, :, :3]
    return {
        "ok": True, "shape": list(g.shape),
        "mean": round(float(g.mean()), 2),
        "std": round(float(g.std()), 2),
        "nonblack_pct": round(float((g.max(axis=2) > 16).mean() * 100), 2),
    }


def printwindow(hwnd, w, h, flag):
    hwnd_dc = mfc_dc = save_dc = bmp = None
    try:
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(mfc_dc, w, h)
        save_dc.SelectObject(bmp)
        ret = int(user32.PrintWindow(hwnd, save_dc.GetSafeHdc(), flag))
        raw = bmp.GetBitmapBits(True)
        frame = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4)
        import cv2
        return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR), ret
    except Exception as exc:
        print("printwindow flag %s failed: %s" % (flag, exc))
        return None, -1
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


def bitblt_window(hwnd, w, h):
    hwnd_dc = mfc_dc = save_dc = bmp = None
    try:
        hwnd_dc = win32gui.GetWindowDC(hwnd)
        mfc_dc = win32ui.CreateDCFromHandle(hwnd_dc)
        save_dc = mfc_dc.CreateCompatibleDC()
        bmp = win32ui.CreateBitmap()
        bmp.CreateCompatibleBitmap(mfc_dc, w, h)
        save_dc.SelectObject(bmp)
        ok = save_dc.BitBlt((0, 0), (w, h), mfc_dc, (0, 0), win32con.SRCCOPY | 0x40000000)
        raw = bmp.GetBitmapBits(True)
        frame = np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4)
        import cv2
        return cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR), bool(ok)
    except Exception as exc:
        print("bitblt failed:", exc)
        return None, False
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


print()
print("=" * 70)
print("CAPTURE METHODS  (window rect %dx%d, client %dx%d)" % (right - left, bottom - top, cw, ch))
print("=" * 70)
ww, wh = right - left, bottom - top
caps = {}
for flag in (0, 1, 2, 3):
    frame, ret = printwindow(hwnd, ww, wh, flag)
    caps["printwindow_flag%d" % flag] = dict(stats(frame), ret=ret, path=_save("pw_flag%d.png" % flag, frame))

frame, ok = bitblt_window(hwnd, ww, wh)
caps["bitblt_window_dc"] = dict(stats(frame), ret=ok, path=_save("bitblt_window.png", frame))

# PrintWindow onto the client size (some games only fill client area)
if cw > 0 and ch > 0:
    frame, ret = printwindow(hwnd, cw, ch, 2)
    caps["printwindow_client_flag2"] = dict(stats(frame), ret=ret, path=_save("pw_client_flag2.png", frame))

# desktop grabs
try:
    import mss
    with mss.mss() as sct:
        raw = np.array(sct.grab({"left": left, "top": top, "width": ww, "height": wh}))
        import cv2
        f = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR) if raw.shape[2] == 4 else raw
        caps["mss_window_rect"] = dict(stats(f), path=_save("mss_window.png", f))
        raw = np.array(sct.grab({"left": cs_tl[0], "top": cs_tl[1], "width": cw, "height": ch}))
        f = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR) if raw.shape[2] == 4 else raw
        caps["mss_client_rect"] = dict(stats(f), path=_save("mss_client.png", f))
except Exception as exc:
    caps["mss_error"] = str(exc)

for k, v in caps.items():
    say("capture." + k, v)

# compare PrintWindow flag2 with what is actually on screen
try:
    import cv2
    pw = cv2.imread(os.path.join(OUT, "pw_flag2.png"))
    sc = cv2.imread(os.path.join(OUT, "mss_window.png"))
    if pw is not None and sc is not None and pw.shape == sc.shape:
        diff = float(np.abs(pw.astype(np.int16) - sc.astype(np.int16)).mean())
        say("pw_flag2_vs_screen_meanabsdiff", round(diff, 2))
except Exception as exc:
    say("compare_err", exc)

# ------------------------------------------------------------------ save a copy of the best capture for inspection
with open(os.path.join(OUT, "report.json"), "w", encoding="utf-8") as f:
    json.dump({"report": REPORT, "window": W, "candidates": cands}, f, indent=2, default=str)
print("\nimages + report in", OUT)
