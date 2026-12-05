"""Task 10:选项对话框(四类/即时预览/持久化/回滚)与工具栏样式切换(FR-14-07 一期子集)。"""
import time

from PySide6.QtCore import QSettings, Qt

from twinscope.gui import main_window as mw
from twinscope.gui.home import HomeWidget
from twinscope.gui.options_dialog import OPTION_DEFAULTS, OptionsDialog
from twinscope.gui.session import SessionKind, SideSource

DEFAULTS = {
    "startup/restore_last": False,
    "appearance/mono_font": "Consolas",
    "appearance/font_size": 10,
    "appearance/toolbar_style": "icon",
    "appearance/syntax": True,
    "appearance/fold_threshold": 3,
    "appearance/show_whitespace": False,
    "appearance/wrap": False,
    "appearance/tab_width": 4,
    "text/ignore_whitespace": False,
    "text/ignore_case": False,
    "folder/default_mode": "binary",
    "folder/tolerance_sec": 2.0,
}


def _fresh_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


def test_option_defaults_match_settings_keys():
    assert OPTION_DEFAULTS == DEFAULTS  # 设置键与默认值一期冻结


def test_dialog_lists_four_categories(qapp):
    dlg = OptionsDialog(DEFAULTS)
    names = [dlg.category_list.item(i).text() for i in range(dlg.category_list.count())]
    assert names == ["启动", "外观", "文本视图", "文件夹视图"]
    assert dlg.stack.count() == 4


def test_dialog_no_preview_at_construction(qapp):
    calls = []
    OptionsDialog(dict(DEFAULTS), on_preview=lambda o: calls.append(o))
    assert calls == []  # 初始化控件值不触发预览


def test_set_option_updates_result_options(qapp):
    dlg = OptionsDialog(dict(DEFAULTS))
    dlg.set_option("text/ignore_case", True)
    assert dlg.result_options()["text/ignore_case"] is True


def test_instant_preview_applies_toolbar_style(qapp):
    w = mw.MainWindow()
    w.show()
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg.set_option("appearance/toolbar_style", "text")
    assert w.toolBarArea(w._toolbar) is not None  # 工具栏仍存在
    btn = w._toolbar.actions()[0]
    assert btn is not None
    assert w._toolbar.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextOnly


def test_instant_preview_applies_theme_and_font(qapp):
    w = mw.MainWindow()
    opts = dict(DEFAULTS)
    opts["appearance/theme"] = "light"
    dlg = OptionsDialog(opts, on_preview=w._apply_options)
    dlg.set_option("appearance/theme", "dark")
    assert w._theme == "dark"  # 主题即时预览
    dlg.set_option("appearance/font_size", 18)
    assert w.home.btn_folder_card.font().pointSize() == 18  # 字体即时广播


def test_ok_persists_and_cancel_rolls_back(qapp, tmp_path, monkeypatch):
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg.set_option("appearance/font_size", 14)
    dlg.accept()
    assert mw.load_options()["appearance/font_size"] == 14
    dlg2 = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg2.set_option("appearance/font_size", 20)
    dlg2.reject()
    assert mw.load_options()["appearance/font_size"] == 14  # 取消不落盘


def test_ok_persists_theme_key(qapp, tmp_path, monkeypatch):
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    opts = dict(DEFAULTS)
    opts["appearance/theme"] = "light"
    dlg = OptionsDialog(opts, on_preview=w._apply_options)
    dlg.set_option("appearance/theme", "dark")
    dlg.accept()
    assert mw._settings().value("theme") == "dark"  # 主题沿用既有 "theme" 键


def test_new_text_session_uses_option_defaults(qapp, tmp_path, monkeypatch):
    _fresh_settings(tmp_path, monkeypatch)
    for k, v in DEFAULTS.items():
        mw._settings().setValue(k, v)
    mw._settings().setValue("text/ignore_case", True)
    w = mw.MainWindow()
    f = tmp_path / "a.txt"
    f.write_text("Hello\n", encoding="utf-8")
    g = tmp_path / "b.txt"
    g.write_text("hello\n", encoding="utf-8")
    w._create_text_session(SideSource.file(str(f)), SideSource.file(str(g)), kind=SessionKind.TEXT)
    _wait_until(lambda: w._sessions[0].text_view.left.result is not None, qapp)
    assert w._sessions[0].text_view.left.result.identical  # ignore_case=True 生效


def test_new_folder_session_uses_option_defaults(qapp, tmp_path, monkeypatch):
    from twinscope.core.types import CompareMode

    _fresh_settings(tmp_path, monkeypatch)
    mw._settings().setValue("folder/default_mode", "content")
    mw._settings().setValue("folder/tolerance_sec", 5.0)
    captured = {}
    real_compare = mw.FolderScanner.compare

    def spy(self, l, r, opt, rules, token, progress):
        captured["opt"] = opt
        return real_compare(self, l, r, opt, rules, token, progress)

    monkeypatch.setattr(mw.FolderScanner, "compare", spy)
    l = tmp_path / "l"
    r = tmp_path / "r"
    l.mkdir()
    r.mkdir()
    w = mw.MainWindow()
    w._create_folder_session(str(l), str(r))
    _wait_until(lambda: "opt" in captured, qapp)
    assert captured["opt"].mode is CompareMode.CONTENT
    assert captured["opt"].tolerance_sec == 5.0


