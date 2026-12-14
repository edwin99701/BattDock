"""BattDock 任务栏常显电量条（可选原生 WinForms + Win32 非激活工具窗，Win10/11 通用）。

核心设计原则：
1. 极简无电池框排版：横向排列最多前 4 台已连接外设（按用户排序，休眠期沿用第 1 阶段保留上次有效电量不变灰），
   每台仅显示 16×16px 图标 + 百分比（如 85%，不画电池外框），低电量标预警色，充电时数字后紧跟精致绿色小闪电。
2. 统一设备图标与圆角头像：直接复用 device_icons.render_custom_or_device_icon_pil()——内置图标自适应浅/深色任务栏
   渲染单色极简剪影，用户上传自定义图片保持原色并做 3.5px（3～4px）柔和圆角裁切。
3. 精准锚定与动态防遮挡：锚定在主任务栏 Shell_TrayWnd 通知区 TrayNotifyWnd 左侧空白处，兼容 Win11 居中/居左与
   Win10 经典任务栏；实时检测可用宽度，空间不足时自动缩减显示设备数或临时隐藏由系统托盘兜底，绝不遮挡应用按钮。
4. 零焦点抢占、全屏避让与高可靠自愈：全程采用 WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED、ClearType
   TextRenderer.DrawText 与双缓冲绘制；遵循 Direct3D 独占全屏与全屏窗口自动隐藏；监听 WM_TASKBARCREATED /
   WM_DISPLAYCHANGE / WM_DPICHANGED / WM_SETTINGCHANGE 自动重挂；退出彻底释放 GDI 与窗体句柄，零泄漏。
"""

from __future__ import annotations

from collections import OrderedDict
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import io
import math
import os
from pathlib import Path
import sys
import threading
import time
from typing import Any, Callable, Optional
import winreg

from PIL import Image, ImageDraw, ImageFont

from .app_config import detect_windows_light_taskbar
from .device_icons import (
    canonical_device_icon_kind,
    render_custom_or_device_icon_pil,
    render_taskbar_icon_or_custom_pil,
)
from .floating_widget import (
    SW_HIDE,
    SW_SHOWNOACTIVATE,
    _apply_layered_bitmap_ui,
    apply_non_activating_tool_style,
    attach_winforms_shutdown_guard,
    is_exclusive_fullscreen_active,
    is_os_shutting_down,
    is_windows_11,
    query_user_notification_state,
    remove_shutdown_wndproc_hook,
    resolve_winforms_font_family,
    set_window_topmost_noactivate,
)
from .providers.base import KIND_OTHER, has_retained_sleep_battery
from .tray_hover_popup import get_tray_display_percent, get_tray_live_percent

# 极简无电池框排版常量（逻辑 DIP）
STRIP_MAX_DEVICES = 4
STRIP_ICON_DIP = 16
STRIP_CUSTOM_ICON_RADIUS_DIP = 3.5  # 3～4px 柔和圆角头像裁切
STRIP_ICON_TEXT_GAP_DIP = 5
STRIP_BOLT_GAP_DIP = 3
STRIP_BOLT_WIDTH_DIP = 8
STRIP_BOLT_HEIGHT_DIP = 11
STRIP_ITEM_GAP_DIP = 12
STRIP_PAD_X_DIP = 10
STRIP_HEIGHT_DIP = 30
STRIP_RADIUS_DIP = 6
STRIP_FONT_PX = 13
STRIP_SAFE_GAP_LEFT_DIP = 12
STRIP_SAFE_GAP_RIGHT_DIP = 6

WATCHDOG_INTERVAL_SEC = 0.18  # 180ms 低开销快速监测（第三方任务栏挂件/通知区变化 <200ms 响应，绝不依赖 25s 电量轮询）
GEOMETRY_SYNC_EVERY_TICKS = 6  # 每 6 个轻量周期（约 1.08s）执行一次完整任务栏几何防遮挡复检
REANCHOR_RETRY_DELAYS_SEC: tuple[float, ...] = (0.20, 0.80, 1.80)
FAST_SNAP_DELAYS_SEC: tuple[float, ...] = (0.04, 0.11, 0.24, 0.42)  # 开关切换隐藏托盘图标后快速秒回填贴齐通知区
SLIDE_ANIM_MIN_DELTA_PX = 4  # 目标 X 坐标变化超过 4px 时启用丝滑 Ease-Out 位移插值
SLIDE_ANIM_DURATION_SEC = 0.14  # 140ms 轻量 Cubic Ease-Out 平滑位移（零重绘、无回弹）
SLIDE_ANIM_FRAME_MS = 15  # 约 60fps UI 线程位移步进
WINEVENT_DEBOUNCE_SEC = 0.025  # Win32 任务栏窗口事件防抖合并（25ms）
MAX_ICON_CACHE_ENTRIES = 32
MAX_FONT_CACHE_ENTRIES = 12

# Win32 消息与事件钩子常量（与 tray_icon.py 保持一致）
WM_SETTINGCHANGE = 0x001A
WM_DISPLAYCHANGE = 0x007E
WM_DPICHANGED = 0x02E0
if sys.platform == "win32":
    try:
        WM_TASKBARCREATED = int(ctypes.windll.user32.RegisterWindowMessageW("TaskbarCreated") or 0)
    except Exception:
        WM_TASKBARCREATED = 0
else:
    WM_TASKBARCREATED = 0

# Win32 窗口查询、SetWindowPos 与 SetWinEventHook 常量
_GW_HWNDPREV = 3
_GW_OWNER = 4
_GWL_STYLE = -16
_GWL_EXSTYLE = -20
_WS_VISIBLE = 0x10000000
_WS_EX_TOOLWINDOW = 0x00000080
_WS_EX_APPWINDOW = 0x00040000
_WS_EX_LAYERED = 0x00080000
_LWA_ALPHA = 0x00000002
_DWMWA_EXTENDED_FRAME_BOUNDS = 9
_DWMWA_CLOAKED = 14
_MONITOR_DEFAULTTONEAREST = 2
_SWP_NOSIZE = 0x0001
_SWP_NOZORDER = 0x0004
_SWP_NOACTIVATE = 0x0010
_SWP_MOVE_ONLY = _SWP_NOSIZE | _SWP_NOZORDER | _SWP_NOACTIVATE
_OBJID_WINDOW = 0
_EVENT_OBJECT_SHOW = 0x8002
_EVENT_OBJECT_HIDE = 0x8003
_EVENT_OBJECT_LOCATIONCHANGE = 0x800B
_WINEVENT_OUTOFCONTEXT = 0x0000
_WINEVENT_SKIPOWNPROCESS = 0x0002

# 充电绿色小闪电归一化 6 点矢量路径（紧跟百分比后，无电池外框）
_BOLT_NORM_POINTS: tuple[tuple[float, float], ...] = (
    (0.58, 0.02),
    (0.08, 0.56),
    (0.47, 0.56),
    (0.36, 0.98),
    (0.92, 0.42),
    (0.52, 0.42),
)

# 系统任务栏全宽容器或背景桥接类（不作为局部障碍边界）
_TASKBAR_CONTAINER_CLASSES = frozenset({
    "ReBarWindow32",
    "Windows.UI.Composition.DesktopWindowContentBridge",
    "DesktopWindowXamlSource",
    "TrayNotifyWnd",
    "MSTaskSwWClass",
    "MSTaskListWClass",
})

# Windows 原生任务栏按钮与输入法/搜索子控件类（绝不误判为第三方占位挂件）
_NATIVE_TASKBAR_BUTTON_CLASSES = frozenset({
    "Start",
    "TrayButton",
    "TrayShowDesktopButtonWClass",
    "TrayDummySearchControl",
    "Taskbar.TaskListButton",
    "Windows.UI.Input.InputSite.WindowClass",
    "CiceroUIWndFrame",
    "Button",
})

# 扫描第三方任务栏悬浮模式/播控条/歌词插件顶层窗时需忽略的系统窗口类
_IGNORED_TOPLEVEL_CLASSES = frozenset({
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Progman",
    "WorkerW",
    "#32768",
    "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland",
    "Windows.UI.Core.CoreWindow",
    "ApplicationFrameWindow",
    "TaskListThumbnailWnd",
    "tooltips_class32",
    "IME",
    "MSCTFIME UI",
    "EdgeUiInputTopWndClass",
    "EdgeUiInputWndClass",
    "NativeHWNDHost",
    "XamlExplorerHostIslandWindow",
    "StartMenuExperienceHost",
    "SearchHost",
    "SearchApp",
    "MultitaskingViewFrame",
})

# 仅在弹出右键菜单时暂不争夺 Z-order；点击 Shell_TrayWnd 或 ^ 托盘折叠窗绝不抑制电量条浮回任务栏上方
_SYSTEM_FLYOUT_CLASSES = frozenset({
    "#32768",
})

# 系统任务栏、开始菜单与搜索浮层窗口（按 Win 键唤出时置于全屏应用之上，不算全屏遮挡源）
_TASKBAR_OR_START_CLASSES = frozenset({
    "Shell_TrayWnd",
    "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow",
    "StartMenuExperienceHost",
    "SearchHost",
    "SearchApp",
    "XamlExplorerHostIslandWindow",
    "NotifyIconOverflowWindow",
    "TopLevelWindowForOverflowXamlIsland",
    "TaskListThumbnailWnd",
    "MultitaskingViewFrame",
})

_TASKBAR_OR_START_PROCESSES = frozenset({
    "startmenuexperiencehost.exe",
    "searchhost.exe",
    "searchapp.exe",
    "shellexperiencehost.exe",
    "searchui.exe",
})

_NON_OCCLUDING_SYSTEM_CLASSES = frozenset({
    "Progman",
    "WorkerW",
    "#32768",
    "tooltips_class32",
    "IME",
    "MSCTFIME UI",
    "EdgeUiInputTopWndClass",
    "EdgeUiInputWndClass",
}) | _TASKBAR_OR_START_CLASSES

_PINNED_COUNT_CACHE: tuple[float, int] = (0.0, 0)


@dataclass(frozen=True)
class TaskbarStripItem:
    """任务栏常显电量条单台设备渲染数据模型（极简无电池框：仅 16×16 图标 + 百分比 + 充电闪电）。"""

    device_id: str
    kind: str
    percent: Optional[int]
    charging: bool
    full: bool
    asleep: bool
    retained_sleep: bool
    value_text: str
    show_bolt: bool
    low_tier: str = ""
    custom_icon: str = ""
    color_role: str = "normal"  # normal | tier1 | tier2 | tier3 | muted


@dataclass(frozen=True)
class TaskbarGeometry:
    """主任务栏 Shell_TrayWnd 与通知区 TrayNotifyWnd 的实时几何快照。"""

    taskbar_hwnd: int
    taskbar_rect: tuple[int, int, int, int]
    notify_rect: Optional[tuple[int, int, int, int]]
    occupied_left_x: int
    right_anchor_x: int
    scale: float
    is_win11: bool
    taskbar_align: str  # center | left
    is_horizontal: bool
    is_visible: bool
    occluded_by_fullscreen: bool = False
    obstacles: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class TaskbarStripPlacement:
    """动态防遮挡布局计算结果（含缩减后可见设备与退避原因）。"""

    visible: bool
    reason: str
    rect: Optional[tuple[int, int, int, int]]  # (x, y, w, h)
    visible_items: tuple[TaskbarStripItem, ...]
    available_width_px: int
    required_width_px: int


@dataclass(frozen=True)
class TaskbarCandidateWindow:
    """任务栏子窗或顶层窗的候选探测快照（用于无副作用的第三方任务栏挂件过滤与单测验证）。"""

    hwnd: int
    pid: int
    class_name: str
    rect: tuple[int, int, int, int]  # (left, top, right, bottom)
    is_child: bool = False
    is_visible: bool = True
    is_minimized: bool = False
    is_cloaked: bool = False
    alpha: int = 255
    is_explorer_process: bool = False
    inside_notify: bool = False
    inside_tasklist: bool = False
    owner_hwnd: int = 0


def compute_slide_animation_x(
    start_x: int,
    target_x: int,
    elapsed_sec: float,
    duration_sec: float = SLIDE_ANIM_DURATION_SEC,
) -> tuple[int, bool]:
    """计算 Cubic Ease-Out 水平平滑位移插值坐标，返回 (cur_x, finished)，严格单调无回弹。"""
    dur = float(duration_sec or 0.0)
    if dur <= 0.0 or start_x == target_x:
        return int(target_x), True
    t = max(0.0, min(1.0, float(elapsed_sec) / dur))
    eased = 1.0 - ((1.0 - t) ** 3)
    cur_x = int(round(start_x + (target_x - start_x) * eased))
    if t >= 1.0:
        return int(target_x), True
    return cur_x, False


def move_window_pos_noactivate(hwnd: int, x: int, y: int) -> bool:
    """仅移动窗口坐标（SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE），零重建、零重绘、不抢焦点。"""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        return bool(
            ctypes.windll.user32.SetWindowPos(
                wintypes.HWND(int(hwnd)),
                None,
                int(x),
                int(y),
                0,
                0,
                _SWP_MOVE_ONLY,
            )
        )
    except Exception:
        return False


