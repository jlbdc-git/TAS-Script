"""Spawn a built engine and prove its stdio protocol works (offline, no clicking).

Usage:
    python tools/test_engine_pipe.py [path\\to\\throw_seed_engine.exe]

Defaults to the canonical runtime, _dist/Throw_a_Seed_Assistant/engine/.
The engine reports status as one JSON object per line (~8 Hz).  A successful
status line also proves the reference templates loaded: load_markers() raises
before the first status if any PNG in assets/templates is missing or unreadable.

The script only sends {"action": "quit"}: it never starts monitoring, so no
capture is requested and no mouse input is produced.
"""
import json
import os
import subprocess
import sys
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT = os.path.join(ROOT, "_dist", "Throw_a_Seed_Assistant", "engine",
                       "throw_seed_engine.exe")

exe = sys.argv[1] if len(sys.argv) > 1 else DEFAULT
if not os.path.isfile(exe):
    sys.exit("engine not found: %s" % exe)

print("engine:", exe)
proc = subprocess.Popen(
    [exe, "--parent-pid", str(os.getpid())],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    text=True, encoding="utf-8", errors="replace",
    cwd=os.path.dirname(exe),
)

# Hard stop so a silent engine can never hang the check.
watchdog = threading.Timer(30.0, proc.kill)
watchdog.start()

records = []
try:
    while len(records) < 6:
        line = proc.stdout.readline()
        if not line:
            break
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except ValueError:
            print("non-JSON output:", line[:160])
finally:
    watchdog.cancel()

print("status records:", len(records))
if records:
    first, last = records[0], records[-1]
    print("engine version/keys:", ",".join(sorted(first)[:14]))
    print("roblox_found:", last.get("roblox_found"),
          "| window_found:", last.get("window_found"),
          "| capture_method:", last.get("capture_method"),
          "| fps:", last.get("fps"),
          "| automation:", last.get("automation"))
    print("client_rect:", last.get("client_rect"),
          "| capture_error:", last.get("capture_error"))

# Command channel: the UI writes one JSON object per line to stdin.
try:
    proc.stdin.write(json.dumps({"action": "quit"}) + "\n")
    proc.stdin.flush()
except Exception as exc:                                   # noqa: BLE001
    print("stdin write failed:", exc)

try:
    code = proc.wait(timeout=10)
    print("exit code after quit:", code)
except subprocess.TimeoutExpired:
    proc.kill()
    print("engine did not exit after quit: FAILED")
    code = None

stderr = (proc.stderr.read() or "").strip()
if stderr:
    print("stderr tail:", stderr[-400:])

ok = bool(records) and code is not None
print("RESULT:", "PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
