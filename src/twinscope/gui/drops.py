"""拖放决策(纯函数)+ 半区判定(一期规格 §4.7)。"""
from __future__ import annotations

import os


def classify_drop(local_paths: list[str]) -> tuple:
    if not local_paths:
        return ("ignore",)
    dirs = [p for p in local_paths if os.path.isdir(p)]
    files = [p for p in local_paths if os.path.isfile(p)]
    if len(local_paths) != len(dirs) + len(files):
        return ("ignore",)
    if dirs and files:
        return ("mixed",)
    if len(dirs) == 2:
        return ("folder-session", dirs[0], dirs[1])
    if len(files) == 2:
        return ("text-session", files[0], files[1])
    if len(dirs) == 1:
        return ("setup-folder", dirs[0])
    if len(files) == 1:
        return ("setup-text", files[0])
    return ("ignore",)


def side_at_x(width: int, x: int) -> str:
    return "left" if x < width / 2 else "right"
