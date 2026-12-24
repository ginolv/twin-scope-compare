"""编辑菜单路由(五期菜单细化 Step 3)。

覆盖:撤销/重作作用于编辑器焦点侧、剪贴板族/全选先查焦点文本控件(find_bar
输入框不误路由)、富会话仅复制、hex 会话仅查找/转到、转到… 三路由(富视图
投影行域 / 编辑器行首)、首页全禁用。
"""
from __future__ import annotations

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from twinscope.core.diff.engine import compare
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.gui import main_window as mw
from twinscope.gui.session import SessionKind, SideSource, TextCompareSession
from twinscope.gui.theme import view_colors
from tests.gui.helpers import make_mw, two_files

LEFT = "apple\nberry\ncherry\n"
RIGHT = "apple\ncherry\nberry\n"


def _editor_session() -> TextCompareSession:
    return TextCompareSession(
        view_colors("light"),
        SideSource.clipboard("aa\nbb\ncc\n"), SideSource.clipboard("bb\n"),
    )


def _rich_session(tmp_path) -> TextCompareSession:
    a, b = two_files(tmp_path, LEFT, RIGHT)
    return TextCompareSession(
        view_colors("light"), SideSource.file(a), SideSource.file(b),
        kind=SessionKind.TEXT, title="a.txt",
    )


def test_undo_redo_on_focused_editor(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    s = _editor_session()
    w._add_session(s)
    qapp.processEvents()
    ev = s.editor_view
    QTest.keyClicks(ev.left_edit, "X")  # 焦点侧插入(默认焦点侧 = left)
    assert ev.left_edit.toPlainText() == "Xaa\nbb\ncc\n"
    w.act_undo.trigger()
    assert ev.left_edit.toPlainText() == "aa\nbb\ncc\n"
    w.act_redo.trigger()
    assert ev.left_edit.toPlainText() == "Xaa\nbb\ncc\n"


def test_clipboard_cut_paste_select_all(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    s = _editor_session()
    w._add_session(s)
    w.show()
    qapp.processEvents()
    ev = s.editor_view
    ev.left_edit.setFocus()
    qapp.processEvents()
    w.act_select_all.trigger()
    w.act_cut.trigger()
    assert QApplication.clipboard().text() == "aa\nbb\ncc\n"
    assert ev.left_edit.toPlainText() == ""
    w.act_paste.trigger()
    assert ev.left_edit.toPlainText() == "aa\nbb\ncc\n"



def test_copy_routes_to_focus_widget(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    s = _editor_session()
    w._add_session(s)
    w.show()
    qapp.processEvents()
    w.find_bar.show()
    w.find_bar.ed_query.setText("needle")
    w.find_bar.ed_query.setFocus()
    qapp.processEvents()
    assert w._edit_focus_widget() is w.find_bar.ed_query
    w.find_bar.ed_query.selectAll()
    w.act_copy.trigger()
    assert QApplication.clipboard().text() == "needle"


def test_rich_session_copy_only_gate(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    s = _rich_session(tmp_path)
    w._add_session(s)
    s.text_view.set_result(compare(LEFT, RIGHT, BUILT_IN["default"]))
    qapp.processEvents()
    for attr in ("act_undo", "act_redo", "act_cut", "act_paste", "act_select_all"):
        assert not getattr(w, attr).isEnabled()
    assert w.act_copy.isEnabled() and w.act_goto.isEnabled()
    before = QApplication.clipboard().text()
    w.act_copy.trigger()  # 无选区 → copy_selection 为空,不扰动剪贴板
    assert QApplication.clipboard().text() == before


def test_hex_session_find_goto_only_gate(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    s = mw.HexSession(mw.view_colors("light"), {"l": "a.bin", "r": "b.bin"})
    w._add_session(s)
    qapp.processEvents()
    for attr in ("act_undo", "act_redo", "act_cut", "act_copy", "act_paste",
                 "act_select_all"):
        assert not getattr(w, attr).isEnabled()
    assert w.act_find.isEnabled() and w.act_goto.isEnabled()


def test_goto_rich_view_scroll(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    s = _rich_session(tmp_path)
    w._add_session(s)
    s.text_view.set_result(compare(LEFT, RIGHT, BUILT_IN["default"]))
    qapp.processEvents()
    monkeypatch.setattr(
        mw.QInputDialog, "getInt", staticmethod(lambda *a, **k: (2, True)))
    w.act_goto.trigger()
    assert s.text_view.left.verticalScrollBar().value() == 1


def test_goto_editor_line_start(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    s = _editor_session()
    w._add_session(s)
    qapp.processEvents()
    monkeypatch.setattr(
        mw.QInputDialog, "getInt", staticmethod(lambda *a, **k: (2, True)))
    w.act_goto.trigger()
    assert s.editor_view.focused_editor().textCursor().blockNumber() == 1


def test_home_gates_all_disabled(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    qapp.processEvents()
    for attr in ("act_undo", "act_redo", "act_cut", "act_copy", "act_paste",
                 "act_select_all", "act_find", "act_replace", "act_goto"):
        assert not getattr(w, attr).isEnabled()
