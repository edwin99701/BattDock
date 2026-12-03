# BattDock

A lightweight, driver-free, read-only battery monitor for wireless peripherals on Windows 10 and 11. The main process uses about 10 MB of RAM while idle in the background.

[Download latest release](https://github.com/edwin99701/BattDock/releases/latest) · [Supported devices](SUPPORTED_DEVICES.md) · [中文](README.md)

![Light main window and always-visible Windows taskbar battery strip](docs/screenshots/v3.1.1/hero-light-taskbar.png)

*BattDock v3.1.1 · Windows 11 25H2 · Light main window and taskbar battery strip*

## Battery at a glance

- **Optional taskbar battery strip.** Keep battery levels visible in the taskbar, with an automatic fallback to the system tray when space runs out.
- **One card per dual-mode device.** A supported device connected over both USB and 2.4 GHz appears once, with its charging status.
- **Last known level during sleep.** BattDock keeps the last valid reading while the peripheral sleeps and remains connected.
- **About 10 MB in the background.** This is the measured idle working set of the main process on Windows 11. Battery monitoring requires no vendor driver suite and leaves device settings and firmware untouched.

## Display and alerts

- A single Fluent window on Windows 10 and 11, with light, dark, and system themes. Choose from six built-in icon types or upload a local image for each device.
- A floating desktop widget that collapses into a battery capsule at either screen edge, plus compact three-level low-battery alerts.
- In-app updates resume downloads across mirrors.

## Device compatibility

BattDock covers **478 device models and 789 unique VID/PID pairs**, plus generic Bluetooth, HID, and XInput battery interfaces. The [supported devices list](SUPPORTED_DEVICES.md) distinguishes devices verified on physical hardware from implemented protocols awaiting community verification.

## Screenshots

![Main window in dark mode](docs/screenshots/v3.1.1/dark-mode.png)

*BattDock v3.1.1 · Windows 11 25H2 · Dark main window*

![Floating desktop widget showing the mouse asleep](docs/screenshots/v3.1.1/floating-widget.png)

*BattDock v3.1.1 · Windows 11 25H2 · Floating desktop widget*

[More v3.1.1 screenshots](docs/screenshots/v3.1.1/) · [Changelog](CHANGELOG.md) · [Maintenance docs](docs/PROJECT_CONTEXT.md) · [MIT License](LICENSE) · [Third-party notices](THIRD_PARTY_LICENSES.md)
