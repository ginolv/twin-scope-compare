"""DiffEngine:行 id 序列 diff → hunks → 填充行映射(spec §4.1,对齐 C++ DiffEngine.h)。"""
from __future__ import annotations

from ..types import (
    CancellationToken,
    DiffOptions,
    Hunk,
    RowMapping,
    TextDiffResult,
)
from ..text.linesplit import split_lines
from ..rules.ruleset import RuleSet
from .myers import LineIds, diff_ids
from .postprocess import moved_left, pair_similar


def build_hunks(runs: list[tuple[str, int]]) -> list[Hunk]:
    hunks: list[Hunk] = []
    ai = bi = 0
    i = 0
    while i < len(runs):
        kind, cnt = runs[i]
        if kind == "=":
            ai += cnt
            bi += cnt
            i += 1
            continue
        a0, b0 = ai, bi
        while i < len(runs) and runs[i][0] != "=":
            kind2, cnt2 = runs[i]
            if kind2 == "-":
                ai += cnt2
            else:
                bi += cnt2
            i += 1
        hunks.append(Hunk(a0, ai, b0, bi))
    return hunks


def build_mapping(
    hunks: list[Hunk],
    left_len: int,
    right_len: int,
    ignored: list[Hunk] = (),
) -> list[RowMapping]:
    """填充行对齐:替换区按序配对,余量单侧填充;总屏行数 = len(mapping)。

    ignored(被空行规则过滤的 hunk)生成 hunk=-1 的中性行并推进游标,
    保证其后的等号区不会错位配对。
    """
    mapping: list[RowMapping] = []
    ai = bi = 0
    hi = ig = 0

    def emit(h: Hunk, idx: int) -> None:
        nonlocal ai, bi
        while ai < h.a_start and bi < h.b_start:
            mapping.append(RowMapping(ai, bi, -1))
            ai += 1
            bi += 1
        ad, bd = h.a_end - h.a_start, h.b_end - h.b_start
        pair = min(ad, bd)
        for k in range(pair):
            mapping.append(RowMapping(h.a_start + k, h.b_start + k, idx))
        for k in range(pair, ad):
            mapping.append(RowMapping(h.a_start + k, None, idx))
        for k in range(pair, bd):
            mapping.append(RowMapping(None, h.b_start + k, idx))
        ai, bi = h.a_end, h.b_end

    while hi < len(hunks) or ig < len(ignored):
        take_ignored = hi >= len(hunks) or (
            ig < len(ignored) and ignored[ig].a_start <= hunks[hi].a_start
        )
        if take_ignored:
            emit(ignored[ig], -1)
            ig += 1
        else:
            emit(hunks[hi], hi)
            hi += 1

    while ai < left_len and bi < right_len:
        mapping.append(RowMapping(ai, bi, -1))
        ai += 1
        bi += 1
    while ai < left_len:
        mapping.append(RowMapping(ai, None, -1))
        ai += 1
    while bi < right_len:
        mapping.append(RowMapping(None, bi, -1))
        bi += 1
    return mapping


def _all_blank(h: Hunk, la: list[str], rb: list[str]) -> bool:
    return (
        all(not la[i].strip() for i in range(h.a_start, h.a_end))
        and all(not rb[i].strip() for i in range(h.b_start, h.b_end))
    )


def compare(
    left_text: str,
    right_text: str,
    rules: RuleSet,
    opt: DiffOptions | None = None,
    token: CancellationToken | None = None,
    *,
    detect_moves: bool = False,
    similar_pairs: bool = False,
) -> TextDiffResult:
    opt = opt or DiffOptions()
    if token is not None:
        token.check()

    la = split_lines(left_text)
    rb = split_lines(right_text)

    norm_l = [rules.normalize_line(x) for x in la]
    if token is not None:
        token.check()
    norm_r = [rules.normalize_line(x) for x in rb]
    if token is not None:
        token.check()

    pool = LineIds()
    li = [pool.add(s) for s in norm_l]
    ri = [pool.add(s) for s in norm_r]

    if li == ri:
        mapping = [RowMapping(i, i, -1) for i in range(len(la))]
        return TextDiffResult(
            left_lines=la, right_lines=rb, hunks=[], mapping=mapping,
            identical=True, same_lines=len(la), diff_lines=0,
        )

    limit = opt.max_edit_distance if opt.max_edit_distance >= 0 else 3000
    # -1(自适应)映射为有限熔断上限:防 O(D²) trace 内存爆炸与外层 D 循环秒级冻结,
    # 3000 已覆盖绝大多数真实差异(Task 7 评审决议,终评审收紧 10000 → 3000)
    runs = diff_ids(li, ri, limit, token)
    if runs is None:  # 熔断:整块替换(spec §4.1)
        runs = []
        if li:
            runs.append(("-", len(li)))
        if ri:
            runs.append(("+", len(ri)))

    hunks = build_hunks(runs)
    kept: list[Hunk] = []
    ignored: list[Hunk] = []
    if rules.should_ignore_blank_lines:
        for h in hunks:
            (ignored if _all_blank(h, la, rb) else kept).append(h)
    else:
        kept = hunks

    mapping = build_mapping(kept, len(la), len(rb), ignored)
    same = sum(
        1 for m in mapping
        if m.left is not None and m.right is not None and m.hunk == -1
    )
    diff = sum((h.a_end - h.a_start) + (h.b_end - h.b_start) for h in kept)

    # 后处理开关:False=零调用 no-op(identical 快速路径同样依赖字段默认值为空)
    moved: frozenset[int] = frozenset()
    pairs: dict[int, int] = {}
    if detect_moves or similar_pairs:
        def get_line(is_left: bool, i: int) -> str:
            return la[i] if is_left else rb[i]

        if detect_moves:
            moved = moved_left(mapping, get_line)
        if similar_pairs:
            pairs = pair_similar(mapping, get_line)

    return TextDiffResult(
        left_lines=la, right_lines=rb, hunks=kept, mapping=mapping,
        identical=False, same_lines=same, diff_lines=diff,
        moved=moved, pairs=pairs,
    )
