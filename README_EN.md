# BattDock

A lightweight, driver-free, read-only battery monitor for wireless peripherals on Windows 10 and 11. The main process uses about 10 MB of RAM while idle in the background.

[Download latest release](https://github.com/edwin99701/BattDock/releases/latest) · [Supported devices](SUPPORTED_DEVICES.md) · [中文](README.md)

![Dark main window and always-visible Windows taskbar battery strip](docs/screenshots/v3.1.1/hero-dark-taskbar.png)

*BattDock v3.1.1 · Windows 11 · VGN F2 Pro Max (2.4GHz · 85%)*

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

![Light main window and floating desktop widget with the taskbar battery strip](docs/screenshots/v3.1.1/light-main-floating.png)

*BattDock v3.1.1 · Windows 11 · VGN F2 Pro Max (2.4GHz · 85%)*

![Dark settings, compact tray hover popup, and taskbar battery strip](docs/screenshots/v3.1.1/dark-settings-hover.png)

*BattDock v3.1.1 · Windows 11 · VGN F2 Pro Max (2.4GHz · 85%)*

[More v3.1.1 screenshots](docs/screenshots/v3.1.1/) · [Changelog](CHANGELOG.md) · [Maintenance docs](docs/PROJECT_CONTEXT.md) · [MIT License](LICENSE) · [Third-party notices](THIRD_PARTY_LICENSES.md)
