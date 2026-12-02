# 支持设备清单与验证状态说明（SUPPORTED_DEVICES）

本清单是 **BattDock** 面向开发者与用户的权威设备兼容性记录。所有设备均严格按以下**四级验证状态**分类记录，**绝不因代码中存在适配器或通过模拟报文测试，就将其标记为已通过实体设备验证**：

> 说明：软件内「设置 → 关于软件 → 支持设备清单」面向普通用户保持简洁中性展示，不直接显示测试状态标签；真实测试状态统一维护于本文件、底层适配器元数据及脱敏诊断报告中。

| 状态分级 | 定义与判定标准 |
| :--- | :--- |
| **1. 已通过实体设备验证** | 已接入真实物理外设完成完整只读查询、电量/充电/休眠状态变化与回归验收 |
| **2. 已实现协议但缺少实体设备验证** | 已依据公开只读协议完成独立 Python 实现并通过模拟报文单元测试，待对应实体设备实测晋升 |
| **3. 已知协议但尚未实现** | 已知存在公开或半公开协议方向，但缺少真机诊断报文验证安全只读边界或缺少可选运行环境，尚未正式实现 |
| **4. 暂不支持** | 因无公开协议、纯音频无 HID 通道、仅闭源内核驱动通信或硬件条件限制，当前明确不支持 |

---

## 一、已通过实体设备验证

| 品牌 | 官方标准名称 | 设备型号 / VID:PID | 设备类型 | 支持的连接方式 | 电量读取协议 | 当前适配状态 | 实体设备验证状态 | 已知限制 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **VGN** | **VGN Dragonfly F2 Pro Max** | `3554:FB3E`（2.4G）<br>`3554:FB3D`（有线） | 无线鼠标 | 2.4GHz 无线连接<br>USB 有线连接 | CompX / VGN 17 字节会话报文（`Interface 1`, `0xFF02:0x0002`, Report ID `0x08`, `sum % 256 == 0x55`） | 已完成（`vgn_battery.py`） | **已通过实体设备验证** | 固件原生按 `5%` 步进上报 `Byte[6]`，BattDock 原样透传不插值伪造；休眠时返回 `—` |

---

## 二、已实现协议但缺少实体设备验证（均已通过模拟报文单元测试）

### 1. VGN / VXE / ATK / MCHOSE / LAMZU / CompX 方案

| 品牌 | 官方标准名称 / 代表型号 | 设备类型 | 支持的连接方式 | 电量读取协议 | 当前适配状态 | 实体设备验证状态 | 已知限制 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **VGN / VXE / ATK** | F2 Master+、F1 Pro / MOBA、Dragonfly 4K、VXE R1 Pro Max / SE+、ATK F1 / X1 系列（VID `0x3554` / `0x373B`） | 无线鼠标 | 2.4GHz / USB 有线 | CompX `0xFF02:0x0002` 17 字节协议（`vgn_provider.py`） | 协议已实现 | 缺少实体设备验证 | 需对应型号固件遵循标准 CompX 报告格式 |
| **VGN / VXE / ATK** | VGN V98 Pro / V2 / V3、S99、N75 Pro / V2、V87 V2、V108、VXE75 / V2、VXE V87、ATK V75X / Z87（VID `0x258A` / `0x391D` / `0x320F` / `0x373B`） | 无线键盘 | 2.4GHz / USB 有线 | CompX BY / Evision 键盘只读协议（`wireless_keyboards.py`） | 协议已实现 | 缺少实体设备验证 | 内置 180 秒在线节流以防频繁唤醒休眠键盘 |
| **VGN** | VGN OMNISOUND（VID `0x372E`） | 无线耳机 | 2.4GHz | 专用 HID 无线耳机只读协议（`wireless_headsets.py`） | 协议已实现 | 缺少实体设备验证 | 待真机确认各固件版本字节偏移 |
| **MCHOSE（迈从）** | A5 / G3 / A7 / L7 / K7 鼠标；G75 / G87 / G98 / K87 / K87 V3 / K99 / X75 / Z75 / GX87 / KX75 / UT98 键盘；X9 / V9 Pro / V9 Pro 2 耳机（VID `0x35A4` / `0x248A` / `0x3554` / `0x41E4` / `0x3837` / `0x291D`） | 鼠 / 键 / 耳机 | 2.4GHz / USB 有线 | 鼠标 `0x11` Feature Report XOR-0xFF；键盘 CompX BY / K87 V3；耳机多集合自适应与受控通用探测（严格排除 `0x01` 鼠键输入集合） | 协议已实现 | 缺少实体设备验证 | 不同批次 PID 差异大，如未命中请导出脱敏诊断报告 |
| **LAMZU / Zaopin / Scyrox** | 采用标准 CompX `0xFF02:0x0002` 的无线鼠标（VID `0x3554` / `0x373B`） | 无线鼠标 | 2.4GHz / USB 有线 | CompX 17 字节协议（`vgn_provider.py`） | 协议已实现 | 缺少实体设备验证 | 仅覆盖标准 CompX 方案型号 |

### 2. AULA / AJAZZ / Attack Shark / CHERRY / EPOMAKER / EWEADN / Redragon / Alienware / 荣元 / URX 无线键盘

| 品牌 / 方案 | 官方标准名称 / 代表型号 | 设备类型 | 支持的连接方式 | 电量读取协议 | 当前适配状态 | 实体设备验证状态 | 已知限制 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **AULA / Redragon 等** | AULA F75 / F75 Max、Redragon Horus Pro / V2（VID `0x3554` / `0x05AC` / `0x41E4`） | 无线键盘 | 2.4GHz | CompX BY `0x13` 20 字节只读协议（`wireless_keyboards.py`） | 协议已实现 | 缺少实体设备验证 | 内置 180 秒低打扰节流 |
| **Attack Shark / EWEADN / AJAZZ / AULA / EPOMAKER** | Attack Shark X85、EWEADN X87、AJAZZ AK820 Pro / MAX、AULA F87 Pro V2 / F99 MAX、EPOMAKER EA75（VID `0x0C45` / `0x05AC`） | 无线键盘 | 2.4GHz | SONiX 33 字节协议（共享 `05AC:024F` 时严格限定 Interface 3，隔离 QMK/VIA Interface 1） | 协议已实现 | 缺少实体设备验证 | 依赖接收器暴露 Interface 3 |
| **CHERRY / AJAZZ** | CHERRY MX 3.0S / MX 2.0S / MX 2.0S WL Pro / PIXIU 75、AJAZZ AK992（VID `0x046A` / `0x320F`） | 无线键盘 | 2.4GHz / USB 有线 | Evision `0x04 / 0x1A` 协议 | 协议已实现 | 缺少实体设备验证 | 仅支持 2.4G/有线 HID 模式 |
| **Semico / Alienware / 荣元 / URX** | Attack Shark X98、AJAZZ AK820 Max Plus、Alienware Pro Wireless Keyboard；荣元 2.4G 平台（Attack Shark / Akko / Royuan / MSI / Trust 等 80+ PID）；URX Core75（`36B0:3002`） | 无线键盘 | 2.4GHz / USB 有线 | Semico / Alienware / 荣元 `Feature 0xF7` / URX VIA `0xFF60:0x0061`（严格匹配产品名） | 协议已实现 | 缺少实体设备验证 | 荣元多 PID 固件可能存在差异 |

### 3. Logitech / ASTRO（参考：[logitechg.com](https://www.logitechg.com/)）

| 品牌 | 官方标准名称 / 代表型号 | 设备类型 | 支持的连接方式 | 电量读取协议 | 当前适配状态 | 实体设备验证状态 | 已知限制 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Logitech** | G Pro 2 Lightspeed、G Pro X Superlight 2 / 1、G502 / G304 / G305 / G903、MX Master / MX Anywhere / MX Keys / MX Mechanical（VID `0x046D`） | 鼠标 / 键盘 | 2.4GHz（槽位 1–6）/ USB 有线 | HID++ 2.0（`0x1004` UnifiedBattery、`0x1000`、`0x1001`、`0x1F20` + `0x0005` 名称查询） | 协议已实现 | 缺少实体设备验证 | G Pro 2 Lightspeed 与 G Pro X Superlight 2 独立精确映射 |
| **Logitech / ASTRO** | G533 / G535 / G633 / G635 / G733 / G933 / G935 / G Pro Wireless / G Pro X Wireless / G Pro X 2 & 3 Lightspeed / G522；ASTRO A50 Gen 4/5 / A50 X / A20 X（VID `0x046D` / `0x9886`） | 无线耳机 | 2.4GHz / USB 有线 | Logitech G Headset HID & Centurion 协议（`logitech_hidpp.py`、`wireless_headsets.py`） | 协议已实现 | 缺少实体设备验证 | 蓝牙模式走 Windows 蓝牙适配器 |

### 4. Razer（参考：[razer.com](https://www.razer.com/)）

