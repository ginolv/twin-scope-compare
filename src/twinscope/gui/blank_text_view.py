"""空白文本会话:双 QPlainTextEdit + 300ms 防抖实时 diff + 另存为(一期规格 §4.1)。"""
from __future__ import annotations

import os

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from ..app.scratch import cleanup_scratch
from ..core.diff.engine import compare
from ..core.rules.ruleset import BUILT_IN
from .session import SessionKind, SessionView
from .theme import ViewColors


class BlankTextView(SessionView):
    def __init__(self, colors: ViewColors, left_path: str, right_path: str, scratch_dir: str) -> None:
        super().__init__(SessionKind.BLANK_TEXT, "空白文本")
        self._colors = colors
        self.left_path = left_path
        self.right_path = right_path
        self.scratch_dir = scratch_dir

        self.left_edit = QPlainTextEdit()
        self.right_edit = QPlainTextEdit()
        for edit in (self.left_edit, self.right_edit):
            f = edit.font()
            f.setFamily("Consolas")
            f.setPointSize(10)
            edit.setFont(f)
            edit.setPlaceholderText("在此键入或粘贴文本")
            # 关闭自动换行:两侧行号行位保持一致,逐行高亮才能左右对应
            edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.stats_label = QLabel("键入后自动比较")
        save_l = QPushButton("左另存为…")
        save_r = QPushButton("右另存为…")
        save_l.clicked.connect(lambda: self._save_as_dialog("left"))
        save_r.clicked.connect(lambda: self._save_as_dialog("right"))

        sides = QHBoxLayout()
        sides.addWidget(self.left_edit, 1)
        sides.addWidget(self.right_edit, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(self.stats_label, 1)
        bottom.addWidget(save_l)
        bottom.addWidget(save_r)
        lay = QVBoxLayout(self)
        lay.addLayout(sides, 1)
        lay.addLayout(bottom)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(300)
        self._debounce.timeout.connect(self._recompute)
        self.left_edit.textChanged.connect(self._debounce.start)
        self.right_edit.textChanged.connect(self._debounce.start)

    def _recompute(self) -> None:
        result = compare(
            self.left_edit.toPlainText(), self.right_edit.toPlainText(), BUILT_IN["default"]
        )
        if result.identical:
            self.stats_label.setText("两侧文本相同")
        else:
            self.stats_label.setText(f"差异块 {len(result.hunks)},{result.diff_lines} 行差异")
        self._apply_highlights(result)

    def _apply_highlights(self, result) -> None:
        fmt_map = {
            "left": QColor(self._colors.hunk_left),
            "right": QColor(self._colors.hunk_right),
            "both": QColor(self._colors.hunk_both),
        }
        for edit, side in ((self.left_edit, "left"), (self.right_edit, "right")):
            selections = []
            doc = edit.document()
            for h in result.hunks:
                a, b = (h.a_start, h.a_end) if side == "left" else (h.b_start, h.b_end)
                both = (h.a_end - h.a_start) > 0 and (h.b_end - h.b_start) > 0
                fmt = QTextCharFormat()
                fmt.setBackground(fmt_map["both" if both else side])
                for ln in range(a, b):
                    cursor = QTextCursor(doc.findBlockByNumber(ln))
                    if cursor.isNull():
                        continue  # 行数与文档块数不一致时(理论上不会)跳过,防崩溃
                    cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                                        QTextCursor.MoveMode.KeepAnchor)
                    sel = QTextEdit.ExtraSelection()
                    sel.cursor = cursor
                    sel.format = fmt
                    selections.append(sel)
            edit.setExtraSelections(selections)

    def _save_as_dialog(self, side: str) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getSaveFileName(self, "另存为", "", "文本 (*.txt)")
        if path:
            self.save_as(side, path)

    def save_as(self, side: str, path: str) -> None:
        edit = self.left_edit if side == "left" else self.right_edit
        if os.path.exists(path):
            ans = QMessageBox.question(self, "覆盖确认", f"{path} 已存在,覆盖吗?")
            if ans != QMessageBox.StandardButton.Yes:
                return
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(edit.toPlainText())
        self.statusMessage.emit(f"已保存:{path}")

    def cleanup(self) -> None:
        cleanup_scratch(self.scratch_dir)

    def set_font(self, family: str, size: int) -> None:
        for edit in (self.left_edit, self.right_edit):
            f = edit.font()
            f.setFamily(family)
            f.setPointSize(size)
            edit.setFont(f)
