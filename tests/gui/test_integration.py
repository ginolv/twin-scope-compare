import time

from PySide6.QtWidgets import QMessageBox

from twinscope.core.types import DiffOptions
from twinscope.gui import main_window as mw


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


def test_folder_compare_flow(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1", "b.txt": "x"})
    _mk(r, {"a.txt": "1", "b.txt": "y"})
    w = mw.MainWindow()
    w.show()
    w.folder_left.setEditText(str(l))
    w.folder_right.setEditText(str(r))
    w.start_folder_compare()
    _wait_until(lambda: w.stack.currentWidget() is w._pages["folder_view"], qapp)
    m = w.folder_view.model()
    assert m.rowCount() == 2


def test_filter_actions(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1", "b.txt": "x"})
    _mk(r, {"a.txt": "1", "b.txt": "y"})
    w = mw.MainWindow()
    w.show()
    w.folder_left.setEditText(str(l))
    w.folder_right.setEditText(str(r))
    w.start_folder_compare()
    _wait_until(lambda: w.stack.currentWidget() is w._pages["folder_view"], qapp)
    w.act_f_same.setChecked(False)  # toggled → _update_folder_filter
    qapp.processEvents()
    m = w.folder_view.model()
    names = [m.data(m.index(row, 0)) for row in range(m.rowCount())]
    assert names == ["b.txt"]


def test_text_compare_flow(qapp, tmp_path):
    l = tmp_path / "a.txt"
    r = tmp_path / "b.txt"
    l.write_text("one\ntwo\n", encoding="utf-8")
    r.write_text("one\n2\n", encoding="utf-8")
    w = mw.MainWindow()
    w.start_text_compare(str(l), str(r))
    _wait_until(lambda: w.stack.currentWidget() is w._pages["text_view"], qapp)
    res = w.text_view.left.result
    assert res is not None
    assert res.diff_lines == 2
    assert not res.identical


def test_drill_down_from_folder(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"d.txt": "hello world\n"})
    _mk(r, {"d.txt": "hello brave world\n"})
    w = mw.MainWindow()
    w.show()
    w.folder_left.setEditText(str(l))
    w.folder_right.setEditText(str(r))
    w.start_folder_compare()
    _wait_until(lambda: w.stack.currentWidget() is w._pages["folder_view"], qapp)
    idx = w.folder_view.model().index_of_relpath("d.txt")
    assert idx.isValid()
    w.folder_view._on_double(idx)
    _wait_until(lambda: w.stack.currentWidget() is w._pages["text_view"], qapp)
    assert w.text_view.left.result is not None


def test_binary_rejected(qapp, tmp_path, monkeypatch):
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
    w.start_text_compare(str(binf), str(txt))
    _wait_until(lambda: "title" in shown, qapp)
    assert w.stack.currentWidget() is not w._pages["text_view"]


def test_too_large_declined(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No),
    )
    monkeypatch.setattr(mw, "DiffOptions", lambda **kw: DiffOptions(max_file_bytes=100))
    big = tmp_path / "big.txt"
    big.write_text("x" * 300, encoding="utf-8")
    small = tmp_path / "s.txt"
    small.write_text("y", encoding="utf-8")
    w = mw.MainWindow()
    w.start_text_compare(str(big), str(small))
    for _ in range(50):
        qapp.processEvents()
        time.sleep(0.02)
    assert w.stack.currentWidget() is not w._pages["text_view"]


def test_close_event_cleans_worker(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1"})
    _mk(r, {"a.txt": "1"})
    w = mw.MainWindow()
    w.show()
    w.folder_left.setEditText(str(l))
    w.folder_right.setEditText(str(r))
    w.start_folder_compare()
    w.close()
    qapp.processEvents()
    assert w._worker is None


def test_worker_cleanup_timeout_retains_thread(qapp):
    from PySide6.QtCore import QObject, Signal

    class FakeWorker(QObject):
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


def test_stale_generation_results_ignored(qapp, tmp_path):
    from twinscope.core.diff.engine import compare
    from twinscope.core.rules.ruleset import BUILT_IN
    l = tmp_path / "a.txt"
    r = tmp_path / "b.txt"
    l.write_text("one\n", encoding="utf-8")
    r.write_text("two\n", encoding="utf-8")
    w = mw.MainWindow()
    stale = compare("x\n", "y\n", BUILT_IN["default"])
    w._generation = 5
    w._text_done(stale, 3)          # 过期代数
    assert w.stack.currentWidget() is not w._pages["text_view"]
    current = compare("one\n", "two\n", BUILT_IN["default"])
    w._text_done(current, 5)        # 当前代数生效
    assert w.stack.currentWidget() is w._pages["text_view"]
