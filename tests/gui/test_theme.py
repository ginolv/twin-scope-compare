from PySide6.QtGui import QPalette

from twinscope.gui.theme import apply_theme, resolve, view_colors


def test_apply_dark(qapp):
    apply_theme(qapp, "dark")
    assert qapp.palette().color(QPalette.ColorRole.Window).lightness() < 128
    assert resolve("dark") == "dark"
    assert view_colors("dark").bg == "#1e1e1e"


def test_apply_light_and_system(qapp):
    apply_theme(qapp, "light")
    assert resolve("system") == "light"
    assert view_colors("system").bg == "#ffffff"
    assert view_colors("light").lineno != view_colors("dark").lineno


def test_view_colors_fields():
    c = view_colors("dark")
    for f in ("bg", "fg", "lineno", "sel", "hunk_left", "hunk_right",
              "hunk_both", "inline_left", "inline_right", "gutter_bg"):
        assert getattr(c, f).startswith("#")
