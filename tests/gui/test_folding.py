"""Task 5 折叠:段构建矩阵/可见项投影/导航自动展开/重算后状态保持 + 视图级接线。

与 brief 草稿的数字差异(按构造自身推导,详见任务报告):
- `_mapping([5, 2, 6, 1])` 的全同段实为 [0,5)/[7,9)/[11,17)/[19,20),阈值 3 →
  [(0, 5), (11, 17)](草稿写的 (8, 14) 与其自身 _mapping 构造不符);
- `_mapping([5, 1, 5])` 新构造控制器即两段皆默认收拢(草稿终版断言
  `(0, 5) in items` 要求构造即可见折叠条,与其 Step-3 草稿代码矛盾,测试为准):
  可见项 = 折叠条 1 + 段间屏行 5 + 折叠条 1 = 7(草稿 1+2+5 的三组计数均不符)。
"""
import time

from twinscope.core.diff.engine import compare
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.core.types import RowMapping
from twinscope.gui.folding import FoldController, build_fold_segments, fold_bar_label
from twinscope.gui.main_window import MainWindow
from twinscope.gui.options_dialog import OPTION_DEFAULTS, OptionsDialog
from twinscope.gui.session import SessionKind, SideSource, TextCompareSession
from twinscope.gui.text_view import DiffTextView, TextCompareView
from twinscope.gui.theme import view_colors

OPTIONS = dict(OPTION_DEFAULTS)


# ---- 构造辅助(brief 原语义) ----

def _mapping(same_run_lens, hunk_every_gap=True):
    """屏行映射:same_run_lens 为连续全同屏行长度序列,间隔处放一对 hunk 行。"""
    rows = []
    segs = []
    l = r = 0
    h = -1
    for i, n in enumerate(same_run_lens):
        start = len(rows)
        for _ in range(n):
            rows.append(RowMapping(l, r, -1))
            l += 1
            r += 1
        if hunk_every_gap and i < len(same_run_lens) - 1:
            h += 1
            rows.append(RowMapping(l, None, h))
            l += 1
            rows.append(RowMapping(None, r, h))
            r += 1
            segs.append((start, len(rows)))
    return rows, segs


def _foldable_text(n_mid=5, n_tail=6, upper=False):
    """a / m* / b / n* / c 结构:两段全同段(5 行、6 行),三处单行差异。"""
    a, b, c = ("A", "B", "C") if upper else ("a", "b", "c")
    lines = [a, *(f"m{i}" for i in range(n_mid)), b, *(f"n{i}" for i in range(n_tail)), c]
    return "\n".join(lines) + "\n"


def _foldable_result(n_mid=5, n_tail=6):
    """真实引擎结果:total=14,hunk 行 0/6/13,阈值 3 → 段 [(1,6),(7,13)]。"""
    return compare(
        _foldable_text(n_mid, n_tail),
        _foldable_text(n_mid, n_tail, upper=True),
        BUILT_IN["default"],
    )


def _view():
    v = TextCompareView(view_colors("light"))
    v.resize(800, 400)
    return v


def _session(tmp_path):
    f = tmp_path / "l.txt"
    f.write_text(_foldable_text(), encoding="utf-8")
    g = tmp_path / "r.txt"
    g.write_text(_foldable_text(upper=True), encoding="utf-8")
    return TextCompareSession(
        view_colors("light"), SideSource.file(str(f)), SideSource.file(str(g))
    )


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


# ---- 纯逻辑矩阵 ----

def test_build_segments_threshold():
    rows, _ = _mapping([5, 2, 6, 1])
    # 全同段:[0,5) 5 行 / [7,9) 2 行 / [11,17) 6 行 / [19,20) 1 行
    assert build_fold_segments(rows, 3) == [(0, 5), (11, 17)]  # 2 行与 1 行段不折叠
    assert build_fold_segments(rows, 2) == [(0, 5), (7, 9), (11, 17)]  # 阈值边界:恰达标纳入
    assert build_fold_segments(rows, 6) == [(11, 17)]  # 6 行段恰达标
    assert build_fold_segments(rows, 7) == []  # 全部不达标
    rows_tail, _ = _mapping([6], hunk_every_gap=False)
    assert build_fold_segments(rows_tail, 6) == [(0, 6)]  # 文件尾段闭开收口
    assert build_fold_segments([], 3) == []


