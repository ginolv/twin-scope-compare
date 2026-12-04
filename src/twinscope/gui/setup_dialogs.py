"""新建会话的 setup 对话框(一期规格 §3:点大卡 → QDialog → 创建会话 tab)。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


def path_row(parent: QWidget, label: str, kind: str, is_dir: bool) -> tuple[QWidget, QComboBox]:
    # 延迟导入:main_window 反向导入本模块,模块级导入会形成循环(main_window 先加载时失败)
    from .main_window import load_recents

    box = QWidget()
    h = QHBoxLayout(box)
    h.setContentsMargins(0, 0, 0, 0)
    h.addWidget(QLabel(label))
    combo = QComboBox()
    combo.setEditable(True)
    for p in load_recents(kind):
        combo.addItem(p)
    browse = QPushButton("浏览…")

    def on_browse() -> None:
        from PySide6.QtWidgets import QFileDialog

        if is_dir:
            path = QFileDialog.getExistingDirectory(box, "选择目录", combo.currentText())
        else:
            path, _ = QFileDialog.getOpenFileName(box, "选择文件", combo.currentText())
        if path:
            combo.setEditText(path)

    browse.clicked.connect(on_browse)
    h.addWidget(combo, 1)
    h.addWidget(browse)
    return box, combo


class _SetupDialog(QDialog):
    """两路径 setup 对话框基类。"""

    def __init__(self, parent, title: str, label_l: str, label_r: str, kind: str, is_dir: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        t = QLabel(title)
        f = t.font()
        f.setPointSize(14)
        f.setBold(True)
        t.setFont(f)
        v.addWidget(t)
        row_l, self.combo_left = path_row(self, label_l, kind, is_dir)
        row_r, self.combo_right = path_row(self, label_r, kind, is_dir)
        v.addWidget(row_l)
        v.addWidget(row_r)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("比较")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)

    @property
    def left_path(self) -> str:
        return self.combo_left.currentText().strip()

    @property
    def right_path(self) -> str:
        return self.combo_right.currentText().strip()


class FolderSetupDialog(_SetupDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent, "文件夹比较", "左侧目录", "右侧目录", "folder", True)


class TextSetupDialog(_SetupDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent, "文本比较", "左侧文件", "右侧文件", "text", False)
