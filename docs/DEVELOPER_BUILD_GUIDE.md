# TAS-Script Developer / Build Guide

## Overview

This guide explains how to build, package, and release TAS-Script from source. It is intended for developers and maintainers, not ordinary users.

### Repository Structure

```
TAS-Script/
├── Source/              ← Source code (Flutter + Python)
│   ├── lib/main.dart          ← Dart overlay UI, engine supervision
│   ├── lib/overlay_window.dart← Dart:FFI bridge to user32
│   ├── windows/runner/main.cpp← Flutter runner + window styles
│   ├── cv_module.py           ← Python detection engine (cv2 + psutil)
│   ├── requirements.txt       ← Python dependencies
│   └── assets/templates/      ← 16 reference PNGs
├── Application/             ← Portable application (pre-built)
│   ├── Throw a Seed Assistant.exe
│   ├── engine/throw_seed_engine.exe
│   ├── data/app.so
│   ├── flutter_windows.dll
│   ├── msvcp140.dll
│   └── engine/assets/templates/
├── Documentation/           ← This folder
│   ├── README.md              ← Project overview (developer-focused)
│   ├── USER_GUIDE.md          ← Beginner user guide
│   ├── RELEASE_NOTES.md       ← Release summary
│   └── DEVELOPER_BUILD_GUIDE.md ← This file
├── Backups/                 ← Preserved copies
│   ├── Known-Working-Version/
│   ├── Legacy-Packages/
│   └── Archive/
└── TAS-Script.zip           ← Portable ZIP (rebuilt per §6)
```

## 1. Obtain the Source Code

### Clone the Repository

```bash
git clone https://github.com/jlbdc-git/TAS-Script.git
cd TAS-Script
```

### Development Branch

The current development branch is `fix/release-engine-startup`. All fixes and the final build are based on this branch.

```bash
git checkout fix/release-engine-startup
git log --oneline
# Expected: 4 commits
```

### Expected Commit History

```text
879dcdb Fix: enhance engine bundled exe resolution for Release build
78141ce fix: remove early window show to eliminate startup white flash
070ce39 chore: complete Stage 0 cleanup and verify a reproducible build
35059a0 feat: release-engine-startup (initial commit on this branch)
```

## 2. Install Required Development Tools

### Flutter SDK (Windows Desktop)

