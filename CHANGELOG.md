# 更新日志（CHANGELOG）

> 本文件完整保留 BattDock（含早期历史版本）的真实发布记录，不篡改历史事实。后续新版本统一按「新增功能 / 功能优化 / Bug 修复 / 兼容性改进 / 已知问题」分类记录。

## BattDock v3.2.4（2026-12-19）

### Bug 修复
- 修复充电时静置数分钟后丢失充电状态的问题，收口为全设备通用权威充电状态机（插线静置超时保活、拔线立退、双模旧快照不覆盖，主窗口/任务栏条/悬停浮层/悬浮窗四端一致）
- 修复首次打开主窗口出现系统沙漏光标且无法点击的问题（隔离托盘隐藏消息窗与主窗口查找、统一显现聚焦路径并收口前台单 WinForms STA 线程），同时隔离正式版与测试版 WebView2 缓存目录避免无感替换锁冲突

### 功能优化
- 优化电量趋势图加载与展开流畅度：历史曲线内存级增量缓存、合并高频断连 SVG 路径并预热卡片 DOM，首次展开零卡顿

## BattDock v3.2.3（2026-12-14）

### 功能优化
- 大幅优化静默开机自启速度：WebView2 改为首次打开主窗口时按需加载，静默启动期零 WebView2 子进程，托盘与任务栏电量条秒级显示
- 优化设置页左上角返回按钮与左侧导航栏的垂直对齐细节

### Bug 修复
- 彻底修复 Windows 关机/重启时偶发「Microsoft .NET Framework 阻止关机」的问题，全窗口统一放行并毫秒级退出

## BattDock v3.2.2（2026-12-12）

### Bug 修复
- 修复主窗口、任务栏与桌面悬浮窗充电状态及有线连接标签不同步的问题
- 修复电量趋势图正常在线放电区间被误判为「休眠断开」灰色虚线的问题（30 分钟在线心跳 + >75 分钟断连阈值）

### 功能优化
- 测试便携版默认共享用户配置与电量历史数据目录，同时严格禁止修改开机自启注册表

## BattDock v3.2.1（2026-12-08）

### Bug 修复
- 修复开启最小化到托盘时阻止 Windows 关机 / 重启的问题
- 修复若干界面焦点与已知细节问题

## BattDock v3.2.0（2026-12-08）— 中英双语、任务栏电量条挂件避让与 Z-Order 全屏互斥、原生电量趋势图与界面焕新

### 新增功能
- **中英双语界面（`i18n.py`、`app_config.py`、`ui/index.html`、`mouse_battery_app.py`、`floating_widget.py`、`tray_hover_popup.py`）**：在「常规设置」新增语言选项（支持 `跟随系统` / `简体中文` / `English`），完整覆盖主窗口、设置页、右键菜单、悬停浮层、桌面悬浮窗与低电量提醒弹窗（硬件型号名、百分比与单位保持通用）。
- **主窗口悬停展开轻量 SVG 电量走线（`battery_history.py`、`mouse_battery_app.py`、`ui/index.html`）**：按双模统一 ID 记录电量变化与 1 小时心跳，悬停设备卡片浮现展开箭头，支持切换 `24 小时 / 7 天` 原生 SVG 阶梯走线与上次充电记录；休眠断连记录断点，内置插线瞬时虚高防护与回落修正。

### 功能优化
- **任务栏常显电量条升级（`taskbar_strip.py`、`tray_icon.py`、`mouse_battery_app.py`）**：开启常显时与系统托盘图标严格互斥；新增对汽水音乐等第三方任务栏挂件的垂直交集与任务栏归属精准避让，配合 `SetWinEventHook` 与 `140ms` Ease-Out 丝滑滑位动画自动贴齐并按剩余宽度限流。
- **界面层次、无拖拽排序与内置图标焕新（`ui/common.css`、`ui/index.html`、`device_icons.py`、`assets/icons/*.svg`）**：优化浅色模式画布/侧栏/卡片层次对比；设备管理移除拖拽手柄，改为页眉排序（自定义 / 低电量优先）与卡片底部「置顶 / 上移 / 下移」三键排序；全套 6 个内置外设图标焕新为单层实心极简风。
- **VGN 双模鼠标充电重枚举自愈（`vgn_battery.py`、`providers/manager.py`、`mouse_battery_app.py`）**：优化 VGN 双模鼠标插线充电过程中的 HID 通道重枚举自愈与稳定落盘，热插拔补充 USB 枚举复检。

### Bug 修复
- **任务栏 Z-Order 全屏遮挡判定修复（`taskbar_strip.py`）**：基于任务栏真实遮挡与窗口 Z-Order 栈检测，修复全屏状态下按 `Win` 键唤出任务栏时不显示及无边框全屏叠小窗误弹出问题。

## BattDock v3.1.1（2026-12-03）— 外设支持扩充至 478 项、在线更新断点续传重构与托盘菜单精修

