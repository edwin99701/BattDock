# PROGRESS.md — BattDock 项目真实开发进度看板

> 最后更新：2026-12-07
>
> 正式版本基线：**BattDock v3.1.1**（当前测试开发分支：`feat/v320-i18n-ui-and-taskbar` @ `v3.2.0-test.4`）

---

## 一、当前版本与分支概览

| 项目 | 当前实况 |
| :--- | :--- |
| 本次正式版本 | **BattDock v3.1.1**（Tag `v3.1.1`，`master` 未改动） |
| 开发测试分支 | `feat/v320-i18n-ui-and-taskbar`（已生成 `v3.2.0-test.4` 便携测试包，待实机测试批准） |
| 主分支状态 | `master` 已合入 `origin/feat/v310-device-coverage` 与 `feat/v311-updater-and-polish` 全部改动，完成正式构建与发布 |
| 关键历史版本演进 | `v2.0.0` 多品牌底层 → `v2.3.0` BattDock 品牌升级 → `v2.4.0` 统一黑白图标与同盘回滚更新 → `v2.5.0` 设备拖拽与安装包 → `v2.5.1` Win10 圆角去白框 → `v2.5.2` 生命周期与 HID 缓存 → `v2.6.0` 无线键鼠耳机大扩展 → `v2.6.1` 国内更新加速 → `v2.7.0` 蓝牙 MAC 聚合与标准 HID → `v2.7.1` 全适配器精度加固与托盘悬浮窗开关 → `v2.7.2` 任务栏点击切换 → `v2.7.3` 原生 Win32 托盘控制器与核心回归门禁 → `v2.7.4` 游戏场景防白屏/防抢焦点加固与低电量提醒独立最高置顶 → `v2.7.5` 电量读取准确性专项修复、充电快速响应与全局字体优化 → `v2.7.6` 系统托盘极简动态电池图标重绘与悬停紧凑电量浮层 → `v2.7.7` 原生托盘电池重绘与多设备悬浮窗 → `v2.7.8` 鼠标准闲置保留 → `v2.7.9` 在线更新选路与防重复安装 → `v2.8.0` Win10 稳定性加固、悬浮窗左右贴边胶囊、在线更新提速与 28 款外设协议扩充 → `v3.0.0` 微软原生 Fluent 单窗口极简设计、后台常驻内存瘦身（~10 MB）、自定义外设图标、托盘三样式与 430+ 外设适配 → `v3.1.0` 可选任务栏常显电量条、双模自动合卡、休眠全端保电量、充电免动鼠标快速识别、单设备三级独立开关同步与在线更新零残留清理 → `v3.1.1` 478 项外设覆盖（789 VID:PID）、跨节点单流断点续传更新引擎（2.5s 竞速/高进度防误断/秒级取消）、三段式右键菜单与更新图标精修 |
| 回滚基线分支 | `backup/v2.7.0-baseline`（`8ce3fdb`，`master` 的直接祖先） |

---

## 二、最近完成的工作与 Bug 修复

- **BattDock v3.2.0-test.4 汽水音乐任务栏挂件底边溢出兼容修复（分支 `feat/v320-i18n-ui-and-taskbar`，2026-12-07，待实测）**：
  - **垂直交集 + `owner == Shell_TrayWnd` 精准判定（`taskbar_strip.py`、`tests/test_taskbar_strip.py`）**：根据本机实测抓包数据（`Shell_TrayWnd` `48px` vs 汽水音乐 `SodaMusic.exe` 播控条 `1190..1578, 1036..1100` 总高 `64px` 且 `owner=Shell_TrayWnd`），将顶层任务栏挂件垂直接触判定改为「与任务栏垂直交集 `>= 50%` 任务栏高且总高 `<= 2.0×` 任务栏高，并对 `owner == taskbar_hwnd` 挂件放行」，同步更新粗筛与 `WinEventHook` 过滤条件及 `exclude_hwnd` 双重排除自身窗口，使电量条精准左移贴齐 `1184`（汽水音乐 `1190` 左侧留 `6px`，含 `♡` 零重叠），并补充真实几何回归单测。

