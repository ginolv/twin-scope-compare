"""Task 9:鼠标拖放(纯函数决策 + 会话内半区补侧/重设根)。"""

from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent

from twinscope.gui import main_window as mw
from twinscope.gui.drops import classify_drop, side_at_x
from twinscope.gui.home import HomeWidget
from twinscope.gui.session import (
    FolderSession,
    SessionKind,
    SideSource,
    TextCompareSession,
)
from twinscope.gui.theme import view_colors
from tests.gui.helpers import make_mw, stub_dialog, stub_question as _stub_question, wait_until


def test_two_folders(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert classify_drop([str(a), str(b)]) == ("folder-session", str(a), str(b))


def test_two_files(tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("x")
    b.write_text("y")
    assert classify_drop([str(a), str(b)]) == ("text-session", str(a), str(b))


def test_single_folder_and_single_file(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    assert classify_drop([str(a)]) == ("setup-folder", str(a))
    f = tmp_path / "f.txt"
    f.write_text("x")
    assert classify_drop([str(f)]) == ("setup-text", str(f))


def test_mixed_and_extra(tmp_path):
    a = tmp_path / "a"
    f = tmp_path / "f.txt"
    a.mkdir()
    f.write_text("x")
    assert classify_drop([str(a), str(f)]) == ("mixed",)
    assert classify_drop([]) == ("ignore",)


def test_side_at_x():
    assert side_at_x(800, 100) == "left"
    assert side_at_x(800, 700) == "right"


def test_folder_session_handle_drop(qapp, tmp_path):
    from twinscope.gui.session import FolderSession
    from twinscope.gui.theme import view_colors

    lp = tmp_path / "l"
    rp = tmp_path / "r"
    other = tmp_path / "other"
    for d in (lp, rp, other):
        d.mkdir()
    s = FolderSession(view_colors("light"))
    s.left_root, s.right_root = str(lp), str(rp)
    assert s.handle_drop(str(other), "right") == "ok-folder"
    assert s.right_root == str(other)
    assert s.handle_drop(str(tmp_path / "file.txt"), "left") == "hint-folder-only"


def test_folder_session_pending_root_and_cancel_guard(qapp, tmp_path):
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    other = tmp_path / "other"
    for d in (lp, rp, other):
        d.mkdir()
    s = FolderSession(view_colors("light"))
    s.left_root, s.right_root = str(lp), str(rp)
    assert s.cancel_root_reset() == ""  # 无待回滚 → 安全 no-op
    assert s.left_root == str(lp) and s.right_root == str(rp)
    s.handle_drop(str(other), "right")
    assert s._pending_root == ("right", str(rp))  # 替换前捕获旧根,供拒绝时回滚
    assert s.cancel_root_reset() == "已取消重设根目录"
    assert s.right_root == str(rp) and s._pending_root is None
    s.handle_drop(str(other), "left")
    assert s._pending_root == ("left", str(lp))
    assert s.cancel_root_reset() == "已取消重设根目录"
    assert s.left_root == str(lp) and s._pending_root is None


def test_text_session_handle_drop(qapp, tmp_path):
    from twinscope.gui.session import SessionKind, SideSource, TextCompareSession
    from twinscope.gui.theme import view_colors

    old = tmp_path / "old.txt"
    new = tmp_path / "new.txt"
    old.write_text("o\n")
    new.write_text("n\n")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(old)),
                           SideSource.file(str(old)), kind=SessionKind.TEXT)
    s.set_drop_handler(lambda side, path: None)  # 主窗口接线钩子(重载由主窗口执行)
    assert s.handle_drop(str(new), "right") == "ok-text"
    assert s.r_src == SideSource.file(str(new))
    d = tmp_path / "d"
    d.mkdir()
    assert s.handle_drop(str(d), "left") == "hint-folder-only"


# ---- 以下为接线测试:合成 QMimeData 直接调用 dropEvent(无需真实 OS 拖拽) ----


def _url_mime(paths: list[str]) -> QMimeData:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
    return mime


def _raw_uri_mime(paths: list[str]) -> QMimeData:
    mime = QMimeData()
    raw = "\r\n".join(QUrl.fromLocalFile(p).toString() for p in paths)
    mime.setData("text/uri-list", raw.encode("utf-8"))
    return mime


_MIME_KEEP_ALIVE: list[QMimeData] = []


def _drop_ev(mime: QMimeData, x: float = 10.0):
    # 手动构造的 QDropEvent 不拥有 mime 数据;Python 包装一旦回收,
    # ev.mimeData() 即悬垂崩溃(PySide6 6.12.1 实测),故测试内显式保活
    _MIME_KEEP_ALIVE.append(mime)
    return QDropEvent(
        QPointF(x, 10), Qt.DropAction.CopyAction, mime,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QEvent.Type.Drop,
    )


def _enter_ev(mime: QMimeData):
    from PySide6.QtGui import QDragEnterEvent

    _MIME_KEEP_ALIVE.append(mime)  # 同 _drop_ev:防 Python 包装被回收致悬垂
    return QDragEnterEvent(
        QPointF(10, 10), Qt.DropAction.CopyAction, mime,
        Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
    )


def test_home_accepts_drops_and_emits_decision(qapp, tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    home = HomeWidget()
    assert home.acceptDrops()
    got = []
    home.homeDropped.connect(got.append)
    home.dropEvent(_drop_ev(_url_mime([str(a), str(b)])))
    assert got == [("folder-session", str(a), str(b))]  # 拖放顺序即左右顺序


def test_home_drop_raw_uri_list(qapp, tmp_path):
    f1 = tmp_path / "1.txt"
    f2 = tmp_path / "2.txt"
    f1.write_text("x")
    f2.write_text("y")
    home = HomeWidget()
    got = []
    home.homeDropped.connect(got.append)
    home.dropEvent(_drop_ev(_raw_uri_mime([str(f1), str(f2)])))
    assert got == [("text-session", str(f1), str(f2))]


def test_home_drop_judges_first_two_urls(qapp, tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    c = tmp_path / "c"
    for d in (a, b, c):
        d.mkdir()
    home = HomeWidget()
    got = []
    home.homeDropped.connect(got.append)
    home.dropEvent(_drop_ev(_url_mime([str(a), str(b), str(c)])))
    assert got == [("folder-session", str(a), str(b))]


def test_home_drag_enter_accepts_only_urls(qapp):
    home = HomeWidget()
    ev = _enter_ev(_url_mime(["C:/whatever"]))
    home.dragEnterEvent(ev)
    accepted = ev.isAccepted()  # 断言取普通值,避免 pytest saferepr 复现 Qt 事件对象
    assert accepted
    ev2 = _enter_ev(QMimeData())  # 无 URL(如纯文本)→ 不接受
    home.dragEnterEvent(ev2)
    rejected = not ev2.isAccepted()
    assert rejected


def test_home_drop_mixed_shows_incompatible_message(qapp, tmp_path):
    a = tmp_path / "a"
    f = tmp_path / "f.txt"
    a.mkdir()
    f.write_text("x")
    w = mw.MainWindow()
    w.home.dropEvent(_drop_ev(_url_mime([str(a), str(f)])))
    assert w.statusBar().currentMessage() == "文件夹与文件不能互相比较"
    assert w._sessions == []


def test_home_drop_two_folders_creates_folder_session(qapp, tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    (a / "x.txt").write_text("1", encoding="utf-8")
    (b / "x.txt").write_text("1", encoding="utf-8")
    w = mw.MainWindow()
    w.show()
    w.home.dropEvent(_drop_ev(_url_mime([str(a), str(b)])))
    assert len(w._sessions) == 1
    assert w.stack.currentWidget() is w.tabs
    assert w._sessions[0].left_root == str(a)  # 拖放顺序:左 → 右
    assert w._sessions[0].right_root == str(b)
    wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 1, qapp)


def test_home_drop_two_files_creates_text_session(qapp, tmp_path):
    f1 = tmp_path / "1.txt"
    f2 = tmp_path / "2.txt"
    f1.write_text("same\n", encoding="utf-8")
    f2.write_text("same\n", encoding="utf-8")
    w = mw.MainWindow()
    w.home.dropEvent(_drop_ev(_url_mime([str(f1), str(f2)])))
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TEXT  # 首页矩阵不变:文件+文件 → 文件比较(富视图)
    assert s.l_src == SideSource.file(str(f1)) and s.r_src == SideSource.file(str(f2))
    wait_until(lambda: s.text_view.left.result is not None, qapp)
    assert s.text_view.left.result.identical


def test_home_drop_single_folder_prefills_folder_dialog(qapp, tmp_path, monkeypatch):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    created = []
    stub_dialog(
        monkeypatch, "FolderSetupDialog",
        {"left_path": str(b), "right_path": str(b)},
        created=created, combos=("combo_left", "combo_right"),
    )
    w = mw.MainWindow()
    w.home.dropEvent(_drop_ev(_url_mime([str(a)])))
    assert created and created[0].combo_left.text == str(a)  # 预填被拖一侧(默认左)
    assert len(w._sessions) == 1
    assert w._sessions[0].left_root == str(b)


def test_home_drop_setup_cancel_creates_no_session(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog

    a = tmp_path / "a"
    a.mkdir()
    stub_dialog(
        monkeypatch, "FolderSetupDialog",
        code=QDialog.DialogCode.Rejected, combos=("combo_left", "combo_right"),
    )
    w = mw.MainWindow()
    w.home.dropEvent(_drop_ev(_url_mime([str(a)])))
    assert w._sessions == []


def test_home_drop_single_file_prefills_text_dialog(qapp, tmp_path, monkeypatch):
    f = tmp_path / "f.txt"
    g = tmp_path / "g.txt"
    f.write_text("x")
    g.write_text("y")
    created = []
    stub_dialog(
        monkeypatch, "FileCompareSetupDialog",
        {"left_path": str(f), "right_path": str(g)},
        created=created, combos=("combo_left", "combo_right"),
    )
    w = mw.MainWindow()
    w.home.dropEvent(_drop_ev(_url_mime([str(f)])))
    assert created and created[0].combo_left.text == str(f)
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TEXT  # 单文件拖入 → 文件比较 setup 预填(矩阵不变)
    assert s.l_src == SideSource.file(str(f)) and s.r_src == SideSource.file(str(g))


def test_folder_session_drop_side_judged_by_x(qapp, tmp_path):
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    nl = tmp_path / "nl"
    nr = tmp_path / "nr"
    for d in (lp, rp, nl, nr):
        d.mkdir()
    s = FolderSession(view_colors("light"))
    s.left_root, s.right_root = str(lp), str(rp)
    enter = _enter_ev(_url_mime([str(nl)]))
    s.dragEnterEvent(enter)
    accepted = enter.isAccepted()  # 断言取普通值,避免 pytest saferepr 复现 Qt 事件对象
    assert accepted
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(nl)]), x=100))
    assert s.left_root == str(nl) and s.right_root == str(rp)
    s.dropEvent(_drop_ev(_url_mime([str(nr)]), x=700))
    assert s.right_root == str(nr)


