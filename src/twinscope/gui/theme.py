"""明暗主题:QPalette + 自绘视图配色(spec §5.4;四期 FR-14-08 角色化 + 覆盖应用层)。

角色即持久化键(``appearance/color/<role>``,稳定英文 snake_case,不分主题):
覆盖经 color_override 读出、view_colors 用 dataclasses.replace 套到 resolved 主题
对应角色上;无覆盖时 view_colors 原样返回模块单例(身份不变,theme_name_of 的
身份反查路径不受影响)。
"""
from __future__ import annotations

from dataclasses import dataclass, fields, replace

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


def base_colors(name: str) -> ViewColors:
    """无覆盖的主题基础色板(明/暗模块单例,身份稳定)。

    与 view_colors 的差别:不读 QSettings 覆盖。供写侧 UI(T5 取色对话框)作
    「恢复默认」的目标值——defaults 必须是纯净主题值,否则对话框打开时既有覆盖
    会被烤进 defaults,重置后编辑框/色块仍显示旧覆盖值而非主题默认。
    """
    return _DARK if resolve(name) == "dark" else _LIGHT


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
    base = _DARK if resolve(name) == "dark" else _LIGHT
    overrides = {f.name: c for f in fields(ViewColors) if (c := color_override(f.name))}
    if not overrides:
        return base  # 无覆盖:原单例(身份与值均不变,既有测试/消费方零扰动)
    inst = replace(base, **overrides)
    # 已知边界(评审 Minor):登记表按键(实例)值相等即同键覆写——明暗全部差异角色
    # 覆盖为同一值时,后建主题的等值实例会使 theme_name_of 反查翻转至后建主题;
    # 影响仅限陈旧视图的语法高亮配色,极端触发条件,如实声明不做防护。
    _OVERRIDE_THEME[inst] = "dark" if base is _DARK else "light"
    return inst


def theme_name_of(colors: ViewColors) -> str:
    """由 ViewColors 反查 resolved 主题名;无记录的自建实例按 light 处理。

    DiffTextView/TextEditorView 只持有 ViewColors 而无主题名(Task 2 语法配色需要):
    无覆盖 → view_colors() 返回模块级单例,身份比较即可还原;有覆盖 → replace 实例
    身份必不等单例,按 view_colors 登记于 _OVERRIDE_THEME 的主题名反查(四期 T4)。
    """
    if colors is _DARK:
        return "dark"
    if colors is _LIGHT:
        return "light"
    return _OVERRIDE_THEME.get(colors, "light")


def text_fits(bg: str) -> str:
    """覆盖背景色上的文字自适应:亮度 ≥128 取深字,否则浅字(PRD AC-14-08)。

    色值沿两主题 fg 默认(深 "#1e1e1e"/浅 "#d4d4d4"),阈值与 resolve() 的 128 一致。
    """
    return "#1e1e1e" if QColor(bg).lightness() >= 128 else "#d4d4d4"
