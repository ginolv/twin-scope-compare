"""Task 10C 三方 diff 引擎:base 行锚定对齐、单侧插入只扩本栏、hunk/导航映射、熔断。"""
from twinscope.core import types as T
from twinscope.core.diff.triple import TripleNav, TripleRow, diff_triple
from twinscope.core.rules.ruleset import BUILT_IN, RuleSet


def test_base_rows_align_b_insert_expands_only_b():
    r = diff_triple("a\nb\nc\n", "a\nb\nX\nc\n", "a\nb\nc\n")
    assert not r.identical
    assert r.rows == [
        TripleRow(0, 0, 0),
        TripleRow(1, 1, 1),
        TripleRow(None, 2, None, 0, -1),  # b 独有插入 → 仅中栏展开,其余栏填充
        TripleRow(2, 3, 2),
    ]
    assert r.hunks_b == [T.Hunk(2, 2, 2, 3)]
    assert r.hunks_c == []
    assert r.c_diff_lines == 0 and r.b_diff_lines == 1


def test_c_insert_expands_only_c():
    r = diff_triple("a\nb\n", "a\nb\n", "a\nY\nb\n")
    assert r.rows == [
        TripleRow(0, 0, 0),
        TripleRow(None, None, 1, -1, 0),  # c 独有插入 → 仅右栏展开
        TripleRow(1, 1, 2),
    ]
    assert r.hunks_b == []
    assert r.b_diff_lines == 0 and r.c_diff_lines == 1


def test_both_side_insert_same_anchor_pairs_rowwise_b_first():
    """双栏同锚插入:逐行配对(缺侧填充),b 先占行——顺序确定。"""
    r = diff_triple("a\nd\n", "a\nb1\nb2\nd\n", "a\nc1\nd\n")
    assert r.rows == [
        TripleRow(0, 0, 0),
        TripleRow(None, 1, 1, 0, 0),   # b1 ↔ c1 同行
        TripleRow(None, 2, None, 0, -1),  # c 已尽 → 填充
        TripleRow(1, 3, 2),  # base 行 d ↔ b[3] / c[2]
    ]
    assert [(t.row, t.pane, t.hunk) for t in r.nav] == [(1, "b", 0), (1, "c", 0)]


def test_identical_triple_fast_path():
    r = diff_triple("a\nb\n", "a\nb\n", "a\nb\n")
    assert r.identical
    assert r.hunks_b == [] and r.hunks_c == []
    assert r.nav == []
    assert r.rows == [TripleRow(0, 0, 0), TripleRow(1, 1, 1)]
    assert r.total_rows == 2 and r.b_diff_lines == 0 and r.c_diff_lines == 0


def test_deletion_in_b_fill_row_keeps_hunk():
    """base 行在 b 中被删 → b 栏填充行仍带 hunk 号(该栏染色依据)。"""
    r = diff_triple("a\nb\nc\n", "a\nc\n", "a\nb\nc\n")
    assert r.rows == [
        TripleRow(0, 0, 0),
        TripleRow(1, None, 1, 0, -1),
        TripleRow(2, 1, 2),
    ]
    assert r.hunks_b == [T.Hunk(1, 2, 1, 1)]


def test_hunk_indexes_original_line_space():
    """hunks_b/hunks_c 沿用 Hunk(a0,a1,b0,b1) 半开区间,下标为原文行号。"""
    r = diff_triple("a\nb\nc\nd\ne\n", "a\nB\nc\nd\ne\n", "a\nb\nc\nD\ne\n")
    assert r.hunks_b == [T.Hunk(1, 2, 1, 2)]
    assert r.hunks_c == [T.Hunk(3, 4, 3, 4)]
    assert [(t.row, t.pane) for t in r.nav] == [(1, "b"), (3, "c")]  # 按行交错
    assert r.rows[1] == TripleRow(1, 1, 1, 0, -1)
    assert r.rows[3] == TripleRow(3, 3, 3, -1, 0)


