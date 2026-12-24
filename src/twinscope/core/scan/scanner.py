"""目录扫描:双侧递归 + 相对路径归并对齐 + 状态判定 + 目录聚合(spec §4.3)。

四期扩展:recursive 开关(False=仅顶层,子目录条目不出现)与 content 模式
代码页容忍(ignore_codepage:哈希异时探测解码,strip_eol 归一逐行比较)。
"""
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
from ..diff.inline import strip_eol
from ..hashring import file_hash
from ..rules.ruleset import RuleSet
from ..text.encoding import decode_bytes, looks_binary
from ..text.linesplit import split_lines


def _to_os_path(root: str, relpath: str) -> str:
    return os.path.join(root, *relpath.split("/"))


# 慢路径大小护栏(评审 Important):_decoded_text 整文件载入+解码不可插检,
# 超大文本对开着容忍会 2×文件大小驻内存;超限直接按「解码失败」语义维持不同。
_CODEPAGE_MAX_BYTES = 16 * 1024 * 1024


def _decoded_text(path: str, token: CancellationToken | None) -> str | None:
    """整文件读入并探测解码;疑似二进制、超护栏或解码异常返回 None(视为解码失败)。"""
    try:
        if os.path.getsize(path) > _CODEPAGE_MAX_BYTES:
            return None  # 超护栏:不整载(大文件容忍价值低、内存风险高)
        if token is not None:
            token.check()
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if looks_binary(data):
        return None
    try:
        return decode_bytes(data).text
    except Exception:  # noqa: BLE001 —— 解码链任何异常都按「解码失败」语义处理
        return None


def _codepage_equal(
    left_path: str,
    right_path: str,
    token: CancellationToken | None,
) -> bool:
    """代码页容忍慢路径:两侧各自探测解码,strip_eol 归一逐行比较(仅哈希冲突对触发)。"""
    ltext = _decoded_text(left_path, token)
    rtext = _decoded_text(right_path, token)
    if ltext is None or rtext is None:
        return False  # 解码任一失败:维持「不同」
    llines = [strip_eol(line) for line in split_lines(ltext)]
    rlines = [strip_eol(line) for line in split_lines(rtext)]
    return llines == rlines


def classify_entry(
    left: VfsEntry | None,
    right: VfsEntry | None,
    opt: CompareOptions,
    left_root: str = "",
    right_root: str = "",
    token: CancellationToken | None = None,
    *,
    ignore_codepage: bool = False,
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
    if left.size != right.size and not (
        ignore_codepage and opt.mode is CompareMode.CONTENT
    ):
        # 大小门闩:TIMESTAMP/BINARY/CONTENT 共用;仅 content+代码页容忍放行
        # (GBK vs UTF-8 同文字节数不同,须交由哈希+解码归一判定)
        return EntryStatus.DIFFERENT
    if opt.mode is CompareMode.TIMESTAMP:
        tol = int(opt.tolerance_sec * 1_000_000_000)
        return EntryStatus.SAME if abs(left.mtime_ns - right.mtime_ns) <= tol else EntryStatus.DIFFERENT
    limit = opt.quick_hash_bytes if opt.mode is CompareMode.BINARY else None
    lp = _to_os_path(left_root, left.relpath)
    rp = _to_os_path(right_root, right.relpath)
    h1 = file_hash(lp, limit=limit, token=token)
    h2 = file_hash(rp, limit=limit, token=token)
    if h1 == h2:
        return EntryStatus.SAME
    if ignore_codepage and opt.mode is CompareMode.CONTENT and _codepage_equal(lp, rp, token):
        return EntryStatus.SAME
    return EntryStatus.DIFFERENT


class FolderScanner:
    def scan_side(
        self,
        root: str,
        rules: RuleSet,
        token: CancellationToken | None = None,
        progress=None,
        *,
        recursive: bool = True,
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
                        if not recursive:
                            continue  # 递归关:子目录条目(含其内容)整体不出现(先于忽略判定)
                        dir_ignored = rules.excludes_dir(r)
                        # 忽略目录:条目仍入列表(IGNORED 可展示)但整树不递归
                        out.append(VfsEntry(r, e.name, True, ignored=dir_ignored))
                        if not dir_ignored:
                            walk(e.path, r)
                    else:
                        ignored = not rules.matches(r)
                        # 忽略文件仍 stat(大小/时间列可显示);判定与同步按 IGNORED 跳过
                        try:
                            st = e.stat(follow_symlinks=False)
                            out.append(VfsEntry(r, e.name, False, st.st_size,
                                                st.st_mtime_ns, ignored))
                        except OSError:
                            out.append(VfsEntry(r, e.name, False, size=-1, ignored=ignored))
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
        *,
        recursive: bool = True,
        ignore_codepage: bool = False,
    ) -> FolderDiffResult:
        if progress is not None:
            progress(0, 0, "扫描左侧…")
        left = self.scan_side(left_root, rules, token, progress, recursive=recursive)
        if progress is not None:
            progress(0, 0, "扫描右侧…")
        right = self.scan_side(right_root, rules, token, progress, recursive=recursive)
        lm = {e.relpath: e for e in left}
        rm = {e.relpath: e for e in right}
        if progress is not None:
            progress(0, 0, "对齐与判定…")

        rows: list[AlignedRow] = []
        stats = FolderStats()
        for rel in sorted(set(lm) | set(rm)):
            lentry, rentry = lm.get(rel), rm.get(rel)
            if (lentry is not None and lentry.ignored) or (rentry is not None
                                                           and rentry.ignored):
                status = EntryStatus.IGNORED  # 忽略规则两侧判定一致(relpath 决定),短路不判定
            else:
                status = classify_entry(lentry, rentry, opt, left_root, right_root, token,
                                        ignore_codepage=ignore_codepage)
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
            elif status is EntryStatus.IGNORED:
                stats.ignored += 1
            else:
                stats.errors += 1  # ERROR 兜底:新状态必须显式分流,不得静默计入错误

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
