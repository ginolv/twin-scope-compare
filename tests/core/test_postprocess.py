"""Task 1(四期):移动块检测 + 相似行配对——纯 core 后处理,测试即规格。"""
from twinscope.core import types as T
from twinscope.core.diff.engine import build_mapping, compare
from twinscope.core.diff.postprocess import detect_moves, pair_similar
from twinscope.core.rules.ruleset import BUILT_IN


def _gl(la, rb):
    """行文本访问器:get_line(is_left, lineno) -> str(InlineSpan.is_left 命名先例)。"""
    return lambda is_left, i: (la if is_left else rb)[i]


# ---- detect_moves 五项 ----

def test_detect_moves_simple_move():
    """① 简单移动:左 A B C / 右 B C A → A 段移动,双侧行号进集合。"""
    la, rb = ["A", "B", "C"], ["B", "C", "A"]
    mapping = build_mapping([T.Hunk(0, 1, 0, 0), T.Hunk(3, 3, 2, 3)], 3, 3)
    assert mapping == [
        T.RowMapping(0, None, 0),
        T.RowMapping(1, 0, -1),
        T.RowMapping(2, 1, -1),
        T.RowMapping(None, 2, 1),
    ]
    assert detect_moves(mapping, _gl(la, rb)) == {0, 2}  # 左 0('A') + 右 2('A')


def test_detect_moves_no_equal_segments():
    """② 无相等段(全异)→ 空集。"""
    la, rb = ["A"], ["X"]
    mapping = build_mapping([T.Hunk(0, 1, 0, 0), T.Hunk(1, 1, 0, 1)], 1, 1)
    assert detect_moves(mapping, _gl(la, rb)) == set()


def test_detect_moves_greedy_first_come():
    """④ 多段贪心:两删段内容相同、一新增段,按删除段出现顺序先到先配。"""
    la = ["A", "A"]
    rb = ["z", "z", "z", "z", "z", "A"]
    mapping = [
        T.RowMapping(0, None, 0),  # 删段1:'A'
        T.RowMapping(1, None, 1),  # 删段2:'A'
        T.RowMapping(None, 5, 2),  # 新增段:'A'
    ]
    assert detect_moves(mapping, _gl(la, rb)) == {0, 5}  # 删段1 先配;删段2 不配


def test_detect_moves_partial():
    """⑤ 部分配对:一配一不配。"""
    la = ["A", "B"]
    rb = ["z", "z", "z", "z", "z", "B"]
    mapping = [
        T.RowMapping(0, None, 0),  # 删段1:'A' → 无相等新增段
        T.RowMapping(1, None, 1),  # 删段2:'B' → 配新增段
        T.RowMapping(None, 5, 2),  # 新增段:'B'
    ]
    assert detect_moves(mapping, _gl(la, rb)) == {1, 5}


def test_detect_moves_segment_sequence_must_match_in_order():
    """段配对=行内容序列完全相等(有序),非多重集合:AB↔AB 配,AB↔BA 不配。"""
    la = ["A", "B"]
    mapping = build_mapping([T.Hunk(0, 2, 0, 0), T.Hunk(2, 2, 3, 5)], 2, 5)
    assert mapping == [
        T.RowMapping(0, None, 0),
        T.RowMapping(1, None, 0),
        T.RowMapping(None, 3, 1),
        T.RowMapping(None, 4, 1),
    ]
    assert detect_moves(mapping, _gl(la, ["z", "z", "z", "A", "B"])) == {0, 1, 3, 4}
    assert detect_moves(mapping, _gl(la, ["z", "z", "z", "B", "A"])) == set()


# ---- pair_similar 五项 ----

def test_pair_similar_basic():
    """① 相似行配对(编辑距离近)有 pair;异行不配。"""
    la, rb = ["hello world", "zzzz"], ["hello worl", "qqqq"]
    mapping = build_mapping([T.Hunk(0, 2, 0, 2)], 2, 2)
    assert pair_similar(mapping, _gl(la, rb)) == {0: 0}


def test_pair_similar_dissimilar_no_pair():
    """② 完全异行无 pair,未配对行不在 dict。"""
    la, rb = ["aaaa"], ["bbbb"]
    mapping = build_mapping([T.Hunk(0, 1, 0, 1)], 1, 1)
    assert pair_similar(mapping, _gl(la, rb)) == {}


def test_pair_similar_threshold_boundary():
    """③ 阈值边界:ratio 恰为 0.5('ab' vs 'ac')→ 0.5 配 / 0.55 不配。"""
    la, rb = ["ab"], ["ac"]
    mapping = build_mapping([T.Hunk(0, 1, 0, 1)], 1, 1)
    assert pair_similar(mapping, _gl(la, rb), threshold=0.5) == {0: 0}
    assert pair_similar(mapping, _gl(la, rb), threshold=0.55) == {}


