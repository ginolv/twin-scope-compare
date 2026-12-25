"""首页卡片背景不透明度(QSS rgba 三态;默认 75%,选项外观页可调,主题切换重算)。"""
from PySide6.QtGui import QPalette

from twinscope.gui import main_window as mw
from twinscope.gui.home import HomeWidget
from twinscope.gui.options_dialog import OPTION_DEFAULTS, OptionsDialog


def _card_qss(w: HomeWidget) -> str:
    return w.btn_folder_card.styleSheet()


def test_default_75_and_three_states(qapp):
    w = HomeWidget()
    w.set_card_opacity(75)
    qss = _card_qss(w)
    assert ",0.75)" in qss
    for state in (":hover", ":pressed"):
        assert f"QPushButton{state}" in qss  # 三态显式定义(背景不致失效)


def test_opacity_clamped(qapp):
    w = HomeWidget()
    w.set_card_opacity(150)
    assert ",1.00)" in _card_qss(w)
    w.set_card_opacity(-5)
    assert ",0.00)" in _card_qss(w)


def test_apply_options_broadcasts_opacity(qapp, monkeypatch):
    from tests.gui.helpers import make_mw

    w = make_mw(qapp, monkeypatch)
    assert ",0.75)" in _card_qss(w.home)  # 启动默认
    w._apply_options({"appearance/home_card_opacity": 50})
    assert ",0.50)" in _card_qss(w.home)


def _derive(win):
    """镜像 home._card_qss 的对比色派生(浅背景压暗 / 深背景提亮)。"""
    return win.lighter(145) if win.lightness() < 128 else win.darker(108)


def test_theme_switch_recomputes_qss(qapp, monkeypatch):
    from tests.gui.helpers import make_mw

    w = make_mw(qapp, monkeypatch)
    w._set_theme("monokai")
    c = _derive(qapp.palette().color(QPalette.ColorRole.Window))
    assert f"rgba({c.red()},{c.green()},{c.blue()}," in _card_qss(w.home)


def test_card_contrasts_blank_background(qapp):
    # 用户报告回归:卡片色曾取 Button(== Window,与空白背景同色,透明后消失)。
    # 派生卡色与背景的亮度差经 75% 透明混合后仍须可辨。
    from twinscope.gui.theme import apply_theme

    w = HomeWidget()
    for name in ("light", "monokai"):  # 覆盖浅/深两分支
        apply_theme(qapp, name)
        w.set_card_opacity(75)
        win = qapp.palette().color(QPalette.ColorRole.Window)
        c = _derive(win)
        assert abs(c.lightness() - win.lightness()) * 0.75 >= 8, name


def test_recent_buttons_paneled(qapp, monkeypatch):
    # 用户报告回归:最近会话列表曾是裸 flat 按钮(text-align:left 无背景),未随
    # 主题/透明度适配;现与主卡同款半透明面板。
    from tests.gui.helpers import make_mw

    w = make_mw(qapp, monkeypatch)
    w.home.set_recent_sessions([{"kind": "text", "l": "/a.txt", "r": "/b.txt"}])
    btns = w.home._recent_btns
    assert btns
    qss = btns[0].styleSheet()
    assert ",0.75)" in qss and "text-align:left" in qss
    w._apply_options({"appearance/home_card_opacity": 50})
    assert ",0.50)" in btns[0].styleSheet()  # 透明度广播覆盖最近列表


def test_options_dialog_spin(qapp):
    opts = dict(OPTION_DEFAULTS)
    dlg = OptionsDialog(opts)
    spin = dlg.spin_card_opacity
    assert (spin.minimum(), spin.maximum(), spin.value()) == (25, 100, 75)
    spin.setValue(90)  # 控件 → _options(set_option 不回写控件,单向)
    assert dlg._options["appearance/home_card_opacity"] == 90
    assert mw.OPTION_DEFAULTS["appearance/home_card_opacity"] == 75
