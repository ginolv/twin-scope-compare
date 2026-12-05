"""Task 10C 三方入口接线:启动参数/新建菜单 → TRIPLE 会话;F5 三侧重读;二进制护栏。"""
import time

from twinscope.gui import main_window as mw
from twinscope.gui.session import SessionKind


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


def _three_files(tmp_path, texts=("alpha\n", "alpha\n", "alpha\n")):
    paths = []
    for name, text in zip(("a.txt", "b.txt", "c.txt"), texts):
        p = tmp_path / name
        p.write_text(text, encoding="utf-8")
        paths.append(str(p))
    return paths


# ---- 新建菜单入口 ----

def test_menu_contains_triple_entry(qapp):
    w = mw.MainWindow()
    m_file = w.menuBar().actions()[0].menu()  # 文件(&F)
    m_new = m_file.actions()[0].menu()  # 新建会话
    labels = [act.text() for act in m_new.actions()]
    assert "三方文件比较" in labels


def test_menu_entry_creates_triple_session(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog

    a, b, c = _three_files(tmp_path, ("x\n", "y\n", "z\n"))
    created = []

    class _StubDlg:
        DialogCode = QDialog.DialogCode

        def __init__(self, parent=None) -> None:
            created.append(self)

        def exec(self):
            return QDialog.DialogCode.Accepted

        path_a = a
        path_b = b
        path_c = c

    monkeypatch.setattr(mw, "TripleFileSetupDialog", _StubDlg)
    w = mw.MainWindow()
    m_file = w.menuBar().actions()[0].menu()
    m_new = m_file.actions()[0].menu()
    act = next(x for x in m_new.actions() if x.text() == "三方文件比较")
    act.trigger()
    assert len(created) == 1  # 对话框被弹出
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TRIPLE
    assert s.paths == (a, b, c)
    assert s.title.startswith("三方文件比较")
    _wait_until(lambda: s.triple_view.view_b.result is not None, qapp)  # 确认即比较


def test_menu_entry_cancel_creates_no_session(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog

    class _StubDlg:
        DialogCode = QDialog.DialogCode

        def __init__(self, parent=None) -> None:
            pass

        def exec(self):
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(mw, "TripleFileSetupDialog", _StubDlg)
    w = mw.MainWindow()
    w._on_card("triple")
    assert w._sessions == []


def test_create_triple_missing_file_status_no_session(qapp, tmp_path):
    a, b, _c = _three_files(tmp_path)
    w = mw.MainWindow()
    w._create_triple_session(a, b, str(tmp_path / "ghost.txt"))
    assert w._sessions == []
    assert "文件不存在" in w.statusBar().currentMessage()


def test_create_triple_identical_status(qapp, tmp_path):
    a, b, c = _three_files(tmp_path)
    w = mw.MainWindow()
    w._create_triple_session(a, b, c)
    s = w._sessions[0]
    _wait_until(lambda: s.triple_view.view_a.result is not None, qapp)
    _wait_until(lambda: "三个文件相同" in w.statusBar().currentMessage(), qapp)
    assert s.triple_view.view_a.result.identical


# ---- F5 重载:三侧全部重读 ----

def test_triple_reload_rereads_all_three(qapp, tmp_path):
    a, b, c = _three_files(tmp_path)
    w = mw.MainWindow()
    w._create_triple_session(a, b, c)
    s = w._sessions[0]
    _wait_until(lambda: s.triple_view.view_a.result is not None, qapp)
    assert s.triple_view.view_a.result.identical
    b2 = tmp_path / "b.txt"
    b2.write_text("alpha\nbeta\n", encoding="utf-8")  # 改中栏文件
    w._reload_current("both")
    _wait_until(lambda: not s.triple_view.view_a.result.identical, qapp)
    assert not s.triple_view.view_b.result.identical
    # 单侧重载入口同样全侧重读(三方无单侧语义)
    a2 = tmp_path / "a.txt"
    a2.write_text("totally\ndifferent\n", encoding="utf-8")
    w._reload_current("left")
    _wait_until(lambda: "中栏 1 个差异块" in w.statusBar().currentMessage(), qapp)


# ---- 二进制护栏:单侧二进制 → 既有错误路径 ----

def test_triple_binary_side_surfaces_existing_error_path(qapp, tmp_path, monkeypatch):
    a, b, _c = _three_files(tmp_path)
    binf = tmp_path / "x.bin"
    binf.write_bytes(b"\x00\x01binary")
    shown = []
    monkeypatch.setattr(
        mw.QMessageBox, "information", staticmethod(lambda *arg: shown.append(arg))
    )
    w = mw.MainWindow()
    w._create_triple_session(a, b, str(binf))
    s = w._sessions[0]
    _wait_until(lambda: shown, qapp)
    assert "疑似二进制文件" in shown[0][2]
    assert "二进制文件已跳过" in w.statusBar().currentMessage()
    assert s in w._sessions  # 会话保留,未崩溃


def test_triple_worker_failure_shows_error(qapp, tmp_path, monkeypatch):
    a, b, c = _three_files(tmp_path)
    w = mw.MainWindow()
    w._create_triple_session(a, b, c)
    s = w._sessions[0]
    _wait_until(lambda: s.triple_view.view_a.result is not None, qapp)
    shown = []
    monkeypatch.setattr(w, "_show_error", lambda title, msg: shown.append(title))
    (tmp_path / "c.txt").unlink()  # 重载时文件已消失 → worker 装载失败
    w._reload_current("both")
    _wait_until(lambda: shown, qapp)
    assert shown == ["三方文件比较失败"]
    assert s in w._sessions  # 会话保留,未崩溃
