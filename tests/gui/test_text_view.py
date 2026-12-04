from twinscope.core import types as T
from twinscope.core.diff.engine import compare
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.gui.gutter import CenterGutter
from twinscope.gui.theme import view_colors
from twinscope.gui.text_view import DiffTextView, TextCompareView


def _two_hunk_result():
    return compare("a\nX\nb\nY\nc\n", "a\n1\nb\n2\nc\n", BUILT_IN["default"])


def _view():
    v = TextCompareView(view_colors("light"))
    v.resize(800, 400)
    return v


def test_basic_render(qapp):
    v = _view()
    v.show()
    res = _two_hunk_result()
    v.set_result(res)
    assert v.left.result is res
    assert v.left.result.total_rows == 5
    pix = v.grab()
    assert not pix.isNull()


def test_scroll_sync(qapp):
    v = _view()
    v.show()
    v.set_result(_two_hunk_result())
    v.left.scroll_to_row(2)
    qapp.processEvents()
    assert v.right.verticalScrollBar().value() == 2


def test_jump_navigation(qapp):
    v = _view()
    v.show()
    res = _two_hunk_result()
    v.set_result(res)
    assert res.row_for_hunk(0) == 1 and res.row_for_hunk(1) == 3
    assert v.jump_diff(1) == 1
    assert v.left.first_row == 1
    assert v.jump_diff(1) == 3
    assert v.jump_diff(1) is None  # 到底
    assert v.jump_diff(-1) == 1
    assert v.jump_diff(-1) is None  # 到顶


def test_selection_copy(qapp):
    v = _view()
    v.show()
    v.set_result(_two_hunk_result())
    v.left.select_rows(0, 1)
    assert v.left.selection() == (0, 1)
    text = v.copy_selection()
    assert "a" in text  # 第 0 行原文


def test_diff_view_single_side(qapp):
    tv = DiffTextView("left", view_colors("light"))
    tv.resize(400, 300)
    tv.show()
    res = _two_hunk_result()
    tv.set_result(res)
    assert tv.next_diff_row(0) == 1
    assert tv.next_diff_row(1) == 3
    assert tv.prev_diff_row(3) == 1
    assert tv.prev_diff_row(0) is None
    assert tv.next_diff_row(3) is None


def test_gutter_hit_band(qapp):
    g = CenterGutter(view_colors("light"))
    res = _two_hunk_result()
    g.set_result(res)
    g.set_viewport(0, 40)
    g.set_line_height(14)
    row0 = res.row_for_hunk(0)
    assert g._hit_band(row0 * 14 + 2) == row0
    assert g._hit_band((res.total_rows - 1) * 14 + 2) is None


def test_copy_prefers_active_side(qapp):
    v = _view()
    v.show()
    v.set_result(_two_hunk_result())
    v.left.select_rows(0, 0)
    v.right.select_rows(1, 1)
    assert v.copy_selection() == "1"


def test_jump_top_hunk_reachable(qapp):
    v = _view()
    v.show()
    res = compare("a\n", "b\na\n", BUILT_IN["default"])
    v.set_result(res)
    assert res.row_for_hunk(0) == 0
    assert v.jump_diff(1) == 0          # 顶部 hunk 可达(旧实现返回 None)
    assert v.jump_diff(1) is None


def test_set_result_resets_scroll(qapp):
    v = _view()
    v.show()
    res = _two_hunk_result()
    v.set_result(res)
    v.left.scroll_to_row(2)
    v.set_result(res)
    assert v.left.first_row == 0


def _wide_result():
    left = "\n".join(f"a{i}" for i in range(100)) + "\n"
    right = left.replace("a30", "b30").replace("a70", "b70")
    return compare(left, right, BUILT_IN["default"])


def test_first_jump_goes_to_first_diff(qapp):
    v = _view()
    v.show()
    res = _wide_result()
    v.set_result(res)
    assert v.left._hunk_rows == [30, 70]
    assert v.jump_diff(1) == 30          # 首次 F7:第一个差异


def test_jump_resyncs_on_manual_scroll(qapp):
    v = _view()
    v.show()
    v.set_result(_wide_result())
    assert v.jump_diff(1) == 30          # 建立游标
    v.left.scroll_to_row(50)
    qapp.processEvents()
    assert v.jump_diff(1) == 70          # 滚动后从 50 向后 → 70(旧缺陷:返回 30)


def test_no_false_exhaust_after_manual_scroll(qapp):
    v = _view()
    v.show()
    v.set_result(_wide_result())
    assert v.jump_diff(1) == 30
    assert v.jump_diff(1) == 70
    v.left.scroll_to_row(40)
    qapp.processEvents()
    assert v.jump_diff(1) == 70          # 旧缺陷:None(假耗尽)
    assert v.jump_diff(1) is None        # 真耗尽
