"""空白侧 scratch 临时文件(FR-03-15):会话关闭即清理,不进最近列表。"""
from __future__ import annotations

import os
import shutil
import tempfile
import uuid

_BASE = "twinscope-scratch"


def scratch_base() -> str:
    """scratch 根目录(帮助菜单「打开临时文件目录」入口);是否已创建由调用方判定。"""
    return os.path.join(tempfile.gettempdir(), _BASE)


def new_scratch_pair() -> tuple[str, str, str]:
    d = os.path.join(tempfile.gettempdir(), _BASE, f"{os.getpid()}-{uuid.uuid4().hex[:8]}")
    os.makedirs(d, exist_ok=True)
    lp = os.path.join(d, "left.txt")
    rp = os.path.join(d, "right.txt")
    for p in (lp, rp):
        with open(p, "w", encoding="utf-8"):
            pass
    return lp, rp, d


def new_scratch_side() -> tuple[str, str]:
    """单个空白侧的 scratch 临时文件;返回 (文件路径, 目录)。

    10A:空白侧可单独出现(file/clipboard + blank 组合),按侧建独立目录,
    便于该侧被换源为文件时立即清理而不影响另一侧。
    """
    d = os.path.join(tempfile.gettempdir(), _BASE, f"{os.getpid()}-{uuid.uuid4().hex[:8]}")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "side.txt")
    with open(p, "w", encoding="utf-8"):
        pass
    return p, d


def cleanup_scratch(directory: str) -> bool:
    """清理 scratch 目录;返回是否已不存在(True=清理成功或本就缺失)。"""
    shutil.rmtree(directory, ignore_errors=True)
    return not os.path.isdir(directory)
