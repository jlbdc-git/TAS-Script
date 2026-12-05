# TAS-Script Release Notes

## Version 1.0.0 (Final Release)

### Important Fixes

**White-threshold fix (cv_module.py)**
- Changed white bar detection threshold from `V > 200` to `V > 150`
- This enables detection of dimmer and grayish-white bars common in Roblox UI
- Bright white bars (V=255) are still detected; green/yellow gauge fills are still correctly filtered out
- This fix is included in the Release build

**Engine bundled exe resolution (879dcdb)**
- Enhanced engine path resolution for Release builds
- The application now correctly finds the bundled engine executable `_dist/Throw_a_Seed_Assistant/engine/throw_seed_engine.exe`
- Falls back to `_build/engine_dist/throw_seed_engine/throw_seed_engine.exe` for Release builds from source
- Eliminates the need for Python on the machine in the distributed package

**Startup white-screen fix (78141ce)**
- Removed early `ShowWindow` call in the Windows runner
- The window is now only shown after Flutter paints its first frame
- Eliminates the startup white flash that appeared on some systems
- Window is shown by the first-frame callback in the Dart layer

### Current Features

**Detection Capabilities**
- Roblox player process detection (stage 1)
- Roblox player window detection (stage 2)
- Game recognition: "Throw a Seed" HUD elements (hotbar, index, plants, TAP TO THROW, luck banners)
- Power gauge detection: tall rectangle + white horizontal indicator bar
- Green zone detection: top portion of gauge (color ratio >15%)
- Movement tracking: bar direction and speed
- Timing prediction: estimated time to optimal throw point
- Throw opportunity detection: bar approaching green zone

**Application Interface**
- Transparent overlay panel with status indicators
- Lock/Unlock button: pins automation to the current Roblox window
- Overlay button: attaches/detaches the panel from the Roblox window
- Activate/Stop button: starts/stops monitoring
- Sensitivity slider: adjusts detection sensitivity (0.0 to 1.0)
- Tune/settings menu: opacity, click-through, engine info
- X/Close: quits the application and shuts down the engine

**Package Contents**
- `Throw a Seed Assistant.exe` — the application (name unchanged, as requested)
- `flutter_windows.dll` — Flutter Windows runtime
- `data/app.so` — Flutter AOT snapshot data
- `msvcp140.dll`, `vcruntime140.dll`, `vcruntime140_1.dll` — Microsoft VC++ runtime DLLs
- `engine/throw_seed_engine.exe` — bundled Python + OpenCV detection engine
- `engine/assets/templates/` — 16 reference PNGs for template matching
- `LICENSES/` — third-party license notices

### Packaging Changes

**Portable ZIP (`TAS-Script.zip`)**
- 161 files, approximately 69 MB (compressed) / 173 MB (extracted)
- All required runtime files included
- Engine and templates bundled within the ZIP
- Microsoft VC++ runtime DLLs included (no separate install required)
- Excludes: source control metadata (.git), build caches (_build, _dist), developer tools, temporary files

**Engine Packaging**
- PyInstaller 6.22.3, one-dir, windowed build
- Engine executable: `throw_seed_engine.exe`
- Engine _internal: PyInstaller runtime support files
- Templates copied next to the engine exe at packaging time
- No Python required on the machine where the application runs

### Known Limitations

**External device compatibility not verified**
- The white-screen fix (78141ce) has not been tested on a friend's device or different Windows PC
- The engine pipe test and application launch have been verified on the current PC only
- Cross-device compatibility has not been tested

**No actual gameplay testing**
- Actual Roblox gameplay testing was not possible in this environment
- Real-world gauge detection, movement tracking, and timing predictions cannot be verified without access to the game
- Edge cases (different window sizes, resolutions, UI variations) are unverified

**Color variation**
- Game graphics may vary from assumed HSV color ranges
- The sensitivity slider (0.0-1.0) provides some adaptability
- Green/yellow gauge fills are filtered out by the saturation check (S < 30)

**Latency compensation**
- 150ms estimated input latency compensation; actual game latency may differ
- Timing may need adjustment based on the specific game server and connection

**Single-monitor capture**
- Default capture uses the primary monitor
- Multi-monitor setups: ensure Roblox is on the primary monitor

**No code signing**
- The executable is not code-signed
- Windows SmartScreen will show "More info → Run anyway"
- Some antivirus tools may flag PyInstaller binaries (false positive)

**Unsupported window sizes**
- Windows below roughly 800x600 client area are unsupported
- The game's UI becomes unreadable at very small sizes

### Release Checklist

- [x] Source code on branch `fix/release-engine-startup` with 4 commits
- [x] White-threshold fix (V>150) in cv_module.py
- [x] Engine bundled exe resolution fix
- [x] Startup white-screen fix (78141ce)
- [x] Portable ZIP built and verified
- [x] Application launches and engine connects
- [x] Beginner-friendly User Guide created
- [x] Release Notes documented
- [x] GitHub repository connected
- [ ] Cross-device compatibility testing (not performed)
- [ ] Actual Roblox gameplay verification (not performed)
- [ ] Friend's device white-screen fix verification (not performed)

### Version History

| Version | Date | Changes |
|---------|------|---------|
| 1.0.0 | 2026-12-05 | Initial release with all fixes engine bundled exe resolution, white-threshold, white-screen |

---

*This release represents the final Phase 1 verification state. Further features and compatibility testing are planned for future phases.*