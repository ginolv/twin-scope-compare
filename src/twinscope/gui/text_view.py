"""自绘只读文本比较视图:QAbstractScrollArea + QPainter 按视口绘制(spec §5.3)。"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QHBoxLayout, QWidget

from ..core.diff.inline import InlineSpanCache, strip_eol
from ..core.types import RowMapping, TextDiffResult
from .gutter import CenterGutter
from .highlight_palette import highlight_palette
from .theme import ViewColors, theme_name_of


class DiffTextView(QAbstractScrollArea):
    jump_requested = Signal(int)  # +1 下一个差异 / -1 上一个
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
        self.verticalScrollBar().setRange(0, max(0, (result.total_rows if result else 0) - 1))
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
        return self.verticalScrollBar().value()

    def visible_rows(self) -> int:
        return max(1, self.viewport().height() // self._lh)

    def scroll_to_row(self, row: int) -> None:
        sb = self.verticalScrollBar()
        sb.setValue(max(sb.minimum(), min(sb.maximum(), row)))

    def scroll_centered(self, row: int) -> None:
        self.scroll_to_row(max(0, row - self.visible_rows() // 3))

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
    def _row_at_y(self, y: int) -> int:
        sb = self.verticalScrollBar()
        total = self._result.total_rows if self._result else 1
        return max(0, min(sb.value() + y // self._lh, total - 1))

    def select_rows(self, a: int, b: int) -> None:
        self._sel = (a, b)
        self.viewport().update()
        if self._sibling is not None:
            self._sibling._sel = None
            self._sibling.viewport().update()

    def selection(self) -> tuple[int, int] | None:
        if self._sel is None:
            return None
        a, b = self._sel
        return (min(a, b), max(a, b))

    def copy_selection(self) -> str:
        if self._result is None or self._sel is None:
            return ""
        a, b = self.selection()
        r = self._result
        out: list[str] = []
        for row in range(a, b + 1):
            m = r.mapping[row]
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
            row = self._row_at_y(ev.position().toPoint().y())
            self.select_rows(row, row)

    def mouseMoveEvent(self, ev) -> None:
        if self._sel is not None and ev.buttons() & Qt.MouseButton.LeftButton:
            row = self._row_at_y(ev.position().toPoint().y())
            self._sel = (self._sel[0], row)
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
        first = self.first_row
        vis = self.visible_rows() + 1
        total = r.total_rows
        sel = self.selection()
        max_right = 0
        for row in range(first, min(first + vis, total)):
            y = (row - first) * lh
            m = r.mapping[row]
            ln = m.left if self._side == "left" else m.right
            row_bg: QColor | None = None
            if sel is not None and sel[0] <= row <= sel[1]:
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
        self.left._sibling = self.right
        self.right._sibling = self.left
        self.left.verticalScrollBar().valueChanged.connect(self._sync_from_left)
        self.right.verticalScrollBar().valueChanged.connect(self._sync_from_right)
        self.left.jump_requested.connect(self.jump_diff)
        self.right.jump_requested.connect(self.jump_diff)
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
        self.gutter.set_viewport(self.left.first_row, self.left.visible_rows())
        if not self._jumped:
            return
        first = self.left.first_row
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
