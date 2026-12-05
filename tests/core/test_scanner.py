import os
import time

import pytest

from twinscope.core import types as T
from twinscope.core.rules.ruleset import BUILT_IN, RuleSet
from twinscope.core.scan.scanner import FolderScanner, classify_entry


def _entry(rel, is_dir=False, size=10, mtime_ns=0, side="l"):
    return T.VfsEntry(rel, rel.rsplit("/", 1)[-1], is_dir, size, mtime_ns)


class TestClassify:
    def test_missing_side(self):
        e = _entry("a.txt")
        assert classify_entry(e, None, T.CompareOptions()) is T.EntryStatus.LEFT_ONLY
        assert classify_entry(None, e, T.CompareOptions()) is T.EntryStatus.RIGHT_ONLY

    def test_type_mismatch(self):
        assert classify_entry(_entry("a", True), _entry("a", False), T.CompareOptions()) is T.EntryStatus.DIFFERENT

    def test_dirs_same(self):
        assert classify_entry(_entry("a", True), _entry("a", True), T.CompareOptions()) is T.EntryStatus.SAME

    def test_size_mode(self):
        co = T.CompareOptions(mode=T.CompareMode.SIZE)
        assert classify_entry(_entry("a", size=1), _entry("a", size=1), co) is T.EntryStatus.SAME
        assert classify_entry(_entry("a", size=1), _entry("a", size=2), co) is T.EntryStatus.DIFFERENT

    def test_timestamp_mode(self):
        co = T.CompareOptions(mode=T.CompareMode.TIMESTAMP, tolerance_sec=2.0)
        now = time.time_ns()
        assert classify_entry(_entry("a", mtime_ns=now), _entry("a", mtime_ns=now - 10**9), co) is T.EntryStatus.SAME
        assert classify_entry(_entry("a", mtime_ns=now), _entry("a", mtime_ns=now - 10**10), co) is T.EntryStatus.DIFFERENT
        co20 = T.CompareOptions(mode=T.CompareMode.TIMESTAMP, tolerance_sec=20.0)
        assert classify_entry(_entry("a", mtime_ns=now), _entry("a", mtime_ns=now - 10**10), co20) is T.EntryStatus.SAME

    def test_error_status(self):
        assert classify_entry(_entry("a", size=-1), _entry("a"), T.CompareOptions()) is T.EntryStatus.ERROR


def _mk(root, files: dict[str, str]):
    for rel, content in files.items():
        p = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)


class TestScanner:
    def test_missing_root_raises(self, tmp_path):
        with pytest.raises(T.ScanError):
            FolderScanner().scan_side(str(tmp_path / "nope"), BUILT_IN["default"])

    def test_compare_basic(self, tmp_path):
        lp = tmp_path / "l"
        rp = tmp_path / "r"
        _mk(str(lp), {"same.txt": "x", "diff.txt": "one", "onlyleft.txt": "o",
                      "sub/inner.txt": "i"})
        _mk(str(rp), {"same.txt": "x", "diff.txt": "two", "onlyright.txt": "o",
                      "sub/inner.txt": "j"})
        res = FolderScanner().compare(
            str(lp), str(rp), T.CompareOptions(mode=T.CompareMode.CONTENT),
            BUILT_IN["default"],
        )
        by = {row.relpath: row for row in res.rows}
        assert by["same.txt"].status is T.EntryStatus.SAME
        assert by["diff.txt"].status is T.EntryStatus.DIFFERENT
        assert by["onlyleft.txt"].status is T.EntryStatus.LEFT_ONLY
        assert by["onlyright.txt"].status is T.EntryStatus.RIGHT_ONLY
        assert by["sub"].is_dir and by["sub"].status is T.EntryStatus.SAME
        assert by["sub"].has_diff_below  # 目录聚合染色
        assert not by["same.txt"].has_diff_below
        assert res.stats.different == 2  # diff.txt + sub/inner.txt
        assert res.stats.left_only == 1 and res.stats.right_only == 1
        assert res.stats.same == 2  # same.txt + sub 目录本身

    def test_exclude_dir_and_globs(self, tmp_path):
        lp = tmp_path / "l"
        rp = tmp_path / "r"
        _mk(str(lp), {"a.txt": "1", "build/x.txt": "2", "b.log": "3"})
        _mk(str(rp), {"a.txt": "1", "build/y.txt": "2", "b.log": "3"})
        rules = RuleSet(rule_id="t", exclude_globs=("*.log",), exclude_dir_globs=("build",))
        res = FolderScanner().compare(
            str(lp), str(rp), T.CompareOptions(mode=T.CompareMode.SIZE), rules
        )
        rels = set(res.index_by_relpath())
        assert rels == {"a.txt"}

    def test_cancel(self, tmp_path):
        lp = tmp_path / "l"
        _mk(str(lp), {"a.txt": "1"})
        tk = T.CancellationToken()
        tk.cancel()
        with pytest.raises(T.CancelledError):
            FolderScanner().scan_side(str(lp), BUILT_IN["default"], token=tk)

    def test_unreadable_subdir_degrades(self, tmp_path, monkeypatch):
        import os as _os
        lp = tmp_path / "l"
        rp = tmp_path / "r"
        _mk(str(lp), {"a.txt": "1", "locked/x.txt": "2"})
        _mk(str(rp), {"a.txt": "1", "locked/x.txt": "2"})
        real = _os.scandir

        def fake_scandir(path):
            if "locked" in str(path):
                raise PermissionError(13, "模拟不可读")
            return real(path)

        monkeypatch.setattr("twinscope.core.scan.scanner.os.scandir", fake_scandir)
        res = FolderScanner().compare(
            str(lp), str(rp), T.CompareOptions(mode=T.CompareMode.SIZE), BUILT_IN["default"]
        )
        by = {row.relpath: row for row in res.rows}
        assert by["locked"].status is T.EntryStatus.ERROR
        assert by["a.txt"].status is T.EntryStatus.SAME
        assert res.stats.errors == 1
