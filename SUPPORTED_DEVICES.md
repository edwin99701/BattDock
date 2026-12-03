# 支持设备清单与验证状态说明（SUPPORTED_DEVICES）

本清单是 **BattDock** 面向开发者与用户的权威设备兼容性记录。所有设备均严格按以下**四级验证状态**分类记录，**绝不因代码中存在适配器或通过模拟报文测试，就将其标记为已通过实体设备验证**：

> 软件内「设置 → 关于软件 → 支持设备清单」使用构建时随附的索引数据。索引与下文的匹配表均由适配器定义生成，修改设备匹配后在仓库根目录运行 `$env:PYTHONPATH="src"; python -m battdock.providers.supported_devices`。设置页按品牌、型号及连接方式合并多枚举标识，验证状态在本文记录。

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

### 当前完整匹配索引

VID:PID 为枚举身份。箭头表示从接收器读取的子设备身份，CompX BY 无冒号编码为型号回包，Apple `BLE 004C/…` 为广播标识。共享 PID 仍须通过相应适配器的集合、报告和产品串检查。通用 HID、Windows 蓝牙和 XInput 取决于设备实际公开的电量能力。所有项目的真机验证状态以表中标记为准。

<!-- BEGIN DEVICE INVENTORY -->
| 品牌 | 型号或匹配范围 | 分类 | 连接方式 | 标识 | 适配器 | 验证状态 | 附加条件 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| 8BitDo | 8BitDo Ultimate 2 Wireless | 游戏手柄 | 2.4GHz 无线连接 | `2DC8:310B`、`2DC8:6013` | `controller_hid.py` | 协议已实现，待真机验证 | — |
| AJAZZ | AJAZZ AK820 MAX | 键盘 | 2.4GHz 无线连接 | `05AC:024F` | `battery_queries.py` | 协议已实现，待真机验证 | 限定产品串 `AJAZZ AK820 MAX 2.4G`，接口 3 |
| AJAZZ | AJAZZ AK820 Max Plus | 键盘 | USB 有线连接 | `1A2C:A036` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| AJAZZ | AJAZZ AK980 PRO | 键盘 | USB 有线连接 | `0C45:8039` | `battery_queries.py` | 协议已实现，待真机验证 | 限定产品串 `AK980 PRO` |
| AJAZZ | AJAZZ AK980 PRO | 键盘 | 2.4GHz 无线连接 | `0C45:FEFE` | `battery_queries.py` | 协议已实现，待真机验证 | 限定产品串 `AJAZZ AK980 PRO 2.4G` |
| AJAZZ | AJAZZ AK992 | 键盘 | 2.4GHz 无线连接 | `320F:50C3` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| AKG | AKG N9 Hybrid | 耳机 | 2.4GHz 无线连接 | `0ECB:20D9` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Akko | Akko Dash V9 Ultra | 鼠标 | 2.4GHz 无线连接 | `38EE:000F` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Akko | Akko V9 Dash Pro | 鼠标 | 2.4GHz 无线连接 | `38EE:000C` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Alienware | Alienware AW920H | 耳机 | 对应 HID 接口 | `413C:A515` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Alienware | Alienware Pro Wireless Gaming Keyboard | 键盘 | 对应 HID 接口 | `413C:211D` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| Apple | AirPods (第 1 代) | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2002` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods (第 2 代) | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/200F` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods (第 3 代) | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2013` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods 4 | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2019` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods 4 (主动降噪) | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/201B` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods 5 | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2030`、`BLE 004C/2036` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods Max | 耳机 | BLE（需可选 WinRT 组件） | `BLE 004C/200A` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods Max (USB-C) | 耳机 | BLE（需可选 WinRT 组件） | `BLE 004C/201F` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods Max 2 | 耳机 | BLE（需可选 WinRT 组件） | `BLE 004C/202D` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods Pro | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/200E` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods Pro (第 2 代) | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2014` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods Pro 2 (USB-C) | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2024` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | AirPods Pro 3 | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2027` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Apple | Apple Magic Keyboard | 键盘 | 蓝牙连接 | `004C:0267`、`004C:029C`、`004C:0320`、`05AC:0267`、`05AC:029C`、`05AC:0320` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 须暴露蓝牙 HID Input 90 |
| Apple | Apple Magic Keyboard with Numeric Keypad | 键盘 | 蓝牙连接 | `004C:026C`、`05AC:026C` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 须暴露蓝牙 HID Input 90 |
| Apple | Apple Magic Keyboard with Touch ID | 键盘 | 蓝牙连接 | `004C:029A`、`004C:0321`、`05AC:029A`、`05AC:0321` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 须暴露蓝牙 HID Input 90 |
| Apple | Apple Magic Keyboard with Touch ID and Numeric Keypad | 键盘 | 蓝牙连接 | `004C:029F`、`004C:0322`、`05AC:029F`、`05AC:0322` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 须暴露蓝牙 HID Input 90 |
| ASTRO | ASTRO A20 X | 耳机 | USB 有线连接 | `046D:0B2E` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| ASTRO | ASTRO A20 X | 耳机 | 2.4GHz 无线连接 | `046D:0B35` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| ASTRO | ASTRO A50 / A50 X | 耳机 | 对应 HID 接口 | `046D:0B0B`、`046D:0B1C` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| ASTRO | ASTRO A50 Gen 3 | 耳机 | 2.4GHz 无线连接 | `9886:0015` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| ASTRO | ASTRO A50 Gen 4 | 耳机 | 2.4GHz 无线连接 | `9886:002A`、`9886:002D` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| ASTRO | ASTRO A50 Gen 4 | 耳机 | 对应 HID 接口 | `9886:002C` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS ProArt Mouse MD301 | 鼠标 | 2.4GHz 无线连接 | `0B05:1CD3` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS ProArt Mouse MD301 | 鼠标 | USB 有线连接 | `0B05:1CD5` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS ROG Cetra Open | 耳塞 | 对应 HID 接口 | `0B05:1CAC` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS ROG Cetra SpeedNova | 耳塞 | 对应 HID 接口 | `0B05:1AD3` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS ROG Delta II | 耳机 | 对应 HID 接口 | `0B05:1AFA`、`0B05:1D41` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS ROG Omni 接收器 | 鼠标 | 2.4GHz 无线连接 | `0B05:1ACE` | `extra_brands.py` | 协议已实现，待真机验证 | 须返回已配对设备的电量 |
| ASUS ROG | ASUS ROG Pelta | 耳机 | 对应 HID 接口 | `0B05:1B84` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS ROG Strix Go 2.4 | 耳机 | 对应 HID 接口 | `0B05:18D6` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS SmartO Mouse MD200 | 鼠标 | 2.4GHz 无线连接 | `0B05:1A24` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS TX Gaming Mini | 鼠标 | USB 有线连接 | `0B05:1AF3` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS TX Gaming Mini | 鼠标 | 2.4GHz 无线连接 | `0B05:1AF5` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS TX Gaming Mini Miku | 鼠标 | 2.4GHz 无线连接 | `0B05:1C5A` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ASUS TX Gaming Mouse | 鼠标 | 2.4GHz 无线连接 | `0B05:1A8D` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Azoth | 键盘 | USB 有线连接 | `0B05:1A83` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Azoth | 键盘 | 2.4GHz 无线连接 | `0B05:1A85` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Azoth | 键盘 | 2.4GHz 无线连接 | `0B05:1ACE → 1A85` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Azoth Extreme | 键盘 | 2.4GHz 无线连接 | `0B05:1ACE → 1B42` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Azoth Extreme | 键盘 | USB 有线连接 | `0B05:1B3F` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Azoth Extreme SE | 键盘 | 2.4GHz 无线连接 | `0B05:1ACE → 1CF1` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Azoth Extreme SE | 键盘 | USB 有线连接 | `0B05:1CEF` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Azoth X | 键盘 | USB 有线连接 | `0B05:1C24` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Azoth X | 键盘 | 2.4GHz 无线连接 | `0B05:1C25` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Chakram | 鼠标 | USB 有线连接 | `0B05:18E3` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Chakram | 鼠标 | 2.4GHz 无线连接 | `0B05:18E5` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Chakram X | 鼠标 | USB 有线连接 | `0B05:1A18` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Chakram X | 鼠标 | 2.4GHz 无线连接 | `0B05:1A1A` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Falchion | 键盘 | USB 有线连接 | `0B05:193C` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Falchion | 键盘 | 2.4GHz 无线连接 | `0B05:193E` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Falchion RX Low Profile | 键盘 | 2.4GHz 无线连接 | `0B05:1ACE → 1B06` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Falchion RX Low Profile | 键盘 | USB 有线连接 | `0B05:1B04` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Gladius II Wireless | 鼠标 | 2.4GHz 无线连接 | `0B05:18A0` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Gladius III AimPoint | 鼠标 | USB 有线连接 | `0B05:1A70` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Gladius III AimPoint | 鼠标 | 2.4GHz 无线连接 | `0B05:1A72` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Gladius III AimPoint | 鼠标 | 2.4GHz 无线连接 | `0B05:1ACE → 1A72` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Gladius III EVA-02 | 鼠标 | USB 有线连接 | `0B05:1B0A` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Gladius III EVA-02 | 鼠标 | 2.4GHz 无线连接 | `0B05:1B0C` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Gladius III Wireless | 鼠标 | USB 有线连接 | `0B05:197D` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Gladius III Wireless | 鼠标 | 2.4GHz 无线连接 | `0B05:197F` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Harpe Ace Aim Lab | 鼠标 | USB 有线连接 | `0B05:1A92` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Harpe Ace Aim Lab | 鼠标 | 2.4GHz 无线连接 | `0B05:1A94` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Harpe Ace Aim Lab | 鼠标 | 2.4GHz 无线连接 | `0B05:1ACE → 1A94` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Harpe Ace Extreme | 鼠标 | 2.4GHz 无线连接 | `0B05:1ACE → 1B68`、`0B05:1ACE → 1B69` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Harpe Ace Extreme | 鼠标 | USB 有线连接 | `0B05:1B67` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Harpe Ace Mini | 鼠标 | 2.4GHz 无线连接 | `0B05:1ACE → 1B65` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Harpe Ace Mini | 鼠标 | USB 有线连接 | `0B05:1B63` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Harpe II Ace | 鼠标 | 2.4GHz 无线连接 | `0B05:1AD0` | `extra_brands.py` | 协议已实现，待真机验证 | 经 SpeedNova 8K 接收器读取 |
| ASUS ROG | ROG Harpe II Ace | 鼠标 | USB 有线连接 | `0B05:1C69` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Keris II Ace | 鼠标 | 2.4GHz 无线连接 | `0B05:1ACE → 1B18`、`0B05:1ACE → 1B1A` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Keris II Ace | 鼠标 | USB 有线连接 | `0B05:1B16` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Keris II Origin | 鼠标 | 2.4GHz 无线连接 | `0B05:1ACE → 1C0E` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Keris II Origin | 鼠标 | USB 有线连接 | `0B05:1C0C` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Keris II Origin KJP | 鼠标 | 2.4GHz 无线连接 | `0B05:1ACE → 1D4E` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Keris II Origin KJP | 鼠标 | USB 有线连接 | `0B05:1D4C` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Keris Wireless | 鼠标 | USB 有线连接 | `0B05:195E` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Keris Wireless | 鼠标 | 2.4GHz 无线连接 | `0B05:1960` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Keris Wireless AimPoint | 鼠标 | USB 有线连接 | `0B05:1A66` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Keris Wireless AimPoint | 鼠标 | 2.4GHz 无线连接 | `0B05:1A68` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Keris Wireless AimPoint | 鼠标 | 2.4GHz 无线连接 | `0B05:1ACE → 1A68`、`0B05:1ACE → 1A6A` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Keris Wireless EVA | 鼠标 | USB 有线连接 | `0B05:1A57` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Keris Wireless EVA | 鼠标 | 2.4GHz 无线连接 | `0B05:1A59` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Pugio II | 鼠标 | USB 有线连接 | `0B05:1906` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Pugio II | 鼠标 | 2.4GHz 无线连接 | `0B05:1908` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Spatha X | 鼠标 | USB 有线连接 | `0B05:1977` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Spatha X | 鼠标 | 2.4GHz 无线连接 | `0B05:1979` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Strix Carry | 鼠标 | 2.4GHz 无线连接 | `0B05:18B4` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Strix Impact II Wireless | 鼠标 | USB 有线连接 | `0B05:1947` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Strix Impact II Wireless | 鼠标 | 2.4GHz 无线连接 | `0B05:1949` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Strix Impact III Wireless | 鼠标 | 2.4GHz 无线连接 | `0B05:1ACE → 1AD7` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Strix Morph 96 Wireless | 键盘 | 2.4GHz 无线连接 | `0B05:1ACE → 1CEA` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Strix Scope II 96 RX Wireless | 键盘 | 2.4GHz 无线连接 | `0B05:1ACE → 1B7A` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | ROG Strix Scope II 96 RX Wireless | 键盘 | USB 有线连接 | `0B05:1B78` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Strix Scope II 96 Wireless | 键盘 | USB 有线连接 | `0B05:1AAE` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | ROG Strix Scope II 96 Wireless | 键盘 | 2.4GHz 无线连接 | `0B05:1ACE → 1AB0` | `extra_brands.py` | 协议已实现，待真机验证 | 由接收器回包识别 |
| ASUS ROG | TUF Gaming M4 Wireless | 鼠标 | 2.4GHz 无线连接 | `0B05:19F4` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | TUF Gaming Mini Miku | 鼠标 | USB 有线连接 | `0B05:1C56` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ASUS ROG | TUF Gaming Mini Miku | 鼠标 | 2.4GHz 无线连接 | `0B05:1C57` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| ATK | ATK A87 Pro | 键盘 | 2.4GHz 无线连接 | `373B:111F` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| ATK | ATK A9 Ultimate | 鼠标 | USB 有线连接 | `373B:11B6` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| ATK | ATK A9 Ultimate | 鼠标 | 2.4GHz 无线连接 | `373B:11D9` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| ATK | ATK A98 | 键盘 | 2.4GHz 无线连接 | `373B:114E` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| ATK | ATK F1 Ultimate | 鼠标 | USB 有线连接 | `373B:102E` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| ATK | ATK F1 Ultimate | 鼠标 | 2.4GHz 无线连接 | `373B:1031` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| ATK | ATK N9 V2 Pro | 耳机 | 2.4GHz 无线连接 | `373B:12D4` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| ATK | ATK N9 V2 Ultimate | 耳机 | 2.4GHz 无线连接 | `373B:1262` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| ATK | ATK N9 V2 Ultra | 耳机 | 2.4GHz 无线连接 | `373B:12D6` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| ATK | ATK V75X | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `atk v75x 2.4g dongle` |
| ATK | ATK V75X | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `atk v75x` |
| ATK | ATK V75X | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `atk v75x 2.4g dongle` |
| ATK | ATK V75X | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `atk v75x` |
| ATK | ATK Z87 | 键盘 | 2.4GHz 无线连接 | `373B:1012` | `wireless_keyboards.py` | 协议已实现，待真机验证 | ATK Z87 须匹配产品串 |
| Attack Shark | Attack Shark R5 Ultra | 鼠标 | USB 有线连接 | `373E:0046` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Attack Shark | Attack Shark R5 Ultra | 鼠标 | 2.4GHz 无线连接 | `373E:0047` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Attack Shark | Attack Shark R6 | 鼠标 | USB 有线连接 | `373E:0021` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Attack Shark | Attack Shark R6 | 鼠标 | 2.4GHz 无线连接 | `373E:0022` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Attack Shark | Attack Shark R8 | 鼠标 | USB 有线连接 | `373E:003A` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Attack Shark | Attack Shark R8 | 鼠标 | 2.4GHz 无线连接 | `373E:003B` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Attack Shark | Attack Shark X98 | 键盘 | USB 有线连接 | `1A2C:A034` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| Audeze | Audeze Maxwell | 耳机 | 2.4GHz 无线连接 | `3329:4B18`、`3329:4B19` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Audeze | Audeze Maxwell | 耳机 | USB 有线连接 | `3329:4B1A`、`3329:4B1E` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Audeze | Audeze Maxwell 2 | 耳机 | 2.4GHz 无线连接 | `3329:4B28`、`3329:4B29` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Audeze | Audeze Maxwell 2 ANC | 耳机 | 2.4GHz 无线连接 | `3329:4BA9` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| AULA | AULA F108 Pro | 键盘 | 2.4GHz 无线连接 | `05AC:024F` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `f108pro dongle`、接口 3 |
| AULA | AULA F75 Max | 键盘 | 2.4GHz 无线连接 | `3554:FB40` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| AULA | AULA F87 Pro V2 C | 键盘 | 2.4GHz 无线连接 | `0C45:FEFC` | `battery_queries.py` | 协议已实现，待真机验证 | 限定 F87 Pro V2 C 产品串与接口 2 |
| AULA | AULA F87 Pro V2 C | 键盘 | USB 有线连接 | `38A6:2712` | `battery_queries.py` | 协议已实现，待真机验证 | 限定 F87 Pro V2 C 产品串与接口 2 |
| AULA | AULA F87 Pro V2D | 键盘 | 2.4GHz 无线连接 | `0C45:FEFE` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 共享接收器，接口 3，须有有效电量回包 |
| AULA | AULA F99 MAX | 键盘 | 2.4GHz 无线连接 | `05AC:024F` | `battery_queries.py` | 协议已实现，待真机验证 | 限定产品串 `F99 MAX Dongle` |
| AULA | AULA V3 SE | 鼠标 | 2.4GHz 无线连接 | `3554:F5D5` | `battery_queries.py` | 协议已实现，待真机验证 | 限定产品串 `2.4G Wireless Receiver` |
| AULA / MCHOSE | 2.4G 无线键盘 | 键盘 | 2.4GHz 无线连接 | `3554:FA09` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| Beats | Beats Fit Pro | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2012` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Beats Flex | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2010` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Beats Solo 3 | 耳机 | BLE（需可选 WinRT 组件） | `BLE 004C/2006` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Beats Solo 4 | 耳机 | BLE（需可选 WinRT 组件） | `BLE 004C/2025` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Beats Solo Buds | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2026` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Beats Solo Pro | 耳机 | BLE（需可选 WinRT 组件） | `BLE 004C/200C` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Beats Studio 3 | 耳机 | BLE（需可选 WinRT 组件） | `BLE 004C/2007`、`BLE 004C/2009` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Beats Studio Buds | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2011` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Beats Studio Buds+ | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2016` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Beats Studio Pro | 耳机 | BLE（需可选 WinRT 组件） | `BLE 004C/2017` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | BeatsX | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2005` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Powerbeats 3 | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/2003` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Powerbeats 4 | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/200D` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Powerbeats Fit | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/202F` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Powerbeats Pro | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/200B` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| Beats | Powerbeats Pro 2 | 耳塞 | BLE（需可选 WinRT 组件） | `BLE 004C/201D` | `bluetooth_provider.py` | 协议已实现，待真机验证 | Windows 标准蓝牙电量另见通用条目 |
| BEITONG | BEITONG KP20 | 游戏手柄 | 2.4GHz 无线连接 | `20BC:5128` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| CHERRY | CHERRY MX 2.0S Wireless | 键盘 | 2.4GHz 无线连接 | `046A:01AC` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| CHERRY | CHERRY MX 2.0S WL Pro | 键盘 | USB 有线连接 | `046A:01DE` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| CHERRY | CHERRY MX 2.0S WL Pro | 键盘 | 2.4GHz 无线连接 | `046A:01E0` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| CHERRY | CHERRY MX 3.0S Wireless | 键盘 | USB 有线连接 | `046A:00E3` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| CHERRY | CHERRY MX 3.0S Wireless | 键盘 | 2.4GHz 无线连接 | `046A:00EA` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| CHERRY | CHERRY PIXIU 75 | 键盘 | 2.4GHz 无线连接 | `046A:01E4` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Dark Core RGB Pro | 鼠标 | 对应 HID 接口 | `1B1C:1B80` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Dark Core RGB Pro | 鼠标 | 2.4GHz 无线连接 | `1B1C:1B81` | `corsair_hid.py` | 协议已实现，待真机验证 | 须返回已配对设备的电量 |
| Corsair | Corsair Dark Core RGB Pro SE | 鼠标 | 对应 HID 接口 | `1B1C:1B7E` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Dark Core RGB Pro SE | 鼠标 | 2.4GHz 无线连接 | `1B1C:1B7F` | `corsair_hid.py` | 协议已实现，待真机验证 | 须返回已配对设备的电量 |
| Corsair | Corsair Darkstar Wireless | 鼠标 | 对应 HID 接口 | `1B1C:1BB2` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Harpoon RGB Wireless | 鼠标 | 对应 HID 接口 | `1B1C:1B5E` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Harpoon RGB Wireless | 鼠标 | 2.4GHz 无线连接 | `1B1C:1B65` | `corsair_hid.py` | 协议已实现，待真机验证 | 须返回已配对设备的电量 |
| Corsair | Corsair Harpoon V2 Wireless | 鼠标 | 对应 HID 接口 | `1B1C:2B2E` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair HS80 MAX Wireless | 耳机 | 对应 HID 接口 | `1B1C:0A97` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair HS80 RGB Wireless | 耳机 | USB 有线连接 | `1B1C:0A69` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair HS80 RGB Wireless | 耳机 | 2.4GHz 无线连接 | `1B1C:0A6B`、`1B1C:0A73` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Ironclaw RGB Wireless | 鼠标 | 对应 HID 接口 | `1B1C:1B4C` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Ironclaw RGB Wireless | 鼠标 | 2.4GHz 无线连接 | `1B1C:1B66` | `corsair_hid.py` | 协议已实现，待真机验证 | 须返回已配对设备的电量 |
| Corsair | Corsair Ironclaw Wireless SE | 鼠标 | 对应 HID 接口 | `1B1C:2B32` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair K100 Air Wireless | 键盘 | 对应 HID 接口 | `1B1C:1BAB` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair K57 RGB Wireless | 键盘 | 2.4GHz 无线连接 | `1B1C:1B62` | `corsair_hid.py` | 协议已实现，待真机验证 | 须返回已配对设备的电量 |
| Corsair | Corsair K57 RGB Wireless | 键盘 | 对应 HID 接口 | `1B1C:1B6E` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair K65 Plus Wireless | 键盘 | 2.4GHz 无线连接 | `1B1C:2B07` | `corsair_hid.py` | 协议已实现，待真机验证 | 须返回已配对设备的电量 |
| Corsair | Corsair K65 Plus Wireless | 键盘 | 对应 HID 接口 | `1B1C:2B10`、`1B1C:2B11`、`1B1C:2B23` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair K70 Core TKL Wireless | 键盘 | 对应 HID 接口 | `1B1C:2B02` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair K70 Pro Mini Wireless | 键盘 | 对应 HID 接口 | `1B1C:1BB6`、`1B1C:1BD3` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Katar Pro Wireless | 鼠标 | 2.4GHz 无线连接 | `1B1C:1B94` | `corsair_hid.py` | 协议已实现，待真机验证 | 须返回已配对设备的电量 |
| Corsair | Corsair M55 Wireless | 鼠标 | 对应 HID 接口 | `1B1C:1BFB` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair M65 RGB Ultra Wireless | 鼠标 | 对应 HID 接口 | `1B1C:1BB5`、`1B1C:1BD6` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair M75 Air | 鼠标 | 对应 HID 接口 | `1B1C:1BF2` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair M75 Wireless | 鼠标 | 对应 HID 接口 | `1B1C:1BF1`、`1B1C:2B08` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair MAKR 75 | 键盘 | 对应 HID 接口 | `1B1C:2B04` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Nightsabre Wireless | 鼠标 | 对应 HID 接口 | `1B1C:1BB8` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Sabre RGB Pro Wireless | 鼠标 | 对应 HID 接口 | `1B1C:1B98` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Scimitar Elite Wireless SE | 鼠标 | 对应 HID 接口 | `1B1C:2B22` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Scimitar RGB Elite Wireless | 鼠标 | 对应 HID 接口 | `1B1C:1BDB` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair SLIPSTREAM 接收器 | 鼠标 | 2.4GHz 无线连接 | `1B1C:1BA6`、`1B1C:1BDC`、`1B1C:2B00` | `corsair_hid.py` | 协议已实现，待真机验证 | 须返回已配对设备的电量 |
| Corsair | Corsair Virtuoso RGB Wireless | 耳机 | USB 有线连接 | `1B1C:0A3D`、`1B1C:0A43`、`1B1C:0A62` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Virtuoso RGB Wireless | 耳机 | 2.4GHz 无线连接 | `1B1C:0A3E`、`1B1C:0A44`、`1B1C:0A64` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Virtuoso RGB Wireless SE | 耳机 | USB 有线连接 | `1B1C:0A3F` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Virtuoso RGB Wireless SE | 耳机 | 2.4GHz 无线连接 | `1B1C:0A40` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Virtuoso RGB Wireless XT | 耳机 | USB 有线连接 | `1B1C:0A41` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Virtuoso RGB Wireless XT | 耳机 | 2.4GHz 无线连接 | `1B1C:0A42` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Void / HS70 Wireless | 耳机 | 对应 HID 接口 | `1B1C:0A14`、`1B1C:0A16`、`1B1C:0A17`、`1B1C:0A1A`、`1B1C:0A1D`、`1B1C:0A2B`、`1B1C:0A38`、`1B1C:0A4F`、`1B1C:0A51`、`1B1C:0A52`、`1B1C:0A55`、`1B1C:0A56`、`1B1C:0A75`、`1B1C:1B1C`、`1B1C:1B23`、`1B1C:1B27`、`1B1C:1B29`、`1B1C:1B2A` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| Corsair | Corsair Void / Virtuoso / HS80 MAX Wireless | 耳机 | 对应 HID 接口 | `1B1C:2A02`、`1B1C:2A03`、`1B1C:2A05`、`1B1C:2A08`、`1B1C:2A0C`、`1B1C:2A0F`、`1B1C:2A12` | `corsair_hid.py` | 协议已实现，待真机验证 | — |
| CROCIRIS | CROCIRIS X7 | 鼠标 | 2.4GHz 无线连接 | `36F9:AA20` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| DAREU | DAREU A950 Air | 鼠标 | 2.4GHz 无线连接 | `260D:1175` | `battery_queries.py` | 协议已实现，待真机验证 | 限定产品串 `DAREU Receiver` |
| DAREU | DAREU A950 Wing | 鼠标 | 2.4GHz 无线连接 | `260D:1154` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| DAREU | DAREU A950 Wing | 鼠标 | USB 有线连接 | `260D:1196` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Darmoshark | Darmoshark N5 | 鼠标 | USB 有线连接 | `1915:073C` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Edifier | Edifier Halo Space | 耳机 | 对应 HID 接口 | `2D99:E049` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| EPOS | EPOS H3PRO Hybrid | 耳机 | 对应 HID 接口 | `1395:0101`、`1395:0303` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| EWEADN | EWEADN X23 Pro | 鼠标 | 2.4GHz 无线连接 | `04F3:026F` | `passive_hid.py` | 协议已实现，待真机验证 | 须接收有效电量报告，限定产品串 `X23 Pro Receiver` |
| EWEADN | EWEADN X87 | 键盘 | 2.4GHz 无线连接 | `0C45:FEFE` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 共享接收器，接口 3，须有有效电量回包 |
| FIFINE | FIFINE HT6 | 耳机 | 2.4GHz 无线连接 | `3142:00C3` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Flydigi | Flydigi Apex 5 | 游戏手柄 | 2.4GHz 无线连接 | `37D7:2501` | `controller_hid.py` | 协议已实现，待真机验证 | — |
| Flydigi | Flydigi Apex 6 | 游戏手柄 | 2.4GHz 无线连接 | `37D7:2502` | `controller_hid.py` | 协议已实现，待真机验证 | — |
| Fractal Design | Fractal Design Scape | 耳机 | 对应 HID 接口 | `36BC:0001`、`36BC:2001` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| GameSir | GameSir Nova 2 / Nova 2 Lite | 游戏手柄 | 2.4GHz 无线连接 | `3537:1098` | `controller_hid.py` | 协议已实现，待真机验证 | — |
| GameSir | GameSir Nova 2 Lite | 游戏手柄 | USB 有线连接 | `3537:100F` | `controller_hid.py` | 协议已实现，待真机验证 | — |
| GameSir | GameSir Super Nova | 游戏手柄 | USB 有线连接 | `3537:100E` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| GameSir | GameSir Super Nova / Tarantula Pro | 游戏手柄 | 2.4GHz 无线连接 | `3537:103E` | `controller_hid.py` | 协议已实现，待真机验证 | — |
| GameSir | GameSir Tarantula Pro | 游戏手柄 | 2.4GHz 无线连接 | `3537:1050` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model D 2 PRO | 鼠标 | USB 有线连接 | `258A:201A` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model D 2 PRO | 鼠标 | 2.4GHz 无线连接 | `258A:2034` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model D 2 PRO 4K/8KHz Edition | 鼠标 | USB 有线连接 | `258A:201C` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model D 2 PRO 4K/8KHz Edition | 鼠标 | 2.4GHz 无线连接 | `258A:2036` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model D Wireless | 鼠标 | USB 有线连接 | `258A:2012` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model D Wireless | 鼠标 | 2.4GHz 无线连接 | `258A:2023` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model D- Wireless | 鼠标 | USB 有线连接 | `258A:2014` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model D- Wireless | 鼠标 | 2.4GHz 无线连接 | `258A:2025` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model O 2 PRO | 鼠标 | USB 有线连接 | `258A:2019` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model O 2 PRO | 鼠标 | 2.4GHz 无线连接 | `258A:2033` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model O 2 PRO 4K/8KHz Edition | 鼠标 | USB 有线连接 | `258A:201B` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model O 2 PRO 4K/8KHz Edition | 鼠标 | 2.4GHz 无线连接 | `258A:2035` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model O PRO Wireless | 鼠标 | USB 有线连接 | `258A:2015` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model O PRO Wireless | 鼠标 | 2.4GHz 无线连接 | `258A:2027` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model O Wireless | 鼠标 | USB 有线连接 | `258A:2011` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model O Wireless | 鼠标 | 2.4GHz 无线连接 | `258A:2022` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model O- Wireless | 鼠标 | USB 有线连接 | `258A:2013` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Model O- Wireless | 鼠标 | 2.4GHz 无线连接 | `258A:2024` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Series 2 PRO | 鼠标 | USB 有线连接 | `258A:201D` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Series 2 PRO | 鼠标 | 2.4GHz 无线连接 | `258A:2039` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Series One PRO Wireless | 鼠标 | USB 有线连接 | `258A:2018` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Glorious | Glorious Series One PRO Wireless | 鼠标 | 2.4GHz 无线连接 | `258A:2031` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| GravaStar | GravaStar Mercury K98 Pro | 键盘 | USB 有线连接 | `372E:10E5`、`372E:10FE` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud Alpha 2 Wireless | 耳机 | 对应 HID 接口 | `03F0:08BE` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud Alpha Wireless | 耳机 | 对应 HID 接口 | `03F0:098D`、`03F0:1743`、`03F0:1765` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud Core Wireless DTS | 耳机 | 对应 HID 接口 | `0951:173F` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud Flight | 耳机 | 对应 HID 接口 | `03F0:0E90`、`0951:16C4`、`0951:1723`、`0951:1749` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud Flight S | 耳机 | 对应 HID 接口 | `0951:16EA`、`0951:16EB` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud II Core Wireless | 耳机 | 对应 HID 接口 | `03F0:069F`、`03F0:0795`、`03F0:0995` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud II Wireless | 耳机 | 对应 HID 接口 | `03F0:018B`、`03F0:0696`、`0951:1718` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud III S Wireless | 耳机 | 对应 HID 接口 | `03F0:02CC`、`03F0:06BE` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud III Wireless | 耳机 | 对应 HID 接口 | `03F0:05B7`、`03F0:0C9D`、`03F0:0FCC` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud Stinger 2 Wireless | 耳机 | 对应 HID 接口 | `03F0:0D93` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud Stinger Core Wireless | 耳机 | 对应 HID 接口 | `03F0:0A93`、`0951:170B`、`0951:1713` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Cloud Stinger Core Wireless DTS | 耳机 | 对应 HID 接口 | `03F0:0A8E` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Pulsefire Dart | 鼠标 | 对应 HID 接口 | `0951:16E1` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Pulsefire Haste 2 Core | 鼠标 | 对应 HID 接口 | `03F0:0AB5` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Pulsefire Haste 2 Mini | 鼠标 | 对应 HID 接口 | `03F0:0DA0` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Pulsefire Haste 2 Wireless | 鼠标 | 对应 HID 接口 | `03F0:0D97`、`03F0:0F98` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Pulsefire Haste Wireless | 鼠标 | 对应 HID 接口 | `03F0:028E` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| HyperX | HyperX Pulsefire Haste Wireless | 鼠标 | USB 有线连接 | `03F0:048E` | `hyperx_hid.py` | 协议已实现，待真机验证 | — |
| Incott | Incott G23 V2 Pro | 鼠标 | 2.4GHz 无线连接 | `093A:522C` | `passive_hid.py` | 协议已实现，待真机验证 | 须接收有效电量报告，限定产品串 `incott 8K wireless mouse` |
| Inphic | Inphic IN9 SLE | 鼠标 | 2.4GHz 无线连接 | `7768:642C` | `passive_hid.py` | 协议已实现，待真机验证 | 须接收有效电量报告 |
| Inphic | Inphic IN9 SLE | 鼠标 | USB 有线连接 | `7768:6D2C` | `passive_hid.py` | 协议已实现，待真机验证 | 须接收有效电量报告 |
| Jabra | Jabra Evolve2 65 Flex | 耳机 | 对应 HID 接口 | `0B0E:2517`、`0B0E:2518`、`0B0E:2519` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Jabra | Jabra Evolve3 75 | 耳机 | 对应 HID 接口 | `0B0E:2546`、`0B0E:2547`、`0B0E:2548` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Jabra | Jabra Headset (Link 380) | 耳机 | 对应 HID 接口 | `0B0E:24C7`、`0B0E:24C8`、`0B0E:24C9`、`0B0E:24CA` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Jabra | Jabra Headset (Link 390) | 耳机 | 对应 HID 接口 | `0B0E:2E50`、`0B0E:2E51`、`0B0E:2E56`、`0B0E:2E57` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 350 Wireless | 耳机 | 对应 HID 接口 | `0ECB:206B` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 360 Wireless | 耳机 | 对应 HID 接口 | `0ECB:2115` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 520 Wireless | 耳机 | 2.4GHz 无线连接 | `0ECB:218D` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 520 Wireless | 耳机 | USB 有线连接 | `0ECB:218E` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 520X Wireless | 耳机 | 2.4GHz 无线连接 | `0ECB:21A7` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 520X Wireless | 耳机 | USB 有线连接 | `0ECB:21A9` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 610 Wireless | 耳机 | 对应 HID 接口 | `0ECB:205C` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 650 Wireless | 耳机 | 2.4GHz 无线连接 | `0ECB:2125` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 650 Wireless | 耳机 | USB 有线连接 | `0ECB:2126` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 650X Wireless | 耳机 | 2.4GHz 无线连接 | `0ECB:213B` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 650X Wireless | 耳机 | USB 有线连接 | `0ECB:213D` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 810 Wireless | 耳机 | 对应 HID 接口 | `0ECB:2069` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 850 Wireless | 耳机 | 2.4GHz 无线连接 | `0ECB:219A` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 850 Wireless | 耳机 | USB 有线连接 | `0ECB:219B` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 910 Wireless | 耳机 | 对应 HID 接口 | `0ECB:2088` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 950 Wireless | 耳机 | 2.4GHz 无线连接 | `0ECB:2127` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 950 Wireless | 耳机 | USB 有线连接 | `0ECB:2128` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 950X Wireless | 耳机 | 2.4GHz 无线连接 | `0ECB:213E` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| JBL | JBL Quantum 950X Wireless | 耳机 | USB 有线连接 | `0ECB:2140` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Keychron | Keychron M5 8K | 鼠标 | USB 有线连接 | `3434:D048` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Keychron | Keychron M6 | 鼠标 | USB 有线连接 | `3434:D060` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Atlantis / Thorn | 鼠标 | 2.4GHz 无线连接 | `3554:F50D`、`3554:F510` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Atlantis / Thorn | 鼠标 | USB 有线连接 | `3554:F50F` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Atlantis Mini | 鼠标 | USB 有线连接 | `37B0:0028` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Atlantis Mini | 鼠标 | 2.4GHz 无线连接 | `37B0:002A`、`37B0:002B` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Atlantis OG Champion | 鼠标 | USB 有线连接 | `37B0:0025` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Atlantis OG Champion | 鼠标 | 2.4GHz 无线连接 | `37B0:0027` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Aurora 系列接收器 | 鼠标 | 2.4GHz 无线连接 | `37B0:0001`、`37B0:0003`、`37B0:002E`、`37B0:0036`、`37B0:0048` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Inca | 鼠标 | USB 有线连接 | `37B0:0009` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Inca | 鼠标 | 2.4GHz 无线连接 | `37B0:000F`、`37B0:0010` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Inca V2 | 鼠标 | USB 有线连接 | `37B0:005A` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Maya | 鼠标 | USB 有线连接 | `37B0:0011`、`37B0:003C`、`37B0:0050` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Maya | 鼠标 | 2.4GHz 无线连接 | `37B0:0013`、`37B0:0015` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Maya M | 鼠标 | USB 有线连接 | `37B0:002C`、`37B0:0052` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Mini | 鼠标 | USB 有线连接 | `37B0:0046` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Mini | 鼠标 | 2.4GHz 无线连接 | `37B0:0054` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Orcus | 鼠标 | USB 有线连接 | `37B0:0042` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Orcus V2 | 鼠标 | USB 有线连接 | `37B0:0056` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Paro | 鼠标 | USB 有线连接 | `37B0:0007` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Paro | 鼠标 | 2.4GHz 无线连接 | `37B0:000D`、`37B0:000E` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Tachi Lite | 鼠标 | USB 有线连接 | `37B0:001C` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Tachi Lite | 鼠标 | 2.4GHz 无线连接 | `37B0:001E` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Thorn | 鼠标 | USB 有线连接 | `37B0:0017` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Thorn | 鼠标 | 2.4GHz 无线连接 | `37B0:0019`、`37B0:001B` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Thorn V2 | 鼠标 | USB 有线连接 | `37B0:0021`、`37B0:0030`、`37B0:0040` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| LAMZU | LAMZU Thorn V2 | 鼠标 | 2.4GHz 无线连接 | `37B0:0023`、`37B0:0032` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Lenovo | Lenovo Wireless VoIP Headset | 耳机 | 对应 HID 接口 | `17EF:A07D` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Lofree | Lofree Flow Lite84 | 键盘 | 2.4GHz 无线连接 | `05AC:024F` | `battery_queries.py` | 协议已实现，待真机验证 | 限定产品串 `2.4G Wireless Receiver` |
| Logitech | Logitech G Pro 2 Lightspeed | 鼠标 | USB 有线连接 | `046D:C0A4` | `logitech_hidpp.py` | 协议已实现，待真机验证 | 须暴露 HID++ 2.0 电量特性 |
| Logitech | Logitech G Pro Wireless | 鼠标 | USB 有线连接 | `046D:C088` | `logitech_hidpp.py` | 协议已实现，待真机验证 | 须暴露 HID++ 2.0 电量特性 |
| Logitech | Logitech G Pro Wireless Headset | 耳机 | 对应 HID 接口 | `046D:0AA7` | `logitech_hidpp.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G Pro X 2 Lightspeed | 耳机 | 2.4GHz 无线连接 | `046D:0AF7` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G Pro X 2 Lightspeed | 耳机 | 对应 HID 接口 | `046D:0AFB`、`046D:0AFC` | `logitech_hidpp.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G Pro X 3 Lightspeed | 耳机 | 2.4GHz 无线连接 | `046D:0B45` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G Pro X Superlight | 鼠标 | USB 有线连接 | `046D:C094` | `logitech_hidpp.py` | 协议已实现，待真机验证 | 须暴露 HID++ 2.0 电量特性 |
| Logitech | Logitech G Pro X Superlight 2 | 鼠标 | USB 有线连接 | `046D:C09B` | `logitech_hidpp.py` | 协议已实现，待真机验证 | 须暴露 HID++ 2.0 电量特性 |
| Logitech | Logitech G Pro X Wireless | 耳机 | 对应 HID 接口 | `046D:0AAA`、`046D:0ABA` | `logitech_hidpp.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G325 LIGHTSPEED | 耳机 | 2.4GHz 无线连接 | `046D:0B21` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G522 Lightspeed | 耳机 | 2.4GHz 无线连接 | `046D:0B18` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G533 | 耳机 | 对应 HID 接口 | `046D:0A66` | `logitech_hidpp.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G535 | 耳机 | 对应 HID 接口 | `046D:0AC4` | `logitech_hidpp.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G633 | 耳机 | 对应 HID 接口 | `046D:0A5C` | `logitech_hidpp.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G635 | 耳机 | 对应 HID 接口 | `046D:0A89` | `logitech_hidpp.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G733 | 耳机 | 对应 HID 接口 | `046D:0AB5`、`046D:0AFE`、`046D:0B1F` | `logitech_hidpp.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G915 | 键盘 | USB 有线连接 | `046D:C33E` | `logitech_hidpp.py` | 协议已实现，待真机验证 | 须暴露 HID++ 2.0 电量特性 |
| Logitech | Logitech G930 | 耳机 | 2.4GHz 无线连接 | `046D:0A1F` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G933 | 耳机 | 对应 HID 接口 | `046D:0A5B` | `logitech_hidpp.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech G935 | 耳机 | 对应 HID 接口 | `046D:0A87` | `logitech_hidpp.py` | 协议已实现，待真机验证 | — |
| Logitech | Logitech HID++ 2.0 键盘 | 键盘 | 2.4GHz / USB（设备须提供电量） | `HID++ 2.0` | `logitech_hidpp.py` | 协议已实现，待真机验证 | 须暴露电量特性，接收器由槽位回包识别 |
| Logitech | Logitech HID++ 2.0 鼠标 | 鼠标 | 2.4GHz / USB（设备须提供电量） | `HID++ 2.0` | `logitech_hidpp.py` | 协议已实现，待真机验证 | 须暴露电量特性，接收器由槽位回包识别 |
| Logitech | MX Keys / MX Mechanical | 键盘 | 2.4GHz / USB（设备须提供电量） | `HID++ 2.0` | `logitech_hidpp.py` | 协议已实现，待真机验证 | 须暴露 HID++ 2.0 电量特性 |
| Logitech | MX Master / MX Anywhere / G502 / G304 / G305 / G903 | 鼠标 | 2.4GHz / USB（设备须提供电量） | `HID++ 2.0` | `logitech_hidpp.py` | 协议已实现，待真机验证 | 须暴露 HID++ 2.0 电量特性 |
| MCHOSE | MCHOSE A5 Pro / A5 Pro Max | 鼠标 | 2.4GHz 无线连接 | `2023:F013`、`2023:F015` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE A5 Pro / A5 Pro Max | 鼠标 | USB 有线连接 | `2023:F017`、`2023:F019` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE A7 V2 (1K Dongle) | 鼠标 | 对应 HID 接口 | `3837:100A` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE A7 V2 (8K Dongle) | 鼠标 | 对应 HID 接口 | `3837:100B` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE A7 V2 Pro | 鼠标 | 对应 HID 接口 | `3837:4018` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE A7 V2 Pro+ | 鼠标 | 对应 HID 接口 | `3837:4023` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE A7 V2 Ultra | 鼠标 | 对应 HID 接口 | `3837:4019` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE A7 V2 Ultra+ | 鼠标 | 对应 HID 接口 | `3837:4021` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE G3 V2 / G3 A | 鼠标 | 2.4GHz 无线连接 | `3837:4245` | `battery_queries.py` | 协议已实现，待真机验证 | 限定 MCHOSE G3 V2、MCHOSE G3 A 产品串 |
| MCHOSE | MCHOSE G75 Pro | 键盘 | 2.4GHz 无线连接 | `030000000115` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE G75 V2 | 键盘 | 2.4GHz 无线连接 | `030000000335` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE G87 | 键盘 | 2.4GHz 无线连接 | `03000000021C` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE G87 V2 | 键盘 | 2.4GHz 无线连接 | `0A0000000034` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE G98 | 键盘 | 2.4GHz 无线连接 | `030000000132` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE G98 Pro | 键盘 | 2.4GHz 无线连接 | `0A0000000003` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE G98 V2 | 键盘 | 2.4GHz 无线连接 | `0A0000000018` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE GX87 | 键盘 | 2.4GHz 无线连接 | `030000000174` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE GX87 V2 | 键盘 | 2.4GHz 无线连接 | `0300000001ED` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE K87 | 键盘 | 2.4GHz 无线连接 | `030000000135` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE K87 V3 | 键盘 | 2.4GHz 无线连接 | `3837:1015` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE K99 | 键盘 | 2.4GHz 无线连接 | `030000000077` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE K99 V2 | 键盘 | 2.4GHz 无线连接 | `0300000001DF` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE KX75 | 键盘 | 2.4GHz 无线连接 | `0300000001C7` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE L7 / A7 V2 (Dongle) | 鼠标 | 对应 HID 接口 | `5253:1020` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE UT98 | 键盘 | 2.4GHz 无线连接 | `0A000000002B` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE V9 Pro | 耳机 | 2.4GHz 无线连接 | `291D:385D` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE V9 Pro 2 | 耳机 | 对应 HID 接口 | `3837:6011` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE V9 Turbo+ | 耳机 | 2.4GHz 无线连接 | `3837:600A` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE X75 | 键盘 | 2.4GHz 无线连接 | `0300000000D6` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE X75 V2 | 键盘 | 2.4GHz 无线连接 | `0300000001C6` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE X9 | 耳机 | 2.4GHz 无线连接 | `3837:6045` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| MCHOSE | MCHOSE Z75 | 键盘 | 2.4GHz 无线连接 | `0A0000000001` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE Z75S | 键盘 | 2.4GHz 无线连接 | `0A0000000009` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| MCHOSE | MCHOSE 无线键盘 | 键盘 | 2.4GHz 无线连接 | `41E4:2001` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| MCHOSE / AULA | 无线键盘 | 键盘 | 2.4GHz 无线连接 | `05AC:024F` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| MOONDROP | MOONDROP GM01 Pro | 耳机 | 对应 HID 接口 | `35D8:0133` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Motospeed | Motospeed X6 | 鼠标 | 2.4GHz 无线连接 | `0BDA:FFE0` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Ninjutso | Ninjutso Sora V2 | 鼠标 | USB 有线连接 | `1915:AE11` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Ninjutso | Ninjutso Sora V2 | 鼠标 | 2.4GHz 无线连接 | `1915:AE1C` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Ninjutso | Ninjutso Sora V3 | 鼠标 | USB 有线连接 | `093A:E010` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Ninjutso | Ninjutso Sora V3 | 鼠标 | 2.4GHz 无线连接 | `093A:EB02` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| NuPhy | NuPhy WH80 | 键盘 | USB 有线连接 | `19F5:A011` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Poly | Poly Voyager (BT600) | 耳机 | 对应 HID 接口 | `047F:02EE`、`047F:02F7` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Poly | Poly Voyager Focus 2 / BT700 | 耳机 | 对应 HID 接口 | `047F:02E6` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Pulsar | Pulsar X2 V2 | 鼠标 | USB 有线连接 | `3554:F507` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Pulsar | Pulsar X2 V2 | 鼠标 | 2.4GHz 无线连接 | `3554:F508`、`3554:F509` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Rapoo | Rapoo VT3 MAX | 鼠标 | 2.4GHz 无线连接 | `24AE:1417` | `rapoo_hid.py` | 协议已实现，待真机验证 | 须接收有效被动电量报告 |
| Rapoo | Rapoo VT3 MAX | 鼠标 | USB 有线连接 | `24AE:4617` | `rapoo_hid.py` | 协议已实现，待真机验证 | 须接收有效被动电量报告 |
| Rapoo | Rapoo VT3S | 鼠标 | 2.4GHz 无线连接 | `24AE:1411` | `rapoo_hid.py` | 协议已实现，待真机验证 | 须接收有效被动电量报告 |
| Rapoo | Rapoo VT9 | 鼠标 | 2.4GHz 无线连接 | `24AE:1414` | `rapoo_hid.py` | 协议已实现，待真机验证 | 须接收有效被动电量报告 |
| Rapoo | Rapoo VT9 | 鼠标 | USB 有线连接 | `24AE:4614` | `rapoo_hid.py` | 协议已实现，待真机验证 | 须接收有效被动电量报告 |
| Rapoo | Rapoo VT9 Pro | 鼠标 | 2.4GHz 无线连接 | `24AE:1205` | `rapoo_hid.py` | 协议已实现，待真机验证 | 须接收有效被动电量报告 |
| Rapoo | Rapoo VT9 Pro | 鼠标 | USB 有线连接 | `24AE:4405` | `rapoo_hid.py` | 协议已实现，待真机验证 | 须接收有效被动电量报告 |
| Razer | Razer Barracuda X (2021) | 耳机 | 2.4GHz 无线连接 | `1532:0536` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Barracuda X (2022) YS-Tech | 耳机 | 2.4GHz 无线连接 | `1532:0550` | `passive_hid.py` | 协议已实现，待真机验证 | 须接收有效电量报告 |
| Razer | Razer Barracuda X Chroma | 耳机 | 2.4GHz 无线连接 | `1532:0574` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk Ultimate | 鼠标 | USB 有线连接 | `1532:0086` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk Ultimate | 鼠标 | 2.4GHz 无线连接 | `1532:0088` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk V3 Pro | 鼠标 | USB 有线连接 | `1532:00AA` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk V3 Pro | 鼠标 | 2.4GHz 无线连接 | `1532:00AB` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk V3 Pro 35K | 鼠标 | USB 有线连接 | `1532:00CC` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk V3 Pro 35K | 鼠标 | 2.4GHz 无线连接 | `1532:00CD` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk V3 Pro 35K Phantom Green Edition | 鼠标 | USB 有线连接 | `1532:00D6` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk V3 Pro 35K Phantom Green Edition | 鼠标 | 2.4GHz 无线连接 | `1532:00D7` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk V3 X HyperSpeed | 鼠标 | 2.4GHz 无线连接 | `1532:00B9` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk V4 Pro | 鼠标 | USB 有线连接 | `1532:00E2` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk V4 Pro | 鼠标 | 2.4GHz 无线连接 | `1532:00E3` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Basilisk X HyperSpeed | 鼠标 | 2.4GHz 无线连接 | `1532:0083` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackShark V2 HyperSpeed | 耳机 | 2.4GHz 无线连接 | `1532:0565` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackShark V2 HyperSpeed | 耳机 | USB 有线连接 | `1532:056E` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackShark V2 Pro (2020) | 耳机 | 2.4GHz 无线连接 | `1532:0528` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackShark V2 Pro (PlayStation) | 耳机 | 2.4GHz 无线连接 | `1532:1014` | `passive_hid.py` | 协议已实现，待真机验证 | 须接收有效电量报告 |
| Razer | Razer BlackShark V3 | 耳机 | 2.4GHz 无线连接 | `1532:057A` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackShark V3 X HyperSpeed | 耳机 | USB 有线连接 | `1532:057C` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackShark V3 X HyperSpeed | 耳机 | 2.4GHz 无线连接 | `1532:057D` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V3 Mini HyperSpeed | 键盘 | USB 有线连接 | `1532:0258` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V3 Mini HyperSpeed | 键盘 | 2.4GHz 无线连接 | `1532:0271` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V3 Pro | 键盘 | USB 有线连接 | `1532:025A` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V3 Pro | 键盘 | 2.4GHz 无线连接 | `1532:025C` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V4 Low-Profile HyperSpeed | 键盘 | 2.4GHz 无线连接 | `1532:02C9` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V4 Low-Profile HyperSpeed | 键盘 | USB 有线连接 | `1532:02CC` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V4 Low-Profile TKL HyperSpeed | 键盘 | 2.4GHz 无线连接 | `1532:02D2` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V4 Low-Profile TKL HyperSpeed | 键盘 | USB 有线连接 | `1532:02D4` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V4 Mini HyperSpeed | 键盘 | USB 有线连接 | `1532:02B9` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V4 Mini HyperSpeed | 键盘 | 2.4GHz 无线连接 | `1532:02BA` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V4 TKL HyperSpeed | 键盘 | 2.4GHz 无线连接 | `1532:02D5` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer BlackWidow V4 TKL HyperSpeed | 键盘 | USB 有线连接 | `1532:02D7` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Cobra HyperSpeed | 鼠标 | USB 有线连接 | `1532:00DA` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Cobra HyperSpeed | 鼠标 | 2.4GHz 无线连接 | `1532:00DB` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Cobra Pro | 鼠标 | USB 有线连接 | `1532:00AF` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Cobra Pro | 鼠标 | 2.4GHz 无线连接 | `1532:00B0` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathAdder V2 Pro | 鼠标 | USB 有线连接 | `1532:007C` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathAdder V2 Pro | 鼠标 | 2.4GHz 无线连接 | `1532:007D` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathAdder V2 X HyperSpeed | 鼠标 | 2.4GHz 无线连接 | `1532:009C` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathAdder V3 HyperSpeed | 鼠标 | USB 有线连接 | `1532:00C4` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathAdder V3 HyperSpeed | 鼠标 | 2.4GHz 无线连接 | `1532:00C5` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathAdder V3 Pro | 鼠标 | USB 有线连接 | `1532:00B6`、`1532:00C2` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathAdder V3 Pro | 鼠标 | 2.4GHz 无线连接 | `1532:00B7`、`1532:00C3` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathAdder V4 Pro | 鼠标 | USB 有线连接 | `1532:00BE` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathAdder V4 Pro | 鼠标 | 2.4GHz 无线连接 | `1532:00BF` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathStalker V2 Pro | 键盘 | 2.4GHz 无线连接 | `1532:0290` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathStalker V2 Pro | 键盘 | USB 有线连接 | `1532:0292` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathStalker V2 Pro TKL | 键盘 | 2.4GHz 无线连接 | `1532:0296` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer DeathStalker V2 Pro TKL | 键盘 | USB 有线连接 | `1532:0298` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer HyperPolling 4K/8K Mouse | 鼠标 | 2.4GHz 无线连接 | `1532:00B3` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Joro | 键盘 | 2.4GHz 无线连接 | `1532:02CD` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Kraken Kitty V3 Pro | 耳机 | USB 有线连接 | `1532:0587` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Kraken Kitty V3 Pro | 耳机 | 2.4GHz 无线连接 | `1532:0588` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Kraken V4 | 耳机 | 2.4GHz 无线连接 | `1532:056C` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Kraken V4 Pro | 耳机 | USB 有线连接 | `1532:0567` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Kraken V4 Pro | 耳机 | 2.4GHz 无线连接 | `1532:0568` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Lancehead Wireless | 鼠标 | 2.4GHz 无线连接 | `1532:006F` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Lancehead Wireless | 鼠标 | USB 有线连接 | `1532:0070` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Mamba Wireless | 鼠标 | 2.4GHz 无线连接 | `1532:0072` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Mamba Wireless | 鼠标 | USB 有线连接 | `1532:0073` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Naga Pro | 鼠标 | USB 有线连接 | `1532:008F` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Naga Pro | 鼠标 | 2.4GHz 无线连接 | `1532:0090` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Naga V2 HyperSpeed | 鼠标 | 2.4GHz 无线连接 | `1532:00B4` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Naga V2 Pro | 鼠标 | USB 有线连接 | `1532:00A7` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Naga V2 Pro | 鼠标 | 2.4GHz 无线连接 | `1532:00A8` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Nari | 耳机 | 2.4GHz 无线连接 | `1532:051C` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Orochi V2 | 鼠标 | 2.4GHz 无线连接 | `1532:0094`、`1532:0095` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Pro Click | 鼠标 | 2.4GHz 无线连接 | `1532:0077` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Pro Click | 鼠标 | USB 有线连接 | `1532:0080` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Pro Click V2 | 鼠标 | USB 有线连接 | `1532:00D0` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Pro Click V2 | 鼠标 | 2.4GHz 无线连接 | `1532:00D1` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Pro Click V2 Vertical Edition | 鼠标 | USB 有线连接 | `1532:00C7` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Pro Click V2 Vertical Edition | 鼠标 | 2.4GHz 无线连接 | `1532:00C8` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Pro Type Ergo | 键盘 | 2.4GHz 无线连接 | `1532:02C2` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Pro Type Ergo | 键盘 | USB 有线连接 | `1532:02C4` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Pro Type Ultra | 键盘 | USB 有线连接 | `1532:0277` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Pro Type Ultra | 键盘 | 2.4GHz 无线连接 | `1532:027B` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper Mini SE | 鼠标 | USB 有线连接 | `1532:009E` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper Mini SE | 鼠标 | 2.4GHz 无线连接 | `1532:009F` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper Ultimate | 鼠标 | USB 有线连接 | `1532:007A` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper Ultimate | 鼠标 | 2.4GHz 无线连接 | `1532:007B` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper V2 Pro | 鼠标 | USB 有线连接 | `1532:00A5` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper V2 Pro | 鼠标 | 2.4GHz 无线连接 | `1532:00A6` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper V3 HyperSpeed | 鼠标 | 2.4GHz 无线连接 | `1532:00B8` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper V3 Pro | 鼠标 | USB 有线连接 | `1532:00C0` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper V3 Pro | 鼠标 | 2.4GHz 无线连接 | `1532:00C1` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper V3 Pro SE | 鼠标 | USB 有线连接 | `1532:00DE` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper V3 Pro SE | 鼠标 | 2.4GHz 无线连接 | `1532:00DF` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper V4 Pro | 鼠标 | USB 有线连接 | `1532:00E5` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Razer | Razer Viper V4 Pro | 鼠标 | 2.4GHz 无线连接 | `1532:00E6` | `razer_hid.py` | 协议已实现，待真机验证 | — |
| Redragon | Redragon Horus Pro | 键盘 | 2.4GHz 无线连接 | `03000000006A` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| Redragon | Redragon Horus Pro V2 | 键盘 | 2.4GHz 无线连接 | `0300000003DA` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 由支持型号查询的 CompX BY 接收器回包识别 |
| ROCCAT | ROCCAT Kone Pro Air | 鼠标 | 2.4GHz 无线连接 | `1E7D:2C8E` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| ROCCAT | ROCCAT Syn Max Air | 耳机 | 2.4GHz 无线连接 | `1E7D:3A3F` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Rongyuan | Rongyuan 2.4G 无线键盘 | 键盘 | 2.4GHz 无线连接 | `0DB0:197E`、`0DB0:8E9A`、`145F:0376`、`145F:038D`、`14A5:C045`、`25AA:2008`、`25AA:4008`、`25AA:4018`、`3151:4011`、`3151:4014`、`3151:4017`、`3151:4021`、`3151:4027`、`3151:402D`、`3151:4038`、`3151:5006`、`3151:5007`、`3151:5008`、`3151:5020`、`3151:5026`、`3151:502B`、`3151:5031`、`3151:5037`、`3151:5038`、`3151:503D`、`3151:503F`、`3151:5040`、`3151:5042`、`3151:5045`、`3151:504B`、`3151:504E`、`3151:5050`、`3151:5052`、`3151:5055`、`3151:505A`、`342D:E3E0`、`342D:E3E1`、`342D:E3E2`、`342D:E3E6`、`342D:E3E7`、`342D:E3E8`、`342D:E3F5`、`342D:E3F6`、`342D:E3F7`、`342D:E3FB`、`342D:E3FC`、`342D:E3FD`、`347A:A302`、`347A:A305`、`374A:A205`、`374A:A217`、`374A:A220`、`374A:A223`、`374A:A226`、`374A:A229`、`374A:A234`、`374A:A237`、`374A:A251`、`374A:A263`、`374A:A268`、`374A:A311`、`374A:A314`、`374A:A319`、`374A:A322`、`374A:A329`、`374A:A355`、`379A:1804`、`379A:1807`、`38A9:0002`、`38EE:0000`、`38EE:0002`、`38EE:0004`、`38EE:0039`、`391D:1A04`、`391D:1A08`、`391D:1A0E`、`391D:1A13`、`391D:1A25`、`391D:1A2B`、`391D:1A34`、`391D:2017`、`391D:2A05`、`39AB:7000`、`39AB:7003`、`39AB:7006`、`39AB:7007`、`39AB:7008`、`39AB:7009` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 型号取自产品串，须匹配协议集合与有效报告 |
| Royal Kludge | Royal Kludge MG6 Pro | 鼠标 | USB 有线连接 | `2E3C:00A5`、`2E3C:00E5` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Royal Kludge | Royal Kludge MG6 Pro | 鼠标 | 2.4GHz 无线连接 | `2E3C:00A6`、`2E3C:00E6` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Royal Kludge | Royal Kludge R98Pro V2 | 键盘 | 2.4GHz 无线连接 | `258A:01BB`、`258A:0233` | `battery_queries.py` | 协议已实现，待真机验证 | 共用接收器，须读到 R98Pro V2 身份回包 |
| Scyrox | Scyrox V8 | 鼠标 | USB 有线连接 | `3554:F5F6` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| Scyrox | Scyrox V8 | 鼠标 | 2.4GHz 无线连接 | `3554:F5F7` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| Scyrox | Scyrox V8S | 鼠标 | USB 有线连接 | `3554:F515` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Scyrox | Scyrox V8S | 鼠标 | 2.4GHz 无线连接 | `3554:F517` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Semico | Semico 2.4G 无线键盘 | 键盘 | 2.4GHz 无线连接 | `1A2C:8FFF` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| Skullcandy | Skullcandy Crusher PLYR 720 | 耳机 | 2.4GHz 无线连接 | `34F0:5310` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Skullcandy | Skullcandy PLYR | 耳机 | 2.4GHz 无线连接 | `34F0:3210` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| SONiX | SONiX 2.4G 无线键盘 | 键盘 | 2.4GHz 无线连接 | `05AC:024F`、`0C45:FEFE` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 型号取自产品串，须匹配协议集合与有效报告，仅接口 3 |
| SONiX | SONiX 2.4G 无线键盘 | 键盘 | 2.4GHz 无线连接 | `0C45:FDFD`、`0C45:FEFC` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 型号取自产品串，须匹配协议集合与有效报告 |
| Sony | Sony DualSense | 游戏手柄 | USB 有线连接 / 蓝牙连接 | `054C:0CE6` | `controller_hid.py` | 协议已实现，待真机验证 | 须接收完整电量报告 |
| Sony | Sony DualSense Edge | 游戏手柄 | USB 有线连接 / 蓝牙连接 | `054C:0DF2` | `controller_hid.py` | 协议已实现，待真机验证 | 须接收完整电量报告 |
| Sony | Sony DualShock 4 (USB 接收器) | 游戏手柄 | 2.4GHz 无线连接 | `054C:0BA0` | `controller_hid.py` | 协议已实现，待真机验证 | 须接收完整电量报告 |
| Sony | Sony DualShock 4 v1 | 游戏手柄 | USB 有线连接 / 蓝牙连接 | `054C:05C4` | `controller_hid.py` | 协议已实现，待真机验证 | 须接收完整电量报告 |
| Sony | Sony DualShock 4 v2 | 游戏手柄 | USB 有线连接 / 蓝牙连接 | `054C:09CC` | `controller_hid.py` | 协议已实现，待真机验证 | 须接收完整电量报告 |
| Sony | Sony INZONE Buds | 耳塞 | 2.4GHz 无线连接 | `054C:0EC2` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| Sony | Sony INZONE H5 | 耳机 | 2.4GHz 无线连接 | `054C:0EBF` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| Sony | Sony INZONE H9 II | 耳机 | 2.4GHz 无线连接 | `054C:0FA8` | `extra_brands.py` | 协议已实现，待真机验证 | — |
| Sony | Sony PULSE 3D | 耳机 | 对应 HID 接口 | `054C:0D5E` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| Sony | Sony PULSE Explore | 耳塞 | 2.4GHz 无线连接 | `054C:0ECC` | `passive_hid.py` | 协议已实现，待真机验证 | 须接收有效电量报告 |
| Sony | Sony PULSE Explore | 耳塞 | USB 有线连接 | `054C:0ED0` | `passive_hid.py` | 协议已实现，待真机验证 | 须接收有效电量报告，限定产品串 `PULSE Explore` |
| SteelSeries | SteelSeries Aerox 3 Wireless | 鼠标 | 2.4GHz 无线连接 | `1038:1838`、`1038:1878` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Aerox 3 Wireless | 鼠标 | USB 有线连接 | `1038:183A`、`1038:187A` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Aerox 3 Wireless Gen 2 | 鼠标 | 2.4GHz 无线连接 | `1038:1890` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Aerox 3 Wireless Gen 2 | 鼠标 | USB 有线连接 | `1038:1892` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Aerox 5 Wireless | 鼠标 | 2.4GHz 无线连接 | `1038:1852` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Aerox 5 Wireless | 鼠标 | USB 有线连接 | `1038:1854` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Aerox 9 Wireless | 鼠标 | 2.4GHz 无线连接 | `1038:1858` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Aerox 9 Wireless | 鼠标 | USB 有线连接 | `1038:185A` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis 1 Wireless | 耳机 | 对应 HID 接口 | `1038:12B3`、`1038:12B6`、`1038:12D5`、`1038:12D7` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis 7 | 耳机 | 对应 HID 接口 | `1038:1260`、`1038:1280` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis 7 (2019) | 耳机 | 对应 HID 接口 | `1038:12AD` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis 7+ | 耳机 | 对应 HID 接口 | `1038:220E`、`1038:2212`、`1038:2216`、`1038:2236` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis 9 | 耳机 | 对应 HID 接口 | `1038:12C2`、`1038:12C4` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis GameBuds | 耳塞 | 对应 HID 接口 | `1038:230A` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis GameBuds X | 耳塞 | 对应 HID 接口 | `1038:2317` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis Nova 5 | 耳机 | 对应 HID 接口 | `1038:2232`、`1038:2253` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis Nova 5 / Nova 3P | 耳机 | 对应 HID 接口 | `1038:2269`、`1038:226D` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis Nova 7 | 耳机 | 对应 HID 接口 | `1038:2202`、`1038:2206`、`1038:220A`、`1038:223A`、`1038:2258`、`1038:227A`、`1038:227E`、`1038:2298`、`1038:229E`、`1038:22A1`、`1038:22A4`、`1038:22A5`、`1038:22A7`、`1038:22A9`、`1038:22AB`、`1038:22AD` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis Nova Elite | 耳机 | 对应 HID 接口 | `1038:2244`、`1038:2246`、`1038:2249`、`1038:2270` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis Nova Pro Omni | 耳机 | 对应 HID 接口 | `1038:2290` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis Nova Pro Wireless | 耳机 | 对应 HID 接口 | `1038:12E0`、`1038:12E5`、`1038:225D` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis Pro | 耳机 | 对应 HID 接口 | `1038:1252` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Arctis Pro Wireless | 耳机 | 对应 HID 接口 | `1038:1290` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Prime Mini Wireless | 鼠标 | 2.4GHz 无线连接 | `1038:1848` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Prime Mini Wireless | 鼠标 | USB 有线连接 | `1038:184A` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Prime Wireless | 鼠标 | 2.4GHz 无线连接 | `1038:1840` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Prime Wireless | 鼠标 | USB 有线连接 | `1038:1842` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Rival 3 Wireless | 鼠标 | 2.4GHz 无线连接 | `1038:1830` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Rival 3 Wireless Gen 2 | 鼠标 | 2.4GHz 无线连接 | `1038:1872` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Rival 650 Wireless | 鼠标 | 2.4GHz 无线连接 | `1038:1726` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| SteelSeries | SteelSeries Rival 650 Wireless | 鼠标 | USB 有线连接 | `1038:172B` | `steelseries_hid.py` | 协议已实现，待真机验证 | — |
| URX | URX Core75 | 键盘 | 2.4GHz 无线连接 | `36B0:3002` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| Vancer | Vancer Akitsu | 鼠标 | USB 有线连接 | `373E:0009` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Vancer | Vancer Akitsu | 鼠标 | 2.4GHz 无线连接 | `373E:000A` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Vancer | Vancer Akitsu 3950 | 鼠标 | USB 有线连接 | `373E:0038` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Vancer | Vancer Akitsu 3950 | 鼠标 | 2.4GHz 无线连接 | `373E:0039` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Vancer | Vancer Akitsu Medium 3950 | 鼠标 | USB 有线连接 | `373E:0066` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Vancer | Vancer Akitsu Medium 3950 | 鼠标 | 2.4GHz 无线连接 | `373E:0067` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| Veekos | Veekos Shine 60 | 键盘 | 2.4GHz 无线连接 | `3151:5026` | `passive_hid.py` | 协议已实现，待真机验证 | 须接收有效电量报告，限定产品串 `Veekos 2.4G Wireless Keyboard` |
| VGN | VGN Dragonfly 3 Master | 鼠标 | 2.4GHz 无线连接 | `3554:FB58`、`391D:1A05` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly 3 Mini SE+ | 鼠标 | 2.4GHz 无线连接 | `391D:1039` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly 4K | 鼠标 | 2.4GHz 无线连接 | `3554:F505` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly F1 V2 Extreme | 鼠标 | USB 有线连接 | `391D:101B` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly F1 V2 Extreme | 鼠标 | 2.4GHz 无线连接 | `391D:1A18` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly F1 V2 SE+ | 鼠标 | 2.4GHz 无线连接 | `391D:1A32` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly F2 | 鼠标 | USB 有线连接 | `3554:FB57` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly F2 Master+ | 鼠标 | 2.4GHz 无线连接 | `3554:FB56` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly F2 MasterGT | 鼠标 | 2.4GHz 无线连接 | `391D:102D` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly F2 Pro Max | 鼠标 | USB 有线连接 | `3554:FB3D` | `vgn_provider.py` | 已通过实体设备验证 | — |
| VGN | VGN Dragonfly F2 Pro Max | 鼠标 | 2.4GHz 无线连接 | `3554:FB3E` | `vgn_provider.py` | 已通过实体设备验证 | — |
| VGN | VGN Dragonfly F2 Turbo | 鼠标 | 2.4GHz 无线连接 | `391D:1A30` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly F2 Turbo+ | 鼠标 | 2.4GHz 无线连接 | `391D:1A31` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly F2 Ultra+ | 鼠标 | 2.4GHz 无线连接 | `3554:FB49` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Dragonfly Y2 V2 MasterGT | 鼠标 | 2.4GHz 无线连接 | `391D:1A2F` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN F1 MOBA | 鼠标 | USB 有线连接 | `3554:F506` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VGN | VGN F1 Pro | 鼠标 | USB 有线连接 | `3554:F502` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VGN | VGN F1 Pro | 鼠标 | 2.4GHz 无线连接 | `3554:F503` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Falcon 3 Extreme | 鼠标 | USB 有线连接 | `391D:102E` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Falcon 3 Extreme | 鼠标 | 2.4GHz 无线连接 | `391D:1A2A` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Falcon 3 Extreme+ | 鼠标 | USB 有线连接 | `391D:1037` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Falcon 3 Extreme+ | 鼠标 | 2.4GHz 无线连接 | `391D:1A29` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN N75 Pro | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn n75 pro 2.4g dongle` |
| VGN | VGN N75 Pro | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn n75 pro` |
| VGN | VGN N75 Pro | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn n75 pro 2.4g dongle` |
| VGN | VGN N75 Pro | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn n75 pro` |
| VGN | VGN N75 V2 | 键盘 | 2.4GHz 无线连接 | `391D:2A01` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| VGN | VGN OMNISOUND | 耳机 | 对应 HID 接口 | `372E:10BB` | `wireless_headsets.py` | 协议已实现，待真机验证 | — |
| VGN | VGN S99 | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn s99 2.4g dongle` |
| VGN | VGN S99 | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn s99` |
| VGN | VGN S99 | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn s99 2.4g dongle` |
| VGN | VGN S99 | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn s99` |
| VGN | VGN UFO Pro | 鼠标 | 2.4GHz 无线连接 | `3554:FB4A` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN UFO Ultra | 鼠标 | 2.4GHz 无线连接 | `3554:FB4B` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN V108 | 键盘 | 2.4GHz 无线连接 | `391D:2A02` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| VGN | VGN V87 V2 | 键盘 | 2.4GHz 无线连接 | `258A:027B` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| VGN | VGN V98 Pro | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn v98 pro 2.4g dongle` |
| VGN | VGN V98 Pro | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn v98pro` |
| VGN | VGN V98 Pro | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn v98 pro 2.4g dongle` |
| VGN | VGN V98 Pro | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn v98pro` |
| VGN | VGN V98 Pro V2 | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn v98pro v2 2.4g dongle` |
| VGN | VGN V98 Pro V2 | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn v98pro v2` |
| VGN | VGN V98 Pro V2 | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn v98pro v2 2.4g dongle` |
| VGN | VGN V98 Pro V2 | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn v98pro v2` |
| VGN | VGN V98 Pro V3 | 键盘 | 2.4GHz 无线连接 | `258A:024F`、`258A:027F` | `wireless_keyboards.py` | 协议已实现，待真机验证 | — |
| VGN | VGN V98 Pro V4 | 键盘 | USB 有线连接 | `391D:200B`、`391D:200C` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN V98 Pro V4 | 键盘 | 2.4GHz 无线连接 | `391D:2A03` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN V98 Pro V4 TIMI | 键盘 | USB 有线连接 | `391D:201C` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN VXE75 | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn vxe75 2.4g dongle` |
| VGN | VGN VXE75 | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn vxe75` |
| VGN | VGN VXE75 | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn vxe75 2.4g dongle` |
| VGN | VGN VXE75 | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn vxe75` |
| VGN | VGN VXE75 V2 | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn vxe75 v2 2.4g dongle` |
| VGN | VGN VXE75 V2 | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn vxe75 v2` |
| VGN | VGN VXE75 V2 | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn vxe75 v2 2.4g dongle` |
| VGN | VGN VXE75 V2 | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vgn vxe75 v2` |
| VGN | VGN Y2 Master | 鼠标 | 2.4GHz 无线连接 | `3554:FB52` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VGN | VGN Y2 Pro Max | 鼠标 | 2.4GHz 无线连接 | `3554:FB54` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VXE | VXE MAD R | 鼠标 | USB 有线连接 | `373B:103F` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VXE | VXE MAD R | 鼠标 | 2.4GHz 无线连接 | `373B:104D` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VXE | VXE MAD R Major+ | 鼠标 | 2.4GHz 无线连接 | `373B:1040` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VXE | VXE MAD R Major+ | 鼠标 | USB 有线连接 | `373B:104C` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VXE | VXE R1 PRO / PRO MAX | 鼠标 | USB 有线连接 | `373B:1272` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| VXE | VXE R1 Pro Max | 鼠标 | 2.4GHz 无线连接 | `3554:F58A` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VXE | VXE R1 Pro Max | 鼠标 | USB 有线连接 | `3554:F58C` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VXE | VXE R1 SE+ | 鼠标 | 2.4GHz 无线连接 | `3554:F58E` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VXE | VXE R1 SE+ | 鼠标 | USB 有线连接 | `3554:F58F` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VXE | VXE R1 SE+ (1K) | 鼠标 | 2.4GHz 无线连接 | `373B:1085` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| VXE | VXE V87 | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vxe v87 2.4g dongle` |
| VXE | VXE V87 | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vxe v87 rgb` |
| VXE | VXE V87 | 键盘 | USB 有线连接 | `320F:5055` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vxe v87` |
| VXE | VXE V87 | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vxe v87 2.4g dongle` |
| VXE | VXE V87 | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vxe v87 rgb` |
| VXE | VXE V87 | 键盘 | 2.4GHz 无线连接 | `320F:5088` | `wireless_keyboards.py` | 协议已实现，待真机验证 | 限定产品串 `vxe v87` |
| Waizowl | Waizowl OGM 8K | 鼠标 | 2.4GHz 无线连接 | `1915:0728` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WEIKAV | WEIKAV NUT75 | 键盘 | 2.4GHz 无线连接 | `0C45:FEF9` | `battery_queries.py` | 协议已实现，待真机验证 | 限定产品串 `NUT75 2.4G` |
| WLMOUSE | WLMOUSE 1K 接收器 | 鼠标 | 2.4GHz 无线连接 | `36A7:A882` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast G | 鼠标 | 2.4GHz 无线连接 | `36A7:A860` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast G | 鼠标 | USB 有线连接 | `36A7:A861` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast Miao | 鼠标 | 2.4GHz 无线连接 | `36A7:A866` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast Miao | 鼠标 | USB 有线连接 | `36A7:A867` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X | 鼠标 | 2.4GHz 无线连接 | `36A7:A883` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X | 鼠标 | USB 有线连接 | `36A7:A884` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X Max | 鼠标 | 2.4GHz 无线连接 | `36A7:A880` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X Max | 鼠标 | USB 有线连接 | `36A7:A881` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X Mini | 鼠标 | 2.4GHz 无线连接 | `36A7:A885` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X Mini | 鼠标 | USB 有线连接 | `36A7:A886` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X Mini Pro | 鼠标 | 2.4GHz 无线连接 | `36A7:A868` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X Mini Pro | 鼠标 | USB 有线连接 | `36A7:A869` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X Pro | 鼠标 | 2.4GHz 无线连接 | `36A7:A870` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X Pro | 鼠标 | USB 有线连接 | `36A7:A871` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X V2 | 鼠标 | 2.4GHz 无线连接 | `36A7:A856` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Beast X V2 | 鼠标 | USB 有线连接 | `36A7:A857` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Huan / Huan M | 鼠标 | USB 有线连接 | `36A7:A859`、`36A7:A864` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Huan / Huan M | 鼠标 | 2.4GHz 无线连接 | `36A7:A863` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Strider | 鼠标 | 2.4GHz 无线连接 | `36A7:A872` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Strider | 鼠标 | USB 有线连接 | `36A7:A873` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Sword X | 鼠标 | 2.4GHz 无线连接 | `36A7:A878` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Sword X | 鼠标 | USB 有线连接 | `36A7:A879` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Ying | 鼠标 | 2.4GHz 无线连接 | `36A7:A874` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WLMOUSE | WLMOUSE Ying | 鼠标 | USB 有线连接 | `36A7:A875` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| WOB | WOB Rainy75 V2 | 键盘 | 2.4GHz 无线连接 | `36B0:3071` | `passive_hid.py` | 协议已实现，待真机验证 | 须接收有效电量报告 |
| XIBERIA | XIBERIA K03S Wireless 7.1 | 耳机 | 2.4GHz 无线连接 | `36F9:C001` | `battery_queries.py` | 协议已实现，待真机验证 | 限定产品串 `XIBERIA K03S Wireless 7.1` |
| Zaopin | Zaopin Z2 Mini | 鼠标 | 2.4GHz 无线连接 | `3554:F524` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| Zaopin | Zaopin Z2 Mini | 鼠标 | USB 有线连接 | `3554:F526` | `vgn_provider.py` | 协议已实现，待真机验证 | — |
| 京东京造 | 京东京造 JZM5 | 鼠标 | 2.4GHz 无线连接 | `362D:D107` | `battery_queries.py` | 协议已实现，待真机验证 | — |
| 通用协议 | JBL Flip/Charge/Go/Clip/Pulse/Xtreme、Bose SoundLink、Marshall、Sony SRS 等蓝牙音箱 | 蓝牙音箱 | 蓝牙（Windows 须提供电量） | `Windows BatteryLevel` | `bluetooth_provider.py` | 协议已实现，待真机验证 | 仅在 Windows 提供有效电量属性时可读 |
| 通用协议 | Keychron、NuPhy、Akko、Royal Kludge 等蓝牙键盘 | 键盘 | 蓝牙（Windows 须提供电量） | `Windows BatteryLevel` | `bluetooth_provider.py` | 协议已实现，待真机验证 | 仅在 Windows 提供有效电量属性时可读 |
| 通用协议 | Sony WH/WF、iKF、Edifier 漫步者、Bose、Marshall 等蓝牙音频 | 耳机 | 蓝牙（Windows 须提供电量） | `Windows BatteryLevel` | `bluetooth_provider.py` | 协议已实现，待真机验证 | 仅在 Windows 提供有效电量属性时可读 |
| 通用协议 | Xbox / XInput 无线手柄 | 游戏手柄 | 无线（XInput 须提供电量） | `XInput` | `xinput_provider.py` | 协议已实现，待真机验证 | 须由 XInput 暴露无线电池状态 |
| 通用协议 | 标准 HID 耳机 | 耳机 | USB / 2.4GHz（设备须提供电量） | `HID 0006:0020` | `standard_hid.py` | 协议已实现，待真机验证 | 须有 Battery Strength 特征报告 |
| 通用协议 | 标准 HID 键盘 | 键盘 | USB / 2.4GHz（设备须提供电量） | `HID 0006:0020` | `standard_hid.py` | 协议已实现，待真机验证 | 须有 Battery Strength 特征报告 |
| 通用协议 | 标准 HID 鼠标 | 鼠标 | USB / 2.4GHz（设备须提供电量） | `HID 0006:0020` | `standard_hid.py` | 协议已实现，待真机验证 | 须有 Battery Strength 特征报告 |
| 通用协议 | 标准蓝牙游戏手柄 | 游戏手柄 | 蓝牙（Windows 须提供电量） | `Windows BatteryLevel` | `bluetooth_provider.py` | 协议已实现，待真机验证 | 须由 Windows 上报电量属性 |
| 通用协议 | 标准蓝牙耳机 | 耳机 | 蓝牙（Windows 须提供电量） | `Windows BatteryLevel` | `bluetooth_provider.py` | 协议已实现，待真机验证 | 须由 Windows 上报电量属性 |
| 通用协议 | 标准蓝牙键盘 | 键盘 | 蓝牙（Windows 须提供电量） | `Windows BatteryLevel` | `bluetooth_provider.py` | 协议已实现，待真机验证 | 须由 Windows 上报电量属性 |
| 通用协议 | 标准蓝牙音箱 | 蓝牙音箱 | 蓝牙（Windows 须提供电量） | `Windows BatteryLevel` | `bluetooth_provider.py` | 协议已实现，待真机验证 | 须由 Windows 上报电量属性 |
| 通用协议 | 标准蓝牙鼠标 | 鼠标 | 蓝牙（Windows 须提供电量） | `Windows BatteryLevel` | `bluetooth_provider.py` | 协议已实现，待真机验证 | 须由 Windows 上报电量属性 |
<!-- END DEVICE INVENTORY -->

