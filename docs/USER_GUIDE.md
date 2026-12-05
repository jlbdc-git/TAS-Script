# TAS-Script User Guide

## Introduction

**TAS-Script** is a Windows desktop application that helps you play the "Throw a Seed" Roblox game by Fish Time Studios. It provides visual assistance to identify the optimal moment for a +20 power bonus throw.

The application works by:
- Detecting the vertical power gauge in the Roblox game window
- Tracking a white horizontal moving indicator bar within the gauge
- Identifying when the bar reaches the green "optimal throw zone" at the top
- Providing on-screen status so you can time your manual throw

**Important:** TAS-Script provides visual timing assistance only. It does not automate mouse clicks or bypass any game systems.

## Before You Start

### System Requirements
- Windows 10 or Windows 11 (64-bit)
- A mouse (for manual clicks when you decide to throw)
- Roblox installed and running
- The "Throw a Seed" game open in Roblox

### Roblox Requirements
- Launch the "Throw a Seed" game from the Roblox website or app
- Make sure you are on the actual gameplay screen (not the Roblox home page)
- The game window should be visible and not fully covered by other windows

### Preparation
1. Download `TAS-Script.zip` from the project source
2. Save it to a folder where you can easily find it (e.g., your Documents folder or Desktop)

## Downloading the Application

1. Obtain `TAS-Script.zip` from the project repository or release page.
2. Save the ZIP file to a location you can remember.
3. **Note:** The ZIP file is approximately 70 MB. Do not try to run the application directly from inside the ZIP file.

## Extracting the ZIP

1. **Right-click** on the `TAS-Script.zip` file.
2. Select **Extract All...** (or "Extract Here").
3. Choose a folder location for the extracted files.
4. **Important:** Make sure the extraction creates a folder structure like this:
   ```
   TAS-Script/
   ├── Throw a Seed Assistant.exe
   ├── flutter_windows.dll
   ├── data/
   │   └── (Flutter runtime files)
   ├── engine/
   │   ├── throw_seed_engine.exe
   │   └── assets/templates/ (16 PNG files)
   └── LICENSES/ (third-party notices)
   ```
5. If you see only a single file or a different structure, the ZIP may not have extracted correctly. Try again.

**Why extract to a folder rather than running from the ZIP?**
- The application needs the `engine/` and `data/` folders to be next to the executable.
- Running from inside the ZIP may cause the engine to fail to start.
- Extraction ensures all files are accessible and the application works correctly.

## Opening the Application

1. Open the extracted folder.
2. Find the file **`Throw a Seed Assistant.exe`** (the application icon).
3. **Double-click** `Throw a Seed Assistant.exe`.

### Windows Security Warning
If Windows SmartScreen shows a warning like "Windows protected your PC":
- Click **More info** (or "Show more").
- Click **Run anyway**.

Some antivirus tools flag PyInstaller executables as a false positive. This is expected because the application is digitally unsigned. Running it is safe if you downloaded it from the official source.

### If the Application Does Not Open
- Make sure you extracted the ZIP to a folder, not just opened it inside the ZIP.
- Make sure you have at least Windows 10/11 (64-bit).
- Make sure Roblox is running and you are on the "Throw a Seed" gameplay screen.
- Try right-clicking `Throw a Seed Assistant.exe` and selecting **Run as administrator**.
- If still not opening, check the Troubleshooting section below.

## Preparing Roblox

1. Open Roblox and launch the **Throw a Seed** game.
2. Wait for the game to load and you to be on the gameplay screen.
3. The game window should show the power gauge (a vertical rectangular bar) and the moving white indicator bar.

**Window setup tips:**
- If the game window is maximized, that works best.
- If you resize the window, the application will adapt to the new size.
- Very small windows (below roughly 800x600 pixels client area) are not supported — the game's UI may become unreadable.

## Using TAS-Script

Once the application is open, you'll see a small transparent overlay panel in the top-right area of your screen (or near the Roblox window). The panel has a green dot indicator and several controls.

### Interface Overview

The overlay panel shows:
- A green dot when Roblox is detected (turns red if not detected)
- Robust status indicators for game detection, gauge detection, and automation
- Sensitivity slider for adjusting detection sensitivity
- Lock/Unlock, Overlay attach/detach, and Activate/Stop controls

### Step-by-Step Usage

**1. Start the application**
- Double-click `Throw a Seed Assistant.exe` as described above.
- Wait a moment for the application to start the detection engine.
- The green dot on the panel should turn **green** if Roblox is detected. If it's red, see Troubleshooting.

**2. Lock the automation window** (optional but recommended)
- Click the **Lock** button on the panel.
- This pins the automation to the current Roblox window.
- If you move or resize the Roblox window, the panel will follow it.
- The panel will show "LOCKED" status when this is active.
- To unlock, click **Lock** again.

**3. Attach the overlay to Roblox**
- Click the **Overlay** button.
- The panel will attach itself to the Roblox window.
- You can now drag the panel inside the game window if you want.
- The overlay is designed to be "non-intrusive" — it does not take keyboard focus away from the game.

**4. Start monitoring**
- Click the **Activate** button.
- The panel will start monitoring the gauge.
- The status will change from "Roblox not detected" to "Roblox detected" once the game is found.
- If "Game not recognised" appears, make sure you are on the "Throw a Seed" gameplay screen in Roblox, not the Roblox home page.

