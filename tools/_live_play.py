"""Real Roblox test: one throw click, then one THROW AGAIN click.

Sends at most one click per phase, never retries, and records the complete
input diagnostics for each action.  Nothing is clicked unless the locked
Roblox window is the foreground window.
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import time

import cv2

import cv_module as cm

cm.enable_dpi_awareness()
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "_diagnostics")
os.makedirs(OUT, exist_ok=True)
user32 = ctypes.windll.user32


def focus_window(hwnd):
    """Bring `hwnd` to the foreground and prove it worked."""
    try:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        fg = user32.GetForegroundWindow()
        if fg != hwnd:
            tid_fg = user32.GetWindowThreadProcessId(fg, None)
            tid_me = ctypes.windll.kernel32.GetCurrentThreadId()
            user32.AttachThreadInput(tid_me, tid_fg, True)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.AttachThreadInput(tid_me, tid_fg, False)
        time.sleep(0.35)
    except Exception as exc:
        print("focus error:", exc)
    return int(user32.GetForegroundWindow()) == int(hwnd)


def shot(cap, hwnd):
    frame, rect, err = cap.grab_target(hwnd, allow_screen_fallback=False)
    return frame, rect, err


def analyse_once(an, frame):
    return an.analyse(frame, time.time())


def main():
    procs = cm.find_roblox_processes()
    win = cm.find_roblox_window([p for p, _ in procs])
    if not win:
        print("no roblox window")
        return 1
    hwnd = win["handle"]
    lock = cm.WindowLock()
    lock.lock(win)
    cap = cm.ScreenCapture()
    an = cm.Analyser()
    an.reset()
    clicker = cm.Clicker()
    report = {"window": win, "client": cm.client_rect_screen(hwnd),
              "pid": cm.window_pid(hwnd), "phases": []}

    print("client rect:", report["client"], "pid:", report["pid"])
    print("focus:", focus_window(hwnd), "foreground:", cm.Clicker.foreground_hwnd())

    # ---------- phase 1: locate the gauge ----------
    box = None
    band = None
    for i in range(40):
        frame, rect, err = shot(cap, hwnd)
        if frame is None:
            print("capture failed:", err)
            time.sleep(0.1)
            continue
        res = analyse_once(an, frame)
        ga = res["gauge"]
        if ga.get("detected"):
            box = ga["box"]
            band = ga.get("green_band")
            cv2.imwrite(os.path.join(OUT, "play_gauge.png"), frame)
            print("gauge box", box, "band", band, "bar", ga.get("bar_t"),
                  "dir", ga.get("direction"))
            break
        time.sleep(0.1)
    if box is None:
        print("GAUGE NOT FOUND - cannot test the throw")
        report["error"] = "gauge not found"
        with open(os.path.join(OUT, "play_report.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
        return 2

    # ---------- phase 2: one throw click at the pill centre ----------
    frame, rect, err = shot(cap, hwnd)
    res = analyse_once(an, frame)
    ga = res["gauge"]
    if not ga.get("detected"):
        print("gauge lost before clicking")
        return 3
    gx, gy, gw, gh = [int(v) for v in ga["box"]]
    cx_canon, cy_canon = gx + gw / 2.0, gy + gh / 2.0
    ch, cw = frame.shape[:2]
    left, top, cw_screen, ch_screen = rect
    sx = left + cx_canon / float(cw) * cw_screen
    sy = top + cy_canon / float(ch) * ch_screen
    fg = cm.Clicker.foreground_hwnd()
    print("foreground before click:", fg, "target", hwnd, "fg_ok", fg == hwnd)
    print("clicking screen", (round(sx, 1), round(sy, 1)),
          "client", cm.screen_to_client(hwnd, sx, sy))
    ok, cerr = clicker.click_screen(sx, sy, hwnd=hwnd, require_foreground=True)
    print("click result:", ok, cerr)
    print("record:", json.dumps(clicker.last_record, indent=2))
    phase = {"phase": "throw", "click_ok": ok, "click_error": cerr,
             "record": clicker.last_record, "box": ga["box"],
             "band": ga.get("green_band"), "bar_at_click": ga.get("bar_t"),
             "samples": []}

    # ---------- phase 3: watch the transition ----------
    for i in range(45):
        frame2, rect2, err2 = shot(cap, hwnd)
        if frame2 is None:
            phase["samples"].append({"i": i, "capture": err2})
            time.sleep(0.1)
            continue
        r2 = analyse_once(an, frame2)
        g2, ga2, rs2 = r2["game"], r2["gauge"], r2["results"]
        phase["samples"].append({
            "i": i, "t": round(time.time() - phase["record"]["ts"], 2),
            "gauge": bool(ga2.get("detected")), "bar": ga2.get("bar_t"),
            "results": bool(rs2.get("detected")),
            "rconf": rs2.get("confidence"), "rsrc": rs2.get("source"),
            "rbox": (rs2.get("click_box") or None),
        })
        if rs2.get("detected"):
            cv2.imwrite(os.path.join(OUT, "play_results.png"), frame2)
            phase["results_seen_at"] = round(time.time() - phase["record"]["ts"], 2)
            break
        time.sleep(0.1)
    report["phases"].append(phase)

    results_box = None
    last_results = None
    for s in reversed(phase["samples"]):
        if s.get("results"):
            results_box = s.get("rbox")
            break

    # ---------- phase 4: THROW AGAIN ----------
    if results_box:
        bx, by, bw, bh = [int(v) for v in results_box]
        frame3, rect3, err3 = shot(cap, hwnd)
        r3 = analyse_once(an, frame3)
        rs3 = r3["results"]
        phase2 = {"phase": "throw_again", "results_at_click": rs3.get("detected"),
                  "click_box": results_box, "go_back": rs3.get("go_back"),
                  "source": rs3.get("source"), "samples": []}
        if rs3.get("detected") and rs3.get("click_box"):
            bx, by, bw, bh = [int(v) for v in rs3["click_box"]]
            cx2, cy2 = bx + bw / 2.0, by + bh / 2.0
            ch3, cw3 = frame3.shape[:2]
            left3, top3, sw3, sh3 = rect3
            sx2 = left3 + cx2 / float(cw3) * sw3
            sy2 = top3 + cy2 / float(ch3) * sh3
            # last check: never GO BACK
            gb = (rs3.get("go_back") or {}).get("box")
            if gb:
                gb_cx = gb[0] + gb[2] / 2.0
                print("THROW AGAIN cx", round(cx2, 1), "GO BACK cx", round(gb_cx, 1))
                assert cx2 < gb_cx, "refusing: target is not left of GO BACK"
            ok2, cerr2 = clicker.click_screen(sx2, sy2, hwnd=hwnd, require_foreground=True)
            phase2["click_ok"] = ok2
            phase2["click_error"] = cerr2
            phase2["record"] = clicker.last_record
            print("THROW AGAIN click:", ok2, cerr2)
            for i in range(45):
                frame4, rect4, err4 = shot(cap, hwnd)
                if frame4 is None:
                    time.sleep(0.1)
                    continue
                r4 = analyse_once(an, frame4)
                phase2["samples"].append({
                    "i": i, "t": round(time.time() - clicker.last_record["ts"], 2),
                    "gauge": bool(r4["gauge"].get("detected")),
                    "results": bool(r4["results"].get("detected")),
                    "rconf": r4["results"].get("confidence"),
                })
                if r4["gauge"].get("detected") and not r4["results"].get("detected"):
                    cv2.imwrite(os.path.join(OUT, "play_next_gauge.png"), frame4)
                    phase2["next_gauge_at"] = round(
                        time.time() - clicker.last_record["ts"], 2)
                    break
                time.sleep(0.1)
        else:
            phase2["error"] = "results detector no longer confident at click time"
        report["phases"].append(phase2)
    else:
        report["phases"].append({"phase": "throw_again", "error": "no results screen seen"})

    with open(os.path.join(OUT, "play_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, default=str)
    print("\nsaved", os.path.join(OUT, "play_report.json"))
    for ph in report["phases"]:
        print(ph["phase"], "click_ok", ph.get("click_ok"),
              "results_seen_at", ph.get("results_seen_at"),
              "next_gauge_at", ph.get("next_gauge_at"), ph.get("error") or "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
