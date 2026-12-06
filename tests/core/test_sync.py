"""core/sync 同步引擎测试(TDD 先红):plan 四动作×方向×四策略矩阵、
plan 零副作用、apply 复制/删除/备份/失败收集/取消/进度(spec §2,AC-10-01/02)。"""
import os
import stat
import time

import pytest

from twinscope.core import types as T
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.core.scan.scanner import FolderScanner
from twinscope.core.sync import SyncAction, apply_sync, plan_sync

TO_RIGHT = "to_right"
TO_LEFT = "to_left"
MODES = ("copy", "mirror", "update", "delete_orphans")


def _mk(root, files: dict[str, str]) -> None:
    for rel, content in files.items():
        p = os.path.join(str(root), *rel.split("/"))
        parent = os.path.dirname(p)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)


def _utime(root, rel, mtime):
    os.utime(os.path.join(str(root), *rel.split("/")), (mtime, mtime))


def _mkpair(base, lfiles, rfiles):
    lroot = str(base / "l")
    rroot = str(base / "r")
    os.makedirs(lroot)
    os.makedirs(rroot)
    _mk(lroot, lfiles)
    _mk(rroot, rfiles)
    return lroot, rroot


def _rows(lroot, rroot, mode=T.CompareMode.BINARY):
    res = FolderScanner().compare(lroot, rroot, T.CompareOptions(mode=mode), BUILT_IN["default"])
    return res.rows


def _sig(plan, lroot, rroot):
    """ops 规约为 (kind, 侧:rel_src, 侧:rel_dst, reason) 便于断言;src=None 保持 None。"""

    def mark(p):
        if p is None:
            return None
        ap = os.path.abspath(p)
        for side, root in (("L", lroot), ("R", rroot)):
            ar = os.path.abspath(root)
            if ap.startswith(ar + os.sep):
                return f"{side}:{os.path.relpath(ap, ar).replace(os.sep, '/')}"
        return p

    return [(o.kind, mark(o.src), mark(o.dst), o.reason) for o in plan.ops]


def _snapshot(root):
    """整树快照:全部文件/目录的元数据 + 文件内容(plan 纯读断言用)。"""
    out = {}
    for dirpath, dirnames, filenames in os.walk(str(root)):
        for d in dirnames:
            p = os.path.join(dirpath, d)
            rel = os.path.relpath(p, str(root)).replace(os.sep, "/")
            out[rel] = ("d", os.stat(p).st_mtime_ns)
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            st = os.stat(p)
            with open(p, "rb") as f:
                out[os.path.relpath(p, str(root)).replace(os.sep, "/")] = (
                    "f", st.st_size, st.st_mtime_ns, f.read())
    return out


