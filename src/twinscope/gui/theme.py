"""明暗主题:QPalette + 自绘视图配色(spec §5.4,精简版)。"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor, QPalette

THEMES = ("system", "light", "dark")


@dataclass(frozen=True)
class ViewColors:
    bg: str
    fg: str
    lineno: str
    sel: str
    hunk_left: str
    hunk_right: str
    hunk_both: str
    inline_left: str
    inline_right: str
    gutter_bg: str


_LIGHT = ViewColors(
    bg="#ffffff", fg="#1e1e1e", lineno="#9e9e9e", sel="#cfe3fb",
    hunk_left="#fdecec", hunk_right="#e9f7ec", hunk_both="#fff8e1",
    inline_left="#f6c8c4", inline_right="#bce3c3", gutter_bg="#f0f0f0",
)
_DARK = ViewColors(
    bg="#1e1e1e", fg="#d4d4d4", lineno="#6e6e6e", sel="#31465f",
    hunk_left="#40282a", hunk_right="#263d2c", hunk_both="#3d3a22",
    inline_left="#5d3336", inline_right="#33553c", gutter_bg="#262626",
)


def _palette(window: str, base: str, text: str, hl: str, hl_text: str) -> QPalette:
    p = QPalette()
    role = QPalette.ColorRole
    p.setColor(role.Window, QColor(window))
    p.setColor(role.WindowText, QColor(text))
    p.setColor(role.Base, QColor(base))
    p.setColor(role.Text, QColor(text))
    p.setColor(role.Button, QColor(window))
    p.setColor(role.ButtonText, QColor(text))
    p.setColor(role.Highlight, QColor(hl))
    p.setColor(role.HighlightedText, QColor(hl_text))
    p.setColor(role.ToolTipBase, QColor(base))
    p.setColor(role.ToolTipText, QColor(text))
    return p


def _LIGHT_PAL():
    return _palette("#f3f3f3", "#ffffff", "#1e1e1e", "#3574f0", "#ffffff")


def _DARK_PAL():
    return _palette("#2b2b2b", "#1e1e1e", "#d4d4d4", "#2f5fb0", "#ffffff")


def apply_theme(app, name: str) -> None:
    if name == "light":
        app.setPalette(_LIGHT_PAL())
    elif name == "dark":
        app.setPalette(_DARK_PAL())
    else:
        app.setPalette(app.style().standardPalette())


def resolve(name: str) -> str:
    if name in ("light", "dark"):
        return name
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return "light"
    return "dark" if app.palette().color(QPalette.ColorRole.Window).lightness() < 128 else "light"


def view_colors(name: str) -> ViewColors:
    return _DARK if resolve(name) == "dark" else _LIGHT


def theme_name_of(colors: ViewColors) -> str:
    """由 ViewColors 反查 resolved 主题名;自建实例(非模块单例)按 light 处理。

    DiffTextView/TextEditorView 只持有 ViewColors 而无主题名(Task 2 语法配色需要);
    view_colors() 返回模块级单例,身份比较即可还原 resolved 名。
    """
    return "dark" if colors is _DARK else "light"
