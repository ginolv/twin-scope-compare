"""core/hexdiff 十六进制引擎矩阵:分块读取/LRU/行级 myers/字节 span/分组聚合。

phase3 task-1 验收矩阵 12 例;不 mock reader,走真实 HexFileReader。
"""
import random

import pytest

from twinscope.core import hexdiff as hx
from twinscope.core.hexdiff import (
    HexFileReader,
    diff_hex,
    format_c_array,
    group_spans,
    read_row,
    row_count,
)
from twinscope.core.types import CancellationToken, CancelledError


def _mkfile(tmp_path, name, data: bytes) -> str:
    p = tmp_path / name
    p.write_bytes(data)
    return str(p)


# ---- ① 相同小文件 ----

def test_identical_small_files(tmp_path):
    data = bytes(range(32))
    a = _mkfile(tmp_path, "a.bin", data)
    b = _mkfile(tmp_path, "b.bin", data)
    r = diff_hex(a, b)
    try:
        assert r.identical and r.diff_rows == 0 and r.tail is None
        assert r.total_rows == 2
        assert [m.kind for m in r.mapping] == ["same", "same"]
        assert all(m.hunk == -1 for m in r.mapping)
        assert r.byte_spans == {}
        # 惰性物化:结果持有 reader,行 bytes 按需可读
        assert r.mapping[0].a == data[:16] and r.mapping[0].b == data[:16]
        assert (r.mapping[0].a_off, r.mapping[0].b_off) == (0, 0)
        assert r.mapping[1].a_off == 16
    finally:
        r.close()


def test_identical_empty_files(tmp_path):
    e1 = _mkfile(tmp_path, "e1.bin", b"")
    e2 = _mkfile(tmp_path, "e2.bin", b"")
    r = diff_hex(e1, e2)
    try:
        assert r.identical and r.total_rows == 0 and r.tail is None
    finally:
        r.close()


# ---- ② 单字节差异 ----

def test_single_byte_diff_byte_spans(tmp_path):
    a = _mkfile(tmp_path, "a.bin", bytes(range(16)))
    d = bytearray(bytes(range(16)))
    d[4] ^= 0xFF
    b = _mkfile(tmp_path, "b.bin", bytes(d))
    r = diff_hex(a, b)
    try:
        assert [m.kind for m in r.mapping] == ["changed"]
        assert r.mapping[0].hunk == 0
        assert r.byte_spans == {0: frozenset({4})}
        assert r.diff_rows == 1 and not r.identical and r.tail is None
        assert r.mapping[0].a == bytes(range(16))
    finally:
        r.close()


def test_single_byte_diff_mid_file_row_and_hunk(tmp_path):
    data = bytes(range(32))
    a = _mkfile(tmp_path, "a.bin", data)
    d = bytearray(data)
    d[20] ^= 0x01  # 第 1 行第 4 字节
    b = _mkfile(tmp_path, "b.bin", bytes(d))
    r = diff_hex(a, b)
    try:
        assert [m.kind for m in r.mapping] == ["same", "changed"]
        assert [m.hunk for m in r.mapping] == [-1, 0]
        assert r.byte_spans == {1: frozenset({4})}
    finally:
        r.close()


# ---- ③④ 尾部追加/截断 ----

def test_tail_append(tmp_path):
    a = _mkfile(tmp_path, "a.bin", bytes(range(16)))
    b = _mkfile(tmp_path, "b.bin", bytes(range(16)) + b"\xAB" * 10)
    r = diff_hex(a, b)
    try:
        assert [m.kind for m in r.mapping] == ["same", "right_only"]
        assert r.total_rows == 2
        assert r.tail == ("added", 10)
        assert (r.mapping[1].a_idx if hasattr(r.mapping[1], "a_idx") else None) is None
        assert r.mapping[1].a_off is None and r.mapping[1].b_off == 16
        assert r.mapping[1].b == b"\xAB" * 10  # 尾部短行
        assert r.diff_rows == 1
    finally:
        r.close()


def test_tail_truncate(tmp_path):
    a = _mkfile(tmp_path, "a.bin", bytes(range(16)) + b"\xAB" * 10)
    b = _mkfile(tmp_path, "b.bin", bytes(range(16)))
    r = diff_hex(a, b)
    try:
        assert [m.kind for m in r.mapping] == ["same", "left_only"]
        assert r.tail == ("removed", 10)
        assert r.mapping[1].b_off is None and r.mapping[1].a_off == 16
    finally:
        r.close()


