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


class ClipSetupDialog(QDialog):
    """文件对比 setup:每侧来源可选「文件 | 剪贴板」(一期规格 §4.2)。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("文件对比")
        self.setMinimumWidth(620)
        v = QVBoxLayout(self)
        t = QLabel("文件对比:一侧或两侧内容可来自剪贴板")
        f = t.font()
        f.setPointSize(14)
        f.setBold(True)
        t.setFont(f)
        v.addWidget(t)

        self._rows: dict[str, dict] = {}
        self._modes: dict[str, str] = {"left": "file", "right": "file"}
        sides = QVBoxLayout()
        for side, label in (("left", "左侧文件"), ("right", "右侧文件")):
            wrap = QWidget()
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            h = QHBoxLayout()
            h.addWidget(QLabel("来源"))
            mode = QComboBox()
            mode.addItems(["文件", "剪贴板"])
            mode.currentIndexChanged.connect(lambda idx, s=side: self._set_side_mode(s, idx))
            h.addWidget(mode)
            h.addStretch(1)
            wl.addLayout(h)
            row, combo = path_row(self, label, "text", False)
            wl.addWidget(row)
            self._rows[side] = {"mode": mode, "combo": combo, "row": row}
            sides.addWidget(wrap)
        v.addLayout(sides)
        # 与 _SetupDialog 一致的左右路径下拉别名(path_row 逐侧构建后回填)
        self.combo_left = self._rows["left"]["combo"]
        self.combo_right = self._rows["right"]["combo"]
        self.clip_info = QLabel("")
        v.addWidget(self.clip_info)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("比较")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)
        self.refresh_clipboard_state()

    def _set_side_mode(self, side: str, idx: int) -> None:
        self._modes[side] = "file" if idx == 0 else "clipboard"
        self.refresh_clipboard_state()

    def set_side_mode(self, side: str, mode: str) -> None:
        idx = 0 if mode == "file" else 1
        cb = self._rows[side]["mode"]  # 同步下拉显示;屏蔽信号避免回调递归
        cb.blockSignals(True)
        cb.setCurrentIndex(idx)
        cb.blockSignals(False)
        self._set_side_mode(side, idx)

    def refresh_clipboard_state(self) -> None:
        from PySide6.QtWidgets import QApplication

        text = QApplication.clipboard().text()
        empty = not text
        self.clip_info.setText(
            f"剪贴板:{len(text)} 字符" + ("(为空——选中剪贴板的侧将不可比较)" if empty else "")
        )
        clip_sides = [s for s in ("left", "right") if self._modes[s] == "clipboard"]
        blocked = bool(clip_sides) and empty
        # 空剪贴板且侧选了剪贴板 → 红字提示,与禁用确定的守卫同一条件
        self.clip_info.setStyleSheet("color: #d32f2f;" if blocked else "")
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(not blocked)
        for s in ("left", "right"):
            self._rows[s]["combo"].setEnabled(self._modes[s] == "file")

    def sources(self) -> tuple[tuple, tuple]:
        def src(side: str) -> tuple:
            if self._modes[side] == "clipboard":
                return ("clipboard", None)  # 主线程创建会话时再读剪贴板
            return ("file", self._rows[side]["combo"].currentText().strip())

        return src("left"), src("right")