- **BattDock v3.2.0-test.3 任务栏第三方挂件避让与丝滑滑位升级（分支 `feat/v320-i18n-ui-and-taskbar`，2026-12-07，待实测）**：
  - **托盘左侧第三方任务栏占位精准探测（`taskbar_strip.py`）**：新增可单测纯函数 `extract_third_party_taskbar_obstacles()` 与 `DWMWA_EXTENDED_FRAME_BOUNDS` 可见边界采集，双通道扫描 `Shell_TrayWnd` 内部可见第三方子窗（如 TrafficMonitor 任务栏模式）与顶层任务栏贴靠窗（如汽水音乐迷你播控条），严格排除 `ReBarWindow32`/`MSTaskSwWClass`/`MSTaskListWClass`/`Start`/`TrayButton` 等原生控件及 BattDock 自身、桌面窗与全屏/隐形窗；命中时右边界紧贴占位窗左侧留 6px 间距，占位消失自动复位紧贴 `TrayNotifyWnd` 左侧，并按左侧真实剩余宽度动态限流设备数（4→3→2→1）。
  - **<200ms 瞬时响应 + 140ms 纯坐标 Ease-Out 滑位（`taskbar_strip.py`）**：守护检测提速至 180ms 极速比对第三方占位变化，并叠加 Win32 `SetWinEventHook`（`EVENT_OBJECT_SHOW` / `HIDE` / `LOCATIONCHANGE` + 25ms 防抖，关闭自动 `UnhookWinEvent`）；内容尺寸未变且目标 `|Δx| > 4px` 时，以 `SetWindowPos(..., SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)` 执行 140ms Cubic Ease-Out 平滑位移插值，零重建零重绘零闪烁。

- **BattDock v3.2.0-test.2 专项修复与独立测试包构建（分支 `feat/v320-i18n-ui-and-taskbar`，2026-12-06，待实测）**：
  - **根治 i18n 原始键名泄露与中英混杂（`i18n.py`、`ui/index.html`、`mouse_battery_app.py`、`floating_widget.py`、`tests/test_v320_features.py`）**：补齐并统一 `about.*` / `upd.*` / `flt.*` / `lic.role_*` / `manual.*` / `status.*` 等全部 31 处失配键与缺失键；清零前端 JS 残留硬编码中文（含开源许可说明、支持设备清单计数与连接方式、提示音/重复提醒/缩放下拉默认值、手动识别提示等）及主程序/悬浮窗残余中文提示；新增全自动 i18n 完整性单测（扫描全仓 HTML/JS/Python 引用键，断言 100% 存在于 `zh-CN` 与 `en-US` 且键集合一致、JS 零硬编码中文残留）。
  - **单独替换 `mouse` 内置图标（`device_icons.py`、`assets/icons/mouse.svg`、`ui/index.html`）**：仅将 `mouse` 图标升级为无收腰对称圆角胶囊轮廓（`x=6..18, y=2.5..21.5, r=6`）+ 居中竖向圆角滚轮镂空（`x=11..13, y=6..10.2, r=1`，无顶部中缝），前后端与 PIL 超采样同源，其余 5 款内置图标保持原样不变。
  - **VGN F2 Pro Max 有线充电自动愈合重枚举与抗插线瞬时虚高历史记录（`vgn_battery.py`、`providers/manager.py`、`mouse_battery_app.py`、`battery_history.py`）**：`VgnBatteryReader` 保留同逻辑组兄弟通道兜底并在 `io_error`/有线切换/充电读空时触发定向无感自愈重枚举；`DeviceManager.poll()` 同轮遇专用 HID 失联或 I/O 错误立即自愈重扫一次；热插拔新增 2.0s USB 枚举稳定兜底复检；`BatteryHistoryStore` 新增插线 180s 电压虚高防护与拔线后 120s 真实电量回落修正窗口，防止短时插线虚高（如 60% 跳 95% 后回落 64%）污染「上次充电至 XX%」。

