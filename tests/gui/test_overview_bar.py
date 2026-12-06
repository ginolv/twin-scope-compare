"""gui/overview_bar 差异概览条矩阵:set_domain 投影行域冒烟/点击中央行号映射/拖动
连续 jump/视口框位置随 set_viewport/hunk 侧色块几何(行域比例)/空文件 no-op
+ 富视图右缘集成(两侧各嵌一条:点击 → 宿主滚动、域随折叠投影同步)。

色块/视口框几何经 _block_rect/_viewport_rect 内部几何断言(绘制与断言共用同一套
比例数学,单一定义点);另配 grab 像素断言(侧色上屏、视口框真实移动)。
"""
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent

from twinscope.core.diff.engine import compare
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.gui.folding import FoldController, build_fold_segments
from twinscope.gui.overview_bar import OverviewBar
from twinscope.gui.text_view import TextCompareView
from twinscope.gui.theme import view_colors


# ---- 构造辅助 ----

def _bar(total=100, hunks=None, h=200):
    b = OverviewBar(view_colors("light"))
    b.resize(OverviewBar.WIDTH, h)
    b.show()
    b.set_domain(total, hunks if hunks is not None
                 else [(10, 20, "left"), (50, 55, "right"), (80, 85, "both")])
    return b


def _press(bar, y, button=Qt.MouseButton.LeftButton):
    ev = QMouseEvent(
        QEvent.Type.MouseButtonPress, QPointF(7.0, float(y)), QPointF(7.0, float(y)),
        button, button, Qt.KeyboardModifier.NoModifier,
    )
    bar.mousePressEvent(ev)


