"""按配置、仓库、旧路径查找已获提醒事项权限的 hands-ek。"""
from __future__ import annotations

import subprocess
from functools import lru_cache
from pathlib import Path

from common import config

LIST = "提醒事项"
BUNDLED = Path(__file__).resolve().parent.parent / "tools/hands-ek/bin/hands-ek"
LEGACY = Path.home() / ".local/share/hands/bin/hands-ek"


@lru_cache(maxsize=1)
def find() -> Path | None:
    configured = config.get("HANDS_EK")
    candidates = ([Path(configured).expanduser()] if configured else []) + [BUNDLED, LEGACY]
    seen: set[Path] = set()
    for candidate in candidates:
        candidate = candidate.resolve()
        if candidate in seen or not candidate.is_file():
            continue
        seen.add(candidate)
        try:
            result = subprocess.run([str(candidate), "open", LIST], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            return candidate
        # 3 = 无权限；其他失败（如列表不存在）也不能用于读提醒。
    return None