def test_folder_session_drop_confirms_then_rescans(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    lp = tmp_path / "l"
    rp = tmp_path / "r"
    other = tmp_path / "other"
    for d in (lp, rp, other):
        d.mkdir()
    (lp / "a.txt").write_text("1", encoding="utf-8")
    (other / "z.txt").write_text("2", encoding="utf-8")
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(lp), str(rp))
    s = w._sessions[0]
    wait_until(lambda: s.folder_view.model().rowCount() == 1, qapp)
    monkeypatch.setattr(
        mw.QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes
    )
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(other)]), x=700))  # 右半区
    assert s.right_root == str(other)
    assert s._pending_root is None  # 接受 → 重扫即启,待回滚已清除
    wait_until(lambda: s.folder_view.model().rowCount() == 2, qapp)  # a.txt 仅左 / z.txt 仅右
    assert s.folder_view.model().result.right_root == str(other)


def test_folder_session_drop_declined_skips_rescan(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    lp = tmp_path / "l"
    rp = tmp_path / "r"
    other = tmp_path / "other"
    for d in (lp, rp, other):
        d.mkdir()
    w = mw.MainWindow()
    w._create_folder_session(str(lp), str(rp))
    s = w._sessions[0]
    wait_until(lambda: s.folder_view.model().rowCount() == 0, qapp)
    monkeypatch.setattr(
        mw.QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No
    )
    scans = []
    monkeypatch.setattr(w, "_start_folder_scan", lambda v: scans.append(v))
    s.dropEvent(_drop_ev(_url_mime([str(other)]), x=700))
    assert scans == []  # 拒绝确认 → 不重扫
    assert s.right_root == str(rp)  # 拒绝 → 根目录回滚为拖放前(否则下次 F5 静默重扫新根)
    assert s._pending_root is None
    assert w.statusBar().currentMessage() == "已取消重设根目录"


def test_f5_after_decline_rescans_original_root(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    lp = tmp_path / "l"
    rp = tmp_path / "r"
    other = tmp_path / "other"
    for d in (lp, rp, other):
        d.mkdir()
    w = mw.MainWindow()
    w._create_folder_session(str(lp), str(rp))
    s = w._sessions[0]
    wait_until(lambda: s.folder_view.model().rowCount() == 0, qapp)
    asked = []
    monkeypatch.setattr(
        mw.QMessageBox, "question",
        lambda *a, **k: asked.append(1) or QMessageBox.StandardButton.No,
    )
    s.dropEvent(_drop_ev(_url_mime([str(other)]), x=700))
    assert s.right_root == str(rp)
    scans = []
    monkeypatch.setattr(w, "_start_folder_scan", lambda v: scans.append(v))
    w._reload_current("both")  # F5
    assert scans == [s]  # 拒绝后 F5 重扫原始根
    assert asked == [1]  # 仅拖放时问过一次;F5 不再弹确认


def test_folder_session_drop_file_unsupported(qapp, tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x")
    s = FolderSession(view_colors("light"))
    msgs = []
    s.statusMessage.connect(msgs.append)
    s.dropEvent(_drop_ev(_url_mime([str(f)]), x=100))
    assert msgs == ["此处仅支持拖入文件夹"]


def test_text_session_drop_folder_unsupported(qapp, tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    s = TextCompareSession(view_colors("light"), SideSource.clipboard("l"), SideSource.clipboard("r"))
    msgs = []
    s.statusMessage.connect(msgs.append)
    s.dropEvent(_drop_ev(_url_mime([str(d)]), x=100))
    assert msgs == ["此处仅支持拖入文件"]


def test_text_session_drop_replaces_side_and_recompares(qapp, tmp_path):
    old = tmp_path / "old.txt"
    new = tmp_path / "new.txt"
    old.write_text("one\n", encoding="utf-8")
    new.write_text("one\ntwo\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(str(old)), SideSource.file(str(old)),
                           kind=SessionKind.TEXT)
    s = w._sessions[0]
    wait_until(lambda: s.text_view.left.result is not None and s.text_view.left.result.identical, qapp)
    notes = []
    w.statusBar().messageChanged.connect(notes.append)
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(new)]), x=700))
    assert s.r_src == SideSource.file(str(new))
    assert s.l_src == SideSource.file(str(old))  # 另一侧不受影响
    wait_until(lambda: s.text_view.left.result is not None
                and not s.text_view.left.result.identical, qapp)
    assert any(m.startswith("已载入拖放文件到右侧") for m in notes)