def test_controller_projection_and_toggle():
    rows, _ = _mapping([5, 1, 5])
    fc = FoldController(build_fold_segments(rows, 3))  # 段 [(0,5),(10,15)],默认收拢
    items = fc.visible_items()
    # 精确断言:两段皆收拢 → 折叠条 1 项 + 段间屏行(hunk 2 行 + 中间 1 行全同段
    # (<阈值不折)1 项 + hunk 2 行)5 项 + 折叠条 1 项
    assert items == [(0, 5), 5, 6, 7, 8, 9, (10, 15)]
    assert len(items) == 1 + 5 + 1
    assert items.count(0) == 0 and (0, 5) in items
    fc.toggle(0)  # 展开
    assert (0, 5) not in fc.visible_items() and 0 in fc.visible_items()
    fc.toggle(0)  # 再收拢
    assert (0, 5) in fc.visible_items() and 0 not in fc.visible_items()


def test_ensure_row_visible_expands():
    rows, _ = _mapping([5, 1, 5])
    fc = FoldController(build_fold_segments(rows, 3))
    fc.collapse_all()
    assert fc.ensure_row_visible(2) is True  # 段0 内 → 自动展开
    assert (0, 5) not in fc.visible_items()
    assert fc.ensure_row_visible(2) is False  # 已展开 → 无变化
    assert fc.ensure_row_visible(12) is True  # 段1 (10,15) 内
    assert (10, 15) not in fc.visible_items()


def test_remap_keeps_expansion_by_anchor():
    rows, _ = _mapping([5, 1, 5])
    fc = FoldController(build_fold_segments(rows, 3))
    fc.collapse_all()
    rows2, _ = _mapping([5, 1, 6])  # 重算后第二段变长 (10,16)
    fc.on_result_replaced(build_fold_segments(rows2, 3))
    assert fc.is_collapsed(0)  # 收拢锚保持
    assert fc.is_collapsed(10)
    fc.expand_all()
    fc.on_result_replaced(build_fold_segments(rows, 3))
    assert not fc.is_collapsed(0) and not fc.is_collapsed(10)  # 展开锚保持
    fc.toggle(0)
    fc.on_result_replaced(build_fold_segments(rows2, 3))
    assert fc.is_collapsed(0)  # 未显式展开的段回默认收拢
    assert not fc.is_collapsed(10)


def test_set_total_drives_tail_items():
    fc = FoldController([])
    fc.set_total(4)
    assert fc.total == 4
    assert fc.visible_items() == [0, 1, 2, 3]


def test_fold_bar_label():
    assert fold_bar_label((1, 6)) == "⋯ 5 行相同 ⋯"


# ---- 视图级:可见项投影 ----

def test_provider_changes_scroll_range(qapp):
    tv = DiffTextView("left", view_colors("light"))
    tv.resize(400, 300)
    tv.show()
    tv.set_result(_foldable_result())
    assert tv.verticalScrollBar().maximum() == 13  # 旧行为:total-1
    tv.set_visible_provider(lambda: [0, (1, 6), 6, (7, 13), 13])
    assert tv.verticalScrollBar().maximum() == 4  # 可见项数-1
    assert tv.visible_count() == 5
    assert tv.row_to_visible_index(6) == 2
    assert tv.visible_index_to_row(3) == 7
    tv.scroll_to_row(7)  # 逻辑行 → 可见索引 3
    assert tv.verticalScrollBar().value() == 3
    assert tv.first_logical_row == 7
    assert tv._row_at_y(0) == 7
    tv.scroll_to_row(3)  # 段内行 → 落到折叠条可见项
    assert tv.verticalScrollBar().value() == 1
    assert tv._row_at_y(0) == 1  # 折叠条行映射为段起点锚
    tv.set_visible_provider(None)  # 还原旧全量行为
    assert tv.verticalScrollBar().maximum() == 13


def test_paint_fold_bar_smoke(qapp):
    v = _view()
    v.show()
    res = _foldable_result()
    v.set_result(res)
    v.attach_fold(FoldController([]))
    v.apply_folding(build_fold_segments(res.mapping, 3), res.total_rows)
    items = v._visible_items()
    assert items == [0, (1, 6), 6, (7, 13), 13]  # 折叠条文案可从 provider 输出推断
    assert fold_bar_label(items[1]) == "⋯ 5 行相同 ⋯"
    assert v.left.verticalScrollBar().maximum() == 4  # 投影后滚动高度=可见项数
    assert v.right.verticalScrollBar().maximum() == 4
    pix = v.grab()
    assert not pix.isNull()  # 含折叠条的绘制无异常


