"""编辑模式状态机(Task 3):F4 切换/文件侧解锁/dirty 拦截/● 标题/文本缓存契约。"""
import pytest
from PySide6.QtWidgets import QMessageBox

from twinscope.gui import main_window as mw
from twinscope.gui.session import SessionKind, SideSource, TextCompareSession
from twinscope.gui.theme import view_colors
from tests.gui.helpers import make_mw, stub_question as _stub_question, two_files


def _files(tmp_path, ext="txt"):
    # newline="\n":钉住 LF,断言不经平台换行翻译(worker 原文缓存/QPlainTextEdit 均一致)
    return two_files(tmp_path, "alpha\nbeta\n", "alpha\ngamma\n", ext=ext)


def _rich_session(tmp_path, **kw):
    a, b = _files(tmp_path, ext=kw.pop("ext", "txt"))
    kw.setdefault("kind", SessionKind.TEXT)
    kw.setdefault("title", "a.txt")
    return TextCompareSession(
        view_colors("light"), SideSource.file(a), SideSource.file(b), **kw
    )


# ---- Step 1① :会话默认 browse ----

def test_session_defaults_to_browse(qapp, tmp_path):
    s = _rich_session(tmp_path)
    assert s.view_mode == "browse" and not s.is_editing
    assert s.text_view is not None and s.editor_view is None
    assert not s.is_dirty  # 干净起点


# ---- ② editing 切换 + 文件侧解锁 + 预填 ----

def test_enter_editing_switches_view_and_unlocks(qapp, tmp_path):
    s = _rich_session(tmp_path)
    s.set_view_mode("editing")
    assert s.is_editing and s.editor_view is not None and s.text_view is None
    assert not s.editor_view.left_edit.isReadOnly(), "文件侧编辑态应解锁"
    assert not s.editor_view.right_edit.isReadOnly()
    assert s.editor_view.left_edit.toPlainText() == "alpha\nbeta\n"
    assert s.editor_view.right_edit.toPlainText() == "alpha\ngamma\n"


def test_rebuilt_editor_view_keeps_highlight_wiring(qapp, tmp_path):
    """Task 2 高亮接线保留:set_view_mode 重建编辑器视图后语言按来源重套。"""
    s = _rich_session(tmp_path, ext="py")
    s.set_view_mode("editing")  # _build_view → _apply_languages → 逐侧注入
    assert s.editor_view._side_langs == {"left": "python", "right": "python"}
    assert s.editor_view._highlighters["left"]._lang == "python"


def test_enter_editing_fills_cache_from_file_without_worker(qapp, tmp_path):
    s = _rich_session(tmp_path)
    assert s._text_cache == {}  # worker 未回填(worker 测试另测)
    s.set_view_mode("editing")  # 无缓存 → _read_file 同步兜底
    assert s._text_cache == {"left": "alpha\nbeta\n", "right": "alpha\ngamma\n"}
    assert s.original_text("left") == "alpha\nbeta\n"


def test_editing_payloads_by_source_kind(qapp, tmp_path):
    a, _b = _files(tmp_path)
    s = TextCompareSession(
        view_colors("light"), SideSource.file(a),
        SideSource.clipboard("pasted text\n"), kind=SessionKind.TEXT_COMPARE,
    )
    s.set_view_mode("editing")  # 编辑态载荷:全侧可写
    assert not s.editor_view.left_edit.isReadOnly()
    assert s.editor_view.left_edit.toPlainText() == "alpha\nbeta\n"
    assert not s.editor_view.right_edit.isReadOnly()
    assert s.editor_view.right_edit.toPlainText() == "pasted text\n"  # 快照原文
    b2 = TextCompareSession(
        view_colors("light"), SideSource.blank(""), SideSource.blank(""),
        kind=SessionKind.TEXT_COMPARE,
    )
    b2.set_view_mode("editing")
    assert not b2.editor_view.left_edit.isReadOnly()
    assert b2.editor_view.left_edit.toPlainText() == ""  # 空白侧空文本


# ---- ③ dirty 跟踪(TextEditorView)----

def test_dirty_tracking_and_texts(qapp, tmp_path):
    s = _rich_session(tmp_path)
    s.set_view_mode("editing")
    assert not s.editor_view.is_dirty and not s.is_dirty
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    assert s.editor_view.is_dirty and s.is_dirty
    assert s.editor_view.texts() == ("alpha\nBETA\n", "alpha\ngamma\n")
    s.mark_clean()  # 主窗确认「放弃」后调用
    assert not s.is_dirty