### 历史巡检记录与来源

下列编号沿用原巡检记录，便于追溯。当前支持范围以上面的匹配索引为准。

### 4. Razer 鼠标巡检来源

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

### 6. Audeze 耳机巡检来源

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
| **标准蓝牙外设（MAC 跨节点聚合）** | Sony WH/WF、iKF、漫步者、Keychron 等都适用相同条件 | 耳机 / 键盘 / 鼠标 | 蓝牙连接（HFP / BLE GATT `0x180F`） | Windows SetupAPI `DEVPKEY_Device_BatteryLevel` 按 MAC 聚合（`bluetooth_provider.py`） | 协议已实现 | 缺少实体设备验证 | 设备须由 Windows 上报电量。仅识别到连接时显示未知。 |
| **标准 USB HID 通用电池兜底** | 任意在 HID 描述符中公开标准 `Battery Strength (0x06:0x20)` 特征报告的无线外设 | 鼠 / 键 / 耳机 | 2.4GHz / USB 有线 | 零写操作只读 `HidD_GetFeature`（`standard_hid.py`），自动跳过专用适配器已认领 `(vid, pid)` 与蓝牙 HID | 协议已实现 | 缺少实体设备验证 | 仅对遵循标准 USB HID 电池规范的固件有效，内置 120s 节流 |

