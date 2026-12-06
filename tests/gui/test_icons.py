"""程序化图标(用户报告:工具栏/卡片未添加图标支持):绘制非空/动作接线/主题刷新。"""
from PySide6.QtGui import QIcon

from twinscope.gui import icons
from twinscope.gui.home import HomeWidget
from tests.gui.helpers import make_mw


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


def test_theme_switch_repaints_icons(qapp, tmp_path, monkeypatch):
    """主题切换重建图标:明暗两套取 palette 文字色,像素应不同。"""
    w = make_mw(qapp, monkeypatch)
    before = w.act_compare.icon().pixmap(32, 32).toImage()
    w._set_theme("dark")
    after = w.act_compare.icon().pixmap(32, 32).toImage()
    assert before != after, "主题切换后图标应重绘(颜色随主题)"
    w._set_theme("light")


def test_home_cards_have_icons(qapp):
    h = HomeWidget()
    h.refresh_icons()
    for key, b in h._cards.items():
        assert not b.icon().isNull(), f"卡片 {key} 须有图标"
