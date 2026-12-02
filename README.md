<div align="center">

<img src="assets/app_logo.png" width="96" height="96" alt="BattDock 图标" />

# BattDock

**在一个窗口查看无线外设电量，无需安装厂商驱动套件。**

[![GitHub Release](https://img.shields.io/github/v/release/edwin99701/BattDock?style=flat-square)](https://github.com/edwin99701/BattDock/releases/latest)
[![Windows 10 / 11](https://img.shields.io/badge/Windows-10%20%2F%2011-0078D4?style=flat-square)](https://github.com/edwin99701/BattDock/releases/latest)
[![MIT License](https://img.shields.io/badge/License-MIT-2EA043?style=flat-square)](LICENSE)

**简体中文** · [English](README_EN.md)

**[下载 v3.0.0 安装版](https://github.com/edwin99701/BattDock/releases/download/v3.0.0/BattDock-v3.0.0-Setup.exe)** · [下载便携版](https://github.com/edwin99701/BattDock/releases/download/v3.0.0/BattDock-v3.0.0-Windows-x64-Portable.zip) · [查找支持设备](SUPPORTED_DEVICES.md)

</div>

BattDock 为 Windows 10 和 11 汇总鼠标、键盘、耳机、手柄和蓝牙音箱的电量。它通过 Windows 蓝牙、HID 和 XInput 读取电量与充电状态，保留设备原有的 DPI、回报率、灯光和固件配置。

## v3.0.0 亮点

- **微软 Fluent 风格单窗口**：设备列表和设置在同一个窗口切换，支持浅色、深色和跟随系统。分体耳塞在设备提供数据时可分别显示左耳、右耳与充电盒电量。
- **约 10 MB 的后台主进程工作集**：该数字来自 Windows 11 x64 的静默启动实测。打开窗口、载入清单或运行 WebView2 时，实际占用会随场景变化。
- **430+ 项明确登记的设备匹配**：随发布版附带 449 条清单记录，覆盖 750+ 个 VID/PID 标识（747 个直接标识，另有 15 个由接收器回报的子设备标识）。通用蓝牙、HID 与 XInput 可读取符合相应条件的外设。 [支持设备索引](SUPPORTED_DEVICES.md#当前完整匹配索引)
- **自定义图标四端同步**：每台设备可选用六种内置图标之一，或从本地图片裁切。主窗口、桌面悬浮窗、托盘悬停浮层和低电量提醒共用该图标。
- **三种原生 Win32 托盘样式**：横向电池、竖向电池和纯数字。鼠标悬停即可查看各设备电量与充电状态。
- **左右贴边的液面电量胶囊**：桌面悬浮窗靠左或靠右时可自动收成极细电量条，悬停展开。支持多设备、位置锁定与透明度调节。
- **不抢焦点的低电量提醒**：三级阈值支持按设备覆盖。极简提示卡短暂显示，适合游戏和全屏工作。
- **4 线程分片在线更新**：网络支持 HTTP Range 时并行分片，低速自动换源。更新经 SHA-256 校验后安装，支持同盘回滚与自动重启。 [更新日志](CHANGELOG.md)

## 界面预览

<table>
  <tr>
    <td width="50%" align="center"><img src="docs/screenshots/main-light.png" alt="BattDock 浅色主界面实拍" /><br /><sub>浅色模式 · VGN 实机画面</sub></td>
    <td width="50%" align="center"><img src="docs/screenshots/main-dark.png" alt="BattDock 深色主界面演示" /><br /><sub>深色模式 · 多设备演示</sub></td>
  </tr>
</table>

截图来自早期版本，展示设备卡片和主题。深色截图中的设备为界面演示。 [托盘电量状态](docs/screenshots/tray-battery.png) · [桌面悬浮窗](docs/screenshots/floating-widget.png) · [低电量提醒](docs/screenshots/low-battery-alert.png)

## 兼容性与验证

| 验证状态 | 范围 |
| --- | --- |
| **已通过实体设备验证** | VGN Dragonfly F2 Pro Max 的 2.4 GHz 接收器与 USB 有线连接。 |
| **协议已实现，待社区真机验证** | 已有只读协议实现与自动化验证的匹配项。实际效果取决于型号、固件和连接方式。 |
| **已知协议但尚未实现／暂不支持** | 缺少可验证的只读报告、需要额外运行环境或当前无法获取电量的设备，详见清单。 |

蓝牙电量依赖设备向 Windows 提供有效读数，部分分体耳塞的独立电量还依赖可选的 BLE 运行组件。纯 USB Audio 接收器若无可读的电量通道，或设备休眠且缺少有效读数，界面显示 `—`。 [完整型号、固定出处与验证状态](SUPPORTED_DEVICES.md)

## 安装与更新

- **系统要求**：Windows 10 22H2 x64 或 Windows 11 x64，需要 Microsoft Edge WebView2 Runtime。已发布的安装版和便携版可直接运行。Windows 11 已完成运行实测，Windows 10 实体机验收仍待补齐。
- **安装版**：运行 `BattDock-v3.0.0-Setup.exe`。**便携版**：解压整个目录，再运行 `BattDock.exe`。下载校验值见 [SHA256SUMS.txt](https://github.com/edwin99701/BattDock/releases/download/v3.0.0/SHA256SUMS.txt)。
- **设置与更新**：在「设置 → 常规设置」开启开机静默启动，在「设置 → 关于软件」检查更新。个人配置位于 `%LOCALAPPDATA%\BattDock\config.json`。

## 开发与反馈

Windows 源码开发需要 Python 3.12+。以下命令从仓库根目录运行。

```powershell
python -m pip install -r requirements.txt
python mouse_battery_app.py
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_test.ps1 -Version v3.0.0-test.1 -Package None
```

源码也可双击 [启动BattDock.vbs](启动BattDock.vbs) 无控制台运行。 [协作规范](AGENTS.md) · [项目架构](docs/PROJECT_CONTEXT.md) · [开发进度](docs/PROGRESS.md) · [测试与产物](docs/TEST_ARTIFACTS.md) · [发布检查](docs/RELEASE_CHECKLIST.md)

反馈外设问题时，可在「设置 → 关于软件」导出脱敏诊断。提交前请检查附件是否含有设备序列号、个人路径或其他敏感信息。 [Bug 反馈](.github/ISSUE_TEMPLATE/bug_report.md) · [设备适配申请](.github/ISSUE_TEMPLATE/device_support.md)

BattDock 以 MIT 许可发布。 [项目许可](LICENSE) · [第三方许可与协议来源](docs/THIRD_PARTY_LICENSES.md)