- **BattDock v3.2.0-test.1 开发与独立测试包构建（分支 `feat/v320-i18n-ui-and-taskbar`，2026-12-05，待实测）**：
  - **中英双语 i18n（`i18n.py`、`app_config.py`、`mouse_battery_app.py`、`ui/index.html`、`tray_hover_popup.py`、`floating_widget.py`）**：新增 `language` 配置项（默认 `system` 自动检测 Windows UI 语言），全面覆盖主窗口、6 大设置页、右键菜单、悬停浮层、桌面悬浮窗与低电量提醒弹窗（硬件型号名、百分比与单位保持通用）。
  - **严格任务栏电量条/托盘互斥与真实 `Shell_TrayWnd` Z-Order 全屏遮挡判定（`taskbar_strip.py`、`tray_icon.py`、`mouse_battery_app.py`）**：开启任务栏常显电量条期间（含全屏避让与空间受限时）系统托盘图标始终抑制，仅在关闭开关时恢复；结合 Z-Order 栈精确识别全屏游戏按 Win 键呼出任务栏/开始菜单与全屏游戏上方小窗播放器点击前景两种真实遮挡状态。
  - **浅色主题视觉分层与无拖拽 3 按钮设备排序（`ui/common.css`、`ui/index.html`、`app_config.py`、`mouse_battery_app.py`）**：主画布 `#F0F2F5`、侧栏 `#E8ECF1` 与 1px 分割线、纯白卡片 `#FFFFFF`（柔和边界与轻量投影）、去除设备管理页嵌套外层白框；彻底移除拖拽手柄并替换为页眉 `排序`（自定义 / 低电量优先）下拉 + 展开卡片底部 `显示顺序`（`置顶 / 上移 / 下移`）三按钮，多端同步。
  - **7 天轻量电量历史与纯原生 `<svg>` 阶梯折线图（`battery_history.py`、`mouse_battery_app.py`、`ui/index.html`）**：按双模统一 `canonical_id` 归档，仅状态/电量变化或 1 小时心跳落盘、休眠断连记录单次断点标记（绝不伪造 `0%`），自动捕获插线充满/结束及离线净涨 >= 15% 的最近充电记录；主窗口卡片默认折叠、仅悬停浮现浅展开箭头，手风琴展开呈现 24 小时 / 7 天原生 SVG 阶梯折线图、悬停 Tooltip 与自适应历史充电标题。
  - **6 大内置黑白实心外设图标升级（`device_icons.py`、`assets/icons/*.svg`、`ui/index.html`）**：升级微收腰流线无线鼠标（去通天中缝+圆角滚轮镂空）、单层实心机械键盘（去双层套框）等 6 款统一实心极简图标。

- **源码 / 构建脚本彻底收拢与主页截图更新（分支 `refactor/v311-layout-and-tight-screenshots`）**。应用源码与运行时资源统一迁入 `src/battdock/`，构建、测试、安装器与启动器迁入 `tools/`；根目录仅保留 14 项入口文件与目录。同步修正包内相对导入、PyInstaller 入口/打包参数、Inno Setup、测试路径与文档链接，并用 6 张纯界面截图替换主页旧图。

- **v3.1.1 项目主页整理**。精简中英文 README，使用 [v3.1.1 正式版实机截图](screenshots/v3.1.1/)。维护资料归入 `docs/`，源码入口使用 [启动BattDock.vbs](../tools/启动BattDock.vbs)。[第三方许可](../THIRD_PARTY_LICENSES.md)仍由根目录供程序和打包读取。