**5. Observe the status**
- The panel will show the current state:
  - **Green**: "Roblox and Throw a Seed detected" — Both the gauge and bar are found
  - **Orange**: "Roblox detected - Throw a Seed not confirmed" — The gauge is found but the white bar is not detected (this can happen if the window is very small or sensitivity needs adjustment)
  - **Red**: "Roblox not detected" — The game window could not be found

**6. Adjust sensitivity (if needed)**
- If the status is orange or detection seems wrong, use the **Tune** button/menu to open settings.
- Move the **Sensitivity** slider (0.0 to 1.0).
- Higher values make detection more sensitive; lower values make it less sensitive.
- The default value works for most situations.

**7. Stop automation**
- When you're done, click the **STOP** button.
- This stops the monitoring and resets the application.
- The counters and status will reset.

**8. Close the application**
- Click the **X** (close) button on the panel, or
- Press the **Quit** shortcut if configured.
- The engine will shut down cleanly.

## Troubleshooting

### Common Problems and Solutions

| Problem | Solution |
|---------|----------|
| **Application does not open** | - Make sure you extracted the ZIP to a folder<br>- Try "Run as administrator"<br>- Ensure Roblox is running and on the Throw a Seed gameplay screen |
| **White screen / blank panel** | - This is usually temporary. Wait a few seconds for the engine to start.<br>- If it persists, try closing and reopening the application. |
| **"Engine missing" error** | - The ZIP was not extracted completely.<br>- Re-extract the entire ZIP to a folder.<br>- Make sure the `engine/` folder is next to `Throw a Seed Assistant.exe`. |
| **"Engine offline"** | - The engine stopped running.<br>- Click the refresh icon in the settings menu to restart the engine. |
| **Nothing is detected** | - Make sure Roblox is on the "Throw a Seed" gameplay screen (not home page).<br>- Make sure the game window is not fully covered by another window.<br>- Try adjusting the sensitivity slider.<br>- Make sure the window is at least 800x600 pixels in client area. |
| **Clicks are not happening** | - The application deliberately does not steal focus from your desktop.<br>- Click the Roblox window once to give it focus, then try again.<br>- The app only provides visual assistance; it does not auto-click. |
| **Application pauses because Roblox is not in focus** | - The application requires the Roblox window to be the foreground window for clicks.<br>- Bring the Roblox window to the front and click it once. |
| **Sensitivity slider has no effect** | - Sensitivity adjustments may take a few seconds to take effect.<br>- If the problem persists, try restarting the application. |

### Important Safety and Usage Notes

- **Visual assistance only:** TAS-Script provides visual timing assistance by detecting the gauge and indicating when the white bar is in the optimal position. It does not automatically click, send keyboard input, or perform any actions in the game.
- **Foreground required:** The application only works when the Roblox game window is in the foreground. It does not work in the background.
- **No anti-cheat bypass:** TAS-Script does not bypass any anti-cheat systems or security features in Roblox or the game.
- **Single-monitor capture:** The application captures the primary monitor's screen. If you are using a multi-monitor setup, make sure the Roblox window is on your primary monitor.
- **Resolution support:** The application has been tested at maximized, 1400x900, 960x599, and 800x600 client sizes. Very small windows (below roughly 800x600) are not supported.
- **Unsigned executable:** The application is not code-signed. Windows SmartScreen may warn you; choose "Run anyway" if you trust the source. Some antivirus tools may flag the PyInstaller-based executable as a false positive.

### Closing the Application Safely

1. Click the **STOP** button to stop monitoring.
2. Wait a moment for the engine to shut down cleanly.
3. Click the **X** close button, or select **Quit** from the menu.
4. The engine process will terminate within a few seconds.

## FAQ (Frequently Asked Questions)

**Q: Do I need to install anything?**
A: No. The application is portable — just extract the ZIP and run the executable. No installation, no Python, no Flutter, no extra software required.

**Q: Do I need a powerful computer?**
A: No. The application runs on any Windows 10/11 computer with a reasonably modern GPU. It does not require high-performance hardware.

**Q: Can I use this on a laptop?**
A: Yes, as long as the laptop runs Windows 10/11 (64-bit) and has Roblox with the "Throw a Seed" game running.

**Q: What if the white bar is not detected?**
A: Try adjusting the sensitivity slider. If the window is very small (below 800x600 client area), detection may not work because the game's UI becomes too small to read.

**Q: Is this an auto-clicker or macro?**
A: No. TAS-Script provides visual timing assistance only. It does not automatically click or perform any actions in the game.

**Q: Can I use this with other Roblox games?**
A: No. TAS-Script is specifically designed for the "Throw a Seed" game by Fish Time Studios. The template matching and detection logic is tailored to that game's UI.

## Getting Help

If you experience issues not covered in this guide:
- Make sure you are following all steps in order.
- Review the Troubleshooting table above.
- Ensure you have the latest version of the application.
- If the problem persists, check that you are running the latest version and that Roblox's "Throw a Seed" game is running correctly.

---

*This guide was created to help new users install, launch, and use TAS-Script without needing technical expertise. Read all sections before first use, especially the Safety and Usage Notes.*