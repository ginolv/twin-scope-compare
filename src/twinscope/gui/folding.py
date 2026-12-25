"""折叠相同段:段构建 + 可见项投影(全量映射不变,折叠只改投影;spec §4)。

纯逻辑零 Qt:段 = 连续全同屏行(左/右均有映射且 hunk == -1)的闭开区间
[start, end),长度 ≥ threshold。FoldController 维护段与收拢态(按段起点锚),
``visible_items()`` 输出屏行号或折叠段(= 可见项投影);重算
``on_result_replaced`` 按段起点锚保持用户显式展开的段,其余(含新出现的段)
回到默认收拢(「≥N 行收拢」),导航 ``ensure_row_visible`` 自动展开。
"""
from __future__ import annotations

from ..core.types import RowMapping

FoldSeg = tuple[int, int]  # [start, end) 屏行闭开区间


def build_fold_segments(mapping: list[RowMapping], threshold: int) -> list[FoldSeg]:
    """连续全同屏行(left/right 均非 None 且 hunk == -1)长度 ≥ threshold 的段。"""
    segs: list[FoldSeg] = []
    start: int | None = None
    for i, m in enumerate(mapping):
        same = m.left is not None and m.right is not None and m.hunk == -1
        if same and start is None:
            start = i
        elif not same and start is not None:
            if i - start >= threshold:
                segs.append((start, i))
            start = None
    if start is not None and len(mapping) - start >= threshold:
        segs.append((start, len(mapping)))
    return segs


def fold_bar_label(seg: FoldSeg) -> str:
    """折叠条文案(paintEvent 渲染与测试断言同源)。"""
    return f"⋯ {seg[1] - seg[0]} 行相同 ⋯"


class FoldController:
    """投影状态:段集合 + 收拢态(按段起点锚;重算后保持用户展开态)。

    收拢态语义:段默认收拢(≥阈值行收拢);用户显式展开过的段起点锚在
    ``on_result_replaced`` 后保持展开,未显式展开的锚(含新段)回默认收拢。
    """

    def __init__(self, segments: list[FoldSeg]) -> None:
        self._segments: list[FoldSeg] = list(segments)
        self._collapsed: set[int] = {s[0] for s in self._segments}
        self._total = max((s[1] for s in self._segments), default=0)

    # ---- 状态 ----
    @property
    def segments(self) -> list[FoldSeg]:
        return list(self._segments)

    @property
    def total(self) -> int:
        return self._total

    def set_total(self, total: int) -> None:
        self._total = total

    def on_result_replaced(self, segments: list[FoldSeg]) -> None:
        """重算落地:替换段;按段起点锚保持展开态,其余回默认收拢。"""
        expanded = {s[0] for s in self._segments} - self._collapsed
        self._segments = list(segments)
        self._collapsed = {s[0] for s in segments} - expanded

    def is_collapsed(self, seg_start: int) -> bool:
        return seg_start in self._collapsed

    def toggle(self, seg_start: int) -> None:
        if seg_start in self._collapsed:
            self._collapsed.discard(seg_start)
        else:
            self._collapsed.add(seg_start)

    def collapse_all(self) -> None:
        self._collapsed = {s[0] for s in self._segments}

    def expand_all(self) -> None:
        self._collapsed.clear()

    def visible_items(self) -> list[int | FoldSeg]:
        """可见项投影:屏行号或折叠段;全量映射不变,只改投影。"""
        items: list[int | FoldSeg] = []
        pos = 0
        for s0, s1 in self._segments:
            items.extend(range(pos, s0))
            if s0 in self._collapsed:
                items.append((s0, s1))
            else:
                items.extend(range(s0, s1))
            pos = s1
        items.extend(range(pos, self._total))
        return items

    def ensure_row_visible(self, row: int) -> bool:
        """导航落点所在段若收拢 → 展开;返回是否发生展开(供视图刷新)。"""
        changed = False
        for s0, s1 in self._segments:
            if s0 <= row < s1 and s0 in self._collapsed:
                self._collapsed.discard(s0)
                changed = True
        return changed
