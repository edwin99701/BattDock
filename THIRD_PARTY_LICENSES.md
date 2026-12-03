# 开源协议参考与第三方许可证声明（THIRD_PARTY_LICENSES）

本项目的架构设计与多品牌协议适配严格遵守开源许可证合规要求。在参考任何第三方开源项目前均已核查其 LICENSE 文件。

---

## 一、开源协议参考仓库核查记录

无线键盘与办公外设专项仅提取 MyFinder（AGPL-3.0）及 Solaar（GPL-2.0）的公开设备标识、查询报文与响应字段，使用 BattDock 独立实现。ckb-next、BrimDeck、BatteryTray 与 Linux 用于交叉核对候选。 [固定来源与验证状态](SUPPORTED_DEVICES.md#12-无线键盘与办公电竞外设专项)

| 参考仓库 | 许可证 | 使用方式与合规说明 |
| :--- | :--- | :--- |
| [`qu1ncky/BatteryTray`](https://github.com/qu1ncky/BatteryTray) | **MIT License** | 参考了其公开整理的 Logitech HID++/Centurion、ASTRO、Razer（鼠标/键盘/无线耳机）、SteelSeries、Corsair（SLIPSTREAM/Bragi/Wireless v2）、HyperX、ASUS ROG、Sony INZONE / PULSE 3D、JBL Quantum、EPOS、Airoha RACE、Alienware AW920H、Poly BT600、Jabra GN、Fractal Design Scape、MOONDROP GM01 Pro、CompX BY / SONiX / Evision / Semico / 荣元 Rongyuan / URX Core75 / MCHOSE / Apple Magic Keyboard、标准 USB HID `Battery Strength (0x06:0x20)` 以及 Windows 蓝牙 PnP MAC 聚合策略，使用 Python 独立编写本项目的 `providers/` 适配器模块。 |
| [`JKWTCN/BatteryMonitor`](https://github.com/JKWTCN/BatteryMonitor) | **MIT License** | 参考了其公开整理的 ASUS ROG 鼠标型号表、AULA/CompX 键盘只读报文、MCHOSE `0x11` Feature Report XOR-0xFF 格式及 Apple AirPods Continuity BLE 广播字段解析规范，使用 Python 独立实现。 |
| [`Sapd/HeadsetControl`](https://github.com/Sapd/HeadsetControl) | **GPL-3.0**（强传染性 Copyleft） | **未复制或移植任何代码**。因 GPL-3.0 许可证兼容性限制，本项目仅参考了行业公开硬件通讯报文格式说明，全部实现为独立干净室 Python 代码。 |
| [`openrazer/openrazer`](https://github.com/openrazer/openrazer) | HID 驱动为 **GPL-2.0-or-later** | 2026-12-01 巡检仅记录鼠标 VID/PID、只读电量和充电查询的报告参数及连接方式，沿用 BattDock 独立实现。 |
| [`Fan4Metal/mouse_tray`](https://github.com/Fan4Metal/mouse_tray) | **无 LICENSE 文件** | **未复制或移植任何代码**（按开源版权规范，无明确许可证仓库视为保留全部权利，不得直接复用源码）。 |
| [`Capi005/batteryonpc`](https://github.com/Capi005/batteryonpc) | **无 LICENSE 文件** | **未复制或移植任何代码**。 |
| `krisgfx9/Wireless-Device-Battery-Monitor` | 仓库不可访问（HTTP 404） | 核查时仓库不存在，未引用。 |

2026-12-01 巡检从 HeadsetControl 记录 Audeze 的 VID/PID、HID 集合与电量报告参数，沿用 BattDock 的 Airoha RACE 实现。对应源码路径和固定修订见 [支持设备清单](SUPPORTED_DEVICES.md)。

第二轮从 Linux、HeadsetControl、BatteryTray、OpenMouse、BrimDeck、MyFinder、GamesirBatteryTray、Nova 2 Lite Battery Detection、8bitdo-ultimate2-linux 和 openflydigi 核查硬件标识、报告结构及只读命令。BattDock 按协议事实独立实现。每款设备的源码路径和固定修订见 [第二轮支持设备清单](SUPPORTED_DEVICES.md#8-第二轮新增的无线手柄与外设)。

第三轮仅从公开资料提取设备标识、HID 集合、描述符长度、报告 ID 与电量字段。BattDock 独立实现 Input 和 GET_FEATURE 读取。上游源码、注释及捕获文件均未分发。固定文件路径见 [第三轮支持设备清单](SUPPORTED_DEVICES.md#9-第三轮新增的零写入电量协议)。

| 第三轮主要参考 | 固定修订 | 仓库许可证 |
| :--- | :--- | :--- |
| Ferris-echo/FerrisPulse | `457be39fddfc0f5061bd52c46db587572b35e5e5` | GPL-3.0 |
| OpenMouse-Project/mouse-protocol | `088b7dd644663602c53ca92027bb995fb3e65d79` | AGPL-3.0 |
| wushuai0802/myfinder-device-battery | `0448dd2f4cb988f63bb84ed62e726ef67be6c18d` | AGPL-3.0 |
| 17iii/eweadn-battery-tray | `7bf6923804767c1328dbe41b4ea7a09166c0583c` | MIT |
| MoFeng2223/BrimDeck | `d3215210e2f337c93784e862bea9830754030819` | Apache-2.0 |

2026-12-02 耳机专项以 BatteryTray 的 RACE 通知、AirPodsDesktop 的 Continuity 抓包和 MyFinder 的接收器 HID 属性为硬件事实，独立编写 Python 读取。GalaxyBudsClient 和 pslink-libusb 用于核实候选设备的接入边界。上游源码、注释和抓包文件均未随 BattDock 分发。 [专项固定文件与修订](SUPPORTED_DEVICES.md#10-无线耳机与分体耳塞专项扩充)

| 耳机专项参考 | 固定修订 | 仓库许可证 |
| :--- | :--- | :--- |
| qu1ncky/BatteryTray | `ebf0b2092272e7ddca014a7ed501c0f5958e9672` | MIT |
| SpriteOvO/AirPodsDesktop | `8905c617fae64c8aca3b602e2c16985e84d47a1d` | GPL-3.0 |
| wushuai0802/myfinder-device-battery | `58f23c34b1d9ed6d51973794dcfcbcf55ca31371` | AGPL-3.0 |
| timschneeb/GalaxyBudsClient | `da9da2783f865b97c560e78c5153bc0228c72674` | GPL-3.0 |
| Jprnp/pslink-libusb | `c5dc8061a62a23a077cdc62d3ae83c6dab9bc875` | MIT |

2026-12-02 主动只读轮提取公开报告中的硬件标识、报表方向与长度、状态查询字节和电量字段。BattDock 根据协议事实独立实现，未分发上游代码、注释或抓包。 [型号级固定文件与修订](SUPPORTED_DEVICES.md#11-耳机与主流外设主动只读查询扩充)

| 本轮新增参考 | 固定修订 | 仓库许可证 |
| :--- | :--- | :--- |
| ferloom/Wireless-Device-Battery-Monitor（BatteryHub） | `0709897390d54f4ce5d5e87a317b7f1bbe711345` | GPL-3.0 |
| notjiccu/wireless-device-battery-monitor（Windows 实现） | `79705baa15412ad1f96bd7c9d3798b5d981c0d2a` | GPL-3.0 |
| Modzeleczek/RazerNariBatteryLevel | `0540d423cddae3f2cd01297754670b6aea9206f9` | 无明确许可证。仅引用公开 USBPcap 中的设备协议事实 |

### v3.1.0 基线后的外设增补

BattDock 依据公开硬件标识、报表长度与方向、只读请求和电量字段独立实现。 [型号级固定文件及待抓包候选](SUPPORTED_DEVICES.md#13-v310-基线后的市售外设增补)

| 参考项目 | 固定修订 | 仓库许可证 |
| :--- | :--- | :--- |
| wushuai0802/myfinder-device-battery | `c49f4db99e732eecf3f38d0e92ab73572e904aea` | AGPL-3.0 |
| maoleng/Wireless-Device-Battery-Monitor | `22e3e8528f8415e656d4ef7830213a7c4ec0b594` | GPL-3.0 |
| MoFeng2223/BrimDeck | `d3215210e2f337c93784e862bea9830754030819` | Apache-2.0 |
| battery-hub/battery-hub | `577c5991101add85d162b24fa1b899510589fc6e` | MIT |
| OpenMouse-Project/mouse-protocol | `088b7dd644663602c53ca92027bb995fb3e65d79` | AGPL-3.0 |
| LANMIN-X/Jingzao-JZM5-Battery | `790cc19742fdfa63b1106d5e6a834e97796b2c55` | MIT |
| HeyOkay/HaloBattery | `0a0fb7a2c324c8e8e3e044da44acb9f942bd4317` | MIT |

第二批沿用上表的 BrimDeck、OpenMouse 与 Wireless-Device-Battery-Monitor 固定修订，并核对 MyFinder 的 `a7c332e1b850f3aad911886204615d6979bf7817`（AGPL-3.0）。BattDock 仅使用公开的硬件身份、报文和校验事实，独立实现设备识别与电量查询。 [第二批固定文件](SUPPORTED_DEVICES.md#14-v310-基线后的第二批市售外设)

### MIT 参考项目版权声明

以下 MIT 协议项目为本项目整理硬件只读报文格式提供了重要参考，特此保留其 MIT 许可证声明：

- **BatteryTray** (`qu1ncky/BatteryTray`) — Licensed under the MIT License.
- **BatteryMonitor** (`JKWTCN/BatteryMonitor`) — Licensed under the MIT License.

```text
Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT.
```

---

## 二、本项目使用的 Python 第三方运行库许可证

| 依赖包 | 用途 | 许可证 |
| :--- | :--- | :--- |
| `hidapi` | 跨平台 USB HID 设备读写通信 | BSD-3-Clause / GPL-3.0 / HIDAPI Original（本项目按 BSD-3-Clause 使用） |
| `pywebview` | 基于 Edge WebView2 的桌面轻量窗口 | BSD-3-Clause |
| `Pillow` | 矢量高清透明电池托盘图标与 ICO 渲染 | MIT-CMU（HPND） |
| `pythonnet` / `clr-loader` | WinForms 原生宿主与极速无边框置顶迷你弹窗 | MIT License |
| `PyInstaller` | Windows 独立可执行程序打包（仅构建期使用） | GPL-2.0 with Bootloader Exception（允许打包任意许可证应用） |
| `pystray`（历史依赖，已于 `v2.7.3` 移除） | 早期版本 Windows 系统托盘实现；`v2.7.3` 起已替换为自研原生 Win32 `tray_icon.py` | LGPL-3.0（仅历史版本使用） |
