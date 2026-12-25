"""十六进制比较引擎:分块读取 + 行级 Myers diff + 字节 span + 分组聚合(零 Qt)。

spec phase3 §3:行 = 16 字节;行 bytes 经 per-call 池 intern 走 myers 熔断 diff
(3000 上限,table/triple 同源;熔断 → 整块替换回退);尾部差异记 added/removed
与字节数;差异行内逐字节比较(短行按缺字节)得字节 span。

分块按需读取(§3 契约):HexFileReader seek+read,64KiB 块 LRU 缓存(上限 32 块,
~2MiB/文件),全文件不驻内存;mapping 构建期只记 (a_idx, b_idx) 行号,行 bytes
经 reader 按需物化——HexDiffResult 持有两侧 reader,视图用毕 close()(支持 with)。
"""
from __future__ import annotations

import os
from collections import OrderedDict
from dataclasses import dataclass, field

from .diff.myers import diff_ids
from .types import CancellationToken

ROW_BYTES = 16  # 行 = 16 字节(hex 网格一行)
_BLOCK_SIZE = 64 * 1024  # 64 KiB 块
_MAX_BLOCKS = 32  # LRU 缓存块上限(~2 MiB/文件)
_MAX_D = 3000  # 行对齐 Myers 熔断上限(engine/table 同值)


class HexFileReader:
    """seek+read 分块读取器:64KiB 块 LRU 缓存;`reads` 计物理读次数(测试侧通道)。

    读一行聚合自其所属块(块内行不重复物理读);块越大行聚合命中越多。
    结果对象持有 reader(惰性物化),用毕 close()(支持 with)。
    """

    def __init__(
        self, path: str, block_size: int = _BLOCK_SIZE, max_blocks: int = _MAX_BLOCKS
    ) -> None:
        self._f = open(path, "rb")
        self._size = os.fstat(self._f.fileno()).st_size
        self._bs = max(1, block_size)
        self._cap = max(1, max_blocks)
        self._cache: OrderedDict[int, bytes] = OrderedDict()
        self.reads = 0  # 物理读计数(LRU 命中验证侧通道)

    def size(self) -> int:
        return self._size

    def _block(self, bi: int) -> bytes:
        blk = self._cache.get(bi)
        if blk is None:
            self._f.seek(bi * self._bs)
            blk = self._f.read(self._bs)
            self.reads += 1
            self._cache[bi] = blk
            while len(self._cache) > self._cap:  # LRU 驱逐最旧块
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(bi)
        return blk

    def read_chunk(self, offset: int, length: int) -> bytes:
        """读 [offset, offset+length) ∩ [0, size);聚合自缓存块,缺块才物理读。"""
        if offset < 0 or offset >= self._size:
            raise IndexError(f"offset 越界: {offset}")
        if length <= 0:
            return b""
        end = min(offset + length, self._size)
        b0 = offset // self._bs
        b1 = (end - 1) // self._bs
        if b0 == b1:
            blk = self._block(b0)
            lo = offset - b0 * self._bs
            return blk[lo:lo + (end - offset)]
        blob = b"".join(self._block(b) for b in range(b0, b1 + 1))
        lo = offset - b0 * self._bs
        return blob[lo:lo + (end - offset)]

    def close(self) -> None:
        f = getattr(self, "_f", None)
        if f is not None and not f.closed:
            f.close()
        self._cache.clear()

    def __enter__(self) -> "HexFileReader":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def row_count(size: int) -> int:
    """文件字节数 → 行数 = ceil(size/16);size=0 → 0。"""
    return (size + ROW_BYTES - 1) // ROW_BYTES


def read_row(reader: HexFileReader, row: int) -> bytes:
    """第 row 行 bytes(16 字节,尾部短行);越界抛 IndexError。"""
    off = row * ROW_BYTES
    if row < 0 or off >= reader.size():
        raise IndexError(f"行号越界: {row}")
    return reader.read_chunk(off, min(ROW_BYTES, reader.size() - off))


class _RowIds:
    """行 bytes → 稳定 int id;语义同 myers.LineIds/table._RowIds。

    每次调用独立池(无跨调用状态泄漏);键为 bytes(16 字节行不可变可哈希,
    免 tuple 包装)。两文件同内容行 → 同 id,Myers 退化为整数序列 diff。
    """

    def __init__(self) -> None:
        self._map: dict[bytes, int] = {}

    def add(self, row: bytes) -> int:
        i = self._map.get(row)
        if i is None:
            i = len(self._map)
            self._map[row] = i
        return i


