# Throw a Seed Assistant — resolution fix + standalone package

Date: 29 Nov 2026 · Windows 11 build 26300 · Flutter 3.47.5 · Python 3.10.11

## 1. Backup

The validated v1 overlay implementation (old `main.dart`, runner sources,
`cv_module.py`, working Release exe) is in `_backup/v1_release/`. No git
repository is used: the git root of this machine is the user's home folder.

## 2. Why recognition failed on small windows (measured, not guessed)

Live client captures were run through the engine's own matcher while sweeping
the template scale from 0.50 to 2.50:

| client size | best scale for the THROW AGAIN label | engine swept |
|---|---|---|
| 1600x900 | 1.10 | 0.84 – 1.12 |
| 1400x900 | 1.10 | 0.84 – 1.12 |
| 1200x800 | 1.25 | 0.84 – 1.12 ✗ |
| 1000x700 | 1.45 | 0.84 – 1.12 ✗ |
| 960x599  | 1.65 | 0.84 – 1.12 ✗ |
| 800x600  | 1.50 | 0.84 – 1.12 ✗ |

Cause: Roblox stops shrinking its CoreGui below roughly 1008 px of client
height (the UI scale clamps). Frames are normalised to 720 px height, so on a
short window the game's UI is drawn **larger** than the reference images, not
smaller. The fixed scale sweeps could never reach it.

Two secondary effects of the same clamp:

* the THROW AGAIN strip `(0.17, 0.845, 0.53, 0.99)` was tuned on a 1080p client
  and its top edge cut through the label at 540p;
* the same applies to the game-identity and TAP TO THROW regions.

Measured effect before the fix: at 960x599 the label scored 0.38 (threshold
0.78) and the automation entered a 58-recovery loop without clicking anything.
At 1200x800 and below the results screen was never accepted.

## 3. Fix

* `ui_scale_for(client_height) = clamp(1008 / height, 1.0, 2.2)` — derived from
  the table above (1.00 at 1000 px, 1.12 at 900, 1.26 at 800, 1.44 at 700,
  1.68 at 599).
* Every template sweep is multiplied by that factor: game markers, gauge
  templates, THROW AGAIN label, TAP TO THROW label. Scaled variants are cached
  per size (`Marker.variants_at`).
* Fractional ROIs open by `min(0.10, (factor-1) * 0.13)` when the UI is larger
  (`expand_roi`), so a scaled-up element stays inside its region.
* The automation's own fresh THROW AGAIN re-read and the TAP detector receive
  the same factor, so the click decision uses the same scale as detection.
* No threshold, timing constant or state transition was changed. At 1080p and
  above the factor is exactly 1.0, so the validated behaviour is byte-for-byte
  the old one.

After the fix the label scores 0.89 – 0.95 at every size above, and all button
validations (text inside, size, aspect, label fits, green body) pass.

## 4. Real Roblox cycles per window size

`_live_loop_test.py` runs the production engine, locks the real Roblox window
and lets it play; every throw, results screen, THROW AGAIN click and next gauge
is produced by the engine.

| client size | complete cycles | THROW AGAIN confidence |
|---|---|---|
| maximized 1928x1040 | 2 / 2 | 0.9456, 0.9095 |
| 1400x900 | 2 / 2 | 0.8865, 0.8865 |
| 960x599 (quarter) | 2 / 2 | 0.9355, 0.9292 |
| 800x600 | 2 / 2 | 0.8251, 0.8273 |

Gauge detection, indicator tracking, +20 timing, TAP TO THROW, THROW AGAIN,
counter preservation and stop all worked at each size (a cycle only completes
when all of them do). Two runs needed a recovery because the game ignored one
THROW AGAIN press; the engine backed off and retried instead of repeating.

## 5. Standalone packaging

* Engine: PyInstaller 6.22.3, one-dir, windowed (`engine/throw_seed_engine.exe`
  + `engine/_internal`), 2.3 s cold start, ~101 MB of that is OpenCV.
* Templates ship beside the engine (`engine/assets/templates`, 16 PNGs) and are
  resolved executable-relative (`sys.frozen` / `_MEIPASS` fallback). Missing
  templates print an explicit error instead of failing silently.
* The Flutter app launches `engine/throw_seed_engine.exe` when present; the
  Python search and `cv_module.py` lookup only remain as a development
  fallback. A missing/corrupt package reports "Engine missing…" in the panel.
* `--parent-pid` watchdog: if the UI is force-closed, the engine exits within a
  second (measured 0.25 s), so no orphaned detector is left clicking.
* Single-instance mutex in the Windows runner: a second launch exits 0 without
  starting a second engine.
* Microsoft VC++ runtime DLLs (msvcp140, vcruntime140, vcruntime140_1) ship in
  the package root for machines without the redistributable.
* `Throw_a_Seed_Assistant_Portable.zip`: 68 MB (173 MB extracted).

## 6. Standalone test in a Python-free environment

Windows cannot uninstall Python for this test, so the package was extracted to
`%TEMP%\tas_clean` and started with `PATH=C:\Windows\System32;C:\Windows`,
`PYTHONHOME`/`PYTHONPATH` pointing at a nonexistent folder, and no access to the
project folder.

| check | result |
|---|---|
| all package files present after extraction | yes |
| `python.exe` reachable on PATH | no |
| bundled engine analyses a screenshot | exit 0, game 0.952, 10 markers scored |
| app window appears | yes, 300x152, title `throw_a_seed_assistant` |
| panel renders | yes (screenshot `../_screenshots/standalone_app_running.png`) |
| child process | `throw_seed_engine.exe` from the extracted folder |
| any python.exe spawned | no |
| app force-closed → engine gone | 0.25 s, no orphans |
| second launch | exit 0, still exactly one engine |
| real Roblox cycle from the packaged engine | 1 / 1, THROW AGAIN 0.9456 |
| app UI: Lock → Activate | 3 throws, 3 again-clicks, 0 click errors |

This is a simulated clean environment, **not** a clean Windows VM — none was
available on this machine.

## 7. Focus and input

Unchanged from the validated build, and deliberately so:

* Every click goes through `SendInput` (absolute move, relative approach steps,
  left down/up) to a point mapped from the captured client area. No keyboard
  injection is used; Roblox ignores synthetic keyboard input anyway.
* `Clicker.click_screen(require_foreground=True)` refuses to click unless the
  locked Roblox HWND is the foreground window, and the state machine pauses in
  `WAITING_FOR_FOCUS` meanwhile. This is intentional: background input into a
  non-focused game is unsupported here.
* The overlay is `WS_EX_NOACTIVATE|TOOLWINDOW|TOPMOST`, answers
  `WM_MOUSEACTIVATE` with `MA_NOACTIVATE` and is shown with
  `SW_SHOWNOACTIVATE`; it never calls `SetForegroundWindow`, so using the panel
  does not take the keyboard away from the game (verified: foreground is the
  Roblox window before and after panel clicks).

## 8. Limitations

* No clean Windows VM was available; the standalone test above is a simulated
  clean account (PATH/HOME), not a fresh machine. Windows 10 was not tested.
* The executable is **not** code-signed. SmartScreen will show "More info → Run
  anyway"; PyInstaller binaries are occasionally flagged by antivirus.
* The panel uses whole-window LWA_ALPHA, not per-pixel transparency.
* Windows below roughly 800x600 client are unsupported: the game's own UI stops
  being laid out legibly there.
* Roblox HWND/PID and window layout were tested on this machine only.