- **BattDock v3.1.1 正式发布（2026-12-03）**：
  - **外设支持扩充至 478 项 / 789 个独立 VID:PID（[providers/](../src/battdock/providers/)、[SUPPORTED_DEVICES.md](../SUPPORTED_DEVICES.md)、[ui/supported_devices.json](../src/battdock/ui/supported_devices.json)）**：合入 RK R98Pro V2、RK MG6 Pro、Ninjutso Sora V3、CROCIRIS X7、Darmoshark N5、Waizowl OGM 8K、Motospeed X6、Vancer Akitsu 系列及此前增补外设，覆盖 72 个品牌分组、478 个条目与 789 个独立 VID:PID（新增条目均为协议已实现，待真机验证）。
  - **在线更新引擎跨节点断点续传与秒级取消（[updater.py](../src/battdock/updater.py)、[mouse_battery_app.py](../src/battdock/mouse_battery_app.py)、[ui/index.html](../src/battdock/ui/index.html)）**：单流写入统一 `.part` 文件并跨节点 `Range` 续传不回零；并发测速总耗时严格封顶 `2.5s` 且 GitHub 直连与国内镜像平等竞速；连接 `3s` / 停滞 `4s` 及 `< 85%` 持续 `6s < 80 KB/s` 无感切源；前端展示 `% · 速率` 与「浏览器下载」兜底，取消下载即时强关活跃连接并显示「正在取消…」。
  - **三段式右键菜单与 UI 精修（[mouse_battery_app.py](../src/battdock/mouse_battery_app.py)、[ui/index.html](../src/battdock/ui/index.html)）**：托盘与任务栏电量条共用三段式右键菜单并新增「任务栏常显电量条」勾选开关（正式版隐藏「测试低电量弹窗」）；统一更新图标为细线圆形箭头，外观设置隐藏冗余的「托盘悬停显示电量」开关并移除冗余更新文案套话。
  - **可选任务栏常显电量条（[taskbar_strip.py](../src/battdock/taskbar_strip.py)、[device_icons.py](../src/battdock/device_icons.py)）**：纯透明无底框与 4x 超采样柔和悬停微底色、全端一致精致修长实心图标（含 16×16 清晰键盘图标与原色圆角自定义头像）+ 2x 超采样 SemiBold 百分比与绿色充电小闪电；开启自动隐藏重复托盘图标并在关闭/避让时先恢复托盘实现零空档「秒回填」（`40–420ms` 快速贴齐 + 380ms 通知区变化监测）；双通道检测并避让 QQ 音乐任务栏模式 / 任务栏歌词 / DeskBand 等第三方任务栏插件，点击 `^` 托盘箭头后 380ms 内自动浮回上方，遵循 Direct3D 全屏自动隐藏与退出零句柄泄漏。
  - **双模合卡、全端休眠保电量与充电免动鼠标识别（[providers/manager.py](../src/battdock/providers/manager.py)、[vgn_battery.py](../src/battdock/vgn_battery.py)、[providers/bluetooth_provider.py](../src/battdock/providers/bluetooth_provider.py)）**：同一外设有线 + 2.4G 自动合卡并继承偏好；VGN 2.4G 静止无应答归类为正常休眠且全端持续保留上次有效电量；插线/电源变化清零退避且无线休眠最大探测上限缩短至 `45s`；过滤从未读到电量的插电蓝牙音箱，四重硬件识别蓝牙键盘（CoD / 子节点提示 / 蓝牙 HID Usage / 型号词）。
  - **紧凑悬停浮层、单设备三级开关同步与提醒隔离（[tray_hover_popup.py](../src/battdock/tray_hover_popup.py)、[app_config.py](../src/battdock/app_config.py)、[ui/index.html](../src/battdock/ui/index.html)）**：悬停浮层紧凑单行重构；设备管理「独立提醒阈值 → 自定义」全面同步「电量提醒」页文案、Fluent 下拉选项与每级独立开关，并补齐全局页三级开关实现；正式版自动隐藏测试提醒入口且测试状态严格隔离。
  - **在线更新全覆盖零残留与启动自愈扫尾（[updater.py](../src/battdock/updater.py)、[mouse_battery_app.py](../src/battdock/mouse_battery_app.py)）**：升级成功、失败回滚或取消后 100% 清理临时压缩包、分片、解压目录、脚本与回滚目录；新版启动后执行严格白名单扫尾清理中断遗留目录与旧版 `VGNMouseBattery.lnk`，绝不触碰用户配置与自定义图标。

- **BattDock v3.0.0 正式发布（2026-12-02）**：
  - **单窗口双视图 Fluent 极简 UI**：合并设置窗口至单一无边框直角窗口（`800×520`），采用 WinUI 3 弹性蓝色导航条、一屏设置布局、全端无衬线等宽对齐数字、统一三级阈值下拉框、精简手动识别面板及无按钮极简低电量弹窗，主页面与弹窗自动裁剪冗余名称后缀。
  - **后台常驻内存无损瘦身**：原生文件选框通过 `BattDock.exe --pick-icon-dialog` 短命子进程隔离（零 Shell/网盘 DLL 滞留）；支持设备清单外置 `ui/supported_devices.json` 按需懒加载与释放；隐藏至托盘 3 秒及静默启动完成后清理缓存并修剪工作集（实测 Win11 后台主进程 Working Set 由 `113.32 MB` 降至 `10.01 MB`）。
  - **自定义图标、蓝牙音箱与托盘三样式**：新增 `earbuds.svg` / `speaker.svg`，支持 6 种内置图标与本地图片裁切上传；托盘支持「横向电池 / 竖向电池 / 纯数字」三种样式切换。
  - **外设适配扩充与代码清单双向对齐**：集成 133 个 HID VID:PID 主动只读查询、Barracuda X (2022) YS-Tech、AirPods 5 / Powerbeats Fit、AULA / Lofree / WEIKAV / VGN / MCHOSE / Logitech G915 USB 等无线键盘鼠标及蓝牙音箱自动识别，并通过 `$env:PYTHONPATH="src"; python -m battdock.providers.supported_devices` 双向同步文档与前端清单（60 品牌 / 449 项匹配条目）。