### 兼容性改进
- 新增多批无线外设只读电量支持（含 RK R98Pro V2、RK MG6 Pro、Ninjutso Sora V3、CROCIRIS X7、Darmoshark N5、Waizowl OGM 8K、Motospeed X6、Vancer Akitsu 系列等，总计扩充至 72 个品牌分组、478 项条目 / 789 个独立 VID:PID；新增协议均通过自动化模拟测试，待真机验证）。详情见 [第一批增补](SUPPORTED_DEVICES.md#13-v310-基线后的市售外设增补) 与 [第二批增补](SUPPORTED_DEVICES.md#14-v310-基线后的第二批市售外设)。

### 功能优化
- **重构在线更新下载引擎（`updater.py`、`mouse_battery_app.py`、`ui/index.html`）**：
  - 改为单流跨节点 `.part` 断点续传（`Range`），切源保留已下载进度，不再回退清零；
  - 并发测速总耗时封顶 `2.5s`（GitHub 直连与国内镜像平等竞速），连接超时 `3s`、读流停滞 `4s` 或进度 `< 85%` 且持续 `6s` 低于 `80 KB/s` 时无感切源（`>= 85%` 严禁低速切源）；
  - 进度条实时展示精确百分比与下载速率，右侧新增「浏览器下载」兜底入口，取消下载立即强制中断活跃连接并反馈「正在取消…」。
- **托盘菜单精简与界面视觉统一（`mouse_battery_app.py`、`ui/index.html`）**：
  - 托盘与任务栏常显电量条右键菜单精简为三段式并新增「任务栏常显电量条」实时勾选开关（正式发布版隐藏「测试低电量弹窗」）；
  - 统一主视图顶部更新条与关于页更新横幅图标为细线圆形箭头风格，从「外观设置」隐藏冗余的「托盘悬停显示电量」开关（保留后端配置兼容）。

## BattDock v3.1.0（2026-12-02）— 可选任务栏常显电量条、双模自动合卡、休眠全端保电量与在线更新零残留清理

### 新增功能
- **可选「任务栏常显电量条」（`taskbar_strip.py`、`device_icons.py`、`app_config.py`、`ui/index.html`）**：
  - 在「设置 → 外观设置」新增「任务栏常显电量条」开关（默认关闭），纯透明无底框自然融入 Windows 10/11 浅/深色任务栏（悬停时以 4x 超采样浮现细腻原生微底色）；
  - 极简无电池框横向排版（最多显示前 4 台已连接外设，按用户排序）：全端一致的精致修长实心单色图标（同步支持用户上传原色圆角自定义头像）+ 2x 超采样清晰 SemiBold 百分比 + 充电绿色小闪电，低电量标三级预警色；
  - 开启并正常显示时自动隐藏重复系统托盘图标，关闭或空间不足避让时先恢复托盘再隐藏电量条做到零空白「秒回填」，开关切换后通过短脉冲（`40–420ms`）与 380ms 通知区变化监测迅速贴齐通知区；
  - 支持动态避让任务栏应用按钮与第三方任务栏插件/模式（如 QQ 音乐任务栏模式、任务栏歌词、DeskBand 与顶层任务栏悬浮工具，空间不足自动缩减设备数或退回托盘兜底），兼容 Direct3D 全屏游戏自动隐藏，点击任务栏 `^` 托盘箭头后 380ms 内自动无激活浮回任务栏上方；左键唤主窗、右键复现完整托盘菜单、悬停联动紧凑浮层。
- **双模/三模设备自动合卡（`providers/manager.py`、`app_config.py`）**：同一物理外设同时接入 USB 有线充电与 2.4GHz 接收器时自动合并为单一设备卡片，保留无线主 ID 防别名、自定义图标、排序与阈值漂移，优先呈现有线充电态与实时电量，拔线后平滑切回无线态。
- **单设备独立三级电量开关同步（`app_config.py`、`mouse_battery_app.py`、`ui/index.html`）**：设备管理「独立提醒阈值 → 自定义」全面对齐「电量提醒」页的三级文案（`一级预警` / `二级偏低` / `三级紧急`）、Fluent 下拉阈值选项与每级独立开关，首次切为自定义时自动继承当前全局三级阈值与开关状态，并补齐全局页三级开关响应与严格递减校验。

### 功能优化
- **全端休眠保电量与充电免动鼠标即时识别（`vgn_battery.py`、`providers/`、`mouse_battery_app.py`、`floating_widget.py`、`tray_hover_popup.py`、`ui/index.html`）**：
  - VGN 2.4GHz 接收器物理在线而鼠标静止无应答时归类为正常「休眠中」，不再误判为读取失败；只要设备/接收器仍物理在线且此前读到过有效电量，主界面、任务栏电量条、桌面悬浮窗与悬停浮层一律保留上次有效电量与对应颜色，仅在真正拔出或从未读到电量时显示 `—`；
  - 收到 USB 插拔或电源状态变化事件时立即清零所有适配器休眠退避冷却并触发高优先级采样，同时将无线休眠最大探测间隔上限由 `180s` 缩短至 `45s`，插线/放底座充电无需晃动鼠标即可快速识别充电态。
- **托盘悬停紧凑浮层与提醒数据隔离（`tray_hover_popup.py`、`brand.py`、`mouse_battery_app.py`）**：重构托盘悬停浮层为极简紧凑单行布局（单设备 `195×40` 起步、行高 `28px`）；正式打包版自动隐藏测试低电量弹窗入口，测试提醒状态与真实低电量状态机严格隔离。
- **在线更新全覆盖零残留与启动自愈扫尾（`updater.py`、`mouse_battery_app.py`）**：覆盖升级完成、失败回滚或取消后 100% 清理临时压缩包、分片、解压目录、临时脚本与同盘 `._battdock_rollback_*` 目录；新版启动后延迟执行严格白名单扫尾清理历史中断遗留的更新临时目录与旧版 `VGNMouseBattery.lnk` 快捷方式，完整保留 `config.json`、`custom_icons/` 与用户无关文件。

### Bug 修复与兼容性改进
- **修复 Win10 蓝牙键盘识别为通用图标与小尺寸清晰度问题（`providers/bluetooth_provider.py`、`providers/standard_hid.py`、`device_icons.py`）**：通过 `DEVPKEY_Bluetooth_ClassOfDevice`、子节点名称提示、蓝牙 HID `Usage Page 0x0001 / Usage 0x0006` 交叉核对及常见键盘型号规则四重精准识别蓝牙键盘，并将实心键盘图标优化为 `16×16px`（100% DPI）下键帽分明锐利的 4 键/4 键/长空格造型。
- **过滤从未读到电量的插电蓝牙音箱/音频设备（`providers/bluetooth_provider.py`）**：从未暴露过电量属性的插电蓝牙音箱默认不再自动进入主列表，仅保留在「手动识别设备」候选中。

## BattDock v3.0.0（2026-12-02）— 微软原生 Fluent 单窗口极简设计、后台常驻内存瘦身、自定义外设图标与 430+ 外设适配

### 新增功能
- **单窗口双视图微软原生 Fluent 设计（`ui/index.html`、`ui/common.css`、`mouse_battery_app.py`）**：将主窗口与独立设置窗口整合为单一无边框直角窗口（`800×520`，老配置 `760×480` 平滑升级），顶部直接切换设置视图，设置页精简实现一屏展示并采用 WinUI 3 同款弹性蓝色导航指示条、无虚线空状态与全端一致的居中无衬线数字对齐字体。
- **自定义外设图标与 6 大内置图标品类（`device_icons.py`、`assets/icons/`）**：新增蓝牙耳机（`earbuds.svg`）与蓝牙音箱（`speaker.svg`）实心矢量图标；支持在「设置 → 设备管理」为每台外设更换 6 种内置图标或上传本地图片（自动校验并裁切缩放为 `128×128` 透明圆角 PNG，四端同步保持原色不反色）。
- **三种系统托盘电池图标样式（`floating_widget.py`、`app_config.py`）**：在「设置 → 外观设置」新增「横向电池 / 竖向电池 / 纯数字」三种原生 Win32 托盘动态电量图标样式切换与配置持久化。

### 功能优化
- **后台常驻内存无损瘦身（主进程工作集压降至 ~10 MB）**：
  - 将原生文件选框隔离至短命子进程 `BattDock.exe --pick-icon-dialog`（直接调用 `comdlg32.GetOpenFileNameW`），避免系统 Shell 与网盘扩展 DLL 滞留主进程；
  - 支持设备清单（60 品牌 / 449 条目）外置至 `ui/supported_devices.json` 并按需懒加载，离开清单页或隐藏窗口时自动释放前端数组与 DOM；
  - 窗口隐藏至托盘 3 秒及 `--background` 静默启动初始化完成后，自动清理闲置缓存并执行 `gc.collect()` 与 `SetProcessWorkingSetSize(-1, -1)` 工作集修剪；
  - 为 Base64 图标缓存、悬浮窗及托盘悬停浮层 GDI 位图/字体缓存设置 LRU 上限并在隐藏态释放。
- **设置页与弹窗交互精简**：
  - 「电量提醒」三级阈值替换为统一下拉选择框（一级 `50%/40%/35%/30%/25%`、二级 `25%/20%/15%`、三级 `15%/10%/5%`，自动兼容保留老配置非预设数值），提示音精简为「柔和提示音 / 警示提示音」；
  - 「手动识别设备」移除顶部冗余灰框与重复指纹按钮，补全「音箱」类型，按钮精简为「添加设备」与「复制设备信息」，未读到电量时展示单行「暂不支持读取电量 + 仍要添加」并在添加/重扫/切选/收起时立即清空旧提示状态；
  - 低电量提醒弹窗采用无按钮极简卡片（点击即关、左侧胶囊色条、自定义圆角头像）与精简设备短名（如 `VGN F2 Pro Max`），主页面自动裁剪末尾冗余后缀词（自定义别名仍最高优先）。

### 兼容性改进
- **外设支持大幅扩充至 430+ 项并实现代码清单双向对齐（`providers/`、`providers/supported_devices.py`、`SUPPORTED_DEVICES.md`）**：
  - 通过 `python -m providers.supported_devices` 从适配器真值表统一生成 Markdown 与前端按需 JSON 清单（覆盖鼠标、键盘、耳机、游戏手柄与蓝牙音箱 5 大分类，共计 60 组、449 项匹配条目）；
  - 新增 AULA F87 Pro V2 C、F99 MAX、Lofree Flow Lite84、WEIKAV NUT75、VGN V98 Pro V4、Logitech G915 USB 及部分 VGN、MCHOSE 无线鼠标的只读电量支持（[固定来源与验证状态](SUPPORTED_DEVICES.md#12-无线键盘与办公电竞外设专项)）；
  - 依据公开只读查询补齐 133 个 HID VID:PID（覆盖 ATK、Razer、SteelSeries、HyperX、ASTRO、Glorious、LAMZU、WLMOUSE、AJAZZ 等）与 Razer 15 款无线键盘（[设备与固定出处](SUPPORTED_DEVICES.md#11-耳机与主流外设主动只读查询扩充)）；
  - 新增 Razer Barracuda X（2022）YS-Tech 被动电量读取、AirPods 5 与 Powerbeats Fit BLE 广播识别，修正 Continuity 左右耳/充电字段解析与 Windows 已连接蓝牙音箱/耳机自动识别保留，修复共享 VID:PID 下 AULA F108 Pro、SONiX、雷柏与 CompX 的隔离和命名问题（[当前完整匹配索引](SUPPORTED_DEVICES.md#当前完整匹配索引)）。

### Bug 修复
- 修复「手动识别设备」点击「仍要添加」成功加入主列表后下方残留旧探测提示框的问题。

## BattDock v2.8.0（2026-12-01）— Win10 稳定性加固、悬浮窗左右贴边胶囊、在线更新提速与 28 款外设协议扩充

### 新增功能
- **桌面悬浮窗左右贴边自动隐藏与鼠标移入滑出**：在设置页「桌面悬浮窗」新增「贴边自动隐藏（靠屏幕左右边缘缩进）」开关；支持多屏左/右工作区边缘自动吸附（上下边不缩进），缩回态关闭外层大灰框并仅呈现 `4px × 30px` 竖向满格底槽与液面式电量胶囊条（满电整条全绿零空隙，电量下降贴底向上填充），开启时就近吸附左右边缘，取消勾选立即恢复完整卡片与原始位置且不覆盖正常坐标。
- **手动识别外设与游戏手柄支持**：新增五态设备状态机、虚拟 HID 驱动过滤、Win10 物理拓扑归组、XInput 手柄只读检测、手动识别向导与统一黑白实心手柄图标（`gamepad.svg`）。

### 功能优化
- **在线更新下载引擎提速（纯标准库）**：刷新国内加速镜像池并保留 GitHub 官方直连兜底；测速阶段并行拉取分片测算真实吞吐带宽；新增 4 线程 HTTP `Range` 并发分片下载（不支持 `Range` 时平滑退回单流）；连续 5 秒低于 `150 KB/s` 自动低速熔断切源且进度单调不倒退。
- **设置页设备拖拽排序**：重写为中线插入定位并冻结后台重绘，消除拖动乱跳。

### Bug 修复
- **修复 Win10 同名资源管理器窗口标题栏变透明**：移除所有基于窗口标题的 `FindWindowW` 查找，对自身窗口操作前强制校验自身句柄/进程 PID 并排除 `CabinetWClass` / `ExploreWClass`，同步加固单实例唤出逻辑。
- **修复悬浮窗连续拖动防卡死与贴边滑出空心框**：确保多次拖动释放捕获不卡死，滑出展开前立即清除缩回态裁剪区域并恢复完整卡片重绘。

### 兼容性改进
- 新增 Sony PULSE Explore、Incott 8K（G23 V2 Pro 接收器）、Inphic IN9 SLE、EWEADN X23 Pro、Rapoo VT3S、WOB Rainy75 V2 和 Veekos Shine 60 的零写入电量读取。协议已实现，待真机验证。见 [第三轮支持设备清单](SUPPORTED_DEVICES.md#9-第三轮新增的零写入电量协议)。
- 新增 Sony DualShock 4、DualSense、DualSense Edge 和指定雷柏 VT 鼠标的被动读取。扩充盖世小鸡、八位堂、飞智、狼蛛、迈从、漫步者、Poly 与 HyperX 的只读电量兼容（手柄自动归类为 `gamepad` 并接入物理路径认领与 XInput 去重）。新增设备待真机验证。
- 复用现有只读协议适配 19 个 Razer 鼠标 PID 和 2 个 Audeze 耳机 PID。自动化单测通过，待真机验证。型号和上游依据见 [支持设备清单](SUPPORTED_DEVICES.md)。

## BattDock v2.7.9（2026-11-29）— 改善在线更新下载速度和安装可靠性

### Bug 修复
- 在线更新改用更新包的实际下载速度选线路。持续低速且备用线路预计更快时自动切换。
- 并发触发在线更新时只启动一个安装任务，后台检查结果保留正在运行的安装状态。

## BattDock v2.7.8（2026-11-29）— 修复鼠标闲置时托盘电量过早变灰

### Bug 修复
- 修复鼠标闲置后托盘电池过早变灰。首次读不到电量后保留上次读数 10 分钟，悬停标明来源，检测到断连时立即更新。

### 开发维护
- 新增日常测试构建和 QA 入口、测试产物保留和清理、运行锁及中断恢复。维持正式发布脚本及产物路径。

## BattDock v2.7.7（2026-11-28）— 原生托盘电池重绘、按需悬停状态、多设备桌面悬浮窗与主页面状态动效

### 功能优化
- **系统托盘原生动态电池图标重绘（`floating_widget.py`、`tray_icon.py`）**：
  - 保留原生 Win32 `TrayIconController`、纯内存 32 位 ARGB `HICON` 与 `uID=0` 置顶偏好兼容，按任务栏物理像素重绘横向电池主体，采用细浅描边（浅色任务栏补充细灰外缘）、圆润独立正极与按真实有效电量从左至右实心线性剪裁填充；
  - 充电状态在电池中央叠加高对比度白边黑色闪电（并在微调中适度拉高增强小尺寸辨识度），正常电量绿色、低电量沿用三级提醒颜色，未知、离线、休眠及过期状态统一显示灰色。
- **托盘悬停紧凑电量浮层交互与布局优化（`tray_hover_popup.py`、`tray_icon.py`、`mouse_battery_app.py`）**：
  - 托盘图标与可见悬停浮层共享同一设备快照与有效电量判断，确保电量与充电状态完全同步；
  - 普通设备行展示统一黑白实心设备图标、完整设备名称（自定义别名优先）与右对齐电量百分比（低电保留三级预警色），仅在充电、已充满、休眠、离线、未知或过期等特殊状态时按需增显一行状态文字；多设备按每行内容动态计高并兼容限高滚轮滚动。
- **桌面悬浮窗统一视觉与多设备进度条优化（`floating_widget.py`）**：
  - 采用单表面双缓冲紧凑行距与固定电量列布局，保留单设备及多设备同时显示与对齐设备名称的平滑圆角进度条；支持自动多设备、指定设备与仅最低电量模式及边缘吸附。
- **主页面充电标识对齐与轻柔状态呼吸动效（`ui/index.html`、`ui/common.css`）**：
  - 主页面充电闪电与状态文字、百分比垂直居中对齐，分体耳机分项充电标识统一使用相同闪电图形；
  - 自动监控开启时底部状态绿点轻柔呼吸，充电中的闪电同步采用相同节奏呼吸；暂停监控、已充满、页面隐藏、关闭「界面动画」或系统开启减少动画偏好时保持静态。

### Bug 修复与兼容性改进
- **修复托盘悬停浮层与多 DPI/主题自愈细节（`tray_icon.py`、`tray_hover_popup.py`、`floating_widget.py`）**：
  - 修复鼠标进入悬停浮层后共享 Win32 坐标类型冲突问题；
  - Explorer 托盘重建（`WM_TASKBARCREATED`）后自动重新检查当前任务栏主题与 DPI，桌面悬浮窗按所在任务栏工作区 DPI 计算窗口尺寸。
- **发布构建与治理规范加固（`build_release.ps1`、`installer/BattDock.iss`、`AGENTS.md`、[发布检查清单](docs/RELEASE_CHECKLIST.md)）**：
  - 固化「先独立测试版 → 用户实测批准 → 正式发布 → 单文件安全清理」流程；改造构建脚本移除递归删除命令，改用独立时间戳全新构建与产物目录，完整保留历史正式版本资产；
  - 新增托盘像素渲染、充电闪电、按需悬停布局、悬浮窗 DPI 与主页面状态动效自动化测试（全量 `71 / 71` 项单元测试全部通过）。

---

## BattDock v2.7.6（2026-11-28）— 系统托盘极简动态电池图标与悬停紧凑电量浮层

### 新增功能
- **系统托盘悬停紧凑电量浮层（`tray_hover_popup.py`、`tray_icon.py`、`providers/device_naming.py`、`mouse_battery_app.py`）**：
  - 鼠标悬停在系统托盘图标上约 `300ms` 自动显示小型紧凑电量浮层，移开约 `200ms` 自动收起，支持轻量淡入淡出过渡，快速划过不闪烁，左键唤出主窗口或打开右键菜单时立即收起；
  - 默认采用紧凑极简排版（无多余标题栏、无设置按钮、无进度条与连接副标题），每行仅展示统一黑白实心设备图标、简化设备型号（自定义别名优先，同品牌同型号多设备自动区分）、右对齐电量百分比及清晰矢量充电闪电；设备较多时自动限高并支持滚轮滚动浏览；
  - 全程复用统一设备管理层最新状态快照，零新增 HID 轮询线程，不因悬停额外查询硬件，充电状态确认后立即同步托盘图标与浮层，休眠/离线/过期状态显示灰态与明确状态标识（绝不将缓存数据伪装为实时电量）；
  - 开启悬停浮层时自动清空系统原生 Tooltip 防止重复弹出；在「设置 → 外观设置」新增「悬停显示设备电量」开关（默认开启，关闭后立即恢复普通系统托盘提示行为）。

### 功能优化与兼容性改进
- **极简线条横向动态电池托盘图标重构（`floating_widget.py`、`app_config.py`、`tray_icon.py`）**：
  - 保留独立原生 Win32 `TrayIconController` 与纯内存 32 位 ARGB `HICON` 机制（保留 `uID=0` 兼容 Win11 置顶偏好与自愈重建），重绘极简透明底横向圆角线条电池图标；
  - 正常电量绿色、低电量与三级提醒阈值统一（黄/橙/红）、充电状态叠加高辨识清晰小闪电、已充满遵循真实设备 `full` 状态、休眠/离线/未知/过期展示灰态空轮廓，不叠加多余百分比文字、渐变或阴影；
  - 自动检测 Windows 10/11 任务栏浅/深色主题（`SystemUsesLightTheme`）及当前任务栏 DPI 小图标尺寸（16/20/24/28/32px 像素网格对齐），监听 `WM_SETTINGCHANGE` 与 `WM_DISPLAYCHANGE`/`WM_DPICHANGED` 自动刷新。
- **Windows 10 / 11 兼容性与游戏防干扰加固（`tray_hover_popup.py`）**：
  - 浮层采用独立非激活工具窗（`WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED`）与单表面双缓冲 GDI+ 绘制，通过原生 `SetLayeredWindowAttributes` 与 `SetWindowPos(SWP_NOACTIVATE | SWP_NOOWNERZORDER)` 控制动画与置顶，绝不抢占游戏焦点、不进入 Alt+Tab、不产生任务栏按钮，Direct3D 独占全屏期间静默避让；
  - Win11 使用原生 `DWMWCP_ROUND` + `DWMWA_BORDER_COLOR` 细边，Win10 使用 `DWMNCRP_DISABLED` + `CreateRoundRectRgn`/`SetWindowRgn` + 1px 抗锯齿圆角细边，四角干净无白底/黑角残留；
  - 优先调用 `Shell_NotifyIconGetRect` 锚定真实托盘图标位置并内置光标安全回退，兼容 100%–200% DPI、多显示器（含负坐标副屏）、Win10 四向任务栏、任务栏自动隐藏及托盘折叠区，并严格钳制于当前显示器可用工作区内。
- **新增 6 组托盘极简图标、悬停状态机、全场景定位与防干扰回归自动化测试**（全量 `63 / 63` 项单元测试全部通过）。

---

## BattDock v2.7.5（2026-11-28）— 电量读取准确性专项修复、充电状态快速响应、异常跳变复核与全局字体优化

### Bug 修复（电量真实性与跨品牌准确性）
- **统一全适配器电量缓存语义与真实采样时间戳（`providers/base.py`、`providers/manager.py` 及全部 11 个适配器）**：
  - 为 `DeviceBattery` 新增 `last_success_ts`、`from_cache`、`stale`、`diagnostic` 字段；全部适配器在读取失败或设备休眠回退缓存时，严格保留最近一次真实成功采样时间，绝不伪造 `timestamp`，绝不错误翻转充电状态，并在拔出与热插拔事件中及时清理旧缓存防跨设备污染；
  - 过期/缓存数据不再冒充实时电量：主窗口、桌面悬浮窗与系统托盘图标统一展示 `—`（并在副标题/悬停提示中弱化标注「上次 XX% (HH:MM)」供参考），低电量提醒状态机严格屏蔽 `stale` 与 `from_cache` 数据，杜绝过期缓存误报。
- **VGN / VXE / ATK 专项隔离与多设备加固（`vgn_battery.py`、`providers/vgn_provider.py`）**：
  - 严格校验 17 字节鼠标报告并排除 20 字节 CompX 键盘 PID（`3554:FA09`、`3554:FB40`）；直接使用实际选中设备自身的 VID/PID，杜绝有线/接收器共存或跨设备串线；
  - 修复读取失败第 1–2 次仍伪装 `online=True` 以及拔出未清空 `_last_valid` 的缺陷；支持多只 CompX 鼠标独立隔离读取，继续原样保留 VGN `Byte[6]` 原始百分比直传（不插值、不擅自改为电压换算）。
- **多品牌已确认协议漏洞与隐私修复**：
  - **Razer**：补齐 91B 回包 XOR CRC 与 Transaction ID 校验，拒绝 `0x01 (STATUS_BUSY)` 脏帧并自动重试；BlackShark V3 响应手动刷新与热插拔；
  - **Logitech**：修复 `0x1001` 干电池（1.5V/3.0V）误套锂电曲线算成 `0%`、多同 PID 接收器 `device_id` 冲突及 `call_20` 未校验 `func_id`；
  - **SteelSeries / Corsair / HyperX / Sony / 蓝牙**：拒绝越界杂包硬截断为 `100%`，补全 Arctis GameBuds 左右耳独立电量，修复 Sony INZONE Buds 单耳离线误报 `0%` 与 PULSE 3D 唤醒旧在线态残留，修复无线键盘充电态 180s 僵死及 `standard_hid` 拔出滞留，修复蓝牙根节点断开被子节点覆盖的误判，并在 `export_diagnostics()` 中对蓝牙 MAC 单向哈希脱敏。

### 功能优化（充电状态响应、异常跳变复核与全局字体）
- **充电状态即时响应与零卡顿调度（`mouse_battery_app.py`、`providers/manager.py`）**：
  - 优化 `WM_DEVICECHANGE`（`DBT_DEVICEARRIVAL` / `DBT_DEVICEREMOVECOMPLETE` 0.35s 快速响应且防连续事件饿死）并新增 `PBT_APMPOWERSTATUSCHANGE` 监听；热插拔/唤醒/充电检查遇轮询锁忙改为合并挂起（`_pending_poll`）绝不静默丢弃、无线程堆积；
  - 新增单调 `poll_seq` 防并发旧结果覆盖新结果，常规放电保持 25s 零打扰鼠标流畅度，充电期间自动切换至 10s 自适应更新，充电变化后立即同步系统托盘、悬浮窗与主窗口，并在诊断报告中记录 `charging_transition` 与 `last_tray_sync`。
- **电量异常大幅跳变复核与脱敏诊断（`vgn_battery.py`、`providers/manager.py`）**：
  - 当单次电量变化异常（如 50% 骤跳至 75%）时，自动记录原始报文、前后电量/电压/充电标志与接口信息，并执行额外有效性复核读取：连续确认稳定则如实接受硬件新值（绝不人为平滑/限制），单次瞬态异常帧则自动拦截不覆盖最后确认的有效电量。
- **全局现代桌面字体优化（`ui/common.css`、`ui/index.html`、`ui/settings.html`、`floating_widget.py`、`mouse_battery_app.py`）**：
  - 统一普通界面字体栈（`Inter, "Segoe UI Variable", "Noto Sans SC", "Microsoft YaHei UI", "Microsoft YaHei", sans-serif`）与技术等宽字体栈（`"Cascadia Code", "JetBrains Mono", Consolas, monospace`），强化设备名 Semibold 层级、全局数字 `tabular-nums` 等宽对齐，并在原生 WinForms 悬浮窗与低电量提醒中同步匹配系统已安装现代字体（零外部下载，Win10/11 中文清晰无回退异常）。
- **新增 10 组（覆盖 24 项场景）准确性、充电响应与跳变复核自动化测试**（全量 `57 / 57` 项单元测试全部通过）。

---

## BattDock v2.7.4（2026-11-27）— 游戏场景防白屏与防抢焦点加固、低电量提醒独立置顶优化及仓库地址统一

### Bug 修复
- **修复 WinForms `Opacity` 动画抹除 `WS_EX_NOACTIVATE` / `WS_EX_TOOLWINDOW` 缺陷（`floating_widget.py`、`mouse_battery_app.py`）**：改用原生 Win32 `SetWindowLongW` + `SetLayeredWindowAttributes` + `SetWindowPos(SWP_NOACTIVATE | SWP_NOOWNERZORDER)` 管理低电量提醒弹窗与桌面悬浮窗的透明度和淡入淡出动画，彻底防止 WinForms `Form.Opacity` / `Form.TopMost` 触发 `UpdateStyles()` 清除不抢焦点和工具窗扩展样式，杜绝游戏场景误抢焦点与混入 Alt+Tab 列表。
- **修复桌面悬浮窗每 25 秒无条件刷新与 GDI 字体持续新建问题（`floating_widget.py`）**：为悬浮窗补充 `WS_EX_NOACTIVATE`，新增布局/样式/文案状态签名差异检查（无变化轮询零 Win32/DWM 扰动与零重绘），缓存并复用 `Font` 对象并在关闭时统一释放。
- **消除隐藏窗口多余后台刷新与显示变更重绘（`mouse_battery_app.py`、`tray_icon.py`）**：后台定时轮询不再向已隐藏的 WebView2 主/设置窗口注入 JS；Win10 圆角重算钩子跳过不可见或最小化窗口；托盘与热插拔原生隐藏消息窗口补齐 `WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE`。

### 功能优化与兼容性改进
- **低电量提醒窗口独立最高优先级与防打扰机制（`mouse_battery_app.py`、`floating_widget.py`）**：提醒窗口设为独立非模态顶层窗（`Owner=None`），通过 `SWP_NOOWNERZORDER | SWP_NOACTIVATE` 单独提升显示优先级（不连带主窗口、设置窗口或悬浮窗置顶，不改变 `GetForegroundWindow()`），关闭前显式降级释放置顶状态；基于 `SHQueryUserNotificationState` 仅在 Direct3D 独占全屏游戏（`QUNS_RUNNING_D3D_FULL_SCREEN`）下静默避让悬浮窗并暂缓低电量弹窗（不消耗档位，退出全屏后补提醒），无边框窗口与普通窗口模式正常兼容。
- **统一 GitHub 新仓库地址与在线更新验证（`brand.py`、`installer/BattDock.iss`）**：未来版本更新源统一指向 `edwin99701/BattDock`，实网验证旧版本直连与 4 个国内加速节点通过 301 重定向继续兼容；新增 4 组窗口焦点、独立置顶与全屏防干扰自动化回归测试（全量 47/47 项通过）。

---

## BattDock v2.7.3（2026-11-27）— 彻底修复系统托盘动态电池图标消失回归并建立长期回归保护机制

### 系统托盘核心功能根治修复
- **自研独立原生 Win32 动态电池托盘控制器（`tray_icon.py`、`mouse_battery_app.py`）**：
  - 排查定位旧版 `pystray 0.19.5` 导致托盘动态电池图标消失的四项根因（无线程锁 `HICON`/`HMENU` 竞态、忽略 `Shell_NotifyIcon(NIM_ADD)` 返回值且永不重试、`ChangeWindowMessageFilterEx` 权限失败崩溃以及自动更新 `os._exit(0)` 前未同步执行 `NIM_DELETE`）；
  - 改用独立顶层隐藏消息窗口与 `RLock` 线程安全架构，与主窗口/设置窗口生命周期彻底解耦（关闭、隐藏、最小化、恢复及监控暂停/恢复均不影响托盘图标），完整保留原有动态矢量电池图标与三级电量颜色映射；
  - 纯内存 32 位 ARGB `HICON` 生成（零磁盘临时文件、先新后旧原子替换），补齐 `NIM_ADD` 退避重试、`NIM_MODIFY` 失败自动补注册、`WM_TASKBARCREATED`/`WM_DISPLAYCHANGE` 自愈、右键现场实时勾选菜单及退出同步 `NIM_DELETE`；显式保持 `uID=0` 兼容既有 Windows 11 托盘置顶偏好（`IsPromoted=1`），并在诊断报告中新增 `tray` 健康状态快照。
- **建立长期回归保护机制与发布前检查清单（`AGENTS.md`、[发布检查清单](docs/RELEASE_CHECKLIST.md)、`tests/test_providers.py`）**：明确 9 大核心受保护功能，新增 3 组托盘生命周期回归自动化测试（全量 43/43 通过），并完成 Windows 11 交互桌面实机验证（托盘动态图标、菜单、任务栏切换与 VGN 真机电量 `75%` 全通过）。

---

## BattDock v2.7.2（2026-11-27）— 支持任务栏点击切换主窗口与窗口状态同步加固

### 窗口交互与稳定性修复
- **支持 Windows 10/11 原生任务栏点击切换主窗口（`mouse_battery_app.py`、`floating_widget.py`）**：
  - 通过 Win32 原生样式辅助函数 `_ensure_taskbar_toggle_style()` 为无边框 `BrowserForm` 幂等补齐 `WS_MINIMIZEBOX | WS_SYSMENU`（绝不添加 `WS_CAPTION` / `WS_THICKFRAME` / `WS_BORDER`，保持纯无边框零边框侵入与 Win10/11 圆角无损，且零全局鼠标钩子）；
  - 实现与标准桌面软件一致的任务栏交互：主窗口处于前台且可见时再次点击任务栏图标自动最小化、已最小化时点击恢复并激活、后台仍可见时点击置前而不误最小化；
  - 完整保留「关闭窗口时最小化至托盘」、系统托盘唤出、任务栏右键菜单及右键关闭恢复机制，最小化与恢复过程绝不退出软件、不中断后台电量监控且不重复创建主窗口或监控任务；
  - 同步加固 `apply_window_rounded_corners()` 最小化 `IsIconic` 跳过保护、`minimized`/`restored`/`maximized` 状态与残留清理同步，以及「主窗口先最小化再右键关闭至托盘后由托盘唤出」的 `SW_RESTORE` + 居中恢复边界；全量 40/40 项单元测试与 Windows 11 真实 Edge WebView2 端到端验收全部通过。

---

## BattDock v2.7.1（2026-11-27）— 全适配器通信与电量精度修复、关于页精简与托盘悬浮窗开关

### 无线外设通信稳定性、迈从耳机识别与电量精度修复
- **彻底修复迈从（MCHOSE）无线耳机识别与多集合锁死（`providers/wireless_headsets.py`、`providers/base.py`）**：新增只读 Win32 `output_report_id` 描述符检测，无编号报告自动补前导 `0x00`；多 Vendor 集合改为按 `(vid, pid)` 聚合逐一尝试，杜绝首个无效集合提前锁死；提升读包帧数并过滤全零空包；新增 VID `0x3837 / 0x291D` 迈从耳机受控通用探测（严格排除标准鼠键输入集合 `0x01` 与已知鼠键 PID）。（协议已实现待真机实测）
- **修复多品牌耳机/键鼠通信与常驻句柄释放（协议已实现待实测）**：
  - **Airoha RACE & Alienware AW920H**：发查询帧后优先走只读控制管道 `HidD_GetInputReport(0x07)` 并兼容中断读取；补齐 Audeze Maxwell 有线 PID `0x4B1A`；
  - **JBL / Jabra / Fractal Scape / MOONDROP GM01 Pro / Poly BT600**：统一改为多集合尝试与按真实报表长度定长补齐，Poly BT600 补齐 Hello ACK 握手流程；
  - **Sony PULSE 3D**：改用锁保护常驻只读异步监听句柄，并在设备拔出、读写异常、`WM_DEVICECHANGE` 热插拔、`WM_POWERBROADCAST` 系统休眠唤醒及软件退出时彻底关闭释放；
  - **全量其余适配器加固**：修复 MCHOSE 鼠标、无线键盘（CompX / SONiX / Evision / Semico / K87 V3 / Alienware / URX / 荣元）、HyperX、SteelSeries、Corsair、Logitech G 耳机、ASUS ROG / Sony INZONE 的多集合锁死、空包打断与休眠占位缓存，蓝牙 SetupAPI 兼容 4 字节 `UINT32` 电量值读取；
  - **标准 HID 通用兜底（`providers/standard_hid.py`、`providers/manager.py`）**：放宽固定 VID 屏蔽，改由 `DeviceManager` 按精确 `(vid, pid)` 跳过专用适配器已在线及已登记休眠占位的设备，既覆盖同品牌新款标准 HID 设备又杜绝重复卡片。
- **全适配器电量取整与插值精度修正**：统一 `providers/base.py` 为标准半入整四舍五入；修正 Corsair Bragi 千分比向下截断、HyperX Stinger Core 与 ASUS ROG Strix Go 2.4 电压分段线性插值、Poly BT600 向下整除以及 Razer / `standard_hid` 极低电量 `raw == 1` 被误判为休眠的边界问题；`VGN Dragonfly F2 Pro Max (3554:FB3E)` 经本机实测核验继续原样透传固件原生 `Byte[6]`。

### 关于页精简、一键复制诊断与托盘悬浮窗开关
- **精简「关于软件」页面与更新策略（`ui/settings.html`、`updater.py`、`app_config.py`）**：移除「更新下载线路」与「自定义加速前缀」设置项（后台默认国内高速通道优先并静默回退 GitHub，自动兼容升级旧配置）、移除检查更新时间戳、「GitHub 项目仓库」更新为黑白单色图标 +「项目主页」，底部诊断栏并排新增轻量「复制诊断」按钮（直接复制脱敏 JSON 至剪贴板）。
- **新增托盘「显示桌面悬浮窗」原生勾选菜单（`mouse_battery_app.py`）**：在右键菜单「打开 BattDock」下方、「设置」上方新增原生勾选开关，与设置页实时双向同步并持久化。

---

## BattDock v2.7.0（2026-11-26）— 修复 iKF 与蓝牙耳机漏识别、新增标准 HID 通用电池读取与多品牌耳机/键盘扩展

### 修复 iKF 与 Windows 蓝牙耳机/键盘漏识别
- **重构 Windows 蓝牙 PnP MAC 跨节点聚合（`providers/bluetooth_provider.py`）**：定位并修复包括 **iKF**、漫步者 Edifier、水月雨、Bose、Sony 及蓝牙无线键盘在 Windows 下经常无法识别的根因——Windows 通常将真实型号名与 `IsConnected` 挂在 `DEV_<MAC>` 根节点，而将电量属性挂在 HFP 音频子节点（名称为泛化服务名 `Microsoft Bluetooth Hands-Free Profile Audio Device`）或 BLE `Battery Service` 子节点。新版按 12 位蓝牙 MAC 地址跨节点聚合型号名、在线状态、HFP/A2DP 音频类型与电量，自动过滤离线节点并新增 iKF、漫步者、Keychron、NuPhy、Royal Kludge、Akko、DAREU、MelGeek、Lofree 等 25+ 品牌智能归类。
- **说明（iKF 2.4G 接收器边界）**：若 iKF 2.4G 接收器在 HID 描述符中暴露标准 `Battery Strength (0x06:0x20)` 将自动识别；对仅注册为纯 USB Audio 音频设备而未公开私有 HID 通道的 2.4G 接收器型号（如部分 `0E6A:0110` 方案），建议切换蓝牙模式连接或导出脱敏诊断报告协助适配。

### 新增标准 USB HID 通用电池兜底适配器（`providers/standard_hid.py`）
- **零写操作、免驱读取标准 HID `0x06:0x20` 电量**：通过 Win32 只读 `HidD_GetPreparsedData` / `HidP_GetSpecificValueCaps` / `HidD_GetFeature` 自动发现并读取所有遵循 USB HID Generic Device Controls `Battery Strength (0x06:0x20)` 规范的 2.4G/有线无线耳机、无线键盘与鼠标，自动按报告描述符 `LogicalMin..LogicalMax` 归一化并跳过已有专用适配器的品牌与蓝牙 HID，内置 120 秒节流且绝不伪造 `0%`。

### 新增无线耳机与无线键盘品牌协议支持（协议已实现待实测）
- **新增无线耳机只读协议（`providers/wireless_headsets.py`）**：新增 **Alienware AW920H**（`413C:A515`）、**Poly Voyager (BT600)**（`047F`）、**Jabra Link 380 / Link 390 / Evolve2 65 Flex / Evolve3 75**（`0B0E`）、**Fractal Design Scape**（`36BC`）、**MOONDROP 水月雨 GM01 Pro**（`35D8:0133`）、**Sony PULSE 3D**（`054C:0D5E`，被动只读 `0xB0` 报告）及 **JBL Quantum 520X**（`0ECB:21A7/21A9`）。
- **新增无线键盘只读协议（`providers/wireless_keyboards.py`）**：新增 **荣元（Rongyuan）2.4G 接收器平台**（`Feature 0xF7`，覆盖 Attack Shark / Akko / Royuan / MSI / Trust 等 80+ 无线键盘/双通道接收器 PID）与 **URX Core75**（`36B0:3002`，VIA `08 00 07` 仅严格匹配产品名）。
- **同步更新设置页品牌目录、命名规范与单元测试**：扩展 `providers/device_naming.py` 规范品牌映射与设置页支持设备目录；全量 38 项单元测试全部通过。

---

## BattDock v2.6.1（2026-11-26）— 新增国内多节点更新加速与故障自动切换

### 在线更新加速与稳定性优化
- **内置国内多节点 HTTPS 加速与并发测速择优（`updater.py`）**：针对国内访问 GitHub 下载更新慢或中断的问题，内置 4 个实测可用国内加速节点（`gh-proxy.org`、`gh-proxy.com`、`ghfast.top`、`ghfile.geekertao.top`）；下载前自动并发测速挑选最快健康节点，任一节点超时或中断时无缝切换至下一个备用节点并保留 GitHub 官方直连兜底。
- **支持纯国内免直连检查更新与 SHA-256 校验**：当 `api.github.com` 无法访问或限流时，自动通过国内加速通道读取 `releases/latest/download/update-summary.json` 完成版本检查，并通过多通道拉取 `SHA256SUMS.txt` 强制校验下载包哈希，兼顾下载速度与安装包完整性安全。
- **新增「更新下载线路」设置与实时速率提示**：在「设置 → 关于软件」中新增下载线路选择（`自动优选（国内加速）` / `仅国内加速镜像` / `GitHub 官方直连` / `自定义加速源`），支持用户填写自有 HTTPS 加速前缀；下载进度实时显示当前加速节点与下载速率（如 `MB/s` / `KB/s`）。

---

## BattDock v2.6.0（2026-11-26）— 根治关闭按钮红色悬停残留、大幅扩展无线耳机与无线键盘支持

### 窗口交互 Bug 彻底修复
- **根治主窗口重开后关闭按钮残留红色高亮**：定位 `v2.5.2` 残留根因为 Chromium Blink 在窗口隐藏时保留了旧鼠标坐标，且 2 帧后自动移除重置类导致 `:hover` 立即重新命中 `.win-btn.close`（`#E81123`），同时原 `GetWindow(GW_CHILD)` 未递归触达深层 `Chrome_RenderWidgetHostHWND`。现改用 `:root.ui-await-pointer` 持久屏蔽残留 `:hover`/`:active` 样式（不阻塞点击与键盘 `Tab` 导航），直到重开后 120ms 且收到真实位移超过 3px 的用户 `pointermove` 或 `pointerdown` 才解除，并配合 `EnumChildWindows` 递归向所有 WebView2 子窗口投递 `WM_CANCELMODE` / `WM_MOUSELEAVE`，已在 Edge WebView2 实机验证通过。

### 新增无线键盘只读电量支持（协议已实现待实测）
- **新增多品牌无线键盘适配器（`providers/wireless_keyboards.py`）**：基于 MIT 许可公开只读协议规范独立实现，内置 180 秒在线低打扰节流（避免频繁唤醒休眠键盘，手动刷新立即穿透）：
  - **CompX BY 2.4G**：AULA F75 / F75 Max、MCHOSE G75 / G87 / G98 / K87 / K99 / X75 / Z75 / GX87 / KX75 / UT98 系列、VGN V98 Pro V3 / V87 V2 / N75 V2 / V108、Redragon Horus Pro / V2；
  - **SONiX 2.4G**：Attack Shark X85、EWEADN X87、AJAZZ AK820 Pro / MAX、AULA F87 Pro V2 / F99 MAX、EPOMAKER EA75（对共享 `05AC:024F` 严格限定 Interface 3，绝不误触 QMK/VIA Interface 1）；
  - **Evision 2.4G/有线**：CHERRY MX 3.0S / MX 2.0S / MX 2.0S WL Pro / PIXIU 75、ATK V75X / Z87、VGN S99 / V98 Pro / V98 Pro V2 / N75 Pro / VXE75 / VXE V87、AJAZZ AK992；
  - **Semico / MCHOSE K87 V3 / Alienware / Apple Magic Keyboard**：Attack Shark X98、AJAZZ AK820 Max Plus、MCHOSE K87 V3、Alienware Pro Wireless Gaming Keyboard 及多代 Apple Magic Keyboard（只读 `HidD_GetInputReport(0x90)`）。
- **扩展 Razer & Corsair 无线键盘**：补全 Razer 9 款无线键盘（BlackWidow V3 Mini / V4 Mini / V4 TKL / V4 Low-Profile / V4 Low-Profile TKL HyperSpeed、DeathStalker V2 Pro TKL、Pro Type Ultra / Ergo、Joro）以及 Corsair K70 Core TKL Wireless、MAKR 75 与 K65 Plus / K70 Pro Mini 多 PID。

### 新增无线耳机只读电量支持（协议已实现待实测）
- **新增多品牌无线耳机适配器（`providers/wireless_headsets.py`）**：
  - **Razer 无线耳机**：BlackShark V2 Pro (2020/2023) / V2 HyperSpeed / V3（内置 5 分钟防断连节流）/ V3 X HyperSpeed、Kraken V4 / V4 Pro / Kitty V3 Pro、Barracuda Pro；
  - **Logitech Centurion & ASTRO**：Logitech G Pro X 2 / G Pro X 3 / G522 Lightspeed、ASTRO A50 Gen 4 / A50 Gen 5 / A50 X / A20 X；
  - **JBL / EPOS / Audeze / AKG / Skullcandy / MCHOSE / VGN / FIFINE / Lenovo**：JBL Quantum 350 / 360 / 520 / 610 / 650 / 650X / 810 / 850 / 910 / 950 / 950X Wireless、EPOS H3PRO Hybrid、Audeze Maxwell / Maxwell 2、AKG N9 Hybrid、Skullcandy PLYR / Crusher PLYR 720、MCHOSE X9 / V9 Pro / V9 Pro 2、VGN OMNISOUND、FIFINE HT6、Lenovo Wireless VoIP Headset。
- **升级 Corsair / SteelSeries / HyperX 无线耳机**：正式启用 Corsair Virtuoso / SE / XT / MAX、HS80 RGB / HS80 MAX、Void v2 耳机轮询；补全 SteelSeries Arctis 1 / Pro Wireless / Nova Elite / Nova Pro Omni、Arctis Nova 7 完整 15 PID 与 Nova 3P；补全 HyperX Cloud III S、Cloud Alpha 2、Cloud Flight / Flight S、Cloud Stinger Core (DTS) 与 Cloud II (Kingston)。
- **同步更新设置页支持设备目录与开源合规文档**：新增 36 项自动化单元测试全部通过，所有新增外设严格标明为「协议已实现待实测」，完整保留 VGN Dragonfly F2 Pro Max 已验证通信基线。

---

## BattDock v2.5.2（2026-11-26）— 窗口交互状态与生命周期修复、HID 轮询稳定性优化

### 窗口交互与生命周期修复
- **修复主窗口关闭后残留选中与悬停状态**：主窗口及设置窗口隐藏至托盘或重新唤出前自动清除控件焦点（`activeElement.blur()`）、文本选中、拖拽状态及 Chromium 残留 `:hover`/`:active` 伪类，同时向原生窗口与 WebView2 子窗口投递 `WM_CANCELMODE` / `WM_MOUSELEAVE`，彻底消除重新打开后关闭按钮仍高亮或保留蓝框的现象；完整保留键盘 `Tab` 导航与无障碍支持、窗口居中、设备数据及既有过渡动画。
- **修复任务栏右键关闭或 Alt+F4 后无法重新唤出主窗口**：在窗口生命周期层统一拦截主窗口与设置窗口的 `closing` 事件（覆盖右上角关闭、任务栏右键关闭窗口与 `Alt+F4`）：开启「关闭窗口时最小化至托盘」时安全隐藏而不销毁窗口实例；关闭该设置时走完整退出链路释放 HID/托盘/子窗口资源且不残留后台进程；同步补齐最小化窗口还原、单实例唤出恢复、意外销毁安全重建及后台任务防重复启动保护。

### 外设电量查询与 HID 通信稳定性优化
- **消除高频全量 USB/HID 总线枚举**：`DeviceManager` 改用事件驱动 HID 拓扑缓存（通过轻量 Win32 `WM_DEVICECHANGE` 监听热插拔，仅在启动、插拔、手动刷新、IO 异常恢复或长周期兜底时执行全量 `hid.enumerate(0, 0)`），同时 `VgnBatteryReader` 直接复用共享快照，消除常规 25 秒轮询期间对鼠标接收器与总线设备的重复全量枚举。
- **串行防并发与休眠退避降频**：全链路轮询加锁串行执行，手动刷新与自动刷新/唤醒探测防并发防连点（唤醒探测新增 15 秒冷却）；`VgnBatteryReader` 改用非阻塞缓冲区排空，对已确认休眠的无线鼠标实行阶梯退避（`45s → 90s → 180s`）并在休眠探测时缩减重试轮次，避免高频访问或反复唤醒休眠设备；同步修复 `LogitechHidppProvider` 局部打开异常的潜在句柄泄漏及 `BluetoothBatteryProvider` 重复尝试导入可选 WinRT 依赖的问题。
- **完善轻量本地诊断信息**：在内存环形缓冲区记录轮询起止时间、耗时、是否触发全量扫描及触发原因、超时与重试次数和后台监控任务数并随脱敏诊断报告导出（默认零持续磁盘写入，仅调试模式按需写日志）。

---

## BattDock v2.5.1（2026-11-26）— 彻底消除 Windows 10 窗口圆角外 1px 白色直角框残留

### Bug 修复与交付
- **根治 Windows 10 圆角外 1px 白色直角边框**：排查定位 `pywebview` 在默认 `shadow=True` 下调用 `DwmExtendFrameIntoClientArea(1,1,1,1)` 与 `DWMWA_NCRENDERING_POLICY = DWMNCRP_ENABLED` 导致 Windows 10 DWM 仍在 `SetWindowRgn` 圆角外绘制矩形 1px 白边的问题；现已对 Win10 主窗口与设置窗口关闭 `shadow=is_windows_11()` 并在 `apply_window_rounded_corners()` 中显式关闭 `DWMNCRP_DISABLED` 且清零扩展边距，Windows 11 原生圆角与阴影保持完全不变。
- **同步打包发布**：构建并发布 `BattDock-v2.5.1-Setup.exe`、`BattDock-v2.5.1-Windows-x64-Portable.zip`、`VGNMouseBattery-v2.5.1-win64-UpgradeBridge.zip`、`SHA256SUMS.txt` 与 `update-summary.json`。

---

## BattDock v2.5.0（2026-11-26）— 设备管理重构、Win10 圆角精细修复、紧凑低电量弹窗与最大化自适应

### 设备管理页面重构
- **可折叠设置卡片 + 左侧六点拖拽排序**：取消独立占行的上下排序按钮，改用卡片左侧六点拖拽手柄实现平滑 FLIP 位移交换排序（仅多设备时显示，单设备自动隐藏），排序结果自动保存并实时同步主窗口与悬浮窗显示顺序。
- **与常规设置统一的行式布局**：点击卡片可独立展开/折叠（200ms 平滑高度过渡），展开后依次提供「自定义设备名称」输入框、「在主窗口中显示」开关、「启用电量监控」开关与「提醒阈值（跟随全局设置 / 自定义）」分段选择；自定义模式采用独立的三级数值步进控件（一级黄 / 二级橙 / 三级红），带严格递减校验，彻底移除逗号文本输入框及底层协议名称（如 `vgn_compx`）。

### Windows 10 窗口圆角与设置窗口优化
- **彻底消除 Windows 10 四角像素残留**：修正主窗口与设置窗口在打开、复用、居中、缩放、最大化/还原及 DPI 变化时的 `SetWindowRgn` 重算时机与 `ui_scale` 圆角半径反向补偿，并在 Win10 模式下消除 `body` 与 `.app-shell` 之间的子像素角部缝隙；原生悬浮窗与低电量提醒弹窗同步绘制 1px 抗锯齿圆角外细边。
- **设置窗口最大化自适应布局与标题栏精简**：最大化或宽屏拉伸时右侧设置内容区平滑扩展并居中平衡，消除偏左大面积留白；移除设置窗口顶部标题栏「设置」左侧多余齿轮图标，完整保留返回箭头及左侧导航栏全部图标。

### 低电量提醒弹窗紧凑化
- **内容自适应紧凑尺寸 + 完整标准设备名**：弹窗高度收紧至约 56px，宽度按实际字体与设备名称长度在 250–360px 间自适应（不因固定大宽造成留白，也不整体缩小字体），严格钳制在当前显示器工作区内不遮挡任务栏；优先展示用户自定义名或完整标准型号名，超长营销后缀自动精简并保留品牌/系列/型号，支持悬停查看完整名称；悬浮窗继续保持默认仅品牌名规则。

### 标准 Windows 安装程序
- 随附 `BattDock-v2.5.0-Setup.exe`（Inno Setup 6 简体中文向导），支持自定义任意盘符路径、自动为安装目录配置用户读写权限（保障后续软件内一键自动覆盖更新免弹窗）、防重复安装、桌面/开始菜单快捷方式及 Windows 标准卸载。

---

## BattDock v2.4.0（2026-11-26）— 统一设备图标、悬浮窗精简、Win10 圆角与自动更新全链路修复

### 统一设备类型图标
- **全局黑白实心剪影图标库（`device_icons.py` + `assets/icons/*.svg`）**：参照项目黑白外设参考图重绘 24×24 纯单色实心鼠标、头戴式耳机与紧凑键盘矢量图标（透明背景、浅色主题黑色、深色主题白色，16/20/24px 小尺寸清晰可辨），在主窗口设备卡片、桌面悬浮窗、低电量提醒弹窗、设备管理页与支持设备清单中 100% 统一调用；完整保留设置左侧导航图标、BattDock 主 Logo 与系统托盘动态电池图标。

### 悬浮窗与低电量提醒弹窗优化
- **桌面悬浮窗精简为品牌名展示**：默认采用「实心设备图标 + 品牌名称 + 电量百分比 + 底部平滑进度条」紧凑布局（如 `VGN`、`Logitech`、`Razer`、`SteelSeries`、`HyperX`、`Sony`、`Apple`），消除长型号截断；鼠标悬停显示完整设备名、连接方式与电量状态；同品牌多台同类型设备自动补充型号区分；设置页新增「自定义显示名称」。
- **三级低电量提醒弹窗焕新**：左侧切换为统一黑白实心设备图标（严格单色不随电量变色），两行结构展示分级标题与品牌名；文案与配色严格联动用户阈值——一级黄色「电量偏低 · 剩余 X%」、二级橙色「电量不足 · 剩余 X%」、三级红色「电量紧急 · 剩余 X%」，适配浅色/深色双主题，正式提醒不含任何测试字样。

### Windows 10 圆角与在线更新修复
- **修复 Windows 10 窗口圆角显示**：新增跨版本圆角实现（Win11 沿用原生 DWM 圆角；Win10 22H2 自动采用高 DPI 适配的 `CreateRoundRectRgn + SetWindowRgn` 外轮廓裁剪，最大化自动清除圆角区域、缩放/还原自动重算），覆盖主窗口、设置窗口、悬浮窗与低电量提醒弹窗。
- **修复自动覆盖更新与重启全链路**：定位并修复旧版 `updater.py` 将回滚目录建在 `C:\Temp` 导致非 C 盘（如 `D:\`、`E:\`）执行 `Move-Item` 跨卷失败的根因，改为目标目录同盘回滚 + 退出后 `os._exit(0)` 立即释放 WebView2/CLR 锁 + 重试替换 + 自动重启新版并核验新进程运行 + 清理临时文件。
- **分层更新界面与简明用户摘要**：软件内「关于软件」升级为清晰的版本对比 + 3–5 条简明中文摘要卡片（无原始 Markdown、无源码路径），支持「立即更新」直接执行完整自动升级、「稍后更新」与「查看完整更新日志」（直达对应 Release 页面），实时展示检查/下载/校验/准备安装/重启各阶段进度。

---

## BattDock v2.3.0（2026-11-26）— 品牌升级、黑白 Logo、设备名称与状态规范化

### 品牌升级与视觉焕新
- **正式更名为 BattDock**：集中定义 `brand.py` 品牌常量单一真值来源，统一主窗口标题、设置窗口标题、托盘名称、系统通知来源、桌面悬浮窗标题、Windows AppUserModelID（`BattDock.App`）、EXE 名称（`BattDock.exe`）、Windows 文件版本属性（`ProductName=BattDock`）与卸载/快捷方式脚本。
- **更换全新黑白品牌 Logo**：提取纯黑圆角底 + 纯白耳机/无线波/鼠标高清透明 PNG（`512×512`）及 9 规格多分辨率 Windows ICO（`16 / 20 / 24 / 32 / 40 / 48 / 64 / 128 / 256` px），统一应用于主窗口标题栏、关于软件页面、EXE 嵌入式图标、任务栏、Alt+Tab 及 GitHub 项目主页。
- **保留并优化系统托盘动态电池图标**：系统托盘继续使用随实时电量与三级阈值变化的动态矢量电池，新增状态缓存，仅在电量或设备状态真实变动时重绘，消除冗余资源开销。

### 设备显示规范与关于页优化
- **独立设备名称规范化映射层（`providers/device_naming.py`）**：保留底层原始硬件名称（`raw_name`）供诊断追溯，按精确 VID/PID 与官方型号表规范显示（如 `PRO → Pro`、`SUPERLIGHT → Superlight`、`LIGHTSPEED → Lightspeed`、`DEATHADDER → DeathAdder`、`HYPERSPEED → HyperSpeed`，保留 `VGN / VXE / ATK / ASUS / ROG / JBL / HyperX / SteelSeries / AirPods / WH-1000XM5`，严格区分 `Logitech G Pro 2 Lightspeed` 与 `Logitech G Pro X Superlight 2`）；同步规范支持设备清单，长名称支持单行省略与鼠标悬停完整展示。
- **设备副标题与状态统一**：副标题仅展示简洁中文连接方式（`2.4GHz 无线连接` / `蓝牙连接` / `USB 有线连接` / `无线连接`）及必要特殊状态（`休眠中` / `充电中` / `已充满` / `未连接`），不再展示 `LIGHTSPEED` / `HyperSpeed` 等品牌技术词，正常连接不重复显示「已连接」；未知/休眠电量统一显示 `—`，绝不伪造 `0%`。
- **关于软件页面完善**：顶部精简为黑白 Logo + `BattDock` + 动态版本号（无作者与冗余描述），保留 GitHub 仓库直达、在线检查更新、支持设备清单、开源许可与脱敏诊断导出。

### 在线更新完善与旧版本无缝升级兼容
- **在线更新增强（`updater.py`）**：严格过滤草稿与预发布版（仅识别稳定正式版），仅允许 HTTPS 下载，支持 `SHA256SUMS.txt` 完整性校验、覆盖失败自动回滚及防高频请求冷却；绝不误删用户目录中的无关文件。
- **旧版 `VGNMouseBattery` 平滑迁移**：
  - 首次启动自动从 `%LOCALAPPDATA%\VGNMouseBattery\config.json` 无损迁移配置至 `%LOCALAPPDATA%\BattDock\config.json`；
  - 自动迁移开机自启注册表项并清理旧键，双互斥量防止新旧版本同时运行；
  - Release 随附旧版 `v2.2.0` 升级桥接包（`VGNMouseBattery-v2.3.0-win64-UpgradeBridge.zip`），旧版一键更新后自动切换为纯 `BattDock.exe` 并清理桥接残留。

---

## v2.2.0（2026-11-26）— GitHub 公开开源与内置一键在线更新

### 新增功能
- **在线检查更新与 Windows 一键覆盖升级（`updater.py`）**：
  - 零第三方依赖接入 GitHub Releases 最新版本检测，支持「启动时自动检查更新」开关（启动 12 秒后后台静默检查，不拖慢启动与不打扰使用）以及「关于软件」/ 托盘右键手动检查更新；
  - 主窗口底栏在发现新版时自动浮现轻量 `发现新版 vX.Y.Z` 胶囊，一键直达关于页更新面板；
  - 打包版支持一键流式下载 `.zip` 更新包（实时显示下载进度条与 MB 进度，支持随时取消）、ZIP CRC 完整性与防路径遍历（Zip Slip）安全校验，并通过 UTF-8 BOM 隐藏 PowerShell 脚本在进程退出后自动替换程序并重启，完整保留用户配置（`%LOCALAPPDATA%\VGNMouseBattery\config.json`）与 `卸载程序.bat`。
- **公开 GitHub 开源仓库**：仓库 `edwin99701/wireless-peripheral-battery-monitor` 正式公开，「关于软件」页新增一键打开线上仓库与 Release 下载页入口。

---

## v2.1.0（2026-11-26）— 现代化双窗口 UI 重构、桌面悬浮窗与 Win10/11 全兼容升级

### UI 重构与体验升级
- **统一现代化桌面设计体系（`ui/common.css`）**：重构为浅灰白 / 深色 / 跟随系统双主题界面，支持界面缩放（90%–125%）、电量状态配色方案、列表密度、进度条/图标显示开关；不再依赖 Windows 11 专属 Mica / Acrylic，原生兼容 Windows 10 22H2 x64 及 Windows 11（Win11 上能力检测式启用圆角并自动降级）。
- **全新主窗口（`ui/index.html`，默认 `760×480` 可调整大小）**：
  - 简洁标题栏（蓝底软件图标 + 「外设电量」 + 设置/最小化/最大化/关闭，支持拖拽与双击最大化）；
  - 动态多设备列表卡片：支持标准鼠标/耳机/键盘卡片、低电量/紧急电量柔和暖色高亮卡片、多电池耳塞（AirPods / Sony INZONE Buds / ROG Cetra）左耳/右耳/充电盒三列组合卡片、以及无设备空状态页面；
  - 底部状态栏显示最近更新时间、自动监控状态指示与带旋转反馈的手动刷新按钮。
- **全新独立设置窗口（`ui/settings.html`，默认 `840×742`）**：
  - 左侧 6 大分类导航（常规设置 / 设备管理 / 电量提醒 / 外观设置 / 悬浮窗 / 关于软件）+ 右侧分组卡片布局，所有修改自动保存并即时同步至主窗口、托盘与悬浮窗；
  - **设备管理**：支持单台设备自定义重命名、主列表隐藏/恢复、启用/暂停监控、上移/下移排序、独立提醒阈值覆盖及兼容验证状态显示；
  - **电量提醒**：支持总开关、可自定义数值的一/二/三级阈值（默认 `30% / 20% / 10%`）与紧凑步进器、自定义提醒阈值增删、弹窗通知、Windows 系统通知、提示音选择与试听、以及可配置防重复/重复提醒间隔；
  - **关于软件**：展示版本号 `v2.1.0`、作者 `Ed`、内嵌文档阅读器（支持设备清单/第三方许可说明）与一键诊断报告导出。
- **新增轻量桌面悬浮窗（`floating_widget.py`）**：基于原生 WinForms 实现（零额外 WebView2 内存开销），支持启用开关、置顶、45%–100% 透明度、小/中/大尺寸、四角预设与自定义拖拽、指定显示设备、位置锁定及双击唤起主窗口。
- **GitHub 发布准备**：新增可重复一键测试与构建脚本 `build_release.ps1`，完善 `.gitignore` 与持久化上下文文档体系。

### 交互与细节修复（v2.1.1 增量优化）
- **主窗口与设置窗口无闪烁居中定位**：启动主窗口与从系统托盘重新打开主窗口时，按当前显示器可用工作区精确居中（实测偏移 `(0, 0)`），兼容多显示器与多档 DPI 缩放并严格防止超出边界或被任务栏遮挡；打开设置窗口时以主窗口为中心居中对齐且首帧零闪跳（不影响桌面悬浮窗用户自定义位置）。
- **设置窗口默认页修复**：打开或关闭后重新打开设置窗口，始终默认进入「常规设置」页并同步高亮左侧对应导航项；修复历史配置 `poll_interval_sec=30` 时检测间隔下拉框空白的问题。
- **关于软件页面精简**：删除作者与软件描述文字，仅保留软件图标、「外设电量监控」与动态读取的「版本 v2.1.0」，优化顶部垂直对齐与间距，浅色/深色主题视觉一致。
- **彻底修复启动与打开设置闪烁**：采用 WinForms `Opacity=0` 预渲染 + 主题匹配 `background_color` + 前端双 `requestAnimationFrame` 就绪后原子显现（`Opacity 0 -> 1`），并改为设置窗口关闭时隐藏复用实例；15ms 逐帧实测主窗口启动与设置窗口首次/二次打开可见帧跳变均为 `0` 次，二次打开设置耗时仅 `23ms`。
- **支持设备清单重构为设置内独立子页面**：取消大尺寸遮罩弹窗，改为设置窗口右侧独立子页面（支持 220ms 横向滑入与反向返回）；拆分为 14 个独立可折叠品牌列表（默认折叠、搜索自动展开、按全部/鼠标/耳机/键盘筛选），统一中性色与细边框，隐藏面向用户的测试状态标签（底层数据库、诊断与文档完整保留），底部注明「实际兼容性可能因设备固件及连接方式而异。」。
- **全局轻量交互动效体系**：统一 Ease-Out / Ease-In-Out 缓动（无弹簧回弹/呼吸灯），落地主窗口 180ms 淡入、设置窗 220ms 淡入+8px 轻位移、分类切换 180ms+6px、子页 220ms 横向滑入/返回、品牌手风琴 200ms 高度+箭头旋转、导航 150ms、按钮 120ms/100ms、开关 150ms、自绘深浅一致下拉菜单 150ms、主界面增量复用的 350ms 电量条与 200ms 状态色过渡、低电量弹窗 220ms 滑入/140ms 淡出；外观设置新增「界面动画」开关并自动遵循 Windows 系统动画偏好。
- **品牌图标升级与设置页精简**：
  - 设置窗口各分类右侧页面标题移除冗余大图标，仅保留左侧导航栏简洁小图标；
  - 更换全新蓝色圆角无线耳机+鼠标品牌 Logo（透明背景 `assets/app_logo.png` 与多分辨率 `assets/app_icon.ico`），同步应用于程序 EXE/文件夹图标、主窗口标题栏及「关于软件」页面；
  - 系统托盘继续沿用动态矢量电池图标，并随当前设备实时电量与三级低电量阈值动态改变电量条填充与配色。
- **GitHub 私有仓库发布**：新增标准 `LICENSE`（MIT），完成脚本与文档本地路径脱敏，发布至 GitHub 私有仓库。

---

## v2.0.0（2026-11-26）— 通用多品牌无线外设电量监控升级

### 新增功能
- **模块化多品牌适配器架构（`providers/`）**：新增 `DeviceManager` 统一设备管理层与 8 大独立协议适配器，新增品牌无需修改 UI 或其他品牌协议。
- **第一阶段主流外设协议实现**：
  - **Logitech 罗技**：HID++ 2.0（`0x1004`/`0x1000`/`0x1001`/`0x1F20` + `0x0005` 设备名称查询），支持 Unifying / Bolt / Lightspeed 接收器多槽位（1–6）、有线直连以及 G533/G535/G633/G635/G733/G933/G935/G PRO X 无线耳机。
  - **Razer 雷蛇**：91 字节只读 Feature Report（含严格 `feature_length == 91` 保护与 XOR CRC 校验），支持主流无线鼠标与无线键盘。
  - **SteelSeries 赛睿**：支持 Aerox 3/5/9、Aerox 3 Gen 2、Prime、Rival 3/650 鼠标及 Arctis 7/7+/9/Nova 5/Nova 7/Nova Pro/GameBuds 无线耳机。
  - **Corsair 海盗船**：支持 SLIPSTREAM Bragi 鼠标/键盘与 Void/HS70 无线耳机。
  - **HyperX**：支持 Cloud Alpha/II/III/II Core/Stinger 2 无线耳机及 Pulsefire Haste 2/Haste/Dart 无线鼠标。
- **第二阶段扩展品牌与蓝牙协议实现**：
  - **ASUS ROG / TUF**：支持主流 ROG/TUF 鼠标、键盘、ROG Omni / SpeedNova 8K 接收器配对表查询，以及 ROG Pelta / Delta II / Cetra SpeedNova / Cetra Open / Strix Go 2.4 耳机。
  - **Sony 索尼**：支持 Sony INZONE H5、INZONE H9 II、INZONE Buds（含左/右/盒独立电量解析）。
  - **Apple AirPods / Beats & 标准蓝牙**：实现 Windows SetupAPI 只读蓝牙电量读取（无蓝牙硬件时静默返回零报错），以及 Apple Continuity BLE 广播报文解析（左耳、右耳、充电盒独立电量与充电状态）。
  - **国产品牌扩展**：在保留原版 `VGN Dragonfly F2 Pro Max` 协议零修改的前提下，扩展支持 VXE、ATK、CompX 通用方案、MCHOSE（Feature Report `0x11` XOR-0xFF）与 Rapoo 安全识别。
- **多设备主界面与分体式耳机展示**：
  - 检测到 `>= 2` 台外设时自动显示多设备切换胶囊条；单设备时保持极简视图。
  - 支持分体式耳塞（AirPods / Sony INZONE Buds / ROG Cetra）的**左耳 / 右耳 / 充电盒**三列独立电量与充电状态显示。
  - 完整区分**在线 / 充电中 / 已充满 / 休眠中 / 未知未响应**，离线或未知状态严禁伪造 `0%`。
- **每设备独立三级低电量提醒**：
  - 默认启用 `30%`、`20%`、`10%` 三级提醒，每台设备独立持久化配置。
  - 引入滞回防抖（回升 `+5%` 或充电重置），同一周期跨多级时仅弹出最紧急档位，杜绝重复弹窗轰炸。
- **设备诊断报告导出**：支持从主界面底部与托盘右键菜单一键导出脱敏 JSON 诊断报告。
- **自动化测试体系**：新增 `tests/test_providers.py`，包含 21 项单元测试，全面覆盖全部品牌协议报文解析、去重逻辑、防伪造 0% 与三级防抖状态机。
- **持久化项目上下文管理**：建立 `AGENTS.md`、[技术架构文档](docs/PROJECT_CONTEXT.md)与[开发进度看板](docs/PROGRESS.md)，并与 `CHANGELOG.md`、`SUPPORTED_DEVICES.md` 联动，支持跨会话/压缩后无损续接。

### 保留与兼容
- **VGN Dragonfly F2 Pro Max（`3554:FB3E`）零破坏兼容**：保留 `vgn_battery.py` 原有协议实现并在本机真实硬件上完成回归验证。
- 保留 Windows 11 原生 Acrylic 毛玻璃主窗口、开机 `--background` 静默驻留托盘、固定/解锁位置切换、托盘右键「测试低电量弹窗」及原生 WinForms 5 秒不抢焦点最高置顶提醒弹窗。

---

## v1.x（历史阶段 — VGN 单设备版）
- 完成 VGN Dragonfly F2 Pro Max 17 字节 HID 协议逆向验证与实时电量/电压监控。
- 实现 Windows 11 原生 DWM Acrylic 液态玻璃主窗口与透明矢量电池托盘图标。
- 实现右下角固定定位、开机 `--background` 静默启动、WinForms 5 秒不抢焦点最高置顶低电量迷你弹窗及独立 PyInstaller 打包与卸载脚本。
