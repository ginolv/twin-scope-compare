"""文本比较编辑器视图(10A 由一期空白文本视图泛化):双 QPlainTextEdit + 300ms 防抖实时 diff。

每侧载荷 (editable, initial_text):file 侧 (False, 文件内容, 只读);clipboard/blank (True, 快照|"")。
中央差异统计 + 每侧「另存为…」保留;scratch 临时文件由会话层(TextCompareSession)持有与清理,
本视图不再经管临时文件。
"""
from __future__ import annotations

import os

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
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
from ..core.types import TextDiffResult
from .editor_highlighter import EditorHighlighter
from .find_bar import first_match, make_regex, replace_matches
from .highlight_palette import highlight_palette
from .session import SessionKind, SessionView
from .theme import ViewColors, theme_name_of


def _blocks(doc) -> list:
    """文档顶层块列表(PySide6 未绑定 QTextFrame.childList / QTextDocument.beginBlock)。"""
    return [doc.findBlockByNumber(i) for i in range(doc.blockCount())]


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
        self._focus_side = "left"  # 最近获得焦点的一侧(查找/替换栏路由用)
        self._hl_palette = highlight_palette(theme_name_of(self._colors))
        self._highlighters = {
            "left": EditorHighlighter(self.left_edit.document(), None, self._hl_palette, True),
            "right": EditorHighlighter(self.right_edit.document(), None, self._hl_palette, True),
        }
        # Tab 空格(四期 T7):开启时 Tab 键插 n=tab_width 空格(Shift+Tab 不变);
        # 事件目标在 QPlainTextEdit(视图为容器),经 eventFilter 统一拦截两侧
        self._tab_spaces = False
        self._tab_w = 4  # set_display(Tab 宽度广播)回填;缺省与选项默认一致
        for edit in (self.left_edit, self.right_edit):
            edit.installEventFilter(self)
        self.stats_label = QLabel("键入后自动比较")
        # 最近一次 diff 结果(Task 4:copy_to_other_side 按其映射定位插入)
        self._last_result: TextDiffResult | None = None
        self._last_copy: dict[str, tuple[str, ...]] = {}  # 重复复制防护(同侧上次复制文本)
        save_l = QPushButton("左另存为…")
        save_r = QPushButton("右另存为…")
        save_l.clicked.connect(lambda: self.save_as("left"))
        save_r.clicked.connect(lambda: self.save_as("right"))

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
        # 脏跟踪(Task 3 基础上 Fix round 2 重构):脏 = 状态计算 texts() != 基线快照,
        # 非事件布尔 —— 每侧一个基线分量,保存/重载/换源只动该侧分量,另一侧
        # 未保存编辑独立受 ● 保护(部分失败/单侧重载不再整视图置净)。
        # 基线初值 = 构造载荷;预填在接线前完成,不触发。dirtyChanged 保持边沿语义:
        # 仅当计算脏状态实际翻转时发射(_sync_dirty_signal 统一判定)。
        self._baseline = (self.left_edit.toPlainText(), self.right_edit.toPlainText())
        self._dirty_signaled = False
        self.left_edit.textChanged.connect(self._sync_dirty_signal)
        self.right_edit.textChanged.connect(self._sync_dirty_signal)
        if left_payload[1] or right_payload[1]:
            self._recompute()  # 预填即算;双空白保持「键入后自动比较」初值

    def set_side_text(self, side: str, text: str, editable: bool | None = None) -> None:
        """换源/重载:替换该侧内容(setPlainText 触发 textChanged → 防抖重算)。

        Task 4 修订①:同文跳过 setPlainText —— 内容未变的 F5/换源不再触发
        textChanged→防抖重算 churn,也不会假置脏(编辑态 F5 假脏修复的守卫之一)。
        Fix round 2:内容变化时同步该侧基线分量(重载/换源语义 = 该侧新基线,
        该侧视为干净;另一侧未保存编辑独立保留)。
        """
        edit = self.left_edit if side == "left" else self.right_edit
        if editable is not None:
            edit.setReadOnly(not editable)
        if edit.toPlainText() == text:
            return
        # 先改基线分量再 setPlainText:textChanged 触发的脏计算即用新基线,
        # 不会「先发瞬态 True 再发 False」;末尾再 sync 一次兜底(幂等)
        self._set_side_baseline(side, text)
        edit.setPlainText(text)
        self._sync_dirty_signal()

    # ---- 脏跟踪(Fix round 2:基线状态计算;未保存修改的拦截与 ● 标题依据) ----
    def _set_side_baseline(self, side: str, text: str) -> None:
        if side == "left":
            self._baseline = (text, self._baseline[1])
        else:
            self._baseline = (self._baseline[0], text)

    def set_side_baseline(self, side: str, text: str) -> None:
        """保存成功后的单侧基线回写(session.save_side 用):该侧视为干净。

        只动该侧基线分量 —— 另一侧若仍偏离其基线,is_dirty 保持 True。
        """
        self._set_side_baseline(side, text)
        self._sync_dirty_signal()

    def _sync_dirty_signal(self) -> None:
        """按当前计算脏状态边沿驱动 dirtyChanged(仅实际翻转时发射)。"""
        d = self.is_dirty
        if d != self._dirty_signaled:
            self._dirty_signaled = d
            self.dirtyChanged.emit(d)

    @property
    def is_dirty(self) -> bool:
        return self.texts() != self._baseline

    def mark_clean(self) -> None:
        """基线快照 = 当前两侧文本(主窗确认「放弃/保存并继续」后调用);
        仅计算脏状态实际翻转时发 dirtyChanged(False)。"""
        self._baseline = self.texts()
        self._sync_dirty_signal()

    def texts(self) -> tuple[str, str]:
        """两侧当前文本(Task 4 保存用)。"""
        return self.left_edit.toPlainText(), self.right_edit.toPlainText()

    # ---- 查找/替换(FR-03-12 子集):作用于焦点侧文档,文本改动经防抖自动重算 ----
    def focus_side(self) -> str:
        """最近获得键盘焦点的一侧;打开查找栏后焦点会离开编辑器,故按记录而非实时问。"""
        return self._focus_side

    def focused_editor(self) -> QPlainTextEdit:
        """焦点侧编辑器(主窗撤销/转到… 路由统一入口)。"""
        return self._edit_of(self._focus_side)

    def jump_to_line(self, line: int) -> bool:
        """焦点侧跳转到行(1-based,越界夹取):光标定位行首并居中显示。"""
        edit = self._edit_of(self._focus_side)
        n = edit.blockCount()
        if n <= 0:
            return False
        block = edit.document().findBlockByNumber(max(1, min(int(line), n)) - 1)
        edit.setTextCursor(QTextCursor(block))
        edit.centerCursor()
        return True

    def _edit_of(self, side: str) -> QPlainTextEdit:
        return self.left_edit if side == "left" else self.right_edit

    def find_in_focus(
        self,
        query: str,
        forward: bool = True,
        is_regex: bool = False,
        case_sensitive: bool = False,
    ) -> tuple[str, int] | None:
        """在焦点侧文档内查找(自当前行之后循环):命中 → 选中并滚动到位。

        返回 (侧, 块行号);查询为空或未命中 → None。
        """
        if not query:
            return None
        side = self.focus_side()
        edit = self._edit_of(side)
        re_ = make_regex(query, is_regex, case_sensitive)
        blocks = _blocks(edit.document())
        n = len(blocks)
        if n == 0:
            return None
        start = edit.textCursor().blockNumber() + (1 if forward else -1)
        for k in range(n):
            block = blocks[(start + k) % n]
            off = first_match(block.text(), re_)
            if off is None:
                continue
            pos, length = off
            cur = QTextCursor(block)
            # 偏移须为文档绝对位置:QTextCursor.setPosition 不以块为基准
            cur.setPosition(block.position() + pos)
            cur.setPosition(
                block.position() + pos + length, QTextCursor.MoveMode.KeepAnchor
            )
            edit.setTextCursor(cur)
            edit.centerCursor()  # QPlainTextEdit 无 scrollTo,居中即定位
            return side, block.blockNumber()
        return None

    def replace_in_focus(
        self,
        query: str,
        replacement: str,
        is_regex: bool = False,
        case_sensitive: bool = False,
    ) -> tuple[str, int] | None:
        """替换焦点侧下一个匹配(自当前选区之后);返回 (侧, 块行号)。

        只读侧(非可编辑载荷)无替换语义 → None。
        """
        if not query:
            return None
        side = self.focus_side()
        edit = self._edit_of(side)
        if edit.isReadOnly():
            return None
        re_ = make_regex(query, is_regex, case_sensitive)
        blocks = _blocks(edit.document())
        start = edit.textCursor().blockNumber() + 1
        for k in range(len(blocks)):
            block = blocks[(start + k) % len(blocks)]
            off = first_match(block.text(), re_)
            if off is None:
                continue
            pos, length = off
            cur = QTextCursor(block)
            base = block.position()  # 文档绝对偏移(QTextCursor 不以块为基准)
            cur.setPosition(base + pos)
            cur.setPosition(base + pos + length, QTextCursor.MoveMode.KeepAnchor)
            cur.insertText(replacement)
            return side, block.blockNumber()
        return None

    def replace_all_in_focus(
        self,
        query: str,
        replacement: str,
        is_regex: bool = False,
        case_sensitive: bool = False,
    ) -> tuple[str, int]:
        """焦点侧全文替换;返回 (侧, 替换次数)。只读侧或空查询 → 次数 0。

        自后向前逐块替换:替换文本含换行会新增块,前向处理会使行号失效。
        """
        side = self.focus_side()
        edit = self._edit_of(side)
        if not query or edit.isReadOnly():
            return side, 0
        re_ = make_regex(query, is_regex, case_sensitive)
        doc = edit.document()
        count = 0
        for i in range(doc.blockCount() - 1, -1, -1):
            block = doc.findBlockByNumber(i)
            new, n = replace_matches(block.text(), re_, replacement)
            if n == 0:
                continue
            count += n
            cur = QTextCursor(block)
            cur.select(QTextCursor.SelectionType.BlockUnderCursor)
            cur.insertText(new)
        return side, count

    # ---- 复制到对侧(Task 4,FR-03-10/AC-03-10;重复防护=用户报告修复) ----
    def copy_to_other_side(self, side: str) -> str:
        """当前侧光标行/选区 → 对侧 diff 映射位置**插入**(可原生撤销)。

        目标行:选区首行在对侧的映射行(RowMapping 为原文行号,None=填充);
        该行未映射(填充行/防抖未重算的新行)→ 最近已映射邻行映射位置之后插入;
        之前无已映射邻行 → 对侧首个映射行之前。
        插入语义:不删除对侧原有行(任务简报裁决 —— 结构化替换需行级删除编排,收益低)。
        返回:"inserted"=已插入;"duplicate"=该差异已消除(对侧映射处或其紧邻上一行
        已含相同行序列——上次复制的副本;重复复制只会制造重复)→ no-op;
        "none"=无比较结果或两侧无任何映射行(无从定位,no-op)。
        """
        src = self.left_edit if side == "left" else self.right_edit
        dst = self.right_edit if side == "left" else self.left_edit
        r = self._last_result
        if r is None:
            return "none"
        # 原文行号 → 对侧原文行号(取自最近一次 diff 的行映射)
        fwd: dict[int, int] = {}
        bwd: dict[int, int] = {}
        for m in r.mapping:
            if m.left is not None and m.right is not None:
                fwd[m.left] = m.right
                bwd[m.right] = m.left
        other = fwd if side == "left" else bwd
        if not other:
            return "none"  # 两侧无任何映射行(单侧全填充/双空)→ 无锚点,不动作
        cur = src.textCursor()
        a_lo = min(cur.selectionStart(), cur.selectionEnd())
        a_lo_blk = src.document().findBlock(a_lo).blockNumber()
        # selectedText 以 \u2029 为行分隔(Qt 契约),归一为 \n
        text = cur.selectedText().replace("\u2029", "\n")
        # 选区末尾含块分隔符时去掉,避免多插空行
        text = text.removesuffix("\n")
        if not text:  # 无选区 → 当前整行
            text = src.document().findBlockByNumber(a_lo_blk).text()
        target = other.get(a_lo_blk)
        if target is None:
            before = [k for k in other if k <= a_lo_blk]
            if before:
                target = other[max(before)] + 1
            else:
                target = min(other.values())
        lines = text.split("\n")
        # 重复复制防护(用户报告 BUG 1):同一差异点(同侧同文本)复制后差异消除,
        # 再次复制 → 对侧映射处(或其紧邻上一行,即上次插入的副本)已含相同行序列
        # → no-op 不制造重复。不同文本的复制(含复制相同行)不受限。
        key = tuple(lines)
        if self._last_copy.get(side) == key:
            dst_lines = dst.toPlainText().split("\n")
            t = min(target, len(dst_lines) - len(lines))
            for start in (t, t - 1):
                if start >= 0 and dst_lines[start:start + len(lines)] == lines:
                    return "duplicate"
        self._last_copy[side] = key
        dst_cur = dst.textCursor()
        block = dst.document().findBlockByNumber(min(target, dst.document().blockCount() - 1))
        dst_cur.setPosition(block.position())
        dst_cur.insertText("\n".join(lines) + "\n")
        return "inserted"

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

    def set_colors(self, colors: ViewColors) -> None:
        """颜色定制广播(四期 T5):缓存 + 语法配色按主题重取 + 既有差异重染色。"""
        self._colors = colors
        self._hl_palette = highlight_palette(theme_name_of(colors))
        for hl in self._highlighters.values():
            hl.set_palette(self._hl_palette)
        if self._last_result is not None:
            self._apply_highlights(self._last_result)

    def _recompute(self) -> None:
        result = compare(
            self.left_edit.toPlainText(), self.right_edit.toPlainText(), self._rules
        )
        self._last_result = result  # Task 4:copy_to_other_side 按最近映射定位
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

    def save_as(self, side: str, path: str | None = None) -> str | None:
        """另存该侧:缺省弹「另存为」对话框(Task 4 起可由 save_side 带路径直存)。

        返回落盘路径;取消对话框/拒绝覆盖 → None(调用方按 cancelled 处理)。
        一期契约保留:utf-8 落盘,newline="" 按编辑器文本原样写。
        """
        if path is None:
            from PySide6.QtWidgets import QFileDialog

            path, _ = QFileDialog.getSaveFileName(self, "另存为", "", "文本 (*.txt)")
            if not path:
                return None
        edit = self.left_edit if side == "left" else self.right_edit
        if os.path.exists(path):
            ans = QMessageBox.question(self, "覆盖确认", f"{path} 已存在,覆盖吗?")
            if ans != QMessageBox.StandardButton.Yes:
                return None
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(edit.toPlainText())
        self.statusMessage.emit(f"已保存:{path}")
        return path

    def set_font(self, family: str, size: int) -> None:
        for edit in (self.left_edit, self.right_edit):
            f = edit.font()
            f.setFamily(family)
            f.setPointSize(size)
            edit.setFont(f)

    # ---- 显示控制(Task 6):空白符号 / 自动换行 / Tab 宽度(QTextOption 原生) ----
    def set_display(self, show_ws: bool, wrap: bool, tab_w: int) -> None:
        """套用显示选项;关回复原 NoWrap(构造期基线)。"""
        from PySide6.QtGui import QTextOption

        mask = (QTextOption.Flag.ShowTabsAndSpaces
                | QTextOption.Flag.ShowLineAndParagraphSeparators)
        for edit in (self.left_edit, self.right_edit):
            opt = edit.document().defaultTextOption()
            opt.setFlags(opt.flags() | mask if show_ws else opt.flags() & ~mask)
            edit.document().setDefaultTextOption(opt)
            edit.setWordWrapMode(QTextOption.WrapMode.WordWrap if wrap
                                 else QTextOption.WrapMode.NoWrap)
            # WordWrapMode 只控制断行风格:真正换行需 lineWrapMode=WidgetWidth
            edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth if wrap
                                 else QPlainTextEdit.LineWrapMode.NoWrap)
            fm = edit.fontMetrics()
            edit.setTabStopDistance(tab_w * fm.horizontalAdvance(" "))
        self._tab_w = int(tab_w)  # Tab 空格宽度联动(四期 T7:set_tab_spaces 取此值)

    def set_tab_spaces(self, on: bool) -> None:
        """Tab 键插入空格开关(四期 T7):宽度取显示控制的 tab_width(_tab_w)。"""
        self._tab_spaces = bool(on)

    def eventFilter(self, obj, ev) -> bool:
        """Tab 键拦截(四期 T7)+ 焦点侧记录(查找/替换栏路由)。其余放行。"""
        if ev.type() == QEvent.Type.FocusIn and obj in (self.left_edit, self.right_edit):
            self._focus_side = "left" if obj is self.left_edit else "right"
        if (self._tab_spaces
                and obj in (self.left_edit, self.right_edit)
                and ev.type() == QEvent.Type.KeyPress
                and ev.key() == Qt.Key.Key_Tab
                and not (ev.modifiers() & (Qt.KeyboardModifier.ShiftModifier
                                           | Qt.KeyboardModifier.ControlModifier))
                # 只读防护(评审 Critical):insertText 绕过 QPlainTextEdit 交互层只读,
                # 不拦截会让只读侧(编辑模式下的 file 侧/换源只读 pane)被改写并置脏
                and not obj.isReadOnly()):
            cur = obj.textCursor()
            cur.insertText(" " * max(1, self._tab_w))
            return True
        return super().eventFilter(obj, ev)
