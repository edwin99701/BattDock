"""BattDock 全局统一黑白实心设备类型图标资源库（单一真值来源）。

设计规范：
- 严格遵循项目参考图（极简白色电脑图标组）绘制为 24x24 纯黑白单色实心剪影 SVG：
  1. mouse：对称卵形实心剪影，含横向按键分界线、上部中缝、镂空槽与实心竖向胶囊滚轮；
  2. headset：厚实马蹄形头梁无缝融合左右微内倾实心圆角耳罩（earbuds 复用同款标准耳机图标）；
  3. keyboard：横向大圆角实心剪影，内部整齐镂空 3 行按键（顶行 5 键、中行 5 交错宽键、底行 3 键含长空格键）；
  4. other：匹配同套实心剪影风格的通用紧凑无线外设造型。
- 前端（主窗口、设备管理、支持设备清单）与原生 WinForms（悬浮窗、低电量提醒弹窗）均从本模块
  获取完全一致的几何造型；浅色主题渲染纯黑，深色主题渲染纯白，透明背景，零渐变/阴影/彩色。
"""

from __future__ import annotations

import base64
from collections import OrderedDict
import math
import re
import threading
import uuid
from pathlib import Path
from typing import Any, Iterable, Optional

from PIL import Image, ImageChops, ImageDraw, ImageOps

from providers.base import (
    KIND_EARBUDS,
    KIND_GAMEPAD,
    KIND_HEADSET,
    KIND_KEYBOARD,
    KIND_MOUSE,
    KIND_OTHER,
    KIND_SPEAKER,
)

BUILTIN_ICON_KEYS: tuple[str, ...] = (
    KIND_MOUSE,
    KIND_KEYBOARD,
    KIND_HEADSET,
    KIND_EARBUDS,
    KIND_GAMEPAD,
    KIND_SPEAKER,
)

BUILTIN_ICON_LABELS: dict[str, str] = {
    KIND_MOUSE: "鼠标",
    KIND_KEYBOARD: "键盘",
    KIND_HEADSET: "头戴耳机",
    KIND_EARBUDS: "蓝牙耳机",
    KIND_GAMEPAD: "游戏手柄",
    KIND_SPEAKER: "蓝牙音箱",
}

MAX_CUSTOM_ICON_BYTES = 5 * 1024 * 1024
CUSTOM_ICON_SIZE = 128
ALLOWED_CUSTOM_ICON_FORMATS = frozenset({"PNG", "JPEG", "WEBP", "ICO"})
MAX_DATA_URL_CACHE_ENTRIES = 24
_SAFE_ICON_FILENAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}\.png$")
_DATA_URL_CACHE_LOCK = threading.Lock()
_DATA_URL_CACHE: OrderedDict[tuple[str, int], str] = OrderedDict()


def clear_custom_icon_cache() -> None:
    """清空自定义图标 Base64 内存缓存，归还闲置字符串占用。"""
    with _DATA_URL_CACHE_LOCK:
        _DATA_URL_CACHE.clear()


# 统一设备类型归一化：6 大内置品类各有独立图标，其余回退 other
def canonical_device_icon_kind(kind: str) -> str:
    k = (kind or "").strip().lower()
    if k == KIND_MOUSE:
        return KIND_MOUSE
    if k == KIND_KEYBOARD:
        return KIND_KEYBOARD
    if k in (KIND_HEADSET, "headphones"):
        return KIND_HEADSET
    if k in (KIND_EARBUDS, "earbud", "tws"):
        return KIND_EARBUDS
    if k in (KIND_GAMEPAD, "controller", "joystick"):
        return KIND_GAMEPAD
    if k in (KIND_SPEAKER, "soundbar", "audio_speaker"):
        return KIND_SPEAKER
    return KIND_OTHER


