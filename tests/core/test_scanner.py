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
        by = {row.relpath: row for row in res.rows}
        # 忽略项不再丢弃:标 IGNORED 进列表(目录忽略条目不展开子文件)
        assert set(by) == {"a.txt", "b.log", "build"}
        assert by["b.log"].status is T.EntryStatus.IGNORED
        assert by["build"].status is T.EntryStatus.IGNORED and by["build"].is_dir
        assert by["a.txt"].status is T.EntryStatus.SAME
        assert res.stats.ignored == 2
        assert res.stats.same == 1 and res.stats.errors == 0

    def test_exclude_entry_side_consistent(self, tmp_path):
        # 忽略判定由 relpath 决定,两侧一致:同 relpath 一侧正常内容不同也标 IGNORED
        lp = tmp_path / "l"
        rp = tmp_path / "r"
        _mk(str(lp), {"skip.me": "x", "keep.txt": "1"})
        _mk(str(rp), {"skip.me": "y", "keep.txt": "2"})
        rules = RuleSet(rule_id="t", exclude_globs=("skip.me",))
        res = FolderScanner().compare(
            str(lp), str(rp), T.CompareOptions(mode=T.CompareMode.CONTENT), rules
        )
        by = {row.relpath: row for row in res.rows}
        assert by["skip.me"].status is T.EntryStatus.IGNORED
        assert by["keep.txt"].status is T.EntryStatus.DIFFERENT
        assert res.stats.ignored == 1

    def test_ignored_dir_not_recursive_and_no_children(self, tmp_path):
        lp = tmp_path / "l"
        rp = tmp_path / "r"
        _mk(str(lp), {"vendor/a.txt": "1"})
        _mk(str(rp), {"vendor/a.txt": "2", "top.txt": "t"})
        rules = RuleSet(rule_id="t", exclude_dir_globs=("vendor",))
        res = FolderScanner().compare(
            str(lp), str(rp), T.CompareOptions(mode=T.CompareMode.CONTENT), rules
        )
        rels = set(res.index_by_relpath())
        assert rels == {"vendor", "top.txt"}, "忽略目录子条目不入 rows"

    def test_non_recursive_keeps_excluded_dirs_hidden(self, tmp_path):
        # 递归关:排除目录不出现(先于忽略判定的仅顶层语义)
        lp = tmp_path / "l"
        _mk(str(lp), {"top.txt": "t", "build/x.txt": "2"})
        rules = RuleSet(rule_id="t", exclude_dir_globs=("build",))
        entries = FolderScanner().scan_side(str(lp), rules, recursive=False)
        assert [e.relpath for e in entries if e.is_dir] == []
        assert any(e.relpath == "top.txt" for e in entries)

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


def _mk_raw(root, files: dict[str, bytes]):
    for rel, data in files.items():
        p = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)


class TestRecursive:
    """recursive=False:仅顶层,子目录条目(目录行与其内容)不出现,两侧对称。"""

    def _tree(self, lp, rp):
        _mk(str(lp), {"a.txt": "1", "b.txt": "2",
                      "sub/x.txt": "3", "sub/deep/y.txt": "4"})
        _mk(str(rp), {"a.txt": "1", "b.txt": "9",
                      "sub/x.txt": "3", "sub/deep/y.txt": "5"})

    def _cmp(self, lp, rp, **kw):
        return FolderScanner().compare(
            str(lp), str(rp), T.CompareOptions(mode=T.CompareMode.CONTENT),
            BUILT_IN["default"], **kw,
        )

    def test_non_recursive_top_level_only(self, tmp_path):
        lp, rp = tmp_path / "l", tmp_path / "r"
        self._tree(lp, rp)
        res = self._cmp(lp, rp, recursive=False)
        assert set(res.index_by_relpath()) == {"a.txt", "b.txt"}
        assert res.stats.same == 1 and res.stats.different == 1

    def test_scan_side_non_recursive_flat_relpaths(self, tmp_path):
        lp, rp = tmp_path / "l", tmp_path / "r"
        self._tree(lp, rp)
        entries = FolderScanner().scan_side(str(lp), BUILT_IN["default"], recursive=False)
        assert {e.relpath for e in entries} == {"a.txt", "b.txt"}
        assert all("/" not in e.relpath for e in entries)

    def test_recursive_true_matches_default(self, tmp_path):
        lp, rp = tmp_path / "l", tmp_path / "r"
        self._tree(lp, rp)
        explicit = self._cmp(lp, rp, recursive=True)
        default = self._cmp(lp, rp)
        key = [(r.relpath, r.status, r.has_diff_below) for r in explicit.rows]
        assert key == [(r.relpath, r.status, r.has_diff_below) for r in default.rows]
        by = explicit.index_by_relpath()
        assert {"a.txt", "b.txt", "sub", "sub/x.txt", "sub/deep/y.txt"} <= set(by)
        assert explicit.rows[by["sub"]].has_diff_below  # 聚合染色不受影响

    def test_one_side_only_dir_hidden_when_non_recursive(self, tmp_path):
        lp, rp = tmp_path / "l", tmp_path / "r"
        _mk(str(lp), {"a.txt": "1", "onlydir/z.txt": "2"})
        _mk(str(rp), {"a.txt": "1"})
        res = self._cmp(lp, rp, recursive=False)
        assert set(res.index_by_relpath()) == {"a.txt"}