| 品牌 | 官方标准名称 / 代表型号 | 设备类型 | 支持的连接方式 | 电量读取协议 | 当前适配状态 | 实体设备验证状态 | 已知限制 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Razer** | Viper V3 Pro / V2 Pro / Ultimate、DeathAdder V3 Pro / V2 Pro / V3 HyperSpeed、Basilisk V3 Pro / Ultimate、Orochi V2、Naga Pro、Cobra Pro（VID `0x1532`） | 无线鼠标 | 2.4GHz / USB 有线 | Razer 91 字节 Feature Report（`0x07/0x80`, `0x07/0x84`, XOR CRC，`razer_hid.py`） | 协议已实现 | 缺少实体设备验证 | 严格校验 `feature_length == 91`，`raw=1` 保底 `1%` |
| **Razer** | BlackWidow V3 Pro / V3 Mini / V4 Mini / V4 TKL / V4 Low-Profile / TKL HyperSpeed、DeathStalker V2 Pro / TKL、Pro Type Ultra / Ergo、Joro（VID `0x1532`） | 无线键盘 | 2.4GHz / USB 有线 | Razer 91 字节 Feature Report（`razer_hid.py`） | 协议已实现 | 缺少实体设备验证 | 部分老固件电量步进受硬件限制 |
| **Razer** | BlackShark V2 Pro (2020/2023) / V2 HyperSpeed / V3 / V3 X HyperSpeed、Kraken V4 / V4 Pro / Kitty V3 Pro、Barracuda Pro（VID `0x1532`） | 无线耳机 | 2.4GHz / USB 有线 | Razer Audio HID 协议（`wireless_headsets.py`） | 协议已实现 | 缺少实体设备验证 | BlackShark V3 内置 5 分钟防断连节流 |

2026-12-01 巡检新增下列 Razer 鼠标 PID。模式以 USB 接收器和有线直连分别登记，沿用 `razer_hid.py` 的 91 字节电量查询。

| 设备型号 | 2.4GHz VID:PID | USB 有线 VID:PID | 查询范围 | 验证状态 |
| :--- | :--- | :--- | :--- | :--- |
| Razer Lancehead Wireless | `1532:006F` | `1532:0070` | 电量、充电状态 | 协议已实现，待真机验证 |
| Razer Mamba Wireless | `1532:0072` | `1532:0073` | 电量、充电状态 | 协议已实现，待真机验证 |
| Razer Pro Click | `1532:0077` | `1532:0080` | 电量、充电状态 | 协议已实现，待真机验证 |
| Razer DeathAdder V2 X HyperSpeed | `1532:009C` | — | 电量 | 协议已实现，待真机验证 |
| Razer Naga V2 HyperSpeed | `1532:00B4` | — | 电量 | 协议已实现，待真机验证 |
| Razer Basilisk V3 X HyperSpeed | `1532:00B9` | — | 电量 | 协议已实现，待真机验证 |
| Razer Pro Click V2 Vertical Edition | `1532:00C8` | `1532:00C7` | 电量、充电状态 | 协议已实现，待真机验证 |
| Razer Pro Click V2 | `1532:00D1` | `1532:00D0` | 电量、充电状态 | 协议已实现，待真机验证 |
| Razer Basilisk V3 Pro 35K Phantom Green Edition | `1532:00D7` | `1532:00D6` | 电量、充电状态 | 协议已实现，待真机验证 |
| Razer Cobra HyperSpeed | `1532:00DB` | `1532:00DA` | 电量、充电状态 | 协议已实现，待真机验证 |
| Razer Viper V3 Pro SE | `1532:00DF` | `1532:00DE` | 电量、充电状态 | 协议已实现，待真机验证 |