# 24x24 统一纯实心剪影 SVG 路径（使用 currentColor，浅色黑、深色白，无 mask id 冲突）
SVG_ICONS: dict[str, str] = {
    # 实心鼠标：左按键 + 右按键（围绕滚轮切槽）+ 实心滚轮胶囊 + 卵形下掌托
    KIND_MOUSE: (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
        '<path d="M11.35 2.05V4.25C10.5 4.45 9.95 5.18 9.95 6.08V7.92C9.95 8.82 10.5 9.55 11.35 9.75V10.15H6V8C6 4.78 8.35 2.26 11.35 2.05Z"/>'
        '<path d="M12.65 2.05C15.65 2.26 18 4.78 18 8V10.15H12.65V9.75C13.5 9.55 14.05 8.82 14.05 7.92V6.08C14.05 5.18 13.5 4.45 12.65 4.25V2.05Z"/>'
        '<rect x="11.0" y="5.1" width="2.0" height="3.8" rx="1.0"/>'
        '<path d="M6 11.45H18V15.35C18 19.12 15.38 22 12 22C8.62 22 6 19.12 6 15.35V11.45Z"/>'
        '</svg>'
    ),
    # 实心头戴式耳机：宽润 1:1 比例马蹄形头梁无缝融合左右约 9° 微内收厚实圆角耳罩
    KIND_HEADSET: (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
        '<path d="M3.2 13.6C3.0 6.9 6.6 2.5 12 2.5C17.4 2.5 21.0 6.9 20.8 13.6H17.6C17.7 8.7 15.5 5.4 12 5.4C8.5 5.4 6.3 8.7 6.4 13.6H3.2Z"/>'
        '<rect x="2.2" y="12.1" width="5.3" height="9.0" rx="2.35" transform="rotate(-9 4.85 16.6)"/>'
        '<rect x="16.5" y="12.1" width="5.3" height="9.0" rx="2.35" transform="rotate(9 19.15 16.6)"/>'
        '</svg>'
    ),
    # 实心分体耳塞 TWS：左右对称入耳耳塞头 + 微倾耳塞嘴 + 圆润耳柄
    KIND_EARBUDS: (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
        '<circle cx="7.0" cy="7.8" r="3.3"/>'
        '<rect x="2.3" y="6.4" width="3.6" height="2.6" rx="1.3" transform="rotate(-18 4.1 7.7)"/>'
        '<rect x="7.6" y="8.4" width="2.7" height="11.0" rx="1.35"/>'
        '<circle cx="17.0" cy="7.8" r="3.3"/>'
        '<rect x="18.1" y="6.4" width="3.6" height="2.6" rx="1.3" transform="rotate(18 19.9 7.7)"/>'
        '<rect x="13.7" y="8.4" width="2.7" height="11.0" rx="1.35"/>'
        '</svg>'
    ),
    # 实心紧凑键盘：外框大圆角 + 3 行整齐镂空按键（evenodd，顶5/中5交错宽键/底3含长空格）
    KIND_KEYBOARD: (
        '<svg viewBox="0 0 24 24" fill="currentColor" fill-rule="evenodd" clip-rule="evenodd" aria-hidden="true">'
        '<path d="'
        'M4.0 5.0H20.0C21.38 5.0 22.5 6.12 22.5 7.5V16.5C22.5 17.88 21.38 19.0 20.0 19.0H4.0C2.62 19.0 1.5 17.88 1.5 16.5V7.5C1.5 6.12 2.62 5.0 4.0 5.0Z'
        ' M3.9 7.0H5.7C5.92 7.0 6.1 7.18 6.1 7.4V9.0C6.1 9.22 5.92 9.4 5.7 9.4H3.9C3.68 9.4 3.5 9.22 3.5 9.0V7.4C3.5 7.18 3.68 7.0 3.9 7.0Z'
        ' M7.5 7.0H9.3C9.52 7.0 9.7 7.18 9.7 7.4V9.0C9.7 9.22 9.52 9.4 9.3 9.4H7.5C7.28 9.4 7.1 9.22 7.1 9.0V7.4C7.1 7.18 7.28 7.0 7.5 7.0Z'
        ' M11.1 7.0H12.9C13.12 7.0 13.3 7.18 13.3 7.4V9.0C13.3 9.22 13.12 9.4 12.9 9.4H11.1C10.88 9.4 10.7 9.22 10.7 9.0V7.4C10.7 7.18 10.88 7.0 11.1 7.0Z'
        ' M14.7 7.0H16.5C16.72 7.0 16.9 7.18 16.9 7.4V9.0C16.9 9.22 16.72 9.4 16.5 9.4H14.7C14.48 9.4 14.3 9.22 14.3 9.0V7.4C14.3 7.18 14.48 7.0 14.7 7.0Z'
        ' M18.3 7.0H20.1C20.32 7.0 20.5 7.18 20.5 7.4V9.0C20.5 9.22 20.32 9.4 20.1 9.4H18.3C18.08 9.4 17.9 9.22 17.9 9.0V7.4C17.9 7.18 18.08 7.0 18.3 7.0Z'
        ' M3.9 10.8H6.45C6.67 10.8 6.85 10.98 6.85 11.2V12.8C6.85 13.02 6.67 13.2 6.45 13.2H3.9C3.68 13.2 3.5 13.02 3.5 12.8V11.2C3.5 10.98 3.68 10.8 3.9 10.8Z'
        ' M8.18 10.8H9.58C9.8 10.8 9.98 10.98 9.98 11.2V12.8C9.98 13.02 9.8 13.2 9.58 13.2H8.18C7.96 13.2 7.78 13.02 7.78 12.8V11.2C7.78 10.98 7.96 10.8 8.18 10.8Z'
        ' M11.3 10.8H12.7C12.92 10.8 13.1 10.98 13.1 11.2V12.8C13.1 13.02 12.92 13.2 12.7 13.2H11.3C11.08 13.2 10.9 13.02 10.9 12.8V11.2C10.9 10.98 11.08 10.8 11.3 10.8Z'
        ' M14.42 10.8H15.82C16.04 10.8 16.22 10.98 16.22 11.2V12.8C16.22 13.02 16.04 13.2 15.82 13.2H14.42C14.2 13.2 14.02 13.02 14.02 12.8V11.2C14.02 10.98 14.2 10.8 14.42 10.8Z'
        ' M17.55 10.8H20.1C20.32 10.8 20.5 10.98 20.5 11.2V12.8C20.5 13.02 20.32 13.2 20.1 13.2H17.55C17.33 13.2 17.15 13.02 17.15 12.8V11.2C17.15 10.98 17.33 10.8 17.55 10.8Z'
        ' M3.9 14.6H5.7C5.92 14.6 6.1 14.78 6.1 15.0V16.6C6.1 16.82 5.92 17.0 5.7 17.0H3.9C3.68 17.0 3.5 16.82 3.5 16.6V15.0C3.5 14.78 3.68 14.6 3.9 14.6Z'
        ' M7.5 14.6H16.5C16.72 14.6 16.9 14.78 16.9 15.0V16.6C16.9 16.82 16.72 17.0 16.5 17.0H7.5C7.28 17.0 7.1 16.82 7.1 16.6V15.0C7.1 14.78 7.28 14.6 7.5 14.6Z'
        ' M18.3 14.6H20.1C20.32 14.6 20.5 14.78 20.5 15.0V16.6C20.5 16.82 20.32 17.0 20.1 17.0H18.3C18.08 17.0 17.9 16.82 17.9 16.6V15.0C17.9 14.78 18.08 14.6 18.3 14.6Z'
        '"/>'
        '</svg>'
    ),
    # 实心游戏手柄：圆润双握把剪影 + 左侧镂空十字方向键 + 右侧菱形四键（evenodd）
    KIND_GAMEPAD: (
        '<svg viewBox="0 0 24 24" fill="currentColor" fill-rule="evenodd" clip-rule="evenodd" aria-hidden="true">'
        '<path d="'
        'M7.5 5.6H16.5C19.4 5.6 21.1 7.4 21.6 10.2L22.3 14.8C22.6 16.8 21.2 18.4 19.3 18.4'
        'C18.0 18.4 16.9 17.6 16.2 16.4L15.4 15.1C15.0 14.5 14.3 14.2 13.5 14.2H10.5'
        'C9.7 14.2 9.0 14.5 8.6 15.1L7.8 16.4C7.1 17.6 6.0 18.4 4.7 18.4'
        'C2.8 18.4 1.4 16.8 1.7 14.8L2.4 10.2C2.9 7.4 4.6 5.6 7.5 5.6Z'
        ' M6.65 8.5H8.15V9.85H9.5V11.35H8.15V12.7H6.65V11.35H5.3V9.85H6.65V8.5Z'
        ' M16.6 7.77A0.88 0.88 0 1 0 16.6 9.53A0.88 0.88 0 1 0 16.6 7.77Z'
        ' M16.6 11.67A0.88 0.88 0 1 0 16.6 13.43A0.88 0.88 0 1 0 16.6 11.67Z'
        ' M14.65 9.72A0.88 0.88 0 1 0 14.65 11.48A0.88 0.88 0 1 0 14.65 9.72Z'
        ' M18.55 9.72A0.88 0.88 0 1 0 18.55 11.48A0.88 0.88 0 1 0 18.55 9.72Z'
        '"/>'
        '</svg>'
    ),
    # 实心蓝牙音箱：竖向圆角箱体 + 顶部高音单元镂空 + 底部环形低音单元
    KIND_SPEAKER: (
        '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">'
        '<path fill-rule="evenodd" clip-rule="evenodd" d="'
        'M7.6 2.5H16.4C17.84 2.5 19.0 3.66 19.0 5.1V18.9C19.0 20.34 17.84 21.5 16.4 21.5H7.6C6.16 21.5 5.0 20.34 5.0 18.9V5.1C5.0 3.66 6.16 2.5 7.6 2.5Z'
        ' M12 5.05A1.55 1.55 0 1 0 12 8.15A1.55 1.55 0 1 0 12 5.05Z'
        ' M12 10.7A4.1 4.1 0 1 0 12 18.9A4.1 4.1 0 1 0 12 10.7Z'
        '"/>'
        '<circle cx="12" cy="14.8" r="2.0"/>'
        '</svg>'
    ),
    # 通用其他无线外设（同套实心剪影风格：简洁圆角机身 + 顶部无线指示小孔）
    KIND_OTHER: (
        '<svg viewBox="0 0 24 24" fill="currentColor" fill-rule="evenodd" clip-rule="evenodd" aria-hidden="true">'
        '<path d="M5.5 6.5H18.5C19.88 6.5 21 7.62 21 9V15C21 16.38 19.88 17.5 18.5 17.5H5.5C4.12 17.5 3 16.38 3 15V9C3 7.62 4.12 6.5 5.5 6.5Z'
        ' M7.5 10.6C6.73 10.6 6.1 11.23 6.1 12C6.1 12.77 6.73 13.4 7.5 13.4C8.27 13.4 8.9 12.77 8.9 12C8.9 11.23 8.27 10.6 7.5 10.6Z'
        ' M11.4 11.0H17.2C17.64 11.0 18.0 11.36 18.0 11.8V12.2C18.0 12.64 17.64 13.0 17.2 13.0H11.4C10.96 13.0 10.6 12.64 10.6 12.2V11.8C10.6 11.36 10.96 11.0 11.4 11.0Z"/>'
        '</svg>'
    ),
}


