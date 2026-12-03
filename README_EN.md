<p align="center">
  <img src="assets/app_logo.png" alt="BattDock" width="84" height="84">
</p>

<h1 align="center">BattDock</h1>

<p align="center">A lightweight, read-only battery monitor for wireless peripherals on Windows that requires no vendor driver suite.</p>

<p align="center">
  <a href="https://github.com/edwin99701/BattDock/releases/latest"><img src="https://img.shields.io/github/v/release/edwin99701/BattDock?style=flat&amp;label=Release&amp;color=0969da" alt="Latest stable release"></a>
  <a href="#download"><img src="https://img.shields.io/badge/Windows-10%20%2F%2011-0969da?style=flat" alt="Windows 10/11 compatibility"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-57606a?style=flat" alt="MIT License"></a>
</p>

<p align="center">
  <strong><a href="https://github.com/edwin99701/BattDock/releases/latest">Download latest release</a></strong> ·
  <a href="SUPPORTED_DEVICES.md">Supported devices</a> ·
  <a href="README.md">中文</a>
</p>

<p align="center">
  <a href="docs/screenshots/v3.1.1/hero-dark-taskbar.png"><img src="docs/screenshots/v3.1.1/hero-dark-taskbar.png" alt="Dark main window with the always-visible Windows taskbar battery strip" width="960"></a><br>
  <sub>BattDock v3.1.1 · Windows 11 · VGN F2 Pro Max (2.4GHz · 85%)</sub>
</p>

## Key features

<table>
  <tr>
    <td width="50%" valign="top"><strong>Wireless battery monitoring</strong><br>See battery levels and charging status for supported peripherals in one place. On Windows 11, the main process has a measured idle working set of about 10 MB.</td>
    <td width="50%" valign="top"><strong>Windows taskbar battery strip</strong><br>Keep battery levels visible in the taskbar with an optional strip that falls back to the system tray when space runs out.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><strong>Floating desktop widget</strong><br>Keep battery levels on the desktop or dock the widget at either side of the screen to collapse it into a compact capsule.</td>
    <td width="50%" valign="top"><strong>One card per dual-mode device</strong><br>A supported peripheral connected via both USB and 2.4 GHz appears on a single card with its charging status.</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><strong>Last known level during sleep</strong><br>BattDock keeps the last valid battery reading while the device is asleep and still connected.</td>
    <td width="50%" valign="top"><strong>In-app updates</strong><br>Download new releases from the app and resume a download when it switches mirrors.</td>
  </tr>
</table>

The single-window Fluent interface supports light, dark, and system themes. Choose from six built-in icon types or a local image, and set up three levels of low-battery alerts.

## Screenshots

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/screenshots/v3.1.1/light-main-floating.png"><img src="docs/screenshots/v3.1.1/light-main-floating.png" alt="Light main window and floating desktop widget" width="440"></a><br>
      <sub>Light main window and floating desktop widget</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/screenshots/v3.1.1/dark-settings-hover.png"><img src="docs/screenshots/v3.1.1/dark-settings-hover.png" alt="Dark settings and tray hover popup" width="440"></a><br>
      <sub>Dark settings and tray hover popup</sub>
    </td>
  </tr>
</table>

<details>
<summary>View 3 more screenshots</summary>

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/screenshots/v3.1.1/dark-settings-devices.png"><img src="docs/screenshots/v3.1.1/dark-settings-devices.png" alt="Device management in dark mode" width="440"></a><br>
      <sub>Device management in dark mode</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/screenshots/v3.1.1/light-settings-devices.png"><img src="docs/screenshots/v3.1.1/light-settings-devices.png" alt="Device management in light mode" width="440"></a><br>
      <sub>Device management in light mode</sub>
    </td>
  </tr>
</table>

<p align="center">
  <a href="docs/screenshots/v3.1.1/dark-floating-widget.png"><img src="docs/screenshots/v3.1.1/dark-floating-widget.png" alt="Dark floating desktop widget and taskbar battery strip" width="960"></a><br>
  <sub>Dark floating desktop widget and taskbar battery strip</sub>
</p>
</details>

## Device compatibility

**478 supported device entries** · **789 unique VID/PID pairs**

BattDock also reads battery status through standard Bluetooth, HID, and XInput battery interfaces. The [supported devices list](SUPPORTED_DEVICES.md) distinguishes hardware-verified devices from implemented protocols awaiting testing on physical devices.

## Download

Requires Windows 10 22H2 x64 or Windows 11 x64.

- [Windows installer (Setup.exe)](https://github.com/edwin99701/BattDock/releases/latest) · Run the installer after downloading.
- [Windows x64 portable edition (Portable.zip)](https://github.com/edwin99701/BattDock/releases/latest) · Extract the archive and run `BattDock.exe`.

## Documentation

[Changelog](CHANGELOG.md) · [Supported devices](SUPPORTED_DEVICES.md) · [Third-party notices](THIRD_PARTY_LICENSES.md)<br>
[Architecture](docs/PROJECT_CONTEXT.md) · [Development progress](docs/PROGRESS.md) · [Project maintenance](AGENTS.md)
