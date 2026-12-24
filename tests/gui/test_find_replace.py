"""查找/替换(FR-03-12 子集,五期追加 §8.3)。

覆盖:查询编译(普通转义/正则/大小写)、FindBar 交互(Enter/Shift+Enter/Esc/替换模式)、
富视图按投影行域在两侧查找(命中跳转+行选区+循环回绕+折叠隐藏行不命中)、
编辑器焦点侧查找与逐个/全部替换、主窗栏路由与快捷键接线、换会话收栏。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QShortcut
from PySide6.QtTest import QTest

from twinscope.core.diff.engine import compare
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.gui.blank_text_view import TextEditorView
from twinscope.gui.find_bar import (
    MODE_REGEX,
    FindBar,
    first_match,
    make_regex,
    replace_matches,
)
from twinscope.gui.folding import FoldController
from twinscope.gui.session import SessionKind, SideSource, TextCompareSession
from twinscope.gui.theme import view_colors
from twinscope.gui.text_view import TextCompareView
from tests.gui.helpers import make_mw, two_files

LEFT = "apple\nberry\ncherry\n"
RIGHT = "apple\ncherry\nberry\n"


def _view() -> TextCompareView:
    v = TextCompareView(view_colors("light"))
    v.resize(800, 400)
    v.set_result(compare(LEFT, RIGHT, BUILT_IN["default"]))
    return v


def _editor(left: str = "", right: str = "") -> TextEditorView:
    return TextEditorView(view_colors("light"), (True, left), (True, right))


# ---- 查询编译(普通转义=字面 / 正则 / 大小写) ----

def test_literal_mode_escapes_metachars(qapp):
    assert first_match("a.c", make_regex("a.c", False)) is not None
    assert first_match("abc", make_regex("a.c", False)) is None
    assert first_match("abc", make_regex("a.c", True)) == (0, 3)


def test_case_flag(qapp):
    assert first_match("APPLE", make_regex("apple", False)) is not None
    assert first_match(
        "APPLE", make_regex("apple", False, case_sensitive=True)
    ) is None


def test_replace_matches_literal_and_groups(qapp):
    pair = make_regex(r"(\w+) (\w+)", True)
    assert replace_matches("foo bar baz", pair, "$2 $1") == ("bar foo baz", 1)
    lit = make_regex("aa", False)
    assert replace_matches("aa aa aa", lit, "b") == ("b b b", 3)
    assert replace_matches("zz", lit, "b") == ("zz", 0)


# ---- FindBar 交互 ----

def test_bar_conditions_and_replace_mode(qapp):
    bar = FindBar()
    bar.show()
    qapp.processEvents()
    bar.ed_query.setText("q")
    bar.combo_mode.setCurrentIndex(bar.combo_mode.findData(True))
    bar.chk_case.setChecked(True)
    bar.ed_replace.setText("r")
    assert bar.query == "q" and bar.is_regex and bar.case_sensitive
    assert bar.replacement == "r"
    assert bar.combo_mode.currentText() == MODE_REGEX
    assert not bar.ed_replace.isVisible() and not bar.btn_replace_all.isVisible()
    bar.set_replace_mode(True)
    assert bar.ed_replace.isVisible() and bar.btn_replace_all.isVisible()


def test_bar_enter_and_escape(qapp):
    bar = FindBar()
    bar.show()
    seen: list[str] = []
    bar.nextRequested.connect(lambda: seen.append("next"))
    bar.prevRequested.connect(lambda: seen.append("prev"))
    bar.closeRequested.connect(lambda: seen.append("close"))
    bar.ed_query.setFocus()
    QTest.keyClick(bar.ed_query, Qt.Key.Key_Return)
    QTest.keyClick(
        bar.ed_query, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier
    )
    QTest.keyClick(bar.ed_query, Qt.Key.Key_Escape)
    assert seen == ["next", "prev", "close"]


def test_bar_replace_buttons(qapp):
    bar = FindBar()
    seen: list[str] = []
    bar.replaceRequested.connect(lambda: seen.append("replace"))
    bar.replaceAllRequested.connect(lambda: seen.append("all"))
    bar.btn_replace.click()
    bar.btn_replace_all.click()
    assert seen == ["replace", "all"]


# ---- 富视图:投影行域查找 ----

def test_rich_find_hits_and_selects_row(qapp):
    v = _view()
    v.show()
    hit = v.find_text("apple")
    assert hit is not None
    side, row, ln = hit
    assert (side, row, ln) == ("left", 0, 0)
    assert v.left.row_text(row) == "apple"
    assert v.left.selection() is not None
    assert v.right.selection() is None, "命中侧之外的栏应清除选区"


def test_rich_find_wraps_around(qapp):
    v = _view()
    v.show()
    assert v.find_text("apple") is not None
    again = v.find_text("apple")  # 循环回绕:唯一命中再次命中
    assert again is not None and again[1] == 0


def test_rich_find_miss_and_reverse(qapp):
    v = _view()
    v.show()
    assert v.find_text("zebra") is None
    assert v.find_text("") is None
    assert v.find_text("apple") is not None
    assert v.find_text("APPLE", case_sensitive=True) is None
    assert v.find_text("apple", forward=False) is not None, "反向循环回绕"


def test_rich_find_regex(qapp):
    v = _view()
    v.show()
    assert v.find_text(r"b\w+|c\w+", is_regex=True) is not None


def test_rich_find_skips_collapsed_rows(qapp):
    v = _view()
    v.show()
    ctrl = FoldController([(0, 1)])  # 收拢屏行 0(两侧同为 apple)
    ctrl.set_total(v.left.result.total_rows)
    v.attach_fold(ctrl)
    assert v.left.visible_items()[0] == (0, 1)
    assert v.find_text("apple") is None, "折叠隐藏行不在投影中,不可命中"


# ---- 编辑器路由:焦点侧查找与替换 ----

def test_editor_focus_side_follows_focus(qapp):
    ev = _editor()
    ev.show()
    assert ev.focus_side() == "left"
    ev.right_edit.setFocus()
    qapp.processEvents()
    assert ev.focus_side() == "right"


def test_editor_find_next_and_miss(qapp):
    ev = _editor(LEFT)
    ev.show()
    hit = ev.find_in_focus("ERRY")
    assert hit is not None and hit[1] == 1, "忽略大小写命中第二行"
    # 命中区间 = 块内匹配串("berry" 中的 "erry"),非整行
    assert ev.left_edit.textCursor().selectedText() == "erry"
    assert ev.find_in_focus("zebra") is None


def test_editor_replace_next_then_all(qapp):
    ev = _editor("aa aa\nbb\n")
    ev.show()
    assert ev.replace_in_focus("aa", "zz") == ("left", 0)
    assert ev.left_edit.toPlainText() == "zz aa\nbb\n"
    assert ev.replace_all_in_focus("aa", "Q") == ("left", 1)
    assert ev.left_edit.toPlainText() == "zz Q\nbb\n"


def test_editor_replace_regex_groups(qapp):
    ev = _editor("foo bar\n")
    ev.show()
    side, n = ev.replace_all_in_focus(r"(\w+) (\w+)", "$2 $1", is_regex=True)
    assert (side, n) == ("left", 1)
    assert ev.left_edit.toPlainText() == "bar foo\n"


def test_editor_replace_readonly_noop(qapp):
    ev = _editor("aa\n")
    ev.show()
    ev.left_edit.setReadOnly(True)
    assert ev.replace_in_focus("aa", "x") is None
    assert ev.replace_all_in_focus("aa", "x") == ("left", 0)
    assert ev.left_edit.toPlainText() == "aa\n"


# ---- 主窗:快捷键接线与会话路由 ----

def _rich_session(tmp_path) -> TextCompareSession:
    a, b = two_files(tmp_path, LEFT, RIGHT)
    return TextCompareSession(
        view_colors("light"), SideSource.file(a), SideSource.file(b),
        kind=SessionKind.TEXT, title="a.txt",
    )


def test_shortcut_registration_and_home_gate(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    keys = {s.key().toString() for s in w.findChildren(QShortcut)}
    assert {"F3", "Shift+F3"} <= keys  # Ctrl+F/Ctrl+H 已迁编辑菜单 QAction
    assert w.act_find.shortcut().toString() == "Ctrl+F"
    assert w.act_replace.shortcut().toString() == "Ctrl+H"
    assert not w.act_find.isEnabled()  # 首页无会话:禁用
    assert w.find_bar.isHidden()
    w._find_open(False)  # 首页无会话:不弹栏
    assert w.find_bar.isHidden()


def test_rich_session_find_routing(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    s = _rich_session(tmp_path)
    w._add_session(s)
    s.text_view.set_result(compare(LEFT, RIGHT, BUILT_IN["default"]))
    qapp.processEvents()
    w._find_open(False)
    assert not w.find_bar.isHidden()
    assert w.find_bar.ed_replace.isHidden()
    w._find_open(True)  # 富视图只读:替换模式被拒
    assert w.find_bar.ed_replace.isHidden()
    w.find_bar.ed_query.setText("apple")  # 输入即查
    qapp.processEvents()
    assert "未找到" not in (w.statusBar().currentMessage() or "")
    assert (s.text_view.left.selection() is not None
            or s.text_view.right.selection() is not None)


def test_replace_mode_after_edit_switch(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    s = _rich_session(tmp_path)
    w._add_session(s)
    s.set_view_mode("editing")
    w._find_open(True)
    assert not w.find_bar.isHidden() and not w.find_bar.ed_replace.isHidden()
    w.find_bar.ed_query.blockSignals(True)  # 置查询不触发自动查找
    w.find_bar.ed_query.setText("berry")
    w.find_bar.ed_query.blockSignals(False)
    w.find_bar.ed_replace.setText("BERRY!")
    w._find_replace(False)
    assert "BERRY!" in s.editor_view.left_edit.toPlainText()
    assert "已替换" in (w.statusBar().currentMessage() or "")


def test_switching_session_hides_bar(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    s = _rich_session(tmp_path)
    w._add_session(s)
    s.text_view.set_result(compare(LEFT, RIGHT, BUILT_IN["default"]))
    w._find_open(False)
    assert not w.find_bar.isHidden()
    w._add_session(_rich_session(tmp_path))
    qapp.processEvents()
    assert w.find_bar.isHidden()


def test_replace_all_reports_count(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    s = _rich_session(tmp_path)
    w._add_session(s)
    s.set_view_mode("editing")
    w._find_open(True)
    w.find_bar.ed_query.blockSignals(True)
    w.find_bar.ed_query.setText("apple")
    w.find_bar.ed_query.blockSignals(False)
    w.find_bar.ed_replace.setText("APPLE")
    w._find_replace(True)
    assert "替换 1 处" in (w.statusBar().currentMessage() or "")
    left, right = s.editor_view.texts()
    assert left == "APPLE\nberry\ncherry\n"
    assert right == RIGHT, "非焦点侧不受影响"