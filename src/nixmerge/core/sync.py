"""文件夹同步引擎:plan/apply 分离的写操作核心(spec §2,零 Qt)。

安全语义(硬约束):
- plan_sync 纯读零副作用;预演清单全量显式列出复制与删除项(AC-10-01);
- plan_sync 出口对全部 op 路径根遏制(src ∈ 左/右根、dst ∈ 目标根,越界抛 ValueError,
  遏制畸形 relpath 的 ../ 逃逸);
- apply_sync 逐 op 顺序执行,失败收集不中断,token 取消即中止(AC-10-02);
- backup 策略在 plan 阶段展开为前置 backup op(目标 → 目标+".bak"),预演可见;
- 删除只产文件级 delete op,apply 删除后向上清理空父目录(至会话根为止,
  根本身不删);镜像删除的策略无关(delete 不受覆盖策略影响)。
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field

from .types import AlignedRow, CancellationToken, EntryStatus, VfsEntry

DIRECTIONS = ("to_right", "to_left")
MODES = ("copy", "mirror", "update", "delete_orphans")
STRATEGIES = ("overwrite", "skip", "newer", "backup")

# op.reason 稳定语义标记(GUI 层负责中文文案映射)
ONLY_IN_SOURCE = "only_in_source"  # 仅源侧存在 → 复制
OVERWRITE = "overwrite"            # 两侧内容不同 → overwrite 策略覆盖
NEWER = "newer"                    # 源 mtime 严格新于目标+容差 → 复制
BACKUP = "backup"                  # backup 策略前置 op(目标 → 目标.bak)
MIRROR_DELETE = "mirror_delete"    # mirror 的目标侧孤儿删除
ORPHAN_DELETE = "orphan_delete"    # delete_orphans 的目标侧孤儿删除

_BAK_SUFFIX = ".bak"
_MISSING = -1  # mtime 探测:目标明确缺失(区别于 None = IO 不可判定)


@dataclass(frozen=True)
class SyncAction:
    """同步动作:方向 × 模式("to_right"/"to_left" × 四动作)。"""

    direction: str
    mode: str

    def __post_init__(self) -> None:
        if self.direction not in DIRECTIONS:
            raise ValueError(f"方向非法: {self.direction}")
        if self.mode not in MODES:
            raise ValueError(f"动作非法: {self.mode}")


@dataclass(frozen=True)
class SyncOp:
    """单个写操作。kind="copy" 时 src/dst 均为绝对路径;kind="delete" 时 src=None、
    dst 即被删目标(删除无源概念)。"""

    kind: str  # "copy" | "delete"
    src: str | None
    dst: str
    reason: str


@dataclass
class SyncPlan:
    """预演计划:ops 全量显式(含 mirror 删除项与 backup 前置项,AC-10-01);
    counts 按「op kind:动作 mode」汇总;dst_root 供 apply 清理空目录时止于会话根;
    errors 收集 plan 阶段的非致命读取错误(如目录展开 walk 不可读路径,I3)——
    非空即预演清单不完整,GUI 层应提示。"""

    ops: list[SyncOp]
    counts: dict[str, int]
    dst_root: str = ""
    errors: list[str] = field(default_factory=list)


@dataclass
class SyncResult:
    """执行结果:done 为成功 op;failed 为 (op, 错误消息) 收集(执行不中断)。"""

    done: list[SyncOp]
    failed: list[tuple[SyncOp, str]]


def _to_os_path(root: str, relpath: str) -> str:
    return os.path.join(root, *relpath.split("/"))


def _within(path: str, root: str) -> bool:
    """路径归属判定:abs(path) 须位于 abs(root) 之内(含等于;commonpath 词法比较)。"""
    ap, ar = os.path.abspath(path), os.path.abspath(root)
    try:
        return os.path.commonpath([ap, ar]) == ar
    except ValueError:  # 不同盘符等无法比较 → 视为越界
        return False


def _expand_dir(root: str, rel: str, errors: list[str]) -> list[str]:
    """目录整树展开为文件 relpath 列表(纯读;不依赖 rows 是否含子孙行)。
    walk 不可读路径经 onerror 记入 errors(I3:静默忽略会致预演清单缺项)。"""
    out: list[str] = []
    base = _to_os_path(root, rel)

    def onerror(e: OSError) -> None:
        errors.append(getattr(e, "filename", None) or str(e))

    for dirpath, _dirnames, filenames in os.walk(base, onerror=onerror):
        for fn in filenames:
            out.append(os.path.relpath(os.path.join(dirpath, fn), root).replace(os.sep, "/"))
    return sorted(out)


def _entry_mtime_ns(root: str, entry: VfsEntry | None) -> int | None:
    """mtime 取值:行内 mtime_ns 缺失(0)时对磁盘现取;文件缺失 → _MISSING;
    其余 IO 失败 → None(不可判定)。"""
    if entry is None:
        return _MISSING
    if entry.mtime_ns:
        return entry.mtime_ns
    try:
        return os.stat(_to_os_path(root, entry.relpath)).st_mtime_ns
    except FileNotFoundError:
        return _MISSING
    except OSError:
        return None


def _source_newer(src_root: str, dst_root: str, src_entry: VfsEntry | None,
                  dst_entry: VfsEntry | None, tol_ns: int) -> bool:
    """源 mtime 严格新于目标 + 容差;目标缺失恒真;任一侧不可判定 → False(不复制)。"""
    src_ns = _entry_mtime_ns(src_root, src_entry)
    if src_ns is None or src_ns == _MISSING:
        return False
    dst_ns = _entry_mtime_ns(dst_root, dst_entry)
    if dst_ns is None:
        return False
    if dst_ns == _MISSING:
        return True  # 目标缺失恒 copy
    return (src_ns - dst_ns) > tol_ns


def _plan_different(
    src_entry: VfsEntry | None,
    dst_entry: VfsEntry | None,
    src_path: str,
    dst_path: str,
    action: SyncAction,
    strategy: str,
    tol_ns: int,
    src_root: str,
    dst_root: str,
) -> list[SyncOp] | None:
    """DIFFERENT 文件行 → op 组(backup 为前置对)或 None(不复制)。

    copy/mirror:overwrite→复制;newer→判定后复制;skip→无;backup→前置 .bak 后复制。
    update:一律先 newer 判定(overwrite 无附加;skip/backup 仍生效)。
    """
    if strategy == "skip":
        return None
    if action.mode == "update" or strategy == "newer":
        if not _source_newer(src_root, dst_root, src_entry, dst_entry, tol_ns):
            return None
        reason = NEWER
    else:
        reason = OVERWRITE
    group: list[SyncOp] = []
    if strategy == "backup":
        group.append(SyncOp("copy", dst_path, dst_path + _BAK_SUFFIX, BACKUP))
    group.append(SyncOp("copy", src_path, dst_path, reason))
    return group


def plan_sync(
    left_root: str,
    right_root: str,
    rows: list[AlignedRow],
    action: SyncAction,
    strategy: str,
    tolerance_sec: float = 2.0,
) -> SyncPlan:
    """纯读预演:由对齐行推出 SyncOp 全量清单(零副作用)。

    语义矩阵(to_right 为例;to_left 镜像对称:源/目标互换、单侧状态互换):
    - copy:   仅源侧文件/目录(目录→整树展开为文件级 op)+ DIFFERENT 文件按 strategy;
              SAME/仅目标侧不动
    - mirror: copy 全部 + 仅目标侧文件 → delete(删除不受策略影响)
    - update: 仅源侧 → copy;DIFFERENT → newer 判定(skip/backup 仍生效,overwrite 无附加)
    - delete_orphans: 仅目标侧文件 → delete
    ERROR 行、IGNORED 行(忽略规则命中,永不参与同步)与 DIFFERENT 目录(类型冲突)
    一律不动。输出按目标相对路径排序,同组
    backup 前置 op 紧邻其覆盖 op;copies 在前 deletes 在后(路径互不相交,顺序无关)。
    """
    if strategy not in STRATEGIES:
        raise ValueError(f"覆盖策略非法: {strategy}")
    if action.direction == "to_right":
        src_root, dst_root = left_root, right_root
        src_only, dst_only = EntryStatus.LEFT_ONLY, EntryStatus.RIGHT_ONLY
    else:
        src_root, dst_root = right_root, left_root
        src_only, dst_only = EntryStatus.RIGHT_ONLY, EntryStatus.LEFT_ONLY
    tol_ns = int(round(tolerance_sec * 1_000_000_000))
    do_copy = action.mode in ("copy", "mirror", "update")
    do_delete = action.mode in ("mirror", "delete_orphans")
    delete_reason = MIRROR_DELETE if action.mode == "mirror" else ORPHAN_DELETE

    copies: list[tuple[str, list[SyncOp]]] = []  # (排序键=目标相对路径, op 组)
    deletes: list[tuple[str, SyncOp]] = []
    covered: set[str] = set()
    walk_errors: list[str] = []  # 目录展开不可读路径(I3)

    # 第一遍:仅单侧的目录 → 整树递归展开(不依赖 rows 是否含子孙行;
    # covered 去重嵌套单侧目录的重复展开,如 od 与 od/nested 均为单侧)
    for row in sorted((r for r in rows if r.is_dir), key=lambda r: r.relpath):
        if row.status is src_only and do_copy:
            for rel in _expand_dir(src_root, row.relpath, walk_errors):
                if rel in covered:
                    continue
                covered.add(rel)
                copies.append((rel, [SyncOp("copy", _to_os_path(src_root, rel),
                                            _to_os_path(dst_root, rel), ONLY_IN_SOURCE)]))
        elif row.status is dst_only and do_delete:
            for rel in _expand_dir(dst_root, row.relpath, walk_errors):
                if rel in covered:
                    continue
                covered.add(rel)
                deletes.append((rel, SyncOp("delete", None,
                                            _to_os_path(dst_root, rel), delete_reason)))

    # 第二遍:文件行(已被目录展开覆盖的跳过)
    files = sorted((r for r in rows if not r.is_dir and r.relpath not in covered),
                   key=lambda r: r.relpath)
    for row in files:
        st = row.status
        if st is src_only and do_copy:
            copies.append((row.relpath, [SyncOp("copy", _to_os_path(src_root, row.relpath),
                                                _to_os_path(dst_root, row.relpath),
                                                ONLY_IN_SOURCE)]))
        elif st is dst_only and do_delete:
            deletes.append((row.relpath, SyncOp("delete", None,
                                                _to_os_path(dst_root, row.relpath),
                                                delete_reason)))
        elif st is EntryStatus.DIFFERENT:
            src_entry = row.left if action.direction == "to_right" else row.right
            dst_entry = row.right if action.direction == "to_right" else row.left
            group = _plan_different(src_entry, dst_entry,
                                    _to_os_path(src_root, row.relpath),
                                    _to_os_path(dst_root, row.relpath),
                                    action, strategy, tol_ns, src_root, dst_root)
            if group is not None:
                copies.append((row.relpath, group))
        # SAME / ERROR / IGNORED(忽略规则命中,永不同步)/ 类型冲突目录:不动

    ops = [op for _, group in sorted(copies, key=lambda item: item[0]) for op in group]
    ops += [op for _, op in sorted(deletes, key=lambda item: item[0])]
    # 根遏制(I1):relpath 原样 join 可产 ../ 逃逸 op(根外真删/真拷)——出口全量断言,
    # 任一 op 路径越出会话根即整体拒绝(plan 纯读,拒绝即零副作用)。
    # backup 前置 op 的 src 是目标侧原文件,故 src 对左右两根的并集判定。
    for op in ops:
        if op.src is not None and not (_within(op.src, left_root) or _within(op.src, right_root)):
            raise ValueError(f"源路径越出会话根,已拒绝: {op.src}")
        if not _within(op.dst, dst_root):
            raise ValueError(f"目标路径越出会话根,已拒绝: {op.dst}")
    counts: dict[str, int] = {}
    for op in ops:
        key = f"{op.kind}:{action.mode}"
        counts[key] = counts.get(key, 0) + 1
    return SyncPlan(ops=ops, counts=counts, dst_root=dst_root, errors=walk_errors)


def _cleanup_empty_dirs(dst: str, root: str) -> None:
    """删除文件后向上清理空父目录,至会话根为止(根本身不删);
    root 未知时仅清理直接父目录一层(防御手工构造的 plan)。"""
    d = os.path.dirname(os.path.abspath(dst))
    stop = os.path.abspath(root) if root else None
    first = True
    while True:
        if stop is not None and (d == stop or not d.startswith(stop + os.sep)):
            return
        if stop is None and not first:
            return
        parent = os.path.dirname(d)
        if parent == d:
            return  # 文件系统根
        try:
            if os.listdir(d):
                return
            os.rmdir(d)
        except OSError:
            return
        d = parent
        first = False


def _exec_op(op: SyncOp, dst_root: str) -> str | None:
    """执行单个 op;成功返回 None,失败返回错误消息(不抛出)。"""
    try:
        if op.kind == "copy":
            if os.path.isdir(op.dst):
                # I2:copy2 对已存在目录会静默拷入(dst/basename 错拷)——拒绝并记 failed
                return f"目标已是目录,拒绝复制: {op.dst}"
            parent = os.path.dirname(op.dst)
            if parent:
                os.makedirs(parent, exist_ok=True)
            shutil.copy2(op.src, op.dst)
        elif op.kind == "delete":
            os.remove(op.dst)
            _cleanup_empty_dirs(op.dst, dst_root)
        else:
            return f"未知操作类型: {op.kind}"
    except Exception as e:  # noqa: BLE001 —— 畸形 plan 任何异常都按失败收集,不外溢(scanner 先例)
        return str(e) or type(e).__name__
    return None


def apply_sync(
    plan: SyncPlan,
    token: CancellationToken | None = None,
    on_progress=None,
) -> SyncResult:
    """逐 op 顺序执行预演计划:失败收集不中断;token 取消抛 CancelledError 中止。

    on_progress(已完成数, 总数, 当前 op) 在每个 op 处理后回调。
    安全裁决:backup op 失败时跳过紧随其后的对同一目标的覆盖复制(避免无备份丢失)。
    """
    total = len(plan.ops)
    done: list[SyncOp] = []
    failed: list[tuple[SyncOp, str]] = []
    armed_backup_src: str | None = None  # 失败 backup op 的 src(=覆盖 op 的 dst,原目标路径)
    for op in plan.ops:
        if token is not None:
            token.check()
        if (armed_backup_src is not None and op.kind == "copy" and op.reason != BACKUP
                and op.dst == armed_backup_src):
            failed.append((op, "前置 backup 失败,已跳过覆盖以防无备份丢失"))
            armed_backup_src = None
        else:
            err = _exec_op(op, plan.dst_root)
            if err is None:
                done.append(op)
                armed_backup_src = None
            else:
                failed.append((op, err))
                armed_backup_src = op.src if op.reason == BACKUP else None
        if on_progress is not None:
            on_progress(len(done) + len(failed), total, op)
    return SyncResult(done=done, failed=failed)
