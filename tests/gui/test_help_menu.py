"""帮助菜单(五期菜单细化 Step 5):快捷键一览/配置与临时目录/关于。

覆盖:菜单结构与 F1、_collect_shortcuts 扫描(菜单 QAction 分组 + 视图内
QShortcut)、快捷键表对话框、打开配置目录(环境变量优先 / 原生作用域降级)、
打开临时文件目录(scratch 根缺失 → 系统临时目录)、关于文案含版本。
"""
from __future__ import annotations

import tempfile

from twinscope.gui import main_window as mw
from twinscope.gui.help_dialogs import ShortcutSheetDialog
from tests.gui.helpers import make_mw


def test_help_menu_structure_and_f1(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    m_help = w.menuBar().actions()[5].menu()
    assert m_help.title() == "帮助(&H)"
    labels = [act.text() for act in m_help.actions()]
    assert labels == ["快捷键一览", "打开配置目录", "打开临时文件目录", "", "关于"]
    assert w.act_shortcuts.shortcut().toString() == "F1"


def test_collect_shortcuts_menus_and_view_scope(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    entries = w._collect_shortcuts()
    got = dict(entries)  # 仅菜单项无重名,可 dict 化;视图内多条另断
    assert got["文件 > 退出"] == "Ctrl+Q"
    assert got["编辑 > 查找…"] == "Ctrl+F"
    assert got["编辑 > 选项…"] == "Ctrl+,"
    assert "编辑 > 替换…" in got and "视图 > 显示行号" not in got  # checkable 无快捷键
    view_keys = {k for name, k in entries if name == "(视图内)"}
    assert "F5" in view_keys  # _install_shortcuts 的重载快捷键(多条 QShortcut 共组名)


def test_shortcut_sheet_dialog_rows(qapp):
    dlg = ShortcutSheetDialog([("复制", "Ctrl+C"), ("粘贴", "Ctrl+V")])
    assert dlg.windowTitle() == "快捷键一览"
    assert dlg.table.rowCount() == 2
    assert dlg.table.item(0, 1).text() == "Ctrl+C"


def test_about_reports_version(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    seen: list[str] = []
    monkeypatch.setattr(
        mw.QMessageBox, "about",
        staticmethod(lambda _parent, title, text: seen.append(text)))
    w._about()
    assert len(seen) == 1
    assert "TwinScope 双镜比对" in seen[0] and "版本" in seen[0]


def test_open_config_dir_env_var(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    target = tmp_path / "cfg"
    monkeypatch.setenv("TWINSCOPE_SETTINGS_DIR", str(target))
    seen: list[str] = []
    monkeypatch.setattr(
        mw.QDesktopServices, "openUrl",
        staticmethod(lambda url: seen.append(url.toString())))
    w._open_config_dir()
    assert len(seen) == 1 and str(target) in seen[0]
    assert target.is_dir()


def test_open_config_dir_fallback_when_no_ini(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)  # autouse fixture:_settings → tmp/s.ini(不存在)
    seen: list[str] = []
    monkeypatch.setattr(
        mw.QDesktopServices, "openUrl",
        staticmethod(lambda url: seen.append(url.toString())))
    w._open_config_dir()
    assert seen == []
    assert "无目录可开" in (w.statusBar().currentMessage() or "")


def test_open_scratch_dir_falls_back_to_tmp(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    seen: list[str] = []
    monkeypatch.setattr(
        mw.QDesktopServices, "openUrl",
        staticmethod(lambda url: seen.append(url.toLocalFile())))
    monkeypatch.setattr(mw, "scratch_base", lambda: str(tmp_path / "no-such"))
    w._open_scratch_dir()
    assert seen == [tempfile.gettempdir()]

    live = tmp_path / "sc"
    live.mkdir()
    monkeypatch.setattr(mw, "scratch_base", lambda: str(live))
    w._open_scratch_dir()
    assert seen[-1] == str(live)
