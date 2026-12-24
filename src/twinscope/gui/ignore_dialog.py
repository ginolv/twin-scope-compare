"""「添加至忽略列表」样式确认对话框(五期):选中项作为忽略项前可改写 glob。

右键「添加至忽略列表」先经本对话框:文件/目录两组多行区各预填选中项 relpath
(一行一样式),可直接改写为任意 glob(如 build → **/build)、增删行;确定即
按新样式落会话 rules / 用户级 QSettings 并重扫生效,取消则零变更。
"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
)


def _patterns_of(edit: QPlainTextEdit) -> list[str]:
    out: list[str] = []
    for line in edit.toPlainText().splitlines():
        s = line.strip()
        if s and s not in out:
            out.append(s)
    return out


class IgnorePatternDialog(QDialog):
    """确定(Accepted)→ file_patterns/dir_patterns 即生效样式;取消 → 调用方零变更。"""

    def __init__(self, files, dirs, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("添加至忽略列表")
        self.setMinimumWidth(460)
        v = QVBoxLayout(self)
        note = QLabel(
            "每行一个 glob 样式(* 任意段、** 跨目录、? 单字符),"
            "可直接改写(如 build → **/build)。确定后立即生效。"
        )
        note.setWordWrap(True)
        v.addWidget(note)
        h = QHBoxLayout()
        self.g_files = QGroupBox("文件样式", self)
        lv1 = QVBoxLayout(self.g_files)
        self.ed_files = QPlainTextEdit(self.g_files)
        self.ed_files.setPlainText("\n".join(files))
        lv1.addWidget(self.ed_files)
        h.addWidget(self.g_files)
        self.g_dirs = QGroupBox("目录样式", self)
        lv2 = QVBoxLayout(self.g_dirs)
        self.ed_dirs = QPlainTextEdit(self.g_dirs)
        self.ed_dirs.setPlainText("\n".join(dirs))
        lv2.addWidget(self.ed_dirs)
        h.addWidget(self.g_dirs)
        v.addLayout(h)
        bb = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def file_patterns(self) -> list[str]:
        return _patterns_of(self.ed_files)

    def dir_patterns(self) -> list[str]:
        return _patterns_of(self.ed_dirs)
