<p align="center">
  <img src="assets/app_logo.png" alt="BattDock" width="84" height="84">
</p>

<h1 align="center">BattDock</h1>

<p align="center">轻量、只读的 Windows 无线外设电量监控，免装厂商驱动套件。</p>

<p align="center">
  <a href="https://github.com/edwin99701/BattDock/releases/latest"><img src="https://img.shields.io/github/v/release/edwin99701/BattDock?style=flat&amp;label=Release&amp;color=0969da" alt="最新正式版"></a>
  <a href="#下载"><img src="https://img.shields.io/badge/Windows-10%20%2F%2011-0969da?style=flat" alt="兼容 Windows 10/11"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-57606a?style=flat" alt="MIT 许可证"></a>
</p>

<p align="center">
  <strong><a href="https://github.com/edwin99701/BattDock/releases/latest">下载最新版</a></strong> ·
  <a href="SUPPORTED_DEVICES.md">支持设备清单</a> ·
  <a href="README_EN.md">English</a>
</p>

<p align="center">
  <a href="docs/screenshots/v3.1.1/hero-dark-taskbar.png"><img src="docs/screenshots/v3.1.1/hero-dark-taskbar.png" alt="深色主窗口与 Windows 任务栏常显电量条" width="960"></a><br>
  <sub>BattDock v3.1.1 · Windows 11 · VGN F2 Pro Max (2.4GHz · 85%)</sub>
</p>

## 核心功能

<table>
  <tr>
    <td width="50%" valign="top"><strong>无线外设电量监控</strong><br>在一处查看支持设备的电量和充电状态。在 Windows 11 上，主进程后台闲置时的实测工作集约 10 MB。</td>
    <td width="50%" valign="top"><strong>Windows 任务栏电量条</strong><br>可选常显电量条，空间不足时自动回退到系统托盘。</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><strong>桌面悬浮窗</strong><br>在桌面上查看电量，也可将悬浮窗贴到左右边缘，收起为电量胶囊。</td>
    <td width="50%" valign="top"><strong>双模设备自动合卡</strong><br>支持的外设同时接入 USB 和 2.4 GHz 时，合为同一张卡片并显示充电状态。</td>
  </tr>
  <tr>
    <td width="50%" valign="top"><strong>休眠保留电量</strong><br>设备保持连接时，休眠期间继续显示上次有效电量。</td>
    <td width="50%" valign="top"><strong>在线更新</strong><br>从应用内下载新版，切换下载节点时可接续已有进度。</td>
  </tr>
</table>

Fluent 单窗口支持浅色、深色和跟随系统。可从 6 类内置图标中选择，也可用本地图片自定义设备图标。低电量提醒可设三级。

## 实机截图

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/screenshots/v3.1.1/light-main-floating.png"><img src="docs/screenshots/v3.1.1/light-main-floating.png" alt="浅色主窗口与桌面悬浮窗" width="440"></a><br>
      <sub>浅色主窗口与桌面悬浮窗</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/screenshots/v3.1.1/dark-settings-hover.png"><img src="docs/screenshots/v3.1.1/dark-settings-hover.png" alt="深色设置与托盘悬停浮层" width="440"></a><br>
      <sub>深色设置与托盘悬停浮层</sub>
    </td>
  </tr>
</table>

<details>
<summary>查看其余 3 张实机截图</summary>

<table>
  <tr>
    <td width="50%" align="center" valign="top">
      <a href="docs/screenshots/v3.1.1/dark-settings-devices.png"><img src="docs/screenshots/v3.1.1/dark-settings-devices.png" alt="深色设备管理" width="440"></a><br>
      <sub>深色设备管理</sub>
    </td>
    <td width="50%" align="center" valign="top">
      <a href="docs/screenshots/v3.1.1/light-settings-devices.png"><img src="docs/screenshots/v3.1.1/light-settings-devices.png" alt="浅色设备管理" width="440"></a><br>
      <sub>浅色设备管理</sub>
    </td>
  </tr>
</table>

<p align="center">
  <a href="docs/screenshots/v3.1.1/dark-floating-widget.png"><img src="docs/screenshots/v3.1.1/dark-floating-widget.png" alt="深色桌面悬浮窗与任务栏电量条" width="960"></a><br>
  <sub>深色桌面悬浮窗与任务栏电量条</sub>
</p>
</details>

## 设备兼容性

**478 项支持条目** · **789 个独立 VID/PID**

BattDock 也支持通过通用蓝牙、HID 和 XInput 电量接口读取设备状态。[支持设备清单](SUPPORTED_DEVICES.md)逐项区分「已通过实体设备验证」与「协议已实现，待实体设备验证」。

## 下载

适用于 Windows 10 22H2 x64 或 Windows 11 x64。

- [Windows 安装版（Setup.exe）](https://github.com/edwin99701/BattDock/releases/latest) · 下载后运行安装程序。
- [Windows x64 便携版（Portable.zip）](https://github.com/edwin99701/BattDock/releases/latest) · 解压后运行 `BattDock.exe`。

## 文档导航

[更新日志](CHANGELOG.md) · [支持设备清单](SUPPORTED_DEVICES.md) · [第三方许可](THIRD_PARTY_LICENSES.md)<br>
[技术架构](docs/PROJECT_CONTEXT.md) · [开发进度](docs/PROGRESS.md) · [项目维护规范](AGENTS.md)