def test_folder_rescan_keeps_creation_options(qapp, tmp_path, monkeypatch):
    """既有会话 F5 重扫沿用创建时的比较选项;改选项默认值只影响之后新建的会话。

    回归场景:CONTENT 模式扫描大目录 → 用户把「默认比较模式」改为 binary →
    F5 重扫不得静默按 binary(大小+64KiB 哈希)重判而误报「相同」。
    """
    from twinscope.core.types import CompareMode

    _fresh_settings(tmp_path, monkeypatch)
    mw._settings().setValue("folder/default_mode", "content")
    mw._settings().setValue("folder/tolerance_sec", 5.0)
    captured = []
    real_compare = mw.FolderScanner.compare

    def spy(self, l, r, opt, rules, token, progress):
        captured.append(opt)
        return real_compare(self, l, r, opt, rules, token, progress)

    monkeypatch.setattr(mw.FolderScanner, "compare", spy)
    l = tmp_path / "l"
    r = tmp_path / "r"
    l.mkdir()
    r.mkdir()
    w = mw.MainWindow()
    w._create_folder_session(str(l), str(r))
    _wait_until(lambda: len(captured) >= 1, qapp)
    assert captured[0].mode is CompareMode.CONTENT  # 首扫取当时的默认值

    # 用户改选项默认值(content → binary)→ 既有会话 F5 重扫不得静默漂移
    mw._settings().setValue("folder/default_mode", "binary")
    mw._settings().setValue("folder/tolerance_sec", 9.0)
    w._sessions[0].reload("both")  # F5 路径:reload → rerunRequested → _start_folder_scan
    _wait_until(lambda: len(captured) >= 2, qapp)
    assert captured[1].mode is CompareMode.CONTENT  # 沿用创建时钉住的选项
    assert captured[1].tolerance_sec == 5.0
    assert captured[1] is w._sessions[0].opt  # 会话持有创建时的选项对象

    # 新会话按改后的默认值创建(预期语义:默认值只影响新会话)
    w._create_folder_session(str(l), str(r))
    _wait_until(lambda: len(captured) >= 3, qapp)
    assert captured[2].mode is CompareMode.BINARY
    assert captured[2].tolerance_sec == 9.0


def test_broadcast_font_updates_home_and_sessions(qapp, tmp_path):
    w = mw.MainWindow()
    f = tmp_path / "a.txt"
    f.write_text("x\n", encoding="utf-8")
    g = tmp_path / "b.txt"
    g.write_text("y\n", encoding="utf-8")
    w._create_text_session(SideSource.file(str(f)), SideSource.file(str(g)), kind=SessionKind.TEXT)
    _wait_until(lambda: w._sessions[0].text_view.left.result is not None, qapp)
    w._broadcast_font("Consolas", 16)
    assert w.home.btn_folder_card.font().pointSize() == 16
    assert w._sessions[0].text_view.left._font.pointSize() == 16  # 会话视图同步


def test_view_menu_toolbar_style_switcher(qapp, tmp_path, monkeypatch):
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    w._toolbar_style_actions["text"].trigger()
    assert w._toolbar.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextOnly
    assert w._toolbar_style_actions["text"].isChecked()
    assert not w._toolbar_style_actions["icon"].isChecked()
    assert mw.load_options()["appearance/toolbar_style"] == "text"  # 快捷切换也持久化


def test_fold_threshold_spin_and_persist(qapp, tmp_path, monkeypatch):
    """Task 5:外观页折叠阈值 spin(2–20),构造注入/控件变更/OK 持久化/取消回滚。"""
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    opts = dict(DEFAULTS)
    opts["appearance/fold_threshold"] = 5
    dlg = OptionsDialog(opts, on_preview=w._apply_options)
    assert dlg.spin_fold_threshold.minimum() == 2
    assert dlg.spin_fold_threshold.maximum() == 20
    assert dlg.spin_fold_threshold.value() == 5
    dlg.spin_fold_threshold.setValue(9)  # 控件变更 → 即时预览
    assert dlg.result_options()["appearance/fold_threshold"] == 9
    dlg.accept()
    assert mw.load_options()["appearance/fold_threshold"] == 9  # OK 持久化
    dlg2 = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg2.spin_fold_threshold.setValue(4)
    dlg2.reject()
    assert mw.load_options()["appearance/fold_threshold"] == 9  # 取消不落盘


def test_home_card_font_not_frozen_by_stylesheet(qapp):
    """Ledger(Task 1 评审遗留):卡片样式表 font-size 不得覆盖广播字体。"""
    home = HomeWidget()
    card = home.btn_folder_card
    assert "font-size" not in card.styleSheet().lower()
    home.set_font("Consolas", 20)
    assert card.font().family() == "Consolas"
    assert card.font().pointSize() == 20  # 随选项字号缩放
