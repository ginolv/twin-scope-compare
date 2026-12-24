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
    IGNORED = "ignored"  # 命中忽略规则(黑名单):不参与判定与同步,视图可按开关显隐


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
    # 四期 Task 1 渲染标记:不改 hunk 结构与行对齐(关键简化裁决),未开启时为空
    moved: frozenset[int] = frozenset()  # 移动块标记(左域行号;detect_moves 开关)
    pairs: dict[int, int] = field(default_factory=dict)  # 相似行配对 左行→右行(similar_pairs 开关)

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
    ignored: bool = False  # 命中忽略规则(黑名单);对齐时任一侧 ignored → IGNORED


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
    ignored: int = 0  # 命中忽略规则的条目数(不计入 errors)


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
class TripleRow:
    """三方对齐的一屏行(10C):base/b/c 为各栏原文行号,None 表示该栏填充行。

    hunk_b/hunk_c:该屏行落在 b-vs-a / c-vs-a 差异内的 hunk 序号;-1 表示与基准
    无差异(填充行与插入行按归属 hunk 记号,是视图染色的依据)。
    """

    base: int | None
    b: int | None
    c: int | None
    hunk_b: int = -1
    hunk_c: int = -1


@dataclass(frozen=True)
class TripleNav:
    """三方差异导航目标:row 为对齐屏行号;pane ∈ {"b","c"};hunk 为该栏 hunk 序号。"""

    row: int
    pane: str
    hunk: int


@dataclass
class TripleDiffResult:
    """三方行对齐结果:a=左栏基准,b=中栏,c=右栏(spec phase1c §3)。"""

    base_lines: list[str]  # a 原文(左栏,基准)
    b_lines: list[str]  # 中栏原文
    c_lines: list[str]  # 右栏原文
    rows: list[TripleRow]
    hunks_b: list[Hunk]  # b-vs-a(a=base 原文行号,b=中栏原文行号)
    hunks_c: list[Hunk]  # c-vs-a(a=base 原文行号,c=右栏原文行号)
    nav: list[TripleNav] = field(default_factory=list)  # 按 row 升序;同 row b 先于 c
    identical: bool = False
    b_diff_lines: int = 0  # 中栏与基准不同的屏行数(改/增/删填充)
    c_diff_lines: int = 0

    @property
    def total_rows(self) -> int:
        return len(self.rows)


@dataclass(frozen=True)
class CompareOptions:
    mode: CompareMode = CompareMode.BINARY
    tolerance_sec: float = 2.0
    quick_hash_bytes: int = 64 * 1024  # BINARY 模式只哈希前 64 KiB(spec §4.3)


@dataclass(frozen=True)
class DecodeResult:
    text: str
    encoding: str