class TestCodepageTolerance:
    """content 模式慢路径:哈希异 → 各自探测解码 → strip_eol 归一逐行比较。"""

    TEXT = "第一行\n第二行\n"

    def _one(self, tmp_path, left: bytes, right: bytes,
             mode=T.CompareMode.CONTENT, **kw) -> T.EntryStatus:
        lp, rp = tmp_path / "l", tmp_path / "r"
        _mk_raw(str(lp), {"t.txt": left})
        _mk_raw(str(rp), {"t.txt": right})
        res = FolderScanner().compare(str(lp), str(rp), T.CompareOptions(mode=mode),
                                      BUILT_IN["default"], **kw)
        return res.rows[0].status

    def test_gbk_vs_utf8_same_text_same_when_on(self, tmp_path):
        # 字节数与字节均不同(14 vs 20):需越过大小门闩走慢路径
        assert self._one(tmp_path, self.TEXT.encode("gbk"), self.TEXT.encode("utf-8"),
                         ignore_codepage=True) is T.EntryStatus.SAME

    def test_oversized_pair_skips_slow_path_when_on(self, tmp_path, monkeypatch):
        # 大小护栏(评审 Important):超限文件不整载解码,按解码失败语义维持「不同」
        monkeypatch.setattr("twinscope.core.scan.scanner._CODEPAGE_MAX_BYTES", 10)
        assert self._one(tmp_path, self.TEXT.encode("gbk"), self.TEXT.encode("utf-8"),
                         ignore_codepage=True) is T.EntryStatus.DIFFERENT

    def test_gbk_vs_utf8_same_text_different_by_default(self, tmp_path):
        assert self._one(tmp_path, self.TEXT.encode("gbk"),
                         self.TEXT.encode("utf-8")) is T.EntryStatus.DIFFERENT

    def test_different_text_still_different_when_on(self, tmp_path):
        assert self._one(tmp_path, "内容甲\n".encode("gbk"), "内容乙\n".encode("utf-8"),
                         ignore_codepage=True) is T.EntryStatus.DIFFERENT

    def test_binary_vs_binary_remains_different_when_on(self, tmp_path):
        assert self._one(tmp_path, b"\x00\x01\x02payload", b"\x00\x99\x88payload",
                         ignore_codepage=True) is T.EntryStatus.DIFFERENT

    def test_text_vs_binary_remains_different_when_on(self, tmp_path):
        assert self._one(tmp_path, "中文\n".encode("utf-8"), b"\x00\x01abc",
                         ignore_codepage=True) is T.EntryStatus.DIFFERENT

    def test_crlf_vs_lf_tolerated_when_on(self, tmp_path):
        assert self._one(tmp_path, "第一行\r\n第二行\r\n".encode("gbk"),
                         self.TEXT.encode("utf-8"),
                         ignore_codepage=True) is T.EntryStatus.SAME

    def test_binary_mode_ignores_codepage(self, tmp_path):
        assert self._one(tmp_path, self.TEXT.encode("gbk"), self.TEXT.encode("utf-8"),
                         mode=T.CompareMode.BINARY,
                         ignore_codepage=True) is T.EntryStatus.DIFFERENT

    def test_identical_bytes_skip_slow_path(self, tmp_path, monkeypatch):
        calls: list[int] = []
        monkeypatch.setattr("twinscope.core.scan.scanner._codepage_equal",
                            lambda *a, **k: calls.append(1) or False)
        assert self._one(tmp_path, b"abc\n", b"abc\n",
                         ignore_codepage=True) is T.EntryStatus.SAME
        assert calls == []  # 哈希相等短路,不进慢路径

    def test_slow_path_only_on_hash_mismatch_pair(self, tmp_path, monkeypatch):
        calls: list[int] = []
        monkeypatch.setattr("twinscope.core.scan.scanner._codepage_equal",
                            lambda *a, **k: calls.append(1) or True)
        lp, rp = tmp_path / "l", tmp_path / "r"
        _mk_raw(str(lp), {"same.txt": b"abc\n", "cp.txt": self.TEXT.encode("gbk")})
        _mk_raw(str(rp), {"same.txt": b"abc\n", "cp.txt": self.TEXT.encode("utf-8")})
        res = FolderScanner().compare(str(lp), str(rp),
                                      T.CompareOptions(mode=T.CompareMode.CONTENT),
                                      BUILT_IN["default"], ignore_codepage=True)
        by = res.index_by_relpath()
        assert res.rows[by["same.txt"]].status is T.EntryStatus.SAME
        assert res.rows[by["cp.txt"]].status is T.EntryStatus.SAME
        assert len(calls) == 1  # 仅哈希冲突对触发

    def test_slow_path_not_invoked_when_off(self, tmp_path, monkeypatch):
        calls: list[int] = []
        monkeypatch.setattr("twinscope.core.scan.scanner._codepage_equal",
                            lambda *a, **k: calls.append(1) or False)
        assert self._one(tmp_path, self.TEXT.encode("gbk"),
                         self.TEXT.encode("utf-8")) is T.EntryStatus.DIFFERENT
        assert calls == []

    def test_classify_entry_direct_codepage(self, tmp_path):
        lp, rp = tmp_path / "l", tmp_path / "r"
        _mk_raw(str(lp), {"t.txt": self.TEXT.encode("gbk")})
        _mk_raw(str(rp), {"t.txt": self.TEXT.encode("utf-8")})
        opt = T.CompareOptions(mode=T.CompareMode.CONTENT)
        le = T.VfsEntry("t.txt", "t.txt", False, 14, 0)
        re_ = T.VfsEntry("t.txt", "t.txt", False, 20, 0)
        assert classify_entry(le, re_, opt, str(lp), str(rp),
                              ignore_codepage=True) is T.EntryStatus.SAME
        assert classify_entry(le, re_, opt, str(lp), str(rp)) is T.EntryStatus.DIFFERENT
