"""Myers O(ND) diff:整数 id 序列 + 公共前后缀裁剪 + D 熔断(spec §4.1)。"""
from __future__ import annotations

from typing import Sequence

from ..types import CancellationToken


class LineIds:
    """行文本 → 稳定 int id;比较退化为整数(spec §4.1 关键移植决策)。"""

    def __init__(self) -> None:
        self._map: dict[str, int] = {}
        self.ids: list[int] = []

    def add(self, line: str) -> int:
        i = self._map.get(line)
        if i is None:
            i = len(self._map)
            self._map[line] = i
        return i


def diff_ids(
    a: Sequence[int],
    b: Sequence[int],
    max_d: int = -1,
    token: CancellationToken | None = None,
) -> list[tuple[str, int]] | None:
    n, m = len(a), len(b)
    if n == 0 and m == 0:
        return []

    # 公共前后缀裁剪
    pre = 0
    while pre < n and pre < m and a[pre] == b[pre]:
        pre += 1
    suf = 0
    while suf < (n - pre) and suf < (m - pre) and a[n - 1 - suf] == b[m - 1 - suf]:
        suf += 1

    ca, cb = a[pre:n - suf], b[pre:m - suf]
    cn, cm = len(ca), len(cb)
    if cn == 0 or cm == 0:
        runs: list[tuple[str, int]] = []
        if pre:
            runs.append(("=", pre))
        if cn:
            runs.append(("-", cn))
        if cm:
            runs.append(("+", cm))
        if suf:
            runs.append(("=", suf))
        return _merge(runs)

    limit = cn + cm if max_d < 0 else min(max_d, cn + cm)
    v = {1: 0, -1: 0}
    trace: list[dict[int, int]] = []
    found = False
    d_final = 0
    for d in range(limit + 1):
        if token is not None and d % 64 == 0:
            token.check()
        trace.append(dict(v))
        for k in range(-d, d + 1, 2):
            if k == -d or (k != d and v.get(k - 1, 0) < v.get(k + 1, 0)):
                x = v[k + 1]
            else:
                x = v[k - 1] + 1
            y = x - k
            while x < cn and y < cm and y >= 0 and ca[x] == cb[y]:
                x += 1
                y += 1
            v[k] = x
            if x >= cn and y >= cm:
                found = True
                d_final = d
                break
        if found:
            break
    if not found:
        return None  # D 熔断:调用方回退为整块替换

    # 回溯编辑脚本(倒序收集单步,再合并)
    steps: list[tuple[str, int]] = []  # ('-'|'+'|'=', 单条计数), 倒序
    px, py = cn, cm
    for d in range(d_final, 0, -1):
        vd = trace[d]
        k = px - py
        if k == -d or (k != d and vd.get(k - 1, 0) < vd.get(k + 1, 0)):
            pk = k + 1  # 来自 y+1:插入 b[py-1]
        else:
            pk = k - 1  # 来自 x+1:删除 a[px-1]
        pxx = vd[pk]
        pyy = pxx - pk
        if pk == k - 1:
            mx, my = pxx + 1, pyy
            op = "-"
        else:
            mx, my = pxx, pyy + 1
            op = "+"
        # steps 整体倒序收集:段内时序为 编辑步→蛇行,故此处先记蛇行后记编辑步,
        # reversed 后即恢复正确时序(此前先记编辑步会产生时序颠倒的坏脚本)
        diag = px - mx
        if diag > 0:
            steps.append(("=", diag))
        steps.append((op, 1))
        px, py = pxx, pyy
    if px > 0 and py > 0:
        steps.append(("=", min(px, py)))
    # 裁剪掉的公共前后缀回填(与上方平凡路径一致,保证 runs 覆盖全部行)
    runs: list[tuple[str, int]] = []
    if pre:
        runs.append(("=", pre))
    runs.extend(reversed(steps))
    if suf:
        runs.append(("=", suf))
    return _merge(runs)


def _merge(runs: list[tuple[str, int]]) -> list[tuple[str, int]]:
    out: list[list] = []
    for k, c in runs:
        if c <= 0:
            continue
        if out and out[-1][0] == k:
            out[-1][1] += c
        else:
            out.append([k, c])
    return [(k, c) for k, c in out]
