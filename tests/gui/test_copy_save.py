"""Task 4:复制到对侧 + 保存(Ctrl+S)——映射定位/编码保留/空白另存为/三选确认。

覆盖:
- copy_to_other_side:映射位置**插入**语义(不删除对侧原有行,任务简报裁决)、
  无映射行取最近已映射邻行之后、两侧无任何映射行 False no-op、原生撤销栈(AC-03-10)
- set_side_text 同文跳过 + 编辑态 F5 清脏与缓存同步(Task 3 评审强制条件 2)
- save_side:file 写回探测编码保留 / clipboard no-target / blank 另存为 / 失败与取消
- 主窗:act_save/act_copy_lr/act_copy_rl 上下文门控、Ctrl+S/Ctrl+←/→ 快捷键、
  _save_current、_confirm_discard 三选(保存并继续/放弃修改/取消,强制条件 1)
"""
import builtins

from PySide6.QtGui import QShortcut, QTextCursor
from PySide6.QtWidgets import QMessageBox

from twinscope.gui.session import SessionKind, SideSource, TextCompareSession
from twinscope.gui.theme import view_colors
from tests.gui.helpers import make_mw, stub_question as _stub_question, two_files

# save_side 直接调用内建 open(不经模块属性),拦截须打在 builtins 上;
# 只拦写模式,读(loader 探测/对话框)放行
_REAL_OPEN = builtins.open


def _boom_open(path, mode="r", *a, **k):
    if any(m in mode for m in ("w", "a", "x")):
        raise OSError("disk full")
    return _REAL_OPEN(path, mode, *a, **k)


def _files(tmp_path, ext="txt"):
    # newline="\n":钉住 LF,断言不经平台换行翻译(与 test_edit_mode 一致)
    return two_files(tmp_path, "alpha\nbeta\n", "alpha\ngamma\n", ext=ext)


def _rich_session(tmp_path, **kw):
    a, b = _files(tmp_path, ext=kw.pop("ext", "txt"))
    kw.setdefault("kind", SessionKind.TEXT)
    kw.setdefault("title", "a.txt")
    return TextCompareSession(
        view_colors("light"), SideSource.file(a), SideSource.file(b), **kw
    )


def _stub_save_file_dialog(monkeypatch, result: str):
    """QFileDialog.getSaveFileName 替身(blank_text_view 方法内 import 该类)。"""
    from PySide6.QtWidgets import QFileDialog

    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        staticmethod(lambda *a, **k: (result, "")),
    )


def _editing_session(tmp_path):
    """富路由会话并进入编辑态(编辑器视图已预填缓存,与真实 F4 路径一致)。"""
    s = _rich_session(tmp_path)
    s.set_view_mode("editing")
    return s


def _cursor_at(edit, line: int, select_to: int | None = None) -> None:
    """把该侧光标放到第 line 行行首;select_to 给出时选中 [line, select_to] 整行。"""
    doc = edit.document()
    cur = edit.textCursor()
    cur.setPosition(doc.findBlockByNumber(line).position())
    if select_to is not None:
        b = doc.findBlockByNumber(select_to)
        cur.setPosition(b.position() + b.length() - 1, QTextCursor.MoveMode.KeepAnchor)
    edit.setTextCursor(cur)


# ---- copy_to_other_side:映射定位插入(视图层) ----

def test_copy_current_line_to_other_side(qapp, tmp_path):
    s = _editing_session(tmp_path)
    ev = s.editor_view
    _cursor_at(ev.left_edit, 0)  # 第 0 行行首,无选区
    assert ev.copy_to_other_side("left") == "inserted"
    # 插入语义:left 第 0 行插入到映射行(right 第 0 行)之前,原有内容后移
    assert ev.right_edit.toPlainText() == "alpha\nalpha\ngamma\n"


def test_copy_selection_inserts_at_mapped_position(qapp, tmp_path):
    s = _editing_session(tmp_path)
    ev = s.editor_view
    _cursor_at(ev.left_edit, 0, select_to=1)  # 选中左第 0-1 行
    assert ev.copy_to_other_side("left") == "inserted"
    assert ev.right_edit.toPlainText() == "alpha\nbeta\nalpha\ngamma\n", \
        "选区两行插入到映射行之前,原内容保留(插入语义,不替换)"