# ---- 10A 矩阵 7:文本比较(TEXT_COMPARE)会话内拖文件 → 确认「切换该侧来源为文件?」 ----

def test_text_compare_drop_asks_confirm_then_switches_side(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    f = tmp_path / "f.txt"
    f.write_text("from file\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(SideSource.clipboard("l"), SideSource.clipboard("r"))
    s = w._sessions[0]
    assert s.editor_view is not None
    asked = []

    def fake_question(parent, title, body, *a, **k):
        asked.append((title, body))
        return QMessageBox.StandardButton.Yes

    monkeypatch.setattr(mw.QMessageBox, "question", fake_question)
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(f)]), x=100))  # 左半区
    assert asked and "切换该侧来源为文件" in asked[0][1]  # 确认文案
    assert s.l_src == SideSource.file(str(f))
    assert s.editor_view.left_edit.isReadOnly()
    assert s.editor_view.left_edit.toPlainText() == "from file\n"  # 该侧变文件来源并重比(编辑器内)


def test_text_compare_drop_declined_keeps_side(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    f = tmp_path / "f.txt"
    f.write_text("from file\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(SideSource.clipboard("left content"), SideSource.clipboard("r"))
    s = w._sessions[0]
    monkeypatch.setattr(
        mw.QMessageBox, "question",
        lambda *a, **k: QMessageBox.StandardButton.No,
    )
    msgs = []
    s.statusMessage.connect(msgs.append)
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(f)]), x=100))
    assert s.l_src == SideSource.clipboard("left content")  # 拒绝 → 来源不变
    assert s.editor_view.left_edit.toPlainText() == "left content"
    assert any("已取消切换来源" in m for m in msgs)