def test_fold_click_toggles_both_panes(qapp):
    v = _view()
    v.show()
    res = _foldable_result()
    v.set_result(res)
    fc = FoldController([])
    v.attach_fold(fc)
    v.apply_folding(build_fold_segments(res.mapping, 3), res.total_rows)
    v.left.fold_clicked.emit(1)  # 左栏折叠条点击 → 控制器翻转 → 两栏刷新
    assert not fc.is_collapsed(1)
    assert v._visible_items()[:7] == [0, 1, 2, 3, 4, 5, 6]
    assert v.left.visible_count() == v.right.visible_count() == 9
    assert v.left.selection() is None  # 折叠条点击不产生选区
    v.right.fold_clicked.emit(1)  # 右栏点击同一折叠条 → 收拢
    assert fc.is_collapsed(1)
    assert v._visible_items() == [0, (1, 6), 6, (7, 13), 13]


# ---- 视图级:投影刷新清选区(选区存于可见项域,索引随投影失效) ----

def test_projection_refresh_clears_stale_selection(qapp):
    v = _view()
    v.show()
    res = _foldable_result()
    v.set_result(res)
    v.attach_fold(FoldController([]))
    v.apply_folding(build_fold_segments(res.mapping, 3), res.total_rows)
    v.expand_all()  # 全量可见项 0..13
    v.left.select_rows(1, 2)  # 选在全同段 (1,6) 内
    assert v.left.selection() == (1, 2)
    assert v.left.copy_selection() == "m0\nm1"
    v.collapse_all()  # 投影收缩 → 可见域选区整体失效
    assert v.left.selection() is None
    assert v.left.copy_selection() == ""  # 不得按陈旧索引复制


def test_fold_toggle_before_selection_invalidates_selection(qapp):
    """收拢选区之前的段 → 陈旧可见索引指向别的行,必须清选区而非复制错内容。"""
    v = _view()
    v.show()
    res = _foldable_result()
    v.set_result(res)
    v.attach_fold(FoldController([]))
    v.apply_folding(build_fold_segments(res.mapping, 3), res.total_rows)
    v.expand_all()
    v.left.select_rows(7, 8)  # 段 (1,6) 之后的屏行 n0/n1
    assert v.left.copy_selection() == "n0\nn1"
    v.left.fold_clicked.emit(1)  # 折叠条点击收拢选区之前的段 → 投影整体前移
    assert v.left.selection() is None
    assert v.left.copy_selection() == ""


# ---- 视图级:恒等快速路径(未接投影 = 零分配,spec §5.3 大文件不卡) ----

def test_identity_path_short_circuit(qapp):
    tv = DiffTextView("left", view_colors("light"))
    tv.resize(400, 300)
    tv.show()
    tv.set_result(_foldable_result())  # 未接投影 → 恒等路径
    assert tv.visible_count() == 14  # 计数 = total,不物化列表
    assert tv.row_to_visible_index(9) == 9  # 逻辑行 → 可见索引 = 恒等
    assert tv.visible_index_to_row(9) == 9  # 可见索引 → 逻辑行 = 恒等
    assert tv._visible_seq() == range(14)  # 恒等序列(range),非 list(range(total))
    assert not isinstance(tv._visible_seq(), list)
    assert tv.grab() and not tv.grab().isNull()  # 绘制路径直接吃恒等序列无异常


# ---- 会话级:应用折叠 / 导航自动展开 / 重算重放 ----

def test_session_apply_fold_on_result(qapp, tmp_path):
    s = _session(tmp_path)
    res = _foldable_result()
    s.text_view.set_result(res)
    assert s.fold.segments == []  # set_result 不自动折叠
    s.apply_fold(3)
    assert s.fold.segments == [(1, 6), (7, 13)]
    assert s.fold.total == 14
    assert s.text_view._visible_items() == [0, (1, 6), 6, (7, 13), 13]  # ≥阈值段收拢
    s.expand_all()
    assert s.text_view._visible_items() == list(range(14))
    s.collapse_all()
    assert s.text_view._visible_items() == [0, (1, 6), 6, (7, 13), 13]
    assert s.jump_diff(1) == 0  # 折叠态下导航仍可达


def test_session_rerun_replays_fold_keeps_expanded_anchor(qapp, tmp_path):
    s = _session(tmp_path)
    s.text_view.set_result(_foldable_result())
    s.apply_fold(3)
    s.fold.toggle(1)  # 用户展开段起点 1
    s.set_result(_foldable_result(n_tail=7))  # 重算(session 级,尾部重放折叠)
    assert s.fold.segments == [(1, 6), (7, 14)]  # set_result 尾部按已记阈值重放
    assert not s.fold.is_collapsed(1)  # 展开锚保持
    assert s.fold.is_collapsed(7)
    assert s.text_view._visible_items() == [0, 1, 2, 3, 4, 5, 6, (7, 14), 14]


