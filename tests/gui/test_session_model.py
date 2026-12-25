"""10A 会话模型统一:SessionKind 四类 / SideSource 三源 / 按来源渲染路由(行为矩阵 1-4/6/9 会话层)。"""
import os
import time

from twinscope.app.scratch import new_scratch_side
from twinscope.gui.blank_text_view import TextEditorView
from twinscope.gui.session import (
    SessionKind,
    SideSource,
    TextCompareSession,
    is_rich_route,
)
from twinscope.gui.text_view import TextCompareView
from twinscope.gui.theme import view_colors


def _wait_debounce(qapp, ev, timeout_s: float = 5.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if not ev._debounce.isActive():
            return
        time.sleep(0.02)
    raise AssertionError("防抖未完成")


# ---- SessionKind / SideSource / 路由纯函数(绑定接口) ----

def test_session_kind_members():
    names = {k.name for k in SessionKind}
    assert {"FOLDER", "TEXT", "TEXT_COMPARE", "IMAGE"} <= names
    assert "BLANK_TEXT" not in names
    assert "FILE_CLIP" not in names


def test_side_source_kinds():
    f = SideSource.file("a.txt")
    c = SideSource.clipboard("hello")
    b = SideSource.blank("s/side.txt")
    assert (f.kind, f.value) == ("file", "a.txt")
    assert (c.kind, c.value) == ("clipboard", "hello")
    assert (b.kind, b.value) == ("blank", "s/side.txt")


def test_is_rich_route_matrix():
    f = SideSource.file("a")
    c = SideSource.clipboard("x")
    b = SideSource.blank("s")
    assert is_rich_route(f, f)
    assert not is_rich_route(f, c)
    assert not is_rich_route(f, b)
    assert not is_rich_route(c, c)
    assert not is_rich_route(b, b)


# ---- 矩阵 1:双文件 → 富视图 ----

def test_double_file_text_compare_session_is_rich(qapp, tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("one\n", encoding="utf-8")
    b.write_text("two\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(a)),
                           SideSource.file(str(b)), kind=SessionKind.TEXT_COMPARE)
    assert isinstance(s.text_view, TextCompareView)
    assert s.editor_view is None
    assert s.can_diff_nav and s.can_reload and not s.can_filter


def test_text_kind_is_file_compare_rich(qapp, tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("x\n", encoding="utf-8")
    b.write_text("y\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(a)),
                           SideSource.file(str(b)), kind=SessionKind.TEXT, title="文件比较 1")
    assert s.kind is SessionKind.TEXT
    assert isinstance(s.text_view, TextCompareView)


# ---- 矩阵 2:file+clipboard → 编辑器视图;文件侧只读预填 / 剪贴板侧可编辑预填 ----

def test_file_plus_clipboard_editor_route(qapp, tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("file line\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(a)),
                           SideSource.clipboard("clip text"))
    assert isinstance(s.editor_view, TextEditorView)
    assert s.text_view is None
    assert not s.can_diff_nav  # 编辑器视图无差异导航
    assert s.can_reload
    ev = s.editor_view
    assert ev.left_edit.isReadOnly()  # 文件侧只读
    assert ev.left_edit.toPlainText() == "file line\n"  # 内容预填
    assert not ev.right_edit.isReadOnly()  # 剪贴板侧可编辑
    assert ev.right_edit.toPlainText() == "clip text"  # 快照预填


def test_editor_edit_right_updates_highlights_after_debounce(qapp):
    s = TextCompareSession(view_colors("light"), SideSource.clipboard("alpha\n"),
                           SideSource.clipboard("alpha\n"))
    ev = s.editor_view
    ev.right_edit.setPlainText("alpha\nbeta\n")
    assert ev._debounce.isActive()  # 编辑触发 300ms 防抖
    ev._recompute()
    assert "1" in ev.stats_label.text()
    assert ev.left_edit.extraSelections() == []
    r_sel = ev.right_edit.extraSelections()
    assert len(r_sel) == 1 and r_sel[0].cursor.blockNumber() == 1


# ---- 矩阵 3:blank+blank → 双侧可编辑(原空白文本行为保持) ----

def test_blank_blank_both_editable(qapp):
    s = TextCompareSession(view_colors("light"), SideSource.blank(""), SideSource.blank(""))
    ev = s.editor_view
    assert not ev.left_edit.isReadOnly()
    assert not ev.right_edit.isReadOnly()
    assert ev.left_edit.toPlainText() == "" and ev.right_edit.toPlainText() == ""
    assert ev.stats_label.text() == "键入后自动比较"  # 原空白文本初值保持
    assert not s.can_reload  # 双空白无重载语义
    assert not s.can_diff_nav


# ---- 矩阵 4:file+blank → 左只读预填 / 右空白可编辑 ----

def test_file_plus_blank_editor(qapp, tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("left\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(a)), SideSource.blank(""))
    ev = s.editor_view
    assert ev.left_edit.isReadOnly() and ev.left_edit.toPlainText() == "left\n"
    assert not ev.right_edit.isReadOnly() and ev.right_edit.toPlainText() == ""
    assert s.can_reload


# ---- 矩阵 6(会话层):F5 按来源分派 ----

def test_reload_file_side_rereads_in_editor(qapp, tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("v1\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(a)),
                           SideSource.clipboard("v1"))
    assert s.editor_view.left_edit.toPlainText() == "v1\n"
    a.write_text("v1\nv2\n", encoding="utf-8")
    s.reload("left")
    _wait_debounce(qapp, s.editor_view)
    assert s.editor_view.left_edit.toPlainText() == "v1\nv2\n"
    assert s.editor_view.left_edit.isReadOnly()  # 重读不改只读属性


def test_reload_clipboard_side_replaces_editor_content(qapp):
    from PySide6.QtWidgets import QApplication

    s = TextCompareSession(view_colors("light"), SideSource.clipboard("v1"),
                           SideSource.clipboard("v1"))
    s.editor_view.right_edit.setPlainText("user edits")  # 用户编辑(将被替换)
    QApplication.clipboard().setText("v2\nextra")
    s.reload("right")
    _wait_debounce(qapp, s.editor_view)
    assert s.editor_view.right_edit.toPlainText() == "v2\nextra"  # 编辑丢失 = 重置
    assert s.r_src == SideSource.clipboard("v2\nextra")  # 参数同步为新高快照


def test_reload_blank_side_noop(qapp):
    s = TextCompareSession(view_colors("light"), SideSource.blank(""), SideSource.blank(""))
    s.editor_view.right_edit.setPlainText("keep me")
    s.reload("right")
    assert s.editor_view.right_edit.toPlainText() == "keep me"


def test_editor_file_reload_failure_reports_status_only(qapp, tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("v1\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(a)),
                           SideSource.clipboard("c"))
    msgs = []
    s.statusMessage.connect(msgs.append)
    a.unlink()
    s.reload("left")  # 消失文件 → 仅状态栏提示,不崩溃
    assert any("重读失败" in m or "读取失败" in m for m in msgs)
    assert s.editor_view.left_edit.toPlainText() == "v1\n"  # 原内容保留


# ---- 矩阵 9(会话层):scratch 清理与失败提示 ----

def test_blank_side_scratch_cleaned_on_close(qapp):
    p1, d1 = new_scratch_side()
    p2, d2 = new_scratch_side()
    s = TextCompareSession(view_colors("light"), SideSource.blank(p1), SideSource.blank(p2))
    s.cleanup()
    assert not os.path.isdir(d1)
    assert not os.path.isdir(d2)


def test_blank_side_scratch_cleanup_failure_status_only(qapp, monkeypatch):
    p, _d = new_scratch_side()
    s = TextCompareSession(view_colors("light"), SideSource.blank(p), SideSource.clipboard("x"))
    msgs = []
    s.statusMessage.connect(msgs.append)
    monkeypatch.setattr("twinscope.gui.session.cleanup_scratch", lambda directory: False)
    s.cleanup()  # 失败仅状态栏提示(无弹窗)
    assert any("清理" in m for m in msgs)


def test_editor_file_side_binary_reports_pending_status(qapp, tmp_path):
    binf = tmp_path / "x.bin"
    binf.write_bytes(b"\x00\x01binary")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(binf)),
                           SideSource.clipboard("c"))
    assert s.pending_status is not None and "二进制" in s.pending_status
    assert s.editor_view.left_edit.toPlainText() == ""  # 读不出 → 空预填,不崩溃


# ---- 拖放(会话层;矩阵 7 的 dropEvent 接线在 test_drops.py) ----

def test_drop_text_kind_replaces_side_and_notifies(qapp, tmp_path):
    old = tmp_path / "old.txt"
    new = tmp_path / "new.txt"
    old.write_text("o\n", encoding="utf-8")
    new.write_text("n\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(old)),
                           SideSource.file(str(old)), kind=SessionKind.TEXT)
    called = []
    s.set_drop_handler(lambda side, path: called.append((side, path)))
    assert s.handle_drop(str(new), "right") == "ok-text"
    assert s.r_src == SideSource.file(str(new))
    assert s.l_src == SideSource.file(str(old))  # 另一侧不受影响
    assert called == [("right", str(new))]
    d = tmp_path / "d"
    d.mkdir()
    assert s.handle_drop(str(d), "left") == "hint-folder-only"


def test_drop_text_compare_editor_confirm_declined(qapp, tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("f\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.clipboard("l"),
                           SideSource.clipboard("r"))
    s.set_confirm_switch(lambda side, path: False)
    assert s.handle_drop(str(f), "left") == "declined-text"
    assert s.l_src == SideSource.clipboard("l")  # 拒绝 → 来源不变
    assert s.editor_view.left_edit.toPlainText() == "l"


def test_drop_text_compare_editor_confirm_accepted_stays_editor(qapp, tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("dropped\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.clipboard("c"), SideSource.clipboard("r"))
    s.set_confirm_switch(lambda side, path: True)
    assert s.handle_drop(str(f), "left") == "ok-text"
    assert s.l_src == SideSource.file(str(f))
    assert s.editor_view is not None  # file+clipboard 仍是编辑器路由
    assert s.editor_view.left_edit.isReadOnly()
    assert s.editor_view.left_edit.toPlainText() == "dropped\n"


def test_drop_blank_side_to_file_cleans_scratch(qapp, tmp_path):
    p, d = new_scratch_side()
    f = tmp_path / "f.txt"
    f.write_text("dropped\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.clipboard("c"), SideSource.blank(p))
    s.set_confirm_switch(lambda side, path: True)
    assert s.handle_drop(str(f), "right") == "ok-text"
    assert s.r_src == SideSource.file(str(f))
    assert not os.path.isdir(d)  # 被替换的空白侧 scratch 立即清理
    assert s.editor_view.right_edit.isReadOnly()
    assert s.editor_view.right_edit.toPlainText() == "dropped\n"


def test_drop_unreadable_file_zero_mutation_keeps_scratch(qapp, tmp_path):
    """先读后改:编辑器路由读取失败(二进制)→ 零变更(来源/scratch 登记/视图原样)。"""
    binf = tmp_path / "blob.bin"
    binf.write_bytes(b"\x00\x01binary")
    p, d = new_scratch_side()
    s = TextCompareSession(view_colors("light"), SideSource.clipboard("c"), SideSource.blank(p))
    called = []
    reruns = []
    msgs = []
    s.set_drop_handler(lambda side, path: called.append((side, path)))
    s.rerunRequested.connect(lambda: reruns.append(1))
    s.statusMessage.connect(msgs.append)
    s.set_confirm_switch(lambda side, path: True)
    assert s.handle_drop(str(binf), "right") == "failed-text"
    assert s.r_src == SideSource.blank(p)  # 来源不变(仍 blank)
    assert s._scratch_dirs.get("right") == d  # scratch 登记未丢
    assert not s.editor_view.right_edit.isReadOnly()  # 草稿原样(未变只读)
    assert s.editor_view.right_edit.toPlainText() == ""
    assert called == []  # 未换源 → 不触发主窗口成功路径(无「已载入…」)
    assert reruns == []  # 不重比
    assert any("读取失败" in m for m in msgs)
    s.cleanup()
    assert not os.path.isdir(d)  # 失败后关闭会话仍清理 scratch


def test_drop_flip_to_double_file_promotes_rich(qapp, tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("a\n", encoding="utf-8")
    f = tmp_path / "f.txt"
    f.write_text("f\n", encoding="utf-8")
    p, d = new_scratch_side()
    s = TextCompareSession(view_colors("light"), SideSource.file(str(a)), SideSource.blank(p))
    reruns = []
    s.rerunRequested.connect(lambda: reruns.append(1))
    s.set_confirm_switch(lambda side, path: True)
    assert s.handle_drop(str(f), "right") == "ok-text"
    assert s.r_src == SideSource.file(str(f))
    assert isinstance(s.text_view, TextCompareView)  # 双文件 → 升级富视图
    assert s.editor_view is None
    assert reruns == [1]  # 富视图需 worker 重比(无接线时的兜底信号)
    assert s.can_diff_nav
    assert not os.path.isdir(d)


def test_session_set_font_dispatch(qapp):
    s = TextCompareSession(view_colors("light"), SideSource.clipboard("a"), SideSource.clipboard("b"))
    s.set_font("Courier New", 13)
    assert s.editor_view.left_edit.font().family() == "Courier New"
    assert s.editor_view.left_edit.font().pointSize() == 13