---

### 8. 第二轮新增的无线手柄与外设

下表设备均为「协议已实现，待真机验证」。Sony 手柄与雷柏适配仅接收输入报告。共享 SONiX 集合已按公开资料复核接口。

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
| EWEADN X87／狼蛛 AULA F87 Pro V2D | `0C45:FEFE`，2.4G 共享接收器 | `wireless_keyboards.py`。只轮询接口 3 的 `FF60:0061` 和 33 字节报告，需收到有效回包。名称取自接收器产品串。 | [BrimDeck · SonixQuery.cs][r2-aula] |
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
| Incott G23 V2 Pro `093A:622C`、WOB Rainy75 V2 `36B0:3075`、Rapoo VT3S `24AE:4611`、Veekos Shine 60 有线 | 这些型号需在有线集合实抓电量。见 [OpenMouse · incott-testing.md][r3-incott]、[MyFinder · upstream-protocols.md][r3-my]。 |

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

### 12. 无线键盘与办公／电竞外设专项

下列条目均为「协议已实现，待真机验证」。耳机与接收器沿用现有证据范围。本轮新增 6 个键盘型号和 14 个鼠标型号，涉及 20 个不同 VID:PID；其中 2 个是原有共享 VID:PID。

| 设备 | VID:PID 与连接 | 只读依据与范围 |
| :--- | :--- | :--- |
| AULA F87 Pro V2 C | `38A6:2712` USB、`0C45:FEFC` 2.4G | 两端均在接口 2。USB 使用 `FF68:0061`、65 字节，接收器使用 `FF80:0001`、33 字节。产品串、报告 ID、回复中固件身份和电量范围均需匹配，充电未知。[MyFinder · aula_f87v2c.py][kbd-f87] |
| AULA F99 MAX | `05AC:024F` 2.4G，共享 PID | 仅 `F99 MAX Dongle`、接口 3、`FF60:0061`、33 字节未编号报告。两页设备信息读回均验证后才接受电量和充电位。[MyFinder · aula_f99max.py][kbd-f99] |
| Lofree Flow Lite84 | `05AC:024F` 2.4G，共享 PID | 限接口 1、`FF02:0002`、指定产品串和 17 字节 Report 08。链路在线后读取电量和充电位。[MyFinder · lofree_flow.json][kbd-lofree] |
| WEIKAV NUT75 | `0C45:FEF9` 2.4G | 限定 `NUT75 2.4G`、`FF60:0061`、65 字节未编号报告。仅查询设备信息页，充电未知。[MyFinder · weikav_nut75.py][kbd-nut] |
| VGN V98 Pro V4 | `391D:2A03` 2.4G | `FF60:0061`，输出须有唯一非零报告 ID，描述符须声明相同 64 字节输入。只发直接 `87` 电量状态查询，读取电量和充电位。[MyFinder · vgn_v4_keyboard.py][kbd-v98] |
| Logitech G915 | `046D:C33E` USB | 公开直连报告证实 HID++ `1001` 及充电。复用现有只读特性发现与电压读取，补齐精确名称和键盘类型。[Solaar · G915 C33E 诊断][kbd-g915] |
| MCHOSE G3 V2、G3 A | `3837:4245` 2.4G，共享 PID | 只接受两款精确产品串，`FF01:0010` 与未编号 65 字节双向报告。先读链路再读电量和充电，依 M HUB 显示档位。 [MyFinder · mchose_g3v2.py][kbd-g3] |
| VGN Dragonfly F2 Ultra+、Y2 Master、Y2 Pro Max、UFO Pro、UFO Ultra | `3554:FB49/FB52/FB54/FB4A/FB4B` 2.4G | 接口 1，`FF02:0002`，17 字节 Report 08，校验和 `55`。只发电量查询，充电未知。[MyFinder · pulsar.py][kbd-y2]、[设备与协议记录][kbd-my] |
| VGN Dragonfly 3 Master、Dragonfly Y2 V2 MasterGT、Dragonfly F2 MasterGT、Dragonfly F2 Turbo、Dragonfly F2 Turbo+、Dragonfly F1 V2 SE+、Dragonfly 3 Mini SE+ | Dragonfly 3 Master 为 `3554:FB58`／`391D:1A05`，其余依次为 `391D:1A2F/102D/1A30/1A31/1A32/1039`，均为 2.4G | 同一套 vgn-y2 只读电量路径。[MyFinder · pulsar.py][kbd-y2]、[设备与协议记录][kbd-my] |

