import time

from PySide6.QtCore import QObject, QSettings, Signal

from twinscope.gui import main_window as mw
from twinscope.gui.session import SessionKind, SideSource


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


# ---- 恢复的行为回归(P1-Task 2 重写期被丢弃,Task 12 复位) ----


def test_worker_cleanup_timeout_retains_thread(qapp):
    """zombie 保留:关窗时仍在运行、wait 超时的 worker 保留引用,finished 后回收。"""
    from PySide6.QtCore import QObject as _QObject

    class FakeWorker(_QObject):
        finished = Signal()

        def isRunning(self):
            return True

        def cancel(self):
            pass

        def wait(self, ms):
            return False  # 模拟超时

    w = mw.MainWindow()
    fake = FakeWorker()
    w._worker = fake
    w._worker_cleanup()
    assert w._worker is None
    assert w._zombie_workers == [fake]  # 运行中的线程被保留引用
    fake.finished.emit()  # 线程真正结束 → 回收
    qapp.processEvents()
    assert w._zombie_workers == []


def test_too_large_declined(qapp, tmp_path, monkeypatch):
    """大文件拒绝:超限确认弹窗选「否」→ 不创建会话、不启 worker。"""
    from PySide6.QtWidgets import QMessageBox

    from twinscope.core.types import DiffOptions as RealDiffOptions

    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No),
    )
    # 确认阈值压到 100B(避免真实 200MB 文件);kwargs 透传保持放宽构造可用
    monkeypatch.setattr(
        mw, "DiffOptions", lambda **kw: RealDiffOptions(max_file_bytes=kw.get("max_file_bytes", 100))
    )
    big = tmp_path / "big.txt"
    big.write_text("x" * 300, encoding="utf-8")
    small = tmp_path / "s.txt"
    small.write_text("y", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(
        SideSource.file(str(big)), SideSource.file(str(small)), kind=SessionKind.TEXT
    )
    assert w._sessions == []  # 拒绝确认 → 不创建会话
    assert getattr(w, "_worker", None) is None  # 也不启 worker


def test_too_large_accepted_compares(qapp, tmp_path, monkeypatch):
    """大文件接受:确认「是」→ 会话创建,以放宽上限立即重比出结果。"""
    from PySide6.QtWidgets import QMessageBox

    from twinscope.core.types import DiffOptions as RealDiffOptions

    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes),
    )
    monkeypatch.setattr(
        mw, "DiffOptions", lambda **kw: RealDiffOptions(max_file_bytes=kw.get("max_file_bytes", 100))
    )
    big = tmp_path / "big.txt"
    big.write_text("hello brave\n" + "y" * 150, encoding="utf-8")  # > 阈值 100B
    small = tmp_path / "s.txt"
    small.write_text("hello world\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(
        SideSource.file(str(big)), SideSource.file(str(small)), kind=SessionKind.TEXT
    )
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.opt.max_file_bytes == 1 << 62  # 确认后本次会话放宽上限
    deadline = time.time() + 10
    while time.time() < deadline:
        qapp.processEvents()
        if s.text_view.left.result is not None:
            break
        time.sleep(0.02)
    assert s.text_view.left.result is not None


def test_removed_session_callbacks_ignored(qapp, tmp_path, monkeypatch):
    """session-removed 负例:会话移除后(代数未变)done/failed 回调零副作用。"""
    from twinscope.core.diff.engine import compare
    from twinscope.core.rules.ruleset import BUILT_IN
    from twinscope.core.scan.scanner import FolderScanner
    from twinscope.core.types import CompareMode, CompareOptions

    shown = []
    monkeypatch.setattr(mw.MainWindow, "_show_error", lambda self, t, m: shown.append(t))
    w = mw.MainWindow()
    l = tmp_path / "l"
    r = tmp_path / "r"
    l.mkdir()
    r.mkdir()
    w._create_folder_session(str(l), str(r))
    fs = w._sessions[0]
    w.statusBar().showMessage("哨兵")
    folder_res = FolderScanner().compare(
        str(l), str(r), CompareOptions(mode=CompareMode.CONTENT), BUILT_IN["default"]
    )
    w._sessions.remove(fs)  # 会话已移除,代数未变
    gen = w._generation
    w._folder_done(folder_res, gen, fs)  # done → 忽略(不写视图、不改状态栏)
    assert fs.folder_view.model().rowCount() == 0
    assert w.statusBar().currentMessage() == "哨兵"
    w._folder_failed("boom", gen, fs)  # failed → 忽略(不弹错)
    assert shown == []

    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("one\n", encoding="utf-8")
    b.write_text("two\n", encoding="utf-8")
    w._create_text_session(
        SideSource.file(str(a)), SideSource.file(str(b)), kind=SessionKind.TEXT
    )
    ts = w._sessions[-1]
    w.statusBar().showMessage("哨兵")  # 建会话本身合法刷过「正在比较…」,重置哨兵
    gen = w._generation
    w._sessions.remove(ts)  # 会话已移除,代数未变
    # Task 3 起 worker 携带 (result, 左文, 右文, 左编码, 右编码);会话移除 → 忽略
    w._text_done((compare("x\n", "y\n", BUILT_IN["default"]), "x\n", "y\n", "utf-8", "utf-8"), gen, ts)
    assert ts.text_view.left.result is None
    assert w.statusBar().currentMessage() == "哨兵"
    w._text_failed("boom", gen, ts)  # failed → 忽略(不弹错、不改状态栏)
    assert shown == []
    assert w.statusBar().currentMessage() == "哨兵"
