"""Rewrite phase C of _selftest_automation.py for the text-based detector."""
import io
import os

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PATH = os.path.join(HERE, "_selftest_automation.py")
src = io.open(PATH, encoding="utf-8").read()

NEW_C = '''def phase_c():
    """Full cycle with the real ResultsDetector on the saved results screens.

    Both saved screenshots are used: the dark BLACK HOLE BLOOM backdrop and the
    light UFO MUSHROOM one.  The label must be read on both, the click point must
    land on the green button that holds it, and a screen with no readable label
    must produce no detection at all.
    """
    detector = C.ResultsDetector()
    checks = {}
    diag = os.path.join(HERE, "_diagnostics")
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
        gauge_shot = cv2.imread(os.path.join(HERE, "_test_cases", "03_game_gauge_top.png"))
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


'''

a = "def phase_c():"
b = "def main():"
i, j = src.find(a), src.find(b)
assert i > 0 and j > i
src = src[:i] + NEW_C + src[j:]

# drop the now-unused synthetic results renderer
a2 = "def render_results("
b2 = "def gauge_dict("
i2, j2 = src.find(a2), src.find(b2)
assert i2 > 0 and j2 > i2
src = src[:i2] + src[j2:]

old_verdict = '''    for key in ("results_detected", "click_centre_matches_green",
                "green_only_rejected", "blue_only_rejected", "flipped_layout_rejected"):
        if not c[key]:
            problems.append("results check failed: %s" % key)'''
new_verdict = '''    for key in ("dark_detected", "light_detected", "dark_centre_on_button",
                "light_centre_on_button", "no_text_rejected", "gameplay_rejected"):
        if not c.get(key):
            problems.append("results check failed: %s" % key)
    for key in ("dark_detected", "light_detected"):
        if c.get(key) and c.get("%s_score" % key.split("_")[0], 1) < 0.8:
            problems.append("weak label score for %s" % key)'''
assert old_verdict in src
src = src.replace(old_verdict, new_verdict)

io.open(PATH, "w", encoding="utf-8", newline="\n").write(src)
print("phase C rewritten; render_results removed:", a2 not in src)