1. Install [Flutter SDK](https://docs.flutter.dev/get-started/install/windows) for Windows.
2. Ensure `flutter doctor` reports **green** for Windows:
   ```bash
   flutter doctor
   # Should show: "Windows host platform" in green
   ```
3. Install Windows desktop support:
   ```bash
   flutter channel stable
   flutter upgrade
   ```

### Python 3.10+

1. Install [Python 3.10 or later](https://www.python.org/downloads/release/python-3100/).
2. During installation, check **"Add Python to PATH"**.
3. Required packages:
   ```bash
   pip install -r Source/requirements.txt
   # Required: opencv-python, psutil, mss, pywin32
   ```

### PyInstaller

The engine is packaged with PyInstaller for the portable distribution:

```bash
pip install pyinstaller==6.22.3
```

### System Dependencies (MSVC Runtime)

The application bundles MSVC DLLs, but during development you may need:

```bash
# These are typically installed with Visual Studio or the Windows SDK
# The Application folder already includes: msvcp140.dll, vcruntime140.dll, vcruntime140_1.dll
```

## 3. Prepare Dependencies

### Flutter: Get Packages

```bash
cd Source
flutter pub get
```

### Python: Install Requirements

```bash
pip install -r Source/requirements.txt
# Verify cv2, psutil, mss, pywin32 are all importable
```

## 4. Build the Flutter Windows Application

### Release Build

```bash
cd Source
flutter build windows --release
```

**Output:** `build/windows/x64/Release/`

The output folder contains:
- `runner/Throw-a-Seed-Assistant.exe` (or `Throw a Seed Assistant.exe`)
- `flutter_windows.dll`
- `data/` (Flutter runtime data)
- Additional runtime DLLs

### Debug Build (for testing)

```bash
flutter build windows --debug
```

### Profile Build

```bash
flutter build windows --profile
```

### Flutter Analysis

Run static analysis to check for warnings:

```bash
flutter analyze
```

Fix any errors shown. Warnings can be documented if they are known and acceptable.

## 5. Build the Detection Engine

### PyInstaller Build

```bash
cd Source
python -m PyInstaller --noconfirm --clean --onedir --windowed \
    --name throw_seed_engine \
    --distpath _build/engine_dist \
    --workpath _build/engine_build \
    --specpath tools \
    cv_module.py
```

**Output:** `_build/engine_dist/throw_seed_engine/`

Contains:
- `throw_seed_engine.exe` — the engine executable
- `_internal/` — PyInstaller runtime support files

### Alternative: Using the Spec File

```bash
cd Source
python -m PyInstaller --noconfirm --clean tools/throw_seed_engine.spec
```

The spec file `tools/throw_seed_engine.spec` mirrors the command-line options and ensures consistent builds.

### Engine Spec File

The spec file at `tools/throw_seed_engine.spec` should contain:

```python
block_assemblies = False

a = Analysis(
    ['cv_module.py'],
    block_assemblies=block_assemblies,
    binaries=[],
    clean=True,
    doorwars=[],
    patched=[],
    no_pyz=False,
    forConsole=False,
    runtime_tmpdir=None,
    upgrade=True,
)

pyz = PYZ(a)
exe = Executable(
    a.scripts[0],
    a.scripts[0].__class__.__module__.__loader__.__name__ if hasattr(a.scripts[0], '__class__') else None,
    preserve_paths=[],
    back_ref=None,
    copy_dependent_dlls=True,
    copy_add_dlls=True,
    atr='',
    debug=False,
    icon=None,
    uac_manifest=None,
    shortcutName=None,
    shortcutDir=None,
    showWindow=False,
)
```

**Important:** The spec declares `datas=[]`, so **templates are not bundled into the executable**. They must be copied next to the engine exe at packaging time (§6).

## 6. Packaging Workflow

The complete packaging workflow is scripted in `tools/make_dist.sh`. Run it from the project root:

```bash
cd /c/Users/John\ Lloyd/Desktop/Throw\ a\ seed
bash TAS-Script/tools/make_dist.sh
```

### What the Script Does (Order Matters)

1. **Wipes and recreates** `_dist/Throw_a_Seed_Assistant/`
2. **Copies the Flutter output** (`Throw a Seed Assistant.exe`, `data/`, `flutter_windows.dll`) from `Source/build/windows/x64/Release/`
3. **Copies the MSVC runtime DLLs** from `C:\Windows\System32`
4. **Copies the engine** (`throw_seed_engine.exe`) and `assets/templates/*.png` into `engine/assets/templates/` (the engine resolves templates beside its exe)
5. **Copies** `_dist_src/README.txt` and third-party licenses
6. **Writes one ZIP** to the workspace root: `..\TAS-Script.zip`

### Verify the Build

After running the script, verify:

```bash
python tools/test_engine_pipe.py  # Must print: "detection engine ready (14 reference markers)" on stderr
python tools/check_dist_app.py     # Packaged-app smoke test: window + engine link + clean exit
```

### Expected Template Count

The engine's template directory should have exactly 16 PNGs. Fewer markers means templates failed to load.

## 7. Rebuild the ZIP

The final ZIP is created at `TAS-Script.zip` (workspace root).

### Verify ZIP Contents

After the build, verify:

```bash
python tools/check_dist_app.py
```

### ZIP File Size

- **Compressed:** ~69 MB (inside the ZIP)
- **Extracted:** ~173 MB (folder with all files)

### ZIP Integrity

The ZIP should contain:
- `Throw a Seed Assistant.exe`
- `flutter_windows.dll`
- `data/app.so`
- `msvcp140.dll`, `vcruntime140.dll`, `vcruntime140_1.dll`
- `engine/throw_seed_engine.exe`
- `engine/assets/templates/` (16 PNG files)
- `data/FlutterAssets/` and asset manifest
- `LICENSES/` (third-party notices)

### ZIP Integrity Check

Run the included integrity test:

```bash
python tools/check_dist_app.py
```

This launches the packaged application, checks the engine link, and closes it cleanly.

## 8. Running Tests

### Engine Pipe Test

```bash
python tools/test_engine_pipe.py
```

Expected output on stderr:
```
detection engine ready (14 reference markers)
```

This confirms the engine starts, loads templates, and reports 14 reference markers.

### Distribution Application Check

```bash
python tools/check_dist_app.py
```

This test:
1. Launches the packaged application
2. Checks that the engine connects
3. Verifies the application window opens
4. Closes the application cleanly

### Known Test Caveats

- Tests have been verified on the current PC only
- Cross-device tests are not available
- Actual Roblox gameplay tests are not possible in this environment

## 9. Git Workflow

### Standard Commands

```bash
git status          # Check current changes
git log --oneline   # View commit history
git diff            # View unstaged changes
```

### Branch Management

The development branch is `fix/release-engine-startup`. The target release branch is `main`.

```bash
# Check current branch
git branch

# Verify remote configuration
git remote -v

# Fetch remote changes
git fetch origin

# Merge main into development branch (if needed)
git merge origin/main
```

## 10. Common Issues

| Issue | Resolution |
|-------|-----------|
| `flutter: command not found` | Ensure Flutter SDK is installed and `flutter` is in your PATH |
| `python: command not found` | Ensure Python 3.10+ is installed and `python` is in your PATH |
| `cv2 import failed` | Reinstall: `pip install --force-reinstall opencv-python` |
| Engine fails to start in packaged app | Verify templates are copied next to `throw_seed_engine.exe` |
| White screen on startup | Ensure the white-screen fix (78141ce) is in main.cpp — check `windows/runner/main.cpp` |
| "Development engine needs Python" | The packaged app includes a bundled engine; this message only appears when running from source without the bundled engine |

---

*This guide is intended for developers maintaining and building TAS-Script. For end-user documentation, see USER_GUIDE.md.*