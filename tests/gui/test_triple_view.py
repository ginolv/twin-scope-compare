"""Task 10C 三栏对比视图:三 DiffTextView 复用渲染、滚动同步、染色语义与导航顺序。"""
from twinscope.core.diff.triple import diff_triple
from twinscope.gui.session import SessionKind, TripleSession
from twinscope.gui.text_view import DiffTextView
from twinscope.gui.theme import view_colors
from twinscope.gui.triple_view import TripleTextView


def _result():
    # b 改 row1、在 row3 前插一行;c 改 row2 → 导航按行交错:b(1) → c(2) → b(3)
    base = "a\nb\nc\nd\ne\nf\n"
    b = "a\nB\nc\nINS\nd\ne\nf\n"
    c = "a\nb\nC\nd\ne\nf\n"
    return diff_triple(base, b, c)


def _view():
    v = TripleTextView(view_colors("light"))
    v.resize(900, 300)
    return v


# ---- 三栏渲染 ----

def test_three_panes_render(qapp):
    v = _view()
    v.show()
    res = _result()
    v.set_result(res)
    assert all(p.result is not None for p in v.panes)
    assert all(isinstance(p, DiffTextView) for p in v.panes)
    assert v.view_b.result.total_rows == 7  # 6 原行 + 1 行 b 独有插入
    assert not v.grab().isNull()


def test_base_pane_uncolored(qapp):
    v = _view()
    v.show()
    res = _result()
    v.set_result(res)
    assert v.view_a.result.hunks == []
    assert all(m.hunk == -1 for m in v.view_a.result.mapping)  # 左栏基准恒无染色


def test_coloring_flags_only_on_differing_rows(qapp):
    v = _view()
    v.show()
    res = _result()
    v.set_result(res)
    for row, tr in enumerate(res.rows):
        assert v.view_b.result.mapping[row].hunk == tr.hunk_b
        assert v.view_c.result.mapping[row].hunk == tr.hunk_c
    assert res.b_diff_lines > 0 and res.c_diff_lines > 0  # 前提:确有染色行


# ---- 滚动同步 ----

def test_scroll_sync_from_middle_pane(qapp):
    v = _view()
    v.show()
    v.set_result(_result())
    v.view_b.scroll_to_row(3)
    qapp.processEvents()
    assert v.view_a.verticalScrollBar().value() == 3
    assert v.view_c.verticalScrollBar().value() == 3


def test_scroll_sync_from_base_pane(qapp):
    v = _view()
    v.show()
    v.set_result(_result())
    v.view_a.scroll_to_row(2)
    qapp.processEvents()
    assert v.view_b.verticalScrollBar().value() == 2
    assert v.view_c.verticalScrollBar().value() == 2


def test_set_result_resets_scroll(qapp):
    v = _view()
    v.show()
    v.set_result(_result())
    v.view_c.scroll_to_row(4)
    qapp.processEvents()
    v.set_result(_result())
    assert all(p.first_row == 0 for p in v.panes)


# ---- 差异导航(F7/Shift+F7/Alt+↓↑;顺序:按行交错,同 row b 先) ----

def test_navigation_order_interleaved_by_row(qapp):
    v = _view()
    v.show()
    v.set_result(_result())
    rows = []
    while True:
        row = v.jump_diff(1)
        if row is None:
            break
        rows.append(row)
    assert rows == [1, 2, 3]  # 行序单调且 c(2) 夹在两个 b 差异之间
    # 反向从最后一个成功落点回退(与双栏视图 jump_navigation 语义一致)
    assert v.jump_diff(-1) == 2
    assert v.jump_diff(-1) == 1
    assert v.jump_diff(-1) is None  # 到顶


def test_nav_resyncs_on_manual_scroll(qapp):
    v = _view()
    v.show()
    v.set_result(_result())
    assert v.jump_diff(1) == 1
    v.view_a.scroll_to_row(2)
    qapp.processEvents()
    assert v.jump_diff(1) == 3  # 滚动后游标随视口重定位
    assert v.jump_diff(1) is None
    assert v.jump_diff(-1) == 2  # 反向回退自最后成功落点(同双栏语义)


def test_jump_exact_row_all_panes(qapp):
    v = _view()
    v.show()
    v.set_result(_result())
    assert v.jump_diff(1) == 1
    assert all(p.first_row == 1 for p in v.panes)


def test_no_hunks_status(qapp):
    v = _view()
    v.show()
    v.set_result(diff_triple("x\n", "x\n", "x\n"))
    assert v.jump_diff(1) is None


# ---- 会话层 ----

def test_triple_session_kind_and_capabilities(qapp):
    s = TripleSession(view_colors("light"), ("a", "b", "c"), title="三方文件比较 1")
    assert s.kind is SessionKind.TRIPLE
    assert s.can_diff_nav and s.can_reload and not s.can_filter
    assert s.paths == ("a", "b", "c")
    assert s.triple_view is not None
    assert s.jump_diff(1) is None  # 无结果 → 导航 no-op
    assert s.copy_selection() == ""


def test_triple_session_set_result_forwards(qapp):
    s = TripleSession(view_colors("light"), ("a", "b", "c"))
    res = _result()
    s.set_result(res)
    assert s.triple_view.view_b.result.total_rows == res.total_rows
    s.set_font("Courier New", 12)
    assert s.triple_view.view_a._font.family() == "Courier New"
