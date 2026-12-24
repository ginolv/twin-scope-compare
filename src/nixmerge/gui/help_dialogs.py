"""帮助菜单对话框(五期菜单细化 Step 5):快捷键一览表。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)


class ShortcutSheetDialog(QDialog):
    """快捷键一览(两列只读表:动作 | 快捷键);条目由主窗 _collect_shortcuts 扫描生成。"""

    def __init__(self, entries: list[tuple[str, str]], parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("快捷键一览")
        self.resize(420, 520)
        table = QTableWidget(len(entries), 2, self)
        self.table = table
        table.setHorizontalHeaderLabels(["动作", "快捷键"])
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for row, (action, keys) in enumerate(entries):
            table.setItem(row, 0, QTableWidgetItem(action))
            keys_item = QTableWidgetItem(keys)
            keys_item.setTextAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(row, 1, keys_item)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        lay = QVBoxLayout(self)
        lay.addWidget(table)
        box = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        box.rejected.connect(self.reject)
        lay.addWidget(box)
