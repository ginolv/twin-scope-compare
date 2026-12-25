"""端到端冒烟(offscreen):文件夹比较 → 下钻新 tab → 文本比较 → 差异导航(spec §8)。"""
import os
import time

from twinscope.gui.main_window import MainWindow


def test_e2e_folder_then_text(qapp, tmp_path):
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    os.makedirs(lp)
    os.makedirs(rp)
    (lp / "same.txt").write_text("s\n", encoding="utf-8")
    (lp / "d.txt").write_text("hello world\n", encoding="utf-8")
    (rp / "same.txt").write_text("s\n", encoding="utf-8")
    (rp / "d.txt").write_text("hello brave world\n", encoding="utf-8")

    w = MainWindow()
    w.show()
    w._create_folder_session(str(lp), str(rp))
    deadline = time.time() + 10
    while time.time() < deadline:
        qapp.processEvents()
        if w.stack.currentWidget() is w.tabs and w._sessions[0].folder_view.model().rowCount() == 2:
            break
        time.sleep(0.02)
    assert w.stack.currentWidget() is w.tabs
    assert w._sessions[0].kind.value == "folder"

    idx = w._sessions[0].folder_view.model().index_of_relpath("d.txt")
    assert idx.isValid()
    w._sessions[0].folder_view._on_double(idx)
    deadline = time.time() + 10
    while time.time() < deadline:
        qapp.processEvents()
        if len(w._sessions) == 2 and w._sessions[1].text_view.left.result is not None:
            break
        time.sleep(0.02)
    assert w._current_session() is w._sessions[1]
    assert w.tabs.tabText(w.tabs.indexOf(w._sessions[1])) == "d.txt"

    res = w._sessions[1].text_view.left.result
    assert res is not None and res.diff_lines == 2
    assert w._sessions[1].text_view.jump_diff(1) == res.row_for_hunk(0)
    assert not w.grab().isNull()
