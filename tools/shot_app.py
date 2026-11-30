import os, subprocess, sys, time
import psutil, win32gui, win32process, mss, numpy as np, cv2
DIST = os.environ.get("TAS_DIST") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "_dist", "Throw_a_Seed_Assistant")
app = subprocess.Popen([os.path.join(DIST, "Throw a Seed Assistant.exe")], cwd=DIST)
print("pid", app.pid)
time.sleep(6)
found = []
def cb(h, _):
    try:
        _, pid = win32process.GetWindowThreadProcessId(h)
        if pid == app.pid and win32gui.IsWindowVisible(h):
            found.append(h)
    except Exception:
        pass
    return True
win32gui.EnumWindows(cb, None)
print("windows", found)
h = found[0]
r = win32gui.GetWindowRect(h)
print("rect", r, "title", win32gui.GetWindowText(h))
l,t,rr,b = r
with mss.mss() as sct:
    raw = np.array(sct.grab({"left": l, "top": t, "width": rr-l, "height": b-t}))
img = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)
out = os.path.join(os.environ["TEMP"], "tas_app_shot.png")
cv2.imwrite(out, img)
print("saved", out, img.shape)
kids = psutil.Process(app.pid).children(recursive=True)
print("children", [(k.name(), k.pid) for k in kids])