#### 待真机抓包与补证

| 范围 | 缺少的证据 |
| :--- | :--- |
| Corsair K63 Wireless、旧 Dark Core 与尚未登记的 Bragi 接收器 | ckb-next 可区分 K63 的直连与接收器 PID。需证明 Windows 默认模式下对应 HID 集合、读帧及响应；已登记 K57、K65 Plus、K70 Pro Mini、K100 Air、M75、Darkstar、Nightsabre、Scimitar 和多款 Virtuoso 条目保留。[ckb-next · usb.h][kbd-ckb]、[BatteryTray · corsair.rs][deep-corsair-tray] |
| SteelSeries Apex Pro Mini／TKL、HyperX 无线键盘 | 核查当前公开 HID 驱动和工具的匹配表。仍需键盘专用集合及默认模式查询证据。[Linux · hid-steelseries.c][r3-linux-steel]、[BatteryTray · steelseries.rs][kbd-steel] |
| Apple Magic Keyboard／Mouse／Trackpad 的 USB-C 与 Lightning 变体 | Linux Keyboard 使用描述符修正和 GET_REPORT。需取得原生 Windows 集合与电量报告证明；旧的蓝牙与标准 HID 路径见当前索引。[Linux · hid-apple.c][r3-linux-apple]、[hid-ids.h][r2-linux-ids] |
| Logitech G915 X、G715、MX Keys／MX Mechanical、Lightspeed／Bolt 新款 | Solaar 的配对 WPID 或蓝牙 ID 与 USB PID 要区分。需要 USB 直连或接收器槽位带电量回包的完整诊断。现有通用 HID++ 依实际特性读取。[Solaar · descriptors.py][kbd-solaar] |
| VGN V98 Pro V4 的其余 PID、洛斐 Hyzen／其他 Flow 变体、MCHOSE GLW 键盘、Keychron、NuPhy、DAREU、FL·ESPORTS、KZZI、JamesDonkey、其他 Royuan／Semico 型号 | 需区分共享接收器、原生集合及型号回包。V98 V4 某些批次使用 Wireless8K 分帧，单帧证据只适用本轮登记的 `2A03`。[MyFinder · 设备与协议记录][kbd-my]、[BrimDeck · SonixQuery.cs][r2-aula] |
| ASUS ROG Azoth／Falchion／Harpe／Keris／Gladius、Sony／Bose／JBL／漫步者／雷柏等剩余变体 | 复核已登记的查询或系统能力。未登记变体仍需确认具体硬件标识和集合、报文或系统电量属性，尤其是接收器 PID 与配对子设备标识的区分。[Linux · hid-asus.c][deep-linux-asus]、[MyFinder · 设备与协议记录][kbd-my] |