- **BattDock v2.8.0 正式发布（2026-12-01）**：
  - 在线更新下载引擎：刷新国内加速镜像池、真实分片带宽测速排序、纯标准库 4 线程 `Range` 并发分片下载（不支持自动退回单流）与连续 5 秒低于 `150 KB/s` 低速熔断切源；
  - 窗口隔离与悬浮窗体验：根治 Win10 同名资源管理器标题栏被误伤问题，新增悬浮窗左右贴边自动隐藏（无大灰框极细液面胶囊条、移入滑出、开关即时吸附与原位恢复）并保持重复拖动防卡死与全屏避让；
  - 设备发现与协议融合：落地五态状态机、虚拟 HID 过滤、Win10 拓扑归组、手动识别、设置页拖拽排序重构、手柄图标与 XInput 去重，并完整合入三轮 28 项只读/零写入外设协议扩充（新增型号自动化单测全部通过，待实体外设逐一复核）。
- **在线更新（`v2.7.9`）**。按更新包样本的实际吞吐选路，持续低速且备用线路预计能明显节省时间时切换。用户在 `test.3` 下载完整正式便携包用时 142 秒并通过 SHA-256 校验。`test.4` 防止更新请求并发启动及后台检查结果重置下载状态，用户实测通过并批准正式发布。
- **鼠标闲置时的托盘电量（`v2.7.8`）**。鼠标仍在场时，托盘从首次读取失败起保留上次电量 10 分钟，并注明数据来源。检测到断连或收到新读数时即时更新。用户实测 `v2.7.8-test.10`，确认鼠标闲置后未再快速变灰，并批准正式发布。
- 日常测试构建与 QA 采用 [受管理测试入口](TEST_ARTIFACTS.md)，成功回收临时目录并保留最近两次成功打包，失败保留最近三次完整现场。

### 1. BattDock v2.7.7 原生托盘电池重绘、按需悬停状态、多设备桌面悬浮窗与主页面状态动效
- **原生托盘动态电池重绘（`floating_widget.py`、`tray_icon.py`）**：按任务栏物理像素重绘细浅描边（浅色任务栏增加细灰外缘）、圆润独立正极与真实有效电量从左至右实心线性剪裁填充；充电态采用微调拉高的白边黑色中央闪电，未知/离线使用灰色；Explorer `WM_TASKBARCREATED` 重建后自动复查任务栏主题与 DPI。
- **按需托盘悬停浮层与快照同步（`tray_hover_popup.py`、`tray_icon.py`）**：托盘图标与可见悬停浮层共享同一设备快照与有效电量判断；普通设备行显示统一黑白实心图标、完整名称（别名优先）和右对齐百分比（保留三级预警色），充电/已充满/休眠/离线/未知/过期等特殊状态按需增显一行状态文字；多设备按行内容动态计高，修复进入浮层后共享 Win32 坐标类型冲突。
- **多设备桌面悬浮窗视觉统一（`floating_widget.py`）**：单表面双缓冲紧凑行距与固定电量列，保留单设备及多设备与对齐设备名的圆角进度条，按任务栏工作区 DPI 计算窗口尺寸。
- **主页面充电标识对齐与轻柔呼吸动效（`ui/index.html`、`ui/common.css`）**：主页面充电闪电与状态文字、百分比垂直居中对齐，分体耳机充电标识统一闪电图形；自动监控开启时底部绿点轻柔呼吸、充电闪电同步呼吸，暂停/充满/隐藏/关闭界面动画/系统减少动画时保持静态。
- **发布构建安全升级（`tools/build_release.ps1`、`tools/installer/BattDock.iss`）**：移除构建脚本递归删除命令，改用全新独立构建与产物目录，完整保留全部历史正式资产。

