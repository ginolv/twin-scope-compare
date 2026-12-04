"""端到端冒烟(offscreen):文件夹比较 → 下钻 → 文本比较 → 差异导航(spec §8)。"""
import os
import time

from twinscope.gui.main_window import MainWindow


def test_e2e_folder_then_text(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    os.makedirs(l)
    os.makedirs(r)
    (l / "same.txt").write_text("s\n", encoding="utf-8")
    (l / "d.txt").write_text("hello world\n", encoding="utf-8")
    (r / "same.txt").write_text("s\n", encoding="utf-8")
    (r / "d.txt").write_text("hello brave world\n", encoding="utf-8")

    w = MainWindow()
    w.show()
    w.folder_left.setEditText(str(l))
    w.folder_right.setEditText(str(r))
    w.start_folder_compare()
    deadline = time.time() + 10
    while time.time() < deadline:
        qapp.processEvents()
        if w.stack.currentWidget() is w._pages["folder_view"]:
            break
        time.sleep(0.02)
    assert w.stack.currentWidget() is w._pages["folder_view"]

    idx = w.folder_view.model().index_of_relpath("d.txt")
    assert idx.isValid()
    w.folder_view._on_double(idx)
    deadline = time.time() + 10
    while time.time() < deadline:
        qapp.processEvents()
        if w.stack.currentWidget() is w._pages["text_view"]:
            break
        time.sleep(0.02)
    assert w.stack.currentWidget() is w._pages["text_view"]

    res = w.text_view.left.result
    assert res is not None and res.diff_lines == 2
    assert w.text_view.jump_diff(1) == res.row_for_hunk(0)
    assert not w.grab().isNull()
