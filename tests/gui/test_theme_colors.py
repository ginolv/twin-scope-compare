"""颜色角色化 + 覆盖应用层(四期 T4;FR-14-08 地基,取色 UI 在 T5)。

盘点(实现者执行,行号/旧值清单见 .superpowers/sdd/task-4-report.md):
- folder_view.py:STATUS_COLOR 四态色 + DIFF_BELOW_COLOR 聚合色 → folder_status_* / folder_aggregate
- image_view.py:差异像素叠色 (255,0,0,255) → image_diff_box
- hex_view.py:_DIFF_FG 差异字节强调前景 → hex_diff_fg(明 "#b3261e"/暗 "#f28b82")
- moved(四期 spec §3 移动块染色,BC 蓝):明 "#bcd8f5"/暗 "#2d4a6b"(T1 引擎/T7 接线)

覆盖层:QSettings 键 ``appearance/color/<role>``(稳定角色名,不分主题——覆盖应用于
当前 resolved 主题对应角色);经 mw._settings 统一漏斗;空/未设 = 跟随主题默认。
"""
from dataclasses import replace

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from twinscope.core import types as T
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.core.scan.scanner import FolderScanner
from twinscope.gui import main_window as mw
from twinscope.gui.folder_view import FolderView
from twinscope.gui.hex_view import HexGridView
from twinscope.gui.image_view import ImageSessionView, diff_box_rgba, render_diff_overlay
from twinscope.gui.theme import (
    _DARK,
    _LIGHT,
    ViewColors,
    color_override,
    text_fits,
    theme_name_of,
    view_colors,
)
from tests.gui.helpers import write_tree

# 盘点钉死:18 角色 × 明暗默认值(= 被替换的硬编码值逐字提取;folder/image/hex
# 新角色与 moved 见模块 docstring,其余 10 既有文本角色原值保留)。
INVENTORY = {
    "bg": ("#ffffff", "#1e1e1e"),
    "fg": ("#1e1e1e", "#d4d4d4"),
    "lineno": ("#9e9e9e", "#6e6e6e"),
    "sel": ("#cfe3fb", "#31465f"),
    "hunk_left": ("#fdecec", "#40282a"),
    "hunk_right": ("#e9f7ec", "#263d2c"),
    "hunk_both": ("#fff8e1", "#3d3a22"),
    "inline_left": ("#f6c8c4", "#5d3336"),
    "inline_right": ("#bce3c3", "#33553c"),
    "gutter_bg": ("#f0f0f0", "#262626"),
    "moved": ("#bcd8f5", "#2d4a6b"),
    "folder_status_different": ("#c62828", "#c62828"),
    "folder_status_left_only": ("#1565c0", "#1565c0"),
    "folder_status_right_only": ("#6a1b9a", "#6a1b9a"),
    "folder_status_error": ("#ef6c00", "#ef6c00"),
    "folder_aggregate": ("#b8860b", "#b8860b"),
    "image_diff_box": ("#ff0000", "#ff0000"),
    "hex_diff_fg": ("#b3261e", "#f28b82"),
}
NEW_ROLES = ("moved", "folder_status_different", "folder_status_left_only",
             "folder_status_right_only", "folder_status_error",
             "folder_aggregate", "image_diff_box", "hex_diff_fg")
_FG = Qt.ItemDataRole.ForegroundRole


def _folder_result(tmp_path):
    lp, rp = tmp_path / "l", tmp_path / "r"
    write_tree(lp, {"same.txt": "1", "diff.txt": "x", "sub/inner.txt": "i"})
    write_tree(rp, {"same.txt": "1", "diff.txt": "y"})  # inner.txt 仅左侧 → sub 聚合染色
    return FolderScanner().compare(
        str(lp), str(rp), T.CompareOptions(mode=T.CompareMode.CONTENT), BUILT_IN["default"]
    )


# ---- 1. 覆盖读写(color_override ⇄ QSettings 统一漏斗) ----