def test_text_compare_drop_unreadable_file_zero_mutation_no_success_msg(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    binf = tmp_path / "blob.bin"
    binf.write_bytes(b"\x00\x01binary")
    w = mw.MainWindow()
    w._create_text_session(SideSource.clipboard("left content"), SideSource.clipboard("r"))
    s = w._sessions[0]
    monkeypatch.setattr(
        mw.QMessageBox, "question",
        lambda *a, **k: QMessageBox.StandardButton.Yes,
    )
    notes = []
    w.statusBar().messageChanged.connect(notes.append)
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(binf)]), x=100))  # 左半区(确认→是)
    assert s.l_src == SideSource.clipboard("left content")  # 读取失败 → 来源零变更
    assert not s.editor_view.left_edit.isReadOnly()  # 编辑器草稿原样(未变只读)
    assert s.editor_view.left_edit.toPlainText() == "left content"
    assert w.statusBar().currentMessage().startswith("读取失败")  # 仅失败状态
    assert not any(m.startswith("已载入拖放文件到") for m in notes)  # 无误导成功提示


def test_text_compare_drop_flip_to_double_file_recompares_via_worker(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    a = tmp_path / "a.txt"
    f = tmp_path / "f.txt"
    a.write_text("a\n", encoding="utf-8")
    f.write_text("a\nb\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(str(a)), SideSource.clipboard("c"))
    s = w._sessions[0]
    assert s.editor_view is not None
    monkeypatch.setattr(
        mw.QMessageBox, "question",
        lambda *a, **k: QMessageBox.StandardButton.Yes,
    )
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(f)]), x=700))  # 右半区 → 双文件
    assert s.r_src == SideSource.file(str(f))
    assert s.text_view is not None  # 升级富视图
    assert s.editor_view is None
    wait_until(lambda: s.text_view.left.result is not None, qapp)
    assert s.text_view.left.result.diff_lines == 1  # worker 已重比


