"""差异概览条:右缘单条定位组件(FR-03-11 后半;富视图两侧各嵌一条)。

OverviewBar(QWidget) 固定宽 14,宿主(TextCompareView)按**投影行域**喂数据:
``set_domain(total, hunks)`` 只传 hunk 表 ``(首可见项, 末可见项+1, 侧色键
left/right/both)`` —— 绘制 O(hunk 数),与总行数无关(10 万行域同样只传 hunks);
``set_viewport(first, last)`` 为当前可见项窗口(闭区间,投影行域)。paintEvent 按
行域比例画色块(hunk_left/right/both 角色色)+ 当前视口 sel 色半透明框;按下/拖动
发 ``jump_requested(行号)``(钳 [0, total-1]),视口中心对齐由宿主执行。空文件
(total=0)整体 no-op:不画块、不出框、鼠标不发信号。

色块与视口框几何由 ``_scale`` 单一定义点给出(行域 n → 像素 floor 比例),绘制与
测试断言共用同一套数学(hex 列位/折叠条文案同型手法);块/框高度 ≥1px(窄条差异
与窄视口窗口仍可见)。
"""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from .theme import ViewColors

_VIEWPORT_ALPHA = 90  # 视口框半透明填充(0-255)


class OverviewBar(QWidget):
    """差异概览条:hunk 色块 + 视口框 + 点击/拖动跳转(投影行域)。"""

    jump_requested = Signal(int)
    WIDTH = 14

    def __init__(self, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors
        self._total = 0  # 投影行域总行数(空文件 = 0 → 整体 no-op)
        self._hunks: list[tuple[int, int, str]] = []  # (首可见项, 末+1, 侧色键)
        self._first = 0  # 视口窗口(闭区间;_last < _first = 未设置)
        self._last = -1
        self.setFixedWidth(self.WIDTH)

    # ---- 数据与外观 ----
    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        self.update()

    def set_domain(self, total_rows: int, hunks: list[tuple[int, int, str]]) -> None:
        """设投影行域:总行数 + hunk 块表(投影行号,末边界开区间)。

        块表越界部分裁剪;陈旧视口窗口钳进新域(域收缩后框不出界)。
        """
        self._total = max(0, int(total_rows))
        bands: list[tuple[int, int, str]] = []
        for s, e, kind in hunks:
            s, e = max(0, min(int(s), self._total)), min(max(0, int(e)), self._total)
            if e > s:
                bands.append((s, e, kind))
        self._hunks = bands
        self._first = max(0, min(self._first, self._total - 1))
        self._last = min(self._last, self._total - 1)
        self.update()

    def set_viewport(self, first: int, last: int) -> None:
        """设当前视口窗口(闭区间,投影行域);空文件 no-op。"""
        if self._total <= 0:
            self._first, self._last = 0, -1
            self.update()
            return
        self._first = max(0, min(int(first), self._total - 1))
        self._last = max(self._first, min(int(last), self._total - 1))
        self.update()

    # ---- 几何(绘制与测试断言共用;单一定义点) ----
    def _scale(self, n: int) -> int:
        """投影行域边界 n → 纵向像素(floor 比例;调用方保证 _total > 0)。"""
        return n * max(1, self.height()) // self._total

    def _band_rect(self, first: int, last: int) -> QRect:
        """行域闭开 [first, last) → 色块矩形(高度 ≥1px:窄块仍可见)。"""
        y0 = self._scale(first)
        return QRect(0, y0, self.width(), max(1, self._scale(last) - y0))

    def _block_rect(self, s: int, e: int) -> QRect:
        """hunk 色块几何(行域 [s, e) 比例);空文件返回无效矩形。"""
        if self._total <= 0:
            return QRect()
        return self._band_rect(s, e)

    def _viewport_rect(self) -> QRect:
        """视口框几何(闭区间 [first, last] → [first, last+1));无框返回无效 QRect。"""
        if self._total <= 0 or self._last < self._first:
            return QRect()
        return self._band_rect(self._first, self._last + 1)

    def _kind_color(self, kind: str) -> str:
        """侧色键 → 角色色(与 DiffTextView/CenterGutter 同一映射语义)。"""
        c = self._colors
        return (c.hunk_both if kind == "both"
                else c.hunk_left if kind == "left" else c.hunk_right)

    # ---- 鼠标:按下/拖动 → jump_requested(clamp 到 [0, total-1]) ----
    def _row_at(self, y: int) -> int:
        """y 像素 → 投影行号(y 钳进组件高,行钳 [0, total-1])。"""
        h = max(1, self.height())
        yy = max(0, min(y, h - 1))
        return min(yy * self._total // h, self._total - 1)

    def _emit_jump(self, y: int) -> None:
        if self._total > 0:
            self.jump_requested.emit(self._row_at(y))

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.MouseButton.LeftButton:
            self._emit_jump(ev.position().toPoint().y())

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        if ev.buttons() & Qt.MouseButton.LeftButton:  # 拖动 = 按住左键移动
            self._emit_jump(ev.position().toPoint().y())

    # ---- 绘制(O(hunk 数):只遍历块表,与总行数无关) ----
    def paintEvent(self, ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self._colors.gutter_bg))
        if self._total > 0:
            for s, e, kind in self._hunks:
                p.fillRect(self._block_rect(s, e), QColor(self._kind_color(kind)))
            box = self._viewport_rect()
            if box.isValid():
                fill = QColor(self._colors.sel)
                fill.setAlpha(_VIEWPORT_ALPHA)
                p.fillRect(box, fill)
                p.setPen(QColor(self._colors.sel))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawRect(box.adjusted(0, 0, -1, -1))
        p.end()