def extract_third_party_taskbar_obstacles(
    candidates: list[TaskbarCandidateWindow] | tuple[TaskbarCandidateWindow, ...],
    taskbar_rect: tuple[int, int, int, int],
    notify_rect: tuple[int, int, int, int],
    *,
    own_pid: int,
    exclude_hwnd: int = 0,
    taskbar_hwnd: int = 0,
    scale: float = 1.0,
) -> tuple[tuple[tuple[int, int], ...], int]:
    """从任务栏内部子窗与顶层贴靠窗候选中，精准提取托盘左侧第三方占位区间与左侧系统控件右边界。

    垂直接触判定采用与 taskbar_rect 的垂直交集高度（>= 任务栏高度 50%，窗口总高 <= 任务栏高度 2.0 倍；
    对 owner == taskbar_hwnd 的任务栏专属挂件进一步放行），兼容汽水音乐等底边略超出屏幕底沿的播控条，
    同时严格排除 BattDock 自身窗口、Windows 原生任务栏容器/按钮、桌面窗口与普通桌面/最大化窗口。
    """
    tb_l, tb_t, tb_r, tb_b = taskbar_rect
    tb_w = tb_r - tb_l
    tb_h = tb_b - tb_t
    if tb_w <= 0 or tb_h <= 0:
        return (), tb_l

    sc = max(0.75, min(3.0, float(scale or 1.0)))
    notify_l = int(notify_rect[0])
    tb_mid_x = tb_l + tb_w // 2
    max_widget_w = int(tb_w * 0.72)
    max_overlay_h = max(tb_h + int(round(24 * sc)), int(round(tb_h * 2.0)))
    max_owned_h = max(max_overlay_h, int(round(tb_h * 2.25)))
    min_v_overlap = max(10, int(round(tb_h * 0.5)))
    min_owned_v_overlap = max(10, int(round(tb_h * 0.35)))
    # 允许底边超出屏幕底沿（如汽水音乐 1036..1100），但顶边不能远离任务栏上方太高以免误伤独立桌面浮窗
    min_top_y = tb_t - max(int(round(tb_h * 0.75)), int(round(24 * sc)))

    left_controls_right = tb_l
    raw_obstacles: list[tuple[int, int]] = []

    for c in candidates or ():
        if not c.is_visible or c.is_minimized or c.is_cloaked or c.alpha <= 0:
            continue
        if c.hwnd and exclude_hwnd and int(c.hwnd) == int(exclude_hwnd):
            continue
        if own_pid and c.pid and int(c.pid) == int(own_pid):
            continue
        if c.inside_notify or c.inside_tasklist:
            continue

        cl, ct, cr, cb = c.rect
        cw = cr - cl
        ch = cb - ct
        if cw <= 0 or ch <= 0:
            continue

        cls = str(c.class_name or "")

        if c.is_child:
            if cls in _TASKBAR_CONTAINER_CLASSES:
                continue
            if cw < 16 or ch < 12 or cw >= max_widget_w:
                continue
            # 必须与任务栏区域垂直相交且左边界位于通知区左侧
            if cb <= tb_t or ct >= tb_b or cl >= notify_l - 2 or cr <= tb_l + 4:
                continue
            if cls in _NATIVE_TASKBAR_BUTTON_CLASSES:
                # 原生开始/搜索/任务视图按钮仅用于估计左侧占用，绝不误判为托盘左侧第三方占位窗
                if cr <= tb_mid_x and cw < int(tb_w * 0.45):
                    left_controls_right = max(left_controls_right, cr)
                continue
            # 非 explorer.exe 的第三方任务栏子窗（如 TrafficMonitor / 播控条 DeskBand）一律视为第三方占位
            if not c.is_explorer_process and c.pid != 0:
                raw_obstacles.append((cl, min(cr, notify_l)))
            elif cr <= tb_mid_x and cw < int(tb_w * 0.45):
                left_controls_right = max(left_controls_right, cr)
            else:
                raw_obstacles.append((cl, min(cr, notify_l)))
        else:
            if cls in _IGNORED_TOPLEVEL_CLASSES:
                continue
            if cw < 24 or cw >= max_widget_w or ch < 14:
                continue
            if cr <= tb_l + 4 or cl >= notify_l - 2:
                continue
            owned_by_taskbar = bool(taskbar_hwnd and c.owner_hwnd and int(c.owner_hwnd) == int(taskbar_hwnd))
            v_overlap = min(cb, tb_b) - max(ct, tb_t)
            if owned_by_taskbar:
                if ch > max_owned_h or v_overlap < min_owned_v_overlap:
                    continue
            else:
                if ch > max_overlay_h or v_overlap < min_v_overlap:
                    continue
                if ct < min_top_y:
                    continue
            raw_obstacles.append((cl, min(cr, notify_l)))

    merged = _merge_horizontal_intervals(raw_obstacles, min_bound=tb_l, max_bound=notify_l)
    return merged, left_controls_right


def _strip_palette(light_taskbar: bool) -> dict[str, Any]:
    """返回自适应 Windows 浅/深色任务栏的高对比极简视觉配色（平时纯透明无灰框，悬停细腻原生微底色）。"""
    if light_taskbar:
        return {
            "bg": (0, 0, 0),
            "border": (214, 220, 230),
            "hover_bg": (0, 0, 0, 15),
            "hover_border": (0, 0, 0, 16),
            "text": (27, 27, 27),
            "icon": (27, 27, 27),
            "muted": (118, 124, 134),
            "tier1": (161, 98, 7),
            "tier2": (180, 83, 9),
            "tier3": (196, 43, 28),
            "bolt": (22, 163, 74),
            "alpha": 1.0,
        }
    return {
        "bg": (0, 0, 0),
        "border": (56, 63, 76),
        "hover_bg": (255, 255, 255, 22),
        "hover_border": (255, 255, 255, 24),
        "text": (255, 255, 255),
        "icon": (255, 255, 255),
        "muted": (168, 174, 184),
        "tier1": (251, 191, 36),
        "tier2": (245, 158, 11),
        "tier3": (248, 113, 113),
        "bolt": (34, 197, 94),
        "alpha": 1.0,
    }


def _strip_value_rgb(item: TaskbarStripItem, pal: dict[str, Any]) -> tuple[int, int, int]:
    """根据设备电量等级返回百分比文字颜色（休眠保留电量不变灰）。"""
    role = item.color_role
    if role == "tier3":
        return pal["tier3"]
    if role == "tier2":
        return pal["tier2"]
    if role == "tier1":
        return pal["tier1"]
    if role == "muted":
        return pal["muted"]
    return pal["text"]


def build_taskbar_strip_items(
    devices: list[Any],
    *,
    hidden_ids: Optional[set[str]] = None,
    tier_lookup: Optional[Callable[[str], tuple[int, int, int]]] = None,
    held_mouse_percents: Optional[dict[str, int]] = None,
    custom_icons: Optional[dict[str, str]] = None,
    max_devices: int = STRIP_MAX_DEVICES,
) -> list[TaskbarStripItem]:
    """将已按用户排序的设备列表转换为任务栏电量条渲染项（仅已连接外设，最多前 4 台）。"""
    hidden = hidden_ids or set()
    held_map = held_mouse_percents or {}
    icon_map = custom_icons or {}
    limit = max(1, min(STRIP_MAX_DEVICES, int(max_devices)))
    items: list[TaskbarStripItem] = []

    for dev in devices or []:
        did = str(getattr(dev, "device_id", "") or "")
        if did in hidden:
            continue
        if not bool(getattr(dev, "connected", False)):
            continue
        live_pct = get_tray_live_percent(dev)
        retained_sleep = has_retained_sleep_battery(dev)
        disp_pct = get_tray_display_percent(dev, held_map)
        asleep = bool(getattr(dev, "asleep", False))
        charging = live_pct is not None and bool(getattr(dev, "charging", False))
        full = live_pct is not None and bool(getattr(dev, "full", False))
        low_tier = ""

        if disp_pct is None:
            value_text = "—"
            color_role = "muted"
        else:
            value_text = f"{disp_pct}%"
            t1, t2, t3 = tier_lookup(did) if tier_lookup is not None else (30, 20, 10)
            if disp_pct <= t3:
                low_tier = "tier3"
            elif disp_pct <= t2:
                low_tier = "tier2"
            elif disp_pct <= t1:
                low_tier = "tier1"
            # 休眠保留有效电量与在线设备使用一致色阶，不主动变灰
            color_role = low_tier or "normal"

        items.append(
            TaskbarStripItem(
                device_id=did,
                kind=canonical_device_icon_kind(getattr(dev, "kind", KIND_OTHER)),
                percent=disp_pct,
                charging=charging,
                full=full,
                asleep=asleep,
                retained_sleep=bool(retained_sleep and live_pct is None and disp_pct is not None),
                value_text=value_text,
                show_bolt=bool(charging and not full),
                low_tier=low_tier,
                custom_icon=str(icon_map.get(did, "") or ""),
                color_role=color_role,
            )
        )
        if len(items) >= limit:
            break
    return items


def _default_measure_text_dip(text: str) -> float:
    """无 WinForms 时的确定性逻辑宽度估算（等宽数字约 7.2 DIP/字，% 约 10 DIP）。"""
    if not text:
        return 0.0
    total = 0.0
    for ch in text:
        if ch.isdigit():
            total += 7.2
        elif ch == "%":
            total += 10.2
        elif ch == "—":
            total += 12.0
        else:
            total += 7.5
    return total + 1.0


def compute_strip_item_width_dip(
    item: TaskbarStripItem,
    measure_text_dip: Optional[Callable[[str], float]] = None,
) -> float:
    """计算单台设备项的逻辑宽度（16px 图标 + 间距 + 百分比 + 可选充电小闪电，无电池框）。"""
    meas = measure_text_dip or _default_measure_text_dip
    text_w = max(12.0, float(meas(item.value_text)))
    width = float(STRIP_ICON_DIP) + float(STRIP_ICON_TEXT_GAP_DIP) + text_w
    if item.show_bolt:
        width += float(STRIP_BOLT_GAP_DIP) + float(STRIP_BOLT_WIDTH_DIP)
    return width


def compute_strip_logical_size(
    items: list[TaskbarStripItem] | tuple[TaskbarStripItem, ...],
    measure_text_dip: Optional[Callable[[str], float]] = None,
) -> tuple[int, int]:
    """计算任务栏常显电量条的逻辑宽高（DIP）。"""
    if not items:
        return 0, STRIP_HEIGHT_DIP
    item_widths = [compute_strip_item_width_dip(it, measure_text_dip=measure_text_dip) for it in items]
    gaps = float(STRIP_ITEM_GAP_DIP) * max(0, len(items) - 1)
    total_w = float(STRIP_PAD_X_DIP * 2) + sum(item_widths) + gaps
    return int(math.ceil(total_w)), STRIP_HEIGHT_DIP


def _merge_horizontal_intervals(
    intervals: list[tuple[int, int]] | tuple[tuple[int, int], ...],
    *,
    min_bound: int,
    max_bound: int,
) -> tuple[tuple[int, int], ...]:
    """裁剪并合并重叠/相邻的水平障碍区间，输出有序互不相交区间元组。"""
    cleaned: list[tuple[int, int]] = []
    for l_raw, r_raw in intervals or ():
        l = max(int(min_bound), int(l_raw))
        r = min(int(max_bound), int(r_raw))
        if r > l:
            cleaned.append((l, r))
    if not cleaned:
        return ()
    cleaned.sort()
    merged: list[tuple[int, int]] = [cleaned[0]]
    for l, r in cleaned[1:]:
        prev_l, prev_r = merged[-1]
        if l <= prev_r:
            merged[-1] = (prev_l, max(prev_r, r))
        else:
            merged.append((l, r))
    return tuple(merged)


def _subtract_obstacles_from_span(
    span_left: int,
    span_right: int,
    obstacles: tuple[tuple[int, int], ...],
    pad_px: int = 0,
) -> list[tuple[int, int]]:
    """从 [span_left, span_right] 中扣除全部第三方任务栏障碍物区间（含安全间距），返回无遮挡可用段列表。"""
    if span_right <= span_left:
        return []
    if not obstacles:
        return [(span_left, span_right)]
    padded = _merge_horizontal_intervals(
        [(l - pad_px, r + pad_px) for l, r in obstacles],
        min_bound=span_left,
        max_bound=span_right,
    )
    if not padded:
        return [(span_left, span_right)]
    free: list[tuple[int, int]] = []
    cur = span_left
    for obs_l, obs_r in padded:
        if obs_l > cur:
            free.append((cur, obs_l))
        cur = max(cur, obs_r)
    if span_right > cur:
        free.append((cur, span_right))
    return free