[kbd-f87]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/providers/aula_f87v2c.py
[kbd-f99]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/providers/aula_f99max.py
[kbd-lofree]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/families/builtin/lofree_flow.json
[kbd-nut]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/providers/weikav_nut75.py
[kbd-v98]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/providers/vgn_v4_keyboard.py
[kbd-g915]: https://github.com/pwr-Solaar/Solaar/blob/e7304c4c451cc9bb4f206a914844525e67856a28/docs/devices/G915%20WIRELESS%20RGB%20MECHANICAL%20GAMING%20KEYBOARD%20C33E.text
[kbd-g3]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/providers/mchose_g3v2.py
[kbd-y2]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/providers/pulsar.py
[kbd-my]: https://github.com/wushuai0802/myfinder-device-battery/blob/58f23c34b1d9ed6d51973794dcfcbcf55ca31371/engine/upstream-protocols.md
[kbd-ckb]: https://github.com/ckb-next/ckb-next/blob/e22eaf2fba7f93764b4c6d4413bb83eeca75d10a/src/daemon/usb.h
[kbd-steel]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/steelseries.rs
[kbd-solaar]: https://github.com/pwr-Solaar/Solaar/blob/e7304c4c451cc9bb4f206a914844525e67856a28/lib/logitech_receiver/descriptors.py
[deep-corsair-tray]: https://github.com/qu1ncky/BatteryTray/blob/ebf0b2092272e7ddca014a7ed501c0f5958e9672/src/providers/devices/corsair.rs

