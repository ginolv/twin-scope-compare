from PySide6.QtCore import QObject, QSettings, Signal

from twinscope.gui import main_window as mw


class FakeWorker(QObject):
    """替身 Worker:只保留信号挂接面,不发线程(用于守卫连线测试)。"""

    progressed = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)
    was_cancelled = Signal()

    def __init__(self, fn, parent=None) -> None:
        super().__init__(parent)

    def start(self) -> None:
        pass

    def cancel(self) -> None:
        pass

    def isRunning(self) -> bool:
        return False

    def wait(self, ms: int = 0) -> bool:
        return True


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


def test_compare_card_cancel_creates_no_session(qapp, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from twinscope.gui.setup_dialogs import TextCompareSetupDialog

    monkeypatch.setattr(
        TextCompareSetupDialog, "exec", lambda self, *a, **k: QDialog.DialogCode.Rejected
    )
    w = mw.MainWindow()
    w._on_card("compare")  # 模态 setup;取消 → 不创建会话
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


def test_folder_failed_guard(qapp, tmp_path, monkeypatch):
    l = tmp_path / "l"
    r = tmp_path / "r"
    l.mkdir()
    r.mkdir()
    monkeypatch.setattr(mw, "Worker", FakeWorker)
    w = mw.MainWindow()
    w._create_folder_session(str(l), str(r))
    s = w._sessions[0]
    wk = w._worker
    shown = []
    monkeypatch.setattr(w, "_show_error", lambda title, msg: shown.append(title))
    gen = w._generation

    # 过期代数的失败 → 忽略
    w._generation = gen + 1
    wk.failed.emit("boom")
    assert shown == []
    # 当前代数的失败 → 报错
    w._generation = gen
    wk.failed.emit("boom")
    assert shown == ["文件夹比较失败"]
    # 已关闭会话的失败 → 忽略
    w._sessions.remove(s)
    wk.failed.emit("boom2")
    assert shown == ["文件夹比较失败"]


def test_folder_cancel_guard(qapp, tmp_path, monkeypatch):
    l = tmp_path / "l"
    r = tmp_path / "r"
    l.mkdir()
    r.mkdir()
    monkeypatch.setattr(mw, "Worker", FakeWorker)
    w = mw.MainWindow()
    w._create_folder_session(str(l), str(r))
    wk = w._worker

    # 过期代数的取消 → 不刷状态栏
    w._generation += 1
    wk.was_cancelled.emit()
    assert w.statusBar().currentMessage() != "已取消"
    # 当前代数的取消 → 提示已取消
    w._generation -= 1
    wk.was_cancelled.emit()
    assert w.statusBar().currentMessage() == "已取消"
