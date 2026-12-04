"""大卡首页:三张卡(文件夹比较/文本比较/文件对比),支持拖放(Task 9 接管 acceptDrops)。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

CARDS = (("folder", "文件夹比较", "递归比较两个目录\n双击文件在新标签打开文本比较"),
         ("text", "文本比较", "并排对比两个文件的逐行差异"),
         ("clip", "文件对比", "一侧来自文件\n一侧来自剪贴板"))


class HomeWidget(QWidget):
    cardClicked = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel("TwinScope 双镜比对")
        f = title.font()
        f.setPointSize(20)
        f.setBold(True)
        title.setFont(f)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub = QLabel("选择一种比较方式开始,或直接拖入文件 / 文件夹")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        lay.addWidget(sub)
        lay.addSpacing(24)
        row = QHBoxLayout()
        row.addStretch()
        self._cards: dict[str, QPushButton] = {}
        for i, (key, name, desc) in enumerate(CARDS):
            b = QPushButton(name)
            b.setToolTip(desc)
            b.setMinimumSize(240, 140)
            b.setStyleSheet("text-align:center; font-size:12pt;")
            b.clicked.connect(lambda _=False, k=key: self.cardClicked.emit(k))
            self._cards[key] = b
            setattr(self, f"btn_{key}_card", b)
            row.addWidget(b)
            if i < len(CARDS) - 1:
                row.addSpacing(16)
        row.addStretch()
        lay.addLayout(row)
        self._title_font_size = 20

    def set_font(self, family: str, size: int) -> None:
        for b in self._cards.values():
            f = b.font()
            f.setFamily(family)
            f.setPointSize(max(9, size))
            b.setFont(f)
        t = self.findChild(QLabel)
        if t is not None:
            f = t.font()
            f.setFamily(family)
            f.setPointSize(self._title_font_size)
            t.setFont(f)
