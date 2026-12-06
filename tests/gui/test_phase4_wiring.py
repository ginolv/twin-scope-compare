"""四期 T7 视图接线:粒度/行内开关广播、Tab 空格、移动块染色、相似行配对渲染、下钻路由、快照透传。

七项(任务简报 Step 1):
1. 粒度广播:char 模式单字符 span;
2. 行内显示关 = 画面零行内 span(像素);
3. Tab 空格插入与 tab_width 联动(Shift+Tab 不变);
4. moved 行背景 = ViewColors.moved(左按 result.moved;右按约束① move_pairs 段对);
5. 相似行强制 inline 路径:绘制期对侧行取自 pairs(透传至渲染);
6. 下钻三分支:图片/二进制/其余(stub 或信号捕获);
7. 快照四键透传:detect_moves/similar_lines → 引擎 kwargs;recursive/ignore_codepage → 扫描 kwargs。
"""

import fnmatch
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest

from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.core.scan.scanner import FolderScanner
from twinscope.core.types import Granularity
from twinscope.gui import main_window as mw
from twinscope.gui.blank_text_view import TextEditorView
from twinscope.gui.folder_view import FolderView
from twinscope.gui.session import FolderSession, SessionKind, SideSource, TextCompareSession
from twinscope.gui.text_view import DiffTextView
from twinscope.gui.theme import view_colors
from tests.gui.helpers import two_files, wait_until, write_tree

MOVED_HINT = "二进制文件,请用十六进制比较"


def _view(side: str = "left", w: int = 360, h: int = 200) -> DiffTextView:
    v = DiffTextView(side, view_colors("light"))
    v.resize(w, h)
    v.show()
    return v


