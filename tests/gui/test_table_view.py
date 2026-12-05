"""表格比较视图:模型计数/染色/统计栏/双表同步滚动(spec phase2 §5.2)。"""
from PySide6.QtCore import Qt

from twinscope.core.table import (
    AlignedTableRow,
    TableData,
    TableDiffResult,
    align_tables,
)
from twinscope.gui.table_view import TableCompareView, TableModel
from twinscope.gui.theme import ViewColors, view_colors

C = view_colors("light")


def _fixture_result() -> TableDiffResult:
    """确定性混合结果:1 同 / 1 变更(第 1 列)/ 1 删(短行)/ 1 增,2 列宽。"""
    return TableDiffResult(
        rows=[
            AlignedTableRow("same", ["h", "v"], ["h", "v"]),
            AlignedTableRow("changed", ["1", "x"], ["1", "X"], frozenset({1})),
            AlignedTableRow("left_only", ["2"], None),
            AlignedTableRow("right_only", None, ["3", "z"]),
        ],
        same=1, added=1, removed=1, changed=1, cells=1,
    )


def _changed_pair_result() -> TableDiffResult:
    a = TableData([["h"], ["1", "x"], ["2", "y"]], "utf-8")
    b = TableData([["h"], ["1", "X"], ["2", "Y"]], "utf-8")
    return align_tables(a, b, "row")


def _view() -> TableCompareView:
    v = TableCompareView(C)
    v.resize(420, 220)
    return v


# ---- 模型计数与取值 ----

def test_model_counts_and_display(qapp):
    v = _view()
    res = _fixture_result()
    v.set_result(res)
    m = v.model
    assert m.rowCount() == res.total_rows == 4
    assert m.columnCount() == 2
    assert m.data(m.index(1, 0), Qt.ItemDataRole.DisplayRole) == "1"
    assert m.data(m.index(2, 0), Qt.ItemDataRole.DisplayRole) == "2"  # left_only 取 a 侧
    assert m.data(m.index(3, 0), Qt.ItemDataRole.DisplayRole) == "3"  # right_only 取 b 侧
    assert m.data(m.index(2, 1), Qt.ItemDataRole.DisplayRole) == ""  # 短行越界列空串兜底


def test_model_empty_without_result(qapp):
    m = TableModel()
    assert m.rowCount() == 0
    assert m.columnCount() == 0


# ---- 染色 ----

def test_background_colors_by_kind(qapp):
    v = _view()
    v.set_result(_fixture_result())
    m = v.model
    bg = Qt.ItemDataRole.BackgroundRole
    assert m.data(m.index(0, 0), bg) is None  # 相同行不染色
    assert m.data(m.index(1, 1), bg) == C.hunk_both  # 变更单元格
    assert m.data(m.index(1, 0), bg) == C.hunk_both  # 变更行其余列同色
    assert m.data(m.index(2, 0), bg) == C.hunk_left  # 仅左侧
    assert m.data(m.index(3, 0), bg) == C.hunk_right  # 仅右侧


def test_set_colors_recolors_existing_result(qapp):
    v = _view()
    v.set_result(_fixture_result())
    c2 = ViewColors(
        bg="#000000", fg="#ffffff", lineno="#888888", sel="#123456",
        hunk_left="#111111", hunk_right="#222222", hunk_both="#333333",
        inline_left="#444444", inline_right="#555555", gutter_bg="#666666",
    )
    v.set_colors(c2)
    assert v.model.data(v.model.index(1, 1), Qt.ItemDataRole.BackgroundRole) == "#333333"


# ---- 统计栏 ----

def test_stats_text_format(qapp):
    v = _view()
    v.set_result(_fixture_result())
    assert v.stats_text == "相同 1 · 新增 1 · 删除 1 · 变更 1 行 / 1 单元格"


def test_stats_and_rows_from_real_align(qapp):
    v = _view()
    res = _changed_pair_result()
    v.set_result(res)
    assert v.model.rowCount() == res.total_rows
    assert v.stats_text == "相同 1 · 新增 0 · 删除 0 · 变更 2 行 / 2 单元格"


def test_set_result_emits_status_message(qapp):
    v = _view()
    got = []
    v.status_message.connect(got.append)
    v.set_result(_fixture_result())
    assert got and "相同 1" in got[0]


# ---- 同步滚动 ----

def _big_tables() -> TableDiffResult:
    a = TableData([["r", str(i)] for i in range(80)], "utf-8")
    b = TableData([["r", str(i)] for i in range(80)], "utf-8")
    return align_tables(a, b, "row")


def test_vertical_scroll_sync(qapp):
    v = _view()
    v.set_result(_big_tables())
    v.show()
    qapp.processEvents()
    sb_r = v.right.verticalScrollBar()
    sb_l = v.left.verticalScrollBar()
    assert sb_r.maximum() > 0  # 前提:确有可滚动余量
    sb_r.setValue(sb_r.maximum() // 2)
    qapp.processEvents()
    assert sb_l.value() == sb_r.value()


# ---- 外观 ----

def test_set_font_applies_to_both_views(qapp):
    v = _view()
    v.set_font("Courier New", 12)
    assert v.left.font().family() == "Courier New"
    assert v.right.font().family() == "Courier New"
    assert v.right.font().pointSize() >= 9
