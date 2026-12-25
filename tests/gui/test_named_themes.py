"""具名主题(VSCode 移植):注册表完整性 / resolve 透传 / 身份反查 / QPalette /
语法高亮具名配色 / 覆盖层组合 / 主题菜单与选项对话框接线。"""
from PySide6.QtGui import QColor

from twinscope.gui import main_window as mw
from twinscope.gui.highlight_palette import _NAMED, highlight_palette
from twinscope.gui.theme import (
    THEME_LABELS,
    THEMES,
    apply_theme,
    resolve,
    theme_name_of,
    view_colors,
)

_NAMED_SET = tuple(THEMES[3:])  # 9 个具名主题


def test_themes_registry_complete_and_distinct():
    assert len(THEMES) == 12 and len(set(THEMES)) == 12
    assert set(THEME_LABELS) == set(THEMES)
    singles = [view_colors(n) for n in _NAMED_SET]
    assert len({id(c) for c in singles}) == len(singles)  # 各自单例,互不串扰
    for n, c in zip(_NAMED_SET, singles):
        assert theme_name_of(c) == n  # 身份反查还原主题名
    assert theme_name_of(view_colors("light")) == "light"
    assert theme_name_of(view_colors("dark")) == "dark"


def test_resolve_passthrough_named_fallback_unknown(qapp):
    for n in _NAMED_SET:
        assert resolve(n) == n
    assert resolve("light") == "light" and resolve("dark") == "dark"
    assert resolve("system") == "light"  # offscreen 窗口亮色
    assert resolve("garbage-name") == "light"  # 脏配置值 → 系统检测兜底


def test_apply_theme_named_palettes(qapp):
    expect = {"monokai": "#1e1f1c", "solarized-light": "#EEE8D5",
              "abyss": "#060621", "red": "#330000"}
    for n, window in expect.items():
        apply_theme(qapp, n)
        assert qapp.palette().color(QPalette_window()) == QColor(window), n
    apply_theme(qapp, "system")  # 回系统:不崩即可(标准色板)
    assert qapp.palette() == qapp.style().standardPalette()


def QPalette_window():
    from PySide6.QtGui import QPalette

    return QPalette.ColorRole.Window


def test_highlight_named_registry_parity():
    assert set(_NAMED) == set(_NAMED_SET)  # 与 theme.THEMES 具名段对齐
    cats = {"keyword", "string", "comment", "number", "name", "operator",
            "builtin", "decorator", "definition"}
    for n, pal in _NAMED.items():
        assert set(pal) == cats, n
    assert highlight_palette("monokai")["keyword"] == "#F92672"
    assert highlight_palette("monokai") is not _NAMED["monokai"]  # 拷贝,改不坏源
    assert highlight_palette("light")["keyword"] == "#0033b3"  # 既有明/暗不变
    assert highlight_palette("unknown")["name"] == "#1e1e1e"


def test_view_colors_syntax_route_named(qapp):
    # 视图链路全真:colors → theme_name_of → highlight_palette
    pal = highlight_palette(theme_name_of(view_colors("quietlight")))
    assert pal["string"] == "#448C27" and pal["comment"] == "#AAAAAA"


def test_override_on_named_theme(qapp):
    mw._settings().setValue("appearance/color/bg", "#010203")
    c = view_colors("monokai")
    assert theme_name_of(c) == "monokai"  # 覆盖实例反查仍为具名主题
    assert c.bg == "#010203"
    assert c.fg == view_colors("monokai").fg  # 未覆盖角色保持该主题默认
    mw._settings().remove("appearance/color/bg")
    assert view_colors("monokai").bg == "#272822"  # 清除 → 回纯单例


def _view_menu(w):
    for a in w.menuBar().actions():
        if a.text().startswith("视图"):
            for sub in a.menu().actions():
                if sub.text() == "主题":
                    return sub.menu()
    raise AssertionError("视图菜单缺「主题」子菜单")


def test_theme_menu_lists_all_themes(qapp, monkeypatch):
    from tests.gui.helpers import make_mw

    w = make_mw(qapp, monkeypatch)
    acts = _view_menu(w).actions()
    assert [a.text() for a in acts] == [THEME_LABELS[n] for n in THEMES]
    assert all(a.isCheckable() for a in acts)
    assert acts[0].isChecked()  # system 默认勾选


def test_theme_menu_switch_persists_and_recolors(qapp, monkeypatch, tmp_path):
    from tests.gui.helpers import make_mw

    w = make_mw(qapp, monkeypatch)
    acts = _view_menu(w).actions()
    acts[THEMES.index("monokai")].trigger()
    assert w._theme == "monokai"
    assert mw._settings().value("theme") == "monokai"
    assert theme_name_of(w._colors) == "monokai"
    checked = [a for a in _view_menu(w).actions() if a.isChecked()]
    assert len(checked) == 1 and checked[0].text() == "Monokai"


def test_startup_restores_named_theme(qapp, monkeypatch, tmp_path):
    from tests.gui.helpers import make_mw

    mw._settings().setValue("theme", "solarized-dark")
    w = make_mw(qapp, monkeypatch)
    assert w._theme == "solarized-dark"
    assert theme_name_of(w._colors) == "solarized-dark"
    assert qapp.palette().color(QPalette_window()) == QColor("#00212B")


def test_options_dialog_theme_combo_named(qapp):
    from twinscope.gui.options_dialog import OPTION_DEFAULTS, OptionsDialog

    opts = dict(OPTION_DEFAULTS)
    opts["appearance/theme"] = "quietlight"
    dlg = OptionsDialog(opts)  # 初始化即按 findData 定位具名主题
    assert dlg.cmb_theme.count() == len(THEMES)
    assert dlg.cmb_theme.itemText(THEMES.index("quietlight")) == "Quiet Light"
    assert dlg.cmb_theme.currentData() == "quietlight"
    dlg.cmb_theme.setCurrentIndex(dlg.cmb_theme.findData("monokai"))
    assert dlg.cmb_theme.currentData() == "monokai"


def test_options_preview_applies_named_theme(qapp):
    from twinscope.gui import main_window as mw2
    from twinscope.gui.options_dialog import OPTION_DEFAULTS, OptionsDialog

    w = mw2.MainWindow()
    dlg = OptionsDialog(dict(OPTION_DEFAULTS), on_preview=w._apply_options)
    dlg.set_option("appearance/theme", "kimbie-dark")
    assert w._theme == "kimbie-dark"  # 即时预览
    assert theme_name_of(w._colors) == "kimbie-dark"
