import time

from twinscope.gui import main_window as mw
from twinscope.gui.session import SessionKind, SideSource


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


def _mk(root, files: dict[str, str]):
    import os

    for rel, content in files.items():
        p = os.path.join(str(root), *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)


def test_folder_session_flow(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1", "b.txt": "x"})
    _mk(r, {"a.txt": "1", "b.txt": "y"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    _wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 2, qapp)
    assert w.stack.currentWidget() is w.tabs


def test_drill_down_opens_new_tab_and_keeps_folder_tab(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"d.txt": "hello world\n"})
    _mk(r, {"d.txt": "hello brave world\n"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    _wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 1, qapp)
    idx = w._sessions[0].folder_view.model().index_of_relpath("d.txt")
    assert idx.isValid()
    w._sessions[0].folder_view._on_double(idx)
    _wait_until(lambda: len(w._sessions) == 2 and w._sessions[1].text_view.left.result is not None, qapp)
    # 核心:文件夹会话保留,新文本 tab 成为当前
    assert w._sessions[0].kind is mw.SessionKind.FOLDER and w._sessions[0] in w._sessions
    assert w._current_session() is w._sessions[1]
    assert w._sessions[1].kind is SessionKind.TEXT  # 下钻 = 文件比较会话(10A)
    assert w._sessions[1].text_view is not None  # 双真实文件 → 富视图
    assert w.tabs.tabText(w.tabs.indexOf(w._sessions[1])) == "d.txt"
    assert w._sessions[1].text_view.left.result.diff_lines == 2


def test_text_session_via_dialog_sources(qapp, tmp_path):
    l = tmp_path / "a.txt"
    r = tmp_path / "b.txt"
    l.write_text("one\ntwo\n", encoding="utf-8")
    r.write_text("one\n2\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(str(l)), SideSource.file(str(r)), kind=SessionKind.TEXT)
    _wait_until(lambda: w._sessions and w._sessions[0].text_view.left.result is not None, qapp)
    assert w._sessions[0].text_view.left.result.diff_lines == 2


def test_text_compare_clipboard_source_editor_route(qapp, tmp_path):
    """10A:file+clipboard → TEXT_COMPARE 编辑器视图(文件侧只读预填,预填即算)。"""
    from PySide6.QtWidgets import QApplication

    tmp = tmp_path / "a.txt"
    tmp.write_text("hello world\n", encoding="utf-8")
    QApplication.clipboard().setText("hello brave world")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(str(tmp)), SideSource.clipboard("hello brave world"))
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TEXT_COMPARE
    assert s.editor_view is not None and s.text_view is None
    assert s.editor_view.left_edit.isReadOnly()
    assert s.editor_view.left_edit.toPlainText() == "hello world\n"
    assert not s.editor_view.right_edit.isReadOnly()
    assert s.editor_view.right_edit.toPlainText() == "hello brave world"
    assert "1" in s.editor_view.stats_label.text()  # 预填即算:1 个差异块


def test_stale_generation_results_ignored(qapp, tmp_path):
    from twinscope.core.diff.engine import compare
    from twinscope.core.rules.ruleset import BUILT_IN
    from twinscope.gui.session import TextCompareSession
    from twinscope.gui.theme import view_colors

    w = mw.MainWindow()
    stale = compare("x\n", "y\n", BUILT_IN["default"])
    w._generation = 5
    s = TextCompareSession(view_colors("light"), SideSource.file("a"), SideSource.file("b"))
    w._add_session(s)
    # Task 3 起 worker 携带 (result, 左文, 右文, 左编码, 右编码);过期代数 → 忽略(不解包)
    w._text_done((stale, "x\n", "y\n", "utf-8", "utf-8"), 3, s)
    assert s.text_view.left.result is None


def test_binary_rejected(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    shown = {}
    monkeypatch.setattr(
        QMessageBox, "information",
        staticmethod(lambda *a, **k: shown.setdefault("title", a[1])),
    )
    binf = tmp_path / "x.bin"
    binf.write_bytes(b"\x00\x01binary")
    txt = tmp_path / "y.txt"
    txt.write_text("t", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(str(binf)), SideSource.file(str(txt)), kind=SessionKind.TEXT)
    _wait_until(lambda: "title" in shown, qapp)


def test_close_event_cleans_sessions(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1"})
    _mk(r, {"a.txt": "1"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    w.close()
    qapp.processEvents()
    assert w._worker is None