# ---- ⑤ 中段删除(非尾部):changed/left_only 组合,无 tail ----

def test_mid_deletion_changed_and_left_only_no_tail(tmp_path):
    rows = [bytes([i]) * 16 for i in range(1, 6)]  # 5 行互异
    a = _mkfile(tmp_path, "a.bin", b"".join(rows))
    b = _mkfile(tmp_path, "b.bin", rows[0] + b"\xEE" * 16 + rows[3] + rows[4])
    r = diff_hex(a, b)
    try:
        assert [m.kind for m in r.mapping] == ["same", "changed", "left_only", "same", "same"]
        assert [m.hunk for m in r.mapping] == [-1, 0, 0, -1, -1]
        assert r.tail is None
        assert r.total_rows == 5
        assert r.byte_spans == {1: frozenset(range(16))}
        assert r.mapping[1].a == rows[1] and r.mapping[1].b == b"\xEE" * 16
    finally:
        r.close()


def test_mid_insertion_right_only_no_tail(tmp_path):
    rows = [bytes([i]) * 16 for i in range(1, 6)]
    a = _mkfile(tmp_path, "a.bin", b"".join(rows))
    b = _mkfile(tmp_path, "b.bin", rows[0] + b"\xEE" * 16 + rows[1] + rows[2] + rows[3] + rows[4])
    r = diff_hex(a, b)
    try:
        assert [m.kind for m in r.mapping] == ["same", "right_only", "same", "same", "same", "same"]
        assert r.tail is None  # 插入在中段,两侧行数差后续被等号区消化
        assert r.total_rows == 6
    finally:
        r.close()


# ---- ⑥ 大熔断:整块替换回退 ----

def test_cutoff_fallback_conserves_rows(tmp_path):
    rnd = random.Random(42)
    a = _mkfile(tmp_path, "a.bin", rnd.randbytes(16 * 40000))
    b = _mkfile(tmp_path, "b.bin", rnd.randbytes(16 * 40000))
    r = diff_hex(a, b)  # max_d 默认 3000 → 熔断
    try:
        assert r.total_rows == 40000
        assert len(r.mapping) == 40000
        # 行数守恒:两侧行号各覆盖 0..n-1 恰一次(升序)
        a_rows = [m.a_idx for m in r.mapping if m.a_idx is not None]
        b_rows = [m.b_idx for m in r.mapping if m.b_idx is not None]
        assert a_rows == list(range(40000))
        assert b_rows == list(range(40000))
        assert r.tail is None
        assert all(m.kind in ("changed", "same") for m in r.mapping)
        kinds = [m.kind for m in r.mapping]
        assert kinds.count("changed") > 39000  # 随机数据几乎全变更
    finally:
        r.close()


# ---- ⑦ row_count / read_row 尾部短行 ----

def test_row_count_and_read_row_short_tail(tmp_path):
    data = bytes(range(20))
    p = _mkfile(tmp_path, "a.bin", data)
    r = HexFileReader(p)
    try:
        assert r.size() == 20
        assert row_count(r.size()) == 2
        assert read_row(r, 0) == data[:16]
        assert read_row(r, 1) == data[16:]  # 4 字节短行
        with pytest.raises(IndexError):
            read_row(r, 2)
        with pytest.raises(IndexError):
            read_row(r, -1)
    finally:
        r.close()
    assert row_count(0) == 0
    assert row_count(1) == 1
    assert row_count(16) == 1
    assert row_count(17) == 2


# ---- ⑧ HexFileReader LRU(物理读计数侧通道) ----

def test_reader_lru_hit_same_block(tmp_path):
    data = bytes(range(256))
    p = _mkfile(tmp_path, "a.bin", data)
    r = HexFileReader(p)
    try:
        assert r.size() == 256
        c1 = r.read_chunk(0, 16)
        assert r.reads == 1  # 物理读一次
        c2 = r.read_chunk(0, 16)
        assert r.reads == 1 and c2 == c1  # 同 offset 二次读命中缓存
        assert r.read_chunk(16, 16) == data[16:32]
        assert r.reads == 1  # 同块内行读聚合,不重复物理读
        assert r.read_chunk(100, 8) == data[100:108]
        assert r.reads == 1  # 256 字节 < 64KiB:单块文件恒 1 次物理读
    finally:
        r.close()


