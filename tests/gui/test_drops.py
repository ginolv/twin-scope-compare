"""Task 9:鼠标拖放(纯函数决策 + 会话内半区补侧/重设根)。"""
from twinscope.gui.drops import classify_drop, side_at_x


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

    l = tmp_path / "l"
    r = tmp_path / "r"
    other = tmp_path / "other"
    for d in (l, r, other):
        d.mkdir()
    s = FolderSession(view_colors("light"))
    s.left_root, s.right_root = str(l), str(r)
    assert s.handle_drop(str(other), "right") == "ok-folder"
    assert s.right_root == str(other)
    assert s.handle_drop(str(tmp_path / "file.txt"), "left") == "hint-folder-only"


def test_folder_session_pending_root_and_cancel_guard(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    other = tmp_path / "other"
    for d in (l, r, other):
        d.mkdir()
    s = FolderSession(view_colors("light"))
    s.left_root, s.right_root = str(l), str(r)
    assert s.cancel_root_reset() == ""  # 无待回滚 → 安全 no-op
    assert s.left_root == str(l) and s.right_root == str(r)
    s.handle_drop(str(other), "right")
    assert s._pending_root == ("right", str(r))  # 替换前捕获旧根,供拒绝时回滚
    assert s.cancel_root_reset() == "已取消重设根目录"
    assert s.right_root == str(r) and s._pending_root is None
    s.handle_drop(str(other), "left")
    assert s._pending_root == ("left", str(l))
    assert s.cancel_root_reset() == "已取消重设根目录"
    assert s.left_root == str(l) and s._pending_root is None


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
import time

from PySide6.QtCore import QEvent, QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent

from twinscope.gui import main_window as mw
from twinscope.gui.home import HomeWidget
from twinscope.gui.session import (
    FolderSession,
    SessionKind,
    SideSource,
    TextCompareSession,
)
from twinscope.gui.theme import view_colors


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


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
    _wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 1, qapp)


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
    _wait_until(lambda: s.text_view.left.result is not None, qapp)
    assert s.text_view.left.result.identical


def test_home_drop_single_folder_prefills_folder_dialog(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog

    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    created = []

    class _FakeCombo:
        def __init__(self) -> None:
            self.text = ""

        def setEditText(self, t: str) -> None:
            self.text = t

    class _StubDlg:
        DialogCode = QDialog.DialogCode

        def __init__(self, parent=None) -> None:
            self.combo_left = _FakeCombo()
            self.combo_right = _FakeCombo()
            created.append(self)

        def exec(self):
            return QDialog.DialogCode.Accepted

        @property
        def left_path(self) -> str:
            return str(b)

        @property
        def right_path(self) -> str:
            return str(b)

    monkeypatch.setattr(mw, "FolderSetupDialog", _StubDlg)
    w = mw.MainWindow()
    w.home.dropEvent(_drop_ev(_url_mime([str(a)])))
    assert created and created[0].combo_left.text == str(a)  # 预填被拖一侧(默认左)
    assert len(w._sessions) == 1
    assert w._sessions[0].left_root == str(b)


def test_home_drop_setup_cancel_creates_no_session(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog

    a = tmp_path / "a"
    a.mkdir()

    class _StubDlg:
        DialogCode = QDialog.DialogCode

        def __init__(self, parent=None) -> None:
            self.combo_left = self.combo_right = _Noop()

        def exec(self):
            return QDialog.DialogCode.Rejected

    class _Noop:
        def setEditText(self, t: str) -> None:
            pass

    monkeypatch.setattr(mw, "FolderSetupDialog", _StubDlg)
    w = mw.MainWindow()
    w.home.dropEvent(_drop_ev(_url_mime([str(a)])))
    assert w._sessions == []


def test_home_drop_single_file_prefills_text_dialog(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog

    f = tmp_path / "f.txt"
    g = tmp_path / "g.txt"
    f.write_text("x")
    g.write_text("y")
    created = []

    class _FakeCombo:
        def __init__(self) -> None:
            self.text = ""

        def setEditText(self, t: str) -> None:
            self.text = t

    class _StubDlg:
        DialogCode = QDialog.DialogCode

        def __init__(self, parent=None) -> None:
            self.combo_left = _FakeCombo()
            self.combo_right = _FakeCombo()
            created.append(self)

        def exec(self):
            return QDialog.DialogCode.Accepted

        @property
        def left_path(self) -> str:
            return str(f)

        @property
        def right_path(self) -> str:
            return str(g)

    monkeypatch.setattr(mw, "FileCompareSetupDialog", _StubDlg)
    w = mw.MainWindow()
    w.home.dropEvent(_drop_ev(_url_mime([str(f)])))
    assert created and created[0].combo_left.text == str(f)
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert s.kind is SessionKind.TEXT  # 单文件拖入 → 文件比较 setup 预填(矩阵不变)
    assert s.l_src == SideSource.file(str(f)) and s.r_src == SideSource.file(str(g))


def test_folder_session_drop_side_judged_by_x(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    nl = tmp_path / "nl"
    nr = tmp_path / "nr"
    for d in (l, r, nl, nr):
        d.mkdir()
    s = FolderSession(view_colors("light"))
    s.left_root, s.right_root = str(l), str(r)
    enter = _enter_ev(_url_mime([str(nl)]))
    s.dragEnterEvent(enter)
    accepted = enter.isAccepted()  # 断言取普通值,避免 pytest saferepr 复现 Qt 事件对象
    assert accepted
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(nl)]), x=100))
    assert s.left_root == str(nl) and s.right_root == str(r)
    s.dropEvent(_drop_ev(_url_mime([str(nr)]), x=700))
    assert s.right_root == str(nr)


