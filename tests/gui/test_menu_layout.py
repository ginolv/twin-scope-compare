"""主窗口菜单细化(五期):六菜单结构、快捷键迁移、同步挂工具菜单。

随实施步骤逐步扩展断言(编辑路由/显示开关/交换窗格/窗口与帮助菜单各步追加)。
"""
from __future__ import annotations

from tests.gui.helpers import make_mw


def _menus(w) -> dict[str, object]:
    return {a.menu().title(): a.menu() for a in w.menuBar().actions()}


def test_menu_bar_order_and_skeleton(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    titles = [a.menu().title() for a in w.menuBar().actions()]
    assert titles == ["文件(&F)", "编辑(&E)", "视图(&V)", "工具(&T)", "窗口(&W)", "帮助(&H)"]


def test_file_menu_quit_with_shortcut_no_options(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    m_file = _menus(w)["文件(&F)"]
    labels = [act.text() for act in m_file.actions()]
    assert "退出" in labels and "选项…" not in labels
    quit_act = next(act for act in m_file.actions() if act.text() == "退出")
    assert quit_act.shortcut().toString() == "Ctrl+Q"


def test_edit_menu_find_replace_options(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    m_edit = _menus(w)["编辑(&E)"]
    labels = [act.text() for act in m_edit.actions()]
    assert labels == [
        "撤销", "重作", "", "剪切", "复制", "粘贴", "", "全选", "",
        "查找…", "替换…", "转到…", "", "选项…",
    ]  # "" = 分隔符
    expect = {
        "act_undo": "Ctrl+Z", "act_redo": "Ctrl+Y",
        "act_cut": "Ctrl+X", "act_copy": "Ctrl+C", "act_paste": "Ctrl+V",
        "act_select_all": "Ctrl+A",
        "act_find": "Ctrl+F", "act_replace": "Ctrl+H", "act_goto": "Ctrl+G",
        "act_opts": "Ctrl+,",
    }
    for attr, seq in expect.items():
        assert getattr(w, attr).shortcut().toString() == seq
    assert not w.act_find.isEnabled() and not w.act_replace.isEnabled()  # 首页禁用


def test_view_menu_no_find_no_sync(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    labels = [act.text() for act in _menus(w)["视图(&V)"].actions()]
    assert "查找…" not in labels and "同步" not in labels
    # 既有结构保留:分组/过滤子菜单、主题/工具栏样式
    for keep in ("分组", "过滤", "主题", "工具栏样式", "重新加载单侧"):
        assert keep in labels


def test_sync_submenu_under_tools(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    m_tools = _menus(w)["工具(&T)"]
    subs = [act.text() for act in m_tools.actions()]
    assert subs == ["同步"]
    assert w._sync_menu.title() == "同步"
    assert len(w._sync_actions) == 8  # 四动作×双方向
    assert all(not act.isEnabled() for act in w._sync_actions.values())  # 首页禁用
