<div align="center">

<img src="assets/app_logo.png" width="96" height="96" alt="BattDock Logo" />

# BattDock

**A lightweight Windows battery monitor for wireless mice, keyboards, headsets, and other peripherals.**

[![Release](https://img.shields.io/github/v/release/edwin99701/BattDock?label=Release&style=flat-square&color=111827)](https://github.com/edwin99701/BattDock/releases/latest)
[![Windows](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D6?style=flat-square)](https://github.com/edwin99701/BattDock/releases/latest)
[![License](https://img.shields.io/github/license/edwin99701/BattDock?label=Open%20Source&style=flat-square&color=16A34A)](./LICENSE)
[![Downloads](https://img.shields.io/github/downloads/edwin99701/BattDock/total?label=Downloads&style=flat-square&color=2563EB)](https://github.com/edwin99701/BattDock/releases)

[简体中文](./README.md) · **English**

<br />

<a href="https://github.com/edwin99701/BattDock/releases/latest">
  <img src="https://img.shields.io/badge/%E2%AC%87%20Download%20Latest-BattDock%20v3.1.1-111827?style=for-the-badge" alt="Download Latest BattDock" />
</a>

</div>

---

## Overview

**BattDock** is a lightweight desktop utility for Windows 10 and Windows 11 that monitors the real-time battery level of wireless mice, keyboards, headsets, and earbuds across multiple brands — without requiring bulky vendor suites running in the background.

- **Read-Only & Driverless**: Uses standard Windows HID and read-only Bluetooth APIs. Installs no kernel drivers and never writes DPI, polling rate, RGB, or firmware settings.
- **Transparent Limitations**: Bluetooth battery reading requires a Bluetooth adapter supported by Windows; asleep or unreachable devices show `—` rather than a fabricated `0%`.

---

## Key Features

- **478 Device Entries (789 VID:PIDs) & Bidirectional Catalog Sync**: Hardware-verified on `VGN Dragonfly F2 Pro Max`, with built-in read-only adapters (unit-tested, awaiting physical hardware verification) covering 478 entries across 72 brand groups (mice, keyboards, headsets, earbuds, gamepads, and Bluetooth speakers), synced directly between adapters, `SUPPORTED_DEVICES.md`, and lazy-loaded UI data.
- **Optional Taskbar Battery Strip & Native 3-Style System Tray**: Transparent borderless taskbar strip (up to 4 devices with sleek solid icons or custom rounded avatars, automatic tray mutex with zero-gap handoff, third-party taskbar widget avoidance, Z-order recovery, and fullscreen hiding), backed by native Win32 horizontal/vertical/numeric tray icons and a compact hover popup.
- **Dual-Mode Merging, Sleep Retention & Fast Charge Detection**: Automatically merges wired + 2.4GHz channels of the same peripheral into one card, preserves last valid battery while physically connected and asleep across all UI surfaces, and detects charging rapidly without moving the mouse.
- **Custom Device Icons & Synchronized 3-Tier Alerts**: 6 built-in solid icons plus cropped local image uploads (isolated `--pick-icon-dialog` subprocess), unified global & per-device 3-tier dropdowns with individual tier toggles, and a non-activating 5-second top-most mini popup.
- **Native Desktop Floating Widget & Low Background Footprint**: Double-buffered WinForms overlay with multi-device bars, edge auto-hide capsule, and automatic background working-set trimming (~10 MB idle main-process working set).
- **Single-Window Microsoft Fluent Minimalist UI**: Clean light/dark/system single-window dual-view UI (`800×520`), WinUI 3 connected pill navigation, reduced-motion support, and native taskbar click-to-toggle minimization.
- **Resumable Cross-Node Online Updates**: Token-free GitHub Releases updater with 2.5s parallel mirror/GitHub speed race, single-stream `.part` Range resume across nodes without progress reset, instant cancellation, SHA-256 & Zip Slip verification, same-volume rollback, and automatic cleanup of all temporary update artifacts.

---

## Screenshots

> Captured from actual **BattDock** runs (primary visuals from `v2.4.0`). The Dark Mode screenshot shows a **demo multi-device view** to illustrate unified device icons, card layouts, and split-earbud indicators (see [`SUPPORTED_DEVICES.md`](./SUPPORTED_DEVICES.md) for actual hardware verification status).

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/main-light.png" alt="BattDock Main Window Light" /><br />
      <sub><b>Main Window · Light Mode</b> (Real VGN hardware)</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/main-dark.png" alt="BattDock Main Window Dark Demo" /><br />
      <sub><b>Main Window · Dark Mode</b> (Multi-device demo)</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="docs/screenshots/settings.png" alt="BattDock Settings" /><br />
      <sub><b>Settings Center</b></sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/screenshots/supported-devices.png" alt="BattDock Supported Devices" /><br />
      <sub><b>Supported Devices</b> (Collapsible brand catalog)</sub>
    </td>
  </tr>
</table>

---

## Download & Installation

1. Go to [GitHub Releases](https://github.com/edwin99701/BattDock/releases/latest) and download **`BattDock-v3.1.1-Setup.exe`** (recommended Windows installer, supports custom drives/paths, standard Windows uninstall, and in-app auto-updates) or **`BattDock-v3.1.1-Windows-x64-Portable.zip`** (portable archive).
2. Run the installer or extract the ZIP and launch **`BattDock.exe`** (requires Windows 10 22H2 x64+ or Windows 11 x64).
3. Settings are stored in `%LOCALAPPDATA%\BattDock\config.json` and preserved across updates. Legacy `VGNMouseBattery` configurations and autostart entries migrate automatically on first launch.

---

## Development

```powershell
pip install -r requirements.txt
powershell -ExecutionPolicy Bypass -File .\build_test.ps1 -Version v2.7.8-test.1 -Package None
python mouse_battery_app.py
powershell -ExecutionPolicy Bypass -File .\build_test.ps1 -Version v2.7.8-test.1
```

See [managed test builds and QA](./TEST_ARTIFACTS.md) for artifact retention and cleanup.

## License

Released under the [MIT License](./LICENSE). See [THIRD_PARTY_LICENSES.md](./THIRD_PARTY_LICENSES.md) for third-party libraries and protocol references.
