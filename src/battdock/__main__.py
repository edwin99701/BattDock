"""BattDock 运行入口。

既支持 ``python -m battdock``，也支持直接执行本文件
（``python src/battdock/__main__.py``，供 tools/启动BattDock.vbs 使用）。
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# 在导入主应用与重型依赖之前最早打点，精确记录进程冷启动各阶段毫秒耗时
from battdock.startup_profiler import GLOBAL_STARTUP_PROFILER  # noqa: E402, F401
from battdock.mouse_battery_app import main  # noqa: E402

if __name__ == "__main__":
    main()
