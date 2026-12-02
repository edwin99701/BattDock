<div align="center">

<img src="assets/app_logo.png" width="96" height="96" alt="BattDock icon" />

# BattDock

**See your wireless peripherals' battery levels in one window, without vendor driver suites.**

[![GitHub Release](https://img.shields.io/github/v/release/edwin99701/BattDock?style=flat-square)](https://github.com/edwin99701/BattDock/releases/latest)
[![Windows 10 / 11](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D4?style=flat-square)](https://github.com/edwin99701/BattDock/releases/latest)
[![MIT License](https://img.shields.io/badge/License-MIT-2EA043?style=flat-square)](LICENSE)

[简体中文](README.md) · **English**

**[Download v3.0.0 installer](https://github.com/edwin99701/BattDock/releases/download/v3.0.0/BattDock-v3.0.0-Setup.exe)** · [Download portable ZIP](https://github.com/edwin99701/BattDock/releases/download/v3.0.0/BattDock-v3.0.0-Windows-x64-Portable.zip) · [Find your device](SUPPORTED_DEVICES.md)

</div>

BattDock brings battery readings for mice, keyboards, headsets, game controllers, and Bluetooth speakers together on Windows 10 and 11. It reads battery and charging status through Windows Bluetooth, HID, and XInput while preserving device DPI, polling rates, lighting, and firmware settings.

## Highlights in v3.0.0

- **One window, Microsoft Fluent styling.** Switch between the device list and settings in a single window. Choose light, dark, or system appearance. Compatible earbuds can show separate readings for the left bud, right bud, and case when the device provides them.
- **About 10 MB for the idle background process.** This is the measured working set of the main process after a silent startup on Windows 11 x64. Opening the window, loading the catalog, or running WebView2 can increase memory usage.
- **430+ catalog entries with documented matching rules.** The release ships with 449 entries and 750+ VID/PID identifiers (747 direct IDs plus 15 additional child IDs reported by receivers). Generic Bluetooth, HID, and XInput can read other devices that expose compatible battery data. [Supported device index](SUPPORTED_DEVICES.md#当前完整匹配索引)
- **Custom device icons across four surfaces.** Pick from six built-in icons or crop a local image. The main window, desktop widget, tray hover panel, and low-battery alerts share that icon.
- **Three native Win32 tray styles.** Choose a horizontal battery, a vertical battery, or a number. Hover to see individual battery and charging states.
- **An edge-docked battery widget.** Dock it to the left or right and let it collapse into a slim battery bar that fills from the bottom. Hover to expand it. The widget supports multiple devices, a position lock, and adjustable opacity.
- **Low-battery alerts that keep focus where it is.** The compact card appears briefly. Three alert thresholds can be overridden per device.
- **Four-thread segmented updates.** When the server supports HTTP Range, BattDock downloads segments in parallel and switches sources on slow connections. It verifies SHA-256 before installation and supports in-place rollback and automatic restart. [Changelog](CHANGELOG.md)

## Screenshots

<table>
  <tr>
    <td width="50%" align="center"><img src="docs/screenshots/main-light.png" alt="BattDock in light mode with physical VGN hardware" /><br /><sub>Light mode · VGN hardware capture</sub></td>
    <td width="50%" align="center"><img src="docs/screenshots/main-dark.png" alt="BattDock demo in dark mode" /><br /><sub>Dark mode · multi-device demo</sub></td>
  </tr>
</table>

These earlier-version screenshots show the themes and device cards. The devices in the dark-mode screenshot are demonstration data. [Tray battery display](docs/screenshots/tray-battery.png) · [Desktop widget](docs/screenshots/floating-widget.png) · [Low-battery alert](docs/screenshots/low-battery-alert.png)

## Compatibility and validation

| Validation level | Coverage |
| --- | --- |
| **Verified on physical hardware** | VGN Dragonfly F2 Pro Max over its 2.4 GHz receiver and wired USB. |
| **Protocol implemented, awaiting community hardware verification** | Catalog matches with read-only protocol support and automated validation. Actual results depend on the model, firmware, and connection. |
| **Protocol known but unimplemented, or currently unsupported** | The catalog identifies devices that need verified read-only reports, additional runtime components, or a usable battery channel. |

Bluetooth readings depend on the device exposing valid battery data to Windows. Separate readings for some earbuds require optional BLE components. When a USB-audio-only receiver exposes no readable battery channel or a sleeping device supplies no valid sample, BattDock displays `—`. [Full device list, pinned sources, and validation status](SUPPORTED_DEVICES.md)

## Installation and updates

- **Requirements.** Windows 10 22H2 x64 or Windows 11 x64 with Microsoft Edge WebView2 Runtime. The published packages run without a separate Python installation. Runtime testing was completed on Windows 11. Physical Windows 10 validation is pending.
- **Installer.** Run `BattDock-v3.0.0-Setup.exe`. **Portable ZIP.** Extract the full folder and open `BattDock.exe`. Verify downloads with [SHA256SUMS.txt](https://github.com/edwin99701/BattDock/releases/download/v3.0.0/SHA256SUMS.txt).
- **Settings and updates.** Enable silent startup in General settings and check for updates under About. Personal settings are stored in `%LOCALAPPDATA%\BattDock\config.json`.

## Development and feedback

Source development on Windows requires Python 3.12+. Run these commands from the repository root.

```powershell
python -m pip install -r requirements.txt
python mouse_battery_app.py
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_test.ps1 -Version v3.0.0-test.1 -Package None
```

You can also double-click [启动BattDock.vbs](启动BattDock.vbs) to launch from source without a console. The maintainer guides are in Chinese. [Contributor rules](AGENTS.md) · [Architecture](docs/PROJECT_CONTEXT.md) · [Progress](docs/PROGRESS.md) · [Testing and artifacts](docs/TEST_ARTIFACTS.md) · [Release checklist](docs/RELEASE_CHECKLIST.md)

Export redacted diagnostics from About when reporting a device problem. Review attachments for serial numbers, personal file paths, or other sensitive information before posting. [Report a bug](.github/ISSUE_TEMPLATE/bug_report.md) · [Request device support](.github/ISSUE_TEMPLATE/device_support.md)

BattDock is released under the MIT license. [Project license](LICENSE) · [Third-party licenses and protocol references](docs/THIRD_PARTY_LICENSES.md)
