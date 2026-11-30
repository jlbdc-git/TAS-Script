THROW A SEED ASSISTANT — Portable (Windows 10 / 11, 64-bit)
===========================================================

You do NOT need Python, pip, Flutter or anything else installed.
Everything the app needs is in this folder.

SETUP
-----
1. Download "Throw_a_Seed_Assistant_Portable.zip".
2. Extract the whole ZIP (right-click > Extract All). Keep every folder
   together — the app needs the "engine" and "data" folders that sit next to it.
3. Open "Throw a Seed Assistant.exe".
4. Open Roblox and enter the Throw a Seed game.
5. In the overlay, click "Lock" (this pins automation to the Roblox window).
6. Click "Overlay" (this attaches the panel to the Roblox window).
7. Click "Activate" and the assistant starts throwing.

The panel follows the Roblox window when you move, resize, maximise or
minimise it, and never takes the keyboard focus away from the game.

CONTROLS
--------
Lock      Lock automation to the current Roblox window / Unlock.
Overlay   Attach the panel to the Roblox window / detach it.
Activate  Start the throw cycle. STOP stops it and keeps the counters.
Tune      Opens the settings: opacity, click-through, sensitivity, engine info.
X         Quits the app (and shuts the engine down).
Drag the title bar to move the panel. When Overlay is on, the panel remembers
its position inside the game window.

Click-through makes the panel ignore the mouse so your clicks reach the game.
While it is on, press Ctrl+Alt+O to turn it off again.

FIRST START
-----------
- The engine starts automatically. The dot and "ROBLOX" chip turn green once the
  game window is found. "Game not recognised" means you are not on the Throw a
  Seed play screen (or the window is too small — see below).
- The app is unsigned, so Windows SmartScreen may say "Windows protected your
  PC". Choose "More info" > "Run anyway". Some antivirus tools also flag
  PyInstaller executables; this is a false positive.
- No installer, no registry entries, no data is written outside this folder.

WINDOW SIZE
-----------
Recognition adapts to the Roblox window size. It has been tested at maximised,
1400x900, 960x599 and 800x600 client sizes. Very small windows (below roughly
800x600) leave the game's UI unreadable and are not supported.

WHAT IS IN THIS FOLDER
----------------------
Throw a Seed Assistant.exe    the application (transparent overlay UI)
flutter_windows.dll, data\    its Flutter runtime and assets
engine\                       the bundled detection engine (python + opencv)
LICENSES\                     third-party license notices

TROUBLESHOOTING
---------------
"Engine missing" — the ZIP was not extracted completely, or the engine folder
was moved. Extract the whole ZIP again.
"Engine offline"  — the engine stopped; click the refresh icon in the settings,
or restart the app.
Nothing is detected — make sure Roblox is in the Throw a Seed game, not the
Roblox home page, and that the window is not covered by a fullscreen browser.
Clicks are not happening — another window has the focus. Click the game once;
the app deliberately never steals focus from your desktop.
