"""读取简单 KEY=VALUE 配置，不执行 shell；环境变量优先。"""
from __future__ import annotations

import os
import re
import shlex
from pathlib import Path

CONFIG_FILE = Path.home() / ".config/claude-autowork/config.env"


def read_file(path: Path | None = None) -> dict[str, str]:
    """支持空行、# 注释、单/双引号；不展开变量或命令替换。"""
    path = path if path is not None else CONFIG_FILE
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return {}
    values: dict[str, str] = {}
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise ValueError(f"{path}:{number}：需要 KEY=VALUE")
        try:
            parts = shlex.split(value, comments=True, posix=True)
        except ValueError as err:
            raise ValueError(f"{path}:{number}：引号未闭合") from err
        if len(parts) > 1:
            raise ValueError(f"{path}:{number}：含空格的值需要引号")
        values[key] = parts[0] if parts else ""
    return values


def get(key: str, default: str | None = None) -> str | None:
    if key in os.environ:
        value = os.environ[key]
    else:
        value = read_file().get(key)
    if value:
        return value
    if key == "SESSION_CWD" and default is None:
        return str(Path.home() / "workspace")
    if value is not None:
        return value
    return default
