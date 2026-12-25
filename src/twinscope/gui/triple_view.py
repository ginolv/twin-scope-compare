"""三栏只读对比视图:复用三个 DiffTextView 自绘渲染 + 垂直同步滚动(phase1c §3)。

复用决策:DiffTextView 已具备视口虚拟化绘制、行号 gutter、行级+行内染色与差异
导航,三方对齐结果可逐栏投影为 TextDiffResult(mapping=RowMapping(base 行,
本栏行, 本栏 hunk)),故三栏 = 三个现有单栏视图 + 滚动同步,而非新写渲染器。
左栏(基准)投影 hunks=[] → 恒无染色;中/右栏按既有 ViewColors 语义染色
(改=both / 增=right / 删填充=left)。导航顺序按对齐行交错(同 row b 先),
状态文案「差异 i/n(中栏|右栏)」。中央连接带(CenterGutter)为双栏语义,三方不适用。
"""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ..core.types import RowMapping, TextDiffResult, TripleDiffResult
from .text_view import DiffTextView
from .theme import ViewColors


def _pane_result(result: TripleDiffResult, pane: int) -> TextDiffResult:
    """三方对齐结果 → 单栏投影:0=基准(左),1=中栏 b,2=右栏 c。"""
    if pane == 0:
        mapping = [RowMapping(r.base, r.base, -1) for r in result.rows]
        return TextDiffResult(
            left_lines=result.base_lines, right_lines=result.base_lines,
            hunks=[], mapping=mapping,
            identical=result.identical,
            same_lines=result.total_rows, diff_lines=0,
        )
    if pane == 1:
        mapping = [RowMapping(r.base, r.b, r.hunk_b) for r in result.rows]
        return TextDiffResult(
            left_lines=result.base_lines, right_lines=result.b_lines,
            hunks=result.hunks_b, mapping=mapping,
            same_lines=result.total_rows - result.b_diff_lines,
            diff_lines=result.b_diff_lines,
        )
    mapping = [RowMapping(r.base, r.c, r.hunk_c) for r in result.rows]
    return TextDiffResult(
        left_lines=result.base_lines, right_lines=result.c_lines,
        hunks=result.hunks_c, mapping=mapping,
        same_lines=result.total_rows - result.c_diff_lines,
        diff_lines=result.c_diff_lines,
    )


class TripleTextView(QWidget):
    status_message = Signal(str)

    def __init__(self, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors
        self.view_a = DiffTextView("left", colors, self)   # 左栏 = 基准(无染色)
        self.view_b = DiffTextView("right", colors, self)  # 中栏 b
        self.view_c = DiffTextView("right", colors, self)  # 右栏 c
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.view_a, 1)
        lay.addWidget(self.view_b, 1)
        lay.addWidget(self.view_c, 1)
        self._nav: list[tuple[int, str, int]] = []  # (row, pane, hunk)
        self._nav_pos = -1
        self._jumped = False
        self._syncing = False
        for v in self.panes:
            v.verticalScrollBar().valueChanged.connect(
                lambda _val, src=v: self._sync_from(src)
            )
            v.jump_requested.connect(self.jump_diff)

    @property
    def panes(self) -> tuple[DiffTextView, DiffTextView, DiffTextView]:
        return (self.view_a, self.view_b, self.view_c)

    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        for v in self.panes:
            v.set_colors(colors)

    def set_font(self, family: str, size: int) -> None:
        for v in self.panes:
            v.set_font(family, size)

    def set_display(self, show_ws: bool, wrap: bool, tab_w: int) -> None:
        """显示控制(Task 6):转发三栏(变高行虚拟化在 DiffTextView 内)。"""
        for v in self.panes:
            v.set_display(show_ws, wrap, tab_w)

    def set_inline_options(self, granularity: str, show: bool) -> None:
        """行内差异选项(四期 T7):转发三栏(DiffTextView.set_inline_options)。"""
        for v in self.panes:
            v.set_inline_options(granularity, show)

    def set_show_lineno(self, on: bool) -> None:
        """行号开关(五期菜单细化):转发三栏(折行宽随 gutter 消失重算)。"""
        for v in self.panes:
            v.set_show_lineno(on)

    # ---- 数据 ----
    def set_result(self, result: TripleDiffResult | None) -> None:
        self._nav_pos = -1
        self._jumped = False
        if result is None:
            self._nav = []
            for v in self.panes:
                v.set_result(None)
            return
        for v, pane in zip(self.panes, (0, 1, 2)):
            v.set_result(_pane_result(result, pane))
        self._nav = [(t.row, t.pane, t.hunk) for t in result.nav]

    # ---- 垂直同步(任一栏滚动 → 另两栏跟随) ----
    def _sync_from(self, src: DiffTextView) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            value = src.verticalScrollBar().value()
            for other in self.panes:
                if other is not src:
                    other.verticalScrollBar().setValue(value)
            self._resync_nav_pos()
        finally:
            self._syncing = False

    def _resync_nav_pos(self) -> None:
        """手动滚动后游标随视口重定位(与双栏视图一致):最后一个 row ≤ 首屏行。"""
        if not self._jumped:
            return
        first = self.view_a.first_row
        pos = -1
        for i, (row, _pane, _hunk) in enumerate(self._nav):
            if row <= first:
                pos = i
            else:
                break
        self._nav_pos = pos

    # ---- 差异导航:按对齐行交错,同 row b 先 ----
    def jump_diff(self, direction: int) -> int | None:
        n = len(self._nav)
        if n == 0:
            self.status_message.emit("没有更多差异块")
            return None
        pos = self._nav_pos + direction
        if pos < 0 or pos >= n:
            self.status_message.emit("没有更多差异块")
            return None
        row, pane, _hunk = self._nav[pos]
        # 先滚动(期间 _sync_from 的游标重定位会被下方赋值覆盖),游标以 pos 为准
        for v in self.panes:
            v.scroll_to_row(row)
        self._nav_pos = pos
        self._jumped = True
        label = "中栏" if pane == "b" else "右栏"
        self.status_message.emit(f"差异 {pos + 1}/{n}({label})")
        return row

    def copy_selection(self) -> str:
        for v in self.panes:
            if v.selection() is not None:
                return v.copy_selection()
        return ""