def test_jump_auto_expands_calls_ensure_row_visible(qapp, tmp_path, monkeypatch):
    s = _session(tmp_path)
    s.text_view.set_result(_foldable_result())
    s.apply_fold(3)
    calls = []
    orig = s.fold.ensure_row_visible
    monkeypatch.setattr(
        s.fold, "ensure_row_visible", lambda row: (calls.append(row), orig(row))[1]
    )
    assert s.jump_diff(1) == 0  # 首个 hunk 落点
    assert calls == [0]  # 导航落点先走 ensure_row_visible(自动展开入口)
    assert s.jump_diff(1) == 6
    assert calls == [0, 6]


def test_editor_route_never_folds(qapp):
    s = TextCompareSession(
        view_colors("light"),
        SideSource.clipboard("a\nb\nc\n"),
        SideSource.clipboard("a\nB\nc\n"),
    )
    assert s.text_view is None and s.editor_view is not None
    s.apply_fold(3)  # 编辑器路由:不折叠
    assert s.fold.segments == []
    s.collapse_all()
    s.expand_all()  # no-op 不抛


# ---- 主窗接线:结果应用阈值 / 选项广播 / 全部展开收起动作 ----

def _mw_files(tmp_path):
    f = tmp_path / "l.txt"
    f.write_text(_foldable_text(), encoding="utf-8")
    g = tmp_path / "r.txt"
    g.write_text(_foldable_text(upper=True), encoding="utf-8")
    return str(f), str(g)


def test_text_done_applies_fold_with_option_threshold(qapp, tmp_path):
    w = MainWindow()
    l, r = _mw_files(tmp_path)
    w._create_text_session(SideSource.file(l), SideSource.file(r), kind=SessionKind.TEXT)
    _wait_until(
        lambda: bool(w._sessions) and w._sessions[0].text_view.left.result is not None,
        qapp,
    )
    s = w._sessions[0]
    assert s.fold.segments == [(1, 6), (7, 13)]  # _text_done 按默认阈值 3 应用
    assert s.text_view._visible_items() == [0, (1, 6), 6, (7, 13), 13]


def test_threshold_option_broadcast(qapp, tmp_path):
    w = MainWindow()
    l, r = _mw_files(tmp_path)
    w._create_text_session(SideSource.file(l), SideSource.file(r), kind=SessionKind.TEXT)
    _wait_until(
        lambda: bool(w._sessions) and w._sessions[0].text_view.left.result is not None,
        qapp,
    )
    s = w._sessions[0]
    dlg = OptionsDialog(dict(OPTION_DEFAULTS), on_preview=w._apply_options)
    dlg.set_option("appearance/fold_threshold", 6)  # 即时预览广播
    assert s.fold.segments == [(7, 13)]  # 5 行段不再达标
    dlg.set_option("appearance/fold_threshold", 2)
    assert s.fold.segments == [(1, 6), (7, 13)]  # 全部达标段收拢
    assert s.fold.is_collapsed(1) and s.fold.is_collapsed(7)


def test_expand_collapse_actions(qapp, tmp_path):
    w = MainWindow()
    assert not w.act_expand_all.isEnabled()  # 首页:无会话
    assert not w.act_collapse_all.isEnabled()
    l, r = _mw_files(tmp_path)
    w._create_text_session(SideSource.file(l), SideSource.file(r), kind=SessionKind.TEXT)
    _wait_until(
        lambda: bool(w._sessions) and w._sessions[0].text_view.left.result is not None,
        qapp,
    )
    s = w._sessions[0]
    assert w.act_expand_all.isEnabled() and w.act_collapse_all.isEnabled()
    w.act_expand_all.trigger()
    assert s.text_view._visible_items() == list(range(14))
    w.act_collapse_all.trigger()
    assert s.text_view._visible_items() == [0, (1, 6), 6, (7, 13), 13]
    # 编辑态(富视图已废弃)→ 折叠动作禁用
    s.set_view_mode("editing")
    w._update_action_context()
    assert not w.act_expand_all.isEnabled()
    s.set_view_mode("browse")
    w._rerun_session(s)
    _wait_until(
        lambda: s.text_view is not None and s.text_view.left.result is not None, qapp
    )
    w._update_action_context()
    assert w.act_expand_all.isEnabled()