def test_pair_similar_length_sweep_boundary():
    """评审修正回归:长度比<0.5(hi>2·lo)但 ratio≥0.5 的行必须仍可配对
    ('ab' vs 'ababa' ratio≈0.571——旧快速拒绝存在漏配区 [t, 2/3))。"""
    la, rb = ["ab"], ["ababa"]
    mapping = build_mapping([T.Hunk(0, 1, 0, 1)], 1, 1)
    assert pair_similar(mapping, _gl(la, rb)) == {0: 0}


def test_pair_similar_pairs_in_domain_and_one_to_one():
    """⑤ 配对号合法:键值均在替换块行域内,且一一对应。"""
    la, rb = ["abc", "xyz"], ["abd", "xyz", "www"]
    mapping = build_mapping([T.Hunk(0, 2, 0, 3)], 2, 3)
    assert mapping == [
        T.RowMapping(0, 0, 0),
        T.RowMapping(1, 1, 0),
        T.RowMapping(None, 2, 0),
    ]
    pairs = pair_similar(mapping, _gl(la, rb))
    assert pairs == {0: 0, 1: 1}
    assert set(pairs) <= {0, 1}  # 键 ⊆ 替换块左行域
    assert set(pairs.values()) <= {0, 1, 2}  # 值 ⊆ 替换块右行域
    assert len(set(pairs.values())) == len(pairs)  # 一一行对应


def test_pair_similar_spans_leftover_fills():
    """候选含 hunk 内填充行(位置配对行之外):'abc'/'zzz' 不配,跨配到填充行 'abe'。"""
    la, rb = ["abc", "abd"], ["zzz", "abe"]
    mapping = [
        T.RowMapping(0, 0, 0),  # 位置配对行:'abc' vs 'zzz' 不相似
        T.RowMapping(1, None, 0),  # 左填充行
        T.RowMapping(None, 1, 0),  # 右填充行
    ]
    assert pair_similar(mapping, _gl(la, rb)) == {0: 1}


def test_pair_similar_exact_block_boundary_still_processed():
    """防护边界:恰 2000 行(≤ 上限)仍参与配对(快速拒绝保证本测试快速)。"""
    n = 2000
    la = ["x"] * n
    rb = ["x"] + ["yyyy"] * (n - 1)
    mapping = [T.RowMapping(i, i, 0) for i in range(n)]
    assert pair_similar(mapping, _gl(la, rb)) == {0: 0}


def test_pair_similar_skips_oversized_block():
    """O(n²) 防护:单替换块行数 >2000 跳过配对 → 空 dict。"""
    n = 2001
    la = ["x"] * n
    rb = ["x"] * n
    mapping = [T.RowMapping(i, i, 0) for i in range(n)]
    assert pair_similar(mapping, _gl(la, rb)) == {}


# ---- 引擎开关集成 ----

def test_engine_moves_on_left_domain():
    """引擎 detect_moves=True:moved=左域行号;hunks/mapping 结构不变(关键简化裁决)。"""
    r_on = compare("A\nB\nC\n", "B\nC\nA\n", BUILT_IN["default"], detect_moves=True)
    r_off = compare("A\nB\nC\n", "B\nC\nA\n", BUILT_IN["default"])
    assert r_on.moved == frozenset({0})  # 左 'A'(行0);右侧行号不入结果域
    assert r_on.pairs == {}
    assert r_on.hunks == r_off.hunks
    assert r_on.mapping == r_off.mapping


def test_engine_flags_off_empty():
    """③/④ 开关关(默认 False):moved 与 pairs 均为空(零调用 no-op)。"""
    r = compare("A\nB\nC\n", "B\nC\nA\n", BUILT_IN["default"])
    assert r.moved == frozenset()
    assert r.pairs == {}


def test_engine_similar_pairs_on():
    """引擎 similar_pairs=True:pairs 携带左行→右行;结构不变。"""
    r_on = compare("hello world\nzzzz\n", "hello worl\nqqqq\n",
                   BUILT_IN["default"], similar_pairs=True)
    r_off = compare("hello world\nzzzz\n", "hello worl\nqqqq\n", BUILT_IN["default"])
    assert r_on.pairs == {0: 0}
    assert r_on.moved == frozenset()
    assert r_on.hunks == r_off.hunks
    assert r_on.mapping == r_off.mapping


def test_engine_identical_fastpath_with_flags_on():
    """identical 快速路径不受开关影响:无 moved/pairs,不抛错。"""
    r = compare("a\nb\n", "a\nb\n", BUILT_IN["default"],
                detect_moves=True, similar_pairs=True)
    assert r.identical
    assert r.moved == frozenset()
    assert r.pairs == {}
