"""颜色定制三子页(四期 T5;FR-14-08 UI 面):外观页 文件夹视图/文件视图/图片比较。

- 角色→子页分配 = T4 盘点 18 角色按消费视图归组(INVENTORY 见 test_theme_colors;
  分配表见 COLOR_GROUPS):文件夹视图 5 / 文件视图 12 / 图片比较 1。
- 写侧校验(T4 约束):hex 直输经 QColor.isValid 校验,非法不落盘仅红字提示;
  合法值即时写 ``appearance/color/<role>``(预览态)。
- 回滚语义(申报):颜色值不进 _options 快照(非 OPTION_DEFAULTS 键),对话框构造期
  另立颜色快照,reject 时恢复原 QSettings 值(未设角色删键);确定(accepted)时值
  已落盘,由主窗 _apply_options(save=True) 广播刷新开视图。
- 简化申报:预览=改色反馈止于对话框色块(不广播开视图);颜色编辑不触发 on_preview。
"""
from dataclasses import replace

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor

from twinscope.core import types as T
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.core.scan.scanner import FolderScanner
from twinscope.gui import main_window as mw
from twinscope.gui.blank_text_view import TextEditorView
from twinscope.gui.image_view import ImageSessionView
from twinscope.gui.options_dialog import _COLOR_GROUPS, OPTION_DEFAULTS, OptionsDialog
from twinscope.gui.session import (
    FolderSession,
    HexSession,
    SideSource,
    TableSession,
    TextCompareSession,
    TripleSession,
)
from twinscope.gui.theme import _LIGHT, color_override, set_color_override, view_colors
from tests.gui.helpers import make_mw, write_tree
from tests.gui.test_theme_colors import INVENTORY

_FOLDER_ROLES = [
    "folder_status_different", "folder_status_left_only", "folder_status_right_only",
    "folder_status_error", "folder_aggregate",
]
_FILE_ROLES = [
    "hunk_left", "hunk_right", "hunk_both", "inline_left", "inline_right", "moved",
    "hex_diff_fg", "bg", "fg", "lineno", "sel", "gutter_bg",
]
_IMAGE_ROLES = ["image_diff_box"]
_FG = Qt.ItemDataRole.ForegroundRole


def _folder_result(tmp_path):
    lp, rp = tmp_path / "l", tmp_path / "r"
    write_tree(lp, {"same.txt": "1", "diff.txt": "x"})
    write_tree(rp, {"same.txt": "1", "diff.txt": "y"})
    return FolderScanner().compare(
        str(lp), str(rp), T.CompareOptions(mode=T.CompareMode.CONTENT), BUILT_IN["default"]
    )


def _pair():
    a = np.full((4, 4, 4), (10, 20, 30, 255), dtype=np.uint8)
    b = a.copy()
    b[0, 0] = (250, 0, 0, 255)
    from twinscope.core.image import diff_images

    return a, b, diff_images(a, b)


# ---- 1. 三子 tab 存在 + 角色清单完整(= T4 INVENTORY) ----

def test_color_subtabs_exist_with_inventory_complete(qapp):
    dlg = OptionsDialog(dict(OPTION_DEFAULTS))
    assert dlg.color_tabs.count() == 3
    assert [dlg.color_tabs.tabText(i) for i in range(3)] == ["文件夹视图", "文件视图", "图片比较"]
    folder, file_pg, image = (dlg.color_page(k) for k in ("folder", "file", "image"))
    assert folder.roles() == _FOLDER_ROLES
    assert file_pg.roles() == _FILE_ROLES
    assert image.roles() == _IMAGE_ROLES
    # 分组树:顶层 = 分组名(比较颜色/文本与界面),BC appearance-*.png 同构
    assert [folder.tree.topLevelItem(i).text(0) for i in range(folder.tree.topLevelItemCount())] \
        == ["比较颜色"]
    assert [file_pg.tree.topLevelItem(i).text(0) for i in range(file_pg.tree.topLevelItemCount())] \
        == ["比较颜色", "文本与界面"]
    assert [image.tree.topLevelItem(i).text(0) for i in range(image.tree.topLevelItemCount())] \
        == ["比较颜色"]
    assert set(_FOLDER_ROLES + _FILE_ROLES + _IMAGE_ROLES) == set(INVENTORY)


def test_color_groups_constant_covers_all_view_colors_fields(qapp):
    all_roles = [r for _, groups in _COLOR_GROUPS.values()
                 for _, roles in groups for r, _, _ in roles]
    assert len(all_roles) == len(set(all_roles))  # 无重复分配
    assert set(all_roles) == set(INVENTORY)


# ---- 2. hex 直输:写侧校验(合法落盘 / 非法不落盘) ----

