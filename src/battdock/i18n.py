"""BattDock 轻量级中英双语（i18n）词典与本地化格式化辅助模块（zh-CN / en-US）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from .app_config import LANG_EN_US, LANG_ZH_CN, normalize_language, resolve_effective_language

_ZH: dict[str, str] = {
    # 窗口标题与顶栏
    "app.name": "BattDock",
    "nav.settings": "设置",
    "tip.back_main": "返回主窗口",
    "tip.refresh": "刷新设备电量",
    "tip.settings": "设置",
    "tip.minimize": "最小化",
    "tip.maximize": "最大化",
    "tip.close": "关闭",

    # 主视图与提示条
    "main.found_update": "发现新版本",
    "main.view_update": "查看更新",
    "tip.dismiss_later": "稍后提醒",
    "main.monitor_paused": "自动监控已暂停",
    "main.enable_monitor": "开启监控",
    "tip.hide_notice": "隐藏提示",
    "main.device_count": "已连接设备 · {count} 个",
    "main.empty_title": "暂未检测到无线外设",
    "main.empty_desc": "请确认 2.4GHz 接收器已插入或蓝牙外设已连接",
    "main.rescan": "重新扫描",
    "main.manual_recognize": "手动识别",
    "main.unknown_device": "未知设备",
    "main.part.left": "左耳电量",
    "main.part.right": "右耳电量",
    "main.part.case": "充电盒电量",
    "status.charging": "充电中",
    "status.full": "已充满",
    "status.disconnected": "未连接",
    "status.offline": "离线",
    "status.asleep": "休眠中",
    "status.asleep_short": "休眠",
    "status.charging_short": "充电",
    "status.read_failed": "读取失败",
    "status.battery_unreadable": "电量不可读",
    "status.battery_read_failed": "电量读取失败",
    "status.reading": "电量读取中",
    "status.no_reply": "未收到有效电量回复",
    "status.offline_or_asleep": "离线或休眠",
    "status.headset_asleep": "耳机离线或休眠",
    "status.in_case": "未连接耳机 / 充电盒内",
    "status.last_pct": "上次 {pct}%",
    "status.last_pct_time": "上次 {pct}% ({time})",
    "badge.tier3": "电量紧急",
    "badge.tier2": "低电量",
    "badge.tier1": "电量偏低",

    # 主窗口电量趋势展开区
    "history.trend": "电量趋势",
    "history.last_charged": "上次充电至 {pct}% · {time}",
    "history.range_24h": "24 小时",
    "history.range_7d": "7 天",
    "history.collecting": "正在积累电量记录",
    "history.now": "现在",
    "history.today": "今天",
    "history.yesterday": "昨天",
    "history.legend_discharge": "放电",
    "history.legend_charging": "充电",
    "history.legend_gap": "休眠断开",

    # 设置侧栏
    "sec.general": "常规设置",
    "sec.devices": "设备管理",
    "sec.alerts": "电量提醒",
    "sec.appearance": "外观设置",
    "sec.floating": "悬浮窗",
    "sec.about": "关于软件",

    # 常规设置
    "gen.autostart": "开机自动启动",
    "gen.autostart_hint": "开启时静默最小化至托盘",
    "gen.close_to_tray": "关闭窗口最小化至托盘",
    "gen.poll_interval": "电量检测间隔",
    "gen.language": "界面语言",
    "lang.system": "跟随系统",
    "lang.zh_cn": "简体中文",
    "lang.en_us": "English",
    "poll.10": "10 秒",
    "poll.15": "15 秒",
    "poll.25_rec": "25 秒（推荐）",
    "poll.30": "30 秒",
    "poll.60": "60 秒",
    "poll.120": "120 秒",
    "poll.n_sec": "{sec} 秒",

    # 设备管理
    "dev.sort_label": "排序:",
    "dev.sort_custom": "自定义",
    "dev.sort_low_battery": "低电量优先",
    "dev.sort_opt_custom": "排序: 自定义",
    "dev.sort_opt_low_battery": "排序: 低电量优先",
    "dev.manual_recognize": "手动识别设备",
    "dev.rescan": "重新扫描",
    "dev.rescanning": "正在重新扫描设备...",
    "dev.empty": "当前未检测到已连接的无线外设。插入 2.4GHz 接收器或连接蓝牙设备后将自动显示在此处。",
    "dev.unnamed": "未命名设备",
    "dev.connected": "已连接",
    "dev.tag_manual": "手动添加",
    "dev.tag_hidden": "已隐藏",
    "dev.tag_paused": "已暂停监控",
    "dev.tip_change_icon": "更换设备图标",
    "dev.tip_expand": "展开设置",
    "dev.tip_collapse": "收起设置",
    "dev.custom_name": "自定义名称",
    "dev.custom_name_ph": "留空使用默认名称",
    "dev.show_in_main": "在主窗口显示",
    "dev.custom_tiers": "独立提醒阈值",
    "dev.follow_global": "跟随全局",
    "dev.custom": "自定义",
    "dev.display_order": "显示顺序",
    "dev.pin_top": "置顶",
    "dev.move_up": "上移",
    "dev.move_down": "下移",
    "dev.manual_binding": "手动识别绑定",
    "dev.remove_binding": "移除绑定",
    "dev.toast_order_saved": "设备显示顺序已保存",
    "dev.icon_picker_title": "更换设备图标",
    "dev.upload_local_img": "上传本地图片",
    "dev.reset_default": "恢复默认",
    "dev.toast_icon_updated": "设备图标已更新",
    "dev.toast_icon_reset": "已恢复默认设备图标",
    "dev.toast_picker_busy": "文件选择窗口已打开",
    "dev.err_no_device": "未指定设备",
    "dev.err_icon_process": "图片处理失败",
    "dev.kind.mouse": "鼠标",
    "dev.kind.keyboard": "键盘",
    "dev.kind.headset": "头戴耳机",
    "dev.kind.earbuds": "蓝牙耳机",
    "dev.kind.gamepad": "游戏手柄",
    "dev.kind.speaker": "蓝牙音箱",
    "dev.kind.other": "其他",

    # 手动识别面板
    "manual.title": "手动识别设备",
    "manual.collapse": "收起",
    "manual.device_type": "设备类型",
    "manual.kind.headset": "耳机",
    "manual.kind.gamepad": "手柄",
    "manual.kind.speaker": "音箱",
    "manual.custom_name_ph": "留空沿用原名称",
    "manual.copy_info": "复制设备信息",
    "manual.add_device": "添加设备",
    "manual.scanning": "正在扫描...",
    "manual.adding": "添加中...",
    "manual.scanning_desc": "正在后台安全扫描已连接的 USB / 2.4G / 蓝牙外设...",
    "manual.no_candidates": "未发现尚未加入主列表的其他外设（已自动排除系统虚拟 HID 驱动）",
    "manual.selected": "已选中",
    "manual.select": "选择",
    "manual.no_battery": "暂不支持读取电量",
    "manual.add_anyway": "仍要添加",
    "manual.bound_title": "已手动绑定的设备（{count}）",
    "manual.remove": "移除",
    "manual.support_bat": "支持只读电量",
    "manual.no_bat_dash": "电量显示 —",
    "manual.toast_added": "已添加",
    "manual.toast_select_first": "请先从列表中选择一个外设",
    "manual.toast_removed": "已移除手动绑定设备",
    "manual.toast_copied": "已复制设备信息到剪贴板",
    "manual.toast_copy_fail": "复制失败，请稍后重试",
    "manual.err_enum": "枚举失败：{err}",
    "manual.err_invalid_candidate": "无效的候选设备",
    "manual.err_probe": "只读探测失败：{err}",

    # 电量提醒
    "alerts.test_btn": "测试提醒",
    "alerts.test_toast": "已触发测试低电量提醒",
    "alerts.toast_added_custom": "已添加自定义提醒阈值 {v}%",
    "alerts.master": "低电量提醒",
    "alerts.master_aria": "低电量提醒总开关",
    "alerts.tier1": "一级预警",
    "alerts.tier2": "二级偏低",
    "alerts.tier3": "三级紧急",
    "alerts.methods": "提醒方式",
    "alerts.popup": "弹窗通知",
    "alerts.popup_hint": "右下角置顶，不抢焦点",
    "alerts.win_notify": "Windows 系统通知",
    "alerts.sound": "提示音",
    "alerts.sound_soft": "柔和提示音",
    "alerts.sound_alert": "警示提示音",
    "alerts.preview_sound": "试听提示音",
    "alerts.repeat": "重复提醒",
    "alerts.min": "{n} 分钟",

    # 外观设置
    "app.theme": "主题模式",
    "app.theme_light": "浅色",
    "app.theme_dark": "深色",
    "app.theme_system": "跟随系统",
    "app.tray_style": "托盘图标样式",
    "app.tray_horiz": "横向电池",
    "app.tray_vert": "竖向电池",
    "app.tray_num": "纯数字",
    "app.taskbar_strip": "任务栏常显电量条",
    "app.scale": "界面缩放",
    "app.scale_default": "100%（默认）",

    # 桌面悬浮窗
    "flt.title": "桌面悬浮窗",
    "flt.enable": "启用桌面悬浮窗",
    "flt.opacity": "透明度",
    "flt.size": "悬浮窗尺寸",
    "flt.size_s": "小",
    "flt.size_m": "中",
    "flt.size_l": "大",
    "flt.device": "显示设备",
    "flt.dev_auto": "自动（全部已连接设备）",
    "flt.dev_lowest": "仅最低电量设备（单设备）",
    "flt.lock": "锁定位置",
    "flt.lock_hint": "解除锁定后可自由拖动",
    "flt.reset_pos": "重置位置",
    "flt.toast_reset": "已重置悬浮窗位置",
    "flt.auto_hide": "左右贴边自动隐藏",
    "flt.auto_hide_hint": "靠边缘缩进为细胶囊条",

    # 关于与更新
    "about.check_hint": "检查最新稳定版本",
    "about.check_btn": "检查更新",
    "about.cancel_btn": "取消下载",
    "about.supported_list": "支持设备清单",
    "about.view_list": "查看清单",
    "about.homepage": "项目主页",
    "about.local_dir": "本地目录",
    "about.licenses": "开源许可",
    "about.copy_diag": "复制诊断",
    "about.export_diag": "导出诊断",
    "about.diag_copied": "已复制脱敏诊断报告到剪贴板",
    "about.diag_copy_fail": "复制失败，请改用「导出诊断」",
    "about.diag_exported": "诊断报告已导出：{file}",
    "upd.checking": "正在检查更新…",
    "upd.checking_btn": "检查中…",
    "upd.recheck_btn": "重新检查",
    "upd.retry_check_btn": "重试检查",
    "upd.up_to_date": "已是最新版本",
    "upd.cancelling": "正在取消…",
    "upd.available": "发现新版本",
    "upd.found_ver": "发现新版本 v{ver}",
    "upd.ver_diff": "当前 {cur} → 最新 {latest}",
    "upd.view_notes": "查看完整更新日志",
    "upd.whats_new": "本次更新",
    "upd.default_item1": "优化性能与稳定性",
    "upd.default_item2": "修复已知问题，建议更新",
    "upd.downloading_default": "正在下载更新…",
    "upd.processing": "正在处理更新…",
    "upd.error": "更新失败，请重试",
    "upd.fail_fallback": "更新失败，可点击重试或使用浏览器下载",
    "upd.browser_dl": "浏览器下载",
    "upd.later": "稍后更新",
    "upd.install": "立即更新",
    "upd.retry_install": "重试更新",
    "upd.notice_prefix": "提示：{text}",
    "upd.connecting_msg": "正在连接下载节点…",
    "upd.dev_mode_opened": "当前为源码开发模式，已在浏览器打开 Release 页面",
    "upd.sha256_failed": "安装包 SHA-256 校验失败，已中止更新",

    # 支持设备清单与许可弹窗
    "sup.back": "返回",
    "sup.title": "支持设备清单",
    "sup.summary": "支持 {count} 项（已合并同型号不同连接）",
    "sup.all": "全部",
    "sup.search_ph": "搜索品牌或设备型号...",
    "sup.clear_search": "清空搜索",
    "sup.footnote": "实际兼容性可能因设备固件及连接方式而异。",
    "sup.empty": "未找到匹配的设备型号",
    "sup.loading": "正在加载设备清单...",
    "sup.brands_count": "{count} 项",
    "sup.total_count": "共 {count} 项",
    "lic.title": "开源组件与许可声明",
    "lic.close": "关闭",
    "lic.note": "第三方运行库与公开协议参考说明",
    "lic.role_bt": "公开硬件只读报文规范参考（本项目为独立 Python 实现）",
    "lic.role_hidapi": "免驱 USB HID 外设只读通信库",
    "lic.role_pywebview": "基于 Edge WebView2 的轻量桌面窗口",
    "lic.role_pystray": "Windows 系统托盘图标、右键菜单与系统通知",
    "lic.role_pillow": "矢量电池图标渲染",
    "lic.role_pythonnet": "原生 WinForms 悬浮窗与低电量提醒弹窗",

    # 托盘/任务栏右键菜单、悬停浮层、悬浮窗、低电量弹窗
    "menu.open": "打开 {app}",
    "menu.floating": "显示桌面悬浮窗",
    "menu.taskbar_strip": "任务栏常显电量条",
    "menu.refresh": "立即刷新电量",
    "menu.settings": "设置",
    "menu.check_update": "检查更新",
    "menu.export_diag": "导出诊断报告",
    "menu.test_alert": "测试低电量弹窗",
    "menu.quit": "退出 {app}",
    "tray.no_devices": "{app}（未检测到外设）",
    "tray.more_devices": "…共 {count} 台外设",
    "tray.last_pct": "上次{pct}%",
    "hover.no_devices": "暂无已连接设备",
    "flt.no_devices": "未连接外设",
    "flt.battery": "电量",
    "alert.tier1": "电量偏低",
    "alert.tier2": "电量不足",
    "alert.tier3": "电量紧急",
    "alert.status_line": "{title} · {pct}%",
    "alert.notify_body": "{name} · {title} {pct}%",
    "alert.notify_title": "{app} · {title}",
    "alert.sample_device": "示例外设",

    # 更新后台提示
    "upd.checking_msg": "正在检查更新...",
    "upd.already_latest": "当前已是最新版本",
    "upd.check_failed": "检查失败：{err}",
    "upd.no_asset": "新版本尚未上传便携更新包，请前往 GitHub 下载。",
    "upd.downloading_pct": "正在下载 {pct}%",
    "upd.downloading_pct_rate": "正在下载 {pct}% · {rate}",
    "upd.cancelling_msg": "正在取消…",
    "upd.verifying_msg": "正在校验文件完整性与安全签名...",
    "upd.preparing_msg": "正在替换旧版本并自动重启...",
    "upd.restarting_msg": "即将重启并恢复系统托盘，请稍候...",
    "upd.cancelled_msg": "已取消在线更新下载",
    "upd.failed_msg": "更新失败：{err}",

    # 设备连接方式与副标题
    "conn.usb_wired": "USB 有线连接",
    "conn.bluetooth": "蓝牙连接",
    "conn.wireless_24g": "2.4GHz 无线连接",
    "conn.wireless": "无线连接",
    "date.today_time": "今天 {time}",
}

_EN: dict[str, str] = {
    # Window titles & topbar
    "app.name": "BattDock",
    "nav.settings": "Settings",
    "tip.back_main": "Back to main",
    "tip.refresh": "Refresh battery",
    "tip.settings": "Settings",
    "tip.minimize": "Minimize",
    "tip.maximize": "Maximize",
    "tip.close": "Close",

    # Main view & banners
    "main.found_update": "New version available",
    "main.view_update": "View update",
    "tip.dismiss_later": "Remind me later",
    "main.monitor_paused": "Auto-monitoring is paused",
    "main.enable_monitor": "Resume",
    "tip.hide_notice": "Hide notice",
    "main.device_count": "Connected · {count}",
    "main.empty_title": "No wireless peripherals detected",
    "main.empty_desc": "Make sure your 2.4GHz receiver is plugged in or Bluetooth device is connected",
    "main.rescan": "Scan again",
    "main.manual_recognize": "Manual setup",
    "main.unknown_device": "Unknown device",
    "main.part.left": "Left",
    "main.part.right": "Right",
    "main.part.case": "Case",
    "status.charging": "Charging",
    "status.full": "Full",
    "status.disconnected": "Disconnected",
    "status.offline": "Offline",
    "status.asleep": "Asleep",
    "status.asleep_short": "Asleep",
    "status.charging_short": "Charging",
    "status.read_failed": "Read failed",
    "status.battery_unreadable": "Battery unavailable",
    "status.battery_read_failed": "Battery read failed",
    "status.reading": "Reading battery",
    "status.no_reply": "No battery reply",
    "status.offline_or_asleep": "Offline or asleep",
    "status.headset_asleep": "Headset offline or asleep",
    "status.in_case": "Earbuds disconnected / in case",
    "status.last_pct": "Last {pct}%",
    "status.last_pct_time": "Last {pct}% ({time})",
    "badge.tier3": "Critical",
    "badge.tier2": "Low",
    "badge.tier1": "Low",

    # Main card trend expansion
    "history.trend": "Battery Trend",
    "history.last_charged": "Last charged to {pct}% · {time}",
    "history.range_24h": "24h",
    "history.range_7d": "7d",
    "history.collecting": "Collecting battery history",
    "history.now": "Now",
    "history.today": "Today",
    "history.yesterday": "Yesterday",
    "history.legend_discharge": "Discharging",
    "history.legend_charging": "Charging",
    "history.legend_gap": "Sleep / Gap",

    # Settings sidebar
    "sec.general": "General",
    "sec.devices": "Devices",
    "sec.alerts": "Alerts",
    "sec.appearance": "Appearance",
    "sec.floating": "Overlay",
    "sec.about": "About",

    # General settings
    "gen.autostart": "Launch at startup",
    "gen.autostart_hint": "Start silently minimized to tray",
    "gen.close_to_tray": "Minimize to tray on close",
    "gen.poll_interval": "Polling interval",
    "gen.language": "Interface language",
    "lang.system": "Follow System",
    "lang.zh_cn": "简体中文",
    "lang.en_us": "English",
    "poll.10": "10s",
    "poll.15": "15s",
    "poll.25_rec": "25s (Recommended)",
    "poll.30": "30s",
    "poll.60": "60s",
    "poll.120": "120s",
    "poll.n_sec": "{sec}s",

    # Device management
    "dev.sort_label": "Sort:",
    "dev.sort_custom": "Custom",
    "dev.sort_low_battery": "Lowest First",
    "dev.sort_opt_custom": "Sort: Custom",
    "dev.sort_opt_low_battery": "Sort: Lowest First",
    "dev.manual_recognize": "Add manually",
    "dev.rescan": "Rescan",
    "dev.rescanning": "Rescanning devices...",
    "dev.empty": "No wireless peripherals detected. Plug in a 2.4GHz receiver or connect a Bluetooth device.",
    "dev.unnamed": "Unnamed device",
    "dev.connected": "Connected",
    "dev.tag_manual": "Manual",
    "dev.tag_hidden": "Hidden",
    "dev.tag_paused": "Paused",
    "dev.tip_change_icon": "Change device icon",
    "dev.tip_expand": "Expand settings",
    "dev.tip_collapse": "Collapse settings",
    "dev.custom_name": "Custom name",
    "dev.custom_name_ph": "Leave blank for default name",
    "dev.show_in_main": "Show in main window",
    "dev.custom_tiers": "Custom alert thresholds",
    "dev.follow_global": "Follow Global",
    "dev.custom": "Custom",
    "dev.display_order": "Display order",
    "dev.pin_top": "Top",
    "dev.move_up": "Up",
    "dev.move_down": "Down",
    "dev.manual_binding": "Manual binding",
    "dev.remove_binding": "Remove",
    "dev.toast_order_saved": "Display order saved",
    "dev.icon_picker_title": "Choose device icon",
    "dev.upload_local_img": "Upload image",
    "dev.reset_default": "Reset default",
    "dev.toast_icon_updated": "Device icon updated",
    "dev.toast_icon_reset": "Default device icon restored",
    "dev.toast_picker_busy": "File picker is already open",
    "dev.err_no_device": "No device specified",
    "dev.err_icon_process": "Failed to process image",
    "dev.kind.mouse": "Mouse",
    "dev.kind.keyboard": "Keyboard",
    "dev.kind.headset": "Headset",
    "dev.kind.earbuds": "Earbuds",
    "dev.kind.gamepad": "Gamepad",
    "dev.kind.speaker": "Speaker",
    "dev.kind.other": "Other",

    # Manual recognition panel
    "manual.title": "Manual Device Setup",
    "manual.collapse": "Hide",
    "manual.device_type": "Device type",
    "manual.kind.headset": "Headset",
    "manual.kind.gamepad": "Gamepad",
    "manual.kind.speaker": "Speaker",
    "manual.custom_name_ph": "Leave blank for default name",
    "manual.copy_info": "Copy info",
    "manual.add_device": "Add device",
    "manual.scanning": "Scanning...",
    "manual.adding": "Adding...",
    "manual.scanning_desc": "Safely scanning connected USB / 2.4G / Bluetooth peripherals...",
    "manual.no_candidates": "No unlisted peripherals found (virtual system HID drivers excluded)",
    "manual.selected": "Selected",
    "manual.select": "Select",
    "manual.no_battery": "Battery reading unavailable",
    "manual.add_anyway": "Add anyway",
    "manual.bound_title": "Manually bound devices ({count})",
    "manual.remove": "Remove",
    "manual.support_bat": "Battery supported",
    "manual.no_bat_dash": "Battery shown as —",
    "manual.toast_added": "Device added",
    "manual.toast_select_first": "Please select a peripheral from the list first",
    "manual.toast_removed": "Manual device removed",
    "manual.toast_copied": "Device info copied to clipboard",
    "manual.toast_copy_fail": "Copy failed, please try again",
    "manual.err_enum": "Enumeration failed: {err}",
    "manual.err_invalid_candidate": "Invalid candidate device",
    "manual.err_probe": "Read-only probe failed: {err}",

    # Alerts
    "alerts.test_btn": "Test Alert",
    "alerts.test_toast": "Test low-battery alert triggered",
    "alerts.toast_added_custom": "Custom alert threshold {v}% added",
    "alerts.master": "Low battery alerts",
    "alerts.master_aria": "Master low battery alerts toggle",
    "alerts.tier1": "Level 1 Warning",
    "alerts.tier2": "Level 2 Low",
    "alerts.tier3": "Level 3 Critical",
    "alerts.methods": "Notification methods",
    "alerts.popup": "Mini popup",
    "alerts.popup_hint": "Top-most bottom-right corner, never steals focus",
    "alerts.win_notify": "Windows notification",
    "alerts.sound": "Alert sound",
    "alerts.sound_soft": "Soft Chime",
    "alerts.sound_alert": "Warning Tone",
    "alerts.preview_sound": "Preview sound",
    "alerts.repeat": "Repeat reminder",
    "alerts.min": "{n} min",

    # Appearance
    "app.theme": "Theme",
    "app.theme_light": "Light",
    "app.theme_dark": "Dark",
    "app.theme_system": "System",
    "app.tray_style": "Tray icon style",
    "app.tray_horiz": "Horizontal",
    "app.tray_vert": "Vertical",
    "app.tray_num": "Numeric",
    "app.taskbar_strip": "Taskbar battery strip",
    "app.scale": "UI scale",
    "app.scale_default": "100% (Default)",

    # Desktop overlay
    "flt.title": "Desktop Overlay",
    "flt.enable": "Enable desktop overlay",
    "flt.opacity": "Opacity",
    "flt.size": "Overlay size",
    "flt.size_s": "S",
    "flt.size_m": "M",
    "flt.size_l": "L",
    "flt.device": "Displayed device",
    "flt.dev_auto": "Auto (all connected devices)",
    "flt.dev_lowest": "Lowest battery only (single)",
    "flt.lock": "Lock position",
    "flt.lock_hint": "Unlock to drag freely",
    "flt.reset_pos": "Reset",
    "flt.toast_reset": "Overlay position reset",
    "flt.auto_hide": "Auto-hide on screen edges",
    "flt.auto_hide_hint": "Collapses into a slim edge pill",

    # About & updates
    "about.check_hint": "Check for latest stable release",
    "about.check_btn": "Check Updates",
    "about.cancel_btn": "Cancel",
    "about.supported_list": "Supported devices",
    "about.view_list": "View catalog",
    "about.homepage": "GitHub",
    "about.local_dir": "Folder",
    "about.licenses": "Licenses",
    "about.copy_diag": "Copy Diag",
    "about.export_diag": "Export Diag",
    "about.diag_copied": "Sanitized diagnostic report copied",
    "about.diag_copy_fail": "Copy failed, please use Export Diag",
    "about.diag_exported": "Diagnostic report exported: {file}",
    "upd.checking": "Checking for updates…",
    "upd.checking_btn": "Checking…",
    "upd.recheck_btn": "Check Again",
    "upd.retry_check_btn": "Retry",
    "upd.up_to_date": "Up to date",
    "upd.cancelling": "Cancelling…",
    "upd.available": "Update available",
    "upd.found_ver": "New version v{ver}",
    "upd.ver_diff": "Current {cur} → Latest {latest}",
    "upd.view_notes": "Full release notes",
    "upd.whats_new": "What's new",
    "upd.default_item1": "Performance and stability improvements",
    "upd.default_item2": "Bug fixes and general improvements",
    "upd.downloading_default": "Downloading update…",
    "upd.processing": "Processing update…",
    "upd.error": "Update failed, please retry",
    "upd.fail_fallback": "Update failed. Retry or download via browser.",
    "upd.browser_dl": "Browser Download",
    "upd.later": "Later",
    "upd.install": "Update Now",
    "upd.retry_install": "Retry Update",
    "upd.notice_prefix": "Notice: {text}",
    "upd.connecting_msg": "Connecting to download server...",
    "upd.dev_mode_opened": "Development mode: opened GitHub Releases in browser",
    "upd.sha256_failed": "Package SHA-256 verification failed, update aborted",

    # Supported devices & license modal
    "sup.back": "Back",
    "sup.title": "Supported Devices",
    "sup.summary": "{count} entries (connections merged by model)",
    "sup.all": "All",
    "sup.search_ph": "Search brand or model...",
    "sup.clear_search": "Clear search",
    "sup.footnote": "Actual compatibility may vary by firmware and connection mode.",
    "sup.empty": "No matching device models found",
    "sup.loading": "Loading device catalog...",
    "sup.brands_count": "{count}",
    "sup.total_count": "{count} entries",
    "lic.title": "Open Source Licenses",
    "lic.close": "Close",
    "lic.note": "Third-party libraries and open protocol references",
    "lic.role_bt": "Public read-only hardware protocol reference (independent Python implementation)",
    "lic.role_hidapi": "Driverless read-only USB HID peripheral communication",
    "lic.role_pywebview": "Lightweight desktop window powered by Edge WebView2",
    "lic.role_pystray": "Windows system tray icon, context menu, and notifications",
    "lic.role_pillow": "Vector battery icon rendering",
    "lic.role_pythonnet": "Native WinForms desktop overlay and low-battery popups",

    # Tray / taskbar menu, hover popup, overlay, alerts
    "menu.open": "Open {app}",
    "menu.floating": "Desktop Overlay",
    "menu.taskbar_strip": "Taskbar Battery Strip",
    "menu.refresh": "Refresh Now",
    "menu.settings": "Settings",
    "menu.check_update": "Check for Updates",
    "menu.export_diag": "Export Diagnostics",
    "menu.test_alert": "Test Low-Battery Popup",
    "menu.quit": "Quit {app}",
    "tray.no_devices": "{app} (No peripherals)",
    "tray.more_devices": "…{count} devices total",
    "tray.last_pct": "Last {pct}%",
    "hover.no_devices": "No devices connected",
    "flt.no_devices": "No peripherals",
    "flt.battery": "Battery",
    "alert.tier1": "Low Battery",
    "alert.tier2": "Very Low Battery",
    "alert.tier3": "Critical Battery",
    "alert.status_line": "{title} · {pct}%",
    "alert.notify_body": "{name} · {title} {pct}%",
    "alert.notify_title": "{app} · {title}",
    "alert.sample_device": "Sample Device",

    # Updater backend progress strings
    "upd.checking_msg": "Checking for updates...",
    "upd.already_latest": "Already on the latest version",
    "upd.check_failed": "Check failed: {err}",
    "upd.no_asset": "Portable update package is not yet uploaded on GitHub.",
    "upd.downloading_pct": "Downloading {pct}%",
    "upd.downloading_pct_rate": "Downloading {pct}% · {rate}",
    "upd.cancelling_msg": "Cancelling…",
    "upd.verifying_msg": "Verifying integrity and checksum...",
    "upd.preparing_msg": "Replacing files and restarting...",
    "upd.restarting_msg": "Restarting and restoring tray...",
    "upd.cancelled_msg": "Update download cancelled",
    "upd.failed_msg": "Update failed: {err}",

    # Connection mode & subtitles
    "conn.usb_wired": "USB Wired",
    "conn.bluetooth": "Bluetooth",
    "conn.wireless_24g": "2.4GHz Wireless",
    "conn.wireless": "Wireless",
    "date.today_time": "Today {time}",
}

TRANSLATIONS: dict[str, dict[str, str]] = {
    LANG_ZH_CN: _ZH,
    LANG_EN_US: _EN,
}


def get_lang_table(lang: str = LANG_ZH_CN) -> dict[str, str]:
    eff = resolve_effective_language(normalize_language(lang))
    return TRANSLATIONS.get(eff, _ZH)


def tr(key: str, lang: str = LANG_ZH_CN, **kwargs: Any) -> str:
    """按有效语言读取翻译文案并格式化参数；缺失键安全回退简体中文。"""
    eff = resolve_effective_language(lang) if lang == "system" else (
        LANG_EN_US if str(lang or "").lower().startswith("en") else LANG_ZH_CN
    )
    table = TRANSLATIONS.get(eff, _ZH)
    template = table.get(key) or _ZH.get(key) or key
    if not kwargs:
        return template
    try:
        return template.format(**kwargs)
    except Exception:
        return template


def get_ui_translations(lang: str = LANG_ZH_CN) -> dict[str, str]:
    """返回完整语言表（供主窗口/设置页一次性下发使用）。"""
    eff = resolve_effective_language(lang)
    return dict(TRANSLATIONS.get(eff, _ZH))


def format_relative_charge_time(
    ts: Optional[float],
    lang: str = LANG_ZH_CN,
    now_ts: Optional[float] = None,
) -> str:
    """格式化最近一次充电完成时间（今天 / 昨天 HH:MM 或 MM-DD HH:MM）。"""
    if ts is None:
        return ""
    try:
        dt = datetime.fromtimestamp(float(ts))
        now_dt = datetime.fromtimestamp(float(now_ts)) if now_ts is not None else datetime.now()
    except Exception:
        return ""
    delta_days = (now_dt.date() - dt.date()).days
    hm = dt.strftime("%H:%M")
    if delta_days == 0:
        return f"{tr('history.today', lang)} {hm}"
    if delta_days == 1:
        return f"{tr('history.yesterday', lang)} {hm}"
    return dt.strftime("%m-%d %H:%M")


_STATUS_TEXT_KEY_MAP: dict[str, str] = {
    "读取失败": "status.read_failed",
    "电量不可读": "status.battery_unreadable",
    "电量读取失败": "status.battery_read_failed",
    "电量读取中": "status.reading",
    "未收到有效电量回复": "status.no_reply",
    "休眠中": "status.asleep",
    "离线或休眠": "status.offline_or_asleep",
    "未响应 / 休眠": "status.offline_or_asleep",
    "耳机离线或休眠": "status.headset_asleep",
    "未连接耳机 / 充电盒内": "status.in_case",
    "暂不支持读取电量": "manual.no_battery",
    "充电中": "status.charging",
    "已充满": "status.full",
    "未连接": "status.disconnected",
    "离线": "status.offline",
}


def localize_status_text(text: str, lang: str = LANG_ZH_CN) -> str:
    """将底层 provider 产生的已知中文状态文案按当前界面语言本地化。"""
    raw = str(text or "").strip()
    if not raw:
        return ""
    key = _STATUS_TEXT_KEY_MAP.get(raw)
    if key:
        return tr(key, lang)
    return raw


def localize_connection_text(text: str, lang: str = LANG_ZH_CN) -> str:
    """将常见连接方式标签（如 '2.4GHz 无线' / '蓝牙' / 'USB 有线'）按当前语言本地化。"""
    raw = str(text or "").strip()
    if not raw:
        return ""
    eff = resolve_effective_language(lang) if lang == "system" else (
        LANG_EN_US if str(lang or "").lower().startswith("en") else LANG_ZH_CN
    )
    if eff != LANG_EN_US:
        return raw
    low = raw.lower()
    if "usb" in low or "有线" in raw:
        return tr("conn.usb_wired", eff)
    if "2.4" in low:
        return tr("conn.wireless_24g", eff)
    if "蓝牙" in raw or "bluetooth" in low or "ble" in low:
        return tr("conn.bluetooth", eff)
    if "无线" in raw or "wireless" in low:
        return tr("conn.wireless", eff)
    return raw
