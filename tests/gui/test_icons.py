"""程序化图标(用户报告:工具栏/卡片未添加图标支持):绘制非空/动作接线/主题刷新。"""
from PySide6.QtGui import QIcon

from twinscope.gui import icons
from twinscope.gui.home import HomeWidget
from twinscope.gui.session import SessionKind, SideSource
from tests.gui.helpers import make_mw, two_files


def _has_ink(icon: QIcon, size: int = 32) -> bool:
    """pixmap 存在非透明像素(真的画了东西)。"""
    img = icon.pixmap(size, size).toImage()
    return any(img.pixelColor(x, y).alpha() > 40
               for x in range(0, size, 2) for y in range(0, size, 2))


def test_all_action_icons_draw_ink(qapp):
    for key in icons.ACTION_KEYS:
        ic = icons.action_icon(key)
        assert not ic.isNull()
        assert _has_ink(ic), f"动作图标 {key} 画布为空"


def test_all_card_icons_draw_ink(qapp):
    for key in icons.CARD_KEYS:
        ic = icons.card_icon(key)
        assert not ic.isNull()
        assert _has_ink(ic), f"卡片图标 {key} 画布为空"


def test_toolbar_actions_have_icons(qapp, tmp_path, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    acts = [w.act_home, w.act_compare, w.act_edit, w.act_save, w.act_copy_lr,
            w.act_copy_rl, w.act_prev_diff, w.act_next_diff,
            w.act_expand_all, w.act_collapse_all, w.act_reload]
    assert all(not a.icon().isNull() for a in acts), "工具栏动作须全部有图标"


def test_icons_are_colorful(qapp):
    """用户要求「颜色鲜艳」:图标画布含高饱和度像素(非灰黑单色简笔)。"""
    for key in ("save", "compare", "new"):
        img = icons.action_icon(key).pixmap(32, 32).toImage()
        sat = [img.pixelColor(x, y).saturationF()
               for x in range(0, 32, 2) for y in range(0, 32, 2)
               if img.pixelColor(x, y).alpha() > 40]
        assert sat and max(sat) > 0.3, f"图标 {key} 应含鲜艳色"
    for key in ("folder", "hex"):
        img = icons.card_icon(key).pixmap(48, 48).toImage()
        sat = [img.pixelColor(x, y).saturationF()
               for x in range(0, 48, 3) for y in range(0, 48, 3)
               if img.pixelColor(x, y).alpha() > 40]
        assert sat and max(sat) > 0.35, f"卡片 {key} 渐变底应鲜艳"


def test_home_cards_have_icons(qapp):
    h = HomeWidget()
    h.refresh_icons()
    for key, b in h._cards.items():
        assert not b.icon().isNull(), f"卡片 {key} 须有图标"


def test_new_session_menu_items_have_icons(qapp, tmp_path, monkeypatch):
    """用户报告:菜单也需要图标——新建会话子菜单 7 项 = 卡片同源图标。"""
    w = make_mw(qapp, monkeypatch)
    m_file = w.menuBar().actions()[0].menu()
    m_new = next(a for a in m_file.actions() if a.menu() is not None).menu()
    icons = [a.icon() for a in m_new.actions()]
    assert len(icons) == 7
    assert all(not ic.isNull() for ic in icons), "新建会话菜单项须全部有图标"


def test_toolbar_new_keeps_sessions_and_pops_menu(qapp, tmp_path, monkeypatch):
    """BUG 修复:有会话时工具栏「新建」弹菜单,不切首页(会话全部保留可达)。"""
    w = make_mw(qapp, monkeypatch)
    a, b = two_files(tmp_path)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    w._create_text_session(SideSource.clipboard("x\n"), SideSource.clipboard("y\n"),
                           kind=SessionKind.TEXT_COMPARE)
    assert w.stack.currentWidget() is w.tabs
    caps: list = []
    monkeypatch.setattr(w, "_show_new_menu", lambda menu: caps.append(menu))
    w.act_home.trigger()
    assert len(caps) == 1 and caps[0] is w.m_new, "新建按钮应弹出新建会话菜单"
    assert len(w._sessions) == 2, "会话零丢失"
    assert w.stack.currentWidget() is w.tabs, "不切首页(标签保持可见可达)"
