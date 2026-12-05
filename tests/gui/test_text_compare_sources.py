"""10A 文本比较三源 setup(文件/粘贴板/空白)与入口收敛(行为矩阵 5/8 + recents 规则)。"""
import os
import time

from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox

from twinscope.gui import main_window as mw
from twinscope.gui.session import SessionKind, SideSource
from twinscope.gui.setup_dialogs import TextCompareSetupDialog


def _ok(dlg):
    return dlg.buttons.button(QDialogButtonBox.StandardButton.Ok)


def _patch_exec(monkeypatch, configure=None, accepted: bool = True) -> None:
    """短路模态 exec():先按需配置对话框,再返回指定结果。"""
    code = QDialog.DialogCode.Accepted if accepted else QDialog.DialogCode.Rejected

    def fake_exec(self, *a, **k):
        if configure is not None:
            configure(self)
        return code

    monkeypatch.setattr(TextCompareSetupDialog, "exec", fake_exec)


def _wait_until(pred, qapp, timeout_s: float = 5.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


# ---- 三源下拉与联动控件 ----

def test_dialog_three_source_modes_with_linked_controls(qapp):
    dlg = TextCompareSetupDialog()
    dlg.show()
    for side in ("left", "right"):
        mode = dlg._rows[side]["mode"]
        assert mode.isVisible()
        assert mode.count() == 3
        assert [mode.itemText(i) for i in range(3)] == ["文件", "粘贴板", "空白"]
        assert mode.currentIndex() == 0  # 默认来源=文件
        assert dlg._rows[side]["row"].isVisible()  # 文件 → 路径选择器
        assert not dlg._rows[side]["clip_label"].isVisible()
    # 切剪贴板 → 路径行隐藏,字符数预览显示
    dlg.set_side_mode("left", "clipboard")
    assert not dlg._rows["left"]["row"].isVisible()
    assert dlg._rows["left"]["clip_label"].isVisible()
    # 切空白 → 无需输入(两者皆隐)
    dlg.set_side_mode("left", "blank")
    assert not dlg._rows["left"]["row"].isVisible()
    assert not dlg._rows["left"]["clip_label"].isVisible()


def test_dialog_clipboard_preview_char_count(qapp):
    cb = QApplication.clipboard()
    cb.clear()
    dlg = TextCompareSetupDialog()
    dlg.set_side_mode("right", "clipboard")
    assert "剪贴板:0 字符" in dlg._rows["right"]["clip_label"].text()
    cb.setText("内容")
    dlg.refresh_state()
    assert "剪贴板:2 字符" in dlg._rows["right"]["clip_label"].text()


def test_sources_mapping(qapp, tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x", encoding="utf-8")
    dlg = TextCompareSetupDialog()
    dlg.combo_left.setEditText(str(f))
    dlg.set_side_mode("right", "clipboard")
    dlg.set_side_mode("left", "file")
    l, r = dlg.sources()
    assert l == SideSource.file(str(f))
    assert r == SideSource.clipboard("")  # 占位:主线程创建会话时快照
    dlg.set_side_mode("left", "blank")
    l, _ = dlg.sources()
    assert l == SideSource.blank("")  # 占位:主线程创建会话时分配 scratch


# ---- 矩阵 5:即时校验(空剪贴板红字禁用,迁移自 T6;文件侧路径不存在红字禁用,新增) ----

def test_empty_clipboard_side_red_hint_and_ok_disabled(qapp, tmp_path):
    cb = QApplication.clipboard()
    cb.clear()
    dlg = TextCompareSetupDialog()
    # 默认两侧=文件且路径为空 → OK 禁用(未选择文件)
    assert not _ok(dlg).isEnabled()
    # 选剪贴板侧且剪贴板为空 → 红字 + 禁用
    QApplication.clipboard().clear()
    dlg.set_side_mode("left", "clipboard")
    dlg.set_side_mode("right", "blank")
    assert not _ok(dlg).isEnabled()
    assert "#d32f2f" in dlg._rows["left"]["hint"].styleSheet()
    assert "为空" in dlg._rows["left"]["hint"].text()
    # 剪贴板有文本 → 恢复可用,红字清除
    cb.setText("内容")
    dlg.refresh_state()
    assert _ok(dlg).isEnabled()
    assert dlg._rows["left"]["hint"].styleSheet() == ""
    # 剪贴板仍为空但侧切回文件(有效路径)→ 提示随来源切换消除
    good = tmp_path / "good.txt"
    good.write_text("x", encoding="utf-8")
    dlg.combo_left.setEditText(str(good))
    cb.clear()
    dlg.set_side_mode("left", "file")
    assert "#d32f2f" not in dlg._rows["left"]["hint"].styleSheet()
    assert _ok(dlg).isEnabled()


def test_clipboard_side_empty_ok_disabled_but_blank_only_enabled(qapp):
    QApplication.clipboard().clear()
    dlg = TextCompareSetupDialog()
    dlg.set_side_mode("left", "blank")
    dlg.set_side_mode("right", "blank")
    assert _ok(dlg).isEnabled()  # 双空白无需输入 → 可比较


def test_file_side_nonexistent_path_red_hint_and_ok_disabled(qapp, tmp_path):
    dlg = TextCompareSetupDialog()
    missing = tmp_path / "missing.txt"
    good = tmp_path / "good.txt"
    good.write_text("x", encoding="utf-8")
    dlg.combo_left.setEditText(str(missing))
    dlg.combo_right.setEditText(str(good))
    assert not _ok(dlg).isEnabled()
    assert "#d32f2f" in dlg._rows["left"]["hint"].styleSheet()
    assert "文件不存在" in dlg._rows["left"]["hint"].text()
    # 改为存在文件 → 恢复
    dlg.combo_left.setEditText(str(good))
    assert _ok(dlg).isEnabled()
    assert dlg._rows["left"]["hint"].styleSheet() == ""


# ---- 矩阵 8:入口收敛(新建菜单六项;空白文本/文件对比移除,三方 10C/表格 phase2§5 加入) ----

def test_new_session_menu_four_entries(qapp):
    w = mw.MainWindow()
    file_menu = w.menuBar().actions()[0].menu()
    new_menu = next(a for a in file_menu.actions() if a.menu() is not None).menu()
    acts = [a.text() for a in new_menu.actions()]
    assert acts == ["文件夹比较", "文件比较", "文本比较", "表格比较", "三方文件比较", "图片比较"]
    assert "空白文本" not in acts
    assert "文件对比" not in acts


def test_menu_file_compare_entry_creates_text_session(qapp, tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    g = tmp_path / "b.txt"
    f.write_text("x\n", encoding="utf-8")
    g.write_text("y\n", encoding="utf-8")

    class _StubDlg:
        DialogCode = QDialog.DialogCode

        def __init__(self, parent=None) -> None:
            self.left_path = str(f)
            self.right_path = str(g)

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(mw, "FileCompareSetupDialog", _StubDlg)
    w = mw.MainWindow()
    file_menu = w.menuBar().actions()[0].menu()
    new_menu = next(a for a in file_menu.actions() if a.menu() is not None).menu()
    next(a for a in new_menu.actions() if a.text() == "文件比较").trigger()
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TEXT  # 文件比较入口 → TEXT(富视图)
    assert s.text_view is not None


def test_menu_text_compare_entry_creates_text_compare_session(qapp, monkeypatch):
    QApplication.clipboard().setText("clip text")

    def configure(d):
        d.set_side_mode("left", "clipboard")
        d.set_side_mode("right", "blank")

    _patch_exec(monkeypatch, configure)
    w = mw.MainWindow()
    file_menu = w.menuBar().actions()[0].menu()
    new_menu = next(a for a in file_menu.actions() if a.menu() is not None).menu()
    next(a for a in new_menu.actions() if a.text() == "文本比较").trigger()
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TEXT_COMPARE  # 文本比较入口 → TEXT_COMPARE
    assert s.editor_view is not None  # 含剪贴板/空白侧 → 编辑器视图
    w._close_session(w.tabs.indexOf(s))


def test_compare_card_cancel_creates_no_session(qapp, monkeypatch):
    _patch_exec(monkeypatch, accepted=False)
    w = mw.MainWindow()
    w._on_card("compare")
    assert w._sessions == []
    assert w.stack.currentWidget() is w.home


def test_compare_card_accept_clipboard_side_snapshots_in_main_thread(qapp, tmp_path, monkeypatch):
    f = str(tmp_path / "a.txt")
    with open(f, "w", encoding="utf-8") as fh:
        fh.write("hello world\n")
    QApplication.clipboard().setText("hello brave world")

    def configure(dlg):
        dlg.combo_left.setEditText(f)
        dlg.set_side_mode("right", "clipboard")

    _patch_exec(monkeypatch, configure)
    w = mw.MainWindow()
    w._on_card("compare")
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TEXT_COMPARE
    assert s.l_src == SideSource.file(f)
    assert s.r_src == SideSource.clipboard("hello brave world")  # 快照已捕获进来源
    assert s.editor_view.right_edit.toPlainText() == "hello brave world"
    w._close_session(w.tabs.indexOf(s))


def test_compare_card_empty_clipboard_rejected(qapp, monkeypatch):
    QApplication.clipboard().clear()

    def configure(dlg):
        dlg.set_side_mode("left", "clipboard")
        dlg.set_side_mode("right", "clipboard")

    _patch_exec(monkeypatch, configure)
    w = mw.MainWindow()
    w._on_card("compare")
    assert w._sessions == []  # 空剪贴板侧被入口守卫拦下
    assert w.statusBar().currentMessage() == "剪贴板为空,无法比较"


def test_compare_card_blank_blank_editor_and_scratch_cleaned_on_close(qapp, monkeypatch):
    """矩阵 3+9(窗口层):空白+空白 → 双侧可编辑;关闭 tab 即清理 scratch。"""

    _patch_exec(monkeypatch, lambda dlg: (dlg.set_side_mode("left", "blank"),
                                          dlg.set_side_mode("right", "blank")))
    w = mw.MainWindow()
    w._on_card("compare")
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TEXT_COMPARE
    assert s.editor_view is not None
    assert not s.editor_view.left_edit.isReadOnly()
    assert not s.editor_view.right_edit.isReadOnly()
    assert s.editor_view.stats_label.text() == "键入后自动比较"  # 原空白文本行为保持
    assert mw.load_recents("text") == []  # 空白会话不进最近列表
    d1 = os.path.dirname(s.l_src.value)
    d2 = os.path.dirname(s.r_src.value)
    w._close_session(w.tabs.indexOf(s))
    assert not os.path.isdir(d1) and not os.path.isdir(d2)  # 关闭即清理 scratch
    assert w.stack.currentWidget() is w.home


# ---- recents 规则(10A):仅双文件来源进最近列表 ----

def _two_files(tmp_path):
    f1 = tmp_path / "1.txt"
    f2 = tmp_path / "2.txt"
    f1.write_text("a\n", encoding="utf-8")
    f2.write_text("b\n", encoding="utf-8")
    return str(f1), str(f2)


def test_recents_pushed_for_text_double_file(qapp, tmp_path):
    f1, f2 = _two_files(tmp_path)
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(f1), SideSource.file(f2), kind=SessionKind.TEXT)
    assert mw.load_recents("text") == [f2, f1]  # 双文件来源 → 进


def test_recents_pushed_for_text_compare_double_file(qapp, tmp_path):
    f1, f2 = _two_files(tmp_path)
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(f1), SideSource.file(f2))
    assert mw.load_recents("text") == [f2, f1]  # TEXT_COMPARE 双文件 → 进


def test_recents_not_pushed_with_clipboard_or_blank_side(qapp, tmp_path):
    f1, _f2 = _two_files(tmp_path)
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(f1), SideSource.clipboard("clip"))
    assert mw.load_recents("text") == []  # 含剪贴板侧 → 不进
    w._create_text_session(SideSource.clipboard("clip"), SideSource.blank(""))
    assert mw.load_recents("text") == []  # 含空白侧 → 不进
    for s in list(w._sessions):
        w._close_session(w.tabs.indexOf(s))


def test_recents_after_drop_flip_to_double_file(qapp, tmp_path):
    """文本比较(编辑器)拖放升级为双文件来源 → 重比时进最近列表。"""
    f1, _ = _two_files(tmp_path)
    f3 = tmp_path / "3.txt"
    f3.write_text("c\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(f1), SideSource.clipboard("clip"))
    assert mw.load_recents("text") == []
    s = w._sessions[0]
    s.set_confirm_switch(lambda side, path: True)
    assert s.handle_drop(str(f3), "right") == "ok-text"  # 双文件 → 升级富视图并重比
    assert mw.load_recents("text") == [str(f3), f1]
    w._close_session(w.tabs.indexOf(s))