def test_copy_unmapped_line_after_nearest_mapped_neighbor(qapp, tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("alpha\nbeta\ndelta\n", encoding="utf-8", newline="\n")
    b = tmp_path / "b.txt"
    b.write_text("alpha\ngamma\n", encoding="utf-8", newline="\n")
    s = TextCompareSession(
        view_colors("light"), SideSource.file(str(a)), SideSource.file(str(b)),
        kind=SessionKind.TEXT,
    )
    s.set_view_mode("editing")
    ev = s.editor_view
    _cursor_at(ev.left_edit, 2)  # 左第 2 行(delta)为单侧填充行,无映射
    assert ev.copy_to_other_side("left") == "inserted"
    # 最近已映射邻行 = 左第 1 行(→ 右第 1 行)→ 其后插入
    assert ev.right_edit.toPlainText() == "alpha\ngamma\ndelta\n"


def test_copy_returns_false_when_no_mapped_rows(qapp):
    from twinscope.gui.blank_text_view import TextEditorView

    v = TextEditorView(view_colors("light"), (True, "x\n"), (True, ""))  # 单侧全填充
    assert v.copy_to_other_side("left") == "none"
    assert v.right_edit.toPlainText() == ""  # no-op
    v.left_edit.setPlainText("")
    v.right_edit.setPlainText("")
    v._recompute()  # 全同(双空)→ mapping 无任何映射行
    assert v.copy_to_other_side("right") == "none"
    assert v.left_edit.toPlainText() == ""


def test_copy_without_result_returns_false(qapp):
    from twinscope.gui.blank_text_view import TextEditorView

    v = TextEditorView(view_colors("light"))  # 双空 → 构造期不重算,_last_result=None
    assert v._last_result is None
    assert v.copy_to_other_side("left") == "none"


def test_copy_undo_restores_original_and_diff(qapp, tmp_path):
    s = _editing_session(tmp_path)
    ev = s.editor_view
    before_stats = ev.stats_label.text()
    _cursor_at(ev.left_edit, 0)
    assert ev.copy_to_other_side("left") == "inserted"
    assert ev.right_edit.toPlainText() != "alpha\ngamma\n"
    ev._recompute()  # 插入后防抖重算(测试手动触发)
    assert ev.stats_label.text() != before_stats
    ev.right_edit.undo()  # AC-03-10:原生撤销栈覆盖
    assert ev.right_edit.toPlainText() == "alpha\ngamma\n"
    ev._recompute()
    assert ev.stats_label.text() == before_stats, "撤销恢复原文本与差异状态"


# ---- set_side_text 同文跳过 + 编辑态 F5 清脏(Task 3 评审强制条件 2) ----

def test_set_side_text_same_text_skips_churn(qapp, tmp_path):
    s = _editing_session(tmp_path)
    ev = s.editor_view
    hits: list = []
    ev.left_edit.textChanged.connect(lambda: hits.append(1))
    ev.set_side_text("left", "alpha\nbeta\n")  # 与当前同文
    assert hits == [], "同文不得触发 textChanged(避免防抖重算 churn)"
    assert not ev._debounce.isActive()
    ev.set_side_text("left", "alpha\nBETA\n")
    assert hits == [1]  # 内容不同照常替换
    assert ev._debounce.isActive()


def test_f5_in_editing_unchanged_file_not_dirty(qapp, tmp_path):
    """强制条件 2:编辑态 F5,文件未变 → 不误报脏(修 textChanged 假脏)。"""
    s = _editing_session(tmp_path)
    ev = s.editor_view
    s.reload("left")
    assert ev.left_edit.toPlainText() == "alpha\nbeta\n"
    assert not ev.left_edit.isReadOnly()
    assert not s.is_dirty
    assert not ev._debounce.isActive(), "同文跳过 setPlainText"


def test_f5_after_external_change_updates_and_not_dirty(qapp, tmp_path):
    """强制条件 2:外部改盘后 F5 → 编辑器更新为新盘文且不脏(缓存同步)。"""
    s = _editing_session(tmp_path)
    a = s.l_src.value
    with open(a, "w", encoding="utf-8", newline="\n") as f:
        f.write("alpha\nbeta2\n")
    s.reload("left")
    assert s.editor_view.left_edit.toPlainText() == "alpha\nbeta2\n"
    assert not s.is_dirty
    assert s._text_cache["left"] == "alpha\nbeta2\n", "重载后缓存同步(否则后续比较用旧缓存误报脏)"


def test_edit_then_f5_replaces_content_and_cleans(qapp, tmp_path):
    """编辑 → F5:该侧重置为磁盘文本(重载语义),脏标记随之清除。"""
    s = _editing_session(tmp_path)
    ev = s.editor_view
    ev.left_edit.setPlainText("alpha\nBETA\n")
    assert s.is_dirty
    s.reload("left")
    assert ev.left_edit.toPlainText() == "alpha\nbeta\n"
    assert not s.is_dirty, "F5 该侧重置为盘文 = 干净基线"


# ---- save_side:file / clipboard / blank / 失败 ----

def test_save_file_side_writes_disk_returns_saved(qapp, tmp_path):
    s = _editing_session(tmp_path)
    a = s.l_src.value
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    st = s.save_side("left")
    assert st == "saved"
    with open(a, encoding="utf-8", newline="") as f:
        assert f.read() == "alpha\nBETA\n"
    assert s._text_cache["left"] == "alpha\nBETA\n"
    assert not s.is_dirty, "保存成功清脏"


def test_save_writes_newline_verbatim_no_platform_translation(qapp, tmp_path):
    """newline="":编辑器文本按原样落盘(Windows 不做 \n→\r\n 翻译)。"""
    s = _editing_session(tmp_path)
    a = s.l_src.value
    s.editor_view.left_edit.setPlainText("l1\nl2\n")
    assert s.save_side("left") == "saved"
    with open(a, "rb") as _f:
        assert _f.read() == b"l1\nl2\n"


def test_save_gbk_file_preserves_encoding(qapp, tmp_path):
    """GBK 文件:编辑改一行 → save → 磁盘 bytes 仍可 gbk 解码(探测编码保留)。"""
    a = tmp_path / "gbk.txt"
    a.write_bytes(b"\xd6\xd0\xce\xc4\n")  # gbk "中文\n"
    s = TextCompareSession(
        view_colors("light"), SideSource.file(str(a)), SideSource.blank(""),
        kind=SessionKind.TEXT_COMPARE,
    )
    s.set_view_mode("editing")  # 无缓存 → _read_file 同步兜底并回填探测编码
    # charset-normalizer 对该样本返回 gb18030(gbk 超集,字节兼容)——断言 gbk 族而非精确名
    assert s._encodings["left"] in ("gbk", "gb18030", "cp936"), "同步兜底读取须回填编码(F4 先于 worker 亦然)"
    s.editor_view.left_edit.setPlainText("中文\n补充\n")
    assert s.save_side("left") == "saved"
    assert a.read_bytes().decode("gbk") == "中文\n补充\n"


def test_save_clipboard_side_returns_no_target(qapp, tmp_path):
    a, _ = _files(tmp_path)
    s = TextCompareSession(
        view_colors("light"), SideSource.file(a), SideSource.clipboard("clip\n"),
        kind=SessionKind.TEXT_COMPARE,
    )
    s.set_view_mode("editing")
    assert s.save_side("right") == "no-target"


def test_save_blank_side_saves_via_dialog(qapp, tmp_path, monkeypatch):
    s = TextCompareSession(
        view_colors("light"), SideSource.blank(""), SideSource.blank(""),
        kind=SessionKind.TEXT_COMPARE,
    )
    s.set_view_mode("editing")
    s.editor_view.left_edit.setPlainText("scratch draft\n")
    out = tmp_path / "out.txt"
    _stub_save_file_dialog(monkeypatch, str(out))
    st = s.save_side("left")
    assert st == "saved-as"
    assert out.read_text(encoding="utf-8") == "scratch draft\n"
    assert s._text_cache["left"] == "scratch draft\n"
    assert not s.is_dirty


def test_save_blank_side_dialog_cancelled(qapp, tmp_path, monkeypatch):
    s = TextCompareSession(
        view_colors("light"), SideSource.blank(""), SideSource.blank(""),
        kind=SessionKind.TEXT_COMPARE,
    )
    s.set_view_mode("editing")
    s.editor_view.left_edit.setPlainText("draft\n")
    _stub_save_file_dialog(monkeypatch, "")  # 对话框取消 → 空路径
    assert s.save_side("left") == "cancelled"
    assert s.is_dirty, "取消保存不清脏"


def test_save_failure_returns_failed_and_reports(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(builtins, "open", _boom_open)  # 内建 open 打在 builtins;写模式炸,读放行
    s = _editing_session(tmp_path)
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    assert s.save_side("left") == "failed"
    assert "保存失败" in (s.pending_status or "")
    assert s.is_dirty, "失败不清脏"


# ---- 主窗:_save_current / act 门控 / 快捷键 / 浏览态提示 ----

def test_save_current_saves_both_sides_clears_dirty_marker(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    assert w.tabs.tabText(w.tabs.indexOf(s)) == f"● {s.title}"
    statuses = w._save_current()
    assert statuses == {"left": "saved", "right": "saved"}
    with open(a, encoding="utf-8", newline="") as _f:
        assert _f.read() == "alpha\nBETA\n"
    assert not s.is_dirty
    assert w.tabs.tabText(w.tabs.indexOf(s)) == s.title, "保存后 ● 标记刷新"
    assert w.statusBar().currentMessage() == "已保存"


def test_save_current_no_target_hints_then_saved_summary(qapp, tmp_path, monkeypatch):
    """Fix round 2:no-target 不阻断 —— 提示后继续保存下一侧;至少一侧落盘 →「已保存」收尾。"""
    a, _ = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    s = TextCompareSession(
        view_colors("light"), SideSource.file(a), SideSource.clipboard("clip\n"),
        kind=SessionKind.TEXT_COMPARE, title="t",
    )
    w._add_session(s)
    s.set_view_mode("editing")  # 编辑器路由:程序化进入(窗口 F4 仅富路由)
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    msgs = []
    w.statusBar().messageChanged.connect(msgs.append)
    statuses = w._save_current()
    assert statuses == {"left": "saved", "right": "no-target"}
    assert "粘贴板侧无保存目标" in msgs, "no-target 提示仍须发出"
    assert msgs[-1] == "已保存", "有侧落盘 → 已保存收尾"
    assert not s.is_dirty


def test_save_current_not_editing_returns_none(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    before = w.statusBar().currentMessage()
    assert w._save_current() is None, "浏览态无编辑器文本可保存"
    assert w.statusBar().currentMessage() == before


def test_act_save_and_copy_context_matrix(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    acts = (w.act_save, w.act_copy_lr, w.act_copy_rl)
    assert all(not act.isEnabled() for act in acts), "浏览态禁用"
    w._toggle_edit_mode()
    assert s.is_editing
    assert all(act.isEnabled() for act in acts), "编辑态启用"
    w._toggle_edit_mode()  # 干净退出 → browse
    assert all(not act.isEnabled() for act in acts)
    # 非文本会话:禁用
    lp = tmp_path / "l"
    lp.mkdir()
    w._create_folder_session(str(lp), str(lp))
    assert all(not act.isEnabled() for act in acts)


def test_save_and_copy_shortcuts_installed(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    assert w.act_save.text() == "保存"
    assert w.act_copy_lr.text() == "→ 复制到右侧"
    assert w.act_copy_rl.text() == "← 复制到左侧"
    keys = {s.key().toString() for s in w.findChildren(QShortcut)}
    assert {"Ctrl+S", "Ctrl+Right", "Ctrl+Left"} <= keys


def test_copy_attempt_in_browse_shows_hint(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    w._copy_to_other_side("left")  # 浏览态尝试
    assert w.statusBar().currentMessage() == "进入编辑模式(F4)后可复制到对侧"
    lp = tmp_path / "l"
    lp.mkdir()
    w._create_folder_session(str(lp), str(lp))
    w._copy_to_other_side("right")  # 非文本会话:同样提示
    assert w.statusBar().currentMessage() == "进入编辑模式(F4)后可复制到对侧"


def test_copy_side_forwarded_via_session(qapp, tmp_path):
    s = _editing_session(tmp_path)
    _cursor_at(s.editor_view.left_edit, 0)
    assert s.copy_side("left") == "inserted"
    assert s.editor_view.right_edit.toPlainText() == "alpha\nalpha\ngamma\n"
    s.mark_clean()
    s.set_view_mode("browse")
    assert s.copy_side("left") == "none", "浏览态无编辑器视图 → none"


# ---- 重复复制防护(用户报告 BUG 1):差异已消除后再复制 → duplicate no-op ----

def test_copy_changed_line_twice_is_duplicate(qapp, tmp_path):
    """changed 行对复制消除差异后,再次复制同一行 → duplicate(映射行已是副本)。"""
    a = tmp_path / "a.txt"
    a.write_text("alpha\nbeta\n", encoding="utf-8", newline="\n")
    b = tmp_path / "b.txt"
    b.write_text("alpha\ngamma\n", encoding="utf-8", newline="\n")
    s = TextCompareSession(
        view_colors("light"), SideSource.file(str(a)), SideSource.file(str(b)),
        kind=SessionKind.TEXT,
    )
    s.set_view_mode("editing")
    ev = s.editor_view
    _cursor_at(ev.left_edit, 1)  # 左 beta ↔ 右 gamma(changed 对)
    assert ev.copy_to_other_side("left") == "inserted"
    assert ev.right_edit.toPlainText() == "alpha\nbeta\ngamma\n"
    ev._recompute()  # 重算:beta 已映射,gamma 成单侧填充
    _cursor_at(ev.left_edit, 1)  # 光标仍左行 1(beta)
    assert ev.copy_to_other_side("left") == "duplicate", "差异已消除,重复复制被拒"
    assert ev.right_edit.toPlainText() == "alpha\nbeta\ngamma\n", "零重复插入"


def test_copy_after_copy_refill_is_duplicate(qapp, tmp_path):
    """复制一次消除差异后再次复制同一行 → duplicate(用户报告场景)。"""
    a = tmp_path / "a.txt"
    a.write_text("alpha\nbeta\ndelta\n", encoding="utf-8", newline="\n")
    b = tmp_path / "b.txt"
    b.write_text("alpha\ngamma\n", encoding="utf-8", newline="\n")
    s = TextCompareSession(
        view_colors("light"), SideSource.file(str(a)), SideSource.file(str(b)),
        kind=SessionKind.TEXT,
    )
    s.set_view_mode("editing")
    ev = s.editor_view
    _cursor_at(ev.left_edit, 2)  # delta → 右侧尾部插入
    assert ev.copy_to_other_side("left") == "inserted"
    assert ev.right_edit.toPlainText() == "alpha\ngamma\ndelta\n"
    ev._recompute()  # 防抖重算:diff 消除(delta 已映射)
    _cursor_at(ev.left_edit, 2)  # 光标仍在源行 delta
    assert ev.copy_to_other_side("left") == "duplicate", "差异已消除,重复复制被拒"
    assert ev.right_edit.toPlainText() == "alpha\ngamma\ndelta\n", "零重复插入"


def test_duplicate_check_allows_real_diff_multiline(qapp, tmp_path):
    """多行选区:目标处部分相似但序列不完全相同 → 真差异仍允许复制。"""
    a = tmp_path / "a.txt"
    a.write_text("alpha\nbeta\nx\ny\n", encoding="utf-8", newline="\n")
    b = tmp_path / "b.txt"
    b.write_text("alpha\nbeta\n", encoding="utf-8", newline="\n")
    s = TextCompareSession(
        view_colors("light"), SideSource.file(str(a)), SideSource.file(str(b)),
        kind=SessionKind.TEXT,
    )
    s.set_view_mode("editing")
    ev = s.editor_view
    _cursor_at(ev.left_edit, 2, select_to=3)  # 选中 x\ny 两行
    assert ev.copy_to_other_side("left") == "inserted"
    assert ev.right_edit.toPlainText() == "alpha\nbeta\nx\ny\n"


# ---- _confirm_discard 三选(Task 3 评审强制条件 1) ----

def test_confirm_discard_save_and_continue_proceeds(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    _stub_question(monkeypatch, QMessageBox.StandardButton.Save)
    assert w._confirm_discard(s) is True, "保存并继续 → 放行"
    with open(a, encoding="utf-8", newline="") as _f:
        assert _f.read() == "alpha\nBETA\n", "先落盘"
    assert not s.is_dirty, "dirty 清除"


def test_confirm_discard_save_failed_stays_editing(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(builtins, "open", _boom_open)  # 同上:内建拦截,写模式炸
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    _stub_question(monkeypatch, QMessageBox.StandardButton.Save)
    assert w._confirm_discard(s) is False, "保存失败视同取消"
    assert s.is_editing and s.is_dirty, "留在编辑态且保持脏标记"


def test_confirm_discard_discard_and_cancel_regression(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    _stub_question(monkeypatch, QMessageBox.StandardButton.Discard)
    assert w._confirm_discard(s) is True  # 放弃修改(Task 3 行为保持)
    _stub_question(monkeypatch, QMessageBox.StandardButton.Cancel)
    s.editor_view.left_edit.setPlainText("alpha\nBETA2\n")
    assert w._confirm_discard(s) is False  # 取消


def test_close_session_save_and_continue(qapp, tmp_path, monkeypatch):
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    _stub_question(monkeypatch, QMessageBox.StandardButton.Save)
    w._close_session(w.tabs.indexOf(s))
    assert s not in w._sessions, "保存并继续 → 关闭放行"
    with open(a, encoding="utf-8", newline="") as _f:
        assert _f.read() == "alpha\nBETA\n"


# ---- Fix round 2:脏标记改为基线状态计算(no-target 不阻断/部分失败保护/单侧重载保护) ----
# 脏 = texts() != 基线快照(每侧独立基线分量);保存成功只回写该侧基线,
# 重载/换源只重置该侧基线 —— 另一侧未保存编辑独立受 ● 保护。

def test_view_computed_dirty_and_side_baseline(qapp):
    """视图层:脏为状态计算;set_side_baseline 单侧回写;dirtyChanged 边沿触发。"""
    from twinscope.gui.blank_text_view import TextEditorView

    v = TextEditorView(view_colors("light"), (True, "l0\n"), (True, "r0\n"))
    seen: list = []
    v.dirtyChanged.connect(seen.append)
    assert not v.is_dirty
    v.left_edit.setPlainText("l1\n")
    v.right_edit.setPlainText("r1\n")
    assert v.is_dirty
    assert seen == [True], "边沿触发:连续编辑只发一次 True"
    v.set_side_baseline("left", "l1\n")  # 左侧保存回写 → 该侧视为干净
    assert v.is_dirty, "另一侧仍偏离基线 → 整视图保持脏(部分失败保护)"
    v.set_side_baseline("right", "r1\n")
    assert not v.is_dirty
    assert seen == [True, False], "仅在计算脏状态实际翻转时发射"
    v.mark_clean()  # 幂等:已净不再发
    assert seen == [True, False]


def _editor_route_session(w, tmp_path, left_src, right_src):
    s = TextCompareSession(
        view_colors("light"), left_src, right_src,
        kind=SessionKind.TEXT_COMPARE, title="t",
    )
    w._add_session(s)
    s.set_view_mode("editing")  # 编辑器路由:程序化进入(窗口 F4 仅富路由)
    return s


def test_save_current_no_target_left_continues_to_right(qapp, tmp_path, monkeypatch):
    """Critical:左=clipboard(无保存目标)不得阻断右侧落盘 —— Ctrl+S 须能持久化右(文件)侧。"""
    _, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    s = _editor_route_session(w, tmp_path, SideSource.clipboard("clip\n"), SideSource.file(b))
    s.editor_view.right_edit.setPlainText("alpha\nGAMMA\n")
    msgs: list = []
    w.statusBar().messageChanged.connect(msgs.append)
    statuses = w._save_current()
    assert statuses == {"left": "no-target", "right": "saved"}, "no-target 后继续尝试右侧"
    with open(b, encoding="utf-8", newline="") as _f:
        assert _f.read() == "alpha\nGAMMA\n", "右侧编辑须落盘(此前左侧 no-target 即 break 从未尝试)"
    assert "粘贴板侧无保存目标" in msgs
    assert not s.is_dirty, "右侧已落盘=该侧新基线;左侧未偏离 → 视图干净"


def test_confirm_discard_save_with_no_target_side_persists_other(qapp, tmp_path, monkeypatch):
    """Critical:「保存并继续」在一侧 no-target 时须先落盘另一侧再放行(browse 重建按盘读)。"""
    _, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    s = _editor_route_session(w, tmp_path, SideSource.clipboard("clip\n"), SideSource.file(b))
    s.editor_view.right_edit.setPlainText("alpha\nGAMMA\n")
    _stub_question(monkeypatch, QMessageBox.StandardButton.Save)
    assert w._confirm_discard(s) is True, "有侧成功落盘且无失败/取消 → 放行"
    with open(b, encoding="utf-8", newline="") as _f:
        assert _f.read() == "alpha\nGAMMA\n", "放行前另一侧必须已落盘,否则重建即静默丢失"
    assert not s.is_dirty


def test_confirm_discard_save_all_no_target_stays_editing(qapp, tmp_path, monkeypatch):
    """Critical:全部侧 no-target(什么都没落盘)不得视同已保存放行 → 留在编辑态保持脏。"""
    w = make_mw(qapp, monkeypatch)
    s = _editor_route_session(
        w, tmp_path, SideSource.clipboard("c1\n"), SideSource.clipboard("c2\n")
    )
    s.editor_view.left_edit.setPlainText("c1 edited\n")
    _stub_question(monkeypatch, QMessageBox.StandardButton.Save)
    assert w._confirm_discard(s) is False
    assert s.is_editing and s.is_dirty, "无可落盘目标 → 用户应改选 放弃/取消"


def test_save_current_all_no_target_hints_once_stays_dirty(qapp, tmp_path, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    s = _editor_route_session(
        w, tmp_path, SideSource.clipboard("c1\n"), SideSource.clipboard("c2\n")
    )
    s.editor_view.left_edit.setPlainText("c1 edited\n")
    msgs: list = []
    w.statusBar().messageChanged.connect(msgs.append)
    statuses = w._save_current()
    assert statuses == {"left": "no-target", "right": "no-target"}, "两侧都尝试"
    assert msgs.count("粘贴板侧无保存目标") == 1, "提示只发一次"
    assert "已保存" not in msgs, "没有任何侧落盘不发「已保存」"
    assert s.is_dirty


def test_save_current_partial_failure_keeps_other_side_dirty(qapp, tmp_path, monkeypatch):
    """Important 2:左保存成功右失败 → 右侧未保存编辑仍须受 ● 保护(不得整视图置净)。"""
    a, b = _files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    s = w._sessions[0]
    w._toggle_edit_mode()
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    s.editor_view.right_edit.setPlainText("alpha\nGAMMA\n")

    def _boom_right_open(path, mode="r", *args, **kwargs):
        if any(m in mode for m in ("w", "a", "x")) and str(path) == str(b):
            raise OSError("disk full")
        return _REAL_OPEN(path, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", _boom_right_open)  # 仅右侧写模式炸
    statuses = w._save_current()
    assert statuses == {"left": "saved", "right": "failed"}
    assert s.is_dirty, "左已保存只回写左侧基线;右侧偏离基线 → 整视图仍脏"
    _stub_question(monkeypatch, QMessageBox.StandardButton.Cancel)
    w._close_session(w.tabs.indexOf(s))
    assert s in w._sessions, "右侧仍有未保存编辑 → 关闭须被拦截"


def test_reload_one_side_keeps_other_side_dirty(qapp, tmp_path):
    """Important 3:编辑右后 F5 重载左(内容未变)→ 右侧 ● 保护不得被清。"""
    s = _editing_session(tmp_path)
    ev = s.editor_view
    ev.right_edit.setPlainText("alpha\nGAMMA\n")
    assert s.is_dirty
    s.reload("left")
    assert ev.left_edit.toPlainText() == "alpha\nbeta\n"
    assert ev.right_edit.toPlainText() == "alpha\nGAMMA\n"
    assert s.is_dirty, "单侧重载只重置该侧基线,另一侧未保存编辑保持脏"


def test_reload_edited_side_resets_only_that_side_baseline(qapp, tmp_path):
    """重载语义 = 该侧重置为来源文本(该侧新基线);另一侧脏状态独立保留。"""
    s = _editing_session(tmp_path)
    ev = s.editor_view
    ev.left_edit.setPlainText("alpha\nBETA\n")
    ev.right_edit.setPlainText("alpha\nGAMMA\n")
    s.reload("left")
    assert ev.left_edit.toPlainText() == "alpha\nbeta\n", "被重载侧重置为盘文"
    assert s.is_dirty, "右侧未保存编辑仍脏"
    ev.right_edit.setPlainText("alpha\ngamma\n")
    assert not s.is_dirty, "两侧都回到基线 → 净"