def test_valid_hex_writes_qsettings_and_updates_swatch(qapp):
    dlg = OptionsDialog(dict(OPTION_DEFAULTS))
    page = dlg.color_page("folder")
    page.select("folder_status_different")
    assert page.editor.text() == "#c62828"  # 构造显示主题默认
    page.editor.setText("#E53935")  # 大写输入归一
    assert color_override("folder_status_different") == "#e53935"  # 预览态即时落盘
    assert page.editor.text() == "#E53935"  # 不打断输入
    assert page.swatch.text() == "#e53935"  # 色块预览跟随
    assert page.hint.text() == ""
    assert page.tree.topLevelItem(0).child(0).text(1) == "* #e53935"  # 值列刷新 + 覆盖标记


def test_invalid_hex_rejected_and_never_persists(qapp):
    dlg = OptionsDialog(dict(OPTION_DEFAULTS))
    page = dlg.color_page("folder")
    page.select("folder_status_different")
    page.editor.setText("nothex")
    assert page.hint.text() != ""  # 红字提示
    assert color_override("folder_status_different") is None  # 非法不落盘
    page.editor.setText("#00aaff")  # 先写合法值
    assert color_override("folder_status_different") == "#00aaff"
    page.editor.setText("zzz")  # 再输非法:已写值不受扰动
    assert color_override("folder_status_different") == "#00aaff"
    page.editor.setText("")  # 清空输入:不写不清(恢复默认走重置)
    assert color_override("folder_status_different") == "#00aaff"


def test_color_edit_does_not_emit_preview(qapp):
    """简化申报钉:颜色编辑/重置均不走 on_preview(预览反馈止于对话框色块)。"""
    calls = []
    dlg = OptionsDialog(dict(OPTION_DEFAULTS), on_preview=lambda o: calls.append(o))
    pg = dlg.color_page("folder")
    pg.select("folder_status_different")
    pg.editor.setText("#e53935")
    dlg.color_page("image").select("image_diff_box")
    dlg.color_page("image").editor.setText("#00ff00")
    dlg.btn_color_reset.click()
    dlg.btn_color_reset_all.click()
    assert calls == []


# ---- 3. 重置单角色 / 全部恢复默认 ----

def test_reset_selected_role_clears_override(qapp):
    set_color_override("folder_aggregate", "#010203")
    dlg = OptionsDialog(dict(OPTION_DEFAULTS))
    page = dlg.color_page("folder")
    page.select("folder_aggregate")
    assert page.editor.text() == "#010203"  # 构造即显示既有覆盖
    dlg.btn_color_reset.click()
    assert color_override("folder_aggregate") is None  # 覆盖键已删 = 恢复主题默认
    assert page.editor.text() == _LIGHT.folder_aggregate
    assert page.swatch.text() == _LIGHT.folder_aggregate


def test_reset_all_clears_every_color_key(qapp):
    for role in ("bg", "moved", "image_diff_box", "folder_status_error"):
        set_color_override(role, "#010101")
    dlg = OptionsDialog(dict(OPTION_DEFAULTS))
    dlg.btn_color_reset_all.click()
    for role in INVENTORY:
        assert color_override(role) is None, role


# ---- 4. 取消回滚:颜色快照恢复原 QSettings 值 ----

def test_cancel_restores_color_snapshot(qapp):
    set_color_override("folder_status_different", "#010203")  # 既有覆盖(回滚到原值)
    dlg = OptionsDialog(dict(OPTION_DEFAULTS))
    pg = dlg.color_page("folder")
    pg.select("folder_status_different")
    pg.editor.setText("#e53935")  # 改既有覆盖
    fp = dlg.color_page("file")
    fp.select("moved")
    fp.editor.setText("#112233")  # 新增覆盖
    fp.select("bg")
    fp.editor.setText("#445566")  # 新增覆盖
    dlg.reject()
    assert color_override("folder_status_different") == "#010203"  # 回原值
    assert color_override("moved") is None  # 未设角色 → 删键
    assert color_override("bg") is None


def test_cancel_after_theme_preview_leaves_no_stale_colors(qapp, monkeypatch):
    """取消 + 主题预览组合:回滚先于快照广播,主窗 _colors 不残留在途覆盖色。

    rejected 槽序:_restore_color_snapshot 先回滚 QSettings,_emit_result 后广播
    构造快照(其 _set_theme → view_colors 读到已回滚的覆盖)。
    """
    w = make_mw(qapp, monkeypatch)
    opts = dict(OPTION_DEFAULTS)
    opts["appearance/theme"] = "light"  # 模拟 _open_options 注入当前主题
    dlg = OptionsDialog(opts, on_preview=w._apply_options)
    dlg.set_option("appearance/theme", "dark")  # 预览换主题(_set_theme 重建 _colors)
    dlg.color_page("folder").select("folder_status_different")
    dlg.color_page("folder").editor.setText("#ff0000")  # 预览态在途覆盖
    dlg.reject()
    assert w._theme == "light"  # 主题回滚
    assert w._colors.folder_status_different == "#c62828"  # 在途覆盖色不残留(新建会话口径)
    assert color_override("folder_status_different") is None


# ---- 5. 确定 → 广播刷新开视图(AC-14-08 场景) ----

