"""BattDock 应用包：轻量化 Windows 无线外设电量管理工具。

源码统一收拢在 ``src/battdock``；使用 ``python -m battdock`` 或
``python src/battdock/__main__.py`` 启动。
"""

from __future__ import annotations

from .brand import APP_NAME, APP_VERSION

__all__ = ["APP_NAME", "APP_VERSION"]
__version__ = APP_VERSION