def test_mark_clean_emits_dirty_changed_transitions(qapp, tmp_path):
    s = _rich_session(tmp_path)
    seen: list = []
    s.dirtyChanged.connect(seen.append)
    s.set_view_mode("editing")
    assert seen == []  # 构造期预填不触发
    s.editor_view.left_edit.setPlainText("x\n")
    assert seen == [True]
    s.editor_view.right_edit.setPlainText("y\n")
    assert seen == [True]  # 已脏,不重复发
    s.mark_clean()
    assert seen == [True, False]


# ---- 回 browse 重建富视图 ----

def test_back_to_browse_rebuilds_rich_view(qapp, tmp_path):
    s = _rich_session(tmp_path)
    old_rich = s.text_view
    s.set_view_mode("editing")
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    s.mark_clean()
    s.set_view_mode("browse")
    assert s.text_view is not None and s.editor_view is None
    assert s.text_view is not old_rich, "回浏览态应重建富视图"
    assert s.view_mode == "browse" and not s.is_dirty


def test_set_view_mode_same_mode_is_noop(qapp, tmp_path):
    s = _rich_session(tmp_path)
    v = s.text_view
    s.set_view_mode("browse")  # 同态 → 不重建
    assert s.text_view is v
    s.set_view_mode("editing")
    e = s.editor_view
    s.set_view_mode("editing")
    assert s.editor_view is e


def test_original_text_reads_cached_copy(qapp, tmp_path):
    s = _rich_session(tmp_path)
    s._text_cache = {"left": "alpha\nbeta\n", "right": "alpha\ngamma\n"}
    assert s.original_text("left") == "alpha\nbeta\n"
    assert s.original_text("right") == "alpha\ngamma\n"
    s2 = _rich_session(tmp_path)
    s2._text_cache = {}
    assert s2.original_text("left") is None  # 未缓存侧返回 None


# ---- 主窗接线 ----