def get_device_svg(kind: str, size: Optional[int] = None) -> str:
    """返回统一黑白实心设备 SVG。"""
    canon = canonical_device_icon_kind(kind)
    svg = SVG_ICONS[canon]
    if size is not None:
        svg = svg.replace("<svg ", f'<svg width="{int(size)}" height="{int(size)}" ', 1)
    return svg


def get_device_icons_svg_map(size: int = 20) -> dict[str, str]:
    """返回供前端主窗口/设置窗口统一调用的设备图标字典（含 6 大内置图标及 other 兜底）。"""
    return {
        KIND_MOUSE: get_device_svg(KIND_MOUSE, size),
        KIND_KEYBOARD: get_device_svg(KIND_KEYBOARD, size),
        KIND_HEADSET: get_device_svg(KIND_HEADSET, size),
        KIND_EARBUDS: get_device_svg(KIND_EARBUDS, size),
        KIND_GAMEPAD: get_device_svg(KIND_GAMEPAD, size),
        KIND_SPEAKER: get_device_svg(KIND_SPEAKER, size),
        KIND_OTHER: get_device_svg(KIND_OTHER, size),
    }


def export_svg_assets(out_dir: Path) -> list[Path]:
    """将统一 SVG 矢量图标导出到 assets/icons/，便于打包与文档引用。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, body in SVG_ICONS.items():
        full = body.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
        p = out_dir / f"{name}.svg"
        p.write_text(full + "\n", encoding="utf-8")
        written.append(p)
    return written


def _rotated_rounded_rect_mask(
    canvas_size: int,
    x: float,
    y: float,
    w: float,
    h: float,
    r: float,
    angle_deg: float,
    scale: float,
) -> Image.Image:
    """绘制旋转圆角实心胶囊到高分辨率单通道 alpha 蒙版。"""
    cx = (x + w / 2.0) * scale
    cy = (y + h / 2.0) * scale
    pw = int(round(w * scale))
    ph = int(round(h * scale))
    pr = int(round(r * scale))
    pad = max(pw, ph)
    tmp = Image.new("L", (pw + pad * 2, ph + pad * 2), 0)
    td = ImageDraw.Draw(tmp)
    td.rounded_rectangle([pad, pad, pad + pw, pad + ph], radius=pr, fill=255)
    # PIL rotate 正角度为逆时针，SVG rotate 正角度为顺时针，取负号保持 100% 一致
    rot = tmp.rotate(-angle_deg, resample=Image.Resampling.BICUBIC, expand=False)
    out = Image.new("L", (canvas_size, canvas_size), 0)
    ox = int(round(cx - rot.width / 2.0))
    oy = int(round(cy - rot.height / 2.0))
    out.paste(rot, (ox, oy))
    return out


def render_device_icon_pil(
    kind: str,
    size: int = 24,
    is_dark: bool = False,
    color: Optional[tuple[int, int, int, int]] = None,
) -> Image.Image:
    """以 8x 超采样渲染与 SVG 完全同源的黑白实心设备图标（供悬浮窗、低电量弹窗等原生控件使用）。"""
    canon = canonical_device_icon_kind(kind)
    rgba = color or ((248, 250, 252, 255) if is_dark else (17, 24, 39, 255))

    # 统一在 24x24 逻辑坐标系上以 8 倍超采样绘制到单通道 alpha 蒙版，再着色并 LANCZOS 下采样
    ss = max(192, size * 8)
    s = ss / 24.0
    mask = Image.new("L", (ss, ss), 0)
    md = ImageDraw.Draw(mask)

    def _xy(px: float, py: float) -> tuple[float, float]:
        return (px * s, py * s)

    def _box(x0: float, y0: float, x1: float, y1: float) -> list[float]:
        return [x0 * s, y0 * s, x1 * s, y1 * s]

    if canon == KIND_MOUSE:
        # 1. 外轮廓：上圆半径 6，中段微直，下端饱满卵形底
        md.ellipse(_box(6.0, 2.0, 18.0, 14.0), fill=255)
        md.rectangle(_box(6.0, 8.0, 18.0, 15.2), fill=255)
        md.ellipse(_box(6.0, 8.4, 18.0, 22.0), fill=255)
        # 2. 切出横向分界线（y=10.15..11.45）
        md.rectangle(_box(5.0, 10.15, 19.0, 11.45), fill=0)
        # 3. 切出上部纵向中缝（x=11.35..12.65, y=1.5..10.2）
        md.rectangle(_box(11.35, 1.5, 12.65, 10.2), fill=0)
        # 4. 切出滚轮胶囊镂空槽（x=9.95..14.05, y=4.2..9.8）
        md.rounded_rectangle(_box(9.95, 4.2, 14.05, 9.8), radius=2.05 * s, fill=0)
        # 5. 回填中央实心滚轮胶囊（x=11.0..13.0, y=5.1..8.9）
        md.rounded_rectangle(_box(11.0, 5.1, 13.0, 8.9), radius=1.0 * s, fill=255)

    elif canon == KIND_HEADSET:
        # 1. 宽润 1:1 马蹄形头梁（外椭圆减去内椭圆，保留上半部至耳罩顶部无缝衔接）
        outer = Image.new("L", (ss, ss), 0)
        od = ImageDraw.Draw(outer)
        od.ellipse(_box(3.1, 2.5, 20.9, 22.3), fill=255)
        od.ellipse(_box(6.35, 5.4, 17.65, 19.5), fill=0)
        od.rectangle(_box(0.0, 13.6, 24.0, 24.0), fill=0)
        mask.paste(255, (0, 0), outer)
        # 2. 左右微内收纯实心厚圆角耳罩（左 -9°，右 +9°）
        left_cup = _rotated_rounded_rect_mask(ss, 2.2, 12.1, 5.3, 9.0, 2.35, -9.0, s)
        right_cup = _rotated_rounded_rect_mask(ss, 16.5, 12.1, 5.3, 9.0, 2.35, 9.0, s)
        mask.paste(255, (0, 0), left_cup)
        mask.paste(255, (0, 0), right_cup)

    elif canon == KIND_KEYBOARD:
        # 1. 外框大圆角实心矩形
        md.rounded_rectangle(_box(1.5, 5.0, 22.5, 19.0), radius=2.5 * s, fill=255)
        kr = 0.42 * s
        # 2. 顶行 5 个等宽正方形键
        for x0 in (3.5, 7.1, 10.7, 14.3, 17.9):
            md.rounded_rectangle(_box(x0, 7.0, x0 + 2.6, 9.4), radius=kr, fill=0)
        # 3. 中行 5 个交错变宽键（左宽 + 中三 + 右宽）
        for x0, x1 in ((3.5, 6.85), (7.78, 9.98), (10.9, 13.1), (14.02, 16.22), (17.15, 20.5)):
            md.rounded_rectangle(_box(x0, 10.8, x1, 13.2), radius=kr, fill=0)
        # 4. 底行 3 键（左键 + 长空格 + 右键）
        for x0, x1 in ((3.5, 6.1), (7.1, 16.9), (17.9, 20.5)):
            md.rounded_rectangle(_box(x0, 14.6, x1, 17.0), radius=kr, fill=0)

    elif canon == KIND_GAMEPAD:
        # 与 SVG_ICONS[KIND_GAMEPAD] 完全同源的三次贝塞尔外轮廓采样 + 十字键/四键镂空
        def _cubic(p0: tuple[float, float], p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float], steps: int = 24) -> list[tuple[float, float]]:
            pts: list[tuple[float, float]] = []
            for i in range(1, steps + 1):
                t = i / float(steps)
                mt = 1.0 - t
                x = (mt ** 3) * p0[0] + 3 * (mt ** 2) * t * p1[0] + 3 * mt * (t ** 2) * p2[0] + (t ** 3) * p3[0]
                y = (mt ** 3) * p0[1] + 3 * (mt ** 2) * t * p1[1] + 3 * mt * (t ** 2) * p2[1] + (t ** 3) * p3[1]
                pts.append(_xy(x, y))
            return pts

        outline = [_xy(7.5, 5.6), _xy(16.5, 5.6)]
        outline.extend(_cubic((16.5, 5.6), (19.4, 5.6), (21.1, 7.4), (21.6, 10.2)))
        outline.append(_xy(22.3, 14.8))
        outline.extend(_cubic((22.3, 14.8), (22.6, 16.8), (21.2, 18.4), (19.3, 18.4)))
        outline.extend(_cubic((19.3, 18.4), (18.0, 18.4), (16.9, 17.6), (16.2, 16.4)))
        outline.append(_xy(15.4, 15.1))
        outline.extend(_cubic((15.4, 15.1), (15.0, 14.5), (14.3, 14.2), (13.5, 14.2)))
        outline.append(_xy(10.5, 14.2))
        outline.extend(_cubic((10.5, 14.2), (9.7, 14.2), (9.0, 14.5), (8.6, 15.1)))
        outline.append(_xy(7.8, 16.4))
        outline.extend(_cubic((7.8, 16.4), (7.1, 17.6), (6.0, 18.4), (4.7, 18.4)))
        outline.extend(_cubic((4.7, 18.4), (2.8, 18.4), (1.4, 16.8), (1.7, 14.8)))
        outline.append(_xy(2.4, 10.2))
        outline.extend(_cubic((2.4, 10.2), (2.9, 7.4), (4.6, 5.6), (7.5, 5.6)))
        md.polygon(outline, fill=255)
        # 左侧镂空十字方向键
        md.rectangle(_box(6.65, 8.5, 8.15, 12.7), fill=0)
        md.rectangle(_box(5.3, 9.85, 9.5, 11.35), fill=0)
        # 右侧镂空菱形四圆按键
        for cx, cy in ((16.6, 8.65), (16.6, 12.55), (14.65, 10.6), (18.55, 10.6)):
            md.ellipse(_box(cx - 0.88, cy - 0.88, cx + 0.88, cy + 0.88), fill=0)

    elif canon == KIND_EARBUDS:
        # 左耳塞：圆润耳塞头 + 微倾入耳嘴 + 圆润耳柄
        md.ellipse(_box(7.0 - 3.3, 7.8 - 3.3, 7.0 + 3.3, 7.8 + 3.3), fill=255)
        left_tip = _rotated_rounded_rect_mask(ss, 2.3, 6.4, 3.6, 2.6, 1.3, -18.0, s)
        mask.paste(255, (0, 0), left_tip)
        md.rounded_rectangle(_box(7.6, 8.4, 10.3, 19.4), radius=1.35 * s, fill=255)
        # 右耳塞：对称镜像
        md.ellipse(_box(17.0 - 3.3, 7.8 - 3.3, 17.0 + 3.3, 7.8 + 3.3), fill=255)
        right_tip = _rotated_rounded_rect_mask(ss, 18.1, 6.4, 3.6, 2.6, 1.3, 18.0, s)
        mask.paste(255, (0, 0), right_tip)
        md.rounded_rectangle(_box(13.7, 8.4, 16.4, 19.4), radius=1.35 * s, fill=255)

    elif canon == KIND_SPEAKER:
        md.rounded_rectangle(_box(5.0, 2.5, 19.0, 21.5), radius=2.6 * s, fill=255)
        md.ellipse(_box(12.0 - 1.55, 6.6 - 1.55, 12.0 + 1.55, 6.6 + 1.55), fill=0)
        md.ellipse(_box(12.0 - 4.1, 14.8 - 4.1, 12.0 + 4.1, 14.8 + 4.1), fill=0)
        md.ellipse(_box(12.0 - 2.0, 14.8 - 2.0, 12.0 + 2.0, 14.8 + 2.0), fill=255)

    else:
        md.rounded_rectangle(_box(3.0, 6.5, 21.0, 17.5), radius=2.5 * s, fill=255)
        md.ellipse(_box(6.1, 10.6, 8.9, 13.4), fill=0)
        md.rounded_rectangle(_box(10.6, 11.0, 18.0, 13.0), radius=0.9 * s, fill=0)

    out_mask = mask.resize((size, size), Image.Resampling.LANCZOS)
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    solid = Image.new("RGBA", (size, size), rgba)
    img.paste(solid, (0, 0), out_mask)
    return img


def is_safe_custom_icon_filename(filename: str) -> bool:
    """校验自定义图标缓存文件名，严禁路径穿越或非法字符。"""
    name = str(filename or "").strip()
    return bool(name and _SAFE_ICON_FILENAME_RE.fullmatch(name) and Path(name).name == name)


def normalize_custom_icon_value(value: Any) -> str:
    """规范化 DevicePreference.custom_icon（"" | "builtin:<key>" | "file:<filename>"）。"""
    raw = str(value or "").strip()
    if not raw:
        return ""
    if raw.startswith("builtin:"):
        key = raw.split(":", 1)[1].strip().lower()
        if key in BUILTIN_ICON_KEYS:
            return f"builtin:{key}"
        return ""
    if raw.startswith("file:"):
        fname = raw.split(":", 1)[1].strip()
        if is_safe_custom_icon_filename(fname):
            return f"file:{fname}"
        return ""
    return ""


def get_custom_icons_dir(config_path: Optional[Path] = None) -> Path:
    """返回自定义图标本地缓存目录（随配置目录隔离，源码模式下位于项目根 custom_icons/）。"""
    if config_path is not None:
        return Path(config_path).resolve().parent / "custom_icons"
    import app_config

    return Path(app_config.CONFIG_PATH).resolve().parent / "custom_icons"


def save_custom_icon_image(src_path: str | Path, icons_dir: Optional[Path] = None) -> str:
    """校验本地图片（<=5MB、PNG/JPG/JPEG/WEBP/ICO），居中裁切正方形并缩放为 128x128 透明底 PNG。"""
    p = Path(src_path)
    if not p.is_file():
        raise ValueError("所选图片文件不存在")
    file_size = p.stat().st_size
    if file_size <= 0:
        raise ValueError("图片文件为空")
    if file_size > MAX_CUSTOM_ICON_BYTES:
        raise ValueError("图片大小不能超过 5MB")

    try:
        with Image.open(p) as raw_img:
            fmt = str(raw_img.format or "").upper()
            if fmt not in ALLOWED_CUSTOM_ICON_FORMATS:
                raise ValueError("仅支持 PNG / JPG / JPEG / WEBP / ICO 格式图片")
            if fmt == "ICO" and hasattr(raw_img, "ico") and raw_img.ico is not None:
                try:
                    sizes = list(raw_img.ico.sizes())
                    if sizes:
                        best_sz = max(sizes, key=lambda wh: (wh[0] * wh[1], wh[0]))
                        raw_img.size = best_sz
                except Exception:
                    pass
            raw_img.load()
            oriented = ImageOps.exif_transpose(raw_img)
            rgba = oriented.convert("RGBA")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"无法解析所选图片：{exc}") from exc

    w, h = rgba.size
    side = min(w, h)
    if side <= 0:
        raise ValueError("图片尺寸无效")
    left = (w - side) // 2
    top = (h - side) // 2
    cropped = rgba.crop((left, top, left + side, top + side))
    resized = cropped.resize((CUSTOM_ICON_SIZE, CUSTOM_ICON_SIZE), Image.Resampling.LANCZOS)

    out_dir = Path(icons_dir) if icons_dir is not None else get_custom_icons_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid.uuid4().hex[:16]}.png"
    target = out_dir / filename
    tmp = out_dir / f".{filename}.tmp"
    try:
        resized.save(tmp, format="PNG")
        tmp.replace(target)
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        raise
    return f"file:{filename}"


def cleanup_unused_custom_icons(
    referenced_icons: Iterable[str],
    icons_dir: Optional[Path] = None,
) -> int:
    """清理 custom_icons 目录中不再被任何设备引用的旧图片缓存，返回删除数量。"""
    target_dir = Path(icons_dir) if icons_dir is not None else get_custom_icons_dir()
    if not target_dir.is_dir():
        return 0
    keep: set[str] = set()
    for val in referenced_icons:
        norm = normalize_custom_icon_value(val)
        if norm.startswith("file:"):
            keep.add(norm.split(":", 1)[1])

    removed = 0
    for entry in list(target_dir.iterdir()):
        if not entry.is_file():
            continue
        if entry.name in keep:
            continue
        try:
            entry.unlink()
            removed += 1
        except OSError:
            pass
    if removed:
        with _DATA_URL_CACHE_LOCK:
            _DATA_URL_CACHE.clear()
    return removed


def resolve_device_icon_spec(
    kind: str,
    custom_icon: str = "",
    icons_dir: Optional[Path] = None,
) -> tuple[str, str]:
    """解析设备最终生效图标：("file", 绝对路径) 或 ("builtin", 规范类型名)，缺失时静默回退默认。"""
    norm = normalize_custom_icon_value(custom_icon)
    if norm.startswith("builtin:"):
        return "builtin", norm.split(":", 1)[1]
    if norm.startswith("file:"):
        fname = norm.split(":", 1)[1]
        base_dir = Path(icons_dir) if icons_dir is not None else get_custom_icons_dir()
        candidate = base_dir / fname
        if candidate.is_file():
            return "file", str(candidate)
    return "builtin", canonical_device_icon_kind(kind)


def get_custom_icon_data_url(
    custom_icon: str,
    icons_dir: Optional[Path] = None,
) -> str:
    """读取缓存的自定义 PNG 并返回 data:image/png;base64 URI；缺失或损坏返回空字符串。"""
    norm = normalize_custom_icon_value(custom_icon)
    if not norm.startswith("file:"):
        return ""
    fname = norm.split(":", 1)[1]
    base_dir = Path(icons_dir) if icons_dir is not None else get_custom_icons_dir()
    candidate = base_dir / fname
    try:
        st = candidate.stat()
        if not candidate.is_file() or st.st_size <= 0:
            return ""
        cache_key = (str(candidate), int(st.st_mtime_ns))
        with _DATA_URL_CACHE_LOCK:
            cached = _DATA_URL_CACHE.get(cache_key)
            if cached is not None:
                _DATA_URL_CACHE.move_to_end(cache_key)
                return cached
        raw = candidate.read_bytes()
        url = "data:image/png;base64," + base64.b64encode(raw).decode("ascii")
        with _DATA_URL_CACHE_LOCK:
            _DATA_URL_CACHE[cache_key] = url
            _DATA_URL_CACHE.move_to_end(cache_key)
            while len(_DATA_URL_CACHE) > MAX_DATA_URL_CACHE_ENTRIES:
                _DATA_URL_CACHE.popitem(last=False)
        return url
    except OSError:
        return ""


def _apply_rounded_corners_pil(rgba: Image.Image, radius_px: float) -> Image.Image:
    """对 RGBA 图像执行 4x 超采样抗锯齿圆角蒙版裁切，保留原有透明通道。"""
    w, h = rgba.size
    r = max(0.0, min(float(radius_px), min(w, h) / 2.0))
    if r <= 0.1 or w <= 2 or h <= 2:
        return rgba
    ss = 4
    mask_hi = Image.new("L", (w * ss, h * ss), 0)
    mask = None
    alpha = None
    combined = None
    try:
        ImageDraw.Draw(mask_hi).rounded_rectangle(
            [0, 0, w * ss - 1, h * ss - 1],
            radius=int(round(r * ss)),
            fill=255,
        )
        mask = mask_hi.resize((w, h), Image.Resampling.BOX)
        out = rgba.copy()
        alpha = out.getchannel("A")
        combined = ImageChops.multiply(alpha, mask)
        out.putalpha(combined)
        return out
    finally:
        for tmp in (combined, alpha, mask, mask_hi):
            if tmp is not None:
                try:
                    tmp.close()
                except Exception:
                    pass


def render_custom_or_device_icon_pil(
    kind: str,
    custom_icon: str = "",
    size: int = 24,
    is_dark: bool = False,
    color: Optional[tuple[int, int, int, int]] = None,
    icons_dir: Optional[Path] = None,
    corner_radius: float = 0.0,
) -> Image.Image:
    """统一渲染设备图标：上传图片保持原色绝不反色（可选平滑圆角裁切），内置图标随主题单色渲染，缺失静默回退。"""
    spec_type, spec_val = resolve_device_icon_spec(kind, custom_icon, icons_dir=icons_dir)
    target_px = max(12, int(size))
    if spec_type == "file":
        try:
            with Image.open(spec_val) as im:
                rgba = im.convert("RGBA")
            if rgba.size != (target_px, target_px):
                resized = rgba.resize((target_px, target_px), Image.Resampling.LANCZOS)
                rgba.close()
                rgba = resized
            if corner_radius and corner_radius > 0.0:
                rounded = _apply_rounded_corners_pil(rgba, float(corner_radius))
                if rounded is not rgba:
                    rgba.close()
                rgba = rounded
            return rgba
        except Exception:
            spec_val = canonical_device_icon_kind(kind)
    return render_device_icon_pil(spec_val, size=target_px, is_dark=is_dark, color=color)


# ================= 任务栏常显电量条专用 1.5px 纤细原生线框图标（6 大品类 + 兜底） =================
TASKBAR_WIREFRAME_SVGS: dict[str, str] = {
    "mouse": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" '
        'fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
        '<rect x="6.5" y="2.5" width="11" height="19" rx="5.5"/>'
        '<line x1="12" y1="2.5" x2="12" y2="6.0"/>'
        '<rect x="10.9" y="6.0" width="2.2" height="4.2" rx="1.1"/>'
        '<circle cx="12" cy="12.5" r="0.6" fill="currentColor" stroke="none"/>'
        "</svg>"
    ),
    "keyboard": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" '
        'fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
        '<rect x="2.2" y="5.8" width="19.6" height="12.4" rx="2.0"/>'
        '<line x1="5.2" y1="9.2" x2="6.2" y2="9.2"/>'
        '<line x1="8.4" y1="9.2" x2="9.4" y2="9.2"/>'
        '<line x1="11.6" y1="9.2" x2="12.6" y2="9.2"/>'
        '<line x1="14.8" y1="9.2" x2="15.8" y2="9.2"/>'
        '<line x1="18.0" y1="9.2" x2="18.8" y2="9.2"/>'
        '<line x1="5.8" y1="12.1" x2="6.8" y2="12.1"/>'
        '<line x1="9.0" y1="12.1" x2="10.0" y2="12.1"/>'
        '<line x1="12.2" y1="12.1" x2="13.2" y2="12.1"/>'
        '<line x1="15.4" y1="12.1" x2="16.4" y2="12.1"/>'
        '<line x1="18.2" y1="12.1" x2="18.8" y2="12.1"/>'
        '<line x1="7.8" y1="15.1" x2="16.2" y2="15.1"/>'
        "</svg>"
    ),
    "headset": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" '
        'fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M4.2 13.5V11.8A7.8 7.8 0 0 1 19.8 11.8V13.5"/>'
        '<rect x="2.8" y="12.6" width="3.8" height="7.2" rx="1.9"/>'
        '<rect x="17.4" y="12.6" width="3.8" height="7.2" rx="1.9"/>'
        "</svg>"
    ),
    "earbuds": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" '
        'fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M7.8 11.4H6.4a3.4 3.4 0 1 1 0-6.8h1.1a2.7 2.7 0 0 1 2.7 2.7v11.6a1.2 1.2 0 0 1-2.4 0v-7.5Z"/>'
        '<circle cx="6.2" cy="8.0" r="0.7" fill="currentColor" stroke="none"/>'
        '<path d="M16.2 11.4h1.4a3.4 3.4 0 1 0 0-6.8h-1.1a2.7 2.7 0 0 0-2.7 2.7v11.6a1.2 1.2 0 0 0 2.4 0v-7.5Z"/>'
        '<circle cx="17.8" cy="8.0" r="0.7" fill="currentColor" stroke="none"/>'
        "</svg>"
    ),
    "gamepad": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" '
        'fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M6.4 6.8h11.2a4.1 4.1 0 0 1 4.0 3.3l.9 5.3a2.7 2.7 0 0 1-4.6 2.3l-2.0-1.9H8.1l-2.0 1.9a2.7 2.7 0 0 1-4.6-2.3l.9-5.3a4.1 4.1 0 0 1 4.0-3.3Z"/>'
        '<line x1="7.4" y1="10.2" x2="7.4" y2="13.8"/>'
        '<line x1="5.6" y1="12.0" x2="9.2" y2="12.0"/>'
        '<circle cx="16.4" cy="10.5" r="0.8" fill="currentColor" stroke="none"/>'
        '<circle cx="18.0" cy="12.1" r="0.8" fill="currentColor" stroke="none"/>'
        '<circle cx="16.4" cy="13.7" r="0.8" fill="currentColor" stroke="none"/>'
        '<circle cx="14.8" cy="12.1" r="0.8" fill="currentColor" stroke="none"/>'
        "</svg>"
    ),
    "speaker": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" '
        'fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
        '<ellipse cx="12" cy="4.8" rx="6.2" ry="2.1"/>'
        '<path d="M5.8 4.8v14.0c0 1.2 2.8 2.2 6.2 2.2s6.2-1.0 6.2-2.2V4.8"/>'
        '<circle cx="8.6" cy="13.4" r="0.65" fill="currentColor" stroke="none"/>'
        '<circle cx="10.9" cy="13.8" r="0.65" fill="currentColor" stroke="none"/>'
        '<circle cx="13.1" cy="13.8" r="0.65" fill="currentColor" stroke="none"/>'
        '<circle cx="15.4" cy="13.4" r="0.65" fill="currentColor" stroke="none"/>'
        '<circle cx="8.6" cy="16.2" r="0.65" fill="currentColor" stroke="none"/>'
        '<circle cx="10.9" cy="16.6" r="0.65" fill="currentColor" stroke="none"/>'
        '<circle cx="13.1" cy="16.6" r="0.65" fill="currentColor" stroke="none"/>'
        '<circle cx="15.4" cy="16.2" r="0.65" fill="currentColor" stroke="none"/>'
        "</svg>"
    ),
    "other": (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="16" height="16" '
        'fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
        '<rect x="5.2" y="5.2" width="13.6" height="13.6" rx="3.2"/>'
        '<circle cx="12" cy="12" r="2.2"/>'
        "</svg>"
    ),
}


def get_taskbar_wireframe_svg(kind: str, size: int = 16) -> str:
    """返回任务栏常显电量条专用的 1.5px 纤细线框 SVG 源码。"""
    key = canonical_device_icon_kind(kind)
    svg = TASKBAR_WIREFRAME_SVGS.get(key, TASKBAR_WIREFRAME_SVGS["other"])
    px = max(12, int(size))
    return svg.replace('width="16" height="16"', f'width="{px}" height="{px}"')


def render_taskbar_wireframe_icon_pil(
    kind: str,
    size: int = 16,
    is_dark: bool = True,
    color: Optional[tuple[int, int, int, int]] = None,
) -> Image.Image:
    """以 8x 超采样光栅化 1.5px 纤细原生线框图标（透明底、自适应浅/深色任务栏）。"""
    key = canonical_device_icon_kind(kind)
    rgba = color if color is not None else ((246, 248, 250, 255) if is_dark else (27, 27, 27, 255))
    target_px = max(12, int(size))
    ss = 8
    w = target_px * ss
    im = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    def _xy(x: float, y: float) -> tuple[float, float]:
        return (x / 24.0 * w, y / 24.0 * w)

    def _box(x0: float, y0: float, x1: float, y1: float) -> list[float]:
        return [x0 / 24.0 * w, y0 / 24.0 * w, x1 / 24.0 * w, y1 / 24.0 * w]

    sw = max(2, int(round(1.5 / 24.0 * w)))
    dot_r = max(1.0, 0.72 / 24.0 * w)

    if key == "mouse":
        d.rounded_rectangle(_box(6.5, 2.5, 17.5, 21.5), radius=5.5 / 24.0 * w, outline=rgba, width=sw)
        d.line([_xy(12.0, 2.5), _xy(12.0, 6.0)], fill=rgba, width=sw)
        d.rounded_rectangle(_box(10.8, 6.0, 13.2, 10.2), radius=1.2 / 24.0 * w, outline=rgba, width=max(2, int(round(sw * 0.9))))
        cx, cy = _xy(12.0, 12.6)
        d.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill=rgba)
    elif key == "keyboard":
        d.rounded_rectangle(_box(2.0, 5.8, 22.0, 18.2), radius=2.1 / 24.0 * w, outline=rgba, width=sw)
        key_w = max(2, int(round(1.25 / 24.0 * w)))
        for kx in (5.0, 8.2, 11.4, 14.6, 17.8):
            d.line([_xy(kx, 9.2), _xy(kx + 1.2, 9.2)], fill=rgba, width=key_w)
        for kx in (5.6, 8.8, 12.0, 15.2, 18.0):
            d.line([_xy(kx, 12.1), _xy(kx + 1.0, 12.1)], fill=rgba, width=key_w)
        d.line([_xy(7.6, 15.1), _xy(16.4, 15.1)], fill=rgba, width=key_w)
    elif key == "headset":
        d.arc(_box(4.2, 3.8, 19.8, 19.4), start=180, end=360, fill=rgba, width=sw)
        d.line([_xy(4.2, 11.6), _xy(4.2, 13.4)], fill=rgba, width=sw)
        d.line([_xy(19.8, 11.6), _xy(19.8, 13.4)], fill=rgba, width=sw)
        d.rounded_rectangle(_box(2.6, 12.4, 6.6, 19.8), radius=2.0 / 24.0 * w, outline=rgba, width=sw)
        d.rounded_rectangle(_box(17.4, 12.4, 21.4, 19.8), radius=2.0 / 24.0 * w, outline=rgba, width=sw)
    elif key == "earbuds":
        # 左耳塞（外轮廓 + 耳机柄 + 内小圆点）
        d.rounded_rectangle(_box(2.8, 4.4, 10.2, 11.2), radius=3.4 / 24.0 * w, outline=rgba, width=sw)
        d.rounded_rectangle(_box(7.4, 10.2, 10.2, 20.2), radius=1.4 / 24.0 * w, outline=rgba, width=sw)
        # 擦除头部与柄部重合段内线
        d.rectangle(_box(7.8, 10.0, 9.8, 11.6), fill=(0, 0, 0, 0))
        d.line([_xy(10.2, 9.2), _xy(10.2, 11.8)], fill=rgba, width=sw)
        cx, cy = _xy(6.0, 7.8)
        d.ellipse([cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r], fill=rgba)
        # 右耳塞镜像
        d.rounded_rectangle(_box(13.8, 4.4, 21.2, 11.2), radius=3.4 / 24.0 * w, outline=rgba, width=sw)
        d.rounded_rectangle(_box(13.8, 10.2, 16.6, 20.2), radius=1.4 / 24.0 * w, outline=rgba, width=sw)
        d.rectangle(_box(14.2, 10.0, 16.2, 11.6), fill=(0, 0, 0, 0))
        d.line([_xy(13.8, 9.2), _xy(13.8, 11.8)], fill=rgba, width=sw)
        cx2, cy2 = _xy(18.0, 7.8)
        d.ellipse([cx2 - dot_r, cy2 - dot_r, cx2 + dot_r, cy2 + dot_r], fill=rgba)
    elif key == "gamepad":
        pts = [
            _xy(6.4, 6.8),
            _xy(17.6, 6.8),
            _xy(20.6, 8.2),
            _xy(22.1, 15.6),
            _xy(20.4, 18.2),
            _xy(17.6, 17.4),
            _xy(15.6, 15.4),
            _xy(8.4, 15.4),
            _xy(6.4, 17.4),
            _xy(3.6, 18.2),
            _xy(1.9, 15.6),
            _xy(3.4, 8.2),
            _xy(6.4, 6.8),
        ]
        d.line(pts, fill=rgba, width=sw, joint="curve")
        # 左侧十字键 +
        d.line([_xy(7.4, 10.1), _xy(7.4, 13.9)], fill=rgba, width=max(2, int(round(sw * 0.9))))
        d.line([_xy(5.5, 12.0), _xy(9.3, 12.0)], fill=rgba, width=max(2, int(round(sw * 0.9))))
        # 右侧四键小圆点
        br = max(1.1, 0.82 / 24.0 * w)
        for bx, by in ((16.4, 10.4), (18.0, 12.0), (16.4, 13.6), (14.8, 12.0)):
            px_b, py_b = _xy(bx, by)
            d.ellipse([px_b - br, py_b - br, px_b + br, py_b + br], fill=rgba)
    elif key == "speaker":
        # 圆柱体智能音箱：顶部椭圆 + 两侧竖边 + 底部弧线 + 扬声器点阵
        d.ellipse(_box(5.8, 2.8, 18.2, 6.8), outline=rgba, width=sw)
        d.line([_xy(5.8, 4.8), _xy(5.8, 18.8)], fill=rgba, width=sw)
        d.line([_xy(18.2, 4.8), _xy(18.2, 18.8)], fill=rgba, width=sw)
        d.arc(_box(5.8, 16.6, 18.2, 21.0), start=0, end=180, fill=rgba, width=sw)
        sr = max(1.0, 0.65 / 24.0 * w)
        for row_y in (13.4, 16.2):
            for col_x, dy in ((8.4, 0.0), (10.8, 0.4), (13.2, 0.4), (15.6, 0.0)):
                px_s, py_s = _xy(col_x, row_y + dy)
                d.ellipse([px_s - sr, py_s - sr, px_s + sr, py_s + sr], fill=rgba)
    else:
        d.rounded_rectangle(_box(5.0, 5.0, 19.0, 19.0), radius=3.2 / 24.0 * w, outline=rgba, width=sw)
        d.ellipse(_box(9.8, 9.8, 14.2, 14.2), outline=rgba, width=sw)

    return im.resize((target_px, target_px), Image.Resampling.LANCZOS)


def render_taskbar_icon_or_custom_pil(
    kind: str,
    custom_icon: str = "",
    *,
    size: int = 16,
    is_dark: bool = True,
    color: Optional[tuple[int, int, int, int]] = None,
    icons_dir: Optional[Path] = None,
    corner_radius: float = 3.5,
) -> Image.Image:
    """任务栏常显电量条专用图标渲染：自定义图片保持原色并做柔和圆角裁切，内置品类使用 1.5px 纤细线框图标。"""
    spec_type, spec_val = resolve_device_icon_spec(kind, custom_icon, icons_dir=icons_dir)
    if spec_type == "file":
        return render_custom_or_device_icon_pil(
            kind,
            custom_icon=custom_icon,
            size=size,
            is_dark=is_dark,
            color=color,
            icons_dir=icons_dir,
            corner_radius=corner_radius,
        )
    return render_taskbar_wireframe_icon_pil(spec_val, size=size, is_dark=is_dark, color=color)