def test_nav_same_row_b_before_c():
    r = diff_triple("a\n", "A\n", "C\n")
    assert [(t.row, t.pane, t.hunk) for t in r.nav] == [(0, "b", 0), (0, "c", 0)]
    assert r.nav[0] == TripleNav(0, "b", 0)


def test_replace_row_pairs_get_hunk_and_counts():
    r = diff_triple("a\nb\n", "a\nX\n", "a\nY\n")
    assert r.rows == [TripleRow(0, 0, 0), TripleRow(1, 1, 1, 0, 0)]
    assert r.hunks_b == [T.Hunk(1, 2, 1, 2)]
    assert r.hunks_c == [T.Hunk(1, 2, 1, 2)]
    assert r.b_diff_lines == 1 and r.c_diff_lines == 1


def test_empty_base_inserts_all_in_panels():
    r = diff_triple("", "x\n", "y\nz\n")
    assert r.rows == [TripleRow(None, 0, 0, 0, 0), TripleRow(None, None, 1, -1, 0)]
    assert r.total_rows == 2


def test_cutoff_fallback_whole_replace_per_side():
    """D 熔断只回退触发侧为整块替换,另一侧不受影响(与单方引擎行为一致)。"""
    opt = T.DiffOptions(max_edit_distance=1)
    r = diff_triple("a\nb\n", "x\ny\n", "a\nb\n", opt=opt)
    assert r.hunks_b == [T.Hunk(0, 2, 0, 2)]
    assert r.hunks_c == []
    # 整块替换为等长替换 hunk → 逐行配对(kind=changed),与单方引擎映射一致
    assert r.rows == [TripleRow(0, 0, 0, 0, -1), TripleRow(1, 1, 1, 0, -1)]
    assert r.b_diff_lines == 2


def test_large_input_default_cutoff_falls_back():
    """默认 3000 熔断:超限大输入整块替换而非冻结(2000+2000 行全不同,D=4000)。"""
    base = "".join(f"a{i}\n" for i in range(2000))
    other = "".join(f"b{i}\n" for i in range(2000))
    r = diff_triple(base, other, base)
    assert r.hunks_b == [T.Hunk(0, 2000, 0, 2000)]
    assert r.identical is False
    assert r.b_diff_lines == 2000  # 等长整块替换 → 2000 行逐行配对计差异


def test_rules_normalize_affects_identity_not_display():
    rules = RuleSet(rule_id="x", ignore_whitespace=True)
    r = diff_triple("a  b\n", "a b\n", "a  b\n", rules=rules)
    assert r.identical
    assert r.b_lines == ["a b\n"]  # 展示仍用原文
    r2 = diff_triple("a  b\n", "a b\n", "a  b\n")
    assert not r2.identical  # 不带规则则空白差异成立


def test_cancel_token():
    tk = T.CancellationToken()
    tk.cancel()
    import pytest

    with pytest.raises(T.CancelledError):
        diff_triple("a\n", "b\n", "c\n", token=tk)


def test_mapping_invariant_all_lines_present_in_order():
    """对齐不变量:每栏原文行各出现且仅出现一次,且保持原顺序(混合增删改)。"""
    base = "".join(f"a{i}\n" for i in range(12))
    b = "".join(
        x for i, x in enumerate(f"a{i}\n" for i in range(12))
        if i not in (3, 7)
    ).replace("a5\n", "B5\n", 1) + "b-ins\nb-ins2\n"
    c = "c-head\n" + base.replace("a9\n", "C9\n", 1)
    r = diff_triple(base, b, c)
    bases = [row.base for row in r.rows if row.base is not None]
    bs = [row.b for row in r.rows if row.b is not None]
    cs = [row.c for row in r.rows if row.c is not None]
    assert bases == list(range(12))
    assert bs == list(range(len(r.b_lines)))
    assert cs == list(range(len(r.c_lines)))


def test_default_rules_none_treated_plain():
    r = diff_triple("a\n", "A\n", "a\n", rules=BUILT_IN["default"])
    assert not r.identical  # default 规则不做大小写归一
