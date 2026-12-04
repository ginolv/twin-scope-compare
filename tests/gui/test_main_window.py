from PySide6.QtCore import QSettings

from twinscope.gui import main_window as mw


def test_pages_and_navigation(qapp):
    w = mw.MainWindow()
    w.show()
    assert set(w._pages) == {"home", "folder_setup", "text_setup", "folder_view", "text_view"}
    w.goto("folder_setup")
    assert w.stack.currentWidget() is w._pages["folder_setup"]
    w.btn_folder_back.click()
    assert w.stack.currentWidget() is w._pages["home"]
    w.btn_folder_card.click()
    assert w.stack.currentWidget() is w._pages["folder_setup"]
    w.btn_text_card.click()
    assert w.stack.currentWidget() is w._pages["text_setup"]
    w.btn_text_back.click()
    assert w.stack.currentWidget() is w._pages["home"]


def test_recents_roundtrip(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )
    mw.push_recent("folder", "C:/a")
    mw.push_recent("folder", "C:/b")
    assert mw.load_recents("folder") == ["C:/b", "C:/a"]
    mw.push_recent("folder", "C:/a")  # 去重置顶
    assert mw.load_recents("folder") == ["C:/a", "C:/b"]
    mw.push_recent("folder", "")
    assert mw.load_recents("folder") == ["C:/a", "C:/b"]


def test_theme_persist_and_actions(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )
    w = mw.MainWindow()
    w._set_theme("dark")
    assert w._theme == "dark"
    assert mw._settings().value("theme") == "dark"


def test_setup_pages_have_path_boxes(qapp):
    w = mw.MainWindow()
    for name in ("folder_left", "folder_right", "text_left", "text_right"):
        box = getattr(w, name)
        assert box.isEditable()
