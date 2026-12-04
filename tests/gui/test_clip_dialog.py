"""文件对比(剪贴板侧)setup 对话框与主窗口入口测试(Task 6)。"""
from PySide6.QtWidgets import QApplication, QDialog, QDialogButtonBox

from twinscope.gui import main_window as mw
from twinscope.gui.session import SessionKind
from twinscope.gui.setup_dialogs import ClipSetupDialog


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    import time

    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


def _patch_exec(monkeypatch, configure=None, accepted: bool = True) -> None:
    """短路模态 exec():先按需配置对话框,再返回指定结果。"""
    code = QDialog.DialogCode.Accepted if accepted else QDialog.DialogCode.Rejected

    def fake_exec(self, *a, **k):
        if configure is not None:
            configure(self)
        return code

    monkeypatch.setattr(ClipSetupDialog, "exec", fake_exec)


def test_clip_dialog_validation(qapp):
    cb = QApplication.clipboard()
    cb.clear()
    dlg = ClipSetupDialog()
    dlg.combo_left.setEditText("")
    # 默认来源=文件 → OK 可用
    assert dlg.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    dlg.set_side_mode("left", "clipboard")
    dlg.set_side_mode("right", "file")
    assert not dlg.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()  # 左=剪贴板且为空
    cb.setText("内容")
    dlg.refresh_clipboard_state()
    assert dlg.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()


def test_clip_dialog_sources(qapp, tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x", encoding="utf-8")
    dlg = ClipSetupDialog()
    dlg.combo_left.setEditText(str(f))
    dlg.set_side_mode("left", "file")
    dlg.set_side_mode("right", "clipboard")
    l, r = dlg.sources()
    assert l == ("file", str(f))
    assert r == ("clipboard", None)


def test_clip_dialog_clipboard_preview(qapp):
    cb = QApplication.clipboard()
    cb.clear()
    dlg = ClipSetupDialog()
    # 空剪贴板:0 字符 + 为空提示
    assert "剪贴板:0 字符" in dlg.clip_info.text()
    assert "为空" in dlg.clip_info.text()
    cb.setText("内容")
    dlg.refresh_clipboard_state()
    assert "剪贴板:2 字符" in dlg.clip_info.text()
    assert "为空" not in dlg.clip_info.text()


def test_clip_dialog_empty_clipboard_red_hint(qapp):
    cb = QApplication.clipboard()
    cb.clear()
    dlg = ClipSetupDialog()
    dlg.set_side_mode("left", "clipboard")
    dlg.set_side_mode("right", "file")
    # 剪贴板侧 + 空剪贴板 → 提示红字
    assert "#d32f2f" in dlg.clip_info.styleSheet()
    # 恢复:剪贴板有文本 → 样式清除
    cb.setText("内容")
    dlg.refresh_clipboard_state()
    assert dlg.clip_info.styleSheet() == ""
    # 恢复:剪贴板仍为空,但侧切回文件 → 样式清除
    cb.clear()
    dlg.refresh_clipboard_state()
    assert "#d32f2f" in dlg.clip_info.styleSheet()
    dlg.set_side_mode("left", "file")
    assert dlg.clip_info.styleSheet() == ""


def test_clip_dialog_mode_switch_disables_path_combo(qapp):
    dlg = ClipSetupDialog()
    dlg.show()
    # 剪贴板侧不取路径:路径行随来源切换启用/禁用
    assert dlg.combo_right.isEnabled()
    dlg.set_side_mode("right", "clipboard")
    assert not dlg.combo_right.isEnabled()
    dlg.set_side_mode("right", "file")
    assert dlg.combo_right.isEnabled()


def test_clip_dialog_mode_combo_visible(qapp):
    # 回归:来源下拉必须真的出现在布局里(占位实现曾把下拉加进未挂载的布局)
    dlg = ClipSetupDialog()
    dlg.show()
    for side in ("left", "right"):
        mode = dlg._rows[side]["mode"]
        assert mode.isVisible()
        assert mode.count() == 2
        assert mode.itemText(0) == "文件" and mode.itemText(1) == "剪贴板"
        assert mode.currentIndex() == 0  # 默认来源=文件
    # set_side_mode 后下拉显示与内部状态一致
    dlg.set_side_mode("left", "clipboard")
    assert dlg._rows["left"]["mode"].currentIndex() == 1


def test_clip_card_cancel_creates_no_session(qapp, monkeypatch):
    _patch_exec(monkeypatch, accepted=False)
    w = mw.MainWindow()
    w._on_card("clip")
    assert w._sessions == []
    assert w.stack.currentWidget() is w.home


def test_clip_card_accept_creates_file_clip_session(qapp, tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("hello world\n", encoding="utf-8")
    QApplication.clipboard().setText("hello brave world")

    def configure(d):
        d.combo_left.setEditText(str(f))
        d.set_side_mode("right", "clipboard")

    _patch_exec(monkeypatch, configure)
    w = mw.MainWindow()
    w._on_card("clip")
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.FILE_CLIP
    assert w.tabs.tabText(w.tabs.indexOf(s)) == "文件对比 1"
    assert w.stack.currentWidget() is w.tabs
    # 剪贴板文本已在主线程捕获进参数,worker 不再触碰 QClipboard
    assert s.params[0] == ("file", str(f))
    assert s.params[1] == ("clipboard", "hello brave world")
    _wait_until(lambda: s.text_view.left.result is not None, qapp)
    assert s.text_view.left.result.diff_lines == 2
    w._close_session(w.tabs.indexOf(s))
    assert w._sessions == []


def test_clip_card_empty_clipboard_rejected(qapp, tmp_path, monkeypatch):
    QApplication.clipboard().clear()
    f = tmp_path / "a.txt"
    f.write_text("t", encoding="utf-8")

    def configure(d):
        d.combo_right.setEditText(str(f))
        d.set_side_mode("left", "clipboard")

    _patch_exec(monkeypatch, configure)
    w = mw.MainWindow()
    w._on_card("clip")
    assert w._sessions == []  # 空剪贴板侧被入口守卫拦下
    assert w.statusBar().currentMessage() == "剪贴板为空,无法比较"


def test_clip_menu_entry_wired(qapp, tmp_path, monkeypatch):
    f = tmp_path / "a.txt"
    f.write_text("same\n", encoding="utf-8")
    QApplication.clipboard().setText("same\n")

    def configure(d):
        d.combo_left.setEditText(str(f))
        d.set_side_mode("right", "clipboard")

    _patch_exec(monkeypatch, configure)
    w = mw.MainWindow()
    file_menu = w.menuBar().actions()[0].menu()
    new_menu = next(a for a in file_menu.actions() if a.menu() is not None).menu()
    acts = [a.text() for a in new_menu.actions()]
    assert "文件对比" in acts
    next(a for a in new_menu.actions() if a.text() == "文件对比").trigger()
    assert len(w._sessions) == 1 and w._sessions[0].kind is SessionKind.FILE_CLIP
    w._close_session(w.tabs.indexOf(w._sessions[0]))
