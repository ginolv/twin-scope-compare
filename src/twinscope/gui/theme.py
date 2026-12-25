"""明暗/具名主题:QPalette + 自绘视图配色(spec §5.4;四期 FR-14-08 角色化 + 覆盖应用层)。

角色即持久化键(``appearance/color/<role>``,稳定英文 snake_case,不分主题):
覆盖经 color_override 读出、view_colors 用 dataclasses.replace 套到 resolved 主题
对应角色上;无覆盖时 view_colors 原样返回模块单例(身份不变,theme_name_of 的
身份反查路径不受影响)。

具名主题(参照 VSCode 内置主题移植色值):system/light/dark 之外,resolve 对
注册表内名字透传自身;差异染色族 VSCode 无 1:1 角色,按各主题色系派生(色调
取自该主题 token 色,alpha 合成到 bg 上)。语法高亮配色见 highlight_palette
的同名注册表(键集与本模块 THEMES 对齐,测试钉死)。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, fields, replace

from PySide6.QtGui import QColor, QPalette

THEMES = ("system", "light", "dark", "solarized-light", "solarized-dark",
          "tomorrow-night-blue", "monokai", "kimbie-dark", "quietlight",
          "abyss", "monokai-dimmed", "red")

THEME_LABELS = {
    "system": "跟随系统", "light": "浅色", "dark": "深色",
    "solarized-light": "Solarized Light", "solarized-dark": "Solarized Dark",
    "tomorrow-night-blue": "Tomorrow Night Blue", "monokai": "Monokai",
    "kimbie-dark": "Kimbie Dark", "quietlight": "Quiet Light",
    "abyss": "Abyss", "monokai-dimmed": "Monokai Dimmed", "red": "Red",
}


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
    # 以下为四期 T4 新增角色(默认值 = 明主题值;既有 10 字段按名构造不受影响)
    moved: str = "#bcd8f5"  # 移动块染色(四期 §3;BC 蓝,T1 引擎标记/T7 接线)
    folder_status_different: str = "#c62828"  # folder_view 结果列状态前景(盘点 T4)
    folder_status_left_only: str = "#1565c0"
    folder_status_right_only: str = "#6a1b9a"
    folder_status_error: str = "#ef6c00"
    folder_aggregate: str = "#b8860b"  # 目录聚合「含差异」前景
    image_diff_box: str = "#ff0000"  # 图片差异像素叠色(image_view 三处 (255,0,0,255) 迁移)
    hex_diff_fg: str = "#b3261e"  # hex 差异字节强调前景(hex_view _DIFF_FG 迁移)


_LIGHT = ViewColors(
    bg="#ffffff", fg="#1e1e1e", lineno="#9e9e9e", sel="#cfe3fb",
    hunk_left="#fdecec", hunk_right="#e9f7ec", hunk_both="#fff8e1",
    inline_left="#f6c8c4", inline_right="#bce3c3", gutter_bg="#f0f0f0",
    moved="#bcd8f5",
    folder_status_different="#c62828", folder_status_left_only="#1565c0",
    folder_status_right_only="#6a1b9a", folder_status_error="#ef6c00",
    folder_aggregate="#b8860b", image_diff_box="#ff0000", hex_diff_fg="#b3261e",
)
_DARK = ViewColors(
    bg="#1e1e1e", fg="#d4d4d4", lineno="#6e6e6e", sel="#31465f",
    hunk_left="#40282a", hunk_right="#263d2c", hunk_both="#3d3a22",
    inline_left="#5d3336", inline_right="#33553c", gutter_bg="#262626",
    moved="#2d4a6b",
    folder_status_different="#c62828", folder_status_left_only="#1565c0",
    folder_status_right_only="#6a1b9a", folder_status_error="#ef6c00",
    folder_aggregate="#b8860b", image_diff_box="#ff0000", hex_diff_fg="#f28b82",
)

# 覆盖实例 → resolved 主题名(theme_name_of 反查;frozen dataclass 值相等即同键,
# 组合数有限,无需淘汰)。无覆盖时不产生实例、不进表。
_OVERRIDE_THEME: dict[ViewColors, str] = {}

# ---- 具名主题(参照 VSCode 内置主题;差异染色按主题色系 alpha 合成派生) ----

_SOLARIZED_LIGHT = ViewColors(
    bg="#FDF6E3", fg="#657B83", lineno="#93A1A1", sel="#EEE8D5",
    hunk_left="#F9DDCC", hunk_right="#EDEAC5", hunk_both="#F4E8C5",
    inline_left="#F3BBAD", inline_right="#D9DA9F", gutter_bg="#F3EEDC",
    moved="#CEDEDF", hex_diff_fg="#b3261e",
)
_SOLARIZED_DARK = ViewColors(
    bg="#002B36", fg="#839496", lineno="#586E75", sel="#274642",
    hunk_left="#422D34", hunk_right="#284C26", hunk_both="#364726",
    inline_left="#792F32", inline_right="#496818", gutter_bg="#07303B",
    moved="#0F5174", hex_diff_fg="#f28b82",
)
_TOMORROW_NIGHT_BLUE = ViewColors(
    bg="#002451", fg="#ffffff", lineno="#476182", sel="#003f8e",
    hunk_left="#4C486A", hunk_right="#2E5667", hunk_both="#404E56",
    inline_left="#8C677F", inline_right="#548079", gutter_bg="#0D2F5A",
    moved="#41648E", hex_diff_fg="#f28b82",
)
_MONOKAI = ViewColors(
    bg="#272822", fg="#f8f8f2", lineno="#90908a", sel="#575A5A",
    hunk_left="#552834", hunk_right="#39471C", hunk_both="#44432E",
    inline_left="#762740", inline_right="#425619", gutter_bg="#2F302A",
    moved="#375455", hex_diff_fg="#f28b82",
)
_KIMBIE_DARK = ViewColors(
    bg="#221a0f", fg="#d3af86", lineno="#69563F", sel="#63492E",
    hunk_left="#5A2325", hunk_right="#414121", hunk_both="#4D3416",
    inline_left="#882B37", inline_right="#5A612F", gutter_bg="#2B2115",
    moved="#464F47", hex_diff_fg="#f28b82",
)
_QUIETLIGHT = ViewColors(
    bg="#F5F5F5", fg="#333333", lineno="#6D705B", sel="#C9D0D9",
    hunk_left="#EFDDD9", hunk_right="#DEE7DA", hunk_both="#EAE3DC",
    inline_left="#E7BEB5", inline_right="#C0D6B7", gutter_bg="#EBEBEB",
    moved="#D3D9EC", hex_diff_fg="#b3261e",
)
_ABYSS = ViewColors(
    bg="#000c18", fg="#6688cc", lineno="#406385", sel="#770811",
    hunk_left="#491F30", hunk_right="#10393E", hunk_both="#1A2328",
    inline_left="#67263A", inline_right="#1D5E5C", gutter_bg="#061323",
    moved="#0C3169", hex_diff_fg="#f28b82",
)
_MONOKAI_DIMMED = ViewColors(
    bg="#1e1e1e", fg="#C5C8C6", lineno="#6f6f6f", sel="#424448",
    hunk_left="#532423", hunk_right="#1F403D", hunk_both="#41271C",
    inline_left="#862927", inline_right="#205D57", gutter_bg="#262626",
    moved="#323E4B", hex_diff_fg="#f28b82",
)
_RED = ViewColors(
    bg="#390000", fg="#F8F8F8", lineno="#A23F3F", sel="#750000",
    hunk_left="#662626", hunk_right="#3B2F11", hunk_both="#511C0C",
    inline_left="#924C4C", inline_right="#3D541F", gutter_bg="#410A0A",
    moved="#6A2613", hex_diff_fg="#f28b82",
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


@dataclass(frozen=True)
class _ThemeDef:
    colors: ViewColors
    palette: Callable[[], QPalette]


# 注册表:主题名 → 配色单例 + QPalette 工厂;light/dark 的单例即模块级 _LIGHT/_DARK
# (身份语义被 theme_name_of 身份反查与既有测试依赖,不可换实例)。
_REGISTRY: dict[str, _ThemeDef] = {
    "light": _ThemeDef(_LIGHT, _LIGHT_PAL),
    "dark": _ThemeDef(_DARK, _DARK_PAL),
    "solarized-light": _ThemeDef(
        _SOLARIZED_LIGHT,
        lambda: _palette("#EEE8D5", "#FDF6E3", "#657B83", "#268BD2", "#FDF6E3")),
    "solarized-dark": _ThemeDef(
        _SOLARIZED_DARK,
        lambda: _palette("#00212B", "#002B36", "#839496", "#2AA198", "#002B36")),
    "tomorrow-night-blue": _ThemeDef(
        _TOMORROW_NIGHT_BLUE,
        lambda: _palette("#001c40", "#002451", "#ffffff", "#54769F", "#ffffff")),
    "monokai": _ThemeDef(
        _MONOKAI,
        lambda: _palette("#1e1f1c", "#272822", "#f8f8f2", "#75715E", "#f8f8f2")),
    "kimbie-dark": _ThemeDef(
        _KIMBIE_DARK,
        lambda: _palette("#362712", "#221a0f", "#d3af86", "#84613d", "#ffffff")),
    "quietlight": _ThemeDef(
        _QUIETLIGHT,
        lambda: _palette("#F2F2F2", "#F5F5F5", "#333333", "#9769dc", "#ffffff")),
    "abyss": _ThemeDef(
        _ABYSS,
        lambda: _palette("#060621", "#000c18", "#6688cc", "#596F99", "#ffffff")),
    "monokai-dimmed": _ThemeDef(
        _MONOKAI_DIMMED,
        lambda: _palette("#272727", "#1e1e1e", "#C5C8C6", "#3655b5", "#ffffff")),
    "red": _ThemeDef(
        _RED,
        lambda: _palette("#330000", "#390000", "#F8F8F8", "#ff6262", "#390000")),
}


def apply_theme(app, name: str) -> None:
    if name in _REGISTRY:
        app.setPalette(_REGISTRY[name].palette())
    else:
        app.setPalette(app.style().standardPalette())


def resolve(name: str) -> str:
    if name in _REGISTRY:
        return name
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return "light"
    return "dark" if app.palette().color(QPalette.ColorRole.Window).lightness() < 128 else "light"


def base_colors(name: str) -> ViewColors:
    """无覆盖的主题基础色板(模块单例,身份稳定)。

    与 view_colors 的差别:不读 QSettings 覆盖。供写侧 UI(T5 取色对话框)作
    「恢复默认」的目标值——defaults 必须是纯净主题值,否则对话框打开时既有覆盖
    会被烤进 defaults,重置后编辑框/色块仍显示旧覆盖值而非主题默认。
    """
    return _REGISTRY[resolve(name)].colors


def color_override(role: str) -> str | None:
    """读单角色覆盖色(QSettings ``appearance/color/<role>``;经 _settings 统一漏斗)。

    空/空白/未设 = 无覆盖,返回 None(= 跟随主题默认);写侧为选项对话框(T5),
    读侧即本函数 + view_colors 应用。**读侧不做颜色格式校验**——格式校验归写侧
    (选项对话框 QColorDialog + 十六进制输入校验),垃圾值行为未定义。
    """
    from .main_window import _settings  # 懒导入:漏斗含测试隔离点,避免环导入

    v = _settings().value(f"appearance/color/{role}")
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def set_color_override(role: str, value: str | None) -> None:
    """写/清单角色覆盖色(四期 T5 写侧;读侧即 color_override + view_colors 应用)。

    与 color_override 同经 ``mw._settings`` 统一漏斗(懒导入防环导入,测试隔离与
    TWINSCOPE_SETTINGS_DIR 改道免费获得);``None``/空白 = 删键 = 恢复主题默认。
    **格式校验归调用方**(取色对话框 QColorDialog + 十六进制输入 QColor.isValid),
    本函数不校验色值——与读侧「不校验」对称,垃圾值仍不入盘是写侧职责。
    """
    from .main_window import _settings  # 懒导入:同 color_override

    s = _settings()
    key = f"appearance/color/{role}"
    if value is None or not str(value).strip():
        s.remove(key)
    else:
        s.setValue(key, str(value).strip())


def view_colors(name: str) -> ViewColors:
    base = _REGISTRY[resolve(name)].colors
    overrides = {f.name: c for f in fields(ViewColors) if (c := color_override(f.name))}
    if not overrides:
        return base  # 无覆盖:原单例(身份与值均不变,既有测试/消费方零扰动)
    inst = replace(base, **overrides)
    # 已知边界(评审 Minor):登记表按键(实例)值相等即同键覆写——两个主题全部
    # 差异角色覆盖为同一值时,后建主题的等值实例会使 theme_name_of 反查翻转至
    # 后建主题;影响仅限陈旧视图的语法高亮配色,极端触发条件,如实声明不做防护。
    _OVERRIDE_THEME[inst] = resolve(name)
    return inst


def theme_name_of(colors: ViewColors) -> str:
    """由 ViewColors 反查 resolved 主题名;无记录的自建实例按 light 处理。

    DiffTextView/TextEditorView 只持有 ViewColors 而无主题名(Task 2 语法配色需要):
    无覆盖 → view_colors() 返回模块级单例,按注册表逐一身份比较还原(值相等但
    身份不同的主题单例互不串扰);有覆盖 → replace 实例身份必不等单例,按
    view_colors 登记于 _OVERRIDE_THEME 的主题名反查(四期 T4)。
    """
    for name, th in _REGISTRY.items():
        if colors is th.colors:
            return name
    return _OVERRIDE_THEME.get(colors, "light")


def text_fits(bg: str) -> str:
    """覆盖背景色上的文字自适应:亮度 ≥128 取深字,否则浅字(PRD AC-14-08)。

    色值沿两主题 fg 默认(深 "#1e1e1e"/浅 "#d4d4d4"),阈值与 resolve() 的 128 一致。
    """
    return "#1e1e1e" if QColor(bg).lightness() >= 128 else "#d4d4d4"