### 13. v3.1.0 基线后的市售外设增补

本节全部型号均为**协议已实现，待真机验证**。在 v3.1.0（`b9c667b`）基础上新增 19 项设置页条目和 24 个独立 VID:PID。另为现有 VGN V98 Pro V4 增加 USB 连接，AJAZZ AK820 MAX 复用已登记的共享 VID:PID。盖世小鸡两款手柄原已有共用接收器条目，本节新增具体型号与连接的独立登记。

| 品类与型号 | VID:PID 与连接 | 只读范围 | 固定公开出处 |
| :--- | :--- | :--- | :--- |
| 键盘 · ATK A87 Pro、A98 | `373B:111F`、`373B:114E`（2.4G） | `FF60:0061`，未编号 33B。充电时报状态，电量字段暂不可用 | [MyFinder · atk_hfd_keyboard.py][market-atk] |
| 键盘 · NuPhy WH80 | `19F5:A011`（USB） | 接口 1，`0001:0000`，未编号 65B，验证回应校验和及充电位 | [Wireless-Device-Battery-Monitor · nuphy.cpp][market-nuphy] · [WH80 实机记录][market-nuphy-docs] |
| 键盘 · VGN V98 Pro V4、V98 Pro V4 TIMI | `391D:200B`、`391D:200C`（V4）；`391D:201C`（TIMI），均为 USB | `FF60:0061`，64B 编号报告，按描述符选择报告 ID，发送 Bytech 电量查询 | [MyFinder · vgn_v4_keyboard.py][market-vgn-kb] |
| 键盘 · GravaStar Mercury K98 Pro | `372E:10E5`、`372E:10FE`（USB） | `FF60:0061`，64B 编号报告，电量及电源状态高半字节 | [BrimDeck · GravaStar.cs][market-gravastar] · [AtkOfficial.cs][market-brim-atk] |
| 键盘 · AJAZZ AK820 MAX | `05AC:024F`（2.4G，共享） | 精确产品串 `AJAZZ AK820 MAX 2.4G`、接口 3、`FF60:0061`、未编号 33B，只读电量 | [Wireless-Device-Battery-Monitor · sonix.cpp][market-sonix] |
| 鼠标 · Akko V9 Dash Pro、Dash V9 Ultra | `38EE:000C`、`38EE:000F`（2.4G） | `FF1C:0092`，64B 报告 `04`，电量、充电状态 | [Wireless-Device-Battery-Monitor · akko.cpp][market-akko] |
| 鼠标 · VGN Dragonfly F1 V2 Extreme | `391D:101B`（USB）、`391D:1A18`（2.4G） | `FFA0:0002`，33B 报告 `A0`，只读电量 | [MyFinder · vgn_ldms.json][market-ldms] · [battery-hub · table.js][market-hub] |
| 鼠标 · VGN Falcon 3 Extreme | `391D:102E`（USB）、`391D:1A2A`（2.4G） | 同系列固定集合和电量帧 | [MyFinder · vgn_ldms.json][market-ldms] · [battery-hub · table.js][market-hub] |
| 鼠标 · VGN Falcon 3 Extreme+ | `391D:1037`（USB）、`391D:1A29`（2.4G） | 同系列固定集合和电量帧 | [MyFinder · vgn_ldms.json][market-ldms] · [battery-hub · table.js][market-hub] |
| 鼠标 · Keychron M6、M5 8K | `3434:D060`、`3434:D048`（USB） | `FFC1:0001`，64B Output `B3` / Input `B4`，电量、充电位 | [OpenMouse · src/keychron/index.ts][market-openmouse] · [BrimDeck · Keychron.cs][market-keychron] |
| 鼠标 · 京东京造 JZM5 | `362D:D107`（2.4G） | 按网页驱动的 `FFC1:0001` 匹配，64B Output `B3` / Input `B4`，电量、充电位 | [Jingzao-JZM5-Battery · README.md][market-jingzao-docs] · [JZM5BatteryTray.swift][market-jingzao] |
| 鼠标 · DAREU A950 Air | `260D:1175`（2.4G） | 接口 1、`FF02:0002`、17B 报告 `08`。确认在线才读取电量及充电态，两帧均验证校验和 | [MyFinder · dareu_jm_24g.json][market-dareu] |
| 耳机 · Logitech G325 LIGHTSPEED | `046D:0B21`（2.4G） | 接口 3、`FFA0:0001`、64B 报告 `50`。读取电量与充电，忽略 ACK | [HaloBattery · logitech_g325.py][market-halo] · [MyFinder · logitech_g325.json][market-g325] |
| 手柄 · BEITONG KP20 | `20BC:5128`（2.4G 接收器） | `00FF:0003`，64B 报告 `02`。读取经半字节编码的电量与充电态 | [Wireless-Device-Battery-Monitor · beitong.cpp][market-beitong] |
| 手柄 · GameSir Super Nova、Tarantula Pro | `3537:100E`（Super Nova USB）、`3537:1050`（Tarantula Pro 2.4G） | `FFA0`，32B Output `07` / 64B Input `06`。查询 SAPJoy 设备信息，充电标记不作为百分比 | [Wireless-Device-Battery-Monitor · gamesir_sapjoy.md][market-sapjoy] |

