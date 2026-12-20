# Fisch AFK Macro

Lightweight auto-fishing macro for **Roblox Fisch** written in Python (`mss` + `numpy` + `pynput` + `tkinter`), featuring computer vision minigame bar detection, PD controller, speed profiles, auto-equip rod on slot 1, and automatic reconnection.

## Features

- **GUI (`Tkinter`) + CLI mode (`--cli`)**
- **2 built-in profiles:**
  - `Fast / Clams (Roslit)` (`fast`): focused on fast farming / *Instant Catcher*.
  - `General / Hard (Boss / -90%)` (`general`): longer cast and higher timeouts for harder fish.
- **`Rod Control` field:** automatically adjusts the PD controller deadzone and stationary bar tolerance for rods with wider control bars.
- **Multi-resolution and multi-monitor:** proportional regions and scaled thresholds based on the selected monitor resolution (`800x600`, `1280x720`, `1920x1080`, etc.).
- **Auto-recovery:** checks for the fishing rod in slot 1, detects the Roblox disconnect screen (`Reconnect`), and saves diagnostic logs on repeated failures.

## System Compatibility

| System | Status | Notes |
|---|---|---|
| **Linux (X11)** | ✅ Tested | Tested in practice on XFCE/X11 (`800x600`). |
| **Windows 10/11** | ⚠️ Untested | Theoretical support in code (includes DPI scaling adjustment), not yet validated in practice. |
| **macOS** | ⚠️ Untested | Theoretical support; requires *Screen Recording* and *Accessibility* permissions for terminal/Python. |
| **Linux (Wayland)** | ❌ Limited | Wayland compositors block global screen capture/input from `mss`/`pynput`; use an **X11/Xorg** session. |

## Installation

```bash
git clone https://github.com/guifontdev-cmd/fisch-macro
cd fisch-macro
pip install -r requirements.txt
```

> **Linux Note:** if `tkinter` is not bundled with your Python installation, install the `tk` / `python3-tk` package for your distribution.

## Usage

Keep the game in fullscreen or maximized window mode on your chosen monitor, with the fishing rod equipped in **slot 1** of your hotbar.

- **With GUI:**
  ```bash
  python3 fisch_macro.py
  ```
- **Terminal only (CLI):**
  ```bash
  python3 fisch_macro.py --cli --profile fast --monitor 1
  ```

### Global Hotkeys
- **`F6`**: Start / Pause
- **`F7`**: Stop macro

## Notes & Limitations

- **Development:** Project structured with AI assistance and tested in practice on Linux (XFCE/X11).
- **Current focus:** Optimized for fast farming (Clams/Roslit) and general fishing with standard white bars. Very aggressive fish or special mechanics may require tuning the control parameters.
- **Disclaimer:** Using macros may violate Roblox Terms of Service. Use at your own risk.
