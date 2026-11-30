import os, subprocess, time, ctypes
import psutil, win32gui, win32process, mss, numpy as np, cv2

DIST = os.environ.get("TAS_DIST") or os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "_dist", "Throw_a_Seed_Assistant")
APP = os.path.join(DIST, "Throw a Seed Assistant.exe")
ROBLOX = 67726
u = ctypes.windll.user32
u.ShowWindow(ROBLOX, 3)
u.SetForegroundWindow(ROBLOX)
time.sleep(1.5)

app = subprocess.Popen([APP], cwd=DIST)
time.sleep(7)
wins = []
def cb(h, _):
    try:
        _, pid = win32process.GetWindowThreadProcessId(h)
        if pid == app.pid and win32gui.IsWindowVisible(h):
            wins.append(h)
    except Exception:
        pass
    return True
win32gui.EnumWindows(cb, None)
h = wins[0]
l, t, r, b = win32gui.GetWindowRect(h)
print("overlay", (l, t, r, b), "fg_is_roblox", u.GetForegroundWindow() == ROBLOX)

class MI(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong),
                ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_ulonglong)]
class IN(ctypes.Structure):
    class U(ctypes.Union):
        _fields_ = [("mi", MI)]
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", U)]

def click(x, y):
    u.SetCursorPos(int(x), int(y)); time.sleep(0.15)
    for f in (0x0002, 0x0004):
        i = IN(type=0); i.mi = MI(0, 0, 0, f, 0, 0)
        u.SendInput(1, ctypes.byref(i), ctypes.sizeof(IN)); time.sleep(0.05)

def shot(name):
    with mss.MSS() as sct:
        raw = np.array(sct.grab({"left": l, "top": t, "width": r - l, "height": b - t}))
    img = cv2.cvtColor(raw, cv2.COLOR_BGRA2BGR)
    p = os.path.join(os.environ["TEMP"], name)
    cv2.imwrite(p, img)
    return p

# button centres, from the overlay layout (300 x 146 collapsed)
click(l + 52, b - 24)     # Lock
time.sleep(1.2)
click(l + 143, b - 24)    # Overlay
time.sleep(1.2)
click(l + 240, b - 24)    # Activate
print("clicked; fg_is_roblox", u.GetForegroundWindow() == ROBLOX)
for i in range(6):
    time.sleep(8)
    p = shot("ui_cycle_%d.png" % i)
print("shots in", os.environ["TEMP"])
print("app alive", app.poll() is None)
kids = [k.name() for k in psutil.Process(app.pid).children(recursive=True)]
print("children", kids)
