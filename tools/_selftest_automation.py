"""Replay gameplay through the real state machine, without touching the mouse.

Phase A  real video frames (live gauge swings) -> one predicted throw click
Phase B  gauge disappears and no results screen appears -> must not click again
Phase C  full cycle on a rendered results screen: throw -> THROW AGAIN -> next
         gauge -> throw again, then STOP, asserting exactly one click per event

A *recording* clicker stands in for SendInput, so nothing reaches the user's
Roblox window.  The timeline is a simulated clock, which lets a 30 fps replay
exercise the same deadlines as live play.
"""

import json
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cv_module as C  # noqa: E402


class RecordingClicker:
    """Stands in for SendInput: records what the automation decided to do."""

    def __init__(self):
        self.clicks = []
        self.enabled = True

    def click_screen(self, sx, sy, hwnd=None, hold_s=0.0, require_foreground=True,
                     fast=False):
        self.clicks.append((round(sx, 1), round(sy, 1)))
        return True, None


def load_frames(video, start_s, end_s, fps=30.0):
    cap = cv2.VideoCapture(video)
    out = []
    i = int(start_s * fps)
    last = int(end_s * fps)
    while i <= last:
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, frame = cap.read()
        if not ok:
            break
        out.append((i / fps, frame))
        i += 1
    cap.release()
    return out


# --------------------------------------------------------------------------
# synthetic results screen (the reference screenshot is not on disk, so the
# layout described for it is rendered here and fed to the real detector)
# --------------------------------------------------------------------------

def gauge_dict(visible=True, opportunity=True, score=0.9):
    if not visible:
        return {"detected": False, "score": 0.0, "box": None, "green_zone": False,
                "stable": False, "bar_detected": False, "bar_t": None,
                "direction": 0, "speed": 0.0, "opportunity": False,
                "eta_ms": None, "in_green": False}
    return {"detected": True, "score": score, "box": [40, 260, 60, 300],
            "green_zone": bool(opportunity), "stable": True, "bar_detected": True,
            "bar_t": 0.15, "direction": 1, "speed": 1.7,
            "opportunity": opportunity,
            "eta_ms": 120 if opportunity else None, "in_green": bool(opportunity)}


def phase_c():
    """Full cycle with the real ResultsDetector on the saved results screens.

    Both saved screenshots are used: the dark BLACK HOLE BLOOM backdrop and the
    light UFO MUSHROOM one.  The label must be read on both, the click point must
    land on the green button that holds it, and a screen with no readable label
    must produce no detection at all.
    """
    detector = C.ResultsDetector()
    checks = {}
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    # Results-screen fixtures live in tests/fixtures/frames (the old
    # _diagnostics working folder is archived outside the project).
    diag = os.path.join(here, "tests", "fixtures", "frames")
    shots = [("dark", os.path.join(diag, "fresh_res.png")),
             ("light", os.path.join(diag, "light_res.png"))]
    screens = {}
    for name, path in shots:
        img = cv2.imread(path)
        if img is None:
            checks["%s_screenshot" % name] = "missing " + path
            continue
        img = C.normalise(img)
        res = detector.detect(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), img)
        screens[name] = img
        checks["%s_detected" % name] = bool(res["detected"])
        checks["%s_score" % name] = res["confidence"]
        gb = res["click_box"] or [0, 0, 0, 0]
        cx, cy = gb[0] + gb[2] / 2.0, gb[1] + gb[3] / 2.0
        # the real button in both frames is [144,630,193,52]
        checks["%s_click_centre" % name] = [round(cx, 1), round(cy, 1)]
        checks["%s_centre_on_button" % name] = bool(
            abs(cx - 240.5) <= 8 and abs(cy - 656.0) <= 8)
        checks["%s_checks" % name] = res.get("checks")

    shot = screens.get("dark")
    res = detector.detect(cv2.cvtColor(shot, cv2.COLOR_BGR2GRAY), shot) if shot is not None else {}

    # negative controls: same screen with the label painted out, and a gameplay
    # frame that has green buttons but no THROW AGAIN text
    if shot is not None:
        painted = shot.copy()
        painted[629:684, 143:339] = (60, 190, 40)
        checks["no_text_rejected"] = not detector.detect(
            cv2.cvtColor(painted, cv2.COLOR_BGR2GRAY), painted)["detected"]
        gauge_shot = cv2.imread(os.path.join(here, "_test_cases", "03_game_gauge_top.png"))
        if gauge_shot is not None:
            gauge_shot = C.normalise(gauge_shot)
            checks["gameplay_rejected"] = not detector.detect(
                cv2.cvtColor(gauge_shot, cv2.COLOR_BGR2GRAY), gauge_shot)["detected"]

    # --- state machine over two full cycles -------------------------------
    clock = {"t": 100.0}
    clicker = RecordingClicker()
    auto = C.Automation(clicker, clock=lambda: clock["t"])
    auto.start()
    frame = shot
    rect = (0, 0, frame.shape[1], frame.shape[0])
    empty = {"detected": False, "score": 0.0}

    sequence = []
    marks = []

    def step(seconds, gauge, results, fps=30.0):
        for _ in range(int(round(seconds * fps))):
            clock["t"] += 1 / fps
            before = len(clicker.clicks)
            auto.update(True, {}, gauge, results, frame,
                        window_handle=1, window_rect=rect)
            if len(clicker.clicks) > before:
                marks.append((round(clock["t"], 2), auto.state.value))
            if not sequence or sequence[-1] != auto.state.value:
                sequence.append(auto.state.value)

    for cycle in range(2):
        step(0.5, gauge_dict(opportunity=False), empty)      # gauge appears
        step(0.4, gauge_dict(), empty)                       # opportunity
        step(0.6, gauge_dict(False), empty)                  # gauge gone
        step(3.0, gauge_dict(False), res)                    # results stay up
        step(1.0, gauge_dict(False), empty)                  # results gone...
        step(0.8, gauge_dict(opportunity=False), empty)      # ...next gauge

    snap = auto.snapshot()
    checks["throws"] = snap["throws"]
    checks["results_clicks"] = snap["results_clicked"]
    checks["duplicate_blocked"] = snap["duplicate_blocked"]
    checks["confirmed"] = bool((snap.get("last_action") or {}).get("confirmed"))
    checks["state_sequence"] = sequence
    checks["click_marks"] = marks

    # --- STOP must interrupt immediately ---------------------------------
    before = len(clicker.clicks)
    auto.stop()
    step(2.0, gauge_dict(), res)
    checks["state_after_stop"] = auto.state.value
    checks["clicks_after_stop"] = len(clicker.clicks) - before
    return checks