# ---- 终审 C1:编辑态 × 拖放 —— 确认门禁/缓冲换新/状态归一/陈旧缓冲修复 ----


def _editing_text_session(w, tmp_path):
    """窗口内 TEXT(双文件)会话经真实 F4 路径进入编辑态;返回 (session, 旧右路径)。"""
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("old-a\n", encoding="utf-8", newline="\n")
    b.write_text("old-b\n", encoding="utf-8", newline="\n")
    w._create_text_session(SideSource.file(str(a)), SideSource.file(str(b)),
                           kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    return s, str(b)


def _show_and_drop(s, qapp, path, x):
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(path)]), x=x))


def test_text_drop_while_editing_swaps_editor_buffer_not_stale(qapp, tmp_path, monkeypatch):
    """终审 C1a:编辑态拖放换源必须同步编辑器缓冲 —— 否则下次 Ctrl+S 把陈旧缓冲写进新路径。"""
    w = make_mw(qapp, monkeypatch)
    s, _b = _editing_text_session(w, tmp_path)
    new = tmp_path / "new.txt"
    new.write_text("brand new\n", encoding="utf-8", newline="\n")
    _show_and_drop(s, qapp, new, x=700)
    assert s.r_src == SideSource.file(str(new))
    assert s.is_editing and s.editor_view is not None, "编辑态拖放不退出编辑"
    assert s.editor_view.right_edit.toPlainText() == "brand new\n", \
        "编辑器须反映新文件(不得留陈旧缓冲)"
    assert not s.editor_view.right_edit.isReadOnly(), "编辑态全侧解锁保持"
    w._save_current()  # Ctrl+S 回归:落盘 = 缓冲 = 新文件内容(修复前写陈旧 "old-b\n")
    assert new.read_text(encoding="utf-8") == "brand new\n"
    assert s._text_cache["right"] == "brand new\n", "原文缓存同步(同 _reload_side 契约)"


