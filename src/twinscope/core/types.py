"""引擎层公共类型:枚举、数据类、异常、取消令牌(spec §3 core/types.py)。"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum


class EntryStatus(Enum):
    SAME = "same"
    DIFFERENT = "different"
    LEFT_ONLY = "left_only"
    RIGHT_ONLY = "right_only"
    ERROR = "error"


class CompareMode(Enum):
    TIMESTAMP = "timestamp"
    SIZE = "size"
    BINARY = "binary"
    CONTENT = "content"


class Granularity(Enum):
    WORD = "word"
    CHAR = "char"


class CancelledError(Exception):
    """用户取消。"""


class ScanError(Exception):
    """根路径不存在或不可读。"""


class FileTooLargeError(Exception):
    """文本文件超过大小护栏。"""


class BinaryFileError(Exception):
    """目标文件疑似二进制,文本视图不可用。"""


class CancellationToken:
    """线程安全的取消令牌(spec §6)。"""

    def __init__(self) -> None:
        self._ev = threading.Event()

    def cancel(self) -> None:
        self._ev.set()

    @property
    def cancelled(self) -> bool:
        return self._ev.is_set()

    def check(self) -> None:
        if self._ev.is_set():
            raise CancelledError("用户取消")


@dataclass(frozen=True)
class Hunk:
    a_start: int
    a_end: int
    b_start: int
    b_end: int


@dataclass(frozen=True)
class RowMapping:
    left: int | None
    right: int | None
    hunk: int  # -1 表示不在差异内


@dataclass(frozen=True)
class InlineSpan:
    is_left: bool
    start: int
    end: int


@dataclass
class TextDiffResult:
    left_lines: list[str]
    right_lines: list[str]
    hunks: list[Hunk]
    mapping: list[RowMapping]
    identical: bool = False
    same_lines: int = 0
    diff_lines: int = 0

    @property
    def total_rows(self) -> int:
        return len(self.mapping)

    def hunk_index_at_row(self, row: int) -> int:
        """第 row 屏行所属 hunk 序号;-1 表示不在差异内。"""
        if 0 <= row < len(self.mapping):
            return self.mapping[row].hunk
        return -1

    def row_for_hunk(self, i: int) -> int:
        """hunk i 在映射中的起始屏行;找不到返回 -1。"""
        for r, m in enumerate(self.mapping):
            if m.hunk == i:
                return r
        return -1


@dataclass(frozen=True)
class VfsEntry:
    relpath: str  # posix 风格 '/' 分隔
    name: str
    is_dir: bool
    size: int = 0
    mtime_ns: int = 0


@dataclass
class AlignedRow:
    relpath: str
    name: str
    is_dir: bool
    status: EntryStatus
    left: VfsEntry | None
    right: VfsEntry | None
    has_diff_below: bool = False  # 目录聚合:子树含差异


@dataclass
class FolderStats:
    same: int = 0
    different: int = 0
    left_only: int = 0
    right_only: int = 0
    errors: int = 0


@dataclass
class FolderDiffResult:
    rows: list[AlignedRow]
    stats: FolderStats
    left_root: str
    right_root: str

    def index_by_relpath(self) -> dict[str, int]:
        return {row.relpath: i for i, row in enumerate(self.rows)}


@dataclass(frozen=True)
class DiffOptions:
    max_edit_distance: int = -1  # <0 自适应(Myers D 熔断)
    max_file_bytes: int = 200 * 1024 * 1024  # 200 MB 护栏(spec §7)


@dataclass(frozen=True)
class CompareOptions:
    mode: CompareMode = CompareMode.BINARY
    tolerance_sec: float = 2.0
    quick_hash_bytes: int = 64 * 1024  # BINARY 模式只哈希前 64 KiB(spec §4.3)


@dataclass(frozen=True)
class DecodeResult:
    text: str
    encoding: str
