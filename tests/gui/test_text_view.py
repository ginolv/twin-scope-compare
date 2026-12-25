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


# ---- EOL 差异可视化(用户报告 BUG 2):纯换行符差异给出原因提示 ----

def test_eol_only_diff_reports_reason(qapp):
    """CRLF vs LF 同文:全部 hunk 均为行尾符差异 → set_result 即提示原因。"""
    v = _view()
    v.show()
    msgs: list[str] = []
    v.status_message.connect(msgs.append)
    v.set_result(compare("a\nb\n", "a\r\nb\r\n", BUILT_IN["default"]))
    assert any("换行符差异" in m for m in msgs), "全文件纯 EOL 差异 → 提示原因"


def test_jump_into_eol_hunk_reports_reason(qapp):
    """F7 导航进入纯 EOL hunk → 状态文案附带换行符差异说明。"""
    v = _view()
    v.show()
    msgs: list[str] = []
    v.status_message.connect(msgs.append)
    # 混合:行 1 为真实内容差异(不提示),行 3 为 EOL 差异(导航到它时提示)
    v.set_result(compare("a\nX\nb\nc\r\n", "a\n1\nb\nc\n", BUILT_IN["default"]))
    assert v._eol_hunks == {1}, "hunk 0=内容差异,hunk 1=纯 EOL"
    v.jump_diff(1)  # → 内容 hunk
    assert "换行符差异" not in msgs[-1]
    v.jump_diff(1)  # → EOL hunk
    assert "换行符差异" in msgs[-1]


def test_content_diff_no_eol_reason(qapp):
    """真实内容差异:不触发 EOL 提示。"""
    v = _view()
    v.show()
    msgs: list[str] = []
    v.status_message.connect(msgs.append)
    v.set_result(_two_hunk_result())
    assert v._eol_hunks == set()
    assert not any("换行符差异" in m for m in msgs)


# ---- 行尾符可视化区分(BUG 2 后续):显示空白字符时 CRLF=↵¶ / LF=¶ ----

def test_show_ws_distinguishes_crlf_and_lf_eol(qapp):
    v = _view()
    v.show()
    res = compare("a\r\nb\n", "x\r\ny\n", BUILT_IN["default"])
    v.set_result(res)
    v.set_display(True, False, 4)
    assert v.left._row_layout(0)[0].endswith("↵¶"), "CRLF 行尾 = ↵¶"
    assert v.left._row_layout(1)[0].endswith("¶") and not v.left._row_layout(1)[0].endswith("↵¶"), \
        "LF 行尾 = ¶(无 ↵)"
    assert v.right._row_layout(0)[0].endswith("↵¶")
    assert v.right._row_layout(1)[0].endswith("¶")


def test_show_ws_off_keeps_plain_eol(qapp):
    """显示空白关:无行尾标记(现状不变)。"""
    v = _view()
    v.show()
    res = compare("a\r\nb\n", "x\r\ny\n", BUILT_IN["default"])
    v.set_result(res)
    v.set_display(False, False, 4)
    assert v.left._row_layout(0)[0] == "a"
    assert v.left._row_layout(1)[0] == "b"