#### 待真机抓包

| 候选与连接 | 尚需核实的事实 | 固定公开出处 |
| :--- | :--- | :--- |
| NuPhy Kick75（2.4G） | `19F5:3247` 的厂商集合与 WH80 不同。需接收器的完整描述符和实际电量回包 | [MyFinder · batch2-protocols.md][market-kick75] |
| GANSS GS3104T-Pro（2.4G） | 需确认共用 VID:PID 下的精确产品串 | [vigil-watt · ganss.md][market-ganss] |
| ATK YOGO 75 / 75 Pro、PMO Wave75（2.4G / USB） | 公开流程包含电量查询前的启动命令。需验证默认模式下能否单独读取电量 | [BrimDeck · AtkOfficial.cs][market-brim-atk] · [MyFinder · pmo_keyboard.py][market-pmo] |
| GravaStar Mercury K98 Pro、VGN V98 Pro V4 的额外接收器（2.4G） | 公开实现含分帧及 ACK。需核对各无线变体的默认描述符和单帧查询能力 | [BrimDeck · GravaStar.cs][market-gravastar] · [MyFinder · vgn_v4_keyboard.py][market-vgn-kb] |
| Keychron Link-KM / Ultra-Link 8K（2.4G） | 接收器可服务多个型号。需确认默认查询的回包可区分当前连接的外设 | [BrimDeck · Keychron.cs][market-keychron] |
| Corsair K63 Wireless（2.4G） | 公开定义列出多个无线 PID。需确认 Windows 电量集合和各 PID 的回包 | [ckb-next · src/daemon/usb.h][market-ckb] |
| Turtle Beach Stealth 700 Gen 3（2.4G） | 公开实现先启用 CoAP 客户端。需验证默认状态下有无可用的独立查询或被动报告 | [Wireless-Device-Battery-Monitor · turtlebeach.cpp][market-turtle] |
| BEITONG KP40D（2.4G） | 两份实现对请求的线上编码有分歧，需实机抓包确认 | [Wireless-Device-Battery-Monitor · beitong.cpp][market-beitong] · [BrimDeck · Betop.cs][market-betop] |
| GameSir Cyclone 2（2.4G，XInput） | Linux 已有带电量的厂商报文。查询还会启动状态流，需验证 Windows 默认集合及是否有一次性读取路径 | [cyclone2-linux · internal/protocol/protocol.go][market-cyclone] |
| Nintendo Switch Pro / Joy-Con（USB / 蓝牙） | 需捕获 Windows 默认报告并确认是否包含电量。已知 Linux 电量读取路径会设置报告模式 | [Linux · hid-nintendo.c][market-nintendo] |

同轮复查了 HeadsetControl 的无线耳机定义、OpenRazer 的无线键盘定义、Solaar 的 Logitech HID++ 设备表、libratbag 的 HID++ 查询和 BatteryTray 的设备目录，优先筛选现有清单中缺失且能证明对应集合及只读报文的型号。 [HeadsetControl][market-headsetcontrol] · [OpenRazer][market-openrazer] · [Solaar][market-solaar] · [libratbag][market-ratbag] · [BatteryTray][market-batterytray]