def test_color_override_roundtrip(qapp):
    assert color_override("bg") is None  # 未设 = 无覆盖
    s = mw._settings()
    s.setValue("appearance/color/bg", "#abcdef")
    assert color_override("bg") == "#abcdef"
    s.setValue("appearance/color/bg", "  ")
    assert color_override("bg") is None  # 空/空白 = 无覆盖
    s.remove("appearance/color/bg")
    assert color_override("bg") is None


# ---- 2. 覆盖应用(view_colors) ----

def test_view_colors_applies_overrides(qapp):
    s = mw._settings()
    s.setValue("appearance/color/bg", "#112233")
    s.setValue("appearance/color/hunk_left", "#445566")
    c = view_colors("light")
    assert c is not _LIGHT  # 有覆盖 → replace 实例
    assert c.bg == "#112233" and c.hunk_left == "#445566"
    assert c.fg == _LIGHT.fg  # 未覆盖角色保持主题默认
    assert theme_name_of(c) == "light"
    s.setValue("appearance/color/bg", "")  # 空串 = 无覆盖
    assert color_override("bg") is None
    s.remove("appearance/color/hunk_left")
    assert view_colors("light") is _LIGHT  # 覆盖清空 → 回到原单例


def test_override_applies_to_resolved_dark(qapp):
    # 键不分主题:同一覆盖键应用于 resolved 主题对应角色(BC 同款,spec §6)
    mw._settings().setValue("appearance/color/moved", "#010203")
    c = view_colors("dark")
    assert c.moved == "#010203"
    assert theme_name_of(c) == "dark"  # 覆盖实例仍可反查主题(hex/text 语法配色路径)


def test_no_override_returns_pristine_singletons(qapp):
    assert view_colors("light") is _LIGHT  # 身份不变(theme_name_of 身份反查原样)
    assert view_colors("dark") is _DARK
    for role, (lv, dv) in INVENTORY.items():
        assert getattr(_LIGHT, role) == lv
        assert getattr(_DARK, role) == dv


def test_main_window_startup_applies_overrides(qapp, monkeypatch):
    # FR-14-08 AC「重启保留」地基:启动即经 view_colors 套用持久化覆盖
    from tests.gui.helpers import make_mw

    mw._settings().setValue("appearance/color/folder_status_different", "#010203")
    w = make_mw(qapp, monkeypatch)
    assert w._colors.folder_status_different == "#010203"
    assert w._colors is not _LIGHT
    assert theme_name_of(w._colors) == "light"  # system 主题下 resolved=light(offscreen)


# ---- 3. 亮度自适应文字色(PRD AC-14-08) ----

def test_text_fits_matrix():
    assert text_fits("#ffffff") == "#1e1e1e"
    assert text_fits("#bcd8f5") == "#1e1e1e"  # moved 明(浅蓝底)
    assert text_fits("#808080") == "#1e1e1e"  # 亮度恰 128 → 深字
    assert text_fits("#7f7f7f") == "#d4d4d4"  # 127 → 浅字
    assert text_fits("#000000") == "#d4d4d4"
    assert text_fits(_LIGHT.bg) == "#1e1e1e"
    assert text_fits(_DARK.bg) == "#d4d4d4"


# ---- 4. 新角色存在且明暗成对 ----

def test_new_roles_exist_and_paired():
    for r in NEW_ROLES:
        assert r in ViewColors.__dataclass_fields__
        assert getattr(_LIGHT, r).startswith("#") and getattr(_DARK, r).startswith("#")
    assert (_LIGHT.moved, _DARK.moved) == ("#bcd8f5", "#2d4a6b")  # BC 蓝,brief 逐字
    assert (_LIGHT.hex_diff_fg, _DARK.hex_diff_fg) == ("#b3261e", "#f28b82")


def test_inventory_roles_pinned_light_and_dark():
    # 盘点清单全断言:18 角色 × 明暗默认值与被替换硬编码值逐字一致
    assert set(INVENTORY) == set(ViewColors.__dataclass_fields__)
    for role, (lv, dv) in INVENTORY.items():
        assert getattr(_LIGHT, role) == lv, role
        assert getattr(_DARK, role) == dv, role


