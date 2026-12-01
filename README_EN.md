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
  <img src="https://img.shields.io/badge/%E2%AC%87%20Download%20Latest-BattDock%20v2.8.0-111827?style=for-the-badge" alt="Download Latest BattDock" />
</a>

</div>

---

## Overview

**BattDock** is a lightweight desktop utility for Windows 10 and Windows 11 that monitors the real-time battery level of wireless mice, keyboards, headsets, and earbuds across multiple brands — without requiring bulky vendor suites running in the background.

- **Read-Only & Driverless**: Uses standard Windows HID and read-only Bluetooth APIs. Installs no kernel drivers and never writes DPI, polling rate, RGB, or firmware settings.
- **Transparent Limitations**: Bluetooth battery reading requires a Bluetooth adapter supported by Windows; asleep or unreachable devices show `—` rather than a fabricated `0%`.

---

## Key Features

- **Multi-Brand Support**: Hardware-verified on `VGN Dragonfly F2 Pro Max`, with built-in read-only adapters (unit-tested, awaiting physical hardware verification) for wireless mice, headsets, and keyboards across Logitech / ASTRO (HID++ 2.0, G headsets & Centurion), Razer (mice, 11 keyboards, BlackShark/Kraken/Barracuda headsets), SteelSeries (Arctis/Nova/Elite/GameBuds), Corsair (SLIPSTREAM, Void/HS70/HS80/Virtuoso), HyperX (Cloud Alpha/II/III/III S/Flight/Stinger, Pulsefire), ASUS ROG / TUF, JBL Quantum, EPOS, Audeze, AKG, Skullcandy, Jabra, Poly, Fractal Design Scape, MOONDROP GM01 Pro, Alienware AW920H, Sony INZONE / PULSE 3D, AULA / MCHOSE / AJAZZ / Attack Shark / CHERRY / Rongyuan / URX / VGN / VXE / ATK keyboards & headsets, Apple Magic Keyboard, MAC-aggregated Windows Bluetooth HFP/BLE devices (iKF, Edifier, Bose, Sennheiser, Keychron, NuPhy, Royal Kludge, Akko, etc.), and a read-only Standard USB HID Battery Strength (`0x06:0x20`) catch-all provider.
- **Native Win32 Dynamic System Tray Battery Icon & On-Demand Hover Popup**: Pixel-aligned native-style dynamic battery icon with linear fill, white-outlined charging bolt, light/dark taskbar adaptation and auto-recovery, paired with a non-activating compact battery hover popup (300ms show / 200ms hide, Win10/11 compatible) and a tray toggle for the floating widget.
- **3-Tier & Custom Low-Battery Alerts**: Default `30% / 20% / 10%` thresholds with hysteresis, per-device overrides, system sounds, and a compact 5-second top-most mini popup that never steals fullscreen/game focus.
- **Native Desktop Floating Widget**: Double-buffered WinForms overlay (zero extra WebView2 overhead) with single/multi-device rounded progress bars, DPI scaling, customizable opacity, size, position presets, custom label, and lock toggle.
- **Light / Dark / System Themes & Gentle Status Motion**: Clean Win10/11-compatible dual-window UI with native taskbar click-to-toggle minimization, aligned charging indicators, gentle breathing status indicators, and full reduced-motion support.
- **Built-In Online Updates**: Token-free GitHub Releases update checker with automatic CN mirror acceleration and silent GitHub fallback, SHA-256 verification, same-volume rollback, and zero-loss config preservation.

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

1. Go to [GitHub Releases](https://github.com/edwin99701/BattDock/releases/latest) and download **`BattDock-v2.8.0-Setup.exe`** (recommended Windows installer, supports custom drives/paths, standard Windows uninstall, and in-app auto-updates) or **`BattDock-v2.8.0-Windows-x64-Portable.zip`** (portable archive).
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