class TestPlanMatrix:
    def test_four_actions_both_directions(self, tmp_path):
        lroot, rroot = _mkpair(tmp_path, {"a.txt": "A"}, {"b.txt": "B"})
        rows = _rows(lroot, rroot)

        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "copy"), "overwrite")
        assert _sig(p, lroot, rroot) == [("copy", "L:a.txt", "R:a.txt", "only_in_source")]
        assert p.counts == {"copy:copy": 1}

        p = plan_sync(lroot, rroot, rows, SyncAction(TO_LEFT, "copy"), "overwrite")
        assert _sig(p, lroot, rroot) == [("copy", "R:b.txt", "L:b.txt", "only_in_source")]
        assert p.counts == {"copy:copy": 1}

        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "mirror"), "overwrite")
        assert _sig(p, lroot, rroot) == [
            ("copy", "L:a.txt", "R:a.txt", "only_in_source"),
            ("delete", None, "R:b.txt", "mirror_delete"),
        ]
        assert p.counts == {"copy:mirror": 1, "delete:mirror": 1}

        p = plan_sync(lroot, rroot, rows, SyncAction(TO_LEFT, "mirror"), "overwrite")
        assert _sig(p, lroot, rroot) == [
            ("copy", "R:b.txt", "L:b.txt", "only_in_source"),
            ("delete", None, "L:a.txt", "mirror_delete"),
        ]

        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "update"), "overwrite")
        assert _sig(p, lroot, rroot) == [("copy", "L:a.txt", "R:a.txt", "only_in_source")]
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_LEFT, "update"), "overwrite")
        assert _sig(p, lroot, rroot) == [("copy", "R:b.txt", "L:b.txt", "only_in_source")]

        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "delete_orphans"), "overwrite")
        assert _sig(p, lroot, rroot) == [("delete", None, "R:b.txt", "orphan_delete")]
        assert p.counts == {"delete:delete_orphans": 1}

        p = plan_sync(lroot, rroot, rows, SyncAction(TO_LEFT, "delete_orphans"), "overwrite")
        assert _sig(p, lroot, rroot) == [("delete", None, "L:a.txt", "orphan_delete")]

        with pytest.raises(ValueError):
            SyncAction("to_up", "copy")
        with pytest.raises(ValueError):
            SyncAction(TO_RIGHT, "bogus")

    def test_left_only_dir_tree_expansion(self, tmp_path):
        lroot, rroot = _mkpair(tmp_path, {"sub/x.txt": "X", "sub/deep/y.txt": "Y"}, {})
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "copy"), "overwrite")
        assert _sig(p, lroot, rroot) == [
            ("copy", "L:sub/deep/y.txt", "R:sub/deep/y.txt", "only_in_source"),
            ("copy", "L:sub/x.txt", "R:sub/x.txt", "only_in_source"),
        ]
        assert p.counts == {"copy:copy": 2}

    def test_mirror_deletes_fully_listed(self, tmp_path):
        lroot, rroot = _mkpair(
            tmp_path, {"keep.txt": "K"},
            {"keep.txt": "K", "o1.txt": "1", "od/o2.txt": "2", "od/nested/o3.txt": "3"})
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "mirror"), "overwrite")
        deletes = [op for op in p.ops if op.kind == "delete"]
        assert {os.path.relpath(o.dst, rroot).replace(os.sep, "/") for o in deletes} == {
            "o1.txt", "od/o2.txt", "od/nested/o3.txt"}
        assert all(o.src is None and o.reason == "mirror_delete" for o in deletes)
        assert p.counts == {"delete:mirror": 3}
        res = apply_sync(p)
        assert res.failed == []
        assert sorted(os.listdir(rroot)) == ["keep.txt"]
        assert not os.path.exists(os.path.join(rroot, "od"))

    def test_mirror_deletes_walk_dir_even_without_child_rows(self, tmp_path):
        # 行清单只含目录行(非递归扫描):plan 仍须整树走列全删除项(AC-10-01)
        base = tmp_path / "walk"
        lroot, rroot = _mkpair(base, {}, {"od/o2.txt": "2", "od/nested/o3.txt": "3"})
        dir_row_r = T.AlignedRow("od", "od", True, T.EntryStatus.RIGHT_ONLY,
                                 None, T.VfsEntry("od", "od", True))
        p = plan_sync(lroot, rroot, [dir_row_r], SyncAction(TO_RIGHT, "mirror"), "skip")
        assert {os.path.relpath(o.dst, rroot).replace(os.sep, "/") for o in p.ops} == {
            "od/o2.txt", "od/nested/o3.txt"}
        assert all(o.reason == "mirror_delete" for o in p.ops)

        # to_left:源侧=右根(od 树所在,行状态 RIGHT_ONLY),目标=左根 → 整树展开为复制项
        p = plan_sync(lroot, rroot, [dir_row_r], SyncAction(TO_LEFT, "copy"), "skip")
        assert {os.path.relpath(o.src, rroot).replace(os.sep, "/") for o in p.ops} == {
            "od/o2.txt", "od/nested/o3.txt"}
        assert all(o.reason == "only_in_source" for o in p.ops)

    def test_mirror_strategy_not_applied_to_deletes(self, tmp_path):
        lroot, rroot = _mkpair(tmp_path, {"k.txt": "K"}, {"k.txt": "R", "o.txt": "O"})
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "mirror"), "skip")
        assert _sig(p, lroot, rroot) == [("delete", None, "R:o.txt", "mirror_delete")]
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "mirror"), "overwrite")
        assert _sig(p, lroot, rroot) == [
            ("copy", "L:k.txt", "R:k.txt", "overwrite"),
            ("delete", None, "R:o.txt", "mirror_delete"),
        ]

    def test_strategies_on_different(self, tmp_path):
        now = time.time()
        base = tmp_path / "overwrite"
        lroot, rroot = _mkpair(base, {"a.txt": "new"}, {"a.txt": "old"})
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "copy"), "overwrite")
        assert _sig(p, lroot, rroot) == [("copy", "L:a.txt", "R:a.txt", "overwrite")]
        res = apply_sync(p)
        assert res.failed == []
        with open(os.path.join(rroot, "a.txt"), encoding="utf-8") as f:
            assert f.read() == "new"

        base = tmp_path / "skip"
        lroot, rroot = _mkpair(base, {"a.txt": "new"}, {"a.txt": "old"})
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "copy"), "skip")
        assert p.ops == []
        assert p.counts == {}

        base = tmp_path / "newer"
        lroot, rroot = _mkpair(base, {"a.txt": "new"}, {"a.txt": "old"})
        _utime(lroot, "a.txt", now)
        _utime(rroot, "a.txt", now - 3600)
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "copy"), "newer")
        assert _sig(p, lroot, rroot) == [("copy", "L:a.txt", "R:a.txt", "newer")]

        base = tmp_path / "older"
        lroot, rroot = _mkpair(base, {"a.txt": "new"}, {"a.txt": "old"})
        _utime(lroot, "a.txt", now - 3600)
        _utime(rroot, "a.txt", now)
        rows = _rows(lroot, rroot)
        assert plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "copy"), "newer").ops == []

        base = tmp_path / "backup"
        lroot, rroot = _mkpair(base, {"a.txt": "new"}, {"a.txt": "old"})
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "copy"), "backup")
        assert _sig(p, lroot, rroot) == [
            ("copy", "R:a.txt", "R:a.txt.bak", "backup"),
            ("copy", "L:a.txt", "R:a.txt", "overwrite"),
        ]
        assert apply_sync(p).failed == []
        with open(os.path.join(rroot, "a.txt.bak"), encoding="utf-8") as f:
            assert f.read() == "old"
        with open(os.path.join(rroot, "a.txt"), encoding="utf-8") as f:
            assert f.read() == "new"

    def test_update_tolerance(self, tmp_path):
        now = time.time()
        base = tmp_path / "tol"
        lroot, rroot = _mkpair(base, {"a.txt": "L"}, {"a.txt": "R"})
        _utime(lroot, "a.txt", now)
        _utime(rroot, "a.txt", now - 1)
        rows = _rows(lroot, rroot)
        # 差 1s ≤ 容差 2s:不复制
        assert plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "update"),
                         "overwrite", tolerance_sec=2.0).ops == []
        # 容差 0.5s < 差 1s:复制
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "update"),
                      "overwrite", tolerance_sec=0.5)
        assert _sig(p, lroot, rroot) == [("copy", "L:a.txt", "R:a.txt", "newer")]

        base = tmp_path / "much_newer"
        lroot, rroot = _mkpair(base, {"a.txt": "L"}, {"a.txt": "R"})
        _utime(lroot, "a.txt", now)
        _utime(rroot, "a.txt", now - 10)
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "update"), "overwrite")
        assert _sig(p, lroot, rroot) == [("copy", "L:a.txt", "R:a.txt", "newer")]

        base = tmp_path / "target_newer"
        lroot, rroot = _mkpair(base, {"a.txt": "L"}, {"a.txt": "R"})
        _utime(lroot, "a.txt", now)
        _utime(rroot, "a.txt", now + 5)
        rows = _rows(lroot, rroot)
        assert plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "update"), "overwrite").ops == []

    def test_update_strategy_modifiers(self, tmp_path):
        now = time.time()
        base = tmp_path / "upd_skip"
        lroot, rroot = _mkpair(base, {"a.txt": "L"}, {"a.txt": "R"})
        _utime(lroot, "a.txt", now)
        _utime(rroot, "a.txt", now - 10)
        rows = _rows(lroot, rroot)
        # skip 仍生效:即便源远新于目标也不复制
        assert plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "update"), "skip").ops == []
        # backup 仍生效:前置 .bak + newer 复制
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "update"), "backup")
        assert _sig(p, lroot, rroot) == [
            ("copy", "R:a.txt", "R:a.txt.bak", "backup"),
            ("copy", "L:a.txt", "R:a.txt", "newer"),
        ]
        # 仅源侧文件无条件复制(与 mtime/策略无关;skip 不抑制)
        base = tmp_path / "upd_only"
        lroot, rroot = _mkpair(base, {"o.txt": "O"}, {})
        _utime(lroot, "o.txt", now - 3600)
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "update"), "skip")
        assert _sig(p, lroot, rroot) == [("copy", "L:o.txt", "R:o.txt", "only_in_source")]

    def test_same_error_and_type_conflict_skipped(self, tmp_path):
        lroot, rroot = _mkpair(tmp_path, {"s.txt": "S"}, {"s.txt": "S"})
        rows = _rows(lroot, rroot)
        for mode in MODES:
            p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, mode), "overwrite")
            assert p.ops == [], mode
            assert p.counts == {}, mode

        err_row = T.AlignedRow("e.txt", "e.txt", False, T.EntryStatus.ERROR,
                               T.VfsEntry("e.txt", "e.txt", False, -1),
                               T.VfsEntry("e.txt", "e.txt", False, -1))
        conflict_row = T.AlignedRow("x", "x", True, T.EntryStatus.DIFFERENT,
                                    None, T.VfsEntry("x", "x", True))
        for row in (err_row, conflict_row):
            for mode in MODES:
                p = plan_sync(lroot, rroot, [row], SyncAction(TO_RIGHT, mode), "overwrite")
                assert p.ops == [], (row.status, mode)

    def test_newer_missing_target_and_undecidable_source(self, tmp_path):
        base = tmp_path / "missing_dst"
        lroot, rroot = _mkpair(base, {"a.txt": "A"}, {})
        row = T.AlignedRow("a.txt", "a.txt", False, T.EntryStatus.DIFFERENT,
                           T.VfsEntry("a.txt", "a.txt", False, 1, int(time.time() * 1e9)), None)
        # 目标缺失恒 copy(newer/update 判定不因目标缺失而跳过)
        p = plan_sync(lroot, rroot, [row], SyncAction(TO_RIGHT, "copy"), "newer")
        assert _sig(p, lroot, rroot) == [("copy", "L:a.txt", "R:a.txt", "newer")]
        p = plan_sync(lroot, rroot, [row], SyncAction(TO_RIGHT, "update"), "overwrite")
        assert _sig(p, lroot, rroot) == [("copy", "L:a.txt", "R:a.txt", "newer")]
        # 源 mtime 不可判定(行内为 0 且磁盘无此文件)→ 不复制
        row2 = T.AlignedRow("z.txt", "z.txt", False, T.EntryStatus.DIFFERENT,
                            T.VfsEntry("z.txt", "z.txt", False, 1, 0), None)
        p = plan_sync(lroot, rroot, [row2], SyncAction(TO_RIGHT, "update"), "overwrite")
        assert p.ops == []

    def test_invalid_strategy_raises(self, tmp_path):
        lroot, rroot = _mkpair(tmp_path, {"a.txt": "A"}, {"a.txt": "A"})
        with pytest.raises(ValueError):
            plan_sync(lroot, rroot, [], SyncAction(TO_RIGHT, "copy"), "bogus")


