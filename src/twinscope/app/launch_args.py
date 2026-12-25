"""启动位置参数解析(规格 docs/superpowers/specs/2026-12-05-phase1c-cli-launch-args.md §2)。

纯标准库、零 Qt:文件系统谓词(isfile/isdir/exists)注入,GUI 层只消费结果。
LaunchRequest.message 非空 = 需弹 critical 后回首页(three_files/three_dirs/mixed 的
面向用户文案在解析层单源维护,矩阵可单测);路径不存在 → LaunchError。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

MAX_PATHS = 3

MSG_THREE_FILES = "三方文件对比将在后续版本提供"
MSG_THREE_DIRS = "文件夹暂仅支持两方对比"
MSG_MIXED = "参数类型必须一致"
MSG_TOO_MANY = "最多支持 {max} 个路径参数,收到 {n} 个"
MSG_MISSING = "路径不存在: {path}"

_FILE_KINDS = {1: "one_file", 2: "two_files", 3: "three_files"}
_DIR_KINDS = {1: "one_dir", 2: "two_dirs", 3: "three_dirs"}
_DEFERRED_MSG = {"three_files": MSG_THREE_FILES, "three_dirs": MSG_THREE_DIRS}


@dataclass
class LaunchRequest:
    """可路由的解析结果:kind ∈ {none, one_file, two_files, three_files, one_dir,
    two_dirs, three_dirs, mixed};paths 原样保留(不去重)。"""

    kind: str
    paths: list[str] = field(default_factory=list)
    message: str = ""  # 非空 → 主窗口 critical 后回首页


@dataclass
class LaunchError:
    """不可路由的解析失败(路径不存在等):message 为面向用户的完整中文文案。"""

    message: str


def parse_launch_args(
    paths: list[str],
    isfile: Callable[[str], bool],
    isdir: Callable[[str], bool],
    exists: Callable[[str], bool],
) -> LaunchRequest | LaunchError:
    """按规格 §2 矩阵归类位置参数;文件系统事实一律取自注入谓词。"""
    if not paths:
        return LaunchRequest("none", [])
    if len(paths) > MAX_PATHS:
        return LaunchError(MSG_TOO_MANY.format(max=MAX_PATHS, n=len(paths)))
    for p in paths:
        if not exists(p) or not (isfile(p) or isdir(p)):
            return LaunchError(MSG_MISSING.format(path=p))
    n_file = sum(1 for p in paths if isfile(p))
    if n_file == len(paths):  # 全为文件(含同路径重复,不去重)
        kind = _FILE_KINDS[n_file]
        return LaunchRequest(kind, list(paths), _DEFERRED_MSG.get(kind, ""))
    if n_file == 0:  # 全为文件夹
        kind = _DIR_KINDS[len(paths)]
        return LaunchRequest(kind, list(paths), _DEFERRED_MSG.get(kind, ""))
    return LaunchRequest("mixed", list(paths), MSG_MIXED)
