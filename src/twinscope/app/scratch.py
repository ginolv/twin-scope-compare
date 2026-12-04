"""空白文本会话的 scratch 临时文件(FR-03-15):会话关闭即清理,不进最近列表。"""
from __future__ import annotations

import os
import shutil
import tempfile
import uuid

_BASE = "twinscope-scratch"


def new_scratch_pair() -> tuple[str, str, str]:
    d = os.path.join(tempfile.gettempdir(), _BASE, f"{os.getpid()}-{uuid.uuid4().hex[:8]}")
    os.makedirs(d, exist_ok=True)
    l = os.path.join(d, "left.txt")
    r = os.path.join(d, "right.txt")
    for p in (l, r):
        with open(p, "w", encoding="utf-8"):
            pass
    return l, r, d


def cleanup_scratch(directory: str) -> None:
    shutil.rmtree(directory, ignore_errors=True)
