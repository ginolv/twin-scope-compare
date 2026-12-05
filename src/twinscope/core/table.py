"""表格比较引擎:CSV/TSV 解析 + 行序/主键对齐 + 单元格级 diff(零 Qt)。
spec phase2 §5;XLSX/列映射/导出为后续期非目标。"""
from __future__ import annotations

import csv
from dataclasses import dataclass

from .types import CancellationToken

_MAX_D = 3000  # 行对齐 Myers 自适应上限;超限整块替换回退(与三方引擎 _DEFAULT_MAX_D 同值)


@dataclass
class TableData:
    rows: list[list[str]]
    encoding: str = "utf-8"


@dataclass(frozen=True)
class AlignedTableRow:
    kind: str  # same | changed | left_only | right_only
    a: list[str] | None
    b: list[str] | None
    diff_cols: frozenset[int] = frozenset()


@dataclass
class TableDiffResult:
    rows: list[AlignedTableRow]
    same: int = 0
    added: int = 0
    removed: int = 0
    changed: int = 0
    cells: int = 0  # 变更单元格总数

    @property
    def total_rows(self) -> int:
        return len(self.rows)


def parse_table(
    path: str,
    delimiter: str,
    encoding: str | None,
    token: CancellationToken | None = None,
) -> TableData:
    """stdlib csv 解析;encoding=None 时走 charset-normalizer 探测(loader 同源)。"""
    from .text.encoding import decode_bytes

    with open(path, "rb") as f:
        data = f.read()
    if token is not None:
        token.check()
    if encoding is None:
        encoding = decode_bytes(data).encoding
    text = data.decode(encoding)
    rows = list(csv.reader(text.splitlines(), delimiter=delimiter))
    return TableData(rows=rows, encoding=encoding)


def align_tables(a: TableData, b: TableData, mode: str, key_col: int = 0) -> TableDiffResult:
    if mode == "key":
        return _align_key(a, b, key_col)
    return _align_row(a, b)


class _RowIds:
    """行元组 → 稳定 int id;语义同 myers.LineIds,键为 tuple(行不可哈希 list 先转元组)。

    每次调用独立池(triple.py 先例:base∪b∪c 共享去重池,无跨调用状态泄漏),
    两表同内容行 → 同 id,Myers 退化为整数序列 diff。
    """

    def __init__(self) -> None:
        self._map: dict[tuple[str, ...], int] = {}

    def add(self, row: tuple[str, ...]) -> int:
        i = self._map.get(row)
        if i is None:
            i = len(self._map)
            self._map[row] = i
        return i


def _cmp_rows(a: list[str] | None, b: list[str] | None) -> tuple[str, frozenset[int]]:
    if a is None:
        return "right_only", frozenset()
    if b is None:
        return "left_only", frozenset()
    n = max(len(a), len(b))
    diff = {i for i in range(n) if (a[i] if i < len(a) else "") != (b[i] if i < len(b) else "")}
    return ("same", frozenset()) if not diff else ("changed", frozenset(diff))


def _mk(
    a: list[str] | None, b: list[str] | None
) -> tuple[str, AlignedTableRow]:
    kind, diff = _cmp_rows(a, b)
    return kind, AlignedTableRow(kind, a, b, diff)


def _acc(res: TableDiffResult, kind: str, row: AlignedTableRow) -> None:
    if kind == "same":
        res.same += 1
    elif kind == "changed":
        res.changed += 1
        res.cells += len(row.diff_cols)
    elif kind == "left_only":
        res.removed += 1
    else:
        res.added += 1


def _similar(ra: list[str], rb: list[str]) -> bool:
    """相邻删/插行是否值得配成 changed:至少一个同列单元格相等。

    纯整行替换(如 ["2"] vs ["9"])保持 删除+新增 统计,不虚报变更行。
    """
    return any(ra[i] == rb[i] for i in range(min(len(ra), len(rb))))


def _align_row(a: TableData, b: TableData) -> TableDiffResult:
    # 行单位 = tuple(单元格);复用 Myers 行 diff 做行对齐(内容相同 → 同 id)
    from .diff.myers import diff_ids

    pool = _RowIds()
    ai = [pool.add(tuple(r)) for r in a.rows]
    bi = [pool.add(tuple(r)) for r in b.rows]
    runs = diff_ids(ai, bi, _MAX_D)
    if runs is None:  # D 熔断:整块替换回退(与三方引擎一致)
        runs = []
        if ai:
            runs.append(("-", len(ai)))
        if bi:
            runs.append(("+", len(bi)))

    out: list[AlignedTableRow] = []
    res = TableDiffResult(rows=out)
    ops = [op for op, _n in runs for _ in range(_n)]  # 段计数展开为逐行 op 流
    ia = ib = i = 0
    n = len(ops)
    while i < n:
        if ops[i] == "=":
            kind, row = _mk(a.rows[ia], b.rows[ib])
            out.append(row)
            _acc(res, kind, row)
            ia, ib, i = ia + 1, ib + 1, i + 1
            continue
        # 连续 -/+ 混合块:逐位扫描同块内 删行×插行,相似 → changed,否则删除先行
        j = i
        minus = plus = 0
        while j < n and ops[j] in "-+":
            minus += ops[j] == "-"
            plus += ops[j] == "+"
            j += 1
        while minus and plus:
            ra, rb = a.rows[ia], b.rows[ib]
            if _similar(ra, rb):
                kind, row = _mk(ra, rb)
                ia, ib, minus, plus = ia + 1, ib + 1, minus - 1, plus - 1
            else:
                kind, row = _mk(ra, None)
                ia, minus = ia + 1, minus - 1
            out.append(row)
            _acc(res, kind, row)
        while minus:  # 无可配插行 → 纯删除
            kind, row = _mk(a.rows[ia], None)
            out.append(row)
            _acc(res, kind, row)
            ia, minus = ia + 1, minus - 1
        while plus:  # 剩余插行 → 纯新增
            kind, row = _mk(None, b.rows[ib])
            out.append(row)
            _acc(res, kind, row)
            ib, plus = ib + 1, plus - 1
        i = j
    return res


def _align_key(a: TableData, b: TableData, key_col: int) -> TableDiffResult:
    def keys(t: TableData) -> tuple[dict[str, int], list[str]]:
        seen: dict[str, int] = {}
        order: list[str] = []
        for i, r in enumerate(t.rows):
            k = r[key_col] if key_col < len(r) else ""
            if k not in seen:  # 键冲突取先出现
                seen[k] = i
                order.append(k)
        return seen, order

    sa, oa = keys(a)
    sb, ob = keys(b)
    out: list[AlignedTableRow] = []
    res = TableDiffResult(rows=out)
    for k in [x for x in oa if x in sb] + [x for x in oa if x not in sb] + [x for x in ob if x not in sa]:
        ra = a.rows[sa[k]] if k in sa else None
        rb = b.rows[sb[k]] if k in sb else None
        kind, row = _mk(ra, rb)
        out.append(row)
        _acc(res, kind, row)
    return res
