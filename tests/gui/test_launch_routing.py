"""Task 10B 启动参数路由冒烟:LaunchRequest 消费复用既有会话创建入口(规格 phase1c §2)。"""
import time

from PySide6.QtCore import QObject, Signal

from twinscope.app.launch_args import LaunchError, LaunchRequest
from twinscope.gui import main_window as mw
from twinscope.gui.session import SessionKind, SideSource


class _FakeWorker(QObject):
    """替身 Worker(同 test_main_window.FakeWorker):只保留信号挂接面,不真扫盘。"""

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


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


def _two_files(tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("alpha\n", encoding="utf-8")
    b.write_text("beta\n", encoding="utf-8")
    return str(a), str(b)


# ---- 有效 kind 路由 ----

def test_none_keeps_home(qapp):
    w = mw.MainWindow()
    w.apply_launch_request(LaunchRequest("none", []))
    assert w._sessions == []
    assert w.stack.currentWidget() is w.home


def test_one_file_creates_text_compare_blank_right(qapp, tmp_path):
    a, _ = _two_files(tmp_path)
    w = mw.MainWindow()
    w.apply_launch_request(LaunchRequest("one_file", [a]))
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TEXT_COMPARE
    assert s.l_src == SideSource.file(a)  # 该侧只读预填
    assert s.r_src.kind == "blank"  # 另一侧空白(scratch 已落地)
    assert s.editor_view is not None  # file+blank → 编辑器路由
    assert s.editor_view.left_edit.isReadOnly()
    assert s.editor_view.left_edit.toPlainText() == "alpha\n"
    assert not s.editor_view.right_edit.isReadOnly()  # 空白可实时输入
    assert s.editor_view.right_edit.toPlainText() == ""
    s.cleanup()


def test_two_files_creates_text_compare_now(qapp, tmp_path):
    a, b = _two_files(tmp_path)
    w = mw.MainWindow()
    w.apply_launch_request(LaunchRequest("two_files", [a, b]))
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TEXT  # 文件比较(双真实文件)
    assert s.l_src == SideSource.file(a) and s.r_src == SideSource.file(b)
    assert s.text_view is not None
    _wait_until(lambda: s.text_view.left.result is not None, qapp)  # 立即比较
    assert s.text_view.left.result is not None


def test_two_same_file_paths_creates_session(qapp, tmp_path):
    a, _ = _two_files(tmp_path)
    w = mw.MainWindow()
    w.apply_launch_request(LaunchRequest("two_files", [a, a]))  # 同路径不去重
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TEXT
    assert s.l_src == SideSource.file(a) and s.r_src == SideSource.file(a)
    _wait_until(lambda: s.text_view.left.result is not None, qapp)


def test_one_dir_opens_prefilled_folder_setup(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog

    d1 = tmp_path / "d1"
    d2 = tmp_path / "d2"
    d1.mkdir()
    d2.mkdir()
    created = []

    class _FakeCombo:
        def __init__(self) -> None:
            self.text = ""

        def setEditText(self, t: str) -> None:
            self.text = t

    class _StubDlg:
        DialogCode = QDialog.DialogCode

        def __init__(self, parent=None) -> None:
            self.combo_left = _FakeCombo()
            self.combo_right = _FakeCombo()
            created.append(self)

        def exec(self):
            return QDialog.DialogCode.Accepted

        @property
        def left_path(self) -> str:
            return str(d2)

        @property
        def right_path(self) -> str:
            return str(d2)

    monkeypatch.setattr(mw, "FolderSetupDialog", _StubDlg)
    w = mw.MainWindow()
    w.apply_launch_request(LaunchRequest("one_dir", [str(d1)]))
    assert created and created[0].combo_left.text == str(d1)  # 预填该侧(默认左)
    assert len(w._sessions) == 1
    assert w._sessions[0].left_root == str(d2)


def test_one_dir_setup_cancel_creates_no_session(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog

    d1 = tmp_path / "d1"
    d1.mkdir()

    class _Noop:
        def setEditText(self, t: str) -> None:
            pass

    class _StubDlg:
        DialogCode = QDialog.DialogCode

        def __init__(self, parent=None) -> None:
            self.combo_left = self.combo_right = _Noop()

        def exec(self):
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(mw, "FolderSetupDialog", _StubDlg)
    w = mw.MainWindow()
    w.apply_launch_request(LaunchRequest("one_dir", [str(d1)]))
    assert w._sessions == []


def test_two_dirs_creates_folder_session(qapp, tmp_path, monkeypatch):
    d1 = tmp_path / "d1"
    d2 = tmp_path / "d2"
    d1.mkdir()
    d2.mkdir()
    monkeypatch.setattr(mw, "Worker", _FakeWorker)  # 路由冒烟不真扫盘
    w = mw.MainWindow()
    w.apply_launch_request(LaunchRequest("two_dirs", [str(d1), str(d2)]))
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.FOLDER
    assert s.left_root == str(d1) and s.right_root == str(d2)


# ---- 错误/暂缓 kind:critical 文案 + 无会话 ----

def _assert_critical_only(monkeypatch, w, req, expected_msg):
    shown = []
    monkeypatch.setattr(
        mw.QMessageBox, "critical", staticmethod(lambda *a: shown.append(a))
    )
    w.apply_launch_request(req)
    assert w._sessions == []  # 无会话创建
    assert w.stack.currentWidget() is w.home  # 回首页
    assert len(shown) == 1
    parent, title, text = shown[0]
    assert parent is None and title == "TwinScope"
    assert text == expected_msg


def test_launch_error_shows_message_no_session(qapp, monkeypatch):
    w = mw.MainWindow()
    _assert_critical_only(monkeypatch, w, LaunchError("路径不存在: ghost"), "路径不存在: ghost")


def test_three_files_creates_triple_session(qapp, tmp_path, monkeypatch):
    """10C:三方文件对比落地 → TRIPLE 会话(原「后续版本提供」暂缓路径移除)。"""
    a, b = _two_files(tmp_path)
    c = tmp_path / "c.txt"
    c.write_text("gamma\n", encoding="utf-8")
    shown = []
    monkeypatch.setattr(mw.QMessageBox, "critical", staticmethod(lambda *arg: shown.append(arg)))
    w = mw.MainWindow()
    w.apply_launch_request(LaunchRequest("three_files", [a, b, str(c)], "陈旧暂缓文案"))
    assert shown == []  # 暂缓文案不再对本 kind 触发(解析层保留仅供回退)
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TRIPLE
    assert s.paths == (a, b, str(c))  # 参数顺序 = 栏序(左基准/中/右)
    _wait_until(lambda: s.triple_view.view_a.result is not None, qapp)  # 立即比较


def test_three_dirs_deferred_message_no_session(qapp, monkeypatch):
    w = mw.MainWindow()
    req = LaunchRequest("three_dirs", ["d1", "d2", "d3"], "文件夹暂仅支持两方对比")
    _assert_critical_only(monkeypatch, w, req, "文件夹暂仅支持两方对比")


def test_mixed_message_no_session(qapp, monkeypatch):
    w = mw.MainWindow()
    req = LaunchRequest("mixed", ["a", "d"], "参数类型必须一致")
    _assert_critical_only(monkeypatch, w, req, "参数类型必须一致")


# ---- main() 装配缝:无参数保持启动恢复;有参数走路由且跳过恢复 ----

def test_startup_no_args_keeps_restore(qapp, tmp_path, monkeypatch):
    l = tmp_path / "l"
    r = tmp_path / "r"
    l.mkdir()
    r.mkdir()
    real = mw.load_options
    monkeypatch.setattr(mw, "load_options", lambda: {**real(), "startup/restore_last": True})
    monkeypatch.setattr(mw, "load_recents", lambda kind: [str(r), str(l)])  # rec[0]=右根
    w = mw.MainWindow()
    mw._startup_sessions(w, [])
    assert len(w._sessions) == 1
    assert w._sessions[0].left_root == str(l) and w._sessions[0].right_root == str(r)


def test_startup_no_args_restore_disabled(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(mw, "load_options", lambda: {"startup/restore_last": False})
    monkeypatch.setattr(mw, "load_recents", lambda kind: ["x", "y"])
    w = mw.MainWindow()
    mw._startup_sessions(w, [])
    assert w._sessions == []


def test_startup_with_args_routes_and_skips_restore(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    a, b = _two_files(tmp_path)
    real = mw.load_options
    monkeypatch.setattr(mw, "load_options", lambda: {**real(), "startup/restore_last": True})
    monkeypatch.setattr(mw, "load_recents", lambda kind: ["x", "y"])  # 若恢复被误触会建文件夹会话
    shown = []
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a: shown.append(a)))
    w = mw.MainWindow()
    mw._startup_sessions(w, [a, b])
    assert len(w._sessions) == 1
    assert w._sessions[0].kind is SessionKind.TEXT  # 参数路由生效
    assert shown == []  # 无 critical