def test_reader_lru_block_boundary_and_eviction(tmp_path):
    data = bytes(range(64))
    p = _mkfile(tmp_path, "a.bin", data)
    r = HexFileReader(p, block_size=16, max_blocks=2)
    try:
        assert r.read_chunk(8, 16) == data[8:24]  # 跨块 0/1
        assert r.reads == 2
        assert r.read_chunk(8, 16) == data[8:24]
        assert r.reads == 2  # 双块命中
        assert r.read_chunk(32, 16) == data[32:48]
        assert r.reads == 3  # 块 2 载入,LRU 驱逐块 0
        assert r.read_chunk(0, 4) == data[0:4]
        assert r.reads == 4  # 块 0 已被驱逐 → 物理读
        assert r.read_chunk(48, 16) == data[48:]
        assert r.reads == 5  # 块 3 首读(缓存仅存块 0/2)
        assert r.read_chunk(48, 16) == data[48:]
        assert r.reads == 5  # 二次读命中
    finally:
        r.close()


def test_reader_clamps_length_at_eof_and_zero(tmp_path):
    p = _mkfile(tmp_path, "a.bin", bytes(range(20)))
    r = HexFileReader(p)
    try:
        assert r.read_chunk(16, 100) == bytes(range(16, 20))  # 超长截断
        assert r.read_chunk(0, 0) == b""
        with pytest.raises(IndexError):
            r.read_chunk(20, 1)  # offset 越界
        # offset 校验先于 length<=0 早退:(-1, 0) 与 (-1, 4) 同语义抛 IndexError
        with pytest.raises(IndexError):
            r.read_chunk(-1, 0)
        with pytest.raises(IndexError):
            r.read_chunk(-1, 4)
    finally:
        r.close()


# ---- ⑨⑩ 分组聚合 / C 数组格式 ----

def test_group_spans_aggregates_to_group_start():
    assert group_spans(frozenset({4, 5, 6, 9}), 4) == frozenset({4, 8})
    assert group_spans(frozenset({4, 5, 6, 9}), 2) == frozenset({4, 6, 8})
    assert group_spans(frozenset({4, 5, 6, 9}), 1) == frozenset({4, 5, 6, 9})
    assert group_spans(frozenset({4, 5, 6, 9}), 8) == frozenset({0, 8})
    assert group_spans(frozenset(), 4) == frozenset()


def test_format_c_array():
    assert format_c_array(b"AB") == "0x41, 0x42"
    assert format_c_array(b"") == ""
    assert format_c_array(b"\x00\xEE") == "0x00, 0xEE"


# ---- ⑪ 取消 ----

def test_cancelled_token_raises(tmp_path):
    a = _mkfile(tmp_path, "a.bin", b"\x00" * 32)
    b = _mkfile(tmp_path, "b.bin", b"\x01" * 32)
    tok = CancellationToken()
    tok.cancel()
    with pytest.raises(CancelledError):
        diff_hex(a, b, token=tok)


# ---- ⑫ 空文件对内容 ----

def test_empty_vs_content_all_right_only(tmp_path):
    e = _mkfile(tmp_path, "e.bin", b"")
    c = _mkfile(tmp_path, "c.bin", b"hello")
    r = diff_hex(e, c)
    try:
        assert [m.kind for m in r.mapping] == ["right_only"]
        assert r.total_rows == 1 and r.tail == ("added", 5)
        assert r.mapping[0].a_off is None and r.mapping[0].b_off == 0
        assert r.mapping[0].b == b"hello"
        assert r.byte_spans == {} and not r.identical
    finally:
        r.close()
    r2 = diff_hex(c, e)
    try:
        assert [m.kind for m in r2.mapping] == ["left_only"]
        assert r2.tail == ("removed", 5)
    finally:
        r2.close()


# ---- ⑬ close 后句柄契约:惰性行物化与 read_chunk 均抛 ValueError ----

def test_closed_result_raises_on_lazy_access(tmp_path):
    data = bytes(range(32))
    a = _mkfile(tmp_path, "a.bin", data)
    b = _mkfile(tmp_path, "b.bin", data)
    r = diff_hex(a, b)
    assert r.mapping[0].a == data[:16]  # close 前可物化
    r.close()
    with pytest.raises(ValueError):
        r.mapping[0].a  # 惰性属性走已关闭 reader
    with pytest.raises(ValueError):
        r.mapping[0].b
    with pytest.raises(ValueError):
        r.reader_a.read_chunk(0, 16)


