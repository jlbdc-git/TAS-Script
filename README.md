# Throw a Seed Assistant — developer guide

A Windows overlay that watches the Roblox game *Throw a Seed* and automates the
throw cycle. Two processes:

| Process | Language | Responsibility |
|---|---|---|
| Overlay app | Flutter (Windows desktop) | Panel UI, window attachment, settings, engine supervision |
| Detection engine | Python 3 (OpenCV) | Roblox detection, game/gauge recognition, timing, mouse input |

They talk over the engine's stdin/stdout, one JSON object per line. The overlay
never takes focus from the game, and the engine exits if the overlay dies
(`--parent-pid` watchdog).

---

## 1. Layout

```
cv_module.py               detection engine (all capture, recognition, automation)
requirements.txt           engine dependencies
lib/main.dart              overlay UI, state, engine supervision
lib/overlay_window.dart    dart:ffi bridge to user32 (no plugin)
windows/runner/            Flutter runner; overlay window styles + single-instance mutex
assets/templates/          16 reference PNGs — the ONLY copy in the repository
test/                      Flutter widget test (stale template test, see §8)
tests/fixtures/            captured evidence: engine_status.jsonl + 8 frames
_test_cases/               offline detection cases (01..09) used by the probes
_screenshots/              overlay screenshots referenced by docs/
docs/                      standalone + final reports
tools/                     packaging scripts and diagnostic / regression harnesses
tools/attic/               abandoned experiments, kept for review — not run
_dist/                     canonical runtime (generated, git-ignored)
build/, .dart_tool/        Flutter build output (generated, git-ignored)
```

`_dist/Throw_a_Seed_Assistant/` is the **canonical runtime**: that is what you
launch to use or hand-test the application. The source tree no longer contains a
second runnable copy.

### Reference material outside the repository

```
..\references\                 source screenshots the templates were cut from
..\Issues from other testers\  tester recordings (cross-machine evidence)
..\Sample.mp4                  gameplay recording
..\_archive\stage0_2026-11-30\ archived diagnostics, v1 release, original ZIP
```

---

## 2. Requirements

* Windows 10/11 x64
* Flutter SDK with Windows desktop support (`flutter doctor` green for Windows)
* Python 3.10 with `pip install -r requirements.txt`
* PyInstaller (only for packaging)

---

## 3. Run from source (development)

```bash
flutter pub get
flutter run -d windows
```

The app looks for `engine\throw_seed_engine.exe` beside its executable; a
development build has none, so it falls back to running `cv_module.py` with the
Python interpreter (resolved from the project, `PATH`, or a local venv). Keep
`pip install -r requirements.txt` satisfied or the engine reports
`Development engine needs Python with cv2, psutil, mss and pywin32`.

---

## 4. Build the Flutter application

```bash
flutter build windows --release
```

Output: `build\windows\x64\runner\Release\`. The whole folder (exe, `data\`,
`flutter_windows.dll`) is the app payload; it cannot run without `data\`.

Static analysis: `flutter analyze`.

---

## 5. Build the detection engine

```bash
python -m PyInstaller --noconfirm --clean --onedir --windowed \
    --name throw_seed_engine --distpath _build/engine_dist \
    --workpath _build/engine_build --specpath tools cv_module.py