def test_text_drop_while_editing_dirty_cancel_rejects_zero_mutation(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    w = make_mw(qapp, monkeypatch)
    s, b = _editing_text_session(w, tmp_path)
    s.editor_view.right_edit.setPlainText("right EDITED\n")
    new = tmp_path / "new.txt"
    new.write_text("brand new\n", encoding="utf-8", newline="\n")
    calls = _stub_question(monkeypatch, QMessageBox.StandardButton.Cancel)
    notes = []
    w.statusBar().messageChanged.connect(notes.append)
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(new)]), x=700))
    assert calls, "编辑态脏会话拖入须先弹三选确认(set_confirm_editing_drop 钩子)"
    assert s.r_src == SideSource.file(str(b)), "取消 → 来源零变更"
    assert s.editor_view.right_edit.toPlainText() == "right EDITED\n", "编辑原样保留"
    assert s.is_editing and s.is_dirty
    assert any("已取消" in m for m in notes), "取消须有状态提示"
    assert not any(m.startswith("已载入拖放文件到") for m in notes), "取消不发「已载入」误导提示"


def test_text_drop_while_editing_dirty_save_proceeds_and_persists(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    w = make_mw(qapp, monkeypatch)
    s, _b = _editing_text_session(w, tmp_path)
    a = str(s.l_src.value)
    s.editor_view.left_edit.setPlainText("left EDITED\n")
    new = tmp_path / "new.txt"
    new.write_text("brand new\n", encoding="utf-8", newline="\n")
    _stub_question(monkeypatch, QMessageBox.StandardButton.Save)
    _show_and_drop(s, qapp, new, x=700)
    assert s.r_src == SideSource.file(str(new)), "保存并继续 → 拖放继续"
    assert open(a, encoding="utf-8", newline="").read() == "left EDITED\n", "确认先落盘旧路径"
    assert s.editor_view.right_edit.toPlainText() == "brand new\n"


def _seq_question(monkeypatch, answers):
    """顺序应答的三选桩:编辑态门禁与「切换来源」确认先后各取一个答案。"""
    from PySide6.QtWidgets import QMessageBox

    seq = iter(answers)
    return monkeypatch.setattr(
        QMessageBox, "question", staticmethod(lambda *a, **k: next(seq)),
    )


def test_text_compare_drop_to_rich_while_editing_confirms_then_browse(qapp, tmp_path, monkeypatch):
    """终审 C1b:编辑态升级富视图必须先三选,且 view_mode 归一 browse(不得残留 editing)。"""
    from PySide6.QtWidgets import QMessageBox

    w = make_mw(qapp, monkeypatch)
    a = tmp_path / "a.txt"
    a.write_text("a\n", encoding="utf-8", newline="\n")
    f = tmp_path / "f.txt"
    f.write_text("from file\n", encoding="utf-8", newline="\n")
    w._create_text_session(SideSource.file(str(a)), SideSource.clipboard("clip\n"),
                           kind=SessionKind.TEXT_COMPARE)
    s = w._sessions[0]
    s.set_view_mode("editing")  # 编辑器路由程序化进入编辑(窗口 F4 仅富路由)
    s.editor_view.left_edit.setPlainText("a EDITED\n")
    _seq_question(monkeypatch, [QMessageBox.StandardButton.Discard,   # 编辑态门禁
                                QMessageBox.StandardButton.Yes])      # 切换来源确认
    _show_and_drop(s, qapp, f, x=700)  # 右半区 → 双文件 → 升级富视图
    assert s.r_src == SideSource.file(str(f))
    assert s.is_rich and s.text_view is not None and s.editor_view is None
    assert s.view_mode == "browse", "升级富视图 = 浏览态(状态机归一,不得残留 editing)"


def test_text_compare_drop_to_rich_while_editing_cancel_stays_editing(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    w = make_mw(qapp, monkeypatch)
    a = tmp_path / "a.txt"
    a.write_text("a\n", encoding="utf-8", newline="\n")
    f = tmp_path / "f.txt"
    f.write_text("from file\n", encoding="utf-8", newline="\n")
    w._create_text_session(SideSource.file(str(a)), SideSource.clipboard("clip\n"),
                           kind=SessionKind.TEXT_COMPARE)
    s = w._sessions[0]
    s.set_view_mode("editing")
    s.editor_view.left_edit.setPlainText("a EDITED\n")
    _seq_question(monkeypatch, [QMessageBox.StandardButton.Cancel])
    _show_and_drop(s, qapp, f, x=700)
    assert s.r_src == SideSource.clipboard("clip\n"), "取消 → 来源不变"
    assert s.is_editing and s.editor_view is not None and s.text_view is None, \
        "取消 → 编辑态与视图原样(不重建富视图)"
    assert s.editor_view.left_edit.toPlainText() == "a EDITED\n", "编辑保留"
    assert s.view_mode == "editing"


def test_text_compare_editor_route_drop_while_editing_updates_side_unlocked(
    qapp, tmp_path, monkeypatch
):
    """终审 C1:编辑态编辑器路由拖放换源 = 换内容不锁侧(编辑态全侧解锁不变)。"""
    from PySide6.QtWidgets import QMessageBox

    w = make_mw(qapp, monkeypatch)
    a = tmp_path / "a.txt"
    a.write_text("a\n", encoding="utf-8", newline="\n")
    f = tmp_path / "f.txt"
    f.write_text("new left\n", encoding="utf-8", newline="\n")
    w._create_text_session(SideSource.file(str(a)), SideSource.clipboard("clip\n"),
                           kind=SessionKind.TEXT_COMPARE)
    s = w._sessions[0]
    s.set_view_mode("editing")
    s.editor_view.left_edit.setPlainText("a EDITED\n")  # 造脏:编辑态门禁须弹确认(干净侧短路)
    _seq_question(monkeypatch, [QMessageBox.StandardButton.Discard,   # 编辑态门禁
                                QMessageBox.StandardButton.Yes])      # 切换来源确认
    _show_and_drop(s, qapp, f, x=100)  # 左半区(换后仍编辑器路由:右=粘贴板)
    assert s.l_src == SideSource.file(str(f))
    assert s.is_editing and s.editor_view is not None and s.text_view is None
    assert s.editor_view.left_edit.toPlainText() == "new left\n", "该侧内容换新"
    assert not s.editor_view.left_edit.isReadOnly(), "编辑态不得把被拖侧锁回只读"