### 2. BattDock v2.7.6 系统托盘动态电池图标重构与悬停紧凑电量浮层
- **极简线条动态电池托盘图标**：保留原生 Win32 `TrayIconController` 与 `uID=0` 置顶兼容，重绘透明底极简横向圆角电池图标，自适应 Windows 10/11 浅/深色任务栏（`SystemUsesLightTheme`）与当前任务栏 DPI 小图标尺寸（16/20/24/28/32px）。
- **紧凑托盘悬停电量浮层（`tray_hover_popup.py`）**：悬停 `300ms` 淡入显示、移开 `200ms` 自动收起、快速划过零闪烁；独立非激活双缓冲工具窗（`WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED`），遵循 Direct3D 独占全屏避让，Win11 原生 `DWMWCP_ROUND` + `DWMWA_BORDER_COLOR`，Win10 `DWMNCRP_DISABLED` + `CreateRoundRectRgn` + 1px 抗锯齿圆角细边；外观设置新增「悬停显示设备电量」开关（默认开启，关闭恢复原生 Tooltip），零新增 HID 轮询线程。

### 3. BattDock v2.7.5 电量准确性专项修复、充电响应优化与全局字体升级
- **电量真实性与统一缓存语义**：为 `DeviceBattery` 新增 `last_success_ts`、`from_cache`、`stale`、`diagnostic`；全部 11 个适配器统一不伪造 `timestamp`、读取失败不伪装在线/不翻转充电状态、拔出与热插拔及时清理缓存；主窗口/悬浮窗/托盘统一将过期数据展示为 `—`（弱提示上次采样），低电量提醒严格屏蔽过期与缓存数据；脱敏诊断导出对蓝牙 MAC 单向哈希匿名化。
- **VGN / 多品牌协议加固与异常跳变复核**：严格隔离 VGN 17B 鼠标与 CompX 20B 键盘、使用选中设备自身 VID/PID、支持多只 CompX 鼠标隔离并继续保留 VGN `Byte[6]` 原样直传；新增大幅跳变（如 50%→75%）有效性复核机制（连续确认接受硬件真值、单次异常帧自动拒绝）；同步修复 Razer CRC/TID/BUSY、Logitech 干电池 `0x1001` 误算 `0%`、SteelSeries 越界截断与 GameBuds 分体电量、Sony INZONE Buds 单耳离线 `0%`、无线键盘充电节流、BlackShark V3/PULSE 3D/`standard_hid`/蓝牙断连残留问题。
- **充电状态即时响应与鼠标零卡顿调度**：`WM_DEVICECHANGE` 插拔 0.35s 快速响应 + `PBT_APMPOWERSTATUSCHANGE` 监听、锁忙高优先级事件合并挂起不丢弃、单调 `poll_seq` 防旧结果覆盖、充电态 10s 自适应更新（放电保持 25s 零干扰鼠标）及托盘即时同步诊断记录。
- **全局现代桌面字体优化**：统一 CSS 无衬线与等宽字体栈、`tabular-nums` 数字对齐与 WinForms 本机字体择优，保持 Win10/11 中文清晰一致。

### 4. 近期历史正式版本摘要（v2.7.1 – v2.7.4）
- **v2.7.4**：根治 WinForms `Opacity`/`TopMost` 抹除 `WS_EX_NOACTIVATE` 导致的白屏与抢焦点隐患，实现低电量提醒独立最高置顶与 Direct3D 独占全屏避让，完成目录与 GitHub 仓库迁移至 `BattDock`。
- **v2.7.3**：自研独立原生 Win32 托盘控制器（`tray_icon.py`），根治 `pystray 0.19.5` 导致的动态电池图标偶发消失回归，保持 `uID=0` 兼容 Win11 置顶偏好，新增托盘生命周期回归测试与 `RELEASE_CHECKLIST.md`。
- **v2.7.2**：通过幂等补齐 `WS_MINIMIZEBOX | WS_SYSMENU` 原生支持 Windows 10/11 任务栏点击切换主窗口，并修复「先最小化再右键关闭至托盘 → 托盘唤出」恢复边界。
- **v2.7.1**：完成全 11 个适配器通信与取整精度加固、迈从耳机受控探测、`Sony PULSE 3D` 常驻句柄全生命周期释放、`standard_hid` 精准去重、关于页精简 + 一键复制诊断，以及系统托盘右键「显示桌面悬浮窗」实时勾选开关。