```

Output: `_build\engine_dist\throw_seed_engine\` (exe + `_internal\`).

`tools/throw_seed_engine.spec` mirrors these options. The spec declares
`datas=[]`, so **templates are not bundled into the executable** — they are
copied next to it at packaging time (§6). Without them the engine starts but
reports zero markers and never recognises the game.

---

## 6. Packaging workflow

```bash
bash tools/make_dist.sh
```

Order matters: build the Flutter release **and** the engine first. The script

1. wipes and recreates `_dist\Throw_a_Seed_Assistant\`;
2. copies the Flutter output (`Throw a Seed Assistant.exe`, `data\`, `flutter_windows.dll`);
3. copies the MSVC runtime DLLs from `C:\Windows\System32`;
4. copies the engine, then `assets/templates/*.png` into `engine\assets\templates\`
   (the engine resolves templates beside its exe);
5. copies `_dist_src\README.txt` and the third-party licenses;
6. writes **one** ZIP to the workspace root: `..\Throw_a_Seed_Assistant_Portable.zip`.

Verify the result:

```bash
python tools/test_engine_pipe.py     # engine + templates + protocol
python tools/check_dist_app.py       # launches the package, checks the engine link, closes it
```

`test_engine_pipe.py` must print `detection engine ready (14 reference markers)`
on stderr; fewer markers means templates failed to load.

---

## 7. Engine communication protocol

The overlay spawns the engine and reads its stdout. Every line is one JSON object.
The engine reads commands from stdin, one JSON object per line.

Commands:

```json
{"action": "set_sensitivity", "value": 0.5}
{"action": "start_monitoring"}
{"action": "stop"}
{"action": "quit"}
```

Status (about 8 Hz) includes, among others:

| Field | Meaning |
|---|---|
| `roblox_found`, `window_found` | stage 1 and stage 2 results |
| `window_handle`, `window_rect`, `client_rect` | geometry (physical pixels) |
| `window_state` | `ok` / `minimized` / `capture_failed` |
| `capture_method`, `capture_error` | which backend produced the frame |
| `game` | stage 3 evidence (`detected`, `primary_best`, `secondary_best`) |
| `gauge` | stage 4: box, `bar_t`, `direction`, `opportunity` |
| `automation` | `stopped` / `paused` / `armed` / `throwing` / `results` |
| `fps` | engine loop rate |

Command-line flags:

| Flag | Purpose |
|---|---|
| `--parent-pid <pid>` | exit when that process dies (orphan protection) |
| `--no-click` | run the state machine and log decisions, send no input |
| `--debug-out <dir>` | write debug frames/logs (never used otherwise) |
| `--image <file>` / `--dir <folder>` | offline analysis, no capture |
| `--sensitivity <0..1>` | initial sensitivity |

Offline analysis is how recognition changes are checked without Roblox:

```bash
python cv_module.py --dir _test_cases
python cv_module.py --image tests/fixtures/frames/current_screen.png
```

---

## 8. Template management

`assets/templates/` holds the 16 reference PNGs; each entry in `MARKERS`
(`cv_module.py`) names its file, search ROI (fractions of the frame), tier and
scale sweep. To change recognition:

1. capture a clean client-area frame (no title bar) at a known client size;
2. crop the element **tightly** — templates are matched with `cv2.matchTemplate`;
3. save as `<marker name>.png` in `assets/templates/`;
4. re-run `python cv_module.py --image <frame>` and compare the reported scores;
5. re-package (§6) so `_dist` carries the new templates.

Do not add a second checked-in copy of the templates: the package copy is
produced by `tools/make_dist.sh`.

---

## 9. Tools

| Tool | Purpose |
|---|---|
| `tools/test_engine_pipe.py` | spawn a built engine, read status, `quit` |
| `tools/check_dist_app.py` | packaged-app smoke test (window + engine link + clean exit) |
| `tools/make_dist.sh` | build the portable package and ZIP |
| `tools/throw_seed_engine.spec` | PyInstaller spec matching §5 |
| `tools/clean_test.py` | analyse one case through a built engine (no Python on PATH) |
| `tools/shot_app.py` | screenshot the running overlay (`TAS_DIST` overrides the path) |
| `tools/ui_cycle_test.py` | scripted overlay interaction (**drives the real Roblox window**) |
| `tools/_selftest_automation.py` | replay gameplay through the state machine, recording clicker only |
| `tools/_selftest_windowlock.py` | creates its own test window; verifies lock/capture/refusal behaviour |
| `tools/_scale_probe.py`, `_measure_align.py`, `_size_probe.py` | the measurements behind `UI_REFERENCE_HEIGHT` |
| `tools/_video_debug.py` | per-frame gauge log on a recording |
| `tools/_live_*.py`, `_diagnose_live.py`, `_handoff_probe.py`, `_watch_screen.py` | live harnesses; several move the mouse — read before running |

Nothing in `tools/` is part of the shipped application.

---

## 10. Working with Git

```bash
git status
git log --oneline
```

Generated output (`build/`, `.dart_tool/`, `_dist/`, `_build/engine_*`,
`windows/flutter/ephemeral/`, `__pycache__/`, ZIPs) is ignored — see
`.gitignore`. Reference media stays outside the repository; large binary
evidence belongs in the archive, not in Git. No LFS is used.

---

## 11. Known gaps

These are documented, not yet fixed (see `docs/`):

* the widget test is still the Flutter counter template and does not describe this app;
* the engine captures continuously whether or not automation is active;
* click coordinates are normalised against the primary monitor only;
* `android/`, `ios/`, `linux/`, `macos/` are unused `flutter create` scaffolding.
