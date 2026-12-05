"""自绘只读文本比较视图:QAbstractScrollArea + QPainter 按视口绘制(spec §5.3)。"""
from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QHBoxLayout, QWidget

from ..core.diff.inline import InlineSpanCache, strip_eol
from ..core.types import RowMapping, TextDiffResult
from .folding import FoldSeg, fold_bar_label
from .gutter import CenterGutter
from .highlight_palette import highlight_palette
from .theme import ViewColors, theme_name_of


class DiffTextView(QAbstractScrollArea):
    jump_requested = Signal(int)  # +1 下一个差异 / -1 上一个
    fold_clicked = Signal(int)  # 折叠条点击(段起点锚);TextCompareView 统一翻转
    GUTTER_W = 72

    def __init__(self, side: str, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        assert side in ("left", "right")
        self._side = side
        self._colors = colors
        self._result: TextDiffResult | None = None
        self._font = QFont("Consolas", 10)
        self._metrics = QFontMetricsF(self._font)
        self._lh = max(1, int(self._metrics.height()))
        self._sel: tuple[int, int] | None = None
        self._sibling: DiffTextView | None = None
        self._inline = InlineSpanCache()
        self._hunk_rows: list[int] = []
        # 折叠投影(Task 5):fn() -> list[int | FoldSeg] | None;None=全量旧行为
        self._visible_provider = None
        # 语法高亮(Task 2):语言 + 懒 span 缓存 + set_language 时一次缓存的配色
        self._theme_name = theme_name_of(colors)
        self._lang: str | None = None
        self._hl_cache: dict[int, list[tuple[int, int, str]]] = {}
        self._hl_colors: dict[str, str] | None = None
        self.verticalScrollBar().setSingleStep(1)
        self.verticalScrollBar().setPageStep(10)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ---- 数据与外观 ----
    @property
    def result(self) -> TextDiffResult | None:
        return self._result

    def set_result(self, result: TextDiffResult | None) -> None:
        self._result = result
        self._inline.clear()
        self._hl_cache.clear()  # 行内容已换,旧结果的高亮 span 全部失效
        self._sel = None
        self._hunk_rows = []
        if result is not None:
            for i in range(len(result.hunks)):
                rr = result.row_for_hunk(i)
                if rr >= 0:
                    self._hunk_rows.append(rr)
        self._relayout_scroll()  # 投影时高度=可见项数;未接投影=total-1(恒等旧行为)
        self.verticalScrollBar().setValue(0)  # 新比较回到顶部
        self.horizontalScrollBar().setRange(0, 0)
        self.viewport().update()

    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        self._theme_name = theme_name_of(colors)
        if self._lang is not None:  # 已启用高亮 → 配色随主题刷新(set_language 时缓存一次)
            self._hl_colors = highlight_palette(self._theme_name)
        self.viewport().update()

    # ---- 语法高亮(Task 2:懒 span,只对请求行做词法并缓存) ----
    def set_language(self, lang: str | None) -> None:
        self._lang = lang
        self._hl_colors = highlight_palette(self._theme_name) if lang else None
        self._hl_cache.clear()
        self.viewport().update()

    def highlight_spans_for_row(self, row: int) -> list[tuple[int, int, str]]:
        """返回该屏行的高亮 span [(start,end,类别)],懒计算并缓存;未启用语言返回 []。"""
        if self._lang is None or self._result is None:
            return []
        if not (0 <= row < self._result.total_rows):
            return []
        hit = self._hl_cache.get(row)
        if hit is not None:
            return hit
        from .editor_highlighter import lex_spans

        r = self._result
        m = r.mapping[row]
        ln = m.left if self._side == "left" else m.right
        spans: list[tuple[int, int, str]] = []
        if ln is not None:
            source = r.left_lines if self._side == "left" else r.right_lines
            text = strip_eol(source[ln])
            try:
                from pygments.lexers import get_lexer_by_name

                spans = lex_spans(text, get_lexer_by_name(self._lang))
            except Exception:  # noqa: BLE001 — 词法失败该行不染色
                spans = []
        self._hl_cache[row] = spans
        return spans

    def set_font(self, family: str, point_size: int) -> None:
        self._font = QFont(family, point_size)
        self._metrics = QFontMetricsF(self._font)
        self._lh = max(1, int(self._metrics.height()))
        self.viewport().update()

    @property
    def line_height(self) -> int:
        return self._lh

    @property
    def first_row(self) -> int:
        """视口顶可见项索引(未接投影时即逻辑屏行;Task 5 可见项域)。"""
        return self.verticalScrollBar().value()

    @property
    def first_logical_row(self) -> int:
        """视口顶可见项对应的逻辑屏行(折叠条项 → 段起点锚行)。"""
        return self.visible_index_to_row(self.first_row)

    def visible_rows(self) -> int:
        return max(1, self.viewport().height() // self._lh)

    # ---- 可见项投影(Task 5 折叠):provider 缺省 None = 全量旧行为 ----
    def set_visible_provider(self, fn) -> None:
        """设置可见项来源 fn() -> list[int | FoldSeg] | None;None 恢复旧全量行为。

        折叠条(FoldSeg)行的点击经 fold_clicked 上抛,由 TextCompareView 统一
        翻转控制器后调 refresh_projection 刷新两栏。
        """
        self._visible_provider = fn
        self._sel = None  # 可见域选区随投影失效
        self._relayout_scroll()
        self.viewport().update()

    def refresh_projection(self) -> None:
        """投影内容变化(折叠/展开/重算)后:重排滚动范围并重绘(保持滚动位)。"""
        self._sel = None  # 选区存于可见项域,投影收缩/前移后旧索引指向别的行 → 失效
        self._relayout_scroll()
        self.viewport().update()

    def _relayout_scroll(self) -> None:
        self.verticalScrollBar().setRange(0, max(0, self.visible_count() - 1))

    # ---- 可见项来源:恒等快速路径(spec §5.3:逐帧路径零列表分配) ----
    def _projection(self) -> list[int | FoldSeg] | None:
        """投影可见项;未接投影(或投影未就绪)→ None(恒等旧行为)。"""
        if self._visible_provider is not None:
            items = self._visible_provider()
            if items is not None:
                return items
        return None

    def _total(self) -> int:
        """恒等路径的可见项总数(= 逻辑屏行总数)。"""
        return self._result.total_rows if self._result else 0

    def _visible_seq(self) -> Sequence[int | FoldSeg]:
        """绘制/复制/命中的可见项序列;恒等路径返回 range(零分配,不物化列表)。"""
        items = self._projection()
        return items if items is not None else range(self._total())

    def visible_items(self) -> list[int | FoldSeg]:
        """可见项列表快照(仅显式调用方;逐帧路径请走 _visible_seq/换算助手)。"""
        items = self._projection()
        return items if items is not None else list(range(self._total()))

    def visible_count(self) -> int:
        items = self._projection()
        return len(items) if items is not None else self._total()

    def row_to_visible_index(self, row: int) -> int:
        """逻辑屏行 → 可见项索引(二分);行落在折叠段内 → 该折叠条项索引。"""
        items = self._projection()
        if items is None:  # 恒等:逻辑行即可见索引(夹取,与全量二分同语义)
            total = self._total()
            return max(0, min(row, total - 1)) if total else 0
        lo, hi = 0, len(items)
        while lo < hi:
            mid = (lo + hi) // 2
            it = items[mid]
            s0 = it[0] if isinstance(it, tuple) else it
            if s0 <= row:
                lo = mid + 1
            else:
                hi = mid
        return max(0, lo - 1)

    def visible_index_to_row(self, vi: int) -> int:
        """可见项索引 → 逻辑屏行(折叠条项 → 段起点锚行)。"""
        items = self._projection()
        if items is None:  # 恒等:可见索引即逻辑行
            total = self._total()
            return max(0, min(vi, total - 1)) if total else 0
        if not items:
            return 0
        vi = max(0, min(vi, len(items) - 1))
        item = items[vi]
        return item[0] if isinstance(item, tuple) else item

    def scroll_to_row(self, row: int) -> None:
        """滚动到逻辑屏行(签名不变;内部换算为可见项索引)。"""
        sb = self.verticalScrollBar()
        sb.setValue(max(sb.minimum(), min(sb.maximum(), self.row_to_visible_index(row))))

    def scroll_centered(self, row: int) -> None:
        vi = self.row_to_visible_index(row)
        sb = self.verticalScrollBar()
        sb.setValue(max(sb.minimum(), min(sb.maximum(), vi - self.visible_rows() // 3)))

    # ---- 差异导航 ----
    def next_diff_row(self, from_row: int) -> int | None:
        for rr in self._hunk_rows:
            if rr > from_row:
                return rr
        return None

    def prev_diff_row(self, from_row: int) -> int | None:
        prev: int | None = None
        for rr in self._hunk_rows:
            if rr >= from_row:
                break
            prev = rr
        return prev

    # ---- 选择与复制(只读) ----
    def _vis_index_at_y(self, y: int) -> int:
        """y 像素 → 可见项索引(视口顶可见项索引 + 行偏移,夹取到可见范围)。"""
        sb = self.verticalScrollBar()
        n = self.visible_count()
        if n == 0:
            return 0
        return max(0, min(sb.value() + y // self._lh, n - 1))

    def _row_at_y(self, y: int) -> int:
        """y 像素 → 逻辑屏行(折叠条行 → 段起点锚行)。"""
        return self.visible_index_to_row(self._vis_index_at_y(y))

    def select_rows(self, a: int, b: int) -> None:
        """选择逻辑屏行 [a, b](内部按可见项索引存储,签名不变)。"""
        self._sel = (self.row_to_visible_index(a), self.row_to_visible_index(b))
        self.viewport().update()
        if self._sibling is not None:
            self._sibling._sel = None
            self._sibling.viewport().update()

    def selection(self) -> tuple[int, int] | None:
        """归一化选区(可见项索引域;未接投影时即逻辑行域)。"""
        if self._sel is None:
            return None
        a, b = self._sel
        return (min(a, b), max(a, b))

    def copy_selection(self) -> str:
        if self._result is None or self._sel is None:
            return ""
        a, b = self.selection()
        r = self._result
        items = self._visible_seq()
        out: list[str] = []
        for vi in range(max(0, a), min(b, len(items) - 1) + 1):
            item = items[vi]
            if isinstance(item, tuple):
                continue  # 折叠条行不产生文本
            m = r.mapping[item]
            ln = m.left if self._side == "left" else m.right
            if ln is None:
                out.append("")
                continue
            source = r.left_lines if self._side == "left" else r.right_lines
            out.append(strip_eol(source[ln]))
        text = "\n".join(out)
        QApplication.clipboard().setText(text)
        return text

    # ---- 键盘 ----
    def keyPressEvent(self, ev) -> None:
        sb = self.verticalScrollBar()
        mod = ev.modifiers()
        k = ev.key()
        if k == Qt.Key.Key_F7:
            self.jump_requested.emit(-1 if mod & Qt.KeyboardModifier.ShiftModifier else 1)
            return
        if k == Qt.Key.Key_Down and mod & Qt.KeyboardModifier.AltModifier:
            self.jump_requested.emit(1)
            return
        if k == Qt.Key.Key_Up and mod & Qt.KeyboardModifier.AltModifier:
            self.jump_requested.emit(-1)
            return
        if k == Qt.Key.Key_Down:
            sb.setValue(sb.value() + 1)
            return
        if k == Qt.Key.Key_Up:
            sb.setValue(sb.value() - 1)
            return
        if k == Qt.Key.Key_PageDown:
            sb.setValue(sb.value() + self.visible_rows())
            return
        if k == Qt.Key.Key_PageUp:
            sb.setValue(sb.value() - self.visible_rows())
            return
        if k == Qt.Key.Key_Home:
            sb.setValue(sb.minimum())
            return
        if k == Qt.Key.Key_End:
            sb.setValue(sb.maximum())
            return
        if k == Qt.Key.Key_C and mod & Qt.KeyboardModifier.ControlModifier:
            self.copy_selection()
            return
        super().keyPressEvent(ev)

    # ---- 鼠标 ----
    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton:
            items = self._visible_seq()
            if not items:
                return
            item = items[self._vis_index_at_y(ev.position().toPoint().y())]
            if isinstance(item, tuple):
                self.fold_clicked.emit(item[0])  # 折叠条整行可点 → 上抛段起点锚
                return
            self.select_rows(item, item)

    def mouseMoveEvent(self, ev) -> None:
        if self._sel is not None and ev.buttons() & Qt.MouseButton.LeftButton:
            vi = self._vis_index_at_y(ev.position().toPoint().y())
            self._sel = (self._sel[0], vi)
            self.viewport().update()

    # ---- 绘制(只画视口,spec §5.3 大文件不卡的关键) ----
    def _hunk_kind(self, m: RowMapping) -> str:
        h = self._result.hunks[m.hunk]
        both = (h.a_end - h.a_start) > 0 and (h.b_end - h.b_start) > 0
        if both:
            return "both"
        return "left" if h.a_end > h.a_start else "right"

    def paintEvent(self, ev) -> None:
        r = self._result
        p = QPainter(self.viewport())
        p.fillRect(self.viewport().rect(), QColor(self._colors.bg))
        if r is None:
            return
        p.setFont(self._font)
        c = self._colors
        fm = self._metrics
        lh = self._lh
        items = self._visible_seq()  # 恒等路径 = range,零分配(spec §5.3)
        first = self.first_row
        vis = self.visible_rows() + 1
        n = len(items)
        sel = self.selection()
        max_right = 0
        width = self.viewport().width()
        for vi in range(first, min(first + vis, n)):
            y = (vi - first) * lh
            item = items[vi]
            if isinstance(item, tuple):
                # 折叠条:整行 gutter_bg + 居中文案(整行可点,点击经 fold_clicked)
                bar_bg = QColor(c.sel) if sel is not None and sel[0] <= vi <= sel[1] \
                    else QColor(c.gutter_bg)
                p.fillRect(0, y, width, lh, bar_bg)
                p.setPen(QColor(c.lineno))
                p.drawText(QRect(0, y, width, lh),
                           int(Qt.AlignmentFlag.AlignCenter), fold_bar_label(item))
                continue
            row = item
            m = r.mapping[row]
            ln = m.left if self._side == "left" else m.right
            row_bg: QColor | None = None
            if sel is not None and sel[0] <= vi <= sel[1]:
                row_bg = QColor(c.sel)
            elif m.hunk >= 0:
                kind = self._hunk_kind(m)
                row_bg = QColor(c.hunk_both if kind == "both"
                                else c.hunk_left if kind == "left" else c.hunk_right)
            if row_bg is not None:
                p.fillRect(0, y, self.viewport().width(), lh, row_bg)
            p.fillRect(0, y, self.GUTTER_W, lh, QColor(c.gutter_bg))
            if ln is not None:
                p.setPen(QColor(c.lineno))
                p.drawText(4, y, self.GUTTER_W - 8, lh,
                           int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                           str(ln + 1))
            p.setPen(QColor(c.gutter_bg))
            p.drawLine(self.GUTTER_W, y, self.GUTTER_W, y + lh)
            if ln is not None:
                source = r.left_lines if self._side == "left" else r.right_lines
                text = strip_eol(source[ln])
                x = self.GUTTER_W + 6 - self.horizontalScrollBar().value()
                if m.hunk >= 0:
                    ml = r.left_lines[m.left] if m.left is not None else ""
                    mr = r.right_lines[m.right] if m.right is not None else ""
                    spans = self._inline.spans_for(row, ml, mr)
                    side_spans = spans[0] if self._side == "left" else spans[1]
                    if side_spans and self._hunk_kind(m) == "both":
                        inline_c = QColor(c.inline_left if self._side == "left" else c.inline_right)
                        for s in side_spans:
                            sx = int(x + fm.horizontalAdvance(text[:s.start]))
                            w = int(fm.horizontalAdvance(text[s.start:s.end]))
                            p.fillRect(QRect(sx, y, w, lh), inline_c)
                p.setPen(QColor(c.fg))
                p.drawText(QPoint(int(x), y + int(fm.ascent())), text)
                if self._hl_colors is not None:
                    # 前景分段染色:基线整行先画,彩色分段叠画其上(span 懒取自缓存)
                    fg_pen = QColor(c.fg)
                    for s0, s1, key in self.highlight_spans_for_row(row):
                        if s0 >= len(text):
                            break
                        seg = text[s0:s1]
                        if not seg:
                            continue
                        p.setPen(QColor(self._hl_colors[key]))
                        p.drawText(QPoint(int(x + fm.horizontalAdvance(text[:s0])),
                                          y + int(fm.ascent())), seg)
                    p.setPen(fg_pen)
                max_right = max(max_right, int(x + fm.horizontalAdvance(text)))
        hsb = self.horizontalScrollBar()
        need = max(0, max_right + 24 - self.viewport().width())
        if need > hsb.maximum():
            hsb.setRange(0, need)
        p.end()


class TextCompareView(QWidget):
    status_message = Signal(str)

    def __init__(self, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors
        self.left = DiffTextView("left", colors, self)
        self.right = DiffTextView("right", colors, self)
        self.gutter = CenterGutter(colors, self)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.left, 1)
        lay.addWidget(self.gutter)
        lay.addWidget(self.right, 1)
        self._syncing = False
        self._hunk_pos = -1
        self._jumped = False
        self._fold = None  # FoldController;attach_fold 由会话注入(Task 5)
        self.left._sibling = self.right
        self.right._sibling = self.left
        self.left.verticalScrollBar().valueChanged.connect(self._sync_from_left)
        self.right.verticalScrollBar().valueChanged.connect(self._sync_from_right)
        self.left.jump_requested.connect(self.jump_diff)
        self.right.jump_requested.connect(self.jump_diff)
        self.left.fold_clicked.connect(self._on_fold_clicked)
        self.right.fold_clicked.connect(self._on_fold_clicked)
        self.gutter.jump_to.connect(self._on_gutter_jump)

    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        self.left.set_colors(colors)
        self.right.set_colors(colors)
        self.gutter.set_colors(colors)

    def set_font(self, family: str, size: int) -> None:
        self.left.set_font(family, size)
        self.right.set_font(family, size)
        self.gutter.set_line_height(self.left.line_height)

    def set_result(self, result: TextDiffResult | None) -> None:
        self._hunk_pos = -1
        self._jumped = False
        self.left.set_result(result)
        self.right.set_result(result)
        self.gutter.set_result(result)
        self.gutter.set_line_height(self.left.line_height)
        self._update_gutter_viewport()

    def set_language(self, lang: str | None) -> None:
        """语法高亮语言(Task 2):转发左右两栏并清各自懒 span 缓存。"""
        self.left.set_language(lang)
        self.right.set_language(lang)

    # ---- 折叠(Task 5):会话注入控制器,两栏可见项投影统一来自它 ----
    def attach_fold(self, controller) -> None:
        """注入 FoldController 并接线两栏投影 provider(会话 _build_view 时调用)。"""
        self._fold = controller
        self.left.set_visible_provider(self._visible_items)
        self.right.set_visible_provider(self._visible_items)

    def _visible_items(self) -> list[int | tuple[int, int]] | None:
        """两栏共用 provider:投影未就绪(无结果/总数不符)→ None=旧全量行为。

        set_result 与 apply_fold 在同一调用栈内先后发生(中间无绘制事件),
        总数不符仅出现在「结果已换、折叠未重放」窗口,回退全量渲染安全。
        """
        if self._fold is None or self.left.result is None:
            return None
        if self._fold.total != self.left.result.total_rows:
            return None
        return self._fold.visible_items()

    def apply_folding(self, segments: list[tuple[int, int]], total: int) -> None:
        """会话按阈值构建段后落地投影:set_total + on_result_replaced(锚保持)+ 刷新。"""
        if self._fold is None:
            return
        self._fold.set_total(total)
        self._fold.on_result_replaced(segments)
        self.refresh_folding()

    def refresh_folding(self) -> None:
        """控制器状态变化后刷新两栏投影与 gutter(滚动位尽量保持)。"""
        self.left.refresh_projection()
        self.right.refresh_projection()
        self._update_gutter_viewport()

    def toggle_fold(self, seg_start: int) -> None:
        if self._fold is not None:
            self._fold.toggle(seg_start)
            self.refresh_folding()

    def collapse_all(self) -> None:
        if self._fold is not None:
            self._fold.collapse_all()
            self.refresh_folding()

    def expand_all(self) -> None:
        if self._fold is not None:
            self._fold.expand_all()
            self.refresh_folding()

    def _on_fold_clicked(self, seg_start: int) -> None:
        self.toggle_fold(seg_start)

    def _ensure_row_visible(self, row: int) -> None:
        """导航落点若在折叠段内 → 先展开该段(Task 5 自动展开),再滚动。"""
        if self._fold is not None and self._fold.ensure_row_visible(row):
            self.refresh_folding()

    def _sync_from_left(self, v: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self.right.verticalScrollBar().setValue(v)
            self._update_gutter_viewport()
        finally:
            self._syncing = False

    def _sync_from_right(self, v: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self.left.verticalScrollBar().setValue(v)
            self._update_gutter_viewport()
        finally:
            self._syncing = False

    def _update_gutter_viewport(self) -> None:
        # gutter 仍按逻辑屏行定位色带:视口顶换算为逻辑行(折叠条 → 段起点锚)
        self.gutter.set_viewport(self.left.first_logical_row, self.left.visible_rows())
        if not self._jumped:
            return
        first = self.left.first_logical_row
        pos = -1
        for i, rr in enumerate(self.left._hunk_rows):
            if rr <= first:
                pos = i
            else:
                break
        self._hunk_pos = pos

    def _scroll_both(self, row: int) -> None:
        self.left.scroll_centered(row)
        self.right.scroll_centered(row)

    def _on_gutter_jump(self, row: int) -> None:
        rows = self.left._hunk_rows
        if row in rows:
            self._hunk_pos = rows.index(row)
            self._jumped = True
        self._scroll_both(row)

    def jump_diff(self, direction: int) -> int | None:
        res = self.left.result
        if res is None:
            return None
        rows = self.left._hunk_rows
        n = len(rows)
        if n == 0:
            self.status_message.emit("没有更多差异块")
            return None
        pos = self._hunk_pos + direction
        if pos < 0 or pos >= n:
            self.status_message.emit("没有更多差异块")
            return None
        self._hunk_pos = pos
        self._jumped = True
        target = rows[pos]
        self._ensure_row_visible(target)  # Task 5:落点在折叠段内 → 先展开再滚
        # 精确落点:diff 导航要求 first_row == 目标行(brief 测试锚定该语义);
        # _scroll_both 的 1/3 偏移居中会把小行号滚动到 0,与测试矛盾,故此处不用。
        self.left.scroll_to_row(target)
        self.right.scroll_to_row(target)
        self._update_gutter_viewport()
        self.status_message.emit(f"差异 {pos + 1}/{n}")
        return target

    def copy_selection(self) -> str:
        if self.left.selection() is not None:
            return self.left.copy_selection()
        return self.right.copy_selection()