---

## 三、测试与验证状态（严格分级）

| 验证级别 | 当前状态 | 详情 |
| :--- | :--- | :--- |
| **代码检查通过** | 通过 | 已完成 `floating_widget.py`、`tray_icon.py`、`tray_hover_popup.py`、`taskbar_strip.py`、`device_icons.py`、`mouse_battery_app.py`、`updater.py`、`ui/index.html`、`ui/common.css`、`ui/supported_devices.json`、`providers/*`、`brand.py`、`tools/build_release.ps1`、`tools/installer/BattDock.iss` 及项目文档核查 |
| **自动化测试通过** | **288 / 288 全部通过** | 覆盖核心生命周期、中英双语 i18n、Z-Order 遮挡与互斥、3 按钮与低电量排序、7 天电量历史记录与原生 SVG 图表合同、6 款新版实心图标及全部硬件协议模拟测试 |
| **本机实际运行通过** | 通过（`v3.1.1` 正式版） | `v3.2.0-test.1` 完成便携包构建与 Inno Setup 安装脚本编译验证；GUI 实机交互验收待用户测试 |
| **用户实测通过** | 待用户实测 `v3.2.0-test.1` | 已合入全部 P0+P1 改动，按规范交付 `v3.2.0-test.1` 便携测试包等待实机反馈与批准 |
| **尚未验证** | 明确待测 | 见下方第四节（含 Windows 10 22H2 实体机、真实多 DPI/多显示器桌面、独占全屏游戏及非 VGN 物理外设实测） |

---

## 四、尚未实测的功能与当前已知限制

1. **Windows 10 22H2 x64 实体机及实际游戏场景复核（尚未验证）**：当前开发机为 Windows 11 x64，Win10 圆角去白框、游戏防抢焦点/独立置顶提醒、托盘图标、任务栏点击切换与关闭恢复已通过源码核查、自动化回归测试与 Win11 实机验证，仍待在 Windows 10 22H2 实体机及真实游戏场景中完成人工实机验收。
2. **非 VGN 品牌真实硬件实测（尚未验证）**：本机仅物理连接 `VGN Dragonfly F2 Pro Max` 且无蓝牙适配器；其余已实现的 Logitech / Razer / SteelSeries / Corsair / HyperX / ASUS ROG / Sony / JBL / 迈从 / 无线键盘 / 标准蓝牙 / AirPods / 标准 USB HID 适配器均处于「已实现协议但缺少实体设备验证」状态。
3. **Apple AirPods 实时 BLE 广播被动监听（可选依赖待环境实测）**：Windows 标准 PnP 蓝牙电量已零依赖内置；AirPods 广播解析器已通过模拟报文单测，完整运行时被动监听需在含蓝牙适配器的机器上集成可选 WinRT BLE 依赖并实机验证。
4. **部分无公开只读 HID 通道的外设（已知限制）**：如部分纯 USB Audio 架构的 iKF 2.4G 接收器、旧款加密私有协议雷柏（Rapoo）2.4G 鼠标暂不支持 2.4G 读取（推荐蓝牙模式或提交脱敏诊断报告）。
5. **日常高回报率连续移动鼠标场景观察（待社区反馈）**：`v2.5.2` 已消除每 25 秒全量 USB 总线枚举与休眠阻塞查询，仍需结合高回报率场景的长期使用反馈持续验证。

---

## 五、下一阶段开发建议

1. **补齐 Windows 10 22H2 实体机人工验收**：按 [发布检查清单](RELEASE_CHECKLIST.md)逐项验证 Win10 圆角、DPI 缩放、托盘图标与任务栏切换，形成双平台实机闭环。
2. **收集真实外设脱敏诊断报告并推进实测晋升**：基于社区提交的 `diagnostics_*.json`，逐步将高频品牌（如罗技、雷蛇、迈从、iKF、漫步者、Keychron 等）从「缺少实体设备验证」晋升为「已通过实体设备验证」，并评估雷柏 2.4G 安全只读协议可行性。