def _drag(bar, y, held=True):
    """按住左键拖动(mouseMoveEvent;held=False = 悬停移动,无按键)。"""
    ev = QMouseEvent(
        QEvent.Type.MouseMove, QPointF(7.0, float(y)), QPointF(7.0, float(y)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton if held else Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    bar.mouseMoveEvent(ev)


def _hits(img, rgba):
    return sum(img.pixel(x, y) == rgba
               for y in range(img.height()) for x in range(img.width()))


def _long_result(n=200, change_at=150):
    """n 行仅一行互异:hunk 0 落行 change_at(单行 changed → both),total=n。"""
    left = "".join(f"l{i}\n" for i in range(n))
    right = "".join(f"r{i}\n" if i == change_at else f"l{i}\n" for i in range(n))
    return compare(left, right, BUILT_IN["default"])


def _fold_result():
    """a / m*5 / b / n*6 / c 结构(阈 3 可折叠):total=14,hunk 行 0/6/13。"""
    def text(upper=False):
        a, b, c = ("A", "B", "C") if upper else ("a", "b", "c")
        return "\n".join([a, *(f"m{i}" for i in range(5)), b,
                          *(f"n{i}" for i in range(6)), c]) + "\n"
    return compare(text(), text(upper=True), BUILT_IN["default"])


def _host():
    v = TextCompareView(view_colors("light"))
    v.resize(800, 400)
    v.show()
    return v


# ---- 1. set_domain + grab 冒烟 ----

def test_set_domain_grab_smoke(qapp):
    bar = _bar()
    assert bar.width() == OverviewBar.WIDTH == 14  # 宽 14 固定
    bar.set_viewport(20, 29)
    assert not bar.grab().isNull()
    bar.set_colors(view_colors("dark"))  # 换主题重渲染不异常
    assert not bar.grab().isNull()
    bar.set_domain(5, [(0, 2, "left")])  # 域重设重渲染
    assert not bar.grab().isNull()


# ---- 2. 点击中央 → jump 行号映射正确(y → 行,越界钳制) ----

def test_click_maps_row_and_clamps(qapp):
    bar = _bar(total=100, hunks=[])
    assert bar.height() == 200  # 几何前置
    jumps: list[int] = []
    bar.jump_requested.connect(jumps.append)
    _press(bar, 100)  # 中央:100*100//200 = 50
    assert jumps == [50]
    _press(bar, 0)
    _press(bar, 199)
    assert jumps == [50, 0, 99]
    _press(bar, 5000)  # 越界钳到末行
    _press(bar, -30)  # 越界钳到首行
    assert jumps == [50, 0, 99, 99, 0]
    _press(bar, 50, Qt.MouseButton.RightButton)  # 非左键不发
    assert len(jumps) == 5


# ---- 3. 拖动连续 jump ----

def test_drag_emits_continuous_jumps(qapp):
    bar = _bar(total=100, hunks=[])
    jumps: list[int] = []
    bar.jump_requested.connect(jumps.append)
    _press(bar, 40)
    _drag(bar, 100)
    _drag(bar, 160)
    assert jumps == [20, 50, 80]  # 按下 + 连续拖动逐点发
    _drag(bar, 180, held=False)  # 悬停移动(无按键)不发
    assert jumps == [20, 50, 80]


# ---- 4. 视口框位置随 set_viewport(内部几何 + grab 像素) ----

def test_viewport_rect_follows_set_viewport(qapp):
    bar = _bar(total=100, hunks=[])
    assert not bar._viewport_rect().isValid()  # 未给视口 → 无框
    bar.set_viewport(0, 9)
    r = bar._viewport_rect()
    assert (r.x(), r.y(), r.width(), r.height()) == (0, 0, 14, 20)  # 10 行 × 2px/行
    bar.set_viewport(50, 59)
    r = bar._viewport_rect()
    assert (r.y(), r.height()) == (100, 20)
    bar.set_viewport(95, 300)  # 越界钳到域内
    r = bar._viewport_rect()
    assert (r.y(), r.height()) == (190, 10)
    bar.set_viewport(0, 9)
    img1 = bar.grab().toImage()
    bar.set_viewport(50, 59)
    img2 = bar.grab().toImage()
    assert not img1.isNull() and not img2.isNull()
    assert img2 != img1  # 视口框真的移动了(非视觉 no-op)


# ---- 5. hunk 侧色块几何(行域比例)+ 角色色上屏 ----

def test_hunk_block_geometry_proportional(qapp):
    bar = _bar(total=100, hunks=[(10, 20, "left"), (50, 55, "right")])
    r1 = bar._block_rect(10, 20)
    assert (r1.x(), r1.y(), r1.width(), r1.height()) == (0, 20, 14, 20)
    r2 = bar._block_rect(50, 55)
    assert (r2.y(), r2.height()) == (100, 10)
    tiny = _bar(total=10000, hunks=[])._block_rect(0, 1)  # 万行域 1 行块仍可见
    assert tiny.height() == 1
    n = _bar(total=0, hunks=[])
    assert not n._block_rect(0, 1).isValid()  # 空文件无块


def test_hunk_side_colors_rendered(qapp):
    bar = _bar(total=100, hunks=[(10, 20, "left"), (30, 40, "right"), (60, 70, "both")])
    img = bar.grab().toImage()
    c = view_colors("light")
    for role in (c.hunk_left, c.hunk_right, c.hunk_both):
        assert _hits(img, int(QColor(role).rgba())) >= 14 * 10  # 每块 ≥10 行高全宽上屏


# ---- 6. 空文件 no-op ----

def test_empty_file_noop(qapp):
    bar = _bar(total=0, hunks=[])
    assert not bar.grab().isNull()
    assert not bar._viewport_rect().isValid()
    bar.set_viewport(0, 9)  # 空域视口设置 no-op
    assert not bar._viewport_rect().isValid()
    jumps: list[int] = []
    bar.jump_requested.connect(jumps.append)
    _press(bar, 50)
    _drag(bar, 80)
    assert jumps == []  # 空文件按下/拖动不发
    live = _bar(total=100, hunks=[])
    live.set_viewport(90, 99)
    live.set_domain(10, [(0, 5, "left")])  # 域收缩 → 陈旧视口钳制
    r = live._viewport_rect()
    assert (r.y(), r.height()) == (180, 20)


# ---- 7. 富视图集成:两侧各嵌一条,点击/拖动 → 宿主滚动,域随投影同步 ----

def test_host_bars_embedded_and_domain_synced(qapp):
    v = _host()
    v.set_result(_long_result())
    assert isinstance(v.bar_left, OverviewBar)
    assert isinstance(v.bar_right, OverviewBar)
    assert v.bar_left.width() == v.bar_right.width() == 14
    for bar in (v.bar_left, v.bar_right):
        assert bar._total == v.left.visible_count() == 200  # 恒等快速路径 = 物理行域
        assert bar._hunks == [(150, 151, "both")]  # 投影行域 hunk 块(单行 changed)
    assert not v.grab().isNull()


def test_host_click_bar_scrolls_both_panes(qapp):
    v = _host()
    qapp.processEvents()
    v.set_result(_long_result())
    for bar in (v.bar_left, v.bar_right):
        _press(bar, 150 * bar.height() // 200)  # 行 150(投影=物理行)
        expect = 150 - v.left.visible_rows() // 3  # scroll_centered 的 1/3 偏移
        assert expect > 100  # 前置:确有向下滚动
        assert v.left.first_row == expect
        assert v.right.first_row == expect  # 两栏同步滚动
        assert v.bar_left._first == expect  # 视口框随滚动同步
        assert v.bar_right._first == expect


def test_host_drag_bar_scrolls_continuously(qapp):
    v = _host()
    qapp.processEvents()
    v.set_result(_long_result())
    bar = v.bar_right
    _press(bar, 20 * bar.height() // 200)
    assert v.left.first_row == max(0, 20 - v.left.visible_rows() // 3)
    _drag(bar, 100 * bar.height() // 200)
    assert v.left.first_row == 100 - v.left.visible_rows() // 3


def test_host_domain_follows_fold_projection(qapp):
    v = _host()
    res = _fold_result()
    v.set_result(res)
    fc = FoldController([])
    v.attach_fold(fc)
    v.apply_folding(build_fold_segments(res.mapping, 3), res.total_rows)
    # 折叠态用投影行域:可见项 [0,(1,6),6,(7,13),13] → hunk 块 0/2/4
    for bar in (v.bar_left, v.bar_right):
        assert bar._total == 5
        assert bar._hunks == [(0, 1, "both"), (2, 3, "both"), (4, 5, "both")]
    v.expand_all()  # 展开 → 域重算回物理行域(投影=恒等)
    for bar in (v.bar_left, v.bar_right):
        assert bar._total == 14
        assert bar._hunks == [(0, 1, "both"), (6, 7, "both"), (13, 14, "both")]
    v.collapse_all()
    bar = v.bar_left
    _press(bar, bar.height() * 3 // 10)  # 点击投影行 1(折叠条)→ 展开该段再滚
    assert not fc.is_collapsed(1)
    # 该段展开(另一段仍收拢)→ 域即时重算:可见项 0..6 + 折叠条 + 13 = 9
    assert bar._total == 9
    assert bar._hunks == [(0, 1, "both"), (6, 7, "both"), (8, 9, "both")]
    v.left.scroll_to_row(6)
    assert v.bar_left._first == 6  # 滚动 → 视口框同步(投影行域)
    assert v.bar_right._first == 6


def test_host_no_result_bars_noop(qapp):
    v = _host()
    v.set_result(None)
    jumps: list[int] = []
    for bar in (v.bar_left, v.bar_right):
        bar.jump_requested.connect(jumps.append)
        assert bar._total == 0
        assert not bar._viewport_rect().isValid()
        _press(bar, 50)
    assert jumps == []
    assert not v.grab().isNull()
