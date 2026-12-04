from PySide6.QtCore import QSettings

from twinscope.gui import main_window as mw


def test_home_when_no_sessions(qapp):
    w = mw.MainWindow()
    w.show()
    assert w._sessions == []
    assert w.stack.currentWidget() is w.home


def test_folder_session_creates_tab(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    (l).mkdir()
    (r).mkdir()
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    assert len(w._sessions) == 1
    assert w.stack.currentWidget() is w.tabs
    assert w.tabs.tabText(w.tabs.indexOf(w._sessions[0])).startswith("文件夹比较")
    cur = w._current_session()
    assert cur is not None and cur.can_filter


def test_clip_card_cancel_creates_no_session(qapp, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from twinscope.gui.setup_dialogs import ClipSetupDialog

    monkeypatch.setattr(
        ClipSetupDialog, "exec", lambda self, *a, **k: QDialog.DialogCode.Rejected
    )
    w = mw.MainWindow()
    w._on_card("clip")  # Task 6 起:模态 setup;取消 → 不创建会话
    assert w._sessions == []


def test_recents_roundtrip(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )
    mw.push_recent("folder", "C:/a")
    mw.push_recent("folder", "C:/b")
    assert mw.load_recents("folder") == ["C:/b", "C:/a"]
    mw.push_recent("folder", "C:/a")
    assert mw.load_recents("folder") == ["C:/a", "C:/b"]


def test_theme_persist(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )
    w = mw.MainWindow()
    w._set_theme("dark")
    assert w._theme == "dark"
    assert mw._settings().value("theme") == "dark"
