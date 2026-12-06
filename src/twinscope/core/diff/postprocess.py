"""Diff 后处理:移动块检测 + 相似行配对(四期 Task 1,纯函数、零 Qt、不改 hunk 结构)。

关键简化裁决:moved/pairs 仅作为渲染标记随 TextDiffResult 走,不改变 hunk 结构与
行对齐(build_mapping 产物原样);「相似行按 changed 渲染」由渲染层依据 pairs 判定。
"""
from __future__ import annotations

from difflib import SequenceMatcher

from ..types import RowMapping

# O(n²) 防护:pair_similar 在单个替换块内做左行×右行的全对比,行数超过此上限的
# 块整块跳过(返回空配对),避免数千行的替换块导致秒级冻结。
_MAX_REPLACE_BLOCK = 2000


def _changed_groups(mapping: list[RowMapping]) -> list[list[RowMapping]]:
    """mapping 按「连续且同 hunk 序号(≥0)」切段;-1(差异外)行是天然分隔。"""
    groups: list[list[RowMapping]] = []
    cur: list[RowMapping] = []
    cur_h = -2  # 不同于任何合法 hunk 序号的哨兵
    for m in mapping:
        if m.hunk >= 0 and m.hunk == cur_h:
            cur.append(m)
            continue
        if cur:
            groups.append(cur)
            cur = []
        if m.hunk >= 0:
            cur_h = m.hunk
            cur = [m]
        else:
            cur_h = -2
    if cur:
        groups.append(cur)
    return groups


def _side_runs(group: list[RowMapping]) -> list[tuple[bool, list[int]]]:
    """hunk 行组内的连续单侧行段:[(is_left, 行号列)]。

    left/right 均非 None 的配对行、异常的均 None 行都会终止当前段(段必须连续)。
    """
    runs: list[tuple[bool, list[int]]] = []
    cur_is_left: bool | None = None
    cur: list[int] = []
    for m in group:
        if m.left is not None and m.right is None:
            k, lineno = True, m.left
        elif m.left is None and m.right is not None:
            k, lineno = False, m.right
        else:
            k, lineno = None, 0
        if k != cur_is_left:
            if cur_is_left is not None and cur:
                runs.append((cur_is_left, cur))
            cur_is_left, cur = k, []
        if k is not None:
            cur.append(lineno)
    if cur_is_left is not None and cur:
        runs.append((cur_is_left, cur))
    return runs


def move_pairs(
    mapping: list[RowMapping],
    get_line,
) -> list[tuple[list[int], list[int]]]:
    """移动段配对:对 hunk 序列的连续删除段/新增段做行内容序列完全相等贪心配对。

    每个新增段至多被消费一次;按删除段出现顺序先到先配。返回 [(左段行号, 右段行号)]。
    """
    dels: list[list[int]] = []
    ins: list[list[int]] = []
    for group in _changed_groups(mapping):
        for is_left, linos in _side_runs(group):
            (dels if is_left else ins).append(linos)
    ins_texts = [[get_line(False, i) for i in s] for s in ins]
    used = [False] * len(ins)
    out: list[tuple[list[int], list[int]]] = []
    for d in dels:
        dt = [get_line(True, i) for i in d]
        for j, it in enumerate(ins_texts):
            if used[j]:
                continue
            if it == dt:
                used[j] = True
                out.append((d, ins[j]))
                break
    return out


def detect_moves(mapping: list[RowMapping], get_line) -> set[int]:
    """移动块标记:配对段的行号(双侧:左域+右域)进集合。

    纯后处理,不改 hunk 结构;kind=changed(hunk≥0)行之外不参与。
    """
    marked: set[int] = set()
    for d, s in move_pairs(mapping, get_line):
        marked.update(d)
        marked.update(s)
    return marked


def moved_left(mapping: list[RowMapping], get_line) -> frozenset[int]:
    """移动块标记(左域行号):供引擎结果字段使用。

    detect_moves 的双侧集合无法区分行号域(左右行号可能数值碰撞,如左 'B' 的行号
    恰等于右侧移动 'A' 的行号),故引擎取左域时须由配对结果精确分离,而非集合求交。
    """
    marked: set[int] = set()
    for d, _s in move_pairs(mapping, get_line):
        marked.update(d)
    return frozenset(marked)


def pair_similar(
    mapping: list[RowMapping],
    get_line,
    threshold: float = 0.5,
) -> dict[int, int]:
    """相似行配对:替换块(hunk≥0 的连续行组)内 左行号→右行号,1:1 贪心。

    相似度 = SequenceMatcher.ratio ≥ threshold(含边界);快速拒绝用 ratio 的精确上界
    2·lo/(lo+hi) < threshold(评审修正:长度比 <0.5 并非可靠上界——hi>2·lo 时 ratio
    仍可达 2/3,存在漏配区 [threshold, 2/3));未配对行不在 dict。块内候选含位置配对行
    与填充行。纯后处理,不改 hunk 结构。
    """
    pairs: dict[int, int] = {}
    for group in _changed_groups(mapping):
        lefts = [m.left for m in group if m.left is not None]
        rights = [m.right for m in group if m.right is not None]
        if not lefts or not rights:
            continue
        if max(len(lefts), len(rights)) > _MAX_REPLACE_BLOCK:
            continue  # O(n²) 防护:超大替换块整块跳过配对
        used: set[int] = set()
        for li in lefts:
            a = get_line(True, li)
            best_ri: int | None = None
            best_r = 0.0
            for ri in rights:
                if ri in used:
                    continue
                b = get_line(False, ri)
                lo, hi = sorted((len(a), len(b)))
                # 快速拒绝:ratio = 2M/(lo+hi) 且 M≤lo ⇒ ratio ≤ 2·lo/(lo+hi);
                # 上界低于阈值则必不配对(精确上界,无漏配区),省去 O(len²) 比较
                if hi == 0 or 2 * lo / (lo + hi) < threshold:
                    continue
                r = SequenceMatcher(None, a, b).ratio()
                if r >= threshold and (best_ri is None or r > best_r):
                    best_ri, best_r = ri, r
            if best_ri is not None:
                pairs[li] = best_ri
                used.add(best_ri)
    return pairs
