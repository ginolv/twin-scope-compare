"""文本比较编辑器视图(10A 由一期空白文本视图泛化):防抖/高亮/另存为/载荷只读与预填。"""
from PySide6.QtGui import QColor

from twinscope.gui.blank_text_view import TextEditorView
from twinscope.gui.theme import view_colors


def _editor(left=(True, ""), right=(True, "")) -> TextEditorView:
    return TextEditorView(view_colors("light"), left, right)


def test_editor_recompute_highlights(qapp):
    v = _editor((True, "hello\n"), (True, "hello brave\n"))
    v.show()
    v._recompute()
    assert v.stats_label.text() != "" and "1" in v.stats_label.text()  # 1 个差异块
    # 替换块:两侧各有 1 行,行级染背景,颜色 = 变更黄(hunk_both)
    l_sel, r_sel = v.left_edit.extraSelections(), v.right_edit.extraSelections()
    assert len(l_sel) == len(r_sel) == 1
    assert l_sel[0].cursor.blockNumber() == 0 and r_sel[0].cursor.blockNumber() == 0
    assert l_sel[0].format.background().color() == QColor(view_colors("light").hunk_both)
    assert r_sel[0].format.background().color() == QColor(view_colors("light").hunk_both)


def test_editor_insert_only_highlight(qapp):
    v = _editor((True, "alpha\n"), (True, "alpha\nbeta\n"))  # 仅右侧多出一行
    v._recompute()
    # 仅右侧:右编辑器按 hunk_right 染第 2 行;左编辑器不得有任何选区
    assert v.left_edit.extraSelections() == []
    r_sel = v.right_edit.extraSelections()
    assert len(r_sel) == 1
    assert r_sel[0].cursor.blockNumber() == 1
    assert r_sel[0].format.background().color() == QColor(view_colors("light").hunk_right)


def test_editor_debounce_contract(qapp):
    v = _editor()
    assert v._debounce.interval() == 300
    assert v._debounce.isSingleShot()
    v.left_edit.setPlainText("typed\n")
    assert v._debounce.isActive()  # 编辑触发防抖,超时才重算


def test_editor_payload_readonly_prefill(qapp, tmp_path):
    f = tmp_path / "a.txt"
    f.write_text("file content\n", encoding="utf-8")
    v = _editor((False, "file content\n"), (True, "clip"))
    assert v.left_edit.isReadOnly() and v.left_edit.toPlainText() == "file content\n"
    assert not v.right_edit.isReadOnly() and v.right_edit.toPlainText() == "clip"


def test_editor_set_side_text_triggers_debounce(qapp):
    v = _editor()
    v.set_side_text("left", "replaced\n")
    assert v.left_edit.toPlainText() == "replaced\n"
    assert v._debounce.isActive()  # setPlainText → textChanged → 防抖
    v.set_side_text("right", "x", editable=False)
    assert v.right_edit.isReadOnly()


def test_editor_edits_do_not_accept_drops(qapp):
    v = _editor()
    v.show()
    # 文件拖入半区须由会话层统一处理,编辑器不得吞掉拖放事件
    assert not v.left_edit.acceptDrops()
    assert not v.right_edit.acceptDrops()


def test_save_as(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    v = _editor()
    v.left_edit.setPlainText("save me\n")
    target = tmp_path / "out.txt"
    v.save_as("left", str(target))
    assert target.read_text(encoding="utf-8") == "save me\n"


def test_save_as_decline_overwrite(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    v = _editor()
    target = tmp_path / "out.txt"
    target.write_text("old\n", encoding="utf-8")
    v.right_edit.setPlainText("new\n")
    v.save_as("right", str(target))
    assert target.read_text(encoding="utf-8") == "old\n"  # 拒绝覆盖,原文件未动


def test_no_capabilities(qapp):
    v = _editor()
    assert not (v.can_diff_nav or v.can_filter or v.can_reload)


def test_identical_text_stats(qapp):
    v = _editor((True, "same\n"), (True, "same\n"))
    v._recompute()
    assert v.stats_label.text() == "两侧文本相同"


def test_editor_set_font(qapp):
    v = _editor()
    v.set_font("Courier New", 13)
    assert v.left_edit.font().family() == "Courier New"
    assert v.left_edit.font().pointSize() == 13