def _color_bands(img, rgba: int, lh: int) -> tuple[set[int], int]:
    """扫描图像:返回等于 rgba 的像素所在段带号集合(y // lh)与总命中数。"""
    bands: set[int] = set()
    hits = 0
    for y in range(img.height()):
        for x in range(img.width()):
            if img.pixel(x, y) == rgba:
                bands.add(y // lh)
                hits += 1
    return bands, hits


# ---- 1. 粒度广播:char 模式单字符 span ----


def test_inline_granularity_broadcast_char_spans(qapp):
    v = _view()
    from twinscope.core.types import Hunk, RowMapping, TextDiffResult

    res = TextDiffResult(["aXbY\n"], ["abcd\n"], [Hunk(0, 1, 0, 1)], [RowMapping(0, 0, 0)])
    v.set_result(res)
    word = v._inline.spans_for(0, "aXbY", "abcd")[0]
    assert [(s.start, s.end) for s in word] == [(0, 4)]  # 词级:整词 span
    v.set_inline_options("char", True)
    assert v._inline.granularity is Granularity.CHAR  # 换粒度:缓存按新粒度重建
    spans = v._inline.spans_for(0, "aXbY", "abcd")[0]
    assert [(s.start, s.end) for s in spans] == [(1, 2), (3, 4)]  # 单字符 span
    v.set_inline_options("word", True)
    assert v._inline.granularity is Granularity.WORD
    assert [(s.start, s.end) for s in v._inline.spans_for(0, "aXbY", "abcd")[0]] == [(0, 4)]


def test_inline_options_session_broadcast_and_rebuild(qapp, tmp_path):
    """会话/三栏面转发 + 路由重建后按缓存值重放(沿 set_display_options 面)。"""
    from twinscope.gui.session import TextCompareSession
    from twinscope.gui.triple_view import TripleTextView

    f = tmp_path / "a.py"
    f.write_text("x = 1\n", encoding="utf-8")
    g = tmp_path / "b.py"
    g.write_text("y = 2\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(f)), SideSource.file(str(g)))
    s.set_inline_options("char", False)
    for pane in (s.text_view.left, s.text_view.right):
        assert pane._inline.granularity is Granularity.CHAR
        assert pane._show_inline is False
    s.set_view_mode("editing")
    s.set_view_mode("browse")  # 重建富视图 → 缓存值重放
    assert s.text_view.left._inline.granularity is Granularity.CHAR
    t = TripleTextView(view_colors("light"))
    t.set_inline_options("char", True)
    assert all(p._inline.granularity is Granularity.CHAR for p in t.panes)


def test_main_window_broadcasts_inline_options(qapp, tmp_path):
    w = mw.MainWindow()
    a = tmp_path / "a.txt"
    a.write_text("alpha beta\n", encoding="utf-8")
    b = tmp_path / "b.txt"
    b.write_text("alpha gamma\n", encoding="utf-8")
    w._create_text_session(SideSource.file(str(a)), SideSource.file(str(b)), kind=SessionKind.TEXT)
    wait_until(lambda: w._sessions and w._sessions[0].text_view.left.result is not None, qapp)
    opts = dict(mw.OPTION_DEFAULTS)
    opts["text/inline_granularity"] = "char"
    opts["text/show_inline"] = False
    w._apply_options(opts)
    tv = w._sessions[0].text_view
    assert tv.left._inline.granularity is Granularity.CHAR
    assert tv.left._show_inline is False and tv.right._show_inline is False


# ---- 2. 显示关 = 无行内 span(像素) ----


def test_show_inline_off_paints_no_inline_spans(qapp):
    v = _view()
    left, right = "alpha beta\n", "alpha gamma\n"
    from twinscope.core.types import Hunk, RowMapping, TextDiffResult

    res = TextDiffResult([left], [right], [Hunk(0, 1, 0, 1)], [RowMapping(0, 0, 0)])
    v.set_result(res)
    c = view_colors("light")
    v.set_inline_options("word", True)
    _bands_on, hits_on = _color_bands(
        v.viewport().grab().toImage(), QColor(c.inline_left).rgba(), v.line_height
    )
    assert hits_on > 0  # 显示开:行内背景在画面上
    v.set_inline_options("word", False)
    _bands_off, hits_off = _color_bands(
        v.viewport().grab().toImage(), QColor(c.inline_left).rgba(), v.line_height
    )
    assert hits_off == 0  # 显示关:零行内 span
    assert not v.viewport().grab().isNull()


# ---- 3. Tab 空格插入与 tab_width 联动 ----


def test_tab_key_inserts_spaces_linked_to_tab_width(qapp):
    v = TextEditorView(view_colors("light"), (True, ""), (True, ""))
    e = v.left_edit
    v.set_display(False, False, 6)  # tab_width=6 → Tab 插 6 空格
    v.set_tab_spaces(True)
    QTest.keyClick(e, Qt.Key.Key_Tab)
    assert e.toPlainText() == " " * 6
    QTest.keyClick(e, Qt.Key.Key_Tab)
    assert e.toPlainText() == " " * 12  # 光标处追加
    QTest.keyClick(e, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
    assert e.toPlainText() == " " * 12 + "\t"  # Shift+Tab 不变:原生 tab 语义(非空格)
    v.set_tab_spaces(False)
    QTest.keyClick(e, Qt.Key.Key_Tab)
    assert e.toPlainText() == " " * 12 + "\t\t"  # 关闭恢复原生 tab 字符
    QTest.keyClick(v.right_edit, Qt.Key.Key_Tab)
    assert v.right_edit.toPlainText() == "\t"  # 右侧同一拦截面(未开启 → 原生)


def test_tab_intercept_skips_readonly_panes(qapp):
    """评审 Critical:只读侧 Tab 不得被 insertText 绕过改写(isReadOnly 防护)。"""
    v = TextEditorView(view_colors("light"), (False, "readonly side"), (True, ""))
    assert v.left_edit.isReadOnly()
    v.set_display(False, False, 4)
    v.set_tab_spaces(True)
    QTest.keyClick(v.left_edit, Qt.Key.Key_Tab)
    assert v.left_edit.toPlainText() == "readonly side"  # 只读侧零改写
    QTest.keyClick(v.right_edit, Qt.Key.Key_Tab)
    assert v.right_edit.toPlainText() == "    "  # 可写侧不受影响


def test_tab_spaces_replayed_on_editor_rebuild(qapp, tmp_path):
    """评审 Important:编辑器视图重建(进出编辑态)重放 _tab_spaces 缓存。"""
    a, b = two_files(tmp_path)
    s = TextCompareSession(view_colors("light"), SideSource.file(a), SideSource.file(b))
    s.set_tab_spaces(True)  # 浏览态广播:仅缓存(编辑器视图不存在)
    assert s.editor_view is None
    s.set_view_mode("editing")  # _build_view 重建 → 必须重放缓存
    assert s.editor_view._tab_spaces is True


def test_tab_spaces_broadcast_to_editor_sessions(qapp):
    w = mw.MainWindow()
    w._create_text_session(SideSource.clipboard("a\n"), SideSource.clipboard("b\n"))
    assert w._sessions[0].editor_view._tab_spaces is False
    opts = dict(mw.OPTION_DEFAULTS)
    opts["text/tab_inserts_spaces"] = True
    w._apply_options(opts)
    assert w._sessions[0].editor_view._tab_spaces is True
    # 新会话创建即按持久化选项套用(即时预览不落盘,持久化走 QSettings)
    mw._settings().setValue("text/tab_inserts_spaces", True)
    w._create_text_session(SideSource.clipboard("x\n"), SideSource.clipboard("y\n"))
    assert w._sessions[1].editor_view._tab_spaces is True


# ---- 4. moved 行背景(左按 moved;右按约束① move_pairs 段对) ----


def test_moved_rows_painted_with_moved_role(qapp):
    left_v = _view("left")
    right_v = _view("right")
    from twinscope.core.diff.engine import compare

    # 左 [A x B] vs 右 [x B A]:A 移动;右侧屏行 3(右原文行 2)为配对段,
    # 右原文行 0 与左域 moved 值撞号 —— 不得误染(约束①)
    res = compare("A\nx\nB\n", "x\nB\nA\n", BUILT_IN["default"], None, None, detect_moves=True)
    assert res.moved == frozenset({0})
    left_v.set_result(res)
    right_v.set_result(res)
    lh = left_v.line_height
    rgba = QColor(view_colors("light").moved).rgba()
    # viewport().grab():不含窗口 1px 边框,扫描线 y//lh 与屏行一一对应
    bands_l, hits_l = _color_bands(left_v.viewport().grab().toImage(), rgba, lh)
    assert hits_l > 0 and bands_l == {0}  # 左 0 行(A)= moved 背景
    bands_r, hits_r = _color_bands(right_v.viewport().grab().toImage(), rgba, lh)
    assert hits_r > 0 and bands_r == {3}  # 右仅屏行 3(A)蓝;撞号行(屏行 1)不误染


# ---- 5. 相似行强制 inline 路径(pairs 透传至渲染) ----


def test_similar_pair_rows_use_paired_line_for_inline(qapp):
    from twinscope.core.diff.engine import compare

    left = "foo one\nbar two\n"
    right = "bar two!\nfoo one!\n"
    res = compare(left, right, BUILT_IN["default"], None, None, similar_pairs=True)
    assert res.pairs == {0: 1, 1: 0}  # 配对与位置对齐交叉(单替换块)
    v = _view("left")
    v.set_result(res)
    seen: dict[int, str] = {}
    orig = v._inline.spans_for

    def spy(row, ml, mr):
        seen[row] = mr
        return orig(row, ml, mr)

    v._inline.spans_for = spy
    v.viewport().grab()
    assert seen, "绘制期应取行内 span"
    assert seen[0] == res.right_lines[1]  # 配对右行 "foo one!\n" 而非位置行 "bar two!\n"
    v2 = _view("right")
    v2.set_result(res)
    seen_r: dict[int, str] = {}
    orig_r = v2._inline.spans_for

    def spy_r(row, ml, mr):
        seen_r[row] = ml
        return orig_r(row, ml, mr)

    v2._inline.spans_for = spy_r
    v2.viewport().grab()
    assert seen_r[1] == res.left_lines[0]  # 右侧行 1(右原文行 1)配对左行 0(逆向 pairs)


# ---- 6. 下钻三分支 ----


def _folder_view(tmp_path) -> tuple[FolderView, object]:
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"a.png": "x", "f.bin": "y", "d.txt": "1", "w.weird": "2"})
    write_tree(rp, {"a.png": "y", "f.bin": "z", "d.txt": "9", "w.weird": "3"})
    from twinscope.core.types import CompareMode, CompareOptions

    res = FolderScanner().compare(
        str(lp), str(rp), CompareOptions(mode=CompareMode.CONTENT), BUILT_IN["default"]
    )
    view = FolderView()
    view.set_result(res)
    return view, res


def test_drilldown_routes_image_binary_text(qapp, tmp_path):
    view, _res = _folder_view(tmp_path)
    opened_text: list = []
    opened_img: list = []
    hints: list = []
    view.open_text_compare.connect(lambda a, b: opened_text.append((a, b)))
    view.open_image_compare.connect(lambda a, b: opened_img.append((a, b)))
    view.status_hint.connect(hints.append)
    view._on_double(view.model().index_of_relpath("a.png"))
    assert len(opened_img) == 1 and not opened_text and not hints  # 图片分支
    view._on_double(view.model().index_of_relpath("f.bin"))
    assert hints == [MOVED_HINT]  # 二进制分支:提示、不建会话
    assert len(opened_img) == 1 and not opened_text
    view._on_double(view.model().index_of_relpath("d.txt"))
    assert len(opened_text) == 1  # 其余:现状文本下钻
    assert len(opened_img) == 1 and len(hints) == 1


def test_drilldown_image_globs_read_from_options(qapp, tmp_path, monkeypatch):
    mw._settings().setValue("filetypes/image_exts", "*.weird")
    view, _res = _folder_view(tmp_path)
    opened_text: list = []
    opened_img: list = []
    view.open_text_compare.connect(lambda a, b: opened_text.append((a, b)))
    view.open_image_compare.connect(lambda a, b: opened_img.append((a, b)))
    view._on_double(view.model().index_of_relpath("w.weird"))
    assert len(opened_img) == 1 and not opened_text  # 自定义 glob 命中 → 图片分支
    view._on_double(view.model().index_of_relpath("a.png"))
    assert len(opened_text) == 1 and len(opened_img) == 1  # 默认 png glob 已被覆盖 → 文本分支


def test_folder_session_wires_drilldown_branches(qapp, tmp_path):
    """会话/主窗接线:图片信号直建 IMAGE 会话;二进制提示走状态栏;其余建文本会话。"""
    view, res = _folder_view(tmp_path)
    w = mw.MainWindow()
    session = FolderSession(w._colors)
    session.left_root, session.right_root = res.left_root, res.right_root
    w._add_session(session)
    session.folder_view.set_result(res)
    n0 = len(w._sessions)
    view2 = session.folder_view
    view2._on_double(view2.model().index_of_relpath("a.png"))
    assert len(w._sessions) == n0 + 1
    assert w._sessions[-1].kind is SessionKind.IMAGE  # 图片 → IMAGE 会话直建
    view2._on_double(view2.model().index_of_relpath("f.bin"))
    assert len(w._sessions) == n0 + 1  # 二进制:不建会话
    assert w.statusBar().currentMessage() == MOVED_HINT
    view2._on_double(view2.model().index_of_relpath("d.txt"))
    assert len(w._sessions) == n0 + 2
    assert w._sessions[-1].kind is SessionKind.TEXT  # 其余:文本会话现状


# ---- 7. 快照四键透传 ----


def test_text_session_snapshot_moves_similar_reach_engine(qapp, tmp_path, monkeypatch):
    mw._settings().setValue("text/detect_moves", False)
    mw._settings().setValue("text/similar_lines", True)
    captured: list[dict] = []
    real_compare = mw.compare

    def spy(lt, rt, rules_, opt_, token=None, **kw):
        captured.append(kw)
        return real_compare(lt, rt, rules_, opt_, token, **kw)

    monkeypatch.setattr(mw, "compare", spy)
    w = mw.MainWindow()
    a = tmp_path / "a.txt"
    a.write_text("A\nx\nB\n", encoding="utf-8")
    b = tmp_path / "b.txt"
    b.write_text("x\nB\nA\n", encoding="utf-8")
    w._create_text_session(SideSource.file(str(a)), SideSource.file(str(b)), kind=SessionKind.TEXT)
    s = w._sessions[0]
    assert s.detect_moves is False and s.similar_lines is True  # 会话 params 快照
    wait_until(lambda: s.text_view.left.result is not None, qapp)
    assert captured and captured[0].get("detect_moves") is False
    assert captured[0].get("similar_pairs") is True
    # 快照语义:改默认值 → F5 重比沿用创建时值
    mw._settings().setValue("text/detect_moves", True)
    s.reload("both")
    wait_until(lambda: len(captured) >= 2, qapp)
    assert captured[1].get("detect_moves") is False


def test_text_session_moves_default_on_renders_moved(qapp, tmp_path):
    """默认 detect_moves=True:引擎结果带 moved 标记(染色面数据可达)。"""
    w = mw.MainWindow()
    a = tmp_path / "a.txt"
    a.write_text("A\nx\nB\n", encoding="utf-8")
    b = tmp_path / "b.txt"
    b.write_text("x\nB\nA\n", encoding="utf-8")
    w._create_text_session(SideSource.file(str(a)), SideSource.file(str(b)), kind=SessionKind.TEXT)
    s = w._sessions[0]
    assert s.detect_moves is True  # 选项默认开
    wait_until(lambda: s.text_view.left.result is not None, qapp)
    assert s.text_view.left.result.moved == frozenset({0})
    assert s.text_view.left._moved_rows == {0}
    assert s.text_view.right._moved_rows == {3}  # 约束①:右侧由 move_pairs 段对


def test_folder_session_snapshot_scan_kwargs(qapp, tmp_path, monkeypatch):
    mw._settings().setValue("folder/include_subdirs", False)
    mw._settings().setValue("folder/ignore_codepage", True)
    captured: list[dict] = []
    real_compare = mw.FolderScanner.compare

    def spy(self, lp, rp, opt, rules, token, progress, **kw):
        captured.append(kw)
        return real_compare(self, lp, rp, opt, rules, token, progress, **kw)

    monkeypatch.setattr(mw.FolderScanner, "compare", spy)
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    lp.mkdir()
    rp.mkdir()
    w = mw.MainWindow()
    w._create_folder_session(str(lp), str(rp))
    s = w._sessions[0]
    assert s.recursive is False and s.ignore_codepage is True  # 会话 params 快照
    wait_until(lambda: len(captured) >= 1, qapp)
    assert captured[0] == {"recursive": False, "ignore_codepage": True}
    # 快照语义:改默认值 → F5 重扫沿用创建时值;新会话取新默认
    mw._settings().setValue("folder/include_subdirs", True)
    s.reload("both")
    wait_until(lambda: len(captured) >= 2, qapp)
    assert captured[1]["recursive"] is False
    w._create_folder_session(str(lp), str(rp))
    wait_until(lambda: len(captured) >= 3, qapp)
    assert captured[2]["recursive"] is True
    assert captured[2]["ignore_codepage"] is True


def test_drilldown_fnmatch_semantics_match_options_globs():
    """glob 语义自检:fnmatch 对选项键的空格分隔 glob 直接可用(与实现同源);
    Windows normcase 大小写不敏感是下钻路由的真实依赖(评审 M3 改强)。"""
    assert fnmatch.fnmatch("a.png", "*.png")
    assert fnmatch.fnmatch("x.frx", "*.frx")
    if sys.platform == "win32":
        assert fnmatch.fnmatch("A.PNG", "*.png")