def test_folder_session_drop_confirms_then_rescans(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    l = tmp_path / "l"
    r = tmp_path / "r"
    other = tmp_path / "other"
    for d in (l, r, other):
        d.mkdir()
    (l / "a.txt").write_text("1", encoding="utf-8")
    (other / "z.txt").write_text("2", encoding="utf-8")
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    s = w._sessions[0]
    _wait_until(lambda: s.folder_view.model().rowCount() == 1, qapp)
    monkeypatch.setattr(
        mw.QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes
    )
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(other)]), x=700))  # 右半区
    assert s.right_root == str(other)
    assert s._pending_root is None  # 接受 → 重扫即启,待回滚已清除
    _wait_until(lambda: s.folder_view.model().rowCount() == 2, qapp)  # a.txt 仅左 / z.txt 仅右
    assert s.folder_view.model().result.right_root == str(other)


def test_folder_session_drop_declined_skips_rescan(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    l = tmp_path / "l"
    r = tmp_path / "r"
    other = tmp_path / "other"
    for d in (l, r, other):
        d.mkdir()
    w = mw.MainWindow()
    w._create_folder_session(str(l), str(r))
    s = w._sessions[0]
    _wait_until(lambda: s.folder_view.model().rowCount() == 0, qapp)
    monkeypatch.setattr(
        mw.QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.No
    )
    scans = []
    monkeypatch.setattr(w, "_start_folder_scan", lambda v: scans.append(v))
    s.dropEvent(_drop_ev(_url_mime([str(other)]), x=700))
    assert scans == []  # 拒绝确认 → 不重扫
    assert s.right_root == str(r)  # 拒绝 → 根目录回滚为拖放前(否则下次 F5 静默重扫新根)
    assert s._pending_root is None
    assert w.statusBar().currentMessage() == "已取消重设根目录"


def test_f5_after_decline_rescans_original_root(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    l = tmp_path / "l"
    r = tmp_path / "r"
    other = tmp_path / "other"
    for d in (l, r, other):
        d.mkdir()
    w = mw.MainWindow()
    w._create_folder_session(str(l), str(r))
    s = w._sessions[0]
    _wait_until(lambda: s.folder_view.model().rowCount() == 0, qapp)
    asked = []
    monkeypatch.setattr(
        mw.QMessageBox, "question",
        lambda *a, **k: asked.append(1) or QMessageBox.StandardButton.No,
    )
    s.dropEvent(_drop_ev(_url_mime([str(other)]), x=700))
    assert s.right_root == str(r)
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
    _wait_until(lambda: s.text_view.left.result is not None and s.text_view.left.result.identical, qapp)
    notes = []
    w.statusBar().messageChanged.connect(notes.append)
    s.resize(800, 400)
    s.show()
    qapp.processEvents()
    s.dropEvent(_drop_ev(_url_mime([str(new)]), x=700))
    assert s.r_src == SideSource.file(str(new))
    assert s.l_src == SideSource.file(str(old))  # 另一侧不受影响
    _wait_until(lambda: s.text_view.left.result is not None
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
    _wait_until(lambda: s.text_view.left.result is not None, qapp)
    assert s.text_view.left.result.diff_lines == 1  # worker 已重比

