"""BattDock 运行入口。

既支持 ``python -m battdock``，也支持直接执行本文件
（``python src/battdock/__main__.py``，供 tools/启动BattDock.vbs 使用）。
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from battdock.mouse_battery_app import main

if __name__ == "__main__":
    main()