def compute_taskbar_strip_placement(
    items: list[TaskbarStripItem] | tuple[TaskbarStripItem, ...],
    geom: Optional[TaskbarGeometry],
    *,
    enabled: bool = True,
    fullscreen_active: bool = False,
    measure_text_dip: Optional[Callable[[str], float]] = None,
) -> TaskbarStripPlacement:
    """根据主任务栏几何、第三方任务栏插件障碍物与实时可用宽度，计算防遮挡停靠位置与自适应可见设备数。

    会主动避开 QQ 音乐任务栏模式 / 网易云歌词 / TrafficMonitor / DeskBand 等第三方任务栏栏位；
    空间不足时自动从后向前缩减设备数量（4 -> 3 -> 2 -> 1）；若连 1 台也无法在任何无遮挡区段安全放下，
    则返回 visible=False 由系统托盘兜底。
    """
    if not enabled:
        return TaskbarStripPlacement(False, "disabled", None, (), 0, 0)
    if fullscreen_active:
        return TaskbarStripPlacement(False, "fullscreen", None, (), 0, 0)
    if not items:
        return TaskbarStripPlacement(False, "no_devices", None, (), 0, 0)
    if geom is None or not geom.is_visible:
        return TaskbarStripPlacement(False, "taskbar_unavailable", None, (), 0, 0)
    if geom.occluded_by_fullscreen:
        return TaskbarStripPlacement(False, "fullscreen", None, (), 0, 0)
    if not geom.is_horizontal:
        return TaskbarStripPlacement(False, "vertical_taskbar", None, (), 0, 0)

    tb_l, tb_t, tb_r, tb_b = geom.taskbar_rect
    tb_w = tb_r - tb_l
    tb_h = tb_b - tb_t
    if tb_w <= 0 or tb_h <= 0 or geom.notify_rect is None:
        return TaskbarStripPlacement(False, "taskbar_unavailable", None, (), 0, 0)

    scale = max(0.75, min(3.0, float(geom.scale or 1.0)))
    safe_left_px = int(round(STRIP_SAFE_GAP_LEFT_DIP * scale))
    obs_pad_px = int(round(STRIP_SAFE_GAP_RIGHT_DIP * scale))
    min_x = max(tb_l + safe_left_px, int(geom.occupied_left_x) + safe_left_px)
    max_right = min(tb_r, int(geom.right_anchor_x))
    free_spans = _subtract_obstacles_from_span(min_x, max_right, geom.obstacles, pad_px=obs_pad_px)
    avail_w = max((seg_r - seg_l for seg_l, seg_r in free_spans), default=0)

    capped = list(items[:STRIP_MAX_DEVICES])
    min_needed_px = 0
    for count in range(len(capped), 0, -1):
        subset = capped[:count]
        w_dip, h_dip = compute_strip_logical_size(subset, measure_text_dip=measure_text_dip)
        req_w = max(1, int(math.ceil(w_dip * scale)))
        min_needed_px = req_w
        # 在全部无遮挡可用区段中，优先选择最靠右（紧邻通知区）且放得下的区段
        fitting = [seg for seg in free_spans if (seg[1] - seg[0]) >= req_w]
        if fitting:
            seg_l, seg_r = fitting[-1]
            strip_h = min(max(22, int(round(h_dip * scale))), max(22, tb_h - int(round(6 * scale))))
            x = max(seg_l, seg_r - req_w)
            y = tb_t + max(0, (tb_h - strip_h) // 2)
            return TaskbarStripPlacement(
                visible=True,
                reason="ok",
                rect=(int(x), int(y), int(req_w), int(strip_h)),
                visible_items=tuple(subset),
                available_width_px=avail_w,
                required_width_px=req_w,
            )

    return TaskbarStripPlacement(
        visible=False,
        reason="insufficient_space",
        rect=None,
        visible_items=(),
        available_width_px=avail_w,
        required_width_px=min_needed_px,
    )


def estimate_occupied_left_x(
    taskbar_rect: tuple[int, int, int, int],
    notify_rect: tuple[int, int, int, int],
    *,
    scale: float,
    is_win11: bool,
    taskbar_align: str,
    left_controls_right: int = 0,
    tasklist_rect: Optional[tuple[int, int, int, int]] = None,
    app_button_count: int = 0,
    search_mode: int = 1,
    taskbar_glom_level: int = 0,
) -> int:
    """保守估算主任务栏左侧应用按钮与系统控件占用的最右端 X 坐标（物理像素）。

    兼容三种任务栏布局：
    - Win11 居中任务栏（TaskbarAl == 1）：围绕屏幕中线对称展开；
    - Win11 居左任务栏（TaskbarAl == 0）：自左向右依次展开；
    - Win10 经典任务栏：尊重 Start/Search/TaskView 控件边界及合并/不合并按钮宽度。
    """
    tb_l, _tb_t, tb_r, _tb_b = taskbar_rect
    tb_w = max(0, tb_r - tb_l)
    sc = max(0.75, min(3.0, float(scale or 1.0)))
    btn_count = max(0, int(app_button_count))
    occupied = max(tb_l, int(left_controls_right or tb_l))

    # 若 MSTaskSwWClass / MSTaskListWClass 实际宽度显著小于剩余任务栏宽度，说明其已紧贴按钮群组
    if tasklist_rect is not None:
        tl_l, _tl_t, tl_r, _tl_b = tasklist_rect
        tl_w = max(0, tl_r - tl_l)
        span_w = max(1, notify_rect[0] - tb_l)
        if tl_w > 0 and tl_w < int(span_w * 0.78):
            occupied = max(occupied, tl_r)

    if is_win11:
        # Win11 搜索框样式：0 隐藏，1 图标，2 搜索框，3 图标+标签
        search_dip = 0.0 if search_mode == 0 else (208.0 if search_mode == 2 else (112.0 if search_mode == 3 else 44.0))
        # 开始按钮 + 搜索 + 任务视图基础槽位 + 每个固定/打开应用约 46 DIP（含少量安全裕量）
        base_chrome_dip = 96.0 + search_dip
        cluster_w_px = int(math.ceil((base_chrome_dip + btn_count * 46.0) * sc))
        if taskbar_align == "center":
            center_x = tb_l + tb_w // 2
            centered_right = center_x + cluster_w_px // 2
            occupied = max(occupied, centered_right)
        else:
            left_start = max(tb_l, occupied)
            occupied = max(occupied, left_start + cluster_w_px)
    else:
        # Win10 经典任务栏：TaskbarGlomLevel == 2 表示从不合并（宽按钮），否则为图标按钮
        per_btn_dip = 164.0 if int(taskbar_glom_level) == 2 else 48.0
        list_start = max(occupied, tasklist_rect[0] if tasklist_rect is not None else tb_l)
        if list_start <= tb_l + int(round(40 * sc)):
            list_start = tb_l + int(round(120 * sc))
        occupied = max(occupied, list_start + int(math.ceil(btn_count * per_btn_dip * sc)))

    return min(notify_rect[0], occupied)


def detect_taskbar_alignment(is_win11_os: Optional[bool] = None) -> str:
    """读取 Win11 任务栏对齐方式（TaskbarAl: 0=left, 1=center）；Win10 固定返回 left。"""
    win11 = is_windows_11() if is_win11_os is None else bool(is_win11_os)
    if not win11 or sys.platform != "win32":
        return "left"
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced",
            0,
            winreg.KEY_READ,
        ) as key:
            val, _ = winreg.QueryValueEx(key, "TaskbarAl")
            return "left" if int(val) == 0 else "center"
    except OSError:
        return "center"


def _read_reg_dword(subkey: str, value_name: str, default: int) -> int:
    if sys.platform != "win32":
        return default
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return int(val)
    except OSError:
        return default


def _count_pinned_taskbar_shortcuts() -> int:
    """读取用户固定在任务栏的快捷方式数量（带 30 秒轻量缓存，零频繁磁盘扫描）。"""
    global _PINNED_COUNT_CACHE
    now = time.monotonic()
    ts, cached = _PINNED_COUNT_CACHE
    if now - ts < 30.0:
        return cached
    count = 0
    try:
        appdata = os.environ.get("APPDATA", "")
        if appdata:
            pinned_dir = Path(appdata) / "Microsoft" / "Internet Explorer" / "Quick Launch" / "User Pinned" / "TaskBar"
            if pinned_dir.is_dir():
                count = sum(1 for p in pinned_dir.iterdir() if p.suffix.lower() == ".lnk")
    except OSError:
        count = 0
    _PINNED_COUNT_CACHE = (now, count)
    return count


def _count_visible_taskbar_windows() -> int:
    """统计当前在任务栏拥有独立槽位的顶层可见窗口数（纯 Win32 非阻塞遍历）。"""
    if sys.platform != "win32":
        return 0
    try:
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        pids_seen: set[int] = set()
        extra_windows = 0

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _enum_cb(hwnd, _lp):
            nonlocal extra_windows
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                ex = int(user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)) & 0xFFFFFFFF
                if ex & _WS_EX_TOOLWINDOW:
                    return True
                owner = user32.GetWindow(hwnd, _GW_OWNER)
                if owner and not (ex & _WS_EX_APPWINDOW):
                    return True
                cloaked = ctypes.c_int(0)
                if dwmapi.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0:
                    if cloaked.value != 0:
                        return True
                rc = wintypes.RECT()
                if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
                    return True
                if (rc.right - rc.left) <= 0 or (rc.bottom - rc.top) <= 0:
                    return True
                pid = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                if pid.value:
                    if pid.value not in pids_seen:
                        pids_seen.add(int(pid.value))
                    else:
                        extra_windows += 1
            except Exception:
                pass
            return True

        user32.EnumWindows(_enum_cb, 0)
        # 合并模式下按进程去重，不合并模式下计入多窗
        glom = _read_reg_dword(r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "TaskbarGlomLevel", 0)
        if glom == 2:
            return len(pids_seen) + extra_windows
        return len(pids_seen)
    except Exception:
        return 0


def _query_monitor_rect_and_scale_for_hwnd(hwnd: int) -> tuple[tuple[int, int, int, int], float]:
    """查询指定窗口所在显示器的物理矩形与真实 DPI 缩放倍率。"""
    default_rect = (0, 0, 1920, 1080)
    if sys.platform != "win32" or not hwnd:
        return default_rect, 1.0
    try:
        class _MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("rcMonitor", wintypes.RECT),
                ("rcWork", wintypes.RECT),
                ("dwFlags", wintypes.DWORD),
            ]

        user32 = ctypes.windll.user32
        hmon = user32.MonitorFromWindow(wintypes.HWND(hwnd), _MONITOR_DEFAULTTONEAREST)
        mrect = default_rect
        if hmon:
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(_MONITORINFO)
            if user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                mrect = (int(mi.rcMonitor.left), int(mi.rcMonitor.top), int(mi.rcMonitor.right), int(mi.rcMonitor.bottom))
        scale = 1.0
        try:
            dpi = int(user32.GetDpiForWindow(wintypes.HWND(hwnd)) or 0)
            if dpi >= 72:
                scale = dpi / 96.0
        except Exception:
            scale = 1.0
        if scale == 1.0 and hmon:
            try:
                dx = wintypes.UINT(96)
                dy = wintypes.UINT(96)
                if ctypes.windll.shcore.GetDpiForMonitor(hmon, 0, ctypes.byref(dx), ctypes.byref(dy)) == 0 and dx.value >= 72:
                    scale = float(dx.value) / 96.0
            except Exception:
                pass
        return mrect, max(0.75, min(3.0, scale))
    except Exception:
        return default_rect, 1.0


@dataclass(frozen=True)
class TopLevelWindowProbe:
    """顶层窗口 Z-Order 采样快照，用于精确判定 Shell_TrayWnd 是否被全屏窗遮挡。"""

    hwnd: int
    class_name: str
    rect: tuple[int, int, int, int]
    process_name: str = ""
    pid: int = 0
    visible: bool = True
    iconic: bool = False
    cloaked: bool = False
    alpha: int = 255


def _query_process_basename_by_hwnd(hwnd: int) -> str:
    """轻量读取窗口所属进程短名（仅用于区分系统 StartMenu/Search 宿主进程）。"""
    if sys.platform != "win32" or not hwnd:
        return ""
    try:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        if not pid.value:
            return ""
        _PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        hproc = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid.value))
        if not hproc:
            return ""
        try:
            buf = ctypes.create_unicode_buffer(260)
            size = wintypes.DWORD(260)
            if kernel32.QueryFullProcessImageNameW(hproc, 0, buf, ctypes.byref(size)):
                return Path(buf.value).name.lower()
        finally:
            kernel32.CloseHandle(hproc)
    except Exception:
        pass
    return ""


