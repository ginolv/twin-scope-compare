"""Task 8/10A:F5 按需重新加载(按会话类型与来源分派:file 重读/clipboard 重取/blank no-op)。"""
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


def _write_png(path, w=4, h=4, color=(255, 0, 0, 255)):
    from PySide6.QtGui import QColor, QImage

    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    img.fill(QColor(*color))
    assert img.save(str(path))


def test_text_session_reload_after_file_change(qapp, tmp_path):
    l = tmp_path / "a.txt"
    r = tmp_path / "b.txt"
    l.write_text("one\n", encoding="utf-8")
    r.write_text("one\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(str(l)), SideSource.file(str(r)), kind=SessionKind.TEXT)
    _wait_until(lambda: w._sessions[0].text_view.left.result is not None, qapp)
    assert w._sessions[0].text_view.left.result.identical
    l.write_text("one\ntwo\n", encoding="utf-8")
    w._reload_current("both")
    _wait_until(lambda: not w._sessions[0].text_view.left.result.identical, qapp)


def test_text_session_reload_left_side_only(qapp, tmp_path):
    l = tmp_path / "a.txt"
    r = tmp_path / "b.txt"
    l.write_text("one\n", encoding="utf-8")
    r.write_text("one\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(str(l)), SideSource.file(str(r)), kind=SessionKind.TEXT)
    _wait_until(lambda: w._sessions[0].text_view.left.result is not None, qapp)
    assert w.act_reload.isEnabled()  # 文件比较会话具备 can_reload → 工具栏动作可用
    l.write_text("x\n", encoding="utf-8")
    w._reload_current("left")
    _wait_until(lambda: not w._sessions[0].text_view.left.result.identical, qapp)


def test_clipboard_side_reload_rereads_clipboard(qapp, tmp_path):
    """10A:剪贴板侧 F5 → 重取当前剪贴板并替换编辑器内容(编辑丢失 = 重置)。"""
    from PySide6.QtWidgets import QApplication

    f = tmp_path / "a.txt"
    f.write_text("from file\n", encoding="utf-8")
    QApplication.clipboard().setText("from clipboard v1")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(str(f)), SideSource.clipboard("from clipboard v1"))
    assert w._sessions[0].editor_view is not None  # 含剪贴板侧 → 编辑器视图
    ev = w._sessions[0].editor_view
    assert ev.right_edit.toPlainText() == "from clipboard v1"
    QApplication.clipboard().setText("from clipboard v2\nextra\n")
    w._reload_current("both")
    deadline = time.time() + 5
    while time.time() < deadline:
        qapp.processEvents()
        if ev.right_edit.toPlainText() == "from clipboard v2\nextra\n":
            break
        time.sleep(0.02)
    assert ev.right_edit.toPlainText() == "from clipboard v2\nextra\n"  # 内容被剪贴板快照替换
    assert ev.left_edit.toPlainText() == "from file\n"  # 文件侧只读预填不变


def test_editor_reload_single_side_only_touches_that_side(qapp, tmp_path):
    """10A:Shift+F5/Ctrl+F5 单侧语义在编辑器视图保持(只动被重载的一侧)。"""
    from PySide6.QtWidgets import QApplication

    f = tmp_path / "a.txt"
    f.write_text("v1\n", encoding="utf-8")
    QApplication.clipboard().setText("c1")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(str(f)), SideSource.clipboard("c1"))
    ev = w._sessions[0].editor_view
    ev.right_edit.setPlainText("user edit")  # 该侧编辑不应被左侧重载波及
    f.write_text("v1\nv2\n", encoding="utf-8")
    w._reload_current("left")  # Shift+F5
    deadline = time.time() + 5
    while time.time() < deadline:
        qapp.processEvents()
        if ev.left_edit.toPlainText() == "v1\nv2\n":
            break
        time.sleep(0.02)
    assert ev.left_edit.toPlainText() == "v1\nv2\n"  # 文件侧重读
    assert ev.right_edit.toPlainText() == "user edit"  # 另一侧不受影响
    QApplication.clipboard().setText("c2")
    w._reload_current("right")  # Ctrl+F5
    deadline = time.time() + 5
    while time.time() < deadline:
        qapp.processEvents()
        if ev.right_edit.toPlainText() == "c2":
            break
        time.sleep(0.02)
    assert ev.right_edit.toPlainText() == "c2"  # 剪贴板侧重取替换(编辑丢失 = 重置)
    assert ev.left_edit.toPlainText() == "v1\nv2\n"


def test_folder_session_reload_rescans(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    for side in (l, r):
        side.mkdir()
    (l / "a.txt").write_text("1", encoding="utf-8")
    (r / "a.txt").write_text("1", encoding="utf-8")
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    _wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 1, qapp)
    (r / "new.txt").write_text("n", encoding="utf-8")
    w._reload_current("both")
    _wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 2, qapp)


