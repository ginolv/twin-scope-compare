"""中央连接带:hunk 色带 + 点击跳转(spec §5.3)。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from ..core.types import TextDiffResult
from .theme import ViewColors


class CenterGutter(QWidget):
    jump_to = Signal(int)
    WIDTH = 40

    def __init__(self, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors
        self._result: TextDiffResult | None = None
        self._first = 0
        self._vis = 1
        self._lh = 14
        self._bands: list[tuple[int, int, str]] = []  # (start_row, rows, kind)
        self.setFixedWidth(self.WIDTH)

    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        self.update()

    def set_line_height(self, lh: int) -> None:
        self._lh = max(1, lh)
        self.update()

    def set_viewport(self, first: int, vis: int) -> None:
        self._first = first
        self._vis = vis
        self.update()

    def set_result(self, result: TextDiffResult | None) -> None:
        self._result = result
        self._bands = []
        if result is not None:
            for i, h in enumerate(result.hunks):
                rr = result.row_for_hunk(i)
                if rr < 0:
                    continue
                rows = max(h.a_end - h.a_start, h.b_end - h.b_start)
                both = (h.a_end > h.a_start) and (h.b_end > h.b_start)
                kind = "both" if both else ("left" if h.a_end > h.a_start else "right")
                self._bands.append((rr, rows, kind))
        self.update()

    def _hit_band(self, y: int) -> int | None:
        row = self._first + y // self._lh
        for start, rows, _ in self._bands:
            if start <= row < start + rows:
                return start
        return None

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        hit = self._hit_band(ev.position().toPoint().y())
        if hit is not None:
            self.jump_to.emit(hit)

    def paintEvent(self, ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self._colors.gutter_bg))
        for start, rows, kind in self._bands:
            y0 = (start - self._first) * self._lh
            y1 = (start + rows - self._first) * self._lh
            if y1 < 0 or y0 > self.height():
                continue
            color = (self._colors.hunk_both if kind == "both"
                     else self._colors.hunk_left if kind == "left"
                     else self._colors.hunk_right)
            p.setPen(QColor(color))
            p.setBrush(QColor(color))
            p.drawRoundedRect(QRectF(6, y0 + 1, self.WIDTH - 12, max(3, y1 - y0 - 2)), 3, 3)
        p.end()