@dataclass(frozen=True)
class HexRowMapping:
    """一屏行:构建期只记两侧行号(None=填充),hunk=-1 表示不在差异内。

    a/b(行 bytes)与 a_off/b_off(行起始字节偏移)为惰性物化属性,经结果持有
    的 reader 按需读(§3 分块契约:引擎不驻留全文件)。kind ∈ same|changed|
    left_only|right_only。
    """

    a_idx: int | None
    b_idx: int | None
    hunk: int
    kind: str
    _res: "HexDiffResult | None" = field(default=None, compare=False, repr=False)

    @property
    def a(self) -> bytes | None:
        return None if self.a_idx is None else self._res.row_bytes("a", self.a_idx)

    @property
    def b(self) -> bytes | None:
        return None if self.b_idx is None else self._res.row_bytes("b", self.b_idx)

    @property
    def a_off(self) -> int | None:
        return None if self.a_idx is None else self.a_idx * ROW_BYTES

    @property
    def b_off(self) -> int | None:
        return None if self.b_idx is None else self.b_idx * ROW_BYTES


@dataclass
class HexDiffResult:
    """整段 diff 结果 + 惰性行物化(持有两侧 reader;视图用毕 close)。

    网格行数契约:total_rows == len(mapping) >= max(两文件行数)——混合删+插文件的
    网格比任一单侧都高(如 a=[A,B,C] vs b=[X,C,Y,Z] → 5 行 > max(3,4),多出的行即
    网格必需的单侧填充)。hex 视图(及一切消费方)网格行数必须取 len(mapping),
    不得用 max(两侧行数) 自算,否则行号错位。
    """

    mapping: list[HexRowMapping]
    byte_spans: dict[int, frozenset[int]]  # 屏行 → 差异字节下标(changed 行)
    tail: tuple[str, int] | None  # ("added"|"removed", 尾区字节数),仅公共尾部后一侧仍有行
    identical: bool
    same: int = 0
    changed: int = 0
    added: int = 0
    removed: int = 0
    reader_a: HexFileReader | None = None
    reader_b: HexFileReader | None = None

    @property
    def total_rows(self) -> int:
        """网格行数 = len(mapping) ≥ max(两侧行数);视图网格以此为准(见类 docstring)。"""
        return len(self.mapping)

    @property
    def diff_rows(self) -> int:
        """差异屏行数 = changed + left_only + right_only。"""
        return self.changed + self.added + self.removed

    def row_bytes(self, side: str, row: int) -> bytes:
        """视图按逻辑行号取行 bytes(§3 引擎两层接口之一)。"""
        r = self.reader_a if side == "a" else self.reader_b
        return read_row(r, row)

    def close(self) -> None:
        for r in (self.reader_a, self.reader_b):
            if r is not None:
                r.close()

    def __enter__(self) -> "HexDiffResult":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def _diff_bytes(ba: bytes, bb: bytes) -> frozenset[int]:
    """行内逐字节比较(短行按缺字节处理)→ 差异字节下标集合。"""
    if ba == bb:
        return frozenset()
    n = max(len(ba), len(bb))
    return frozenset(
        i for i in range(n)
        if (ba[i] if i < len(ba) else None) != (bb[i] if i < len(bb) else None)
    )


def _read_ids(
    reader: HexFileReader, n: int, pool: _RowIds, token: CancellationToken | None
) -> list[int]:
    """逐行读块 intern 为 id 序列(每 4096 行 = 64KiB 查一次取消)。"""
    ids: list[int] = []
    for i in range(n):
        ids.append(pool.add(read_row(reader, i)))
        if token is not None and i % 4096 == 0:
            token.check()
    return ids


