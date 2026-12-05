"""文本比较编辑器视图(10A 由一期空白文本视图泛化):双 QPlainTextEdit + 300ms 防抖实时 diff。

每侧载荷 (editable, initial_text):file 侧 (False, 文件内容, 只读);clipboard/blank (True, 快照|"")。
中央差异统计 + 每侧「另存为…」保留;scratch 临时文件由会话层(TextCompareSession)持有与清理,
本视图不再经管临时文件。
"""
from __future__ import annotations

import os

from PySide6.QtCore import QTimer, Signal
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

from ..core.diff.engine import compare
from ..core.rules.ruleset import BUILT_IN, RuleSet
from .editor_highlighter import EditorHighlighter
from .highlight_palette import highlight_palette
from .session import SessionKind, SessionView
from .theme import ViewColors, theme_name_of


class TextEditorView(SessionView):
    dirtyChanged = Signal(bool)  # 脏状态翻转时发(Task 3:主窗经会话层刷新 ● 标题)

    def __init__(
        self,
        colors: ViewColors,
        left_payload: tuple[bool, str] = (True, ""),
        right_payload: tuple[bool, str] = (True, ""),
        *,
        rules: RuleSet | None = None,
        title: str = "文本比较",
    ) -> None:
        super().__init__(SessionKind.TEXT_COMPARE, title)
        self._colors = colors
        self._rules = rules if rules is not None else BUILT_IN["default"]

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
            # 拖放由会话层统一处理(半区判定/确认换源),编辑器不得吞掉文件拖入
            edit.setAcceptDrops(False)
        for edit, payload in ((self.left_edit, left_payload), (self.right_edit, right_payload)):
            editable, text = payload
            edit.setReadOnly(not editable)
            edit.setPlainText(text)
        # 语法高亮(Task 2):每侧一个 QSyntaxHighlighter;配色按当前主题一次缓存,
        # 语言由会话层按来源扩展名经 set_side_language 注入(本视图不持有 SideSource)
        self._side_langs: dict[str, str | None] = {"left": None, "right": None}
        self._hl_on = True
        self._hl_palette = highlight_palette(theme_name_of(self._colors))
        self._highlighters = {
            "left": EditorHighlighter(self.left_edit.document(), None, self._hl_palette, True),
            "right": EditorHighlighter(self.right_edit.document(), None, self._hl_palette, True),
        }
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
        # 脏跟踪(Task 3):任何 textChanged → 脏;构造期预填在接线前完成,不触发
        self._dirty = False
        self.left_edit.textChanged.connect(self._mark_dirty)
        self.right_edit.textChanged.connect(self._mark_dirty)
        if left_payload[1] or right_payload[1]:
            self._recompute()  # 预填即算;双空白保持「键入后自动比较」初值

    def set_side_text(self, side: str, text: str, editable: bool | None = None) -> None:
        """换源/重载:替换该侧内容(setPlainText 触发 textChanged → 防抖重算)。"""
        edit = self.left_edit if side == "left" else self.right_edit
        if editable is not None:
            edit.setReadOnly(not editable)
        edit.setPlainText(text)

    # ---- 脏跟踪(Task 3:未保存修改的拦截与 ● 标题依据) ----
    def _mark_dirty(self) -> None:
        if not self._dirty:
            self._dirty = True
            self.dirtyChanged.emit(True)

    @property
    def is_dirty(self) -> bool:
        return self._dirty

    def mark_clean(self) -> None:
        """主窗确认「放弃」后调用;仅翻转时发 dirtyChanged(False)。"""
        if self._dirty:
            self._dirty = False
            self.dirtyChanged.emit(False)

    def texts(self) -> tuple[str, str]:
        """两侧当前文本(Task 4 保存用)。"""
        return self.left_edit.toPlainText(), self.right_edit.toPlainText()

    # ---- 语法高亮(Task 2:语言由会话层注入;开关即时生效) ----
    def set_side_language(self, side: str, lang: str | None) -> None:
        """按会话来源扩展名设置该侧语言(file 侧之外传 None)。"""
        self._side_langs[side] = lang
        self._apply_side_languages()

    def _apply_side_languages(self) -> None:
        """把(开关过滤后的)缓存语言套到两侧 Highlighter 上。"""
        for side in ("left", "right"):
            self._highlighters[side].set_language(self._side_langs[side] if self._hl_on else None)

    def set_highlight_enabled(self, on: bool) -> None:
        self._hl_on = bool(on)
        self._apply_side_languages()

    def _recompute(self) -> None:
        result = compare(
            self.left_edit.toPlainText(), self.right_edit.toPlainText(), self._rules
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

    def set_font(self, family: str, size: int) -> None:
        for edit in (self.left_edit, self.right_edit):
            f = edit.font()
            f.setFamily(family)
            f.setPointSize(size)
            edit.setFont(f)
