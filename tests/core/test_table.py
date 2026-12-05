"""core/table 解析与对齐矩阵。"""
from twinscope.core.table import TableData, align_tables, parse_table


def _write(tmp_path, name, text, enc="utf-8"):
    p = tmp_path / name
    p.write_text(text, encoding=enc)
    return str(p)


def test_parse_csv_basic(tmp_path):
    p = _write(tmp_path, "a.csv", "id,name\n1,ann\n2,bob\n")
    t = parse_table(p, ",", None, None)
    assert t.rows == [["id", "name"], ["1", "ann"], ["2", "bob"]]


def test_parse_tsv_and_semicolon(tmp_path):
    assert parse_table(_write(tmp_path, "a.tsv", "a\tb\n"), "\t", None, None).rows == [["a", "b"]]
    assert parse_table(_write(tmp_path, "a.csv", "x;y\n"), ";", None, None).rows == [["x", "y"]]


def test_parse_quoted_and_gbk(tmp_path):
    p = _write(tmp_path, "q.csv", 'a,"b,c"\n', "utf-8")
    assert parse_table(p, ",", None, None).rows == [["a", "b,c"]]
    g = _write(tmp_path, "g.csv", "中文\n", "gbk")
    t = parse_table(g, ",", None, None)
    assert t.rows == [["中文"]]


def test_align_row_mode_cell_diff():
    a = TableData([["id", "v"], ["1", "x"], ["2", "y"]], "utf-8")
    b = TableData([["id", "v"], ["1", "X"], ["3", "z"]], "utf-8")
    r = align_tables(a, b, "row")
    assert [row.kind for row in r.rows] == ["same", "changed", "left_only", "right_only"]
    assert r.rows[1].diff_cols == frozenset({1})
    assert (r.added, r.removed, r.changed, r.cells) == (1, 1, 1, 1)


def test_align_key_mode_pairs_by_col0():
    a = TableData([["2", "y"], ["1", "x"]], "utf-8")
    b = TableData([["1", "x2"], ["2", "y"], ["3", "n"]], "utf-8")
    r = align_tables(a, b, "key", 0)
    kinds = {(row.a[0] if row.a else None, row.b[0] if row.b else None): row.kind for row in r.rows}
    assert kinds[("1", "1")] == "changed"
    assert kinds[("2", "2")] == "same"
    assert (None, "3") in kinds and kinds[(None, "3")] == "right_only"


def test_align_ragged_rows_safe():
    a = TableData([["1", "x", "extra"]], "utf-8")
    b = TableData([["1", "x"]], "utf-8")
    r = align_tables(a, b, "row")
    assert r.rows[0].kind == "changed"  # 列数不同即变更


def test_stats_counts():
    a = TableData([["1"], ["2"], ["3"]], "utf-8")
    b = TableData([["1"], ["9"]], "utf-8")
    r = align_tables(a, b, "row")
    assert (r.same, r.removed, r.added, r.changed) == (1, 2, 1, 0)


# ---- 补充边界:key 冲突取先出现 / 显式 encoding / 相同快路径 ----

def test_key_mode_duplicate_keys_take_first_occurrence():
    a = TableData([["k", "v"], ["k", "v2"]], "utf-8")
    b = TableData([["k", "v"], ["k", "other"]], "utf-8")
    r = align_tables(a, b, "key", 0)
    # 两表均只取首个 "k" 行配对,重复行不入结果
    assert r.total_rows == 1
    assert r.rows[0].kind == "same"
    assert (r.same, r.changed, r.added, r.removed) == (1, 0, 0, 0)


def test_parse_explicit_encoding_no_probe(tmp_path):
    p = _write(tmp_path, "e.csv", "中文\n", "gbk")
    t = parse_table(p, ",", "gbk", None)
    assert t.rows == [["中文"]]
    assert t.encoding == "gbk"


def test_align_identical_tables_all_same():
    a = TableData([["h"], ["r1"], ["r2"]], "utf-8")
    r = align_tables(a, TableData([["h"], ["r1"], ["r2"]], "utf-8"), "row")
    assert [row.kind for row in r.rows] == ["same", "same", "same"]
    assert (r.same, r.added, r.removed, r.changed, r.cells) == (3, 0, 0, 0, 0)