def test_window_toggle_enters_editing(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()  # F4 进入:直接切
    assert s.is_editing and s.editor_view is not None
    assert not s.editor_view.left_edit.isReadOnly()
    assert w.act_edit.text() == "退出编辑"
    assert w.act_edit.isEnabled()


def test_toggle_back_discard_confirms_and_reruns(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    calls = _stub_question(monkeypatch, QMessageBox.StandardButton.Discard)
    reran = []
    monkeypatch.setattr(w, "_rerun_session", lambda v: reran.append(v))
    w._toggle_edit_mode()
    assert calls, "dirty 退出编辑须弹确认"
    assert s.view_mode == "browse" and not s.is_dirty
    assert s.text_view is not None
    assert reran == [s], "回浏览态主窗立即重比刷新"
    assert w.act_edit.text() == "编辑"


def test_toggle_back_cancel_stays_editing(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    _stub_question(monkeypatch, QMessageBox.StandardButton.Cancel)
    reran = []
    monkeypatch.setattr(w, "_rerun_session", lambda v: reran.append(v))
    w._toggle_edit_mode()
    assert s.is_editing and s.editor_view is not None, "取消 → 留在编辑态"
    assert s.is_dirty
    assert reran == [], "取消不触发重比"
    assert w.act_edit.text() == "退出编辑"


def test_dirty_tab_title_marker(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    idx = w.tabs.indexOf(s)
    assert w.tabs.tabText(idx) == s.title  # 干净无标记
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    assert w.tabs.tabText(idx) == f"● {s.title}", "dirty 时标题带 ● 前缀"


def test_close_session_intercepts_dirty_cancel(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    calls = _stub_question(monkeypatch, QMessageBox.StandardButton.Cancel)
    w._close_session(w.tabs.indexOf(s))
    assert s in w._sessions and w.tabs.indexOf(s) >= 0, "取消 → 不关闭"
    assert calls


def test_close_session_intercepts_dirty_discard(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    _stub_question(monkeypatch, QMessageBox.StandardButton.Discard)
    w._close_session(w.tabs.indexOf(s))
    assert s not in w._sessions and w.tabs.indexOf(s) < 0


def test_close_clean_session_no_confirm(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    calls = _stub_question(monkeypatch, QMessageBox.StandardButton.Cancel)  # 弹了即失败
    w._close_session(w.tabs.indexOf(s))
    assert calls == [], "干净会话关闭不弹确认"
    assert s not in w._sessions


def test_confirm_discard_clean_short_circuits(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    calls = _stub_question(monkeypatch, QMessageBox.StandardButton.Cancel)
    assert w._confirm_discard(w._sessions[0]) is True  # 未 dirty 直接放行
    assert calls == []


# ---- act_edit 上下文矩阵 ----

@pytest.mark.parametrize(
    "setup,expect",
    [
        ("rich_text", True),
        ("rich_text_compare", True),
        ("editor_route", False),
        ("folder", False),
        ("triple", False),
        ("image", False),
    ],
)
def test_act_edit_enabled_matrix(qapp, tmp_path, monkeypatch, setup, expect):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    if setup == "rich_text":
        w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    elif setup == "rich_text_compare":
        w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT_COMPARE)
    elif setup == "editor_route":
        w._create_text_session(
            SideSource.file(a), SideSource.clipboard("x"), kind=SessionKind.TEXT_COMPARE
        )
    elif setup == "folder":
        lp = tmp_path / "l"
        rp = tmp_path / "r"
        lp.mkdir()
        rp.mkdir()
        w._create_folder_session(str(lp), str(rp))
    elif setup == "triple":
        c = tmp_path / "c.txt"
        c.write_text("cc\n", encoding="utf-8")
        w._create_triple_session(a, b, str(c))
    elif setup == "image":
        img = tmp_path / "x.png"
        img.write_bytes(b"\x89PNG fake")
        w._create_image_session(str(img), str(img))
    assert w.act_edit.isEnabled() is expect, f"{setup}: act_edit 启用={expect}"


def test_act_edit_disabled_on_home(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    assert w.stack.currentWidget() is w.home
    assert not w.act_edit.isEnabled()


def test_toggle_guard_on_non_text_and_editor_route(qapp, tmp_path, monkeypatch):
    a, _b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    lp.mkdir()
    rp.mkdir()
    w._create_folder_session(str(lp), str(rp))
    assert w._current_session() is not None
    w._toggle_edit_mode()  # 文件夹会话:F4 no-op
    editor_route = TextCompareSession(
        view_colors("light"), SideSource.file(a), SideSource.clipboard("x"),
        kind=SessionKind.TEXT_COMPARE,
    )
    w._add_session(editor_route)
    w._toggle_edit_mode()  # 编辑器路由:F4 no-op
    assert editor_route.view_mode == "browse"


def test_rerun_editor_route_reports_live_diff_hint(qapp, tmp_path, monkeypatch):
    """积压收尾:编辑器路由点比较 → 状态栏明确提示(不再静默 no-op)。"""
    w = make_mw(qapp, monkeypatch)
    s = TextCompareSession(
        view_colors("light"), SideSource.clipboard("c1\n"), SideSource.clipboard("c2\n"),
        kind=SessionKind.TEXT_COMPARE, title="t",
    )
    w._add_session(s)
    assert s.is_rich is False  # 编辑器路由(实时 diff)
    w.act_compare.trigger()  # 比较按钮真实路径:rerunRequested → _rerun_session
    assert w.statusBar().currentMessage() == "实时比较已启用,无需手动比较"


# ---- worker 契约扩展:_text_task 返回原文/编码/主流EOL,_text_done 回填缓存 ----

def test_text_task_returns_texts_and_encodings(qapp, tmp_path):
    from twinscope.core.rules.ruleset import BUILT_IN
    from twinscope.core.types import DiffOptions

    a, b = _files(tmp_path)
    payload = mw.MainWindow._text_task(
        SideSource.file(a), SideSource.file(b), DiffOptions(), BUILT_IN["default"], None
    )
    assert len(payload) == 7  # 终审 I1 起随载荷携带两侧主流 EOL
    result, l_text, r_text, l_enc, r_enc, l_eol, r_eol = payload
    assert (l_text, r_text) == ("alpha\nbeta\n", "alpha\ngamma\n")
    assert "utf" in l_enc.lower() and "utf" in r_enc.lower()
    assert (l_eol, r_eol) == ("\n", "\n")  # LF 文件 → 主流 \n
    assert not result.identical
    # 非 file 侧:文本取快照,编码占位 "clipboard"
    p2 = mw.MainWindow._text_task(
        SideSource.clipboard("hi"), SideSource.blank(""), DiffOptions(),
        BUILT_IN["default"], None,
    )
    assert (p2[1], p2[3]) == ("hi", "clipboard")


def test_text_done_fills_cache_and_encodings(qapp, tmp_path, monkeypatch):
    from twinscope.core.diff.engine import compare
    from twinscope.core.rules.ruleset import BUILT_IN

    w = make_mw(qapp, monkeypatch)
    s = _rich_session(tmp_path)
    w._add_session(s)
    res = compare("x\n", "y\n", BUILT_IN["default"])
    w._text_done((res, "x\n", "y\n", "utf-8", "gbk", "\n", "\n"), w._generation, s)
    assert s._text_cache == {"left": "x\n", "right": "y\n"}
    assert s._encodings == {"left": "utf-8", "right": "gbk"}, "Task 4 保存用编码"
    assert s._eols == {"left": "\n", "right": "\n"}, "终审 I1:主流 EOL 回填(保存还原用)"
    assert s.text_view.left.result is res  # 富视图照常重放


# ---- 终审 C2:读取失败拒绝进入编辑态(不缓存 "")+ save_side 防线 ----

def test_enter_editing_refused_when_file_side_unreadable(qapp, tmp_path, monkeypatch):
    """终审 C2:冷缓存 + 同步读取失败(超大/二进制/IO)→ 拒进编辑态,绝不缓存 ""。"""
    import twinscope.gui.session as se
    from twinscope.core.types import FileTooLargeError

    def _boom(path, opt, token=None):
        raise FileTooLargeError(f"文件 300.0 MB 超过 200 MB 上限:{path}")

    monkeypatch.setattr(se, "load_text_side", _boom)
    s = _rich_session(tmp_path)
    assert s._text_cache == {}  # worker 未回填(早-F4 探针场景:worker 仍在跑)
    s.set_view_mode("editing")
    assert s.view_mode == "browse", "读取失败 → 拒绝进入(留在浏览态)"
    assert s.editor_view is None and s.text_view is not None, "原视图原样"
    assert s._text_cache == {}, "失败不得把空串缓存进原文缓存(Ctrl+S 截断文件之源)"
    assert "无法进入编辑模式" in (s.pending_status or ""), "须有拒绝原因状态提示"


def test_enter_editing_refused_when_file_vanished(qapp, tmp_path):
    """终审 C2 消失文件变体:file 侧路径不存在(OSError)→ 同样拒进。"""
    a = tmp_path / "a.txt"
    a.write_text("alpha\nbeta\n", encoding="utf-8", newline="\n")
    s = TextCompareSession(
        view_colors("light"), SideSource.file(str(tmp_path / "gone.txt")),
        SideSource.file(str(a)), kind=SessionKind.TEXT,
    )
    s.set_view_mode("editing")
    assert s.view_mode == "browse"
    assert s.editor_view is None
    assert "left" not in s._text_cache


def test_enter_editing_refused_reports_each_unreadable_side(qapp, tmp_path, monkeypatch):
    """终审 C2:两侧均不可读 → 每侧各报一条「无法进入编辑模式」。"""
    import twinscope.gui.session as se

    def _boom(path, opt, token=None):
        raise OSError("vanished")

    monkeypatch.setattr(se, "load_text_side", _boom)
    s = _rich_session(tmp_path)
    msgs = []
    s.statusMessage.connect(msgs.append)
    s.set_view_mode("editing")
    assert s.view_mode == "browse"
    hints = [m for m in msgs if "无法进入编辑模式" in m]
    assert len(hints) == 2, f"每个不可读侧各报一条:{hints}"
    assert any(m.startswith("左侧") for m in hints) and any(m.startswith("右侧") for m in hints)


def test_window_f4_refused_when_unreadable_stays_browse(qapp, tmp_path, monkeypatch):
    """终审 C2(窗口路径):F4 拒进编辑态 → act_edit 文案不变(不得卡在「退出编辑」)。"""
    import twinscope.gui.session as se
    from twinscope.core.types import FileTooLargeError

    monkeypatch.setattr(
        se, "load_text_side",
        lambda path, opt, token=None: (_ for _ in ()).throw(FileTooLargeError("超大")),
    )
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    w._toggle_edit_mode()
    s = w._sessions[0]
    assert s.view_mode == "browse" and s.editor_view is None
    assert w.act_edit.text() == "编辑", "拒进后动作文案保持「编辑」"
    assert not w.act_save.isEnabled(), "保存动作不得启用(编辑器不存在)"


def test_save_side_refuses_when_cache_entry_missing(qapp, tmp_path):
    """终审 C2 防线:file 侧从未成功读取(_text_cache 缺失)→ save_side 拒绝写回。"""
    s = _rich_session(tmp_path)
    s.set_view_mode("editing")
    a = s.l_src.value
    del s._text_cache["left"]  # 复现「从未成功读取」的缓存缺失态
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    before = open(a, "rb").read()
    assert s.save_side("left") == "failed"
    assert open(a, "rb").read() == before, "缺缓存侧拒绝写回(防陈旧/空缓冲截断原文件)"
    assert "拒绝保存" in (s.pending_status or "")


# ---- 终审 I3:closeEvent 拦截脏编辑会话(tab 关闭已有拦截,整窗关闭此前裸奔) ----

def _dirty_window_session(qapp, tmp_path, monkeypatch):
    """带脏编辑会话的窗口(真实 F4 路径);返回 (窗口, 会话, 左路径)。"""
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    w.show()
    qapp.processEvents()
    return w, s, str(a)


def test_close_event_dirty_cancel_aborts_close(qapp, tmp_path, monkeypatch):
    w, s, _a = _dirty_window_session(qapp, tmp_path, monkeypatch)
    _stub_question(monkeypatch, QMessageBox.StandardButton.Cancel)
    w.close()
    qapp.processEvents()
    assert w.isVisible(), "取消 → 中止关闭,窗口保留"
    assert s in w._sessions, "会话原样保留"
    assert s.editor_view.left_edit.toPlainText() == "alpha\nBETA\n", "编辑原样保留"


def test_close_event_dirty_discard_closes(qapp, tmp_path, monkeypatch):
    w, s, _a = _dirty_window_session(qapp, tmp_path, monkeypatch)
    _stub_question(monkeypatch, QMessageBox.StandardButton.Discard)
    w.close()
    qapp.processEvents()
    assert not w.isVisible(), "放弃修改 → 放行关闭"


def test_close_event_dirty_save_and_continue_persists_then_closes(qapp, tmp_path, monkeypatch):
    w, s, a = _dirty_window_session(qapp, tmp_path, monkeypatch)
    _stub_question(monkeypatch, QMessageBox.StandardButton.Save)
    w.close()
    qapp.processEvents()
    assert not w.isVisible(), "保存并继续 → 放行关闭"
    with open(a, encoding="utf-8", newline="") as f:
        assert f.read() == "alpha\nBETA\n", "关闭前已落盘"


def test_close_event_clean_sessions_close_without_dialog(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    w.show()
    qapp.processEvents()
    calls = _stub_question(monkeypatch, QMessageBox.StandardButton.Cancel)  # 弹了即失败
    w.close()
    qapp.processEvents()
    assert calls == [], "无脏会话 → 关闭不弹确认"
    assert not w.isVisible()


# ---- 编辑态语法高亮(用户报告 BUG):非 file 侧沿用文件侧语言 ----

def test_editor_highlight_lang_fallback_from_file_side(qapp, tmp_path):
    """file(.py)+clipboard:粘贴板侧编辑态应有语法颜色(沿用文件侧语言)。"""
    a = tmp_path / "a.py"
    a.write_text("def foo():\n    return 1\n", encoding="utf-8")
    s = TextCompareSession(
        view_colors("light"), SideSource.file(str(a)), SideSource.clipboard("x = 1\n"),
        kind=SessionKind.TEXT_COMPARE,
    )
    assert s.editor_view is not None
    assert s.editor_view._side_langs == {"left": "python", "right": "python"}, \
        "粘贴板侧沿用文件侧语言(此前 None=无高亮)"
    hl = s.editor_view._highlighters["right"]
    assert hl._lang == "python"


def test_editor_highlight_lang_none_when_no_file_side(qapp):
    """双侧均无文件来源(clipboard+blank):无从判定语言,维持 None。"""
    s = TextCompareSession(
        view_colors("light"), SideSource.clipboard("x = 1\n"), SideSource.blank(""),
        kind=SessionKind.TEXT_COMPARE,
    )
    assert s.editor_view._side_langs == {"left": None, "right": None}
