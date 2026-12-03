# BattDock

Windows 10/11 上轻量、免驱、只读的无线外设电量监控工具，主进程后台常驻内存约 10 MB。

[下载最新版](https://github.com/edwin99701/BattDock/releases/latest) · [查看支持设备](SUPPORTED_DEVICES.md) · [English](README_EN.md)

![深色主窗口与 Windows 任务栏常显电量条](docs/screenshots/v3.1.1/hero-dark-taskbar.png)

*BattDock v3.1.1 · Windows 11 · VGN F2 Pro Max (2.4GHz · 85%)*

## 核心体验

- **任务栏随时看电量。** 可选开启常显电量条，空间不足时自动回退到系统托盘。
- **双模设备插线自动合卡。** 支持的外设同时通过有线和 2.4 GHz 连接时只显示一张卡片，并识别充电状态。
- **休眠保留上次有效电量。** 设备仍连接并读到过有效电量时，休眠期间继续显示该读数。
- **后台常驻约 10 MB。** 电量读取无需厂商驱动套件，也不会修改外设设置或固件。内存为 Windows 11 主进程闲置时的实测工作集。

## 显示与提醒

- Windows 10/11 单窗口 Fluent 界面，支持浅色、深色和跟随系统。每台外设可选 6 类内置图标或上传本地图片。
- 桌面悬浮窗可在左右屏幕边缘收起为电量胶囊。低电量时可用紧凑的三级提醒。
- 在线更新支持跨节点断点续传。

## 设备兼容性

覆盖 **478 项型号、789 个独立 VID/PID**，并支持通用蓝牙、HID 和 XInput 电量接口。[支持设备清单](SUPPORTED_DEVICES.md)逐项标注「已真机验证」与「协议已实现，待社区验证」。

## 实机图集

![浅色主窗口、桌面悬浮窗与任务栏电量条](docs/screenshots/v3.1.1/light-main-floating.png)

*BattDock v3.1.1 · Windows 11 · VGN F2 Pro Max (2.4GHz · 85%)*

![深色设置页、紧凑托盘悬停浮层与任务栏电量条](docs/screenshots/v3.1.1/dark-settings-hover.png)

*BattDock v3.1.1 · Windows 11 · VGN F2 Pro Max (2.4GHz · 85%)*

[更多 v3.1.1 实机截图](docs/screenshots/v3.1.1/) · [更新日志](CHANGELOG.md) · [维护文档](docs/PROJECT_CONTEXT.md) · [MIT 许可证](LICENSE) · [第三方许可](THIRD_PARTY_LICENSES.md)