[market-atk]: https://github.com/wushuai0802/myfinder-device-battery/blob/c49f4db99e732eecf3f38d0e92ab73572e904aea/engine/providers/atk_hfd_keyboard.py
[market-nuphy]: https://github.com/maoleng/Wireless-Device-Battery-Monitor/blob/22e3e8528f8415e656d4ef7830213a7c4ec0b594/src/drivers/nuphy.cpp
[market-nuphy-docs]: https://github.com/maoleng/Wireless-Device-Battery-Monitor/blob/22e3e8528f8415e656d4ef7830213a7c4ec0b594/docs/nuphy.md
[market-vgn-kb]: https://github.com/wushuai0802/myfinder-device-battery/blob/c49f4db99e732eecf3f38d0e92ab73572e904aea/engine/providers/vgn_v4_keyboard.py
[market-gravastar]: https://github.com/MoFeng2223/BrimDeck/blob/d3215210e2f337c93784e862bea9830754030819/src/BrimDeck.Core/Brands/GravaStar.cs
[market-brim-atk]: https://github.com/MoFeng2223/BrimDeck/blob/d3215210e2f337c93784e862bea9830754030819/src/BrimDeck.Core/Brands/AtkOfficial.cs
[market-sonix]: https://github.com/maoleng/Wireless-Device-Battery-Monitor/blob/22e3e8528f8415e656d4ef7830213a7c4ec0b594/src/drivers/sonix.cpp
[market-akko]: https://github.com/maoleng/Wireless-Device-Battery-Monitor/blob/22e3e8528f8415e656d4ef7830213a7c4ec0b594/src/drivers/akko.cpp
[market-ldms]: https://github.com/wushuai0802/myfinder-device-battery/blob/c49f4db99e732eecf3f38d0e92ab73572e904aea/engine/families/builtin/vgn_ldms.json
[market-hub]: https://github.com/battery-hub/battery-hub/blob/577c5991101add85d162b24fa1b899510589fc6e/src/main/hid/drivers/table.js
[market-openmouse]: https://github.com/OpenMouse-Project/mouse-protocol/blob/088b7dd644663602c53ca92027bb995fb3e65d79/src/keychron/index.ts
[market-keychron]: https://github.com/MoFeng2223/BrimDeck/blob/d3215210e2f337c93784e862bea9830754030819/src/BrimDeck.Core/Brands/Keychron.cs
[market-jingzao-docs]: https://github.com/LANMIN-X/Jingzao-JZM5-Battery/blob/790cc19742fdfa63b1106d5e6a834e97796b2c55/README.md
[market-jingzao]: https://github.com/LANMIN-X/Jingzao-JZM5-Battery/blob/790cc19742fdfa63b1106d5e6a834e97796b2c55/JZM5BatteryTray.swift
[market-dareu]: https://github.com/wushuai0802/myfinder-device-battery/blob/c49f4db99e732eecf3f38d0e92ab73572e904aea/engine/families/builtin/dareu_jm_24g.json
[market-halo]: https://github.com/HeyOkay/HaloBattery/blob/0a0fb7a2c324c8e8e3e044da44acb9f942bd4317/providers/logitech_g325.py
[market-g325]: https://github.com/wushuai0802/myfinder-device-battery/blob/c49f4db99e732eecf3f38d0e92ab73572e904aea/engine/families/builtin/logitech_g325.json
[market-beitong]: https://github.com/maoleng/Wireless-Device-Battery-Monitor/blob/22e3e8528f8415e656d4ef7830213a7c4ec0b594/src/drivers/beitong.cpp
[market-sapjoy]: https://github.com/maoleng/Wireless-Device-Battery-Monitor/blob/22e3e8528f8415e656d4ef7830213a7c4ec0b594/docs/gamesir_sapjoy.md
[market-kick75]: https://github.com/wushuai0802/myfinder-device-battery/blob/c49f4db99e732eecf3f38d0e92ab73572e904aea/engine/research/batch2-protocols.md
[market-ganss]: https://github.com/evren-oct/vigil-watt/blob/c97adc389b60b0e945a62cddacbaaace39887723/docs/hardware/brands/ganss.md
[market-pmo]: https://github.com/wushuai0802/myfinder-device-battery/blob/c49f4db99e732eecf3f38d0e92ab73572e904aea/engine/providers/pmo_keyboard.py
[market-ckb]: https://github.com/ckb-next/ckb-next/blob/e22eaf2fba7f93764b4c6d4413bb83eeca75d10a/src/daemon/usb.h
[market-turtle]: https://github.com/maoleng/Wireless-Device-Battery-Monitor/blob/22e3e8528f8415e656d4ef7830213a7c4ec0b594/src/drivers/turtlebeach.cpp
[market-betop]: https://github.com/MoFeng2223/BrimDeck/blob/d3215210e2f337c93784e862bea9830754030819/src/BrimDeck.Core/Brands/Betop.cs
[market-cyclone]: https://github.com/vdemonchy/cyclone2-linux/blob/3ea3249cb79cff8914e9cbc666a653529a567d5e/internal/protocol/protocol.go
[market-nintendo]: https://github.com/torvalds/linux/blob/693c2e04e3f1d4c59af236e1211b7b8cb165a790/drivers/hid/hid-nintendo.c
[market-headsetcontrol]: https://github.com/Sapd/HeadsetControl/tree/beab03c6f762da875bc312ff2e5d1e667d1ed56e/lib/devices
[market-openrazer]: https://github.com/openrazer/openrazer/blob/8523c5e37db8b94aa61d65a85731c880428ea6ce/driver/razerkbd_driver.c
[market-solaar]: https://github.com/pwr-Solaar/Solaar/blob/e7304c4c451cc9bb4f206a914844525e67856a28/lib/logitech_receiver/descriptors.py
[market-ratbag]: https://github.com/libratbag/libratbag/blob/1aec93b2f81036014063fb8a9ac194a1c71bdec8/src/driver-hidpp20.c
[market-batterytray]: https://github.com/qu1ncky/BatteryTray/tree/860ddd1e761551779ff215344a5b4158fb2b1096/src/providers/devices

### 14. v3.1.0 基线后的第二批市售外设

本节新增 10 个型号、18 个独立 VID:PID。所有新增设备均为**协议已实现，待真机验证**。USB 与 2.4G 分别以表中所列枚举标识及 HID 报告方向、长度和编号为准。

| 型号 | VID:PID 与连接 | 只读范围 | 固定公开出处 |
| :--- | :--- | :--- | :--- |
| 键盘 · Royal Kludge R98Pro V2 | `258A:01BB`、`258A:0233`（2.4G，共用接收器） | `FF02:0002` 的 20B 报告 `13`。每轮先读硬件身份并校验和，只有 R98Pro V2 的回包才允许查询电量。其他键盘的有效身份会清除旧记录 | [BrimDeck · RkKeyboard.cs][followup-rk] |
| 鼠标 · Royal Kludge MG6 Pro | `2E3C:00A5`、`2E3C:00E5`（USB）；`2E3C:00A6`、`2E3C:00E6`（2.4G） | 65B 未编号，USB 为 `FFF2:0001`，接收器为 `FF00:0001`。仅在读取成功位有效时取电量，USB 供电位单独不能证明充电 | [Wireless-Device-Battery-Monitor · royal_kludge.cpp][followup-rk-mg6] |
| 鼠标 · Ninjutso Sora V3 | `093A:E010`（USB）、`093A:EB02`（2.4G） | `FF01:0001`，16B Feature `06`，只查询电量 | [MyFinder · ninjutso_sora_v3.json][followup-sora] · [OpenMouse · src/ninjutso/index.ts][followup-ninjutso] |
| 鼠标 · CROCIRIS X7 | `36F9:AA20`（2.4G 8K） | `FF0A:0001`，65B 未编号。联网位有效才显示电量和充电位 | [MyFinder · crociris_x7.json][followup-crociris] |
| 鼠标 · Darmoshark N5 | `1915:073C`（USB） | `FF0A:0001`，65B 未编号，校验和及两种回包电量偏移。仅有线型号 | [MyFinder · darmoshark_n5_wired.json][followup-n5] |
| 鼠标 · Waizowl OGM 8K | `1915:0728`（2.4G） | 与 N5 共用 Nordic 回包校验，接收器使用对应无线查询目标 | [MyFinder · waizowl_ogm_8k.json][followup-waizowl] |
| 鼠标 · Motospeed X6 | `0BDA:FFE0`（2.4G 8K） | `FFC1:0001`，64B Output `B3` / Input `B4`。只从当前状态回包读取电量与充电位 | [OpenMouse · src/motospeed/index.ts][followup-motospeed] · [BrimDeck · Keychron.cs][market-keychron] |
| 鼠标 · Vancer Akitsu | `373E:0009`（USB）、`373E:000A`（2.4G） | `FFFF:0000`，65B Feature `00`，CompX 电量页 `83`。VID/PID 来自 Arbiter Web HUB 型号表 | [Wireless-Device-Battery-Monitor · arbiter.cpp][followup-akitsu] |
| 鼠标 · Vancer Akitsu 3950 | `373E:0038`（USB）、`373E:0039`（2.4G） | 同系列的专用电量页 | [Wireless-Device-Battery-Monitor · arbiter.cpp][followup-akitsu] |
| 鼠标 · Vancer Akitsu Medium 3950 | `373E:0066`（USB）、`373E:0067`（2.4G） | 上游提供有线与接收器的实测回应 | [Wireless-Device-Battery-Monitor · arbiter.cpp][followup-akitsu] · [OpenMouse · vancer-akitsu.md][followup-akitsu-medium] |

#### 待真机抓包与复核

| 候选与连接 | 尚需核实的事实 | 固定公开出处 |
| :--- | :--- | :--- |
| DARKRIM SHADOW（2.4G） | 原厂应用与第三方查询会争用单一应答流。需验证安全避让及同时使用时接收器连接稳定性 | [MyFinder · darkrim_headset.py][followup-darkrim] · [BrimDeck · Darkrim.cs][followup-darkrim-brim] |
| EPOMAKER P75、Galaxy100，NuPhy Air75 V2（2.4G） | 上游收录 SONiX 候选标识，需确认对应型号实际电量回包，尤其是各零售批次的接口 | [Wireless-Device-Battery-Monitor · sonix.cpp][market-sonix] |
| Darmoshark N5 的 `1915:0723` 变体（2.4G） | 该标识也用于其他 Nordic 鼠标，需配对设备身份或精确产品串 | [MyFinder · waizowl_ogm_8k.json][followup-waizowl] |
| Motospeed X6 的 `0BDA:FFF1` 变体（USB） | 已知有线回包电量字段不稳定，需要可复现的实际电量数据 | [OpenMouse · src/motospeed/index.ts][followup-motospeed] |

[followup-rk]: https://github.com/MoFeng2223/BrimDeck/blob/d3215210e2f337c93784e862bea9830754030819/src/BrimDeck.Core/Brands/RkKeyboard.cs
[followup-rk-mg6]: https://github.com/maoleng/Wireless-Device-Battery-Monitor/blob/22e3e8528f8415e656d4ef7830213a7c4ec0b594/src/drivers/royal_kludge.cpp
[followup-sora]: https://github.com/wushuai0802/myfinder-device-battery/blob/a7c332e1b850f3aad911886204615d6979bf7817/engine/families/builtin/ninjutso_sora_v3.json
[followup-ninjutso]: https://github.com/OpenMouse-Project/mouse-protocol/blob/088b7dd644663602c53ca92027bb995fb3e65d79/src/ninjutso/index.ts
[followup-crociris]: https://github.com/wushuai0802/myfinder-device-battery/blob/a7c332e1b850f3aad911886204615d6979bf7817/engine/families/builtin/crociris_x7.json
[followup-n5]: https://github.com/wushuai0802/myfinder-device-battery/blob/a7c332e1b850f3aad911886204615d6979bf7817/engine/families/builtin/darmoshark_n5_wired.json
[followup-waizowl]: https://github.com/wushuai0802/myfinder-device-battery/blob/a7c332e1b850f3aad911886204615d6979bf7817/engine/families/builtin/waizowl_ogm_8k.json
[followup-motospeed]: https://github.com/OpenMouse-Project/mouse-protocol/blob/088b7dd644663602c53ca92027bb995fb3e65d79/src/motospeed/index.ts
[followup-akitsu]: https://github.com/maoleng/Wireless-Device-Battery-Monitor/blob/22e3e8528f8415e656d4ef7830213a7c4ec0b594/src/drivers/arbiter.cpp
[followup-akitsu-medium]: https://github.com/OpenMouse-Project/mouse-protocol/blob/088b7dd644663602c53ca92027bb995fb3e65d79/docs/vancer-akitsu.md
[followup-darkrim]: https://github.com/wushuai0802/myfinder-device-battery/blob/a7c332e1b850f3aad911886204615d6979bf7817/engine/providers/darkrim_headset.py
[followup-darkrim-brim]: https://github.com/MoFeng2223/BrimDeck/blob/d3215210e2f337c93784e862bea9830754030819/src/BrimDeck.Core/Brands/Darkrim.cs

## 三、已知协议但尚未实现（或需额外运行环境）

| 品牌 / 设备类型 | 已知协议方向 | 当前状态 | 未实现 / 待补齐原因 |
| :--- | :--- | :--- | :--- |
| **雷柏 Rapoo VT9 Pro／Air、VT1 Pro Max／Air Max、VT3 Pro Max 的旧枚举** | `24AE:412C/412D/4132/4133/4126` | 待真机抓包 | 历史路径只检测连接，缺少这些 PID 的专用电量报告。已支持的 `1205/4405`、`1414/4614`、`1417/4617` 和 `1411` 见当前索引。 |
| **Razer BlackShark V2 Pro (2023)、Barracuda Pro** | `1532:0555`、`1532:053A` | 待真机抓包 | 已知原生电量查询需发送 `E1` 切换接收器远程模式，需要在默认模式抓取被动通知或独立状态查询。参见 [BatteryTray · razer_audio.rs][hs-razer]。 |
| **LAMZU Maya／Thorn 4K、Atlantis Mini 4K、Atlantis OG V2 的历史接收器** | `373E:001E/001C/0015` | 待真机抓包 | 历史 CompX 匹配表中的 VID 不在底层接受范围内。现有公开 [CompX 只读实现][deep-oem] 未确认这三个 VID:PID 的 17 字节格式。已支持型号与接收器见索引。 |
| **ATK X1、MCHOSE G3 其他变体／K7 鼠标、AULA F75、Attack Shark X85、AJAZZ AK820 Pro／MAX、EPOMAKER EA75 的未确认枚举** | 部分型号仅见历史品牌或系列说明 | 待真机抓包 | 历史记录按系列或接收器归类。需要准确型号与可用 VID:PID、集合或回包型号码的对应证据。通用 CompX BY、SONiX 和荣元范围仍见索引。 |
| **Nintendo Switch Pro Controller / Joy-Con** | 完整蓝牙输入报告包含分档电量和充电标志 | 待真机抓包 | 默认蓝牙简报无电量，USB 完整报告涉及初始化。需先证明 Windows 存在默认被动路径。[Linux · hid-nintendo.c](https://github.com/torvalds/linux/blob/19cc08c1a6a650f8e54c0461ff198be6448f425d/drivers/hid/hid-nintendo.c#L1348) |
| **Apple AirPods / Beats 实时 BLE 广播的部署条件** | Apple Continuity BLE `0x004C / 0x07` 广播报文（左/右/盒独立电量解析器已在 `bluetooth_provider.py` 实现并通过单测） | 报文解析已实现；实时 WinRT BLE 被动扫描未内置打包 | 需在具备蓝牙适配器的 Windows 机器上评估并集成可选 WinRT BLE 依赖（`winrt-Windows.Devices.Bluetooth.Advertisement`、`winrt-Windows.Storage.Streams`）并做真机验证 |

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
