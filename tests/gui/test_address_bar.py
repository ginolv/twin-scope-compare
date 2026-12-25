"""对比对象地址条(五期追加需求 §8.2)+ 文本会话默认空白来源。"""
from __future__ import annotations

from twinscope.gui.address_bar import (
    BLANK_LABEL,
    CLIPBOARD_LABEL,
    AddressBar,
    source_label,
)
from twinscope.gui.session import FolderSession, SideSource, TextCompareSession
from twinscope.gui.theme import view_colors


def _folder_session(tmp_path) -> tuple[FolderSession, str, str]:
    a = tmp_path / "a_dir"
    b = tmp_path / "b_dir"
    a.mkdir()
    b.mkdir()
    s = FolderSession(view_colors("light"))
    s.left_root = str(a)
    s.right_root = str(b)
    return s, str(a), str(b)


def test_source_label_branches(qapp):
    assert source_label("file", "/x/y.txt") == "/x/y.txt"
    assert source_label("file", "") == BLANK_LABEL
    assert source_label("clipboard", "剪贴内容") == CLIPBOARD_LABEL
    assert source_label("blank", "/tmp/scratch") == BLANK_LABEL


def test_address_bar_elides_long_path_and_keeps_tooltip(qapp):
    bar = AddressBar(2)
    bar.resize(300, 24)
    bar.show()
    qapp.processEvents()
    bar.set_addresses(("A" * 200, "短"))
    qapp.processEvents()
    first, second = bar.labels
    assert first.text() != "A" * 200 and "…" in first.text()
    assert first.toolTip() == "A" * 200  # 全文在 tooltip
    assert second.text() == "短"
    assert second.toolTip() == "短"


def test_folder_session_shows_roots_and_refreshes(qapp, tmp_path):
    s, a, b = _folder_session(tmp_path)
    s.show()
    qapp.processEvents()
    tips = [lab.toolTip() for lab in s.address_bar.labels]
    assert a in tips and b in tips
    c = tmp_path / "c_dir"
    c.mkdir()
    s.right_root = str(c)
    qapp.processEvents()
    tips = [lab.toolTip() for lab in s.address_bar.labels]
    assert str(c) in tips and b not in tips


def test_text_session_addresses_by_source(qapp, tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x", encoding="utf-8")
    s = TextCompareSession(
        view_colors("light"), SideSource.file(str(f)), SideSource.blank("/tmp/scratch")
    )
    s.show()
    qapp.processEvents()
    tips = [lab.toolTip() for lab in s.address_bar.labels]
    assert tips[0] == str(f)
    assert tips[1] == BLANK_LABEL
    s._set_side_src("right", SideSource.clipboard("剪贴内容"))
    qapp.processEvents()
    assert s.address_bar.labels[1].toolTip() == CLIPBOARD_LABEL


def test_text_compare_dialog_defaults_to_blank(qapp):
    from twinscope.gui.setup_dialogs import TextCompareSetupDialog

    dlg = TextCompareSetupDialog()
    assert dlg._modes == {"left": "blank", "right": "blank"}
    for side in ("left", "right"):
        assert dlg._rows[side]["mode"].currentIndex() == 2
    lp, rp = dlg.sources()
    assert lp == SideSource.blank("") and rp == SideSource.blank("")