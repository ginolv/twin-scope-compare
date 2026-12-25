"""非模态查找/替换栏(FR-03-12 子集,五期追加需求 §8.3)。

栏只收集查询条件并发信号,不接触任何视图:富视图按投影行域查找,编辑器路由
作用于焦点侧文档,路由由主窗完成。正则一律经 QRegularExpression(普通模式整体
转义即字面),供查找与替换共用同一语义。
"""
from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QRegularExpression, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

MODE_LITERAL = "普通"
MODE_REGEX = "正则表达式"
CASE_LABEL = "区分大小写"


def make_regex(query: str, is_regex: bool, case_sensitive: bool = False) -> QRegularExpression:
    """查询串 → 正则:普通模式整体转义(字面),大小写关则忽略大小写。"""
    pattern = query if is_regex else QRegularExpression.escape(query)
    opts = (
        QRegularExpression.PatternOption.NoPatternOption
        if case_sensitive
        else QRegularExpression.PatternOption.CaseInsensitiveOption
    )
    return QRegularExpression(pattern, opts)


def first_match(text: str, re_: QRegularExpression) -> tuple[int, int] | None:
    """行文本内首个匹配 → (起始偏移, 长度);无匹配 → None。"""
    m = re_.match(text)
    if not m.hasMatch():
        return None
    return m.capturedStart(0), m.capturedLength(0)


_GROUP_REF = re.compile(r"\$(\d+)")


def _expand(match, replacement: str) -> str:
    """展开替换文本中的 ``$n`` 捕获组引用(无对应组则原样保留)。"""

    def sub(g) -> str:
        i = int(g.group(1))
        caps = match.capturedTexts()
        return match.captured(i) if i < len(caps) else g.group(0)

    return _GROUP_REF.sub(sub, replacement)


def replace_matches(
    text: str, re_: QRegularExpression, replacement: str
) -> tuple[str, int]:
    """逐匹配替换;返回 (新文本, 替换次数)。

    按偏移推进(QRegularExpression 无全局替换 API),``$n`` 为第 n 个捕获组。
    """
    parts: list[str] = []
    count = 0
    pos = last = 0
    while pos <= len(text):
        m = re_.match(text, pos)
        if not m.hasMatch():
            break
        start, length = m.capturedStart(0), m.capturedLength(0)
        parts.append(text[last:start])
        parts.append(_expand(m, replacement))
        last = pos = start + max(length, 1)
        count += 1
    parts.append(text[last:])
    return "".join(parts), count


class FindBar(QWidget):
    """查找/替换栏:查询+模式(普通/正则)+大小写,替换模式追加替换行。"""

    nextRequested = Signal()
    prevRequested = Signal()
    replaceRequested = Signal()
    replaceAllRequested = Signal()
    closeRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.ed_query = QLineEdit()
        self.ed_query.setPlaceholderText("查找内容")
        self.combo_mode = QComboBox()
        self.combo_mode.addItem(MODE_LITERAL, False)
        self.combo_mode.addItem(MODE_REGEX, True)
        self.chk_case = QCheckBox(CASE_LABEL)
        self.btn_prev = QPushButton("上一个")
        self.btn_next = QPushButton("下一个")
        self.btn_close = QPushButton("关闭")
        self.ed_query.installEventFilter(self)

        self.lbl_replace = QLabel("替换为:")
        self.ed_replace = QLineEdit()
        self.ed_replace.setPlaceholderText("替换为")
        self.btn_replace = QPushButton("替换")
        self.btn_replace_all = QPushButton("全部替换")
        self.ed_replace.installEventFilter(self)

        find_row = QHBoxLayout()
        find_row.setSpacing(6)
        find_row.addWidget(QLabel("查找:"))
        find_row.addWidget(self.ed_query, 1)
        find_row.addWidget(self.combo_mode)
        find_row.addWidget(self.chk_case)
        find_row.addWidget(self.btn_prev)
        find_row.addWidget(self.btn_next)
        find_row.addWidget(self.btn_close)
        replace_row = QHBoxLayout()
        replace_row.setSpacing(6)
        replace_row.addWidget(self.lbl_replace)
        replace_row.addWidget(self.ed_replace, 1)
        replace_row.addWidget(self.btn_replace)
        replace_row.addWidget(self.btn_replace_all)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 3, 4, 3)
        lay.setSpacing(2)
        lay.addLayout(find_row)
        lay.addLayout(replace_row)

        self.btn_next.clicked.connect(self.nextRequested)
        self.btn_prev.clicked.connect(self.prevRequested)
        self.btn_close.clicked.connect(self.closeRequested)
        self.btn_replace.clicked.connect(self.replaceRequested)
        self.btn_replace_all.clicked.connect(self.replaceAllRequested)
        self.ed_query.textChanged.connect(lambda _t: self.nextRequested.emit())
        self.set_replace_mode(False)

    # ---- 条件读取 ----
    @property
    def query(self) -> str:
        return self.ed_query.text()

    @property
    def is_regex(self) -> bool:
        return bool(self.combo_mode.currentData())

    @property
    def case_sensitive(self) -> bool:
        return self.chk_case.isChecked()

    @property
    def replacement(self) -> str:
        return self.ed_replace.text()

    def set_replace_mode(self, on: bool) -> None:
        """替换模式:整行显示替换输入与按钮(含标签),查找模式隐藏之。"""
        for w in (self.lbl_replace, self.ed_replace,
                  self.btn_replace, self.btn_replace_all):
            w.setVisible(on)

    # ---- 交互 ----
    def eventFilter(self, obj, ev) -> bool:
        """Esc 关栏;查询框 Enter/Shift+Enter = 下一个/上一个;替换框 Enter = 逐个替换。"""
        if ev.type() != QEvent.Type.KeyPress:
            return super().eventFilter(obj, ev)
        if ev.key() == Qt.Key.Key_Escape:
            self.closeRequested.emit()
            return True
        if ev.key() not in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return super().eventFilter(obj, ev)
        if obj is self.ed_query:
            shift = bool(ev.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            (self.prevRequested if shift else self.nextRequested).emit()
            return True
        if obj is self.ed_replace:
            self.replaceRequested.emit()
            return True
        return super().eventFilter(obj, ev)

    def focus_input(self) -> None:
        """打开栏后把焦点给当前模式的主输入框(查询 / 替换前的查询)。"""
        self.ed_query.setFocus()
        self.ed_query.selectAll()