class TestPlanPurity:
    def test_plan_no_side_effects(self, tmp_path):
        lroot, rroot = _mkpair(
            tmp_path,
            {"a.txt": "A", "d/x.txt": "X"},
            {"b.txt": "B", "d/y.txt": "Y", "o.txt": "O"})
        rows = _rows(lroot, rroot)
        before_l, before_r = _snapshot(lroot), _snapshot(rroot)
        for direction in (TO_RIGHT, TO_LEFT):
            for mode in MODES:
                for strategy in ("overwrite", "skip", "newer", "backup"):
                    plan_sync(lroot, rroot, rows, SyncAction(direction, mode), strategy)
        assert _snapshot(lroot) == before_l
        assert _snapshot(rroot) == before_r


class TestApply:
    def test_apply_copy_content_mtime_and_makedirs(self, tmp_path):
        lroot, rroot = _mkpair(tmp_path, {"a.txt": "hello", "d1/d2/n.txt": "N"}, {})
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "copy"), "overwrite")
        res = apply_sync(p)
        assert res.failed == []
        assert [o.dst for o in res.done] == [o.dst for o in p.ops]
        with open(os.path.join(rroot, "a.txt"), encoding="utf-8") as f:
            assert f.read() == "hello"
        # copy2 保留 mtime
        assert os.stat(os.path.join(rroot, "a.txt")).st_mtime_ns == \
            os.stat(os.path.join(lroot, "a.txt")).st_mtime_ns
        # 父目录不存在则 makedirs
        with open(os.path.join(rroot, "d1", "d2", "n.txt"), encoding="utf-8") as f:
            assert f.read() == "N"

    def test_apply_delete_and_empty_dir_cleanup(self, tmp_path):
        lroot, rroot = _mkpair(
            tmp_path, {"sub/other.txt": "S"},
            {"sub/other.txt": "S", "sub/deep/orphan.txt": "O"})
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "delete_orphans"), "overwrite")
        assert _sig(p, lroot, rroot) == [("delete", None, "R:sub/deep/orphan.txt", "orphan_delete")]
        res = apply_sync(p)
        assert res.failed == [] and len(res.done) == 1
        assert not os.path.exists(os.path.join(rroot, "sub", "deep", "orphan.txt"))
        assert not os.path.exists(os.path.join(rroot, "sub", "deep"))  # 空父目录被清理
        assert os.path.exists(os.path.join(rroot, "sub", "other.txt"))  # 非空父目录保留

    def test_apply_delete_cleans_to_root_but_keeps_root(self, tmp_path):
        lroot, rroot = _mkpair(tmp_path, {}, {"x.txt": "1", "d/y.txt": "2"})
        rows = _rows(lroot, rroot)
        p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "delete_orphans"), "overwrite")
        res = apply_sync(p)
        assert res.failed == [] and len(res.done) == 2
        assert not os.path.exists(os.path.join(rroot, "x.txt"))
        assert not os.path.exists(os.path.join(rroot, "d"))  # 一路清理至根
        assert os.path.isdir(rroot)  # 会话根本身不删

    def test_apply_backup_overwrites_existing_bak(self, tmp_path):
        base = tmp_path / "bak"
        lroot, rroot = _mkpair(base, {"a.txt": "v2"}, {"a.txt": "v1"})
        rows = _rows(lroot, rroot)
        res = apply_sync(plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "copy"), "backup"))
        assert res.failed == []
        with open(os.path.join(rroot, "a.txt.bak"), encoding="utf-8") as f:
            assert f.read() == "v1"
        _mk(lroot, {"a.txt": "v3"})
        rows = _rows(lroot, rroot)
        res = apply_sync(plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "copy"), "backup"))
        assert res.failed == []
        with open(os.path.join(rroot, "a.txt.bak"), encoding="utf-8") as f:
            assert f.read() == "v2"  # 已存在的 .bak 被覆盖
        with open(os.path.join(rroot, "a.txt"), encoding="utf-8") as f:
            assert f.read() == "v3"

    def test_apply_failure_collected_and_continues(self, tmp_path):
        lroot, rroot = _mkpair(tmp_path, {"a.txt": "A", "b.txt": "B"}, {"a.txt": "ro"})
        target = os.path.join(rroot, "a.txt")
        os.chmod(target, stat.S_IRUSR)  # 目标只读 → 覆盖失败
        try:
            rows = _rows(lroot, rroot)
            p = plan_sync(lroot, rroot, rows, SyncAction(TO_RIGHT, "copy"), "overwrite")
            res = apply_sync(p)
            assert len(res.failed) == 1
            op, msg = res.failed[0]
            assert op.dst == target and isinstance(msg, str) and msg
            assert [o.dst for o in res.done] == [os.path.join(rroot, "b.txt")]  # 后续 op 继续
            with open(target, encoding="utf-8") as f:
                assert f.read() == "ro"  # 未被覆盖
            with open(os.path.join(rroot, "b.txt"), encoding="utf-8") as f:
                assert f.read() == "B"
        finally:
            os.chmod(target, stat.S_IWRITE)

    def test_apply_cancel_before_and_midway(self, tmp_path):
        base = tmp_path / "precancel"
        lroot, rroot = _mkpair(base, {"a.txt": "A"}, {})
        p = plan_sync(lroot, rroot, _rows(lroot, rroot), SyncAction(TO_RIGHT, "copy"), "overwrite")
        token = T.CancellationToken()
        token.cancel()
        with pytest.raises(T.CancelledError):
            apply_sync(p, token=token)
        assert not os.path.exists(os.path.join(rroot, "a.txt"))

        base = tmp_path / "midway"
        lroot, rroot = _mkpair(base, {"a.txt": "A", "b.txt": "B"}, {})
        p = plan_sync(lroot, rroot, _rows(lroot, rroot), SyncAction(TO_RIGHT, "copy"), "overwrite")
        token = T.CancellationToken()
        seen = []

        def on_progress(n, total, op):
            seen.append(n)
            if n == 1:
                token.cancel()

        with pytest.raises(T.CancelledError):
            apply_sync(p, token=token, on_progress=on_progress)
        assert os.path.exists(os.path.join(rroot, "a.txt"))  # 第一个 op 已完成
        assert not os.path.exists(os.path.join(rroot, "b.txt"))  # 其后中止
        assert seen == [1]

    def test_on_progress_counts(self, tmp_path):
        lroot, rroot = _mkpair(tmp_path, {"a.txt": "A", "b.txt": "B", "c.txt": "C"}, {})
        p = plan_sync(lroot, rroot, _rows(lroot, rroot), SyncAction(TO_RIGHT, "copy"), "overwrite")
        calls = []
        res = apply_sync(p, on_progress=lambda n, total, op: calls.append((n, total, op)))
        assert [c[0] for c in calls] == [1, 2, 3]
        assert all(c[1] == 3 for c in calls)
        assert res.done == [c[2] for c in calls]
        assert res.failed == []

    def test_apply_empty_plan(self, tmp_path):
        lroot, rroot = _mkpair(tmp_path, {"s.txt": "S"}, {"s.txt": "S"})
        p = plan_sync(lroot, rroot, _rows(lroot, rroot), SyncAction(TO_RIGHT, "copy"), "overwrite")
        assert p.ops == []
        calls = []
        res = apply_sync(p, on_progress=lambda n, total, op: calls.append(n))
        assert res.done == [] and res.failed == [] and calls == []