# ---- 5. folder_view 消费点:硬编码常量 → 角色 ----

def test_folder_view_foreground_roles(qapp, tmp_path):
    res = _folder_result(tmp_path)
    view = FolderView()
    view.set_result(res)
    m = view.model()
    assert QColor(m.data(m.index_of_relpath("diff.txt").siblingAtColumn(3), _FG)) \
        == QColor("#c62828")
    assert QColor(m.data(m.index_of_relpath("sub/inner.txt").siblingAtColumn(3), _FG)) \
        == QColor("#1565c0")
    assert QColor(m.data(m.index_of_relpath("sub").siblingAtColumn(3), _FG)) \
        == QColor("#b8860b")  # 目录聚合「含差异」
    assert m.data(m.index_of_relpath("same.txt").siblingAtColumn(3), _FG) is None


def test_folder_view_reads_roles_from_colors(qapp, tmp_path):
    res = _folder_result(tmp_path)
    custom = replace(view_colors("light"), folder_status_different="#010203",
                     folder_status_left_only="#0a0b0c", folder_aggregate="#040506")
    view = FolderView(colors=custom)
    view.set_result(res)
    m = view.model()
    assert QColor(m.data(m.index_of_relpath("diff.txt").siblingAtColumn(3), _FG)) \
        == QColor("#010203")
    assert QColor(m.data(m.index_of_relpath("sub/inner.txt").siblingAtColumn(3), _FG)) \
        == QColor("#0a0b0c")
    assert QColor(m.data(m.index_of_relpath("sub").siblingAtColumn(3), _FG)) \
        == QColor("#040506")


def test_folder_view_set_colors_refresh_and_expand(qapp, tmp_path):
    res = _folder_result(tmp_path)
    view = FolderView()
    view.set_result(res)
    view.expand(view.model().index_of_relpath("sub"))
    assert view.isExpanded(view.model().index_of_relpath("sub"))
    view.set_colors(replace(view_colors("light"), folder_status_different="#010203"))
    m = view.model()
    assert QColor(m.data(m.index_of_relpath("diff.txt").siblingAtColumn(3), _FG)) \
        == QColor("#010203")  # 已有结果即时重染色
    assert view.isExpanded(m.index_of_relpath("sub"))  # 模型重置后展开态恢复


# ---- 6. hex_view 消费点:_DIFF_FG → hex_diff_fg 角色 ----

def test_hex_diff_fg_role(qapp):
    assert HexGridView(view_colors("light")).diff_fg == "#b3261e"
    assert HexGridView(view_colors("dark")).diff_fg == "#f28b82"
    custom = replace(view_colors("light"), hex_diff_fg="#00aaff")
    assert HexGridView(custom).diff_fg == "#00aaff"


# ---- 7. image_view 消费点:(255,0,0,255) → image_diff_box 角色 ----

def _pair():
    a = np.full((4, 4, 4), (10, 20, 30, 255), dtype=np.uint8)
    b = a.copy()
    b[0, 0] = (250, 0, 0, 255)
    from twinscope.core.image import diff_images

    return a, b, diff_images(a, b)


def test_image_diff_box_role(qapp):
    a, b, res = _pair()
    out = render_diff_overlay(a, res.mask)  # 缺省(不传 colors)= 原硬编码红,行为不变
    assert tuple(int(x) for x in out[0, 0]) == (255, 0, 0, 255)
    custom = replace(view_colors("light"), image_diff_box="#00ff00")
    out2 = render_diff_overlay(a, res.mask, custom)
    assert tuple(int(x) for x in out2[0, 0]) == (0, 255, 0, 255)
    assert diff_box_rgba(custom) == (0, 255, 0, 255)


def test_image_session_view_renders_with_role(qapp):
    a, b, res = _pair()
    v = ImageSessionView(replace(view_colors("light"), image_diff_box="#00ff00"))
    v.show()
    v.set_pair(a, b, res)
    assert v.canvas.pixmap() is not None  # 并排叠色走角色,渲染不崩
    v.mode = "blend"
    v._render()
    assert v.canvas.pixmap() is not None  # 混合模式同源
