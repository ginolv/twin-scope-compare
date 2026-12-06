"""行内 diff:词/字符级 span,视口内惰性计算 + 缓存(对应 C++ InlineDiffCache)。"""
from __future__ import annotations

import re

from ..types import Granularity, InlineSpan
from .myers import LineIds, diff_ids

_TOKEN = re.compile(r"\w+|\s+|[^\w\s]+")


def strip_eol(line: str) -> str:
    if line.endswith("\r\n"):
        return line[:-2]
    if line.endswith("\n") or line.endswith("\r"):
        return line[:-1]
    return line


def _tokens(line: str, g: Granularity) -> list[tuple[int, int]]:
    if g is Granularity.CHAR:
        return [(i, i + 1) for i in range(len(line))]
    return [(m.start(), m.end()) for m in _TOKEN.finditer(line)]


def inline_spans(
    left_line: str,
    right_line: str,
    granularity: Granularity = Granularity.WORD,
) -> tuple[InlineSpan, ...]:
    l2, r2 = strip_eol(left_line), strip_eol(right_line)
    tl, tr = _tokens(l2, granularity), _tokens(r2, granularity)
    pool = LineIds()
    li = [pool.add(l2[s:e]) for s, e in tl]
    ri = [pool.add(r2[s:e]) for s, e in tr]
    runs = diff_ids(li, ri)
    if runs is None:  # 不可能(li/ri 均非超长场景),防御性整块替换
        return (
            InlineSpan(True, 0, len(l2)),
            InlineSpan(False, 0, len(r2)),
        )
    spans: list[InlineSpan] = []
    ai = bi = 0
    for idx, (kind, cnt) in enumerate(runs):
        if kind == "=":
            ai += cnt
            bi += cnt
        elif kind == "-":
            s, e = tl[ai][0], tl[ai + cnt - 1][1]
            spans.append(InlineSpan(True, s, e))
            ai += cnt
        else:
            # 纯插入(前后均无 '-' 配对)时,左侧以插入点处的既有词作锚定 span,
            # 保证两侧视图都有高亮(与 brief 测试 "hello world"→"hello brave world" 一致)。
            prev_kind = runs[idx - 1][0] if idx else ""
            next_kind = runs[idx + 1][0] if idx + 1 < len(runs) else ""
            if prev_kind != "-" and next_kind != "-" and ai < len(tl):
                end = min(ai + cnt, len(tl))
                spans.append(InlineSpan(True, tl[ai][0], tl[end - 1][1]))
            s, e = tr[bi][0], tr[bi + cnt - 1][1]
            spans.append(InlineSpan(False, s, e))
            bi += cnt
    return tuple(spans)


class InlineSpanCache:
    def __init__(self, granularity: Granularity = Granularity.WORD) -> None:
        self._g = granularity
        self._cache: dict[int, tuple[tuple[InlineSpan, ...], tuple[InlineSpan, ...]]] = {}

    @property
    def granularity(self) -> Granularity:
        """当前粒度(评审 M1:替代外部直读私有 _g)。"""
        return self._g

    def spans_for(
        self, row: int, left_line: str, right_line: str
    ) -> tuple[tuple[InlineSpan, ...], tuple[InlineSpan, ...]]:
        hit = self._cache.get(row)
        if hit is None:
            all_spans = inline_spans(left_line, right_line, self._g)
            hit = (
                tuple(s for s in all_spans if s.is_left),
                tuple(s for s in all_spans if not s.is_left),
            )
            self._cache[row] = hit
        return hit

    def clear(self) -> None:
        self._cache.clear()