def test_folder_reload_preserves_expansion_selection_filter(qapp, tmp_path):
    """重扫后保留用户折叠、行选中与过滤状态(仍存在的行)。"""
    from PySide6.QtCore import QItemSelectionModel

    l = tmp_path / "l"
    r = tmp_path / "r"
    for side in (l, r):
        side.mkdir()
    for name in ("d1", "d2"):
        (l / name).mkdir()
        (r / name).mkdir()
        (l / name / "x.txt").write_text("1", encoding="utf-8")
        (r / name / "x.txt").write_text("1", encoding="utf-8")
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    session = w._sessions[0]
    v = session.folder_view
    _wait_until(lambda: v.model().rowCount() == 2, qapp)
    # 用户折叠 d1、选中 d2、隐藏「仅右侧」
    session.filter_state = (True, True, True, False)
    v.collapse(v.model().index_of_relpath("d1"))
    flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
    v.selectionModel().select(v.model().index_of_relpath("d2"), flags)
    assert not v.isExpanded(v.model().index_of_relpath("d1"))
    (l / "new.txt").write_text("n", encoding="utf-8")  # 仅左侧 → 过滤可见
    (r / "ronly.txt").write_text("q", encoding="utf-8")  # 仅右侧 → 过滤隐藏
    w._reload_current("both")
    _wait_until(lambda: v.model().rowCount() == 3, qapp)
    m = v.model()
    assert not v.isExpanded(m.index_of_relpath("d1"))  # 折叠保留
    assert v.isExpanded(m.index_of_relpath("d2"))
    rels = [i.internalPointer().row.relpath for i in v.selectionModel().selectedRows()]
    assert rels == ["d2"]  # 选中保留
    assert session.filter_state == (True, True, True, False)  # 过滤保留


def test_folder_reload_keeps_new_dirs_expanded(qapp, tmp_path):
    """重扫后新增目录保持展开;捕获时已存在的目录按捕获时的展开/折叠状态恢复。"""
    l = tmp_path / "l"
    r = tmp_path / "r"
    for side in (l, r):
        side.mkdir()
    for name in ("d1", "d2"):
        (l / name).mkdir()
        (r / name).mkdir()
        (l / name / "x.txt").write_text("1", encoding="utf-8")
        (r / name / "x.txt").write_text("1", encoding="utf-8")
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    session = w._sessions[0]
    v = session.folder_view
    _wait_until(lambda: v.model().rowCount() == 2, qapp)
    # 用户折叠已存在的 d1(d2 保持展开)
    v.collapse(v.model().index_of_relpath("d1"))
    assert not v.isExpanded(v.model().index_of_relpath("d1"))
    assert v.isExpanded(v.model().index_of_relpath("d2"))
    # 捕获时尚不存在的新子目录 → 重扫后应保持展开(而非被折叠)
    (l / "dnew").mkdir()
    (l / "dnew" / "n.txt").write_text("n", encoding="utf-8")
    w._reload_current("both")
    _wait_until(lambda: v.model().rowCount() == 3, qapp)
    m = v.model()
    assert v.isExpanded(m.index_of_relpath("dnew"))  # 新增目录保持展开
    assert not v.isExpanded(m.index_of_relpath("d1"))  # 捕获时已折叠 → 保持折叠
    assert v.isExpanded(m.index_of_relpath("d2"))  # 捕获时已展开 → 保持展开


def test_image_session_reload_redecodes(qapp, tmp_path):
    lp = tmp_path / "a.png"
    rp = tmp_path / "b.png"
    _write_png(lp)
    _write_png(rp)
    w = mw.MainWindow()
    w._create_image_session(str(lp), str(rp))
    session = w._sessions[0]
    _wait_until(lambda: session._result is not None, qapp)
    assert session._result.diff_count == 0
    _write_png(rp, color=(0, 255, 0, 255))  # 改右图内容
    w._reload_current("both")  # 图片会话仅整对重载(重新解码两侧)
    _wait_until(lambda: session._result is not None and session._result.diff_count == 16, qapp)


def test_reload_vanished_file_surfaces_error_without_crash(qapp, tmp_path, monkeypatch):
    l = tmp_path / "a.txt"
    r = tmp_path / "b.txt"
    l.write_text("one\n", encoding="utf-8")
    r.write_text("one\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(str(l)), SideSource.file(str(r)), kind=SessionKind.TEXT)
    _wait_until(lambda: w._sessions[0].text_view.left.result is not None, qapp)
    l.unlink()
    shown = []
    monkeypatch.setattr(w, "_show_error", lambda title, msg: shown.append(title))
    w._reload_current("both")
    _wait_until(lambda: shown == ["文本比较失败"], qapp)
    assert w._sessions  # 会话仍在,未崩溃


def test_reload_action_disabled_for_blank_blank(qapp):
    """双空白侧无重载语义 → 工具栏重新加载禁用(10A)。"""
    from twinscope.gui.session import TextCompareSession
    from twinscope.gui.theme import view_colors

    w = mw.MainWindow()
    v = TextCompareSession(view_colors("light"), SideSource.blank(""), SideSource.blank(""))
    w._add_session(v)
    w._update_action_context()
    assert not w.act_reload.isEnabled()
    assert not v.can_reload
    # 但含 file/clipboard 侧的编辑器会话可重载
    v2 = TextCompareSession(view_colors("light"), SideSource.clipboard("x"), SideSource.blank(""))
    assert v2.can_reload
    v.cleanup()
    v2.cleanup()


def test_reload_actions_and_shortcuts_installed(qapp):
    from PySide6.QtGui import QShortcut

    w = mw.MainWindow()
    assert w.act_reload.text() == "重新加载"
    assert not w.act_reload.isEnabled()  # 首页无会话 → 禁用
    keys = {s.key().toString() for s in w.findChildren(QShortcut)}
    assert {"F5", "Shift+F5", "Ctrl+F5"} <= keys