# ---- ⑭ diff_hex 打开失败路径:已打开 reader 确定性关闭(非等 GC) ----

def test_diff_hex_open_failure_closes_opened_reader(tmp_path, monkeypatch):
    a = _mkfile(tmp_path, "a.bin", b"\x00" * 16)
    made = []
    real = hx.HexFileReader

    class SpyReader(real):
        def __init__(self, path, *args, **kwargs):
            super().__init__(path, *args, **kwargs)
            made.append(self)  # 强引用持有:GC 无法掩盖泄漏

    monkeypatch.setattr(hx, "HexFileReader", SpyReader)
    with pytest.raises(FileNotFoundError):
        hx.diff_hex(a, str(tmp_path / "missing.bin"))
    assert len(made) == 1  # 仅 a 侧构造成功(b 侧路径不存在)
    with pytest.raises(ValueError):
        made[0].read_chunk(0, 1)  # 已打开的 ra 已确定性关闭


# ---- ⑮ 种子化属性测试:30 组随机文件对不变量 ----

def _tail_run(mapping):
    """映射末尾连续同侧单侧区 → (行数, 侧, 区首行);无 → (0, None, None)。"""
    run = 0
    side = None
    for m in reversed(mapping):
        if m.kind not in ("left_only", "right_only") or (side is not None and m.kind != side):
            break
        side = m.kind
        run += 1
    return run, side, (mapping[len(mapping) - run] if run else None)


def test_seeded_property_invariants(tmp_path):
    """random.Random(7) 30 组小文件对(含空/短行/不等长/变异/全同):
    行号守恒(两侧各自行号恰一次升序)、byte_spans ⊆ changed 屏行、
    tail ⇔ 末尾单侧区且字节数精确、total_rows == len(mapping) ≥ max(两侧行数)、
    identical == (字节相等)。"""
    rnd = random.Random(7)
    for t in range(30):
        mode = rnd.choice(("mutate", "mutate", "random", "same", "empty"))
        a_bytes = rnd.randbytes(rnd.randrange(0, 160))
        if mode == "mutate":
            bb = bytearray(a_bytes)
            for _ in range(rnd.randrange(1, 8)):
                op = rnd.choice(("ins", "del", "flip"))
                if op == "ins":
                    bb.insert(rnd.randrange(len(bb) + 1), rnd.randrange(256))
                elif bb:
                    if op == "del":
                        del bb[rnd.randrange(len(bb))]
                    else:
                        bb[rnd.randrange(len(bb))] ^= 0xFF
            b_bytes = bytes(bb)
        elif mode == "random":
            b_bytes = rnd.randbytes(rnd.randrange(0, 160))
        elif mode == "same":
            b_bytes = bytes(a_bytes)
        else:
            b_bytes = b""
        pa = _mkfile(tmp_path, f"pa{t}.bin", a_bytes)
        pb = _mkfile(tmp_path, f"pb{t}.bin", b_bytes)
        r = diff_hex(pa, pb)
        try:
            na, nb = row_count(len(a_bytes)), row_count(len(b_bytes))
            assert r.total_rows == len(r.mapping)
            assert r.total_rows >= max(na, nb)  # 混合删+插时网格比任一单侧高
            # 行号守恒:两侧各自行号在 mapping 中恰出现一次(随行升序、无遗漏)
            assert [m.a_idx for m in r.mapping if m.a_idx is not None] == list(range(na))
            assert [m.b_idx for m in r.mapping if m.b_idx is not None] == list(range(nb))
            # byte_spans 键 ⊆ changed 屏行,且与 changed 计数一致
            changed_rows = {i for i, m in enumerate(r.mapping) if m.kind == "changed"}
            assert set(r.byte_spans) <= changed_rows
            assert r.changed == len(r.byte_spans)
            assert r.same + r.changed + r.added + r.removed == r.total_rows
            assert r.identical == (a_bytes == b_bytes)
            # tail ⇔ 末尾连续同侧单侧区;字节数 = 侧 size − 区首行起始偏移
            run, side, first = _tail_run(r.mapping)
            if run == 0:
                assert r.tail is None
            elif side == "left_only":
                assert r.tail == ("removed", len(a_bytes) - first.a_idx * 16)
                assert r.tail[1] > 0
            else:
                assert r.tail == ("added", len(b_bytes) - first.b_idx * 16)
                assert r.tail[1] > 0
        finally:
            r.close()