def _rect_occludes_taskbar(
    win_rect: tuple[int, int, int, int],
    monitor_rect: tuple[int, int, int, int],
    taskbar_rect: Optional[tuple[int, int, int, int]],
) -> bool:
    """判定指定窗口矩形是否实际覆盖显示器或压住任务栏区域（排除普通停靠在工作区上方/内部的小窗）。"""
    wl, wt, wr, wb = win_rect
    ww = wr - wl
    wh = wb - wt
    if ww <= 0 or wh <= 0:
        return False
    ml, mt, mr, mb = monitor_rect
    mh = max(1, mb - mt)
    tol = 2
    if wl <= ml + tol and wt <= mt + tol and wr >= mr - tol and wb >= mb - tol:
        return True
    if taskbar_rect is not None:
        tl, tt, tr, tb = taskbar_rect
        tb_h = max(1, tb - tt)
        h_overlap = min(wr, tr) - max(wl, tl)
        min_cov_w = max(100, int((tr - tl) * 0.75))
        if (
            h_overlap >= min_cov_w
            and wt <= tt + tol
            and wb >= tb - tol
            and wh >= max(tb_h * 2, mh // 2)
        ):
            return True
    return False


def evaluate_taskbar_occlusion_state(
    tray_hwnd: int,
    monitor_rect: tuple[int, int, int, int],
    taskbar_rect: Optional[tuple[int, int, int, int]],
    zorder_windows: list[TopLevelWindowProbe] | tuple[TopLevelWindowProbe, ...],
    *,
    quns_state: int = 5,
    fg_hwnd: int = 0,
    fg_class: str = "",
    fg_process: str = "",
    own_pid: int = 0,
    exclude_hwnd: int = 0,
) -> bool:
    """结合 Win32 Z-Order 栈与 QUNS 状态判定 Shell_TrayWnd 是否被全屏窗口真实遮挡。

    - 场景 1（全屏游戏按 Win 呼出任务栏/开始菜单）：Shell_TrayWnd 与 StartMenu 跃升至游戏之上，
      Z-Order 上方无全屏窗遮挡且前台为任务栏/开始菜单，立即解除遮挡并置顶显示电量条；点回游戏立即隐藏。
    - 场景 2（无边框全屏游戏上叠放小窗播放器并点击小窗）：前景虽变为小窗，但 Z-Order 中
      底层全屏游戏仍压在 Shell_TrayWnd 之上并覆盖任务栏区域，判定为 True 保持隐藏不悬空。
    """
    start_or_tb_active = (
        (bool(tray_hwnd) and fg_hwnd == tray_hwnd)
        or (fg_class in _TASKBAR_OR_START_CLASSES)
        or (fg_process.strip().lower() in _TASKBAR_OR_START_PROCESSES)
    )

    for probe in zorder_windows:
        if tray_hwnd and probe.hwnd == tray_hwnd:
            break
        if exclude_hwnd and probe.hwnd == exclude_hwnd:
            continue
        if own_pid and probe.pid == own_pid:
            continue
        if not probe.visible or probe.iconic or probe.cloaked or probe.alpha == 0:
            continue
        if probe.class_name in _NON_OCCLUDING_SYSTEM_CLASSES:
            continue
        if probe.process_name.strip().lower() in _TASKBAR_OR_START_PROCESSES:
            continue
        if _rect_occludes_taskbar(probe.rect, monitor_rect, taskbar_rect):
            return True

    if int(quns_state) == 3:
        return not start_or_tb_active

    return False


def _collect_zorder_windows_above_taskbar(
    tray_hwnd: int,
    *,
    exclude_hwnd: int = 0,
    own_pid: int = 0,
) -> list[TopLevelWindowProbe]:
    """按 Win32 Z-Order 从顶向下采集位于 Shell_TrayWnd 之上的可见顶层窗口（到达任务栏即早停）。"""
    if sys.platform != "win32":
        return []
    probes: list[TopLevelWindowProbe] = []
    try:
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        _WS_EX_LAYERED = 0x00080000
        _LWA_ALPHA = 0x00000002

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _cb(hw, _lp):
            try:
                hw_int = int(hw)
                if tray_hwnd and hw_int == tray_hwnd:
                    probes.append(TopLevelWindowProbe(hwnd=hw_int, class_name="Shell_TrayWnd", rect=(0, 0, 0, 0)))
                    return False
                if exclude_hwnd and hw_int == exclude_hwnd:
                    return True
                if not user32.IsWindowVisible(hw) or user32.IsIconic(hw):
                    return True
                pid = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hw, ctypes.byref(pid))
                pid_val = int(pid.value or 0)
                if own_pid and pid_val == own_pid:
                    return True
                buf = ctypes.create_unicode_buffer(128)
                user32.GetClassNameW(hw, buf, 128)
                cls = buf.value
                if cls in _NON_OCCLUDING_SYSTEM_CLASSES:
                    return True
                cloaked = ctypes.c_int(0)
                if dwmapi.DwmGetWindowAttribute(hw, _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0:
                    if cloaked.value != 0:
                        return True
                alpha = 255
                ex = int(user32.GetWindowLongW(hw, _GWL_EXSTYLE)) & 0xFFFFFFFF
                if ex & _WS_EX_LAYERED:
                    cr_key = wintypes.COLORREF(0)
                    b_alpha = ctypes.c_ubyte(255)
                    dw_flags = wintypes.DWORD(0)
                    if user32.GetLayeredWindowAttributes(hw, ctypes.byref(cr_key), ctypes.byref(b_alpha), ctypes.byref(dw_flags)):
                        if (int(dw_flags.value) & _LWA_ALPHA) and int(b_alpha.value) == 0:
                            return True
                        alpha = int(b_alpha.value)
                rc = wintypes.RECT()
                if not user32.GetWindowRect(hw, ctypes.byref(rc)):
                    return True
                rect = (int(rc.left), int(rc.top), int(rc.right), int(rc.bottom))
                proc_name = _query_process_basename_by_hwnd(hw_int) if cls in ("Windows.UI.Core.CoreWindow", "ApplicationFrameWindow") else ""
                probes.append(TopLevelWindowProbe(
                    hwnd=hw_int,
                    class_name=cls,
                    rect=rect,
                    process_name=proc_name,
                    pid=pid_val,
                    visible=True,
                    iconic=False,
                    cloaked=False,
                    alpha=alpha,
                ))
            except Exception:
                pass
            return True

        user32.EnumWindows(_cb, 0)
    except Exception:
        return []
    return probes


def _is_taskbar_occluded_by_fullscreen(
    tray_hwnd: int,
    monitor_rect: tuple[int, int, int, int],
    taskbar_rect: Optional[tuple[int, int, int, int]] = None,
    exclude_hwnd: int = 0,
) -> bool:
    """检测主任务栏 Shell_TrayWnd 是否真正被全屏窗口（独占或无边框全屏）遮挡。"""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        fg = int(user32.GetForegroundWindow() or 0)
        fg_cls = ""
        fg_proc = ""
        if fg:
            buf = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(wintypes.HWND(fg), buf, 128)
            fg_cls = buf.value
            if fg_cls in ("Windows.UI.Core.CoreWindow", "ApplicationFrameWindow", "XamlExplorerHostIslandWindow"):
                fg_proc = _query_process_basename_by_hwnd(fg)

        quns = query_user_notification_state()
        probes = _collect_zorder_windows_above_taskbar(
            tray_hwnd,
            exclude_hwnd=exclude_hwnd,
            own_pid=os.getpid(),
        )
        return evaluate_taskbar_occlusion_state(
            tray_hwnd,
            monitor_rect,
            taskbar_rect,
            probes,
            quns_state=quns,
            fg_hwnd=fg,
            fg_class=fg_cls,
            fg_process=fg_proc,
            own_pid=os.getpid(),
            exclude_hwnd=exclude_hwnd,
        )
    except Exception:
        return False


def is_primary_taskbar_occluded(exclude_hwnd: int = 0) -> bool:
    """轻量检查主任务栏 Shell_TrayWnd 是否正被全屏游戏/全屏应用遮挡。"""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        tray_hwnd = int(user32.FindWindowW("Shell_TrayWnd", None) or 0)
        if not tray_hwnd:
            return is_exclusive_fullscreen_active()
        tb_rc = wintypes.RECT()
        tb_rect = None
        if user32.GetWindowRect(wintypes.HWND(tray_hwnd), ctypes.byref(tb_rc)):
            tb_rect = (int(tb_rc.left), int(tb_rc.top), int(tb_rc.right), int(tb_rc.bottom))
        mon_rect, _ = _query_monitor_rect_and_scale_for_hwnd(tray_hwnd)
        return _is_taskbar_occluded_by_fullscreen(
            tray_hwnd,
            mon_rect,
            tb_rect,
            exclude_hwnd=exclude_hwnd,
        )
    except Exception:
        return is_exclusive_fullscreen_active()


def is_hwnd_above_target(hwnd: int, target_hwnd: int) -> bool:
    """检查 hwnd 在 Z-order 中是否已位于 target_hwnd 之上（向上回溯足够深度以兼容多置顶窗）。"""
    if sys.platform != "win32" or not hwnd or not target_hwnd or hwnd == target_hwnd:
        return True
    try:
        user32 = ctypes.windll.user32
        cur = int(target_hwnd)
        for _ in range(128):
            prev = int(user32.GetWindow(wintypes.HWND(cur), _GW_HWNDPREV) or 0)
            if not prev:
                return False
            if prev == hwnd:
                return True
            cur = prev
        return False
    except Exception:
        return True


def is_system_flyout_foreground() -> bool:
    """检测当前前台是否为开始菜单/搜索/快捷设置等系统浮层，避免争夺 Z-order。"""
    if sys.platform != "win32":
        return False
    try:
        user32 = ctypes.windll.user32
        fg = int(user32.GetForegroundWindow() or 0)
        if not fg:
            return False
        buf = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(wintypes.HWND(fg), buf, 128)
        return buf.value in _SYSTEM_FLYOUT_CLASSES
    except Exception:
        return False


def _get_window_visible_rect(user32: Any, dwmapi: Any, hwnd: Any, *, prefer_dwm_bounds: bool = True) -> Optional[tuple[int, int, int, int]]:
    """读取窗口可见边界；顶层窗优先使用 DWMWA_EXTENDED_FRAME_BOUNDS 去除透明阴影虚胖。"""
    wrc = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(wrc)):
        return None
    raw = (int(wrc.left), int(wrc.top), int(wrc.right), int(wrc.bottom))
    if raw[2] <= raw[0] or raw[3] <= raw[1]:
        return None
    if prefer_dwm_bounds:
        try:
            drc = wintypes.RECT()
            if dwmapi.DwmGetWindowAttribute(
                hwnd,
                _DWMWA_EXTENDED_FRAME_BOUNDS,
                ctypes.byref(drc),
                ctypes.sizeof(drc),
            ) == 0:
                dwm = (int(drc.left), int(drc.top), int(drc.right), int(drc.bottom))
                if dwm[2] > dwm[0] and dwm[3] > dwm[1]:
                    inter_w = min(raw[2], dwm[2]) - max(raw[0], dwm[0])
                    inter_h = min(raw[3], dwm[3]) - max(raw[1], dwm[1])
                    if inter_w > 0 and inter_h > 0:
                        return dwm
        except Exception:
            pass
    return raw


def _collect_taskbar_obstacle_candidates(
    tray_hwnd: int,
    tb_rect: tuple[int, int, int, int],
    notify_hwnd: int,
    notify_rect: tuple[int, int, int, int],
    *,
    exclude_hwnd: int = 0,
    scale: float = 1.0,
) -> tuple[list[TaskbarCandidateWindow], Optional[tuple[int, int, int, int]], set[int]]:
    """一次枚举 Shell_TrayWnd 内部子窗与任务栏区域顶层贴靠窗，返回候选列表、任务列表矩形与障碍窗口 HWND 集合。"""
    user32 = ctypes.windll.user32
    dwmapi = ctypes.windll.dwmapi
    own_pid = os.getpid()
    explorer_pid_val = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(wintypes.HWND(tray_hwnd), ctypes.byref(explorer_pid_val))
    explorer_pid = int(explorer_pid_val.value)

    tb_l, tb_t, tb_r, tb_b = tb_rect
    tb_w = tb_r - tb_l
    tb_h = tb_b - tb_t
    sc = max(0.75, min(3.0, float(scale or 1.0)))
    max_widget_w = int(tb_w * 0.72)
    max_overlay_h = max(tb_h + int(round(24 * sc)), int(round(tb_h * 2.25)))
    min_raw_v_overlap = max(8, int(round(tb_h * 0.30)))

    tasklist_rect: Optional[tuple[int, int, int, int]] = None
    tasksw_hwnds: list[int] = []
    candidates: list[TaskbarCandidateWindow] = []
    matched_hwnds: set[int] = set()

    # 1. 先定位 MSTaskSwWClass / MSTaskListWClass，避免误把任务栏应用按钮区当成第三方障碍物
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _find_tasksw(ch, _lp):
        nonlocal tasklist_rect
        try:
            if not user32.IsWindowVisible(ch):
                return True
            buf = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(ch, buf, 128)
            cls = buf.value
            if cls in ("MSTaskSwWClass", "MSTaskListWClass"):
                tasksw_hwnds.append(int(ch))
                crc = wintypes.RECT()
                if user32.GetWindowRect(ch, ctypes.byref(crc)) and crc.right > crc.left and crc.bottom > crc.top:
                    tasklist_rect = (int(crc.left), int(crc.top), int(crc.right), int(crc.bottom))
        except Exception:
            pass
        return True

    user32.EnumChildWindows(wintypes.HWND(tray_hwnd), _find_tasksw, 0)

    # 2. 扫描 Shell_TrayWnd / ReBarWindow32 内部子窗（捕获 TrafficMonitor 等 DeskBand / SetParent 挂件）
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _inspect_child(ch, _lp):
        try:
            ch_int = int(ch)
            if ch_int == exclude_hwnd or not user32.IsWindowVisible(ch):
                return True
            inside_notify = bool(notify_hwnd and (ch_int == notify_hwnd or user32.IsChild(wintypes.HWND(notify_hwnd), ch)))
            if inside_notify:
                return True
            inside_tasklist = any(ch_int == tsw or user32.IsChild(wintypes.HWND(tsw), ch) for tsw in tasksw_hwnds)
            if inside_tasklist:
                return True
            pid_v = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(ch, ctypes.byref(pid_v))
            pid_int = int(pid_v.value)
            if pid_int == own_pid:
                return True
            buf = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(ch, buf, 128)
            cls = buf.value
            if cls in _TASKBAR_CONTAINER_CLASSES:
                return True
            rect = _get_window_visible_rect(user32, dwmapi, ch, prefer_dwm_bounds=False)
            if rect is None:
                return True
            candidates.append(
                TaskbarCandidateWindow(
                    hwnd=ch_int,
                    pid=pid_int,
                    class_name=cls,
                    rect=rect,
                    is_child=True,
                    is_visible=True,
                    is_explorer_process=(explorer_pid != 0 and pid_int == explorer_pid),
                )
            )
        except Exception:
            pass
        return True

    user32.EnumChildWindows(wintypes.HWND(tray_hwnd), _inspect_child, 0)

    # 3. 扫描顶层可见贴靠窗（捕获汽水音乐任务栏播控条、QQ/网易云迷你条、TrafficMonitor 悬浮条等）
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _inspect_toplevel(hw, _lp):
        try:
            hw_int = int(hw)
            if hw_int == tray_hwnd or hw_int == exclude_hwnd or not user32.IsWindowVisible(hw):
                return True
            if user32.IsIconic(hw):
                return True
            pid_v = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hw, ctypes.byref(pid_v))
            pid_int = int(pid_v.value)
            if pid_int == own_pid:
                return True
            # 先按 GetWindowRect 垂直交集粗筛，排除全屏/桌面/非任务栏区域窗口，兼容底边超出任务栏底沿的挂件
            wrc = wintypes.RECT()
            if not user32.GetWindowRect(hw, ctypes.byref(wrc)):
                return True
            raw_w = int(wrc.right) - int(wrc.left)
            raw_h = int(wrc.bottom) - int(wrc.top)
            if raw_w < 24 or raw_w >= max_widget_w + 48 or raw_h < 14 or raw_h > max_overlay_h + 24:
                return True
            raw_v_overlap = min(int(wrc.bottom), tb_b) - max(int(wrc.top), tb_t)
            if raw_v_overlap < min_raw_v_overlap:
                return True
            cloaked = ctypes.c_int(0)
            if dwmapi.DwmGetWindowAttribute(hw, _DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)) == 0:
                if cloaked.value != 0:
                    return True
            buf = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(hw, buf, 128)
            cls = buf.value
            if cls in _IGNORED_TOPLEVEL_CLASSES:
                return True
            alpha_val = 255
            ex = int(user32.GetWindowLongW(hw, _GWL_EXSTYLE)) & 0xFFFFFFFF
            if ex & _WS_EX_LAYERED:
                cr_key = wintypes.COLORREF(0)
                b_alpha = ctypes.c_ubyte(255)
                dw_flags = wintypes.DWORD(0)
                if user32.GetLayeredWindowAttributes(hw, ctypes.byref(cr_key), ctypes.byref(b_alpha), ctypes.byref(dw_flags)):
                    if int(dw_flags.value) & _LWA_ALPHA:
                        alpha_val = int(b_alpha.value)
                        if alpha_val <= 0:
                            return True
            rect = _get_window_visible_rect(user32, dwmapi, hw, prefer_dwm_bounds=True)
            if rect is None:
                return True
            owner_hwnd = int(user32.GetWindow(hw, _GW_OWNER) or 0)
            candidates.append(
                TaskbarCandidateWindow(
                    hwnd=hw_int,
                    pid=pid_int,
                    class_name=cls,
                    rect=rect,
                    is_child=False,
                    is_visible=True,
                    is_minimized=False,
                    is_cloaked=False,
                    alpha=alpha_val,
                    is_explorer_process=(explorer_pid != 0 and pid_int == explorer_pid),
                    owner_hwnd=owner_hwnd,
                )
            )
            if rect[0] < notify_rect[0] - 2 and rect[2] > tb_l + 4:
                matched_hwnds.add(hw_int)
        except Exception:
            pass
        return True

    user32.EnumWindows(_inspect_toplevel, 0)
    for c in candidates:
        if c.is_child and c.hwnd and not c.is_explorer_process:
            matched_hwnds.add(int(c.hwnd))
    return candidates, tasklist_rect, matched_hwnds