上游 openrazer/openrazer 的 [鼠标 PID 与时序定义](https://github.com/openrazer/openrazer/blob/dac0e0ed67b8d66cc0f9edd9e2e3dd37230b1f84/driver/razermouse_driver.h)、[设备分支与只读查询](https://github.com/openrazer/openrazer/blob/dac0e0ed67b8d66cc0f9edd9e2e3dd37230b1f84/driver/razermouse_driver.c)、[电量与充电命令定义](https://github.com/openrazer/openrazer/blob/dac0e0ed67b8d66cc0f9edd9e2e3dd37230b1f84/driver/razerchromacommon.c)。

### 5. SteelSeries / Corsair / HyperX / ASUS ROG / Sony

| 品牌 | 官方标准名称 / 代表型号 | 设备类型 | 支持的连接方式 | 电量读取协议 | 当前适配状态 | 实体设备验证状态 | 已知限制 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **SteelSeries** | Aerox 3 / 5 / 9 / 3 Gen 2、Prime / Mini、Rival 3 / 650 鼠标；Arctis 1 / 7 / 7+ / 9 / Pro、Arctis Nova 3P / 5 / 7（15 PID）/ Pro / Pro Omni / Elite、GameBuds（VID `0x1038`） | 鼠标 / 耳机 / 耳塞 | 2.4GHz / USB 有线 | SteelSeries HID 协议（`steelseries_hid.py`） | 协议已实现 | 缺少实体设备验证 | 蓝牙模式依赖 Windows 蓝牙接口 |
| **Corsair** | Dark Core / Harpoon / Katar / M75 / Sabre / Scimitar 鼠标；K57 / K65 Plus / K70 Pro Mini / K70 Core TKL / K100 Air / MAKR 75 键盘；Void / Pro / Elite / v2、HS70 / Pro、Virtuoso / SE / XT / MAX、HS80 / MAX 耳机（VID `0x1B1C`） | 鼠 / 键 / 耳机 | 2.4GHz / USB 有线 | SLIPSTREAM Bragi (`0xFF42:0x0001`，千分比标准四舍五入) & Void/HS70 协议（`corsair_hid.py`） | 协议已实现 | 缺少实体设备验证 | 需接收器处于 SLIPSTREAM/HID 模式 |
| **HyperX** | Cloud Alpha / Alpha 2 / II (HP & Kingston) / III / III S / II Core / Flight / Flight S / Stinger 2 / Stinger Core (DTS) 耳机；Pulsefire Haste / Haste 2 / 2 Core / 2 Mini / Dart 鼠标（VID `0x03F0` / `0x0951`） | 耳机 / 鼠标 | 2.4GHz / USB 有线 | HyperX HID 协议（Stinger Core 采用电压分段线性插值，`hyperx_hid.py`） | 协议已实现 | 缺少实体设备验证 | 电压插值存在轻微小幅波动属正常现象 |
| **ASUS ROG / TUF** | ROG Chakram / Gladius / Keris / Harpe Ace / Spatha X / Pugio II / Strix Impact II / Carry、TUF M4、ROG Azoth / Falchion / Strix Scope II 96、Omni (`0x1ACE`) / SpeedNova 8K (`0x1AD0`)；ROG Pelta / Delta II / Cetra SpeedNova（左/右/盒）/ Cetra Open / Strix Go 2.4（VID `0x0B05`） | 鼠 / 键 / 耳机 / 耳塞 | 2.4GHz / USB 有线 | ASUS ROG HID 协议（Strix Go 2.4 电压分段线性插值，`extra_brands.py`） | 协议已实现 | 缺少实体设备验证 | Armoury Crate 同时占用时可能影响响应 |
| **Sony** | INZONE H5 (`0x0EBF`)、INZONE H9 II (`0x0FA8`)、INZONE Buds (`0x0EC2`，左/右/盒)、PULSE 3D (`0x0D5E`)（VID `0x054C`） | 耳机 / 耳塞 | 2.4GHz | INZONE HID（`extra_brands.py`）；PULSE 3D 常驻只读异步监听 `0xB0` 报告（`wireless_headsets.py`） | 协议已实现 | 缺少实体设备验证 | PULSE 3D 依赖被动报文上报，已实现休眠/插拔/退出完整释放句柄 |

### 6. JBL / EPOS / Audeze / AKG / Skullcandy / Alienware / Poly / Jabra / Fractal / 水月雨 / FIFINE / Lenovo 无线耳机

| 品牌 | 官方标准名称 / 代表型号 | 设备类型 | 支持的连接方式 | 电量读取协议 | 当前适配状态 | 实体设备验证状态 | 已知限制 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **JBL / EPOS / Audeze / AKG / Skullcandy / FIFINE / Lenovo** | JBL Quantum 350/360/520/520X/610/650/650X/810/850/910/950/950X、EPOS H3PRO Hybrid、Audeze Maxwell（含有线 `0x4B1A`）/ Maxwell 2、AKG N9 Hybrid、Skullcandy PLYR / Crusher PLYR 720、FIFINE HT6、Lenovo Wireless VoIP | 无线耳机 | 2.4GHz / USB 有线 | 专用只读 HID & Airoha RACE 控制管道 `HidD_GetInputReport(0x07)`（`wireless_headsets.py`） | 协议已实现 | 缺少实体设备验证 | 需固件未加密对应 HID 集合 |
| **Alienware / Poly / Jabra / Fractal / 水月雨** | Alienware AW920H (`413C:A515`)、Poly Voyager BT600 (`047F:02EE/02F7`)、Jabra Link 380 / 390 / Evolve2 65 Flex / Evolve3 75 (`0B0E`)、Fractal Design Scape (`36BC`)、MOONDROP 水月雨 GM01 Pro (`35D8:0133`) | 无线耳机 | 2.4GHz / USB 有线 | 专用只读 HID（Poly BT600 含 Hello ACK 握手与标准四舍五入，`wireless_headsets.py`） | 协议已实现 | 缺少实体设备验证 | 依赖对应接收器 HID 接口 |

2026-12-01 巡检新增下列 Audeze PID，沿用 `wireless_headsets.py` 的 Airoha RACE 电量查询。上游电量响应提供百分比，充电状态待有独立公开依据后再评估。

| 设备型号 | VID:PID | 连接方式 | HID 集合 | 验证状态 | 上游出处 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Audeze Maxwell（Xbox 耳机本体） | `3329:4B1E` | USB 有线 | `FF13:0001`，Interface 0 | 协议已实现，待真机验证 | [Sapd/HeadsetControl · lib/devices/audeze_maxwell.hpp](https://github.com/Sapd/HeadsetControl/blob/bfe7376734bf996b23afdd3dad536b7216c04b1a/lib/devices/audeze_maxwell.hpp) |
| Audeze Maxwell 2 ANC（PlayStation 接收器） | `3329:4BA9` | 2.4GHz | `FF13:0001`，Interface 5 | 协议已实现，待真机验证 | [Sapd/HeadsetControl · lib/devices/audeze_maxwell2.hpp](https://github.com/Sapd/HeadsetControl/blob/bfe7376734bf996b23afdd3dad536b7216c04b1a/lib/devices/audeze_maxwell2.hpp) |

两款共用的电量请求及响应定义见 [Sapd/HeadsetControl · lib/devices/audeze_maxwell_device.hpp](https://github.com/Sapd/HeadsetControl/blob/bfe7376734bf996b23afdd3dad536b7216c04b1a/lib/devices/audeze_maxwell_device.hpp)。

### 7. Apple / 标准蓝牙外设（iKF、漫步者、Keychron 等）与标准 USB HID 通用设备

| 品牌 / 类别 | 官方标准名称 / 代表型号 | 设备类型 | 支持的连接方式 | 电量读取协议 | 当前适配状态 | 实体设备验证状态 | 已知限制 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Apple Magic Keyboard** | Apple Magic Keyboard（含数字小键盘 / Touch ID 多代款） | 无线键盘 | 蓝牙连接 | 只读 `HidD_GetInputReport(0x90)`（`wireless_keyboards.py`） | 协议已实现 | 缺少实体设备验证 | 零写操作，不占用键盘输入通道 |
| **标准蓝牙外设（MAC 跨节点聚合）** | iKF（King / Solo / V11 蓝牙模式）、漫步者 Edifier / HECATE、水月雨、Bose、Sennheiser、Marshall、Soundcore、Shokz、Sony WH-1000XM5 等耳机；Keychron / NuPhy / Royal Kludge / Akko / DAREU / MelGeek / Lofree / HHKB / NIZ 等蓝牙键盘 | 耳机 / 键盘 / 鼠标 | 蓝牙连接（HFP / BLE GATT `0x180F`） | Windows SetupAPI `DEVPKEY_Device_BatteryLevel` 按 12 位 MAC 跨节点聚合（兼容 4 字节 `UINT32`，`bluetooth_provider.py`） | 协议已实现 | 缺少实体设备验证 | 依赖本机蓝牙适配器与 Windows 上报电量属性；本机无蓝牙硬件 |
| **标准 USB HID 通用电池兜底** | 任意在 HID 描述符中公开标准 `Battery Strength (0x06:0x20)` 特征报告的无线外设 | 鼠 / 键 / 耳机 | 2.4GHz / USB 有线 | 零写操作只读 `HidD_GetFeature`（`standard_hid.py`），自动跳过专用适配器已认领 `(vid, pid)` 与蓝牙 HID | 协议已实现 | 缺少实体设备验证 | 仅对遵循标准 USB HID 电池规范的固件有效，内置 120s 节流 |

---

### 8. 第二轮新增的无线手柄与外设

下表设备均为「协议已实现，待真机验证」。Sony 与雷柏适配仅接收输入报告。其余设备使用表中来源公开的只读请求或沿用仓库已有的只读协议。

| 型号 | VID:PID 和连接方式 | 适配器及已知限制 | 固定上游出处 |
| :--- | :--- | :--- | :--- |
| Sony DualShock 4 v1 / v2 | `054C:05C4` / `054C:09CC`，USB 和蓝牙 | `controller_hid.py`。按分档估计百分比，读取充电及满电标志。蓝牙须已收到完整报告。 | [Linux · hid-ids.h][r2-linux-ids]、[hid-playstation.c][r2-linux-ps] |
| Sony DualShock 4 官方 USB 无线接收器 | `054C:0BA0`，USB 接收器 | `controller_hid.py`。收到接收器的未连接标志时不显示电量。 | [Linux · hid-playstation.c][r2-linux-ps] |
| Sony DualSense / DualSense Edge | `054C:0CE6` / `054C:0DF2`，USB 和蓝牙 | `controller_hid.py`。按分档估计百分比，读取充电及满电标志，校验蓝牙 CRC。仅有蓝牙简报时电量未知。 | [Linux · hid-playstation.c][r2-linux-ps]、[BatteryTray · playstation.rs][r2-batterytray-ps] |
| 盖世小鸡 GameSir Nova 2 / Nova 2 Lite | `3537:1098`，2.4G 接收器。Nova 2 Lite 有线为 `3537:100F`。 | `controller_hid.py`。读取设备信息中的电量。充电标记出现时百分比未知。 | [GamesirBatteryTray · GameSirDevice.cs][r2-nova]、[Nova 2 Lite Battery Detection · NovaBatteryReader.cs][r2-novalite] |
| 盖世小鸡 GameSir Super Nova / Tarantula Pro | `3537:103E`，2.4G 共享接收器 | `controller_hid.py`。读取设备信息，接收器名称保留两款型号。 | [BatteryTray · controllers.rs][r2-controllers] |
| 八位堂 8BitDo Ultimate 2 Wireless | `2DC8:6013` / `2DC8:310B`，2.4G 接收器的已知枚举形态 | `controller_hid.py`。读取接收器后的手柄电量。与有线模式共享的 PID 上可能只有占位。 | [8bitdo-ultimate2-linux · PROTOCOL.md][r2-8bitdo]、[BatteryTray · controllers.rs][r2-controllers] |
| 飞智 Flydigi Apex 5 / Apex 6 系列 | `37D7:2501` / `37D7:2502`，USB 和 2.4G | `controller_hid.py`。分别按五档和十档估计电量，按各自格式校验回复。充电中百分比未知。 | [openflydigi · motion.py][r2-apex5]、[gpa6.py][r2-apex6]、[findings-apex6.md][r2-apex6-hw] |
| 雷柏 Rapoo VT9 Pro（一代） | `24AE:1205`（2.4G）／`24AE:4405`（USB） | `rapoo_hid.py`。被动读 `BB` 报告中的电量和充电标志。 | [OpenMouse · rapoo-vt9-pro-testing.md][r2-rapoo-old] |
| 雷柏 Rapoo VT9 / VT3 MAX | VT9 `24AE:1414/4614`，VT3 MAX `24AE:1417/4617`，各为 2.4G／USB | `rapoo_hid.py`。被动读 Nordic `07` 状态报告。未收到有效报告时保留设备并显示未知。 | [BatteryTray · passive_mice.rs][r2-rapoo] |
| 狼蛛 AULA F108 Pro | `05AC:024F`，2.4G | `wireless_keyboards.py`。精确产品串 `F108Pro Dongle`、接口 3 和 `FF60:0061` 集合，无充电字段。 | [BrimDeck · SonixQuery.cs][r2-aula] |
| 迈从 MCHOSE V9 Turbo+ | `3837:600A`，2.4G | `wireless_headsets.py`。只在接口 0 的 `FF90:0001` 使用现有 C-Media 查询。上游实机样本只确认了放电，充电语义沿用同协议。 | [MyFinder · upstream-protocols.md][r2-mchose] |
| 漫步者 Edifier Halo Space | `2D99:E049`，2.4G | `wireless_headsets.py`。只读取电量。上游报告无充电字段。 | [BrimDeck · Edifier.cs][r2-edifier] |
| Poly Voyager Focus 2／BT700 | `047F:02E6`，USB 蓝牙适配器 | `wireless_headsets.py`。在接口 3 / `FFA2:0003` 使用 504 字节报告，先确认两段握手，再读取电量和充电。 | [HeadsetControl · plantronics_bt700.hpp][r2-poly]、[poly_protocol.hpp][r2-poly-protocol] |
| HyperX Pulsefire Haste Wireless | `03F0:048E`，USB 有线模式 | `hyperx_hid.py`。复用 NGENUITY 电量查询。部分固件有线供电时电量未知。 | [BatteryTray · hyperx.rs][r2-haste]、[OpenMouse · src/hyperx/index.ts][r2-haste-ids] |

[r2-linux-ids]: https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-ids.h
[r2-linux-ps]: https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-playstation.c
[r2-batterytray-ps]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/playstation.rs
[r2-nova]: https://github.com/WWWyyy452/GamesirBatteryTray/blob/bab189d29a7b60305ce57552067f0eeb5c713aa7/GamesirBatteryTray/GameSirDevice.cs
[r2-novalite]: https://github.com/AJAY0406/Gamesir-Nova-2-Lite-Battery-Detection/blob/782903ca550a0ce5b46e7a52d88184d42ac80e1c/NovaBatteryReader.cs
[r2-controllers]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/devices/controllers.rs
[r2-8bitdo]: https://github.com/MiguelSanzBr/8bitdo-ultimate2-linux/blob/03957a0c165b214a501337279149144e36764af3/docs/PROTOCOL.md
[r2-apex5]: https://github.com/mkaliaha/openflydigi/blob/ae1a6f03d36fcdade1397614d9fa00219f0a188f/flydigi/motion.py
[r2-apex6]: https://github.com/mkaliaha/openflydigi/blob/ae1a6f03d36fcdade1397614d9fa00219f0a188f/flydigi/gpa6.py
[r2-apex6-hw]: https://github.com/mkaliaha/openflydigi/blob/ae1a6f03d36fcdade1397614d9fa00219f0a188f/docs/findings-apex6.md
[r2-rapoo-old]: https://github.com/OpenMouse-Project/mouse-protocol/blob/088b7dd644663602c53ca92027bb995fb3e65d79/docs/rapoo-vt9-pro-testing.md
[r2-rapoo]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/devices/passive_mice.rs
[r2-aula]: https://github.com/MoFeng2223/BrimDeck/blob/f1510d09677492a13a31d26bc37c3509da1b818f/src/BrimDeck.Core/Brands/SonixQuery.cs
[r2-mchose]: https://github.com/wushuai0802/myfinder-device-battery/blob/0448dd2f4cb988f63bb84ed62e726ef67be6c18d/engine/upstream-protocols.md
[r2-edifier]: https://github.com/MoFeng2223/BrimDeck/blob/f1510d09677492a13a31d26bc37c3509da1b818f/src/BrimDeck.Core/Brands/Edifier.cs
[r2-poly]: https://github.com/Sapd/HeadsetControl/blob/bfe7376734bf996b23afdd3dad536b7216c04b1a/lib/devices/plantronics_bt700.hpp
[r2-poly-protocol]: https://github.com/Sapd/HeadsetControl/blob/bfe7376734bf996b23afdd3dad536b7216c04b1a/lib/devices/protocols/poly_protocol.hpp
[r2-haste]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/devices/hyperx.rs
[r2-haste-ids]: https://github.com/OpenMouse-Project/mouse-protocol/blob/088b7dd644663602c53ca92027bb995fb3e65d79/src/hyperx/index.ts

### 9. 第三轮新增的零写入电量协议

下表均为「协议已实现，待真机验证」。本轮新增路径仅读 HID Input 或 GET_FEATURE。已识别的设备在无新报告时保留在列表中，旧读数标为过期，拔出后释放句柄并清除缓存。

| 型号 | VID:PID 和连接方式 | 适配器及已知限制 | 固定上游出处 |
| :--- | :--- | :--- | :--- |
| Incott G23 V2 Pro | `093A:522C`，2.4G | `passive_hid.py`。接收器显示为 Incott 8K Wireless Mouse。接口 3，`FF05:0001`，8 字节 Input `09`。鼠标活动时主动上报电量与充电位。 | [OpenMouse · incott-testing.md][r3-incott]、[input-report-battery.hex][r3-incott-capture] |
| Inphic IN9 SLE | `7768:642C`（2.4G）／`7768:6D2C`（USB） | `passive_hid.py`。接口 1，`FFB2:0001`，64 字节 Input `06`。读电量，充电状态未知。 | [MyFinder · inphic.py][r3-inphic]、[upstream-protocols.md][r3-my] |
| EWEADN X23 Pro | `04F3:026F`，2.4G | `passive_hid.py`。仅在 `000A:0000` 的 MI_01 Col04 读描述符声明的单个 32 字节 Input，充电状态未知。 | [eweadn-battery-tray · EweadnBattery.cs][r3-eweadn-primary]、[MyFinder · eweadn_x23.py][r3-eweadn] |
| Rapoo VT3S | `24AE:1411`，2.4G | `rapoo_hid.py`。`FF00:0002`，描述符须声明 19 字节 Input `07`。沿用同族充电状态解析，上游该 PID 的样本确认放电。 | [MyFinder · upstream-protocols.md（#120）][r3-my] |
| WOB Rainy75 V2 | `36B0:3071`，2.4G | `passive_hid.py`。`FF60:0061`，256 字节无编号 Input 载荷，解析电量和状态字节。上游该 PID 的样本确认放电。 | [MyFinder · rainyrt.py][r3-rainy]、[upstream-protocols.md（#943）][r3-my] |
| Veekos Shine 60 | `3151:5026`，2.4G（共享 PID） | `passive_hid.py`。精确接收器名、接口 2 和 `FFFF:0002`，仅读描述符已证明的 65 字节 Feature `83` 或 `00`。充电状态未知。 | [MyFinder · veekos_shine60.py][r3-veekos]、[upstream-protocols.md（#914）][r3-my] |
| Sony PULSE Explore | `054C:0ECC`（PS Link，共享接收器）／`054C:0ED0`（USB 充电盒） | `passive_hid.py`。以 64 字节 Feature `B0` 的型号字段区分 Elite。无线读取在位耳塞，USB 读取盒内耳塞并根据在位与电量档位显示充电。两路各自显示，充电盒自身电量未知。 | [FerrisPulse · PULSE_EXPLORE.md][r3-pulse]、[SonyDeviceHelper.PulseExplore.cs][r3-pulse-code]、[BrimDeck · SonyPulse.cs][r3-brim-pulse] |

#### 第三轮待真机抓包清单

本节记录第三轮的零写入筛选结果。后续允许纯电量查询的接入见 [第 11 节](#11-耳机与主流外设主动只读查询扩充)。

| 型号与连接方式 | 上游事实和需验证的内容 |
| :--- | :--- |
| Razer BlackWidow V4 Pro 75% 等无线键盘，2.4G／USB | OpenRazer 电量和充电状态分支各列出 15 个 PID，BattDock 均已登记。`028D` 的 BlackWidow V4 Pro 定义对应另一 SKU，未列在电量分支。上游轮询先发 SET_REPORT。继续查找默认模式主动上报的电量帧或无初始化的 GET_REPORT。见 [razerkbd_driver.h][r3-razer-h]、[razerkbd_driver.c][r3-razer-c]、[razerchromacommon.c][r3-razer-chroma]、[razercommon.c][r3-razer-usb]。 |
| Pulsar X2／X2V2／X2H／Xlite、Lamzu Atlantis／Thorn／Maya、ATK／VXE／VGN、Dareu A950 系列，2.4G／USB | 已知 CompX `FF02:0002` 的候选中有 17 字节且总和为 `55` 的实现，但查询发出 Output，个别产品另用 Feature 或其他集合。Pulsar SONiX 也需发送查询。须逐一记录 PID、集合、完整报告长度及校验和，确认有无零写入电量路径。见 [BatteryTray · oem_mouse.rs][r3-oem]、[PulsarBattery · Sonix64Backend.cs][r3-pulsar]、[MyFinder · upstream-protocols.md][r3-my]。 |
| Glorious Model O／D／I Wireless、WLMOUSE Beast X、Ninjutso Sora 系列，2.4G／USB | Glorious/WLMOUSE 的存储页方案发送 Output，Sora V2 公开记录使用 SET_FEATURE。需查找同 PID 不经请求的报告，Model I 的覆盖不能从 Model O 推断。见 [BatteryTray · compx_page.rs][r3-compx-page]、[ninjutso-battery-tray · hid-protocol.md][r3-sora]。 |
| ROCCAT／Turtle Beach Kone Pro Air、Burst Pro Air，Endgame Gear XM2we，Zowie EC-CW，2.4G／USB | Kone Pro Air 与 EC-CW 现有方案发 Output，XM2we 用 Feature 写请求。Burst Pro Air 仍缺本轮可用的被动电量帧。需分别抓电量与充电变化。见 [BatteryTray · mice_brands.rs][r3-mice]、[zowie-battery · zowie_daemon.py][r3-zowie]、[xm2we-linux · PROTOCOL.md][r3-xm2we]。 |
| Razer Barracuda X (2022) Macronix 接收器、JBL Quantum TWS、ROCCAT Elo 7.1 Air、ASUS ROG Delta II，以及尚未登记的 SteelSeries／Corsair／HyperX／Logitech／EPOS／Turtle Beach 无线耳机 | 同系列可共享接收器或复用查询，仍须按型号确认默认模式下无需写入的报告及电量位置。JBL TWS 当前证据定位到集合，缺少电量样本。ROG Delta II 已知方案会发送 Output。见 [MyFinder · jbl.py][r3-jbl]、[upstream-protocols.md][r3-my]、[HeadsetControl · lib/devices][r3-headset]、[BrimDeck · Brands][r3-brim]。 |
| Incott G23 V2 Pro `093A:622C`、WOB Rainy75 V2 `36B0:3075`、Rapoo VT3S `24AE:4611`、Veekos Shine 60 有线；EWEADN X87 2.4G | 前四项需在有线集合实抓电量，不把无线数据套到有线 PID。X87 的公开读页操作会先发送 Output。见 [OpenMouse · incott-testing.md][r3-incott]、[MyFinder · upstream-protocols.md][r3-my]。 |

2026-12-01 另复核了 [libratbag · data/devices][r3-ratbag]、Linux 的 `drivers/hid/`（如 [hid-steelseries.c][r3-linux-steel]、[hid-corsair.c][r3-linux-corsair]、[hid-apple.c][r3-linux-apple]）和 [BatteryTray · providers][r3-tray]。枚举或配置表中出现的型号需要单独的电量字段与传输证据。

[r3-incott]: https://github.com/OpenMouse-Project/mouse-protocol/blob/088b7dd644663602c53ca92027bb995fb3e65d79/docs/incott-testing.md
[r3-incott-capture]: https://github.com/OpenMouse-Project/mouse-protocol/blob/088b7dd644663602c53ca92027bb995fb3e65d79/captures/incott-8k-wireless/input-report-battery.hex
[r3-my]: https://github.com/wushuai0802/myfinder-device-battery/blob/0448dd2f4cb988f63bb84ed62e726ef67be6c18d/engine/upstream-protocols.md
[r3-inphic]: https://github.com/wushuai0802/myfinder-device-battery/blob/0448dd2f4cb988f63bb84ed62e726ef67be6c18d/engine/providers/inphic.py
[r3-eweadn-primary]: https://github.com/17iii/eweadn-battery-tray/blob/7bf6923804767c1328dbe41b4ea7a09166c0583c/EweadnBattery.cs
[r3-eweadn]: https://github.com/wushuai0802/myfinder-device-battery/blob/0448dd2f4cb988f63bb84ed62e726ef67be6c18d/engine/providers/eweadn_x23.py
[r3-rainy]: https://github.com/wushuai0802/myfinder-device-battery/blob/0448dd2f4cb988f63bb84ed62e726ef67be6c18d/engine/providers/rainyrt.py
[r3-veekos]: https://github.com/wushuai0802/myfinder-device-battery/blob/0448dd2f4cb988f63bb84ed62e726ef67be6c18d/engine/providers/veekos_shine60.py
[r3-pulse]: https://github.com/Ferris-echo/FerrisPulse/blob/457be39fddfc0f5061bd52c46db587572b35e5e5/docs/PULSE_EXPLORE.md
[r3-pulse-code]: https://github.com/Ferris-echo/FerrisPulse/blob/457be39fddfc0f5061bd52c46db587572b35e5e5/src/Hardware/SonyDeviceHelper.PulseExplore.cs
[r3-brim-pulse]: https://github.com/MoFeng2223/BrimDeck/blob/d3215210e2f337c93784e862bea9830754030819/src/BrimDeck.Core/Brands/SonyPulse.cs
[r3-razer-h]: https://github.com/openrazer/openrazer/blob/dac0e0ed67b8d66cc0f9edd9e2e3dd37230b1f84/driver/razerkbd_driver.h
[r3-razer-c]: https://github.com/openrazer/openrazer/blob/dac0e0ed67b8d66cc0f9edd9e2e3dd37230b1f84/driver/razerkbd_driver.c#L737-L827
[r3-razer-chroma]: https://github.com/openrazer/openrazer/blob/dac0e0ed67b8d66cc0f9edd9e2e3dd37230b1f84/driver/razerchromacommon.c
[r3-razer-usb]: https://github.com/openrazer/openrazer/blob/dac0e0ed67b8d66cc0f9edd9e2e3dd37230b1f84/driver/razercommon.c#L20-L86
[r3-oem]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/oem_mouse.rs
[r3-pulsar]: https://github.com/darthsoup/PulsarBattery/blob/b83b08166bb5bff505d1aee82fb572118aa6a4a7/PulsarBattery.Device/Sonix64Backend.cs
[r3-compx-page]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/devices/compx_page.rs
[r3-sora]: https://github.com/DrStopor/ninjutso-battery-tray/blob/4c11f581af327afba6bc88c46fdbcfd512a773a7/docs/hid-protocol.md
[r3-mice]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/devices/mice_brands.rs
[r3-zowie]: https://github.com/yleshchuk/zowie-battery/blob/611828d66bb082c973d089ee514a48094b69992e/plasmoid/contents/code/zowie_daemon.py
[r3-xm2we]: https://github.com/okms/xm2we-linux/blob/4f3fddcf3dc938e7176cac7e3f28394f11241159/PROTOCOL.md
[r3-jbl]: https://github.com/wushuai0802/myfinder-device-battery/blob/0448dd2f4cb988f63bb84ed62e726ef67be6c18d/engine/providers/jbl.py
[r3-headset]: https://github.com/Sapd/HeadsetControl/tree/bfe7376734bf996b23afdd3dad536b7216c04b1a/lib/devices
[r3-brim]: https://github.com/MoFeng2223/BrimDeck/tree/d3215210e2f337c93784e862bea9830754030819/src/BrimDeck.Core/Brands
[r3-ratbag]: https://github.com/libratbag/libratbag/tree/1aec93b2f81036014063fb8a9ac194a1c71bdec8/data/devices
[r3-linux-steel]: https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-steelseries.c
[r3-linux-corsair]: https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-corsair.c
[r3-linux-apple]: https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-apple.c
[r3-tray]: https://github.com/qu1ncky/BatteryTray/tree/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers


### 10. 无线耳机与分体耳塞专项扩充

下表为「协议已实现，待真机验证」。本轮新路径仅读 HID Input、被动 BLE 广播或 Windows 已有的电量和连接属性。

| 设备 | 连接与标识 | 读取范围 | 固定上游出处 |
| :--- | :--- | :--- | :--- |
| Razer Barracuda X（2022），YS-Tech 接收器 | 2.4GHz，`1532:0550` | `FF00:0001`，描述符确认 64 字节 Input `02`。被动读取 RACE 链路、电量及充电通知。接收器仍在场时保留休眠占位，拔出后清理。 | [BatteryTray · barracuda.rs][hs-barracuda]、[MyFinder · barracuda_x.py][hs-my-barracuda] |
| AirPods 5 | BLE，Apple Company ID `004C`，广播型号 `2030`／`2036` | 按发送侧读取左耳、右耳、充电盒各自的档位及充电标志。 | [AirPodsDesktop · AppleCP.cpp][hs-apple]、[抓包测试][hs-apple-tests]、[BatteryTray · parts.rs][hs-parts] |
| Powerbeats Fit | BLE，Apple Company ID `004C`，广播型号 `202F` | 复用 Continuity 三路电量和充电字段，只接受已知型号和完整记录。 | [BatteryTray · parts.rs][hs-parts] |

AirPods 4／4 ANC、AirPods Pro 2 USB-C 和 AirPods Max USB-C 的广播标识已在 v2.8.0 登记。本轮复核广播记录长度、发送侧电量和充电字段，AirPods Max 继续显示单电池。官方资料用于核对产品型号，BLE 字段来自开源抓包。见 [AirPodsDesktop · 抓包测试][hs-apple-tests]、[Apple 官方产品型号](https://support.apple.com/en-us/109525) 和 [Beats 官方产品页](https://www.beatsbydre.com/earbuds/powerbeats-fit)。

Windows 蓝牙按地址归组 HFP、A2DP、AVRCP 和 GATT 节点。归组时优先使用经典蓝牙主节点的名称及显式连接状态，电量优先使用有效的 GATT Battery Service 读数。已连接的耳机在属性缺失时保留，电量显示未知。Apple BLE 数据仅按同地址补到 Windows 设备，地址不同的广播独立显示。随机地址下可能出现单独的 BLE 条目。见 [BatteryTray · windows.rs][hs-windows]。

#### B 类待评估与抓包

本节记录耳机专项第一轮的零写入筛选结果。后续复核见 [第 11 节](#11-耳机与主流外设主动只读查询扩充)。

| 设备 | 连接方式 | 上游证据及需核验的内容 |
| :--- | :--- | :--- |
| Samsung Galaxy Buds+ / Live / Pro / 2 / 2 Pro / FE / 3 / 3 Pro | 蓝牙经典版、BLE | GalaxyBudsClient 按型号使用 SPP/RFCOMM 解码状态消息。左、右、盒字段已有公开依据，仍缺逐型号可验证的无配对写入、无会话交换 BLE 广播。优先抓默认广播，并检查能否可靠绑定物理设备。 [GalaxyBudsClient · BluetoothImpl.cs][hs-galaxy]、[ExtendedStatusUpdateDecoder.cs][hs-galaxy-status] |
| Razer Barracuda X（2022）Macronix `1532:0552`；其余 BlackShark / Kraken | 2.4GHz／USB | `0552` 的公开桥接路径涉及 app mode。其他系列多先写查询，需分别验证默认模式的主动通知。 [BatteryTray · barracuda.rs][hs-barracuda]、[razer_audio.rs][hs-razer] |
| Sony PULSE Elite；JBL Quantum TWS `0ECB:208A` | PS Link／2.4GHz | Elite 已有 `82` GET_REPORT 电量读数，但需确认原生 Windows HID 路径和与 Explore 共享接收器时的正向型号签名。Quantum TWS 有 `FF13:0001` 枚举证据，仍缺该 PID 的实测电量帧。 [pslink-libusb · WinUsbDevice.cs][hs-pslink]、[FerrisPulse · PULSE_EXPLORE.md][r3-pulse]、[MyFinder · jbl.py][hs-jbl] |
| SteelSeries Arctis、Nova、GameBuds；Corsair HS、Virtuoso；HyperX Cloud、Alpha、Stinger；Logitech G、ASTRO | 2.4GHz／USB | 复核剩余型号的现有实现。常见路径涉及 HID Output、SET_FEATURE 或 HID++ 请求。需取证未登记型号的默认被动帧或可直接读取的 Feature。 [HeadsetControl · 设备目录][hs-headsetcontrol]、[BrimDeck · 品牌目录][hs-brim]、[Linux · hid-steelseries.c][hs-linux-steel]、[hid-corsair.c][hs-linux-corsair]、[hid-logitech-hidpp.c][hs-linux-logi] |
| ASUS ROG Delta II、EPOS H3PRO Hybrid、ROCCAT Elo 7.1 Air；其余 Turtle Beach | 2.4GHz／USB | 三款已知电量路径需要发 Output。剩余型号仍需证明可纯接收及充电位有效。 [BatteryTray · usb_headsets.rs][hs-usb]、[HeadsetControl · 设备目录][hs-headsetcontrol] |
| Edifier、MCHOSE G9 PRO、VGN、西伯利亚 XIBERIA K03S | 2.4GHz／USB | K03S `36F9:C001` 已确认需要发 Output，`10D6:4801` 桥接器暂无有效样本。MCHOSE G9 PRO 共享 `291D:385D`，涉及固件与主动查询门槛。Edifier、VGN 剩余型号需独立取证，不能跨品牌沿用外观相似的桥协议。 [MyFinder · upstream-protocols.md][hs-my]、[BrimDeck · 品牌目录][hs-brim] |

[hs-barracuda]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/barracuda.rs
[hs-my-barracuda]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/providers/barracuda_x.py
[hs-apple]: https://github.com/SpriteOvO/AirPodsDesktop/blob/8905c617fae64c8aca3b602e2c16985e84d47a1d/Source/Core/AppleCP.cpp
[hs-apple-tests]: https://github.com/SpriteOvO/AirPodsDesktop/blob/8905c617fae64c8aca3b602e2c16985e84d47a1d/Tests/AirPodsDomainTests.cpp
[hs-parts]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/bluetooth/parts.rs
[hs-windows]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/bluetooth/windows.rs
[hs-galaxy]: https://github.com/timschneeb/GalaxyBudsClient/blob/da9da2783f865b97c560e78c5153bc0228c72674/GalaxyBudsClient/Platform/BluetoothImpl.cs
[hs-galaxy-status]: https://github.com/timschneeb/GalaxyBudsClient/blob/da9da2783f865b97c560e78c5153bc0228c72674/GalaxyBudsClient/Message/Decoder/ExtendedStatusUpdateDecoder.cs
[hs-razer]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/devices/razer_audio.rs
[hs-pslink]: https://github.com/Jprnp/pslink-libusb/blob/c5dc8061a62a23a077cdc62d3ae83c6dab9bc875/app/PulseTray/WinUsbDevice.cs
[hs-jbl]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/providers/jbl.py
[hs-headsetcontrol]: https://github.com/Sapd/HeadsetControl/tree/beab03c6f762da875bc312ff2e5d1e667d1ed56e/lib/devices
[hs-brim]: https://github.com/MoFeng2223/BrimDeck/tree/d3215210e2f337c93784e862bea9830754030819/src/BrimDeck.Core/Brands
[hs-linux-steel]: https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-steelseries.c
[hs-linux-corsair]: https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-corsair.c
[hs-linux-logi]: https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-logitech-hidpp.c
[hs-usb]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/devices/usb_headsets.rs
[hs-my]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/upstream-protocols.md


### 11. 耳机与主流外设主动只读查询扩充

本轮登记 **70 个型号或共享接收器名称，133 个 VID:PID**，其中耳机／耳塞 19 个、鼠标 112 个、键盘 2 个。下表均为「协议已实现，待真机验证」。新路径按硬件标识、HID 集合与报告格式限定，允许发送电量、充电及链接状态查询。查询失败时保留已识别设备，旧电量标为过期，断连清除缓存。部分鼠标的查询会唤醒无线链路。

| 耳机／耳塞型号 | VID:PID | 读取范围与固定上游出处 |
| :--- | :--- | :--- |
| ATK N9 V2 Ultimate／Pro／Ultra | `373B:1262`／`12D4`／`12D6` | 2.4G，`FF90:0001` 的 Bolutek `55 65 01` 电量查询，解析充电、满电和休眠。 [MyFinder · atk_headset.py][deep-atk] |
| XIBERIA K03S Wireless 7.1 | `36F9:C001` | 2.4G，精确产品串及 `FF90:0001` 的 C-Media 电量查询。电源态无有效百分比时显示未知。 [MyFinder · xiberia_k03s_c001.json][deep-xiberia] |
| Logitech G930 | `046D:0A1F` | 2.4G，`FF00:0001` Feature `FF`。按硬件原始档位估算电量，充电未知。 [HeadsetControl · logitech_g930.hpp][deep-g930] |
| ASTRO A50 Gen 3 | `9886:0015` | USB 基站，接口 6 的 `FF31/FF32:0074`。读取 `54` 链路和 `72` 当前 UI 电量字段，按描述符选用报告编号。 [Wireless-Device-Battery-Monitor · astro.cpp][deep-astro] |
| ASTRO A50 Gen 4 | `9886:002A`／`002D` | USB 基站，仅匹配 PC HID 集合。读取 `54` 链路及 `7C` 电量和充电位。 [Wireless-Device-Battery-Monitor · astro.cpp][deep-astro]、[HeadsetControl · logitech_astro_a50_gen4.hpp][deep-astro4] |
| Razer Nari／Barracuda X（2021） | `1532:051C`／`0536` | 2.4G，`FF00:0001` Feature `FF`。确认新状态页，充电时只显示状态。 [Nari USBPcap][deep-nari-capture]、[BatteryHub · razer_nari.rs][deep-nari] |
| Razer Barracuda X Chroma | `1532:0574` | 2.4G，`FF14:0001`，64 字节 Report `02`。仅查询电量／充电属性，校验回包头及 XOR。 [BatteryHub · barracuda_chroma.rs][deep-chroma] |
| Razer BlackShark V2 Pro（PlayStation） | `1532:1014` | 2.4G，接口 3 的 `FF00:0001`，被动接收 RACE 电量和充电通知。首次读取需等待设备上报。 [HeadsetControl · razer_blackshark_v2_pro_ps.hpp][deep-razer-ps] |
| SteelSeries Arctis GameBuds X／Nova 7 | `1038:2317`／`22AB` | `FFC0:0001` 的 `B0` 状态查询。GameBuds X 读取可用左右耳电量，盒电量未知。Nova 7 读取百分比和充电状态。 [BatteryHub · steelseries.rs][deep-steel] |
| HyperX Cloud III Wireless／Cloud II Core Wireless | `03F0:0FCC`／`0795` | `FF13:0001` Report `66`。沿用链接、充电和电量读取，`0795` 是 Core 的附加枚举。 [MyFinder · hyperx_cloud3.py][deep-hyperx3] |
| HyperX Cloud Stinger Core Wireless／Cloud Core Wireless DTS | `0951:170B`／`173F` | `FF00:0001` Feature `FF`。只发链接和电量查询，按状态与电压估算。 [BatteryHub · hyperx_legacy.rs][deep-hyperx-legacy]、[Windows · hyperx.cpp][deep-hyperx-win] |
| ROCCAT Syn Max Air | `1E7D:3A3F` | `FF00` 的无编号状态报告。放电电量来自公开的负载放电曲线，充电时显示状态。 [BatteryHub · roccat.rs][deep-roccat] |

| 键盘 | 2.4G VID:PID | USB VID:PID | 固定上游出处 |
| :--- | :--- | :--- | :--- |
| AJAZZ AK980 PRO | `0C45:FEFE`，共享 PID，仅识别精确产品名及接口 3 | `0C45:8039`，接口 2 | [MyFinder · ajazz_ak980.py][deep-ajazz] |

鼠标按每个 VID:PID 绑定唯一集合。17 字节 CompX 使用 `FF02:0002`，校验帧累加和为 `55`。65 字节存储页只访问能证明无编号 Feature `00` 的 `FFFF:0000`。共享接收器使用共同名称，电量读取只查询电量页。

| 鼠标 | 2.4G VID:PID | USB VID:PID | 固定上游出处 |
| :--- | :--- | :--- | :--- |
| AULA V3 SE | `3554:F5D5` | — | [MyFinder · 2.4G 实机记录][deep-my] |
| Attack Shark R5 Ultra | `373E:0047` | `373E:0046` | [BatteryTray · compx_page.rs][deep-page] |
| Attack Shark R6 | `373E:0022` | `373E:0021` | [BatteryTray · compx_page.rs][deep-page] |
| Attack Shark R8 | `373E:003B` | `373E:003A` | [BatteryTray · compx_page.rs][deep-page] |
| DAREU A950 Wing | `260D:1154` | `260D:1196` | [BatteryTray · oem_mouse.rs][deep-oem] |
| Glorious Model D 2 PRO | `258A:2034` | `258A:201A` | [BatteryTray · compx_page.rs][deep-page] |
| Glorious Model D 2 PRO 4K/8KHz Edition | `258A:2036` | `258A:201C` | [BatteryTray · compx_page.rs][deep-page] |
| Glorious Model D Wireless | `258A:2023` | `258A:2012` | [BatteryTray · compx_page.rs][deep-page] |
| Glorious Model D- Wireless | `258A:2025` | `258A:2014` | [BatteryTray · compx_page.rs][deep-page] |
| Glorious Model O 2 PRO | `258A:2033` | `258A:2019` | [BatteryTray · compx_page.rs][deep-page] |
| Glorious Model O 2 PRO 4K/8KHz Edition | `258A:2035` | `258A:201B` | [BatteryTray · compx_page.rs][deep-page] |
| Glorious Model O PRO Wireless | `258A:2027` | `258A:2015` | [BatteryTray · compx_page.rs][deep-page] |
| Glorious Model O Wireless | `258A:2022` | `258A:2011` | [BatteryTray · compx_page.rs][deep-page] |
| Glorious Model O- Wireless | `258A:2024` | `258A:2013` | [BatteryTray · compx_page.rs][deep-page] |
| Glorious Series 2 PRO | `258A:2039` | `258A:201D` | [BatteryTray · compx_page.rs][deep-page] |
| Glorious Series One PRO Wireless | `258A:2031` | `258A:2018` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Atlantis / Thorn | `3554:F50D`、`3554:F510` | `3554:F50F` | [BatteryTray · oem_mouse.rs][deep-oem] |
| LAMZU Atlantis Mini | `37B0:002A`、`37B0:002B` | `37B0:0028` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Atlantis OG Champion | `37B0:0027` | `37B0:0025` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Aurora 系列接收器 | `37B0:0001`、`37B0:0003`、`37B0:002E`、`37B0:0036`、`37B0:0048` | — | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Inca | `37B0:000F`、`37B0:0010` | `37B0:0009` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Inca V2 | — | `37B0:005A` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Maya | `37B0:0013`、`37B0:0015` | `37B0:0011`、`37B0:003C`、`37B0:0050` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Maya M | — | `37B0:002C`、`37B0:0052` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Mini | `37B0:0054` | `37B0:0046` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Orcus | — | `37B0:0042` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Orcus V2 | — | `37B0:0056` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Paro | `37B0:000D`、`37B0:000E` | `37B0:0007` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Tachi Lite | `37B0:001E` | `37B0:001C` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Thorn | `37B0:0019`、`37B0:001B` | `37B0:0017` | [BatteryTray · compx_page.rs][deep-page] |
| LAMZU Thorn V2 | `37B0:0023`、`37B0:0032` | `37B0:0021`、`37B0:0030`、`37B0:0040` | [BatteryTray · compx_page.rs][deep-page] |
| MCHOSE A5 Pro / A5 Pro Max | `2023:F013`、`2023:F015` | `2023:F017`、`2023:F019` | [BatteryTray · compx_page.rs][deep-page] |
| Ninjutso Sora V2 | `1915:AE1C` | `1915:AE11` | [BatteryTray · mice_brands.rs][deep-mice] |
| Pulsar X2 V2 | `3554:F508`、`3554:F509` | `3554:F507` | [BatteryTray · oem_mouse.rs][deep-oem]、[Linux · hid-pulsar.c][deep-linux-pulsar] |
| ROCCAT Kone Pro Air | `1E7D:2C8E` | — | [OpenMouse · ROCCAT 实机记录][deep-kone]、[BatteryTray · mice_brands.rs][deep-mice] |
| Scyrox V8S | `3554:F517` | `3554:F515` | [BatteryTray · oem_mouse.rs][deep-oem] |
| VGN Dragonfly F2 | — | `3554:FB57` | [BatteryTray · oem_mouse.rs][deep-oem] |
| VXE R1 PRO / PRO MAX | — | `373B:1272` | [BatteryTray · oem_mouse.rs][deep-oem] |
| WLMOUSE 1K 接收器 | `36A7:A882` | — | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Beast G | `36A7:A860` | `36A7:A861` | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Beast Miao | `36A7:A866` | `36A7:A867` | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Beast X | `36A7:A883` | `36A7:A884` | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Beast X Max | `36A7:A880` | `36A7:A881` | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Beast X Mini | `36A7:A885` | `36A7:A886` | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Beast X Mini Pro | `36A7:A868` | `36A7:A869` | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Beast X Pro | `36A7:A870` | `36A7:A871` | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Beast X V2 | `36A7:A856` | `36A7:A857` | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Huan / Huan M | `36A7:A863` | `36A7:A859`、`36A7:A864` | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Strider | `36A7:A872` | `36A7:A873` | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Sword X | `36A7:A878` | `36A7:A879` | [BatteryTray · compx_page.rs][deep-page] |
| WLMOUSE Ying | `36A7:A874` | `36A7:A875` | [BatteryTray · compx_page.rs][deep-page] |

#### 本轮待评估与抓包

| 候选 | 证据与剩余验证 |
| :--- | :--- |
| Razer 无线键盘 | 最新 OpenRazer 的电量和充电分支各定义 15 个 PID，和 BattDock 现有名单比对后新增差集为空。`028D` 仍缺同驱动的电量分支证据。 [OpenRazer · razerkbd_driver.c][deep-razer-c]、[razerkbd_driver.h][deep-razer-h] |
| Corsair Void、HS、Virtuoso；ROG／TUF；EPOS H3PRO；Jabra | 已核对列出的接收器 PID。公开 Bragi 资料中的部分耳机 ID 来自配对目标属性，仍需确认直接 USB HID 集合。ROG Delta II、H3PRO Hybrid 和已列 Jabra 接收器已登记。 [BatteryHub · corsair_bragi.rs][deep-corsair]、[HeadsetControl · 设备目录][hs-headsetcontrol]、[Linux · hid-asus.c][deep-linux-asus]、[hid-jabra.c][deep-linux-jabra] |
| Razer Barracuda X（2022）Macronix、BlackShark V2 Pro（Xbox／2023）、Logitech G435 `0ACB`／`0ADF`、Turtle Beach Stealth 700 Gen 3 | 公开主动路径含接收器／应用模式切换、bootloader 桥或 CoAP 客户端启用。待取得默认模式下的被动通知或无模式切换的等效查询。 [BatteryHub · barracuda_x.rs][deep-barracuda]、[blackshark_v2pro.rs][deep-blackshark2]、[logitech_g435.rs][deep-g435]、[turtle_beach.rs][deep-turtle] |
| Razer BlackShark V3 的有线／Pro 变体、HyperX Cloud Flight 2 | 来源有状态证据。V3 高频主动询问曾触发重启，Flight 2 的高频心跳会淹没状态事件，需验证常驻监听、唤醒、断连和带音频负载时的行为。 [BatteryHub · blackshark.rs][deep-blackshark3]、[hyperx_flight2.rs][deep-flight2] |
| Sony PULSE Elite、JBL Quantum TWS、ROCCAT Elo 7.1 Air | 分别缺原生 HID 的正向型号签名、该 PID 上的电量帧、可核实的电量命令。Elo 7.1 Air 的公开 HID 实现列出灯光与休眠控制。 [pslink-libusb · WinUsbDevice.cs][hs-pslink]、[MyFinder · jbl.py][hs-jbl]、[HeadsetControl · roccat_elo_7_1_air.hpp][deep-elo] |
| Sennheiser GSP 370、旧 ATK N9 Ultra、ASTRO A20／其他 A50 Gen 3、迈从 G9 PRO、漫步者／VGN 其他变体 | GSP 370 和旧 N9 Ultra 走独立 COM 口，需要确认 Windows 端口归并及线路状态。ASTRO 其他 PID 需要核对不同代次的回包位置。G9 PRO 共享 PID，需校验固件身份和只读返回。 [HeadsetControl · sennheiser_gsp370.hpp][deep-gsp]、[MyFinder · 协议记录][deep-my]、[Windows · astro.cpp][deep-astro] |
| Glorious Model I Wireless、Burst Pro Air、其他公版轻量鼠标 | 存储页或 CompX PID 邻近关系不足以确认报告；仍需型号、集合、报告长度和电量响应的配对样本。 [BatteryTray · compx_page.rs][deep-page]、[OpenMouse · 测试资料][deep-mouse-docs]、[libratbag · 设备目录][deep-ratbag] |

[deep-atk]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/providers/atk_headset.py
[deep-xiberia]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/families/builtin/xiberia_k03s_c001.json
[deep-g930]: https://github.com/Sapd/HeadsetControl/blob/beab03c6f762da875bc312ff2e5d1e667d1ed56e/lib/devices/logitech_g930.hpp
[deep-astro]: https://github.com/notjiccu/wireless-device-battery-monitor/blob/79705baa15412ad1f96bd7c9d3798b5d981c0d2a/src/drivers/astro.cpp
[deep-astro4]: https://github.com/Sapd/HeadsetControl/blob/beab03c6f762da875bc312ff2e5d1e667d1ed56e/lib/devices/logitech_astro_a50_gen4.hpp
[deep-nari-capture]: https://github.com/Modzeleczek/RazerNariBatteryLevel/blob/0540d423cddae3f2cd01297754670b6aea9206f9/README.md
[deep-nari]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/razer_nari.rs
[deep-chroma]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/barracuda_chroma.rs
[deep-razer-ps]: https://github.com/Sapd/HeadsetControl/blob/beab03c6f762da875bc312ff2e5d1e667d1ed56e/lib/devices/razer_blackshark_v2_pro_ps.hpp
[deep-steel]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/steelseries.rs
[deep-hyperx3]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/providers/hyperx_cloud3.py
[deep-hyperx-legacy]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/hyperx_legacy.rs
[deep-hyperx-win]: https://github.com/notjiccu/wireless-device-battery-monitor/blob/79705baa15412ad1f96bd7c9d3798b5d981c0d2a/src/drivers/hyperx.cpp
[deep-roccat]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/roccat.rs
[deep-ajazz]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/providers/ajazz_ak980.py
[deep-page]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/devices/compx_page.rs
[deep-oem]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/oem_mouse.rs
[deep-mice]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/devices/mice_brands.rs
[deep-kone]: https://github.com/OpenMouse-Project/mouse-protocol/blob/088b7dd644663602c53ca92027bb995fb3e65d79/docs/roccat-kone-pro-air-testing.md
[deep-my]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/upstream-protocols.md
[deep-razer-c]: https://github.com/openrazer/openrazer/blob/8523c5e37db8b94aa61d65a85731c880428ea6ce/driver/razerkbd_driver.c
[deep-razer-h]: https://github.com/openrazer/openrazer/blob/8523c5e37db8b94aa61d65a85731c880428ea6ce/driver/razerkbd_driver.h
[deep-corsair]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/corsair_bragi.rs
[deep-linux-asus]: https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-asus.c
[deep-linux-jabra]: https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-jabra.c
[deep-linux-pulsar]: https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-pulsar.c
[deep-barracuda]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/barracuda_x.rs
[deep-blackshark2]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/blackshark_v2pro.rs
[deep-g435]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/logitech_g435.rs
[deep-turtle]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/turtle_beach.rs
[deep-blackshark3]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/blackshark.rs
[deep-flight2]: https://github.com/ferloom/Wireless-Device-Battery-Monitor/blob/0709897390d54f4ce5d5e87a317b7f1bbe711345/src/drivers/hyperx_flight2.rs
[deep-elo]: https://github.com/Sapd/HeadsetControl/blob/beab03c6f762da875bc312ff2e5d1e667d1ed56e/lib/devices/roccat_elo_7_1_air.hpp
[deep-gsp]: https://github.com/Sapd/HeadsetControl/blob/beab03c6f762da875bc312ff2e5d1e667d1ed56e/lib/devices/sennheiser_gsp370.hpp
[deep-mouse-docs]: https://github.com/OpenMouse-Project/mouse-protocol/tree/088b7dd644663602c53ca92027bb995fb3e65d79/docs
[deep-ratbag]: https://github.com/libratbag/libratbag/tree/1aec93b2f81036014063fb8a9ac194a1c71bdec8/data/devices


---

## 三、已知协议但尚未实现（或需额外运行环境）

| 品牌 / 设备类型 | 已知协议方向 | 当前状态 | 未实现 / 待补齐原因 |
| :--- | :--- | :--- | :--- |
| **雷柏（Rapoo）其他 2.4G 鼠标和固件** | `vgn_provider.py` 的旧识别条目与本轮已核对的 `rapoo_hid.py` 报告分开处理 | 待真机抓包 | 同名 VT 型号可能使用不同 PID 和报告版本，需记录目标 VID/PID、集合与被动状态帧 |
| **Nintendo Switch Pro Controller / Joy-Con** | 完整蓝牙输入报告包含分档电量和充电标志 | 待真机抓包 | 默认蓝牙简报无电量，USB 完整报告涉及初始化。需先证明 Windows 存在默认被动路径。[Linux · hid-nintendo.c](https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-nintendo.c#L1348) |
| **Apple AirPods / Beats 实时 BLE 广播被动监听** | Apple Continuity BLE `0x004C / 0x07` 广播报文（左/右/盒独立电量解析器已在 `bluetooth_provider.py` 实现并通过单测） | 报文解析已实现；实时 WinRT BLE 被动扫描未内置打包 | 需在具备蓝牙适配器的 Windows 机器上评估并集成可选 WinRT BLE 依赖（`winrt-Windows.Devices.Bluetooth.Advertisement`、`winrt-Windows.Storage.Streams`）并做真机验证 |

---

## 四、暂不支持（明确边界）

| 设备 / 场景 | 暂不支持原因 | 建议替代方案 |
| :--- | :--- | :--- |
| **部分纯 USB Audio 型 2.4G 接收器**（如部分 iKF 2.4G 接收器 / Megawin `0E6A:0110`） | 仅向系统暴露标准 USB Audio 音频接口，未公开 HID 电量报告通道（也未暴露标准 `0x06:0x20`） | 推荐切换至**蓝牙模式**读取电量，或导出脱敏 `diagnostics_*.json` 提交 Issue 协助核查 |
| **仅通过闭源内核驱动通信、不暴露标准 HID 集合的极少数外设** | BattDock 坚持免装第三方驱动、不注入系统服务与内核驱动的安全原则 | 暂无法免驱支持 |
| **无蓝牙适配器的电脑读取纯蓝牙外设 / AirPods** | 缺乏物理蓝牙硬件与 Windows 蓝牙服务 | 软件自动静默跳过且零报错，不影响 USB 2.4G 外设监控 |
| **无线充电底座或有线供电但不回报百分比的固件** | 设备固件本身不提供真实百分比数值 | 仅展示「充电中」或 `—`，绝不伪造 `0%` 或虚假估算电量 |

---

## 如何协助补充或实测验证设备？

打开 BattDock「**设置 → 关于软件 → 导出诊断**」（或点击「**复制诊断**」/ 系统托盘右键「**导出设备诊断报告**」），生成不含个人路径与序列号的脱敏 `diagnostics_*.json`（仅含 `VID/PID`、`Usage Page/Usage` 与原始硬件名），通过 [设备适配申请模板](./.github/ISSUE_TEMPLATE/device_support.md) 提交 Issue 即可协助完善只读适配或完成实体设备验证晋升。