def diff_hex(
    a_path: str,
    b_path: str,
    max_d: int = _MAX_D,
    token: CancellationToken | None = None,
) -> HexDiffResult:
    """两文件十六进制行级 diff(spec phase3 §3)。

    熔断(D > max_d)→ 整块替换回退(-全 a 行/+全 b 行,配对段按字节判
    changed/same,余量单侧)。返回的 HexDiffResult 持有两侧已打开的 reader
    (惰性物化行 bytes),调用方用毕 close();reader 打开失败或后续异常均
    确定性关闭已打开者(构造在 try 内,非等 GC)。
    """
    if token is not None:
        token.check()
    ra: HexFileReader | None = None
    rb: HexFileReader | None = None
    try:
        ra = HexFileReader(a_path)
        rb = HexFileReader(b_path)
        pool = _RowIds()
        ai = _read_ids(ra, row_count(ra.size()), pool, token)
        bi = _read_ids(rb, row_count(rb.size()), pool, token)
        runs = diff_ids(ai, bi, max_d, token)
        if runs is None:  # D 熔断:整块替换回退(engine/table 同源)
            runs = []
            if ai:
                runs.append(("-", len(ai)))
            if bi:
                runs.append(("+", len(bi)))
        return _build(ra, rb, runs)
    except BaseException:
        if ra is not None:
            ra.close()
        if rb is not None:
            rb.close()
        raise


def _build(ra: HexFileReader, rb: HexFileReader, runs: list[tuple[str, int]]) -> HexDiffResult:
    """段计数流展开(table._align_row 同型:双指针逐行推进)+ 字节级分类。"""
    res = HexDiffResult(mapping=[], byte_spans={}, tail=None, identical=False)
    res.reader_a, res.reader_b = ra, rb  # 结果持有 reader,行 bytes 惰性物化

    def row(a_idx: int | None, b_idx: int | None, hunk: int, kind: str) -> HexRowMapping:
        return HexRowMapping(a_idx, b_idx, hunk, kind, res)

    ops = [op for op, _n in runs for _ in range(_n)]  # 段计数展开为逐行 op 流
    ia = ib = i = 0
    hunk = -1  # 首个混合区 ++ 后为 0(引擎 build_mapping 同:hunk 序号 0 起,-1 不在差异内)
    n = len(ops)
    while i < n:
        if ops[i] == "=":  # id 相同 ⇒ bytes 相同,无需读行
            res.mapping.append(row(ia, ib, -1, "same"))
            res.same += 1
            ia, ib, i = ia + 1, ib + 1, i + 1
            continue
        # 连续 -/+ 混合块:配对段按字节判 changed/same,余量单侧
        j = i
        minus = plus = 0
        while j < n and ops[j] in "-+":
            minus += ops[j] == "-"
            plus += ops[j] == "+"
            j += 1
        hunk += 1  # 新差异区(引擎 build_hunks 同语义:连续非等号区一个 hunk)
        while minus and plus:
            sp = _diff_bytes(read_row(ra, ia), read_row(rb, ib))
            kind = "changed" if sp else "same"
            idx = len(res.mapping)
            res.mapping.append(row(ia, ib, hunk if sp else -1, kind))
            if sp:
                res.byte_spans[idx] = sp
                res.changed += 1
            else:
                res.same += 1
            ia, ib, minus, plus = ia + 1, ib + 1, minus - 1, plus - 1
        while minus:  # 无可配插行 → 纯删除
            res.mapping.append(row(ia, None, hunk, "left_only"))
            res.removed += 1
            ia, minus = ia + 1, minus - 1
        while plus:  # 剩余插行 → 纯新增
            res.mapping.append(row(None, ib, hunk, "right_only"))
            res.added += 1
            ib, plus = ib + 1, plus - 1
        i = j

    res.identical = res.changed + res.added + res.removed == 0
    # 尾部差异:映射末尾连续单侧区 = 一侧越过公共尾部(spec phase3 §3)
    if res.mapping:
        last = res.mapping[-1].kind
        if last in ("left_only", "right_only"):
            cnt = 0
            for m in reversed(res.mapping):
                if m.kind != last:
                    break
                cnt += 1
            if last == "right_only":
                nbytes = rb.size() - (ib - cnt) * ROW_BYTES
                res.tail = ("added", nbytes)
            else:
                nbytes = ra.size() - (ia - cnt) * ROW_BYTES
                res.tail = ("removed", nbytes)
    return res


def group_spans(spans: frozenset[int], group: int) -> frozenset[int]:
    """字节下标 → 分组起点下标聚合(组内任一字节异 → 组标差异)。"""
    if group <= 1:
        return spans
    return frozenset((s // group) * group for s in spans)


def format_c_array(data: bytes) -> str:
    """bytes → C 数组片段("0x41, 0x42");空 → ""。"""
    return ", ".join(f"0x{b:02X}" for b in data)