def test_ok_recolors_open_folder_session_ac_14_08(qapp, tmp_path, monkeypatch):
    """AC-14-08:改 folder「内容不同」角色 → 红,打开的文件夹比较即时重染色。"""
    w = make_mw(qapp, monkeypatch)
    sess = FolderSession(w._colors)
    sess.set_result(_folder_result(tmp_path))
    w._add_session(sess)
    dlg = OptionsDialog(dict(OPTION_DEFAULTS), on_preview=w._apply_options)
    dlg.color_page("folder").select("folder_status_different")
    dlg.color_page("folder").editor.setText("#ff0000")
    dlg.accept()
    assert color_override("folder_status_different") == "#ff0000"  # OK 落盘
    assert w._colors.folder_status_different == "#ff0000"  # 主窗解析色板刷新
    m = w._sessions[0].folder_view.model()
    idx = m.index_of_relpath("diff.txt").siblingAtColumn(3)
    assert QColor(m.data(idx, _FG)) == QColor("#ff0000")  # 已有结果即时重染色
    assert m.data(m.index_of_relpath("same.txt").siblingAtColumn(3), _FG) is None  # SAME 无色


def test_save_broadcast_updates_all_open_session_types(qapp, tmp_path, monkeypatch):
    """确定广播:六类开视图 set_colors(view_colors(theme)) 全量套用(存在的 API 直转)。"""
    w = make_mw(qapp, monkeypatch)
    folder = FolderSession(w._colors)
    folder.set_result(_folder_result(tmp_path))
    text = TextCompareSession(w._colors, SideSource.clipboard("a"), SideSource.clipboard("b"))
    hexy = HexSession(w._colors, {})
    table = TableSession(w._colors, {})
    triple = TripleSession(w._colors, ("a", "b", "c"))
    image = ImageSessionView(w._colors)
    for s in (folder, text, hexy, table, triple, image):
        w._add_session(s)
    mw._settings().setValue("appearance/color/bg", "#101010")
    w._apply_options({}, save=True)
    assert w._colors.bg == "#101010"
    assert w._sessions[0].folder_view.model()._colors.bg == "#101010"
    assert w._sessions[1].editor_view._colors.bg == "#101010"
    assert w._sessions[2].hex_view._colors.bg == "#101010"
    assert w._sessions[3].table_view._colors.bg == "#101010"
    assert w._sessions[4].triple_view._colors.bg == "#101010"
    assert w._sessions[5]._colors.bg == "#101010"


def test_preview_broadcast_does_not_recolor_views(qapp, tmp_path, monkeypatch):
    """简化申报钉:预览态(save=False)不广播颜色,开视图保持原配色。"""
    w = make_mw(qapp, monkeypatch)
    sess = FolderSession(w._colors)
    sess.set_result(_folder_result(tmp_path))
    w._add_session(sess)
    mw._settings().setValue("appearance/color/folder_status_different", "#ff0000")
    w._apply_options({}, save=False)
    assert w._colors.folder_status_different == "#c62828"  # 主窗色板未刷新
    m = w._sessions[0].folder_view.model()
    idx = m.index_of_relpath("diff.txt").siblingAtColumn(3)
    assert QColor(m.data(idx, _FG)) == QColor("#c62828")  # 开视图保持默认


# ---- 6. 写侧纯函数:theme.set_color_override ----

def test_set_color_override_roundtrip_and_remove(qapp):
    assert color_override("lineno") is None
    set_color_override("lineno", "#abcdef")
    assert color_override("lineno") == "#abcdef"
    set_color_override("lineno", None)
    assert color_override("lineno") is None  # None = 删键
    set_color_override("lineno", "  ")  # 空白同样删键(读侧空白即无覆盖)
    assert color_override("lineno") is None


# ---- 7. 无 set_colors 视图的增量 API(编辑器路由 / 图片比较) ----

def test_text_editor_view_set_colors_recolors_highlights(qapp):
    v = TextEditorView(view_colors("light"), (True, "alpha\n"), (True, "beta\n"))
    v._recompute()  # 防抖前的即时重算(测试直接调用,既有 test_blank_text 同模式)
    custom = replace(view_colors("light"), hunk_both="#020304")
    v.set_colors(custom)
    assert v._colors.hunk_both == "#020304"
    sels = v.left_edit.extraSelections()
    assert sels and sels[0].format.background().color() == QColor("#020304")  # 既有差异重染色


def test_image_session_view_set_colors_rerenders(qapp):
    a, b, res = _pair()
    v = ImageSessionView(view_colors("light"))
    v.set_pair(a, b, res)
    before = v.canvas.pixmap().toImage()  # 旧色(默认 #ff0000 叠加)基线
    v.set_colors(replace(view_colors("light"), image_diff_box="#0000ff"))
    assert v._colors.image_diff_box == "#0000ff"
    after = v.canvas.pixmap().toImage()
    assert after != before  # 并排模式按新叠色真实重渲染(评审 Important:is-not-none 无判别力)
    v.mode = "blend"
    v._render()
    assert v.canvas.pixmap().toImage() != before  # 混合模式同源
