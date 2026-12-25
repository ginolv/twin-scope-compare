from twinscope.core.diff.engine import build_hunks, build_mapping, compare
from twinscope.core.rules.ruleset import BUILT_IN, RuleSet
from twinscope.core import types as T


def test_build_hunks_basic():
    runs = [("=", 1), ("-", 1), ("+", 2), ("=", 1)]
    assert build_hunks(runs) == [T.Hunk(1, 2, 1, 3)]


def test_build_mapping_replace_fill():
    # 左 1 行 ↔ 右 2 行:1 对 + 右侧 1 填充
    mapping = build_mapping([T.Hunk(0, 1, 0, 2)], 1, 2)
    assert mapping == [
        T.RowMapping(0, 0, 0),
        T.RowMapping(None, 1, 0),
    ]
    assert all(0 <= i < 2 for i in [m.right for m in mapping])


def test_identical():
    r = compare("a\nb\n", "a\nb\n", BUILT_IN["default"])
    assert r.identical and not r.hunks
    assert r.same_lines == 2 and r.diff_lines == 0
    assert r.mapping == [T.RowMapping(0, 0, -1), T.RowMapping(1, 1, -1)]


def test_insert_middle_full_result():
    r = compare("a\nb\nc\n", "a\nX\nY\nc\n", BUILT_IN["default"])
    assert not r.identical
    assert r.hunks == [T.Hunk(1, 2, 1, 3)]
    assert r.total_rows == 4
    assert r.same_lines == 2
    assert r.diff_lines == 3
    # 映射不变量:两侧原文行各出现且仅出现一次
    lefts = [m.left for m in r.mapping if m.left is not None]
    rights = [m.right for m in r.mapping if m.right is not None]
    assert lefts == [0, 1, 2]
    assert rights == [0, 1, 2, 3]
    assert r.hunk_index_at_row(1) == 0
    assert r.hunk_index_at_row(0) == -1
    assert r.row_for_hunk(0) == 1


def test_ignore_whitespace_makes_identical():
    r = compare("a  b\n", "a b\n", BUILT_IN["text"])
    assert r.identical


def test_ignore_case():
    rules = RuleSet(rule_id="x", ignore_case=True)
    r = compare("Hello\n", "hello\n", rules)
    assert r.identical


def test_ignore_blank_lines_filters_hunks():
    rules = RuleSet(rule_id="x", ignore_blank_lines=True)
    r2 = compare("a\n\nb\n", "a\nb\n", rules)
    assert r2.hunks == []
    assert not r2.identical  # 原文确实不同,仅判定层过滤
    # 中性行不破坏对齐:左侧 'b'(索引 2)仍与右侧 'b'(索引 1)配对
    assert r2.mapping == [
        T.RowMapping(0, 0, -1),
        T.RowMapping(1, None, -1),  # 被忽略的空行 → 左侧填充
        T.RowMapping(2, 1, -1),
    ]
    assert r2.diff_lines == 0  # 被忽略的空行差异不计入统计


def test_ignore_eol_crlf_vs_lf_matrix():
    """Task 4 端到端:CRLF 文件 vs LF 文件——ignore_eol 开 → 判等,关 → 逐行有差。"""
    crlf, lf = "abc\r\ndef\r\n", "abc\ndef\n"
    r_on = compare(crlf, lf, RuleSet(rule_id="eol", ignore_eol=True))
    assert r_on.identical
    r_off = compare(crlf, lf, RuleSet(rule_id="eol-off"))
    assert not r_off.identical
    assert r_off.hunks == [T.Hunk(0, 2, 0, 2)]  # 两行均因行尾 EOL 残留判差(相邻合并)


def test_cutoff_fallback_single_hunk():
    opt = T.DiffOptions(max_edit_distance=1)
    r = compare("a\nb\nc\n", "x\ny\nz\n", BUILT_IN["default"], opt)
    assert r.hunks == [T.Hunk(0, 3, 0, 3)]
    assert r.diff_lines == 6


def test_empty_vs_content():
    r = compare("", "a\n", BUILT_IN["default"])
    assert r.hunks == [T.Hunk(0, 0, 0, 1)]
    assert r.total_rows == 1


def test_cancel():
    tk = T.CancellationToken()
    tk.cancel()
    import pytest
    with pytest.raises(T.CancelledError):
        compare("a\n", "b\n", BUILT_IN["default"], token=tk)
