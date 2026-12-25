from twinscope.core.diff.myers import LineIds, diff_ids


_POOL = LineIds()  # 共享池:跨 _ids 调用保持同一文本 → 同一 id(diff 才有意义)


def _ids(seq: list[str], pool: LineIds | None = None) -> list[int]:
    pool = pool or _POOL
    return [pool.add(s) for s in seq]


def test_line_ids_dedup():
    p = LineIds()
    assert p.add("a\n") == p.add("a\n")
    assert p.add("b\n") != p.add("a\n")


def test_equal_sequences():
    a = _ids(["a", "b", "c"])
    runs = diff_ids(a, a)
    assert runs == [("=", 3)]


def test_insert_middle():
    a = _ids(["a", "c"])
    b = _ids(["a", "X", "c"])
    assert diff_ids(a, b) == [("=", 1), ("+", 1), ("=", 1)]


def test_delete_middle():
    a = _ids(["a", "X", "c"])
    b = _ids(["a", "c"])
    assert diff_ids(a, b) == [("=", 1), ("-", 1), ("=", 1)]


def test_replace():
    a = _ids(["a", "b"])
    b = _ids(["a", "X", "Y"])
    runs = diff_ids(a, b)
    assert runs == [("=", 1), ("-", 1), ("+", 2)]


def test_empty_vs_content():
    a = _ids(["a"])
    b: list[int] = []
    assert diff_ids(a, b) == [("-", 1)]
    assert diff_ids(b, a) == [("+", 1)]
    assert diff_ids([], []) == []


def test_runs_merged():
    a = _ids(["a", "p", "q", "d"])
    b = _ids(["a", "x", "y", "d"])
    runs = diff_ids(a, b)
    assert runs == [("=", 1), ("-", 2), ("+", 2), ("=", 1)]


def test_cutoff_returns_none():
    a = _ids(["a", "b", "c", "d"])
    b = _ids(["w", "x", "y", "z"])
    assert diff_ids(a, b, max_d=2) is None
    assert diff_ids(a, b) is not None  # 不熔断时正常出脚本


def test_diff_ids_cancelled_token():
    import pytest

    from twinscope.core.types import CancellationToken, CancelledError

    tk = CancellationToken()
    tk.cancel()
    a = _ids(["a", "b"])
    b = _ids(["x", "y"])
    with pytest.raises(CancelledError):
        diff_ids(a, b, token=tk)
