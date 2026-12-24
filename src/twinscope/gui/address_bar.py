"""对比对象地址条(五期追加需求 §8.2)。

文件/文件夹比较会话顶部显示被比较对象的真实路径:各栏一个 QLabel,等分宽度,
超长路径 elide 中段 + tooltip 全文;非文件来源(粘贴板/空白)显示占位文案。
换源后由会话调用 set_addresses 刷新。
"""
from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

CLIPBOARD_LABEL = "粘贴板"
BLANK_LABEL = "空白(临时)"


def source_label(kind: str, value: str) -> str:
    """一侧来源 → 地址文案:file 显示真实路径,其余按占位文案。"""
    if kind == "file" and value:
        return value
    return CLIPBOARD_LABEL if kind == "clipboard" else BLANK_LABEL


class AddressBar(QWidget):
    """顶部地址条:等分 N 栏,超长路径 elide 中段 + tooltip 全文。"""

    def __init__(self, count: int = 2, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        n = max(1, count)
        self._full: list[str] = [""] * n
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 6, 2)
        lay.setSpacing(16)
        self.labels: list[QLabel] = []
        for _ in range(n):
            lab = QLabel()
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lay.addWidget(lab, 1)
            self.labels.append(lab)
        self._repaint()

    def set_addresses(self, addresses: Sequence[str]) -> None:
        """按栏刷新地址;数量不足补空串,多余忽略。"""
        self._full = list(addresses)[: len(self.labels)]
        self._full += [""] * (len(self.labels) - len(self._full))
        self._repaint()

    def _repaint(self) -> None:
        for lab, text in zip(self.labels, self._full):
            if not text:
                lab.setText("")
                lab.setToolTip("")
                continue
            fm = lab.fontMetrics()
            width = max(48, lab.width())
            lab.setText(fm.elidedText(text, Qt.TextElideMode.ElideMiddle, width))
            lab.setToolTip(text)

    def resizeEvent(self, ev) -> None:
        self._repaint()