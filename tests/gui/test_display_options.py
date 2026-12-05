"""Task 6 显示控制:空白字符可视化 / 自动换行(两视图)/ Tab 宽度 + 富视图变高行虚拟化。

设计裁决(与任务报告同步):
- 选区仍存于 Task 5 的可见项域:wrap 下选中换行逻辑行 = 选中其全部视觉段;
- 行内 diff 背景与语法高亮 span 按原文本偏移映射到展开域后与视觉段求交裁剪:
  跨段 span 在每个相交段各画一份(像素级断言覆盖,不依赖具体字体度量);
- 显示变换仅在 show_ws 或 wrap 开启时走展开路径;双关时与旧路径逐字节一致
  (Task 5 恒等快速路径不回归:_visible_seq() 恒为 range)。
"""
import time

import pytest
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QTextOption
from PySide6.QtWidgets import QPlainTextEdit

from twinscope.core.types import Hunk, RowMapping, TextDiffResult
from twinscope.gui import main_window as mw
from twinscope.gui.blank_text_view import TextEditorView
from twinscope.gui.highlight_palette import highlight_palette
from twinscope.gui.options_dialog import OPTION_DEFAULTS, OptionsDialog
from twinscope.gui.session import (
    SessionKind,
    SideSource,
    TextCompareSession,
    TripleSession,
)
from twinscope.gui.text_view import DiffTextView, _layout_for, expand_tabs_visual
from twinscope.gui.theme import view_colors
from tests.gui.helpers import wait_until


def _view(w: int = 360, h: int = 200) -> DiffTextView:
    v = DiffTextView("left", view_colors("light"))
    v.resize(w, h)
    v.show()
    return v


def _identity_result(lines: list[str]) -> TextDiffResult:
    mapping = [RowMapping(i, i, -1) for i in range(len(lines))]
    return TextDiffResult(list(lines), list(lines), [], mapping, True, len(lines), 0)


def _color_bands(img, rgba: int, lh: int) -> tuple[set[int], int]:
    """扫描图像:返回等于 rgba 的像素所在段带号集合(y // lh)与总命中数。"""
    bands: set[int] = set()
    hits = 0
    for y in range(img.height()):
        for x in range(img.width()):
            if img.pixel(x, y) == rgba:
                bands.add(y // lh)
                hits += 1
    return bands, hits


# ---- 1. expand_tabs_visual 纯函数矩阵 ----

def test_expand_tabs_no_ws_aligns_to_stops():
    assert expand_tabs_visual("a\tb", 4, False) == "a   b"  # 展开至下一制表位
    assert expand_tabs_visual("ab\tc", 4, False) == "ab  c"
    assert expand_tabs_visual("\tx", 4, False) == "    x"  # 行首制表位
    assert expand_tabs_visual("abcd\tx", 4, False) == "abcd    x"  # 恰在位上 → 整个 tab 宽
    assert expand_tabs_visual("a b", 4, False) == "a b"  # 不显示空白 → 空格原样


def test_expand_tabs_ws_symbols_and_eol_mark():
    assert expand_tabs_visual("a b", 4, True) == "a·b"  # 空格 → ·
    assert expand_tabs_visual("\t", 4, True) == "→···"  # tab → → + · 填充至制表位
    assert expand_tabs_visual("a\tb", 4, True) == "a→··b"
    assert expand_tabs_visual("a\tb", 2, True) == "a→b"  # tab_w=2 → 恰占一列
    assert expand_tabs_visual("a b", 4, True, "¶") == "a·b¶"  # 行尾标记追加
    assert expand_tabs_visual("a b", 4, False, "¶") == "a b¶"  # 标记与空白符号独立
    assert expand_tabs_visual("", 4, True, "¶") == "¶"


# ---- 2. _layout_for 折行数矩阵 ----

def test_layout_for_line_count_matrix(qapp):  # QFontMetricsF 需要 QApplication 就绪
    fm = QFontMetricsF(QFont("Consolas", 10))
    exact = sum(fm.horizontalAdvance(c) for c in "a" * 10)  # 10 字符恰宽
    assert _layout_for(["", "a" * 10, "a" * 11, "a" * 100], exact, 4, fm) == [1, 1, 2, 10]
    # 空行 / 恰宽 / 超宽 / 超长(每 10 字符一段 → 10 段)
    assert _layout_for(["\t"], exact, 4, fm) == [1]  # tab 展开后 4 空格恰宽


# ---- 3. wrap 滚动:像素域 + 水平条禁用 + 关闭后恒等快速路径 ----

def test_wrap_scroll_pixel_units_and_horizontal_disabled(qapp):
    v = _view(360, 200)
    lines = ["x" * 1500, "short", "y" * 1500]
    res = _identity_result(lines)
    v.set_result(res)
    lh = v.line_height
    # 未开启:恒等旧行为(可见项单位)
    assert isinstance(v._visible_seq(), range)
    assert v.verticalScrollBar().maximum() == res.total_rows - 1
    v.set_display(False, True, 4)
    assert v._height_of(0) >= 5  # 长行折成多视觉行
    assert v.verticalScrollBar().maximum() > res.total_rows * lh  # 像素域,变高生效
    assert v.horizontalScrollBar().maximum() == 0  # wrap 下水平条禁用
    v.scroll_to_row(2)  # 逻辑行 → 像素 → 可见项往返一致(导航语义不变)
    assert v.first_row == 2
    assert not v.grab().isNull()  # wrap 绘制路径无异常
    v.set_display(False, False, 4)
    assert v.verticalScrollBar().maximum() == res.total_rows - 1  # 关闭回可见项单位
    assert isinstance(v._visible_seq(), range)  # Task 5 恒等快速路径保持
    assert not isinstance(v._visible_seq(), list)
    assert not v.grab().isNull()
    assert v.horizontalScrollBar().maximum() > 0  # nowrap 长行水平条恢复可用


# ---- 4. 折叠 × wrap:折叠条恒 1 视觉行,像素二分 ----

def test_wrap_with_fold_projection_bar_stays_one_row(qapp):
    v = _view(360, 200)
    lines = ["a" * 800, "r1", "r2", "r3", "r4", "r5", "b", "r7"]
    v.set_result(_identity_result(lines))
    v.set_visible_provider(lambda: [0, (1, 6), 6, 7])
    v.set_display(False, True, 4)
    lh = v.line_height
    items = v._visible_seq()
    assert v._item_height(1, items) == 1  # 折叠条恒 1 视觉行
    pre = v._ensure_prefix(items)
    assert pre[1] == v._height_of(0) * lh  # 第 2 项起点 = 行 0 全部视觉行
    assert pre[2] == pre[1] + lh  # 折叠条只占 1 行像素
    assert v._item_at_px(pre[1], pre, 4) == 1  # 像素 → 可见项二分
    assert v._item_at_px(pre[2] + 1, pre, 4) == 2
    # 滚到底(末 3 项各 1 视觉行 → 折叠条落回视口内):条带内取点仍是折叠条项
    sb = v.verticalScrollBar()
    sb.setValue(sb.maximum())
    y_bar = v.viewport().height() - 3 * lh
    assert y_bar >= 0
    assert v._vis_index_at_y(y_bar) == 1
    assert v._vis_index_at_y(y_bar + lh // 2) == 1
    assert not v.grab().isNull()  # wrap × 折叠条绘制无异常


# ---- 5. wrap 下选区:整逻辑行选区(可见项域) ----

def test_wrap_selection_covers_whole_logical_row(qapp):
    v = _view(360, 200)
    v.set_result(_identity_result(["L" * 800, "second"]))
    v.set_display(False, True, 4)
    lh = v.line_height
    h0 = v._height_of(0)
    assert h0 >= 3
    assert v._vis_index_at_y(lh + lh // 2) == 0  # 第 2 视觉行内命中 → 逻辑行 0
    assert v._vis_index_at_y(h0 * lh + lh // 2) == 1  # 行 0 视觉末行之后 → 行 1
    v.select_rows(0, 0)
    assert v.selection() == (0, 0)
    assert v.copy_selection() == "L" * 800  # 选中换行行 = 复制整逻辑行


# ---- 6. 显示变换关 = 旧行为;开 = 展开渲染冒烟(brief 矩阵项 1) ----

def test_show_ws_nowrap_paint_smoke_and_layout(qapp):
    v = _view()
    lines = ["a b\tc\n"]
    res = TextDiffResult(lines, lines, [], [RowMapping(0, 0, -1)], True)
    v.set_result(res)
    v.set_language("python")  # 高亮与空白符号叠加不崩
    v.set_display(True, False, 4)
    assert v._row_layout(0)[0] == "a·b→c¶"  # 渲染文本已展开(符号 + 行尾标记)
    assert v._row_layout(0)[1] == [0, 1, 2, 3, 4, 5]  # 原偏移 → 展开域映射
    assert not v.grab().isNull()
    v.set_display(False, False, 4)
    assert v._row_layout(0)[0] == "a b\tc"  # 关闭后按原文本渲染(默认无行为变化)
    assert not v.grab().isNull()


# ---- 7. 行内 diff 背景:跨段 span 在每个相交视觉段各画一份 ----

def test_wrapped_inline_bg_covers_both_visual_pieces(qapp):
    v = _view(360, 200)
    left = "AAA " + "K" * 600 + " BBB\n"
    right = "ZZZ " + "L" * 600 + " QQQ\n"
    res = TextDiffResult([left], [right], [Hunk(0, 1, 0, 1)], [RowMapping(0, 0, 0)])
    v.set_result(res)
    v.set_display(True, True, 4)
    lh = v.line_height
    assert v._height_of(0) >= 3  # 行确实折成多段
    bands, _hits = _color_bands(v.grab().toImage(),
                                QColor(view_colors("light").inline_left).rgba(), lh)
    assert len(bands) >= 2  # 行内背景落在 ≥2 个视觉段(不只在首段)


# ---- 8. 语法高亮 span:落在换行续段上且不越界画回首段 ----

def test_highlight_span_visible_on_wrapped_continuation(qapp):
    v = _view(360, 200)
    left = "x = 1 " + "a" * 200 + "  # tail comment\n"
    v.set_result(TextDiffResult([left], [left], [], [RowMapping(0, 0, -1)], True))
    v.set_language("python")
    v.set_display(False, True, 4)
    lh = v.line_height
    E, _starts, breaks = v._row_layout(0)
    assert len(breaks) > 1 and breaks[1] < E.index("#")  # 注释整体在首折点之后
    bands, hits = _color_bands(v.grab().toImage(),
                               QColor(highlight_palette("light")["comment"]).rgba(), lh)
    assert hits > 0, "注释色应出现在画面上"
    assert all(b >= 1 for b in bands), "注释色不得画回首段(续段裁剪)"


# ---- 9. 编辑器视图:QTextOption flags / WordWrapMode / tabStopDistance ----

def test_editor_set_display_flags_wrap_tabstop(qapp):
    v = TextEditorView(view_colors("light"), (True, "a\tb\n"), (True, ""))
    e = v.left_edit
    v.set_display(True, True, 8)
    assert e.wordWrapMode() == QTextOption.WrapMode.WordWrap
    assert e.lineWrapMode() == QPlainTextEdit.LineWrapMode.WidgetWidth
    assert e.tabStopDistance() == pytest.approx(8 * e.fontMetrics().horizontalAdvance(" "))
    flags = e.document().defaultTextOption().flags()
    assert flags & QTextOption.Flag.ShowTabsAndSpaces
    assert flags & QTextOption.Flag.ShowLineAndParagraphSeparators
    r = v.right_edit  # 右侧同套
    assert r.document().defaultTextOption().flags() & QTextOption.Flag.ShowTabsAndSpaces
    v.set_display(False, False, 4)  # 关回复原 NoWrap
    assert e.wordWrapMode() == QTextOption.WrapMode.NoWrap
    assert e.lineWrapMode() == QPlainTextEdit.LineWrapMode.NoWrap
    flags = e.document().defaultTextOption().flags()
    assert not (flags & QTextOption.Flag.ShowTabsAndSpaces)
    assert not (flags & QTextOption.Flag.ShowLineAndParagraphSeparators)


# ---- 10. 会话广播:两路由生效;路由重建后按缓存值套用 ----

def test_session_set_display_options_both_routes(qapp, tmp_path):
    f = tmp_path / "a.py"
    f.write_text("x = 1\n", encoding="utf-8")
    g = tmp_path / "b.py"
    g.write_text("y = 2\n", encoding="utf-8")
    rich = TextCompareSession(view_colors("light"),
                              SideSource.file(str(f)), SideSource.file(str(g)))
    rich.set_display_options(True, False, 6)
    assert rich.text_view.left._display == (True, False, 6)
    assert rich.text_view.right._display.show_ws is True
    ed = TextCompareSession(view_colors("light"),
                            SideSource.clipboard("a\n"), SideSource.clipboard("b\n"))
    ed.set_display_options(True, True, 8)
    assert ed.editor_view.left_edit.wordWrapMode() == QTextOption.WrapMode.WordWrap
    assert ed.editor_view.right_edit.tabStopDistance() == pytest.approx(
        8 * ed.editor_view.right_edit.fontMetrics().horizontalAdvance(" "))


def test_session_display_options_survive_route_rebuild(qapp, tmp_path):
    f = tmp_path / "a.py"
    f.write_text("x = 1\n", encoding="utf-8")
    g = tmp_path / "b.py"
    g.write_text("y = 2\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"),
                           SideSource.file(str(f)), SideSource.file(str(g)))
    s.set_display_options(True, True, 8)
    s.set_view_mode("editing")  # 重建为编辑器视图 → 缓存值套用
    assert s.editor_view.left_edit.wordWrapMode() == QTextOption.WrapMode.WordWrap
    s.set_view_mode("browse")  # 重建富视图 → 缓存值套用
    assert s.text_view.left._display == (True, True, 8)


def test_triple_session_broadcasts_to_all_panes(qapp):
    s = TripleSession(view_colors("light"), ("a", "b", "c"))
    s.set_display_options(True, False, 6)
    assert all(p._display == (True, False, 6) for p in s.triple_view.panes)


# ---- 11. 主窗接线:选项广播 + 新会话按持久化选项套用 ----

def test_main_window_broadcasts_display_options(qapp, tmp_path):
    w = mw.MainWindow()
    f = tmp_path / "l.txt"
    f.write_text("m0\nm1\nm2\nm3\nm4\n", encoding="utf-8")
    g = tmp_path / "r.txt"
    g.write_text("M0\nM1\nM2\nM3\nM4\n", encoding="utf-8")
    w._create_text_session(SideSource.file(str(f)), SideSource.file(str(g)),
                           kind=SessionKind.TEXT)
    wait_until(
        lambda: bool(w._sessions) and w._sessions[0].text_view.left.result is not None, qapp
    )
    opts = dict(OPTION_DEFAULTS)
    opts["appearance/show_whitespace"] = True
    opts["appearance/wrap"] = True
    opts["appearance/tab_width"] = 6
    w._apply_options(opts)
    tv = w._sessions[0].text_view
    assert tv.left._display == (True, True, 6)
    assert tv.left.horizontalScrollBar().maximum() == 0  # wrap 下水平条禁用
    w._apply_options(dict(OPTION_DEFAULTS))  # 广播关回 → 滚动回可见项域
    assert tv.left.verticalScrollBar().maximum() == tv.left.visible_count() - 1
    assert not tv.left.grab().isNull()


def test_new_session_applies_persisted_display_options(qapp, tmp_path):
    mw._settings().setValue("appearance/wrap", True)  # autouse fixture 已隔离 QSettings
    w = mw.MainWindow()
    # 编辑器路由(clipboard):创建即按持久化选项套用
    w._create_text_session(SideSource.clipboard("a\n"), SideSource.clipboard("b\n"))
    assert w._sessions[0].editor_view.left_edit.wordWrapMode() == QTextOption.WrapMode.WordWrap
    # 富路由:同上
    f = tmp_path / "l.txt"
    f.write_text("x\n", encoding="utf-8")
    g = tmp_path / "r.txt"
    g.write_text("y\n", encoding="utf-8")
    w._create_text_session(SideSource.file(str(f)), SideSource.file(str(g)),
                           kind=SessionKind.TEXT)
    wait_until(lambda: w._sessions[1].text_view.left.result is not None, qapp)
    assert w._sessions[1].text_view.left._display.wrap is True


def test_settings_roundtrip_bool_and_int_types(qapp, tmp_path):
    """load_options 对三键的类型还原(bool/bool/int)与 OPTION_DEFAULTS 对齐。"""
    mw._settings().setValue("appearance/wrap", True)
    mw._settings().setValue("appearance/tab_width", 6)
    o = mw.load_options()
    assert o["appearance/show_whitespace"] is False
    assert o["appearance/wrap"] is True
    assert o["appearance/tab_width"] == 6


# ---- 12. 选项对话框控件 ----

def test_display_option_controls_and_preview(qapp):
    calls = []
    dlg = OptionsDialog(dict(OPTION_DEFAULTS), on_preview=lambda o: calls.append(o))
    assert dlg.chk_show_ws.isChecked() is False
    assert dlg.chk_wrap.isChecked() is False
    assert dlg.spin_tab_width.minimum() == 2
    assert dlg.spin_tab_width.maximum() == 8
    assert dlg.spin_tab_width.value() == 4
    dlg.chk_show_ws.setChecked(True)  # 即时预览(广播)
    assert calls and calls[-1]["appearance/show_whitespace"] is True
    dlg.spin_tab_width.setValue(6)
    assert calls[-1]["appearance/tab_width"] == 6
    dlg.chk_wrap.setChecked(True)
    assert calls[-1]["appearance/wrap"] is True
    assert dlg.result_options()["appearance/show_whitespace"] is True


def test_option_defaults_snapshot_has_display_keys():
    """快照同步(test_options.py DEFAULTS 需同步三键;此处就地复断言一次)。"""
    assert OPTION_DEFAULTS["appearance/show_whitespace"] is False
    assert OPTION_DEFAULTS["appearance/wrap"] is False
    assert OPTION_DEFAULTS["appearance/tab_width"] == 4


# ---- 终审 I2:wrap 增量布局 —— 首屏/resize 只折算视口附近,随滚动按需续延 ----


def _wide_20k_result(n_rows: int = 20000) -> TextDiffResult:
    line = "x" * 200 + "\n"
    lines = [line] * n_rows
    mapping = [RowMapping(i, i, -1) for i in range(len(lines))]
    return TextDiffResult(lines, lines, [], mapping, True, len(lines), 0)


def test_wrap_incremental_layout_first_paint_bounded(qapp):
    """终审 I2:wrap 首屏只折算视口附近(20000 行长行不再整篇 eager 折行)。"""
    v = _view(1000, 600)
    res = _wide_20k_result()
    v.set_result(res)
    v.set_display(False, True, 4)
    assert v._px_n < 1000, f"首屏折算行数应有界(实测 {v._px_n}/20000)"
    assert len(v._lay_cache) == v._px_n, "折行缓存与前缀同界"
    t0 = time.perf_counter()
    v.grab()  # 首次绘制
    dt = time.perf_counter() - t0
    assert v._px_n < 1000, "首绘后仍应有界(不随绘制整篇展开)"
    assert dt < 2.0, f"20k 行 wrap 首绘应毫秒级(实测 {dt:.2f}s;修复前 ~27s)"


def test_wrap_incremental_layout_extends_on_scroll(qapp):
    """滚动进未折算区 → 前缀按需续延;滚到底 → 全量折算且上限收敛为精确值。

    文档用 2000 行(缩放不变量:续延/收敛逻辑与行数无关;20k 级首绘开销
    由 first_paint_bounded 的计时断言单独覆盖)。
    """
    v = _view(1000, 600)
    res = _wide_20k_result(2000)
    v.set_result(res)
    v.set_display(False, True, 4)
    v.grab()
    n0 = v._px_n
    sb = v.verticalScrollBar()
    sb.setValue(sb.maximum() // 2)
    v.grab()
    n1 = v._px_n
    assert n0 < n1 < res.total_rows, f"滚动向未折算区 → 前缀续延且不整篇展开({n0}→{n1})"
    sb.setValue(sb.maximum())  # 滚到底
    qapp.processEvents()
    v.grab()
    assert v._px_n == res.total_rows, "到底后全量折算(平均高估计上限一次收敛为精确值)"


def test_wrap_resize_relayouts_only_viewport(qapp):
    """终审 I2:resize 只重折视口附近(修复前每次 resize 整篇重建 ~27s)。"""
    v = _view(1000, 600)
    res = _wide_20k_result()
    v.set_result(res)
    v.set_display(False, True, 4)
    v.grab()
    v.resize(1200, 800)
    qapp.processEvents()
    v.grab()
    assert v._px_n < 1000, f"resize 后折算行数应有界(实测 {v._px_n}/20000)"


def test_wrap_scroll_to_row_beyond_computed_extent(qapp):
    """索引需求按需续延:跳转远端行仍精确定位(前缀顺序补齐到该行为止)。"""
    v = _view(600, 200)
    v.set_result(_identity_result(["r"] * 500))
    v.set_display(False, True, 4)
    v.scroll_to_row(400)
    qapp.processEvents()
    assert v.first_row == 400, "远端跳转精确定位"
    assert v._px_n >= 401, "前缀至少补齐到目标行(滚动条续延可超出视口覆盖)"
