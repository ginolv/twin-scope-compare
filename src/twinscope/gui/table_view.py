"""表格比较视图:双 QTableView + 单元格染色模型 + 统计栏(spec phase2 §5.2)。"""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QTableView, QVBoxLayout, QWidget

from ..core.table import TableDiffResult
from .theme import ViewColors

_ROOT = QModelIndex()  # 模块级单例:Qt 默认参数不能放函数调用(ruff B008)


class TableModel(QAbstractTableModel):
    """共享单模型:两栏同源渲染(仅右独有行取 b 侧内容,其余取 a 侧),染色按行种别。"""

    def __init__(self, result: TableDiffResult | None = None, colors: ViewColors | None = None) -> None:
        super().__init__()
        self._r = result
        self._c = colors

    def update(self, result: TableDiffResult, colors: ViewColors) -> None:
        self.beginResetModel()
        self._r, self._c = result, colors
        self.endResetModel()

    def rowCount(self, parent=_ROOT):
        return 0 if self._r is None else self._r.total_rows

    def columnCount(self, parent=_ROOT):
        if self._r is None:
            return 0
        return max((max(len(x.a or []), len(x.b or [])) for x in self._r.rows), default=0)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if self._r is None or not index.isValid() or index.row() >= self._r.total_rows:
            return None
        row = self._r.rows[index.row()]
        side = row.a if row.kind != "right_only" else row.b
        i = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return side[i] if side and i < len(side) else ""
        if role == Qt.ItemDataRole.BackgroundRole and self._c:
            if row.kind == "left_only":
                return QColor(self._c.hunk_left)
            if row.kind == "right_only":
                return QColor(self._c.hunk_right)
            if row.kind == "changed":  # 变更列与行内其余列统一 hunk_both
                return QColor(self._c.hunk_both)
        return None

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return str(section)
        return None


class TableCompareView(QWidget):
    status_message = Signal(str)

    def __init__(self, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors
        self.model = TableModel(colors=colors)
        self.left = QTableView()
        self.right = QTableView()
        for t in (self.left, self.right):
            t.setModel(self.model)
            t.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        # 垂直同步滚动(QTableView 行高一致,同值滚动即同行对齐;setValue 等值不回弹,无死循环)
        self.left.verticalScrollBar().valueChanged.connect(self.right.verticalScrollBar().setValue)
        self.right.verticalScrollBar().valueChanged.connect(self.left.verticalScrollBar().setValue)
        self.stats_label = QLabel("")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        top.addWidget(self.left)
        top.addWidget(self.right)
        lay.addLayout(top)
        lay.addWidget(self.stats_label)

    def set_result(self, r: TableDiffResult) -> None:
        self.model.update(r, self._colors)
        self.stats_label.setText(
            f"相同 {r.same} · 新增 {r.added} · 删除 {r.removed} · 变更 {r.changed} 行 / {r.cells} 单元格"
        )
        self.status_message.emit(self.stats_label.text())

    @property
    def stats_text(self) -> str:
        return self.stats_label.text()

    def set_colors(self, c: ViewColors) -> None:
        self._colors = c
        if self.model._r is not None:
            self.model.update(self.model._r, c)

    def set_font(self, family: str, size: int) -> None:
        for t in (self.left, self.right):
            f = t.font()
            f.setFamily(family)
            f.setPointSize(max(9, size))
            t.setFont(f)
