"""窗口菜单(五期菜单细化 Step 5):标签生命周期与循环切换。

覆盖:菜单结构与快捷键、门控随标签数、_cycle_tab 环绕、关闭当前/全部关闭
(脏标签确认取消 → 中断后续)。
"""
from __future__ import annotations

from PySide6.QtTest import QTest

from twinscope.gui.session import SideSource, TextCompareSession
from twinscope.gui.theme import view_colors
from tests.gui.helpers import make_mw


def _editor_session() -> TextCompareSession:
    return TextCompareSession(
        view_colors("light"), SideSource.clipboard("aa\n"), SideSource.clipboard("bb\n"),
    )


def test_window_menu_structure_and_shortcuts(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    m_window = w.menuBar().actions()[4].menu()
    assert m_window.title() == "窗口(&W)"
    labels = [act.text() for act in m_window.actions()]
    assert labels == ["关闭标签", "全部关闭", "", "下一个标签", "上一个标签"]
    assert w.act_close_tab.shortcut().toString() == "Ctrl+W"
    assert w.act_next_tab.shortcut().toString() == "Ctrl+Tab"
    assert w.act_prev_tab.shortcut().toString() == "Ctrl+Shift+Tab"


def test_window_menu_gates_follow_tab_count(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    qapp.processEvents()
    assert not w.act_close_tab.isEnabled() and not w.act_close_all.isEnabled()
    assert not w.act_next_tab.isEnabled() and not w.act_prev_tab.isEnabled()  # 首页
    w._add_session(_editor_session())
    qapp.processEvents()
    assert w.act_close_tab.isEnabled() and w.act_close_all.isEnabled()
    assert not w.act_next_tab.isEnabled() and not w.act_prev_tab.isEnabled()  # 单标签
    w._add_session(_editor_session())
    qapp.processEvents()
    assert w.act_next_tab.isEnabled() and w.act_prev_tab.isEnabled()


def test_cycle_tab_wraps_around(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    for _ in range(3):
        w._add_session(_editor_session())
    qapp.processEvents()
    w.tabs.setCurrentIndex(0)
    w._cycle_tab(-1)
    assert w.tabs.currentIndex() == 2, "向前环绕到最后一个"
    w._cycle_tab(1)
    assert w.tabs.currentIndex() == 0, "向后环绕回第一个"
    w._cycle_tab(1)
    assert w.tabs.currentIndex() == 1


def test_close_current_tab_with_dirty_confirm(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    s = _editor_session()
    w._add_session(_editor_session())
    w._add_session(s)  # dirty 放最后 = 关闭动作作用的当前标签
    qapp.processEvents()
    s.set_view_mode("editing")  # browse 恒干净;editing 会重建视图
    QTest.keyClicks(s.editor_view.left_edit, "X")  # 造脏
    monkeypatch.setattr(
        type(w), "_confirm_discard", lambda self, session: False)  # 用户取消
    w.act_close_tab.trigger()
    assert w.tabs.count() == 2, "脏标签确认取消 → 不关闭"
    monkeypatch.setattr(
        type(w), "_confirm_discard", lambda self, session: True)  # 放弃修改
    w.act_close_tab.trigger()
    qapp.processEvents()
    assert w.tabs.count() == 1


def test_close_all_tabs_stops_on_cancel(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    dirty = _editor_session()
    w._add_session(_editor_session())
    w._add_session(dirty)
    w._add_session(_editor_session())
    qapp.processEvents()
    dirty.set_view_mode("editing")  # browse 恒干净;editing 会重建视图
    QTest.keyClicks(dirty.editor_view.left_edit, "X")
    monkeypatch.setattr(
        type(w), "_confirm_discard", lambda self, session: False)  # 取消即中断
    w.act_close_all.trigger()
    qapp.processEvents()
    assert w.tabs.count() == 2, "倒序关闭遇脏取消 → 中断,更早标签保留"
    monkeypatch.setattr(
        type(w), "_confirm_discard", lambda self, session: True)
    w.act_close_all.trigger()
    qapp.processEvents()
    assert w.tabs.count() == 0
    assert w.stack.currentWidget() is w.home