def main():
    video = sys.argv[1] if len(sys.argv) > 1 else \
        os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                     "references", "Recording 2026-11-25 012157.mp4")

    analyser = C.Analyser()
    clicker = RecordingClicker()
    clock = {"t": 0.0}
    auto = C.Automation(clicker, clock=lambda: clock["t"])
    auto.start()

    frames = load_frames(video, 0.6, 8.4)
    print("frames: %d" % len(frames))

    band = None
    click_marks = []
    states = []
    gauge_rect = None
    series = []  # (t, bar_t) for timing accuracy

    for ts, frame in frames:
        clock["t"] = ts
        result = analyser.analyse(frame, now=ts)
        game, gauge, results = result["game"], result["gauge"], result["results"]
        if gauge.get("green_band"):
            band = gauge["green_band"]
        if gauge.get("box"):
            gauge_rect = gauge["box"]
        if gauge.get("bar_t") is not None:
            series.append((round(ts, 3), round(float(gauge["bar_t"]), 4)))

        before = len(clicker.clicks)
        auto.update(game_ok=bool(game["detected"]), game=game, gauge=gauge,
                    results=results, frame=result["frame"],
                    window_handle=1,
                    window_rect=(0, 0, result["frame"].shape[1], result["frame"].shape[0]))
        if len(clicker.clicks) > before:
            click_marks.append({
                "t": round(ts, 3),
                "bar_t": gauge.get("bar_t"),
                "eta_ms": gauge.get("eta_ms"),
                "in_green": gauge.get("in_green"),
                "speed": gauge.get("speed"),
                "state": auto.state.value,
                "gauge_score": gauge.get("score"),
            })
        if not states or states[-1] != auto.state.value:
            states.append(auto.state.value)

    # how long before the indicator really entered the band was the click sent?
    lead_ms = None
    if click_marks and band:
        t_click = click_marks[0]["t"]
        for t_s, bar in series:
            if t_s > t_click and bar <= band[1]:
                lead_ms = int(round((t_s - t_click) * 1000))
                break

    snap = auto.snapshot()
    out = {
        "phase_a": {
            "measured_lead_ms": lead_ms,
            "predicted_lead_ms": click_marks[0]["eta_ms"] if click_marks else None,
            "bar_series_tail": series[-6:],
            "band": band,
            "green_band_height": None if not band else round(band[1] - band[0], 4),
            "gauge_rect": gauge_rect,
            "clicks": click_marks,
            "click_count": len(clicker.clicks),
            "state_sequence": states,
            "final": snap,
        }
    }

    # --- phase B: no results screen in this recording -> must not click ---
    cap = cv2.VideoCapture(video)
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(20 * 30))
    ok, idle = cap.read()
    cap.release()
    idle_result = analyser.analyse(idle, now=clock["t"])
    clicks_before = len(clicker.clicks)
    t = clock["t"]
    end = t + 22.0
    while t < end:
        t += 1 / 30.0
        clock["t"] = t
        auto.update(game_ok=bool(idle_result["game"]["detected"]), game=idle_result["game"],
                    gauge=idle_result["gauge"], results=idle_result["results"],
                    frame=idle_result["frame"], window_handle=1,
                    window_rect=(0, 0, idle_result["frame"].shape[1],
                                 idle_result["frame"].shape[0]))
    last = (auto.snapshot().get("last_action") or {})
    out["phase_b"] = {
        "state": auto.state.value,
        "error": auto.error,
        "extra_clicks": len(clicker.clicks) - clicks_before,
        "last_kind": last.get("kind"),
        "tap_clicks": auto.snapshot().get("last_action") is not None and last.get("kind") == "tap_to_throw",
        "recoveries": auto.recoveries,
        "armed": auto.armed,
    }

    # --- stop during phase B footage: nothing may be clicked --------------
    auto.stop()
    stopped_state = auto.state.value
    clicks_before = len(clicker.clicks)
    for ts, frame in frames[:30:2]:
        t += 1 / 30.0
        clock["t"] = t
        result = analyser.analyse(frame, now=t)
        auto.update(game_ok=bool(result["game"]["detected"]), game=result["game"],
                    gauge=result["gauge"], results=result["results"],
                    frame=result["frame"], window_handle=1,
                    window_rect=(0, 0, result["frame"].shape[1], result["frame"].shape[0]))
    out["stop_during_play"] = {
        "state_after_stop": stopped_state,
        "final_state": auto.state.value,
        "clicks_during_stop": len(clicker.clicks) - clicks_before,
    }

    out["phase_c"] = phase_c()

    print(json.dumps(out, indent=2, default=str))

    # verdict
    a, b, c = out["phase_a"], out["phase_b"], out["phase_c"]
    problems = []
    if a["click_count"] < 1:
        problems.append("no throw click during tracked gauge")
    if a["click_count"] > 1:
        problems.append("more than one throw click for one gauge")
    if a["measured_lead_ms"] is None:
        problems.append("click did not lead the green band")
    elif abs(a["measured_lead_ms"] - (a["predicted_lead_ms"] or 0)) > 120:
        problems.append("predicted lead %.0f ms vs measured %.0f ms" %
                        (a["predicted_lead_ms"] or 0, a["measured_lead_ms"]))
    if b["extra_clicks"] and b["last_kind"] != "tap_to_throw":
        problems.append("clicked %s while waiting for results" % b["last_kind"])
    if b["state"] == "ERROR":
        problems.append("a missing results screen must not stop the loop")
    if not b.get("armed"):
        problems.append("automation disarmed itself after a missing results screen")
    if b.get("recoveries", 0) < 1:
        problems.append("missing results screen was not recorded as a recovery")
    if c["throws"] != 2:
        problems.append("expected 2 throws, got %s" % c["throws"])
    if c["results_clicks"] != 2:
        problems.append("expected 2 THROW AGAIN clicks, got %s" % c["results_clicks"])
    # one results screen stayed up for 3 s: a single click proves one-shot
    if c["results_clicks"] > c["throws"]:
        problems.append("more THROW AGAIN clicks than throws")
    if c["clicks_after_stop"]:
        problems.append("clicks issued after Stop")
    for key in ("dark_detected", "light_detected", "dark_centre_on_button",
                "light_centre_on_button", "no_text_rejected", "gameplay_rejected"):
        if not c.get(key):
            problems.append("results check failed: %s" % key)
    for key in ("dark_detected", "light_detected"):
        if c.get(key) and c.get("%s_score" % key.split("_")[0], 1) < 0.8:
            problems.append("weak label score for %s" % key)
    out["verdict"] = "PASS" if not problems else "FAIL: " + "; ".join(problems)
    print(json.dumps({"verdict": out["verdict"]}, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
