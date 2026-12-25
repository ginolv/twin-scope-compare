import pytest

from twinscope.core import types as T


def test_token_cancel_and_check():
    tk = T.CancellationToken()
    tk.check()  # 不抛
    tk.cancel()
    assert tk.cancelled
    with pytest.raises(T.CancelledError):
        tk.check()


def test_text_diff_result_locators():
    hunks = [T.Hunk(0, 1, 0, 2)]  # 左第0行 ↔ 右第0、1行
    mapping = [
        T.RowMapping(0, 0, 0),
        T.RowMapping(None, 1, 0),
        T.RowMapping(1, 2, -1),
    ]
    r = T.TextDiffResult(
        left_lines=["a\n", "c\n"], right_lines=["a\n", "b\n", "c\n"],
        hunks=hunks, mapping=mapping, identical=False,
        same_lines=1, diff_lines=3,
    )
    assert r.total_rows == 3
    assert r.hunk_index_at_row(0) == 0
    assert r.hunk_index_at_row(1) == 0
    assert r.hunk_index_at_row(2) == -1
    assert r.hunk_index_at_row(99) == -1
    assert r.row_for_hunk(0) == 0
    assert r.row_for_hunk(7) == -1


def test_folder_diff_result_index():
    rows = [
        T.AlignedRow("sub", "sub", True, T.EntryStatus.SAME, None, None),
        T.AlignedRow("sub/a.txt", "a.txt", False, T.EntryStatus.DIFFERENT, None, None),
    ]
    fr = T.AlignedRow("b.txt", "b.txt", False, T.EntryStatus.LEFT_ONLY, None, None)
    rows.append(fr)
    res = T.FolderDiffResult(rows=rows, stats=T.FolderStats(), left_root="L", right_root="R")
    assert res.index_by_relpath()["sub/a.txt"] == 1


def test_defaults():
    do = T.DiffOptions()
    assert do.max_edit_distance == -1
    assert do.max_file_bytes == 200 * 1024 * 1024
    co = T.CompareOptions()
    assert co.mode is T.CompareMode.BINARY
    assert co.tolerance_sec == 2.0
    assert co.quick_hash_bytes == 65536
