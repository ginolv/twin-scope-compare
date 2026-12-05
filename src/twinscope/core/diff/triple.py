"""三方 diff:以 a(左栏基准)为锚,b/c 各自对 a 做 Myers,统一行对齐(phase1c §3)。

对齐算法:两次独立 Myers(b-vs-a、c-vs-a,复用 myers.py 行 id 压缩与 D 熔断)后,
按 base 行号归并——每个屏行要么锚定一个 base 行(三栏同框),要么是 b/c(或双栏
同锚)的插入行,其余栏为填充行;双栏同锚插入逐行配对,b 先占行,顺序确定。
hunks_b/hunks_c 沿用既有 Hunk(a0,a1,b0,b1) 半开区间约定,下标为原文行号
(a=base,b=中栏;c-vs-a 同理,c=右栏)。行内差异 span 由视图层按配对行现算
(inline.inline_spans),本层不产出。ignore_blank_lines 在三方对齐下无中性行语义,
本层不支持(与现行会话默认规则一致,该开关不启用)。
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..rules.ruleset import RuleSet
from ..text.linesplit import split_lines
from ..types import CancellationToken, DiffOptions, Hunk
from .engine import build_hunks
from .myers import LineIds, diff_ids

_DEFAULT_MAX_D = 3000  # 与单方引擎一致(Task 7 评审决议,终评审收紧 10000 → 3000)


@dataclass(frozen=True)
class TripleRow:
    """对齐后的一屏行:base/b/c 为各栏原文行号,None 表示该栏填充行(无本栏内容)。

    hunk_b/hunk_c:该屏行落在 b-vs-a / c-vs-a 差异内的 hunk 序号;-1 表示与基准
    无差异(填充行与插入行按归属 hunk 记号,是视图染色的依据)。
    """

    base: int | None
    b: int | None
    c: int | None
    hunk_b: int = -1
    hunk_c: int = -1


@dataclass(frozen=True)
class TripleNav:
    """差异导航目标:row 为对齐屏行号;pane ∈ {"b","c"};hunk 为该栏 hunk 序号。"""

    row: int
    pane: str
    hunk: int


@dataclass
class TripleDiffResult:
    base_lines: list[str]  # a 原文(左栏,基准)
    b_lines: list[str]  # 中栏原文
    c_lines: list[str]  # 右栏原文
    rows: list[TripleRow]
    hunks_b: list[Hunk]  # b-vs-a(a=base 原文行号,b=中栏原文行号)
    hunks_c: list[Hunk]  # c-vs-a(a=base 原文行号,c=右栏原文行号)
    nav: list[TripleNav] = field(default_factory=list)  # 按 row 升序;同 row b 先于 c
    identical: bool = False
    b_diff_lines: int = 0  # 中栏与基准不同的屏行数(改/增/删填充)
    c_diff_lines: int = 0

    @property
    def total_rows(self) -> int:
        return len(self.rows)


def _side_align(
    hunks: list[Hunk], base_len: int
) -> tuple[list[tuple[int | None, int]], list[list[tuple[int, int]]]]:
    """单侧对 base 的行定位。

    aligned[i]=(对侧行号或 None, hunk 序号):base 行 i 的本栏落点,删除(填充)时
    行号为 None 但 hunk 号保留;ins[i]=锚在 base 行 i 之前的对侧插入行
    [(行号, hunk 序号)](替换块对侧余量亦按插入计,锚在已配对 base 行之后),
    i ∈ [0, base_len]。
    """
    aligned: list[tuple[int | None, int]] = [(None, -1)] * base_len
    ins: list[list[tuple[int, int]]] = [[] for _ in range(base_len + 1)]
    ai = bi = 0
    for hi, h in enumerate(hunks):
        while ai < h.a_start:
            aligned[ai] = (bi, -1)
            ai += 1
            bi += 1
        pair = min(h.a_end - h.a_start, h.b_end - h.b_start)
        for k in range(pair):
            aligned[h.a_start + k] = (h.b_start + k, hi)
        for k in range(h.a_start + pair, h.a_end):
            aligned[k] = (None, hi)  # base 行在该侧被删 → 本栏填充
        if h.b_end > h.b_start + pair:
            ins[h.a_start + pair].extend(
                (r, hi) for r in range(h.b_start + pair, h.b_end)
            )
        ai, bi = h.a_end, h.b_end
    while ai < base_len:
        aligned[ai] = (bi, -1)
        ai += 1
        bi += 1
    return aligned, ins


def _hunks(
    a: list[int], b: list[int], limit: int, token: CancellationToken | None
) -> list[Hunk]:
    runs = diff_ids(a, b, limit, token)
    if runs is None:  # D 熔断:仅触发侧回退为整块替换(spec §4.1)
        runs = []
        if a:
            runs.append(("-", len(a)))
        if b:
            runs.append(("+", len(b)))
    return build_hunks(runs)


def diff_triple(
    a_text: str,
    b_text: str,
    c_text: str,
    rules: RuleSet | None = None,
    opt: DiffOptions | None = None,
    token: CancellationToken | None = None,
) -> TripleDiffResult:
    """三方行对齐:a=左栏基准,b=中栏,c=右栏(左 a / 中 b / 右 c)。

    rules 仅用于 diff 判定归一化(与单方引擎一致),展示仍用原文;None = 原样比较。
    """
    opt = opt or DiffOptions()
    if token is not None:
        token.check()

    la = split_lines(a_text)
    lb = split_lines(b_text)
    lc = split_lines(c_text)
    norm = rules.normalize_line if rules is not None else (lambda s: s)
    if token is not None:
        token.check()
    na = [norm(x) for x in la]
    nb = [norm(x) for x in lb]
    nc = [norm(x) for x in lc]
    if token is not None:
        token.check()

    pool = LineIds()  # base∪b∪c 共享去重池:同文本 → 同 id
    ia = [pool.add(s) for s in na]
    ib = [pool.add(s) for s in nb]
    ic = [pool.add(s) for s in nc]

    if ib == ia and ic == ia:  # 快路径:两侧判等 → 无差异
        return TripleDiffResult(
            base_lines=la, b_lines=lb, c_lines=lc,
            rows=[TripleRow(i, i, i) for i in range(len(la))],
            hunks_b=[], hunks_c=[], nav=[],
            identical=True, b_diff_lines=0, c_diff_lines=0,
        )

    limit = opt.max_edit_distance if opt.max_edit_distance >= 0 else _DEFAULT_MAX_D
    hunks_b = _hunks(ia, ib, limit, token)
    if token is not None:
        token.check()
    hunks_c = _hunks(ia, ic, limit, token)

    aligned_b, ins_b = _side_align(hunks_b, len(la))
    aligned_c, ins_c = _side_align(hunks_c, len(la))

    rows: list[TripleRow] = []
    first_row_b: dict[int, int] = {}
    first_row_c: dict[int, int] = {}
    b_diff = c_diff = 0

    def emit(row: TripleRow) -> None:
        nonlocal b_diff, c_diff
        rows.append(row)
        if row.hunk_b >= 0:
            b_diff += 1
            first_row_b.setdefault(row.hunk_b, len(rows) - 1)
        if row.hunk_c >= 0:
            c_diff += 1
            first_row_c.setdefault(row.hunk_c, len(rows) - 1)

    for i in range(len(la) + 1):
        ib_rows, ic_rows = ins_b[i], ins_c[i]
        for k in range(max(len(ib_rows), len(ic_rows))):
            br, hb = ib_rows[k] if k < len(ib_rows) else (None, -1)
            cr, hc = ic_rows[k] if k < len(ic_rows) else (None, -1)
            emit(TripleRow(None, br, cr, hb, hc))
        if i == len(la):
            break
        br, hb = aligned_b[i]
        cr, hc = aligned_c[i]
        emit(TripleRow(i, br, cr, hb, hc))

    nav = sorted(
        [TripleNav(r, "b", h) for h, r in first_row_b.items()]
        + [TripleNav(r, "c", h) for h, r in first_row_c.items()],
        key=lambda t: (t.row, 0 if t.pane == "b" else 1),
    )
    return TripleDiffResult(
        base_lines=la, b_lines=lb, c_lines=lc, rows=rows,
        hunks_b=hunks_b, hunks_c=hunks_c, nav=nav,
        identical=False, b_diff_lines=b_diff, c_diff_lines=c_diff,
    )
