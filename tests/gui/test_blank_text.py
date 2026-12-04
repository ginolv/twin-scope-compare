import os

from PySide6.QtCore import QSettings
from PySide6.QtGui import QColor

from twinscope.app.scratch import cleanup_scratch, new_scratch_pair
from twinscope.gui import main_window as mw
from twinscope.gui.blank_text_view import BlankTextView
from twinscope.gui.session import SessionKind
from twinscope.gui.theme import view_colors


def _fresh_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )


def test_scratch_pair_created_and_cleaned(tmp_path, monkeypatch):
    monkeypatch.setenv("TMP", str(tmp_path))
    l, r, d = new_scratch_pair()
    assert os.path.isfile(l) and os.path.isfile(r)
    assert os.path.commonpath([l, r]) == d or d in os.path.commonpath([l, r]) or l.startswith(d)
    with open(l, encoding="utf-8") as f:
        assert f.read() == ""
    cleanup_scratch(d)
    assert not os.path.isdir(d)


def test_blank_session_recompute_highlights(qapp, tmp_path):
    l, r, d = new_scratch_pair()
    colors = view_colors("light")
    v = BlankTextView(colors, left_path=l, right_path=r, scratch_dir=d)
    v.show()
    v.left_edit.setPlainText("hello\n")
    v.right_edit.setPlainText("hello brave\n")
    v._recompute()
    assert v.stats_label.text() != "" and "1" in v.stats_label.text()  # 1 个差异块
    # 替换块:两侧各有 1 行,行级染背景,颜色 = 变更黄(hunk_both)
    l_sel, r_sel = v.left_edit.extraSelections(), v.right_edit.extraSelections()
    assert len(l_sel) == len(r_sel) == 1
    assert l_sel[0].cursor.blockNumber() == 0 and r_sel[0].cursor.blockNumber() == 0
    assert l_sel[0].format.background().color() == QColor(colors.hunk_both)
    assert r_sel[0].format.background().color() == QColor(colors.hunk_both)
    v.cleanup()
    assert not os.path.isdir(d)


def test_blank_insert_only_highlight(qapp):
    l, r, d = new_scratch_pair()
    colors = view_colors("light")
    v = BlankTextView(colors, left_path=l, right_path=r, scratch_dir=d)
    v.left_edit.setPlainText("alpha\n")
    v.right_edit.setPlainText("alpha\nbeta\n")  # 仅右侧多出一行
    v._recompute()
    # 仅右侧:右编辑器按 hunk_right 染第 2 行;左编辑器不得有任何选区
    assert v.left_edit.extraSelections() == []
    r_sel = v.right_edit.extraSelections()
    assert len(r_sel) == 1
    assert r_sel[0].cursor.blockNumber() == 1
    assert r_sel[0].format.background().color() == QColor(colors.hunk_right)
    v.cleanup()


def test_blank_recompute_debounce_contract(qapp):
    l, r, d = new_scratch_pair()
    v = BlankTextView(view_colors("light"), left_path=l, right_path=r, scratch_dir=d)
    assert v._debounce.interval() == 300
    assert v._debounce.isSingleShot()
    v.left_edit.setPlainText("typed\n")
    assert v._debounce.isActive()  # 编辑触发防抖,超时才重算
    v.cleanup()


def test_save_as(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    l, r, d = new_scratch_pair()
    v = BlankTextView(view_colors("light"), left_path=l, right_path=r, scratch_dir=d)
    v.left_edit.setPlainText("save me\n")
    target = tmp_path / "out.txt"
    v.save_as("left", str(target))
    assert target.read_text(encoding="utf-8") == "save me\n"
    v.cleanup()


def test_save_as_decline_overwrite(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    l, r, d = new_scratch_pair()
    v = BlankTextView(view_colors("light"), left_path=l, right_path=r, scratch_dir=d)
    target = tmp_path / "out.txt"
    target.write_text("old\n", encoding="utf-8")
    v.right_edit.setPlainText("new\n")
    v.save_as("right", str(target))
    assert target.read_text(encoding="utf-8") == "old\n"  # 拒绝覆盖,原文件未动
    v.cleanup()


def test_no_capabilities(qapp):
    l, r, d = new_scratch_pair()
    v = BlankTextView(view_colors("light"), left_path=l, right_path=r, scratch_dir=d)
    assert not (v.can_diff_nav or v.can_filter or v.can_reload)
    v.cleanup()


def test_identical_text_stats(qapp):
    l, r, d = new_scratch_pair()
    v = BlankTextView(view_colors("light"), left_path=l, right_path=r, scratch_dir=d)
    v.left_edit.setPlainText("same\n")
    v.right_edit.setPlainText("same\n")
    v._recompute()
    assert v.stats_label.text() == "两侧文本相同"
    v.cleanup()


def test_main_window_blank_card(qapp, tmp_path, monkeypatch):
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    assert mw.load_recents("text") == []  # 空白会话不得进最近列表
    w._on_card("blank")
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.BLANK_TEXT
    assert w.tabs.tabText(w.tabs.indexOf(s)).startswith("空白文本")
    assert w.stack.currentWidget() is w.tabs
    assert mw.load_recents("text") == []  # 创建后仍无最近记录
    d = s.scratch_dir
    w._close_session(w.tabs.indexOf(s))
    assert not os.path.isdir(d)  # 关闭即清理 scratch
    assert w._sessions == []
    assert w.stack.currentWidget() is w.home


def test_new_session_menu_blank(qapp, tmp_path, monkeypatch):
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    file_menu = w.menuBar().actions()[0].menu()
    new_menu = next(a for a in file_menu.actions() if a.menu() is not None).menu()
    acts = [a.text() for a in new_menu.actions()]
    assert "空白文本" in acts
    i_text, i_blank = acts.index("文本比较"), acts.index("空白文本")
    assert i_blank == i_text + 1  # 「文本比较」之后
    act = new_menu.actions()[i_blank]
    act.trigger()
    assert len(w._sessions) == 1 and w._sessions[0].kind is SessionKind.BLANK_TEXT
    w._close_session(w.tabs.indexOf(w._sessions[0]))
