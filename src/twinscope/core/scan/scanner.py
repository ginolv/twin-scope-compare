"""目录扫描:双侧递归 + 相对路径归并对齐 + 状态判定 + 目录聚合(spec §4.3)。"""
import os

from ..types import (
    AlignedRow,
    CancellationToken,
    CompareMode,
    CompareOptions,
    EntryStatus,
    FolderDiffResult,
    FolderStats,
    ScanError,
    VfsEntry,
)
from ..hashring import file_hash
from ..rules.ruleset import RuleSet


def _to_os_path(root: str, relpath: str) -> str:
    return os.path.join(root, *relpath.split("/"))


def classify_entry(
    left: VfsEntry | None,
    right: VfsEntry | None,
    opt: CompareOptions,
    left_root: str = "",
    right_root: str = "",
    token: CancellationToken | None = None,
) -> EntryStatus:
    if left is None and right is None:
        raise ValueError("两侧均为空")
    if left is None:
        return EntryStatus.RIGHT_ONLY
    if right is None:
        return EntryStatus.LEFT_ONLY
    if left.size < 0 or right.size < 0:
        return EntryStatus.ERROR
    if left.is_dir != right.is_dir:
        return EntryStatus.DIFFERENT
    if left.is_dir:
        return EntryStatus.SAME
    if opt.mode is CompareMode.SIZE:
        return EntryStatus.SAME if left.size == right.size else EntryStatus.DIFFERENT
    if left.size != right.size:
        return EntryStatus.DIFFERENT  # 大小门闩:TIMESTAMP/BINARY/CONTENT 共用
    if opt.mode is CompareMode.TIMESTAMP:
        tol = int(opt.tolerance_sec * 1_000_000_000)
        return EntryStatus.SAME if abs(left.mtime_ns - right.mtime_ns) <= tol else EntryStatus.DIFFERENT
    limit = opt.quick_hash_bytes if opt.mode is CompareMode.BINARY else None
    h1 = file_hash(_to_os_path(left_root, left.relpath), limit=limit, token=token)
    h2 = file_hash(_to_os_path(right_root, right.relpath), limit=limit, token=token)
    return EntryStatus.SAME if h1 == h2 else EntryStatus.DIFFERENT


class FolderScanner:
    def scan_side(
        self,
        root: str,
        rules: RuleSet,
        token: CancellationToken | None = None,
        progress=None,
    ) -> list[VfsEntry]:
        root_abs = os.path.abspath(root)
        if not os.path.isdir(root_abs):
            raise ScanError(f"目录不存在或不可读: {root}")
        out: list[VfsEntry] = []
        count = 0

        def walk(path: str, rel: str) -> None:
            nonlocal count
            if token is not None:
                token.check()
            try:
                it = os.scandir(path)
            except OSError as e:
                if rel == "":
                    raise ScanError(f"目录不可读: {root}") from e
                # 子目录不可读:标记该目录为错误状态而非中断整体扫描(spec §7)
                out[-1] = VfsEntry(rel, rel.rsplit("/", 1)[-1], True, size=-1)
                return
            with it:
                for e in it:
                    r = f"{rel}/{e.name}" if rel else e.name
                    try:
                        is_dir = e.is_dir(follow_symlinks=False)
                    except OSError:
                        is_dir = False
                    if is_dir:
                        if rules.excludes_dir(r):
                            continue
                        out.append(VfsEntry(r, e.name, True))
                        walk(e.path, r)
                    else:
                        if not rules.matches(r):
                            continue
                        try:
                            st = e.stat(follow_symlinks=False)
                            out.append(VfsEntry(r, e.name, False, st.st_size, st.st_mtime_ns))
                        except OSError:
                            out.append(VfsEntry(r, e.name, False, size=-1))
                    count += 1
                    if progress is not None and count % 200 == 0:
                        progress(count, 0, f"已扫描 {count} 项")

        walk(root_abs, "")
        return out

    def compare(
        self,
        left_root: str,
        right_root: str,
        opt: CompareOptions,
        rules: RuleSet,
        token: CancellationToken | None = None,
        progress=None,
    ) -> FolderDiffResult:
        if progress is not None:
            progress(0, 0, "扫描左侧…")
        left = self.scan_side(left_root, rules, token, progress)
        if progress is not None:
            progress(0, 0, "扫描右侧…")
        right = self.scan_side(right_root, rules, token, progress)
        lm = {e.relpath: e for e in left}
        rm = {e.relpath: e for e in right}
        if progress is not None:
            progress(0, 0, "对齐与判定…")

        rows: list[AlignedRow] = []
        stats = FolderStats()
        for rel in sorted(set(lm) | set(rm)):
            lentry, rentry = lm.get(rel), rm.get(rel)
            status = classify_entry(lentry, rentry, opt, left_root, right_root, token)
            name = rel.rsplit("/", 1)[-1]
            is_dir = (lentry or rentry).is_dir
            rows.append(AlignedRow(rel, name, is_dir, status, lentry, rentry))
            if status is EntryStatus.SAME:
                stats.same += 1
            elif status is EntryStatus.DIFFERENT:
                stats.different += 1
            elif status is EntryStatus.LEFT_ONLY:
                stats.left_only += 1
            elif status is EntryStatus.RIGHT_ONLY:
                stats.right_only += 1
            else:
                stats.errors += 1

        _mark_diff_below(rows)
        return FolderDiffResult(rows=rows, stats=stats,
                                left_root=os.path.abspath(left_root),
                                right_root=os.path.abspath(right_root))


def _mark_diff_below(rows: list[AlignedRow]) -> None:
    """目录聚合:子树含差异/仅单侧/错误的目录行标 has_diff_below(spec §4.3)。"""
    dirs = {row.relpath: row for row in rows if row.is_dir}
    marked = (EntryStatus.DIFFERENT, EntryStatus.LEFT_ONLY,
              EntryStatus.RIGHT_ONLY, EntryStatus.ERROR)
    for row in rows:
        if row.is_dir or row.status not in marked:
            continue
        parts = row.relpath.split("/")
        for i in range(1, len(parts)):
            d = dirs.get("/".join(parts[:i]))
            if d is not None:
                d.has_diff_below = True