def _probe_taskbar_obstacles_fast(
    tray_hwnd: int,
    tb_rect: tuple[int, int, int, int],
    notify_hwnd: int,
    notify_rect: tuple[int, int, int, int],
    *,
    exclude_hwnd: int = 0,
    scale: float = 1.0,
) -> tuple[tuple[tuple[int, int], ...], set[int]]:
    """轻量级（<1ms）托盘左侧第三方占位窗口快速探测，供 180ms 监测与 WinEvent 触发即时比对。"""
    if sys.platform != "win32" or not tray_hwnd:
        return (), set()
    try:
        candidates, _tasklist_rect, matched_hwnds = _collect_taskbar_obstacle_candidates(
            tray_hwnd,
            tb_rect,
            notify_hwnd,
            notify_rect,
            exclude_hwnd=exclude_hwnd,
            scale=scale,
        )
        obstacles, _left = extract_third_party_taskbar_obstacles(
            candidates,
            tb_rect,
            notify_rect,
            own_pid=os.getpid(),
            exclude_hwnd=exclude_hwnd,
            taskbar_hwnd=tray_hwnd,
            scale=scale,
        )
        return obstacles, matched_hwnds
    except Exception:
        return (), set()


def query_primary_taskbar_geometry(exclude_hwnd: int = 0) -> Optional[TaskbarGeometry]:
    """查询 Windows 主任务栏 Shell_TrayWnd、通知区 TrayNotifyWnd 及第三方任务栏插件障碍物快照。"""
    if sys.platform != "win32":
        return None
    try:
        user32 = ctypes.windll.user32
        own_pid = os.getpid()
        tray_hwnd = int(user32.FindWindowW("Shell_TrayWnd", None) or 0)
        if not tray_hwnd:
            return None
        tb_visible = bool(user32.IsWindowVisible(wintypes.HWND(tray_hwnd)))
        tb_rc = wintypes.RECT()
        if not user32.GetWindowRect(wintypes.HWND(tray_hwnd), ctypes.byref(tb_rc)):
            return None
        tb_rect = (int(tb_rc.left), int(tb_rc.top), int(tb_rc.right), int(tb_rc.bottom))
        tb_l, tb_t, tb_r, tb_b = tb_rect
        tb_w = tb_r - tb_l
        tb_h = tb_b - tb_t
        if tb_w <= 0 or tb_h <= 0:
            return None

        mon_rect, scale = _query_monitor_rect_and_scale_for_hwnd(tray_hwnd)
        # 检查自动隐藏任务栏是否已滑出屏幕可见区域
        inter_w = max(0, min(tb_r, mon_rect[2]) - max(tb_l, mon_rect[0]))
        inter_h = max(0, min(tb_b, mon_rect[3]) - max(tb_t, mon_rect[1]))
        is_horiz = tb_w > tb_h
        if inter_w < 12 or inter_h < 12:
            tb_visible = False

        notify_hwnd = int(user32.FindWindowExW(wintypes.HWND(tray_hwnd), None, "TrayNotifyWnd", None) or 0)
        notify_rect: Optional[tuple[int, int, int, int]] = None
        if notify_hwnd:
            nrc = wintypes.RECT()
            if user32.GetWindowRect(wintypes.HWND(notify_hwnd), ctypes.byref(nrc)):
                if nrc.right > nrc.left and nrc.bottom > nrc.top:
                    notify_rect = (int(nrc.left), int(nrc.top), int(nrc.right), int(nrc.bottom))

        if notify_rect is None:
            return TaskbarGeometry(
                taskbar_hwnd=tray_hwnd,
                taskbar_rect=tb_rect,
                notify_rect=None,
                occupied_left_x=tb_l,
                right_anchor_x=tb_r,
                scale=scale,
                is_win11=is_windows_11(),
                taskbar_align=detect_taskbar_alignment(),
                is_horizontal=is_horiz,
                is_visible=False,
                occluded_by_fullscreen=False,
                obstacles=(),
            )

        gap_right_px = int(round(STRIP_SAFE_GAP_RIGHT_DIP * scale))
        right_anchor_x = notify_rect[0] - gap_right_px

        candidates, tasklist_rect, _matched = _collect_taskbar_obstacle_candidates(
            tray_hwnd,
            tb_rect,
            notify_hwnd,
            notify_rect,
            exclude_hwnd=exclude_hwnd,
            scale=scale,
        )
        obstacles, left_controls_right = extract_third_party_taskbar_obstacles(
            candidates,
            tb_rect,
            notify_rect,
            own_pid=own_pid,
            exclude_hwnd=exclude_hwnd,
            taskbar_hwnd=tray_hwnd,
            scale=scale,
        )

        win11 = is_windows_11()
        align = detect_taskbar_alignment(win11)
        search_mode = _read_reg_dword(r"Software\Microsoft\Windows\CurrentVersion\Search", "SearchboxTaskbarMode", 1)
        glom_level = _read_reg_dword(r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced", "TaskbarGlomLevel", 0)
        pinned_cnt = _count_pinned_taskbar_shortcuts()
        open_cnt = _count_visible_taskbar_windows()
        # 固定图标与运行中窗口存在部分重叠，采用保守去重估算防误遮挡
        est_buttons = max(pinned_cnt, open_cnt) + min(pinned_cnt, open_cnt) // 2

        occupied_left_x = estimate_occupied_left_x(
            tb_rect,
            notify_rect,
            scale=scale,
            is_win11=win11,
            taskbar_align=align,
            left_controls_right=left_controls_right,
            tasklist_rect=tasklist_rect,
            app_button_count=est_buttons,
            search_mode=search_mode,
            taskbar_glom_level=glom_level,
        )

        occluded = _is_taskbar_occluded_by_fullscreen(tray_hwnd, mon_rect, tb_rect, exclude_hwnd=exclude_hwnd)
        return TaskbarGeometry(
            taskbar_hwnd=tray_hwnd,
            taskbar_rect=tb_rect,
            notify_rect=notify_rect,
            occupied_left_x=occupied_left_x,
            right_anchor_x=right_anchor_x,
            scale=scale,
            is_win11=win11,
            taskbar_align=align,
            is_horizontal=is_horiz,
            is_visible=tb_visible,
            occluded_by_fullscreen=occluded,
            obstacles=obstacles,
        )
    except Exception:
        return None


def render_strip_icon_pil(
    kind: str,
    custom_icon: str = "",
    *,
    size: int = STRIP_ICON_DIP,
    light_taskbar: bool = False,
    muted: bool = False,
    icons_dir: Optional[Path] = None,
    scale: float = 1.0,
) -> Image.Image:
    """渲染任务栏电量条 16×16 设备图标：内置品类采用全端一致的精致修长实心单色图标，自定义图片保原色并做柔和圆角裁切。"""
    pal = _strip_palette(light_taskbar)
    rgb = pal["muted"] if muted else pal["icon"]
    px = max(12, int(round(size)))
    radius_px = max(3.0, min(float(px) * 0.30, float(STRIP_CUSTOM_ICON_RADIUS_DIP) * max(1.0, float(scale))))
    return render_taskbar_icon_or_custom_pil(
        kind,
        custom_icon=custom_icon,
        size=px,
        is_dark=(not light_taskbar),
        color=(rgb[0], rgb[1], rgb[2], 255),
        icons_dir=icons_dir,
        corner_radius=radius_px,
    )


def _load_strip_pil_font(px: int):
    # 优先使用 SemiBold 扎实字重，确保在纯透明分层窗口上笔画饱满锐利、不发细发虚
    for font_name in ("seguisb.ttf", "SegoeUIVF.ttf", "msyhbd.ttc", "segoeui.ttf", "msyh.ttc"):
        try:
            return ImageFont.truetype(font_name, max(10, int(px)))
        except Exception:
            continue
    return ImageFont.load_default()


def _render_smooth_hover_pill(pw: int, ph: int, radius: float, fill_rgba: tuple[int, int, int, int], border_rgba: tuple[int, int, int, int]) -> Image.Image:
    """4x 超采样渲染细腻平滑原生悬停微底色胶囊，彻底消除 1x 光栅化的八边形生硬切角。"""
    ss = 4
    hi = Image.new("RGBA", (pw * ss, ph * ss), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi)
    rad_hi = max(4.0, float(radius) * ss)
    hd.rounded_rectangle(
        [0, 0, pw * ss - 1, ph * ss - 1],
        radius=rad_hi,
        fill=fill_rgba,
        outline=border_rgba,
        width=ss,
    )
    out = hi.resize((pw, ph), Image.Resampling.LANCZOS)
    hi.close()
    return out


def render_taskbar_strip_pil(
    items: list[TaskbarStripItem] | tuple[TaskbarStripItem, ...],
    *,
    light_taskbar: bool = False,
    scale: float = 1.0,
    icons_dir: Optional[Path] = None,
    hovered: bool = False,
    width_px: Optional[int] = None,
    height_px: Optional[int] = None,
) -> Image.Image:
    """渲染纯透明无底框任务栏电量条 32 位 ARGB 位图（修长实心图标/圆角头像 + 2x 超采样锐利 SemiBold 百分比 + 绿色小闪电）。"""
    sc = max(0.75, min(3.0, float(scale or 1.0)))
    pal = _strip_palette(light_taskbar)
    visible = list(items[:STRIP_MAX_DEVICES])
    w_dip, h_dip = compute_strip_logical_size(visible)
    pw = max(48, int(width_px if width_px is not None else math.ceil(w_dip * sc)))
    ph = max(22, int(height_px if height_px is not None else round(h_dip * sc)))

    # 平时纯透明无厚重底框（alpha=1 肉眼不可见但确保整条区域可流畅悬停与点击）
    img = Image.new("RGBA", (pw, ph), (0, 0, 0, 1))
    if hovered:
        pill = _render_smooth_hover_pill(pw, ph, float(STRIP_RADIUS_DIP) * sc, pal["hover_bg"], pal["hover_border"])
        try:
            img.alpha_composite(pill, (0, 0))
        finally:
            pill.close()

    # 2x 超采样绘制百分比文字与绿色小闪电，确保透明分层窗口下字体笔画饱满锐利、不发细发虚
    text_ss = 2
    hi_layer = Image.new("RGBA", (pw * text_ss, ph * text_ss), (0, 0, 0, 0))
    hi_draw = ImageDraw.Draw(hi_layer)
    hi_font = _load_strip_pil_font(max(20, int(round(STRIP_FONT_PX * sc * text_ss))))

    pad_x = int(round(STRIP_PAD_X_DIP * sc))
    icon_px = int(round(STRIP_ICON_DIP * sc))
    icon_gap = int(round(STRIP_ICON_TEXT_GAP_DIP * sc))
    bolt_gap = int(round(STRIP_BOLT_GAP_DIP * sc))
    bolt_w = float(STRIP_BOLT_WIDTH_DIP) * sc
    bolt_h = float(STRIP_BOLT_HEIGHT_DIP) * sc
    item_gap = int(round(STRIP_ITEM_GAP_DIP * sc))

    cur_x = pad_x
    for idx, item in enumerate(visible):
        ic = render_strip_icon_pil(
            item.kind,
            item.custom_icon,
            size=icon_px,
            light_taskbar=light_taskbar,
            muted=(item.percent is None),
            icons_dir=icons_dir,
            scale=sc,
        )
        try:
            iy = (ph - icon_px) // 2
            img.alpha_composite(ic, (cur_x, iy))
        finally:
            ic.close()

        tx = cur_x + icon_px + icon_gap
        fg = _strip_value_rgb(item, pal)
        bbox = hi_draw.textbbox((0, 0), item.value_text, font=hi_font)
        tw_hi = max(2, bbox[2] - bbox[0])
        th_hi = max(2, bbox[3] - bbox[1])
        ty_hi = (ph * text_ss - th_hi) // 2 - bbox[1]
        hi_draw.text((tx * text_ss, ty_hi), item.value_text, fill=(*fg, 255), font=hi_font)

        tw = int(math.ceil(tw_hi / float(text_ss)))
        cur_x = tx + tw
        if item.show_bolt:
            bx = float(cur_x + bolt_gap) * text_ss
            by = (float(ph) - bolt_h) * 0.5 * text_ss
            pts = [
                (bx + px_n * bolt_w * text_ss, by + py_n * bolt_h * text_ss)
                for px_n, py_n in _BOLT_NORM_POINTS
            ]
            hi_draw.polygon(pts, fill=(*pal["bolt"], 255))
            cur_x = int(math.ceil(cur_x + bolt_gap + bolt_w))

        if idx < len(visible) - 1:
            cur_x += item_gap

    text_layer = hi_layer.resize((pw, ph), Image.Resampling.LANCZOS)
    hi_layer.close()
    try:
        img.alpha_composite(text_layer, (0, 0))
    finally:
        text_layer.close()

    return img


class TaskbarBatteryStrip:
    """任务栏常显电量条控制器（纯透明每像素 Alpha 非激活工具窗，动态防遮挡、托盘互斥、Z-Order 守护与自愈重挂）。"""

    def __init__(
        self,
        get_native_host: Callable[[], Any],
        get_items_snapshot: Callable[[], list[TaskbarStripItem]],
        is_enabled: Callable[[], bool],
        *,
        is_menu_open: Optional[Callable[[], bool]] = None,
        on_left_click: Optional[Callable[[], Any]] = None,
        on_right_click: Optional[Callable[[], Any]] = None,
        on_hover_move: Optional[Callable[[tuple[int, int], Optional[tuple[int, int, int, int]]], Any]] = None,
        on_interaction_start: Optional[Callable[[], Any]] = None,
        on_visibility_changed: Optional[Callable[[bool], Any]] = None,
        query_geometry: Optional[Callable[[], Optional[TaskbarGeometry]]] = None,
        detect_light_taskbar: Optional[Callable[[], bool]] = None,
        check_fullscreen: Optional[Callable[[], bool]] = None,
        on_session_ending: Optional[Callable[[], Any]] = None,
    ) -> None:
        self._get_native_host = get_native_host
        self._get_items_snapshot = get_items_snapshot
        self._is_enabled = is_enabled
        self._is_menu_open = is_menu_open or (lambda: False)
        self._on_left_click = on_left_click
        self._on_right_click = on_right_click
        self._on_hover_move = on_hover_move
        self._on_interaction_start = on_interaction_start
        self._on_visibility_changed = on_visibility_changed
        self._on_session_ending = on_session_ending
        self._query_geometry = query_geometry or (lambda: query_primary_taskbar_geometry(exclude_hwnd=self._hwnd))
        self._detect_light_taskbar = detect_light_taskbar or detect_windows_light_taskbar
        self._check_fullscreen = check_fullscreen or (lambda: is_primary_taskbar_occluded(self._hwnd))

        self._lock = threading.RLock()
        self._closed = False
        self._watchdog_timer: Optional[threading.Timer] = None
        self._watchdog_tick_count: int = 0
        self._last_fg_hwnd: int = 0
        self._last_notify_rect: Optional[tuple[int, int, int, int]] = None
        self._last_taskbar_rect: Optional[tuple[int, int, int, int]] = None
        self._last_obstacles: tuple[tuple[int, int], ...] = ()
        self._tracked_obstacle_hwnds: set[int] = set()
        self._zorder_recovery_count: int = 0
        self._reanchor_timers: list[threading.Timer] = []
        self._snap_timers: list[threading.Timer] = []
        self._win_event_debounce_timer: Optional[threading.Timer] = None
        self._win_event_hooks: list[int] = []
        self._win_event_cb: Any = None
        self._system_events_hooked = False
        self._sys_display_handler = None
        self._sys_pref_handler = None

        # WinForms UI 线程持有对象
        self._form = None
        self._hwnd: int = 0
        self._visible_logical: bool = False
        self._hovered: bool = False
        self._layered_initialized: bool = False
        self._last_reported_visible: Optional[bool] = None
        self._strip_rect: Optional[tuple[int, int, int, int]] = None
        self._items: list[TaskbarStripItem] = []
        self._light_taskbar: bool = False
        self._scale: float = 1.0
        self._taskbar_hwnd: int = 0
        self._last_layout_sig: Any = None
        self._last_style_sig: Any = None
        self._last_content_sig: Any = None
        self._last_placement: Optional[TaskbarStripPlacement] = None
        self._reanchor_count: int = 0
        self._last_event_reason: str = ""
        self._font_cache: OrderedDict[int, Any] = OrderedDict()
        self._icon_cache: OrderedDict[tuple[str, str, int, bool, bool], Any] = OrderedDict()
        # 水平滑位 Ease-Out 动画状态（仅在 UI 线程读写，零重绘）
        self._slide_timer = None
        self._slide_start_x: int = 0
        self._slide_target_x: int = 0
        self._slide_y: int = 0
        self._slide_w: int = 0
        self._slide_h: int = 0
        self._slide_start_mono: float = 0.0
        self._slide_active: bool = False

    def _notify_visibility(self, visible: bool) -> None:
        cb = self._on_visibility_changed
        flag = bool(visible)
        with self._lock:
            prev = self._last_reported_visible
            if prev is flag:
                return
            self._last_reported_visible = flag
        if cb is not None:
            try:
                cb(flag)
            except Exception:
                pass
        # 电量条刚变为可见并通知托盘隐藏时，立刻安排短脉冲重锚，跟随通知区收缩实现秒回填贴齐
        if flag and prev is not True:
            self.schedule_fast_reanchor()

    def _run_on_ui(self, fn: Callable[[], None]) -> bool:
        if is_os_shutting_down():
            return False
        host = self._get_native_host()
        if host is None or getattr(host, "IsDisposed", True):
            return False
        try:
            from System import Action

            if getattr(host, "InvokeRequired", False):
                host.BeginInvoke(Action(fn))
            else:
                fn()
            return True
        except Exception:
            return False

    def _run_callback_async(self, fn: Optional[Callable[[], Any]]) -> None:
        if fn is None:
            return

        def _worker() -> None:
            try:
                fn()
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True, name="BattDock-StripAction").start()

    def get_strip_rect(self) -> Optional[tuple[int, int, int, int]]:
        with self._lock:
            return self._strip_rect

    def get_health_snapshot(self) -> dict[str, Any]:
        with self._lock:
            placement = self._last_placement
            return {
                "enabled": bool(self._is_enabled()),
                "visible": bool(self._visible_logical),
                "reason": placement.reason if placement is not None else ("disabled" if not self._is_enabled() else "idle"),
                "visible_count": len(placement.visible_items) if placement is not None else 0,
                "available_width_px": placement.available_width_px if placement is not None else 0,
                "required_width_px": placement.required_width_px if placement is not None else 0,
                "reanchor_count": int(self._reanchor_count),
                "last_event_reason": self._last_event_reason,
                "handle_alive": bool(self._hwnd and self._form is not None and not getattr(self._form, "IsDisposed", True)),
            }

    def sync(self, force_reanchor: bool = False) -> Optional[TaskbarStripPlacement]:
        """根据当前配置、设备快照与任务栏几何同步显隐、防遮挡裁减与渲染。"""
        with self._lock:
            if self._closed:
                return None
            enabled = bool(self._is_enabled())
            if not enabled:
                self._stop_watchdog_locked()
                self._cancel_reanchor_timers_locked()
                self._cancel_snap_timers_locked()
                self._cancel_win_event_debounce_locked()
                placement = TaskbarStripPlacement(False, "disabled", None, (), 0, 0)
                self._last_placement = placement
                need_hide = self._visible_logical or self._form is not None
                # 先同步通知托盘立即恢复图标，再隐藏电量条，消除关闭时的短暂空白空档
                self._notify_visibility(False)
                if need_hide:
                    self._run_on_ui(self._hide_on_ui)
                return placement

        fullscreen = False
        try:
            fullscreen = bool(self._check_fullscreen())
        except Exception:
            fullscreen = False

        items = self._get_items_snapshot() if not fullscreen else []
        geom = None if fullscreen else self._query_geometry()
        light_tb = bool(self._detect_light_taskbar())

        placement = compute_taskbar_strip_placement(
            items,
            geom,
            enabled=True,
            fullscreen_active=fullscreen,
        )

        with self._lock:
            if self._closed:
                return None
            self._last_placement = placement
            if geom is not None:
                self._last_taskbar_rect = geom.taskbar_rect
                self._last_obstacles = tuple(geom.obstacles or ())
                if geom.notify_rect is not None:
                    self._last_notify_rect = geom.notify_rect
            self._ensure_watchdog_locked()

        if not placement.visible or placement.rect is None:
            # 空间不足/全屏退避时同样先恢复托盘图标再隐藏电量条，实现零空档交接
            self._notify_visibility(False)
            self._run_on_ui(self._hide_on_ui)
            return placement

        tb_hwnd = geom.taskbar_hwnd if geom is not None else 0
        scale = geom.scale if geom is not None else 1.0
        self._run_on_ui(
            lambda: self._apply_on_ui(
                placement=placement,
                geom=geom,
                light_taskbar=light_tb,
                scale=scale,
                taskbar_hwnd=tb_hwnd,
                force_reanchor=force_reanchor,
            )
        )
        self._notify_visibility(True)
        return placement

    def handle_window_message(self, msg: int, wparam: int = 0, lparam: int = 0) -> bool:
        """响应 WM_TASKBARCREATED / WM_DISPLAYCHANGE / WM_DPICHANGED / WM_SETTINGCHANGE 并自愈重挂。"""
        del wparam, lparam
        reason = ""
        if WM_TASKBARCREATED and msg == WM_TASKBARCREATED:
            reason = "taskbar_created"
        elif msg == WM_DISPLAYCHANGE:
            reason = "display_change"
        elif msg == WM_DPICHANGED:
            reason = "dpi_changed"
        elif msg == WM_SETTINGCHANGE:
            reason = "setting_change"
        else:
            return False

        self.on_environment_change(reason=reason, schedule_retries=(reason == "taskbar_created"))
        return True

    def on_environment_change(self, reason: str = "environment", schedule_retries: bool = False) -> None:
        """任务栏重建、分辨率/DPI/主题或对齐变更时清缓存并强制重挂。"""
        with self._lock:
            if self._closed:
                return
            self._reanchor_count += 1
            self._last_event_reason = str(reason or "environment")
            self._last_layout_sig = None
            self._last_style_sig = None
            self._last_content_sig = None
            enabled = bool(self._is_enabled())

        if not enabled:
            return

        if reason in ("taskbar_created", "dpi_changed", "setting_change"):
            self._run_on_ui(self._clear_icon_cache_ui)
        self.sync(force_reanchor=True)
        if schedule_retries:
            self._schedule_reanchor_retries()

    def _schedule_reanchor_retries(self) -> None:
        with self._lock:
            if self._closed or not self._is_enabled():
                return
            self._cancel_reanchor_timers_locked()
            timers: list[threading.Timer] = []
            for delay in REANCHOR_RETRY_DELAYS_SEC:
                t = threading.Timer(delay, self._on_reanchor_retry)
                t.daemon = True
                timers.append(t)
                t.start()
            self._reanchor_timers = timers

    def _on_reanchor_retry(self) -> None:
        with self._lock:
            if self._closed or not self._is_enabled():
                return
        self.sync(force_reanchor=True)

    def schedule_fast_reanchor(self) -> None:
        """在切换隐藏/恢复托盘图标后的 40~420ms 内快速复核通知区宽度，消除几秒钟空白滞留。"""
        with self._lock:
            if self._closed or not self._is_enabled():
                return
            self._cancel_snap_timers_locked()
            timers: list[threading.Timer] = []
            for delay in FAST_SNAP_DELAYS_SEC:
                t = threading.Timer(delay, self._on_fast_snap_tick)
                t.daemon = True
                timers.append(t)
                t.start()
            self._snap_timers = timers

    def _on_fast_snap_tick(self) -> None:
        with self._lock:
            if self._closed or not self._is_enabled():
                return
        self.sync(force_reanchor=False)

    def _cancel_snap_timers_locked(self) -> None:
        timers = self._snap_timers
        self._snap_timers = []
        for t in timers:
            try:
                t.cancel()
            except Exception:
                pass

    def _cancel_reanchor_timers_locked(self) -> None:
        timers = self._reanchor_timers
        self._reanchor_timers = []
        for t in timers:
            try:
                t.cancel()
            except Exception:
                pass

    def _cancel_win_event_debounce_locked(self) -> None:
        t = self._win_event_debounce_timer
        self._win_event_debounce_timer = None
        if t is not None:
            try:
                t.cancel()
            except Exception:
                pass

    def _schedule_win_event_sync(self) -> None:
        """Win32 任务栏相关窗口显隐/移动事件触发后的 25ms 防抖合并调度。"""
        with self._lock:
            if self._closed or not self._is_enabled():
                return
            if self._win_event_debounce_timer is not None and self._win_event_debounce_timer.is_alive():
                return

            def _fire() -> None:
                with self._lock:
                    self._win_event_debounce_timer = None
                    if self._closed or not self._is_enabled():
                        return
                self.sync(force_reanchor=False)

            t = threading.Timer(WINEVENT_DEBOUNCE_SEC, _fire)
            t.daemon = True
            self._win_event_debounce_timer = t
            t.start()

    def _ensure_watchdog_locked(self) -> None:
        if self._closed or not self._is_enabled():
            return
        if self._watchdog_timer is not None and self._watchdog_timer.is_alive():
            return
        t = threading.Timer(WATCHDOG_INTERVAL_SEC, self._on_watchdog_tick)
        t.daemon = True
        self._watchdog_timer = t
        t.start()

    def _stop_watchdog_locked(self) -> None:
        t = self._watchdog_timer
        self._watchdog_timer = None
        if t is not None:
            try:
                t.cancel()
            except Exception:
                pass

    def ensure_above_taskbar(self) -> bool:
        """低开销 Z-Order 守护：若电量条掉到 Shell_TrayWnd 下方（如点击 ^ 托盘箭头后）且非全屏态，立即无激活浮回上方。"""
        with self._lock:
            if self._closed or not self._visible_logical or not self._hwnd:
                return False
            hwnd = self._hwnd
            tb_hwnd = self._taskbar_hwnd

        if self._is_menu_open() or is_system_flyout_foreground():
            return False
        try:
            if self._check_fullscreen():
                self.sync(force_reanchor=False)
                return False
        except Exception:
            pass

        if sys.platform == "win32" and not tb_hwnd:
            try:
                tb_hwnd = int(ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None) or 0)
            except Exception:
                tb_hwnd = 0
        if not tb_hwnd:
            return False
        if is_hwnd_above_target(hwnd, tb_hwnd):
            return False

        # 掉到任务栏下方：立即无激活提升回 HWND_TOPMOST（SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_NOOWNERZORDER）
        ok = bool(set_window_topmost_noactivate(hwnd, True, show=False))
        if ok:
            with self._lock:
                self._zorder_recovery_count += 1
        return ok

    def _on_watchdog_tick(self) -> None:
        with self._lock:
            self._watchdog_timer = None
            if self._closed or not self._is_enabled():
                return
            self._watchdog_tick_count += 1
            tick_num = self._watchdog_tick_count
            tb_hwnd = self._taskbar_hwnd
            own_hwnd = self._hwnd
            scale = self._scale
            prev_notify = self._last_notify_rect
            prev_tb_rect = self._last_taskbar_rect
            prev_obstacles = self._last_obstacles

        fg_changed = False
        notify_changed = False
        obstacles_changed = False
        if sys.platform == "win32":
            try:
                user32 = ctypes.windll.user32
                cur_fg = int(user32.GetForegroundWindow() or 0)
                if cur_fg != self._last_fg_hwnd:
                    self._last_fg_hwnd = cur_fg
                    fg_changed = True
                # 极轻量复核通知区 TrayNotifyWnd 与第三方任务栏占位窗变化（<180ms 内立刻响应滑位）
                tray_h = tb_hwnd or int(user32.FindWindowW("Shell_TrayWnd", None) or 0)
                if tray_h:
                    tb_rect = prev_tb_rect
                    if tb_rect is None:
                        tbr = wintypes.RECT()
                        if user32.GetWindowRect(wintypes.HWND(tray_h), ctypes.byref(tbr)):
                            tb_rect = (int(tbr.left), int(tbr.top), int(tbr.right), int(tbr.bottom))
                    nf = int(user32.FindWindowExW(wintypes.HWND(tray_h), None, "TrayNotifyWnd", None) or 0)
                    cur_nr: Optional[tuple[int, int, int, int]] = None
                    if nf:
                        nrc = wintypes.RECT()
                        if user32.GetWindowRect(wintypes.HWND(nf), ctypes.byref(nrc)):
                            cur_nr = (int(nrc.left), int(nrc.top), int(nrc.right), int(nrc.bottom))
                            if prev_notify is not None and cur_nr != prev_notify:
                                notify_changed = True
                    if tb_rect is not None and cur_nr is not None:
                        cur_obs, matched_hwnds = _probe_taskbar_obstacles_fast(
                            tray_h,
                            tb_rect,
                            nf,
                            cur_nr,
                            exclude_hwnd=own_hwnd,
                            scale=scale,
                        )
                        with self._lock:
                            self._tracked_obstacle_hwnds = matched_hwnds
                        if cur_obs != prev_obstacles:
                            obstacles_changed = True
            except Exception:
                pass

        occluded_now = False
        try:
            # 1) 每次 180ms 守护都做极轻量 Z-Order 复核与任务栏遮挡复核，支持 Win 键唤出即显与无边框游戏点击小窗保持隐藏
            occluded_now = bool(self._check_fullscreen())
            self.ensure_above_taskbar()
            # 2) 前台变化、通知区宽度变化、第三方挂件显隐/移动、隐藏态恢复探测或遮挡变化时立即同步
            if (
                fg_changed
                or notify_changed
                or obstacles_changed
                or occluded_now != (not self._visible_logical)
                or (tick_num % GEOMETRY_SYNC_EVERY_TICKS == 0)
                or (not self._visible_logical)
            ):
                self.sync(force_reanchor=False)
        except Exception:
            pass
        with self._lock:
            if not self._closed and self._is_enabled():
                self._ensure_watchdog_locked()

    def _hook_win_events_ui(self) -> None:
        """在 WinForms UI 线程安装轻量 WinEventHook，监听第三方任务栏挂件显隐与位置变更以实现 <50ms 瞬时响应。"""
        if sys.platform != "win32" or self._win_event_hooks:
            return
        try:
            user32 = ctypes.windll.user32
            WINEVENTPROC = ctypes.WINFUNCTYPE(
                None,
                wintypes.HANDLE,
                wintypes.DWORD,
                wintypes.HWND,
                wintypes.LONG,
                wintypes.LONG,
                wintypes.DWORD,
                wintypes.DWORD,
            )

            def _on_win_event(_hook, event, hwnd, id_object, id_child, _thread, _time):
                try:
                    if int(id_object) != _OBJID_WINDOW or int(id_child) != 0 or not hwnd:
                        return
                    hw_int = int(hwnd)
                    with self._lock:
                        if self._closed or not self._is_enabled():
                            return
                        if hw_int == self._hwnd:
                            return
                        tb_rect = self._last_taskbar_rect
                        tracked = hw_int in self._tracked_obstacle_hwnds
                    if tracked:
                        self._schedule_win_event_sync()
                        return
                    if tb_rect is None:
                        return
                    # 仅对垂直落在任务栏附近的窗口显隐/位移触发同步，普通桌面应用完全零开销忽略
                    rc = wintypes.RECT()
                    if not user32.GetWindowRect(hwnd, ctypes.byref(rc)):
                        return
                    tb_l, tb_t, tb_r, tb_b = tb_rect
                    wh = int(rc.bottom) - int(rc.top)
                    ww = int(rc.right) - int(rc.left)
                    tb_h = tb_b - tb_t
                    v_overlap = min(int(rc.bottom), tb_b) - max(int(rc.top), tb_t)
                    if ww < 16 or wh < 12 or wh > max(tb_h + 36, int(tb_h * 2.25)):
                        return
                    if v_overlap < max(8, tb_h // 3):
                        return
                    if int(rc.right) <= tb_l + 4 or int(rc.left) >= tb_r:
                        return
                    self._schedule_win_event_sync()
                except Exception:
                    pass

            cb = WINEVENTPROC(_on_win_event)
            user32.SetWinEventHook.restype = wintypes.HANDLE
            user32.SetWinEventHook.argtypes = [
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.HMODULE,
                WINEVENTPROC,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.DWORD,
            ]
            flags = _WINEVENT_OUTOFCONTEXT | _WINEVENT_SKIPOWNPROCESS
            h1 = int(user32.SetWinEventHook(_EVENT_OBJECT_SHOW, _EVENT_OBJECT_HIDE, None, cb, 0, 0, flags) or 0)
            h2 = int(user32.SetWinEventHook(_EVENT_OBJECT_LOCATIONCHANGE, _EVENT_OBJECT_LOCATIONCHANGE, None, cb, 0, 0, flags) or 0)
            hooks = [h for h in (h1, h2) if h]
            if hooks:
                self._win_event_cb = cb
                self._win_event_hooks = hooks
        except Exception:
            pass

    def _unhook_win_events_ui(self) -> None:
        hooks = list(self._win_event_hooks)
        self._win_event_hooks = []
        self._win_event_cb = None
        if sys.platform != "win32" or not hooks:
            return
        try:
            user32 = ctypes.windll.user32
            for h in hooks:
                try:
                    user32.UnhookWinEvent(wintypes.HANDLE(h))
                except Exception:
                    pass
        except Exception:
            pass

    def _hook_system_events_ui(self) -> None:
        if self._system_events_hooked:
            return
        try:
            from Microsoft.Win32 import SystemEvents

            def _on_disp(_s, _e) -> None:
                if self._closed or is_os_shutting_down():
                    return
                self.on_environment_change(reason="display_change", schedule_retries=False)

            def _on_pref(_s, _e) -> None:
                if self._closed or is_os_shutting_down():
                    return
                self.on_environment_change(reason="setting_change", schedule_retries=False)

            SystemEvents.DisplaySettingsChanged += _on_disp
            SystemEvents.UserPreferenceChanged += _on_pref
            self._sys_display_handler = _on_disp
            self._sys_pref_handler = _on_pref
            self._system_events_hooked = True
        except Exception:
            pass
        self._hook_win_events_ui()

    def _unhook_system_events_ui(self) -> None:
        self._unhook_win_events_ui()
        if not self._system_events_hooked:
            return
        try:
            from Microsoft.Win32 import SystemEvents

            if self._sys_display_handler is not None:
                SystemEvents.DisplaySettingsChanged -= self._sys_display_handler
            if self._sys_pref_handler is not None:
                SystemEvents.UserPreferenceChanged -= self._sys_pref_handler
        except Exception:
            pass
        self._sys_display_handler = None
        self._sys_pref_handler = None
        self._system_events_hooked = False

    def _get_font_ui(self, scale: float):
        from System.Drawing import Font, FontStyle, GraphicsUnit

        pt_px = max(10, int(round(STRIP_FONT_PX * scale)))
        cached = self._font_cache.get(pt_px)
        if cached is not None:
            self._font_cache.move_to_end(pt_px)
            return cached
        family = resolve_winforms_font_family(numeric=True)
        fnt = Font(family, float(pt_px), FontStyle.Regular, GraphicsUnit.Pixel)
        self._font_cache[pt_px] = fnt
        self._font_cache.move_to_end(pt_px)
        while len(self._font_cache) > MAX_FONT_CACHE_ENTRIES:
            _old_k, old_fnt = self._font_cache.popitem(last=False)
            try:
                old_fnt.Dispose()
            except Exception:
                pass
        return fnt

    def _get_icon_ui(
        self,
        kind: str,
        custom_icon: str,
        px: int,
        light_taskbar: bool,
        muted: bool,
        scale: float,
    ):
        from System.Drawing import Bitmap, Image as GdiImage
        from System.IO import MemoryStream

        key = (kind, str(custom_icon or ""), int(px), bool(light_taskbar), bool(muted))
        cached = self._icon_cache.get(key)
        if cached is not None:
            self._icon_cache.move_to_end(key)
            return cached

        pil_img = render_strip_icon_pil(
            kind,
            custom_icon=custom_icon,
            size=px,
            light_taskbar=light_taskbar,
            muted=muted,
            scale=scale,
        )
        try:
            buf = io.BytesIO()
            pil_img.save(buf, format="PNG")
            png_bytes = buf.getvalue()
        finally:
            try:
                pil_img.close()
            except Exception:
                pass

        ms = MemoryStream(png_bytes)
        tmp_img = None
        try:
            tmp_img = GdiImage.FromStream(ms)
            gdi_img = Bitmap(tmp_img)
        finally:
            if tmp_img is not None:
                try:
                    tmp_img.Dispose()
                except Exception:
                    pass
            try:
                ms.Dispose()
            except Exception:
                pass

        self._icon_cache[key] = gdi_img
        self._icon_cache.move_to_end(key)
        while len(self._icon_cache) > MAX_ICON_CACHE_ENTRIES:
            _old_k, old_img = self._icon_cache.popitem(last=False)
            try:
                old_img.Dispose()
            except Exception:
                pass
        return gdi_img

    def _clear_icon_cache_ui(self) -> None:
        imgs = list(self._icon_cache.values())
        self._icon_cache.clear()
        for img in imgs:
            try:
                img.Dispose()
            except Exception:
                pass

    def _dispose_all_caches_ui(self) -> None:
        self._clear_icon_cache_ui()
        fonts = list(self._font_cache.values())
        self._font_cache.clear()
        for fnt in fonts:
            try:
                fnt.Dispose()
            except Exception:
                pass

    def _ensure_form_ui(self):
        import System.Windows.Forms as WinForms

        if self._form is not None and not getattr(self._form, "IsDisposed", True):
            return self._form

        form = WinForms.Form()
        form.Text = "BattDock 任务栏电量条"
        form.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
        form.ShowInTaskbar = False
        form.StartPosition = WinForms.FormStartPosition.Manual
        try:
            from System.Reflection import BindingFlags

            prop = form.GetType().GetProperty(
                "DoubleBuffered",
                BindingFlags.Instance | BindingFlags.NonPublic,
            )
            if prop is not None:
                prop.SetValue(form, True, None)
        except Exception:
            pass

        def _on_mouse_enter(_s, _e) -> None:
            self._set_hovered_ui(True)
            self._handle_mouse_hover()

        def _on_mouse_leave(_s, _e) -> None:
            self._set_hovered_ui(False)

        def _on_mouse_move(_s, _e) -> None:
            if not self._hovered:
                self._set_hovered_ui(True)
            self._handle_mouse_hover()

        def _on_mouse_down(_s, _e) -> None:
            if self._on_interaction_start is not None:
                try:
                    self._on_interaction_start()
                except Exception:
                    pass

        def _on_mouse_up(_s, e) -> None:
            try:
                btn = getattr(e, "Button", None)
                if btn == WinForms.MouseButtons.Left:
                    self._handle_left_click()
                elif btn == WinForms.MouseButtons.Right:
                    self._handle_right_click()
            except Exception:
                pass

        def _on_dpi_changed(_s, _e) -> None:
            self.on_environment_change(reason="dpi_changed", schedule_retries=False)

        form.MouseEnter += _on_mouse_enter
        form.MouseLeave += _on_mouse_leave
        form.MouseMove += _on_mouse_move
        form.MouseDown += _on_mouse_down
        form.MouseUp += _on_mouse_up
        try:
            form.DpiChanged += _on_dpi_changed
        except Exception:
            pass

        self._form = form
        self._hwnd = int(form.Handle.ToInt64())
        attach_winforms_shutdown_guard(form, on_end_session=self._on_session_ending)
        self._layered_initialized = False
        self._hook_system_events_ui()
        return form

    def _set_hovered_ui(self, hovered: bool) -> None:
        flag = bool(hovered)
        if self._hovered == flag:
            return
        self._hovered = flag
        if not self._visible_logical or not self._hwnd or not self._strip_rect:
            return
        x, y, r, b = self._strip_rect
        self._commit_layered_bitmap_ui(self._hwnd, x, y, max(1, r - x), max(1, b - y))

    def _commit_layered_bitmap_ui(self, hwnd: int, x: int, y: int, w: int, h: int) -> None:
        pil_img = render_taskbar_strip_pil(
            self._items,
            light_taskbar=self._light_taskbar,
            scale=self._scale,
            hovered=self._hovered,
            width_px=w,
            height_px=h,
        )
        try:
            ok = _apply_layered_bitmap_ui(
                hwnd,
                pil_img,
                x,
                y,
                reset_layered=(not self._layered_initialized),
            )
            if ok:
                self._layered_initialized = True
        finally:
            try:
                pil_img.close()
            except Exception:
                pass

    def _handle_mouse_hover(self) -> None:
        if self._closed or self._is_menu_open() or self._on_hover_move is None:
            return
        pt = wintypes.POINT()
        if sys.platform == "win32" and ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            cur_pos = (int(pt.x), int(pt.y))
        else:
            rect = self.get_strip_rect()
            cur_pos = ((rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2) if rect else (0, 0)
        try:
            self._on_hover_move(cur_pos, self.get_strip_rect())
        except Exception:
            pass

    def _handle_left_click(self) -> None:
        if self._on_interaction_start is not None:
            try:
                self._on_interaction_start()
            except Exception:
                pass
        self._run_callback_async(self._on_left_click)

    def _handle_right_click(self) -> None:
        if self._on_interaction_start is not None:
            try:
                self._on_interaction_start()
            except Exception:
                pass
        self._run_callback_async(self._on_right_click)

    def _stop_slide_animation_ui(self) -> None:
        """立即停止并释放水平平滑位移动画定时器。"""
        self._slide_active = False
        tmr = self._slide_timer
        self._slide_timer = None
        if tmr is not None:
            try:
                tmr.Stop()
                tmr.Dispose()
            except Exception:
                pass

    def _start_slide_animation_ui(self, hwnd: int, start_x: int, target_x: int, y: int, w: int, h: int) -> None:
        """在 UI 线程执行 140ms Cubic Ease-Out 纯坐标平滑滑位（仅调用 SetWindowPos，零重绘零闪烁）。"""
        import System.Windows.Forms as WinForms

        self._slide_start_x = int(start_x)
        self._slide_target_x = int(target_x)
        self._slide_y = int(y)
        self._slide_w = int(w)
        self._slide_h = int(h)
        self._slide_start_mono = time.monotonic()
        self._slide_active = True

        if self._slide_timer is not None:
            return

        tmr = WinForms.Timer()
        tmr.Interval = SLIDE_ANIM_FRAME_MS

        def _on_slide_tick(_s, _e) -> None:
            if not self._slide_active or self._closed or not self._visible_logical or not self._hwnd:
                self._stop_slide_animation_ui()
                return
            elapsed = time.monotonic() - self._slide_start_mono
            cur_x, done = compute_slide_animation_x(
                self._slide_start_x,
                self._slide_target_x,
                elapsed,
                SLIDE_ANIM_DURATION_SEC,
            )
            move_window_pos_noactivate(self._hwnd, cur_x, self._slide_y)
            with self._lock:
                self._strip_rect = (cur_x, self._slide_y, cur_x + self._slide_w, self._slide_y + self._slide_h)
            if done:
                self._stop_slide_animation_ui()

        tmr.Tick += _on_slide_tick
        self._slide_timer = tmr
        tmr.Start()

    def _apply_on_ui(
        self,
        *,
        placement: TaskbarStripPlacement,
        geom: Optional[TaskbarGeometry],
        light_taskbar: bool,
        scale: float,
        taskbar_hwnd: int,
        force_reanchor: bool,
    ) -> None:
        try:
            import System.Windows.Forms as WinForms
            from System.Drawing import Point, Size

            if self._closed or not self._is_enabled():
                self._hide_on_ui()
                self._notify_visibility(False)
                return

            form = self._ensure_form_ui()
            hwnd = int(form.Handle.ToInt64())
            self._hwnd = hwnd

            # 使用真实 2x SemiBold 字体精确测量百分比文字宽度，复核防遮挡空间
            pil_font = _load_strip_pil_font(max(20, int(round(STRIP_FONT_PX * scale * 2))))
            _probe_img = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
            _probe_draw = ImageDraw.Draw(_probe_img)

            def _measure_dip(txt: str) -> float:
                try:
                    bb = _probe_draw.textbbox((0, 0), txt, font=pil_font)
                    return float(max(2, bb[2] - bb[0])) / (2.0 * max(0.75, scale))
                except Exception:
                    return _default_measure_text_dip(txt)

            try:
                if geom is not None:
                    refined = compute_taskbar_strip_placement(
                        placement.visible_items,
                        geom,
                        enabled=True,
                        fullscreen_active=False,
                        measure_text_dip=_measure_dip,
                    )
                else:
                    refined = placement
            finally:
                _probe_img.close()

            with self._lock:
                self._last_placement = refined

            if not refined.visible or refined.rect is None:
                self._hide_on_ui()
                self._notify_visibility(False)
                return

            x, y, w, h = refined.rect
            is_visible_now = bool(hwnd and ctypes.windll.user32.IsWindowVisible(wintypes.HWND(hwnd)))

            layout_sig = (x, y, w, h, round(scale, 3), taskbar_hwnd)
            style_sig = (light_taskbar, round(scale, 3), self._hovered)
            content_sig = tuple(
                (it.device_id, it.kind, it.custom_icon, it.value_text, it.show_bolt, it.color_role, it.percent)
                for it in refined.visible_items
            )

            # 无变化时仅在被任务栏遮挡且无系统浮层/菜单打开时轻量补置顶
            if (
                not force_reanchor
                and is_visible_now
                and layout_sig == self._last_layout_sig
                and style_sig == self._last_style_sig
                and content_sig == self._last_content_sig
            ):
                if (
                    taskbar_hwnd
                    and not self._is_menu_open()
                    and not is_system_flyout_foreground()
                    and not is_hwnd_above_target(hwnd, taskbar_hwnd)
                ):
                    set_window_topmost_noactivate(hwnd, True, show=False)
                return

            # 纯水平位移快速路径：窗口尺寸与内容未变，仅通过 SetWindowPos 平滑滑位，绝不重复渲染/重建位图
            with self._lock:
                prev_rect = self._strip_rect
            same_surface = (
                is_visible_now
                and not force_reanchor
                and self._layered_initialized
                and prev_rect is not None
                and (prev_rect[2] - prev_rect[0]) == w
                and (prev_rect[3] - prev_rect[1]) == h
                and prev_rect[1] == y
                and style_sig == self._last_style_sig
                and content_sig == self._last_content_sig
                and taskbar_hwnd == self._taskbar_hwnd
            )
            if same_surface and prev_rect is not None:
                cur_x = int(prev_rect[0])
                self._last_layout_sig = layout_sig
                if abs(x - cur_x) > SLIDE_ANIM_MIN_DELTA_PX:
                    self._start_slide_animation_ui(hwnd, cur_x, x, y, w, h)
                else:
                    self._stop_slide_animation_ui()
                    if x != cur_x:
                        move_window_pos_noactivate(hwnd, x, y)
                        with self._lock:
                            self._strip_rect = (x, y, x + w, y + h)
                self._notify_visibility(True)
                return

            self._stop_slide_animation_ui()
            self._items = list(refined.visible_items)
            self._light_taskbar = light_taskbar
            self._scale = scale
            self._taskbar_hwnd = taskbar_hwnd

            if form.Size.Width != w or form.Size.Height != h:
                form.Size = Size(w, h)
            if form.Location.X != x or form.Location.Y != y:
                form.Location = Point(x, y)

            apply_non_activating_tool_style(hwnd, layered=True)
            self._commit_layered_bitmap_ui(hwnd, x, y, w, h)

            with self._lock:
                self._strip_rect = (x, y, x + w, y + h)
                self._visible_logical = True

            self._last_layout_sig = layout_sig
            self._last_style_sig = style_sig
            self._last_content_sig = content_sig

            if not is_visible_now:
                ctypes.windll.user32.ShowWindow(wintypes.HWND(hwnd), SW_SHOWNOACTIVATE)
            if not self._is_menu_open() and not is_system_flyout_foreground():
                set_window_topmost_noactivate(hwnd, True, x=x, y=y, w=w, h=h, show=not is_visible_now)
            else:
                set_window_topmost_noactivate(hwnd, True, x=x, y=y, w=w, h=h, show=False)
            self._notify_visibility(True)
        except Exception:
            pass

    def _hide_on_ui(self) -> None:
        try:
            self._stop_slide_animation_ui()
            with self._lock:
                self._visible_logical = False
                self._hovered = False
                self._strip_rect = None
            if self._form is None or getattr(self._form, "IsDisposed", True) or not self._hwnd:
                return
            hwnd = self._hwnd
            if ctypes.windll.user32.IsWindowVisible(wintypes.HWND(hwnd)):
                set_window_topmost_noactivate(hwnd, False, show=False)
                ctypes.windll.user32.ShowWindow(wintypes.HWND(hwnd), SW_HIDE)
        except Exception:
            pass

    def trim_caches(self) -> None:
        """后台内存瘦身：电量条未显示时释放闲置 GDI 位图缓存，避免句柄堆积。"""
        with self._lock:
            if self._closed or self._visible_logical:
                return

        def _do_trim() -> None:
            if self._visible_logical:
                return
            self._clear_icon_cache_ui()

        self._run_on_ui(_do_trim)

    def close(self) -> None:
        """退出程序时彻底停止定时器、解绑事件并释放 WinForms 窗体与全部 GDI 句柄（零泄漏）。"""
        with self._lock:
            self._closed = True
            self._stop_watchdog_locked()
            self._cancel_reanchor_timers_locked()
            self._cancel_snap_timers_locked()
            self._cancel_win_event_debounce_locked()
            self._visible_logical = False
            self._hovered = False
            self._strip_rect = None

        self._notify_visibility(False)

        # Windows 关机态仅清理 Python 定时器并立即返回，严禁跨线程 Dispose WinForms 或操作 SystemEvents
        if is_os_shutting_down():
            self._form = None
            self._hwnd = 0
            self._layered_initialized = False
            return

        def _dispose_on_ui() -> None:
            self._stop_slide_animation_ui()
            self._unhook_system_events_ui()
            if self._form is not None:
                try:
                    if not getattr(self._form, "IsDisposed", True):
                        if self._hwnd:
                            remove_shutdown_wndproc_hook(self._hwnd)
                            set_window_topmost_noactivate(self._hwnd, False, show=False)
                        self._form.Close()
                        self._form.Dispose()
                except Exception:
                    pass
                self._form = None
                self._hwnd = 0
                self._layered_initialized = False
            self._dispose_all_caches_ui()
            self._last_layout_sig = None
            self._last_style_sig = None
            self._last_content_sig = None

        if not self._run_on_ui(_dispose_on_ui):
            # 若主窗口宿主已先销毁，仍尽力清理内存缓存引用避免残留
            _dispose_on_ui()
