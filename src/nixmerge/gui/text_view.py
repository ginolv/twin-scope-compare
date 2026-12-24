"""自绘只读文本比较视图:QAbstractScrollArea + QPainter 按视口绘制(spec §5.3)。

Task 6 显示控制:空白字符可视化 / 自动换行(变高行虚拟化)/ Tab 宽度。
显示变换(show_ws 或 wrap)开启时行文本经 ``expand_map`` 展开;span 按原偏移
映射到展开域后与视觉段求交裁剪。双关时绘制与旧实现逐字节一致,Task 5 的
恒等快速路径(_visible_seq()=range,零分配)不回归。
"""
from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from itertools import chain
from typing import NamedTuple

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QHBoxLayout, QWidget

from ..core.diff.inline import InlineSpanCache, strip_eol
from ..core.diff.postprocess import move_pairs
from ..core.types import Granularity, RowMapping, TextDiffResult
from .find_bar import first_match, make_regex
from .folding import FoldSeg, fold_bar_label
from .gutter import CenterGutter
from .highlight_palette import highlight_palette
from .overview_bar import OverviewBar
from .theme import ViewColors, theme_name_of


class DisplayOptions(NamedTuple):
    """显示控制三项(选项键 appearance/show_whitespace / wrap / tab_width)。"""

    show_ws: bool = False
    wrap: bool = False
    tab_w: int = 4


_WRAP_CHUNK = 200  # wrap 像素前缀续延块大小(逻辑行):首屏只折 ~一块,滚动按需续延


def expand_map(
    text: str, tab_w: int, show_ws: bool, eol_mark: str = ""
) -> tuple[str, list[int]]:
    """expand_tabs_visual 的核心:返回(展开文本, 原字符 i → 展开偏移映射)。

    starts 长度 = len(text)+1(末位哨兵 = 原文本在展开域的终点,不含 eol_mark),
    span(原偏移对)据此映射后仍指向自己那几个字符的视觉展开。
    """
    out: list[str] = []
    starts: list[int] = []
    col = 0
    for ch in text:
        starts.append(len(out))
        if ch == "\t":
            if show_ws:
                out.append("→")
                col += 1
                pad = tab_w - (col - 1) % tab_w - 1
                if pad > 0:
                    out.append("·" * pad)
                col += pad
            else:
                nxt = (col // tab_w + 1) * tab_w
                out.append(" " * (nxt - col))
                col = nxt
        elif ch == " " and show_ws:
            out.append("·")
            col += 1
        else:
            out.append(ch)
            col += 1
    starts.append(len(out))
    return "".join(out) + eol_mark, starts


def expand_tabs_visual(text: str, tab_w: int, show_ws: bool, eol_mark: str = "") -> str:
    """渲染文本变换:tab 按制表位展开;show_ws 时空格→·、tab→→,行尾追加 eol_mark。"""
    return expand_map(text, tab_w, show_ws, eol_mark)[0]


def _wrap_breaks(text: str, width: float, fm: QFontMetricsF) -> list[int]:
    """贪心折行切分:返回段边界 [0, e1, …, len(text)](段 = 相邻边界切片)。

    逐字符累计宽度,``cur + cw > width 且 cur > 0`` 即断 —— 与绘制切分共用
    同一宽度语义(_height_of 与 paint 不可能产生两套折行,申报点)。
    """
    breaks = [0]
    cur = 0.0
    for i, ch in enumerate(text):
        cw = fm.horizontalAdvance(ch)
        if cur + cw > width and cur > 0:
            breaks.append(i)
            cur = cw
        else:
            cur += cw
    breaks.append(len(text))
    return breaks


def _layout_for(texts, width, tab_w: int, fm: QFontMetricsF) -> list[int]:
    """纯函数:各文本在给定宽下的视觉行数(空行=1、恰宽=1、超宽=2、超长=多)。"""
    return [
        len(_wrap_breaks(expand_tabs_visual(t, tab_w, False), width, fm)) - 1
        for t in texts
    ]


class DiffTextView(QAbstractScrollArea):
    jump_requested = Signal(int)  # +1 下一个差异 / -1 上一个
    fold_clicked = Signal(int)  # 折叠条点击(段起点锚);TextCompareView 统一翻转
    GUTTER_W = 72

    def __init__(self, side: str, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        assert side in ("left", "right")
        self._side = side
        self._colors = colors
        self._result: TextDiffResult | None = None
        self._font = QFont("Consolas", 10)
        self._metrics = QFontMetricsF(self._font)
        self._lh = max(1, int(self._metrics.height()))
        self._sel: tuple[int, int] | None = None
        self._sibling: DiffTextView | None = None
        self._inline = InlineSpanCache()
        self._hunk_rows: list[int] = []
        # 折叠投影(Task 5):fn() -> list[int | FoldSeg] | None;None=全量旧行为
        self._visible_provider = None
        # 语法高亮(Task 2):语言 + 懒 span 缓存 + set_language 时一次缓存的配色
        self._theme_name = theme_name_of(colors)
        self._lang: str | None = None
        self._hl_cache: dict[int, list[tuple[int, int, str]]] = {}
        self._hl_colors: dict[str, str] | None = None
        # 显示控制(Task 6):默认全关 = 旧行为;布局缓存按需懒建
        self._display = DisplayOptions()
        # 行号开关(五期菜单细化):默认开 = 旧行为(gutter 恒画);折行宽参与计算
        self._show_lineno = True
        # 行内差异选项(四期 T7):粒度(InlineSpanCache 构造参数)+ 显示开关
        self._show_inline = True
        # 移动块/相似配对渲染标记(四期 T7;set_result 单点预计算,渲染零重复计算):
        # _moved_rows 为本侧屏行集;_pair_counterpart 为本侧原文行号 → 对侧原文行号
        self._moved_rows: set[int] = set()
        self._pair_counterpart: dict[int, int] = {}
        self._lay_cache: dict[int, tuple[str, list[int] | None, list[int]]] = {}
        # 可见项像素前缀和(wrap 域;终审 I2 增量懒建):_px_prefix[i] = 前 i 项总高,
        # 仅折算到需要处为止,_px_n = 已折算项数 —— 20k 行文档首屏/resize 不再整篇折行
        self._px_prefix: list[int] = [0]
        self._px_n = 0
        self._lay_width = -1  # 上次布局用的视口宽(变化即失效)
        self.verticalScrollBar().setSingleStep(1)
        self.verticalScrollBar().setPageStep(10)
        self.verticalScrollBar().valueChanged.connect(self._on_vscroll)  # 终审 I2:滚动续延
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ---- 数据与外观 ----
    @property
    def result(self) -> TextDiffResult | None:
        return self._result

    def set_result(self, result: TextDiffResult | None) -> None:
        self._result = result
        self._inline.clear()
        self._hl_cache.clear()  # 行内容已换,旧结果的高亮 span 全部失效
        self._sel = None
        self._hunk_rows = []
        self._compute_render_marks()  # 四期 T7:moved 屏行集 + 相似配对行号映射
        self._invalidate_layout()  # 行文本已换 → 布局缓存与像素前缀全部失效
        if result is not None:
            for i in range(len(result.hunks)):
                rr = result.row_for_hunk(i)
                if rr >= 0:
                    self._hunk_rows.append(rr)
        self._relayout_scroll()  # 投影时高度=可见项数;未接投影=total-1(恒等旧行为)
        self.verticalScrollBar().setValue(0)  # 新比较回到顶部
        self.horizontalScrollBar().setRange(0, 0)
        self.viewport().update()

    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        self._theme_name = theme_name_of(colors)
        if self._lang is not None:  # 已启用高亮 → 配色随主题刷新(set_language 时缓存一次)
            self._hl_colors = highlight_palette(self._theme_name)
        self.viewport().update()

    # ---- 语法高亮(Task 2:懒 span,只对请求行做词法并缓存) ----
    def set_language(self, lang: str | None) -> None:
        self._lang = lang
        self._hl_colors = highlight_palette(self._theme_name) if lang else None
        self._hl_cache.clear()
        self.viewport().update()

    def highlight_spans_for_row(self, row: int) -> list[tuple[int, int, str]]:
        """返回该屏行的高亮 span [(start,end,类别)],懒计算并缓存;未启用语言返回 []。"""
        if self._lang is None or self._result is None:
            return []
        if not (0 <= row < self._result.total_rows):
            return []
        hit = self._hl_cache.get(row)
        if hit is not None:
            return hit
        from .editor_highlighter import lex_spans

        r = self._result
        m = r.mapping[row]
        ln = m.left if self._side == "left" else m.right
        spans: list[tuple[int, int, str]] = []
        if ln is not None:
            source = r.left_lines if self._side == "left" else r.right_lines
            text = strip_eol(source[ln])
            try:
                from pygments.lexers import get_lexer_by_name

                spans = lex_spans(text, get_lexer_by_name(self._lang))
            except Exception:  # noqa: BLE001 — 词法失败该行不染色
                spans = []
        self._hl_cache[row] = spans
        return spans

    def set_font(self, family: str, point_size: int) -> None:
        self._font = QFont(family, point_size)
        self._metrics = QFontMetricsF(self._font)
        self._lh = max(1, int(self._metrics.height()))
        self._invalidate_layout()  # 度量已变 → 折行数/像素前缀失效
        self._relayout_scroll()
        self.viewport().update()

    # ---- 渲染标记(四期 T7):移动块屏行 + 相似配对行号(引擎后处理消费面) ----
    def _compute_render_marks(self) -> None:
        """按侧预计算 moved 屏行集与相似配对行号映射(set_result 单点)。

        约束①:result.moved 仅左域行号,右侧若按其染会与右侧行号数值碰撞 ——
        右侧必须经 move_pairs(mapping, get_line) 取双侧段对后用右段行号。
        约束②:引擎 pairs 按原始行(非归一行)评估;本映射只存行号,渲染取行
        同源用 left_lines/right_lines 原文,评估口径一致。
        """
        self._moved_rows = set()
        self._pair_counterpart = {}
        r = self._result
        if r is None:
            return
        if self._side == "left":
            if r.moved:
                self._moved_rows = {
                    i for i, m in enumerate(r.mapping)
                    if m.left is not None and m.left in r.moved
                }
            self._pair_counterpart = dict(r.pairs)
            return
        if r.moved:
            right_moved: set[int] = set()

            def get_line(is_left: bool, i: int) -> str:
                return (r.left_lines if is_left else r.right_lines)[i]

            for _d, s in move_pairs(r.mapping, get_line):  # 约束①:双侧段对取右段
                right_moved.update(s)
            self._moved_rows = {
                i for i, m in enumerate(r.mapping)
                if m.right is not None and m.right in right_moved
            }
        self._pair_counterpart = {v: k for k, v in r.pairs.items()}  # 右侧逆向:右→左

    # ---- 显示控制(Task 6):空白符号 / 自动换行 / Tab 宽度 ----
    def set_display(self, show_ws: bool, wrap: bool, tab_w: int) -> None:
        """套用显示选项;布局缓存失效并重排滚动(wrap 开 → 水平条禁用)。"""
        self._display = DisplayOptions(bool(show_ws), bool(wrap), int(tab_w))
        self._invalidate_layout()
        self._relayout_scroll()
        self.viewport().update()

    # ---- 行号开关(五期菜单细化):gutter 宽随开关变化,折行/绘制/文本 x 全部经 gutter_w 取值 ----
    @property
    def gutter_w(self) -> int:
        """行号装订线当前宽度(开 = GUTTER_W,关 = 0)。"""
        return self.GUTTER_W if self._show_lineno else 0

    def set_show_lineno(self, on: bool) -> None:
        """行号显隐;折行文本区宽随 gutter 消失而变宽,必须整布局缓存失效并重排。"""
        self._show_lineno = bool(on)
        self._invalidate_layout()
        self._relayout_scroll()
        self.viewport().update()

    def set_inline_options(self, granularity: str, show: bool) -> None:
        """行内差异选项(四期 T7):换粒度重建 span 缓存并重绘;show=False 不画行内背景。

        换粒度必须整缓存重建(旧粒度的 span 与新粒度逐 span 不对应,复用会错位),
        故替换 InlineSpanCache 实例而非 clear()。
        """
        g = Granularity.CHAR if str(granularity) == "char" else Granularity.WORD
        if g is not self._inline.granularity:
            self._inline = InlineSpanCache(g)
        self._show_inline = bool(show)
        self.viewport().update()

    def _invalidate_layout(self) -> None:
        """行布局缓存与可见项像素前缀全部失效(结果/字体/显示/宽度变化)。"""
        self._lay_cache.clear()
        self._reset_prefix()

    def _reset_prefix(self) -> None:
        """像素前缀归零(前缀/布局域变化;_lay_cache 是否一并失效由调用方定夺)。"""
        self._px_prefix = [0]
        self._px_n = 0

    def _check_width(self) -> None:
        """视口宽变化 → 折行数全失效(含滚动条隐现引起的间接变化)。"""
        w = self.viewport().width()
        if w != self._lay_width:
            self._lay_width = w
            self._invalidate_layout()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._check_width()
        self._relayout_scroll()

    # ---- 变高行布局缓存(Task 6):懒逐行折段 + 前缀和 + 像素↔可见项二分 ----
    def _row_layout(self, row: int) -> tuple[str, list[int] | None, list[int]]:
        """行渲染布局缓存:(展开文本, 原偏移→展开偏移, 视觉段边界)。

        显示变换关 → (原文本, None, [0, len]) 与旧路径等价;开 → tab 按制表位
        展开(+空白符号/行尾标记),wrap 时再按视口文本区宽贪心折段。
        """
        self._check_width()
        hit = self._lay_cache.get(row)
        if hit is not None:
            return hit
        r = self._result
        text = ""
        cr_end = False
        if r is not None and 0 <= row < r.total_rows:
            m = r.mapping[row]
            ln = m.left if self._side == "left" else m.right
            if ln is not None:
                source = r.left_lines if self._side == "left" else r.right_lines
                raw = source[ln]
                # 引擎切行保留完整行尾(keepends):CRLF 行尾 "\r\n"、LF 行尾 "\n"
                cr_end = raw.endswith("\r\n")
                text = strip_eol(raw)
        d = self._display
        if d.show_ws or d.wrap:
            # 行尾符可视化区分(BUG 2 后续):CRLF 行(按 \n 切后尾残留 \r)= ↵¶,
            # LF 行 = ¶ —— 行尾符差异肉眼可辨(\r=↵ 与 tab=→、空格=· 同族箭头风格)
            mark = ("↵¶" if cr_end else "¶") if d.show_ws else ""
            e, starts = expand_map(text, d.tab_w, d.show_ws, mark)
            if d.wrap:
                w = max(1, self.viewport().width() - self.gutter_w - 6)
                lay = (e, starts, _wrap_breaks(e, w, self._metrics))
            else:
                lay = (e, starts, [0, len(e)])
        else:
            lay = (text, None, [0, len(text)])
        self._lay_cache[row] = lay
        return lay

    def _height_of(self, row: int) -> int:
        """逻辑行的视觉行数(wrap 关恒 1;开 = 折段数,懒算并缓存)。"""
        if not self._display.wrap:
            return 1
        return len(self._row_layout(row)[2]) - 1

    def _item_height(self, vi: int, items: Sequence[int | FoldSeg]) -> int:
        """可见项高度(视觉行数):折叠条恒 1,逻辑行 = _height_of。"""
        item = items[vi]
        if isinstance(item, tuple):
            return 1  # 折叠条恒 1 视觉行(wrap 叠加申报点)
        return self._height_of(item)

    def _ensure_prefix(
        self, items: Sequence[int | FoldSeg], upto_px: int | None = None,
        upto_index: int | None = None,
    ) -> list[int]:
        """可见项像素前缀和(终审 I2 增量懒建):prefix[i] = 前 i 项总高。

        已折算部分存于 _px_prefix/_px_n,失效(结果/字体/显示/宽度/投影变化)
        即归零重建。调用方给 ``upto_px``(像素需求;内部追加半屏余量)或
        ``upto_index``(索引需求)时按需续延,每块 ≤ _WRAP_CHUNK 行 —— 首屏/
        resize/逐屏滚动只折算视口附近,总开销随视口与滚动位有界(20k 行 ×
        长行首屏 ~27s → 毫秒级);两者都不给 = 全量折算(旧语义,小文档单测)。
        每项高度 ≥ 1*lh,故像素需求必然在 ≤ 全文档折算内收敛。
        """
        self._check_width()
        pre = self._px_prefix
        n = len(items)
        k = self._px_n
        lh = self._lh
        need_px: int | None = None
        if upto_px is not None:
            margin = self.visible_rows() * lh // 2
            need_px = int(upto_px) + margin
        need_n: int | None = None if upto_index is None else max(0, min(int(upto_index), n))
        while k < n:
            # 续延条件:无任何需求(旧全量语义)/ 索引需求未满 / 像素需求未覆盖
            cont = (need_n is None and need_px is None) \
                or (need_n is not None and k < need_n) \
                or (need_px is not None and pre[k] <= need_px)
            if not cont:
                break
            end = min(k + _WRAP_CHUNK, n)
            if need_px is None and need_n is not None:
                end = min(end, need_n)  # 纯索引需求:精确算到需求为止
            for i in range(k, end):
                pre.append(pre[-1] + self._item_height(i, items) * lh)
            k = end
        self._px_n = k
        return pre

    def _on_vscroll(self, _value: int) -> None:
        """wrap 滚动续延(终审 I2):前缀折算到新视口,估计上限随之修正(只增到精确)。"""
        if self._display.wrap:
            self._relayout_scroll()

    def _item_at_px(self, px: int, pre: list[int], n: int) -> int:
        """像素 → 可见项索引(前缀和二分,夹取到 [0, n))。"""
        return max(0, min(bisect_right(pre, px) - 1, n - 1))

    @property
    def line_height(self) -> int:
        return self._lh

    @property
    def first_row(self) -> int:
        """视口顶可见项索引(wrap 下自像素前缀二分换算;未接投影时即逻辑屏行)。"""
        if self._display.wrap:
            n = len(self._visible_seq())
            if n == 0:
                return 0
            val = self.verticalScrollBar().value()
            pre = self._ensure_prefix(self._visible_seq(), upto_px=val)  # 终审 I2:按需续延
            return self._item_at_px(val, pre, n)
        return self.verticalScrollBar().value()

    @property
    def first_logical_row(self) -> int:
        """视口顶可见项对应的逻辑屏行(折叠条项 → 段起点锚行)。"""
        return self.visible_index_to_row(self.first_row)

    def visible_rows(self) -> int:
        return max(1, self.viewport().height() // self._lh)

    # ---- 可见项投影(Task 5 折叠):provider 缺省 None = 全量旧行为 ----
    def set_visible_provider(self, fn) -> None:
        """设置可见项来源 fn() -> list[int | FoldSeg] | None;None 恢复旧全量行为。

        折叠条(FoldSeg)行的点击经 fold_clicked 上抛,由 TextCompareView 统一
        翻转控制器后调 refresh_projection 刷新两栏。
        """
        self._visible_provider = fn
        self._sel = None  # 可见域选区随投影失效
        self._reset_prefix()  # 投影变了 → 像素前缀失效(行高缓存仍有效)
        self._relayout_scroll()
        self.viewport().update()

    def refresh_projection(self) -> None:
        """投影内容变化(折叠/展开/重算)后:重排滚动范围并重绘(保持滚动位)。"""
        self._sel = None  # 选区存于可见项域,投影收缩/前移后旧索引指向别的行 → 失效
        self._reset_prefix()  # 投影变了 → 像素前缀失效(行高缓存仍有效)
        self._relayout_scroll()
        self.viewport().update()

    def _relayout_scroll(self) -> None:
        sb = self.verticalScrollBar()
        if self._display.wrap:
            # 变高行:滚动条改像素域(0..总视觉高-视口高);水平条禁用(已换行)。
            # 终审 I2:只把前缀折算到当前视口为止;未折算尾部按已折算平均行高估入
            # 上限(两段式:先估计后校正 —— 平均高收敛快,滚到底/End 一次即精确,
            # 下界 lh 估计会让上限随折算不断后退,End 永追不到底,弃用)。
            items = self._visible_seq()
            vh = max(1, self.viewport().height())
            pre = self._ensure_prefix(items, upto_px=sb.value() + vh)
            k = self._px_n
            total_px = pre[k]
            if 0 < k < len(items):
                total_px += int((len(items) - k) * pre[k] / k)
            elif k == 0:
                total_px += len(items) * self._lh
            sb.setRange(0, max(0, total_px - vh))
            sb.setSingleStep(self._lh)
            sb.setPageStep(vh)
            self.horizontalScrollBar().setRange(0, 0)
            return
        sb.setSingleStep(1)
        sb.setPageStep(10)
        sb.setRange(0, max(0, self.visible_count() - 1))

    # ---- 可见项来源:恒等快速路径(spec §5.3:逐帧路径零列表分配) ----
    def _projection(self) -> list[int | FoldSeg] | None:
        """投影可见项;未接投影(或投影未就绪)→ None(恒等旧行为)。"""
        if self._visible_provider is not None:
            items = self._visible_provider()
            if items is not None:
                return items
        return None

    def _total(self) -> int:
        """恒等路径的可见项总数(= 逻辑屏行总数)。"""
        return self._result.total_rows if self._result else 0

    def _visible_seq(self) -> Sequence[int | FoldSeg]:
        """绘制/复制/命中的可见项序列;恒等路径返回 range(零分配,不物化列表)。"""
        items = self._projection()
        return items if items is not None else range(self._total())

    def visible_items(self) -> list[int | FoldSeg]:
        """可见项列表快照(仅显式调用方;逐帧路径请走 _visible_seq/换算助手)。"""
        items = self._projection()
        return items if items is not None else list(range(self._total()))

    def visible_count(self) -> int:
        items = self._projection()
        return len(items) if items is not None else self._total()

    def row_to_visible_index(self, row: int) -> int:
        """逻辑屏行 → 可见项索引(二分);行落在折叠段内 → 该折叠条项索引。"""
        items = self._projection()
        if items is None:  # 恒等:逻辑行即可见索引(夹取,与全量二分同语义)
            total = self._total()
            return max(0, min(row, total - 1)) if total else 0
        lo, hi = 0, len(items)
        while lo < hi:
            mid = (lo + hi) // 2
            it = items[mid]
            s0 = it[0] if isinstance(it, tuple) else it
            if s0 <= row:
                lo = mid + 1
            else:
                hi = mid
        return max(0, lo - 1)

    def visible_index_to_row(self, vi: int) -> int:
        """可见项索引 → 逻辑屏行(折叠条项 → 段起点锚行)。"""
        items = self._projection()
        if items is None:  # 恒等:可见索引即逻辑行
            total = self._total()
            return max(0, min(vi, total - 1)) if total else 0
        if not items:
            return 0
        vi = max(0, min(vi, len(items) - 1))
        item = items[vi]
        return item[0] if isinstance(item, tuple) else item

    def scroll_to_row(self, row: int) -> None:
        """滚动到逻辑屏行(签名不变;内部换算可见项,wrap 下再换算为像素)。"""
        sb = self.verticalScrollBar()
        vi = self.row_to_visible_index(row)
        if self._display.wrap:
            # 终审 I2:索引需求按需续延(顺序补齐到该行为止,不整篇展开)
            pre = self._ensure_prefix(self._visible_seq(), upto_index=vi + 1)
            target = pre[vi] if vi < len(pre) else (pre[-1] if pre else 0)
        else:
            target = vi
        sb.setValue(max(sb.minimum(), min(sb.maximum(), target)))

    def scroll_centered(self, row: int) -> None:
        sb = self.verticalScrollBar()
        vi = self.row_to_visible_index(row)
        if self._display.wrap:
            pre = self._ensure_prefix(self._visible_seq(), upto_index=vi + 1)
            base = pre[vi] if vi < len(pre) else (pre[-1] if pre else 0)
            off = base - self.visible_rows() * self._lh // 3
        else:
            off = vi - self.visible_rows() // 3
        sb.setValue(max(sb.minimum(), min(sb.maximum(), off)))

    # ---- 垂直滚动步长(wrap=像素,nowrap=可见项) ----
    def _vstep(self) -> int:
        return self._lh if self._display.wrap else 1

    def _vpage(self) -> int:
        return self.visible_rows() * self._vstep()

    # ---- 差异导航 ----
    def next_diff_row(self, from_row: int) -> int | None:
        for rr in self._hunk_rows:
            if rr > from_row:
                return rr
        return None

    def prev_diff_row(self, from_row: int) -> int | None:
        prev: int | None = None
        for rr in self._hunk_rows:
            if rr >= from_row:
                break
            prev = rr
        return prev

    # ---- 选择与复制(只读) ----
    def _vis_index_at_y(self, y: int) -> int:
        """y 像素 → 可见项索引(wrap:视口顶像素 + y 做前缀二分 → 整逻辑行选区)。"""
        n = self.visible_count()
        if n == 0:
            return 0
        if self._display.wrap:
            val = self.verticalScrollBar().value() + y
            pre = self._ensure_prefix(self._visible_seq(), upto_px=val)  # 终审 I2:按需续延
            return self._item_at_px(val, pre, n)
        sb = self.verticalScrollBar()
        return max(0, min(sb.value() + y // self._lh, n - 1))

    def _row_at_y(self, y: int) -> int:
        """y 像素 → 逻辑屏行(折叠条行 → 段起点锚行)。"""
        return self.visible_index_to_row(self._vis_index_at_y(y))

    def select_rows(self, a: int, b: int) -> None:
        """选择逻辑屏行 [a, b](内部按可见项索引存储,签名不变)。"""
        self._sel = (self.row_to_visible_index(a), self.row_to_visible_index(b))
        self.viewport().update()
        if self._sibling is not None:
            self._sibling._sel = None
            self._sibling.viewport().update()

    def selection(self) -> tuple[int, int] | None:
        """归一化选区(可见项索引域;未接投影时即逻辑行域)。"""
        if self._sel is None:
            return None
        a, b = self._sel
        return (min(a, b), max(a, b))

    def copy_selection(self) -> str:
        if self._result is None or self._sel is None:
            return ""
        a, b = self.selection()
        r = self._result
        items = self._visible_seq()
        out: list[str] = []
        for vi in range(max(0, a), min(b, len(items) - 1) + 1):
            item = items[vi]
            if isinstance(item, tuple):
                continue  # 折叠条行不产生文本
            m = r.mapping[item]
            ln = m.left if self._side == "left" else m.right
            if ln is None:
                out.append("")
                continue
            source = r.left_lines if self._side == "left" else r.right_lines
            out.append(strip_eol(source[ln]))
        text = "\n".join(out)
        QApplication.clipboard().setText(text)
        return text

    def row_text(self, row: int) -> str:
        """该逻辑屏行的行文本(strip 行尾;填充行/越界 → 空串)。

        查找与复制共用同一取数路径,保证「所见即所查」。
        """
        r = self._result
        if r is None or not (0 <= row < r.total_rows):
            return ""
        m = r.mapping[row]
        ln = m.left if self._side == "left" else m.right
        if ln is None:
            return ""
        source = r.left_lines if self._side == "left" else r.right_lines
        return strip_eol(source[ln])

    # ---- 键盘 ----
    def keyPressEvent(self, ev) -> None:
        sb = self.verticalScrollBar()
        mod = ev.modifiers()
        k = ev.key()
        if k == Qt.Key.Key_F7:
            self.jump_requested.emit(-1 if mod & Qt.KeyboardModifier.ShiftModifier else 1)
            return
        if k == Qt.Key.Key_Down and mod & Qt.KeyboardModifier.AltModifier:
            self.jump_requested.emit(1)
            return
        if k == Qt.Key.Key_Up and mod & Qt.KeyboardModifier.AltModifier:
            self.jump_requested.emit(-1)
            return
        if k == Qt.Key.Key_Down:
            sb.setValue(sb.value() + self._vstep())
            return
        if k == Qt.Key.Key_Up:
            sb.setValue(sb.value() - self._vstep())
            return
        if k == Qt.Key.Key_PageDown:
            sb.setValue(sb.value() + self._vpage())
            return
        if k == Qt.Key.Key_PageUp:
            sb.setValue(sb.value() - self._vpage())
            return
        if k == Qt.Key.Key_Home:
            sb.setValue(sb.minimum())
            return
        if k == Qt.Key.Key_End:
            sb.setValue(sb.maximum())
            return
        if k == Qt.Key.Key_C and mod & Qt.KeyboardModifier.ControlModifier:
            self.copy_selection()
            return
        super().keyPressEvent(ev)

    # ---- 鼠标 ----
    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton:
            items = self._visible_seq()
            if not items:
                return
            item = items[self._vis_index_at_y(ev.position().toPoint().y())]
            if isinstance(item, tuple):
                self.fold_clicked.emit(item[0])  # 折叠条整行可点 → 上抛段起点锚
                return
            self.select_rows(item, item)

    def mouseMoveEvent(self, ev) -> None:
        if self._sel is not None and ev.buttons() & Qt.MouseButton.LeftButton:
            vi = self._vis_index_at_y(ev.position().toPoint().y())
            self._sel = (self._sel[0], vi)
            self.viewport().update()

    # ---- 绘制(只画视口,spec §5.3 大文件不卡的关键) ----
    def _hunk_kind(self, m: RowMapping) -> str:
        h = self._result.hunks[m.hunk]
        both = (h.a_end - h.a_start) > 0 and (h.b_end - h.b_start) > 0
        if both:
            return "both"
        return "left" if h.a_end > h.a_start else "right"

    def paintEvent(self, ev) -> None:
        r = self._result
        p = QPainter(self.viewport())
        p.fillRect(self.viewport().rect(), QColor(self._colors.bg))
        if r is None:
            return
        p.setFont(self._font)
        c = self._colors
        lh = self._lh
        items = self._visible_seq()  # 恒等路径 = range,零分配(spec §5.3)
        n = len(items)
        sel = self.selection()
        if self._display.wrap:
            self._paint_wrapped(p, r, c, lh, items, n, sel)
            p.end()
            return
        first = self.first_row
        vis = self.visible_rows() + 1
        max_right = 0
        width = self.viewport().width()
        for vi in range(first, min(first + vis, n)):
            y = (vi - first) * lh
            item = items[vi]
            if isinstance(item, tuple):
                # 折叠条:整行 gutter_bg + 居中文案(整行可点,点击经 fold_clicked)
                bar_bg = QColor(c.sel) if sel is not None and sel[0] <= vi <= sel[1] \
                    else QColor(c.gutter_bg)
                p.fillRect(0, y, width, lh, bar_bg)
                p.setPen(QColor(c.lineno))
                p.drawText(QRect(0, y, width, lh),
                           int(Qt.AlignmentFlag.AlignCenter), fold_bar_label(item))
                continue
            row = item
            m = r.mapping[row]
            ln = m.left if self._side == "left" else m.right
            row_bg: QColor | None = None
            if sel is not None and sel[0] <= vi <= sel[1]:
                row_bg = QColor(c.sel)
            elif row in self._moved_rows:  # 四期 T7:移动块行 BC 蓝(优先于 hunk 色)
                row_bg = QColor(c.moved)
            elif m.hunk >= 0:
                kind = self._hunk_kind(m)
                row_bg = QColor(c.hunk_both if kind == "both"
                                else c.hunk_left if kind == "left" else c.hunk_right)
            if row_bg is not None:
                p.fillRect(0, y, self.viewport().width(), lh, row_bg)
            gw = self.gutter_w
            if gw:  # 行号关:gutter 背景与分隔线不画,行背景延展到全宽
                p.fillRect(0, y, gw, lh, QColor(c.gutter_bg))
                if ln is not None:
                    p.setPen(QColor(c.lineno))
                    p.drawText(4, y, gw - 8, lh,
                               int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                               str(ln + 1))
                p.setPen(QColor(c.gutter_bg))
                p.drawLine(gw, y, gw, y + lh)
            if ln is not None:
                x = gw + 6 - self.horizontalScrollBar().value()
                max_right = max(max_right, self._draw_row_text(p, r, row, m, ln, y, lh, x))
        hsb = self.horizontalScrollBar()
        need = max(0, max_right + 24 - self.viewport().width())
        if need > hsb.maximum():
            hsb.setRange(0, need)
        p.end()

    def _paint_wrapped(self, p, r, c, lh, items, n, sel) -> None:
        """wrap 模式绘制:可见项按像素前缀定位,逻辑行按视觉段切分绘制。

        起始项可从行中部进入(视口顶落在高行的第 k 视觉行):该行自整行顶
        重画,QPainter 视口裁剪掉越界部分;折叠条仍只画 1 视觉行。
        """
        self._check_width()
        sb = self.verticalScrollBar().value()
        vh = self.viewport().height()
        # 终审 I2:前缀只折算到本屏为止(半屏余量由 _ensure_prefix 内加),不整篇展开
        pre = self._ensure_prefix(items, upto_px=sb + vh)
        width = self.viewport().width()
        vi = self._item_at_px(sb, pre, n)
        y = pre[vi] - sb
        while vi < n and y < vh:
            item = items[vi]
            h = self._item_height(vi, items) * lh
            if isinstance(item, tuple):
                bar_bg = QColor(c.sel) if sel is not None and sel[0] <= vi <= sel[1] \
                    else QColor(c.gutter_bg)
                p.fillRect(0, y, width, lh, bar_bg)
                p.setPen(QColor(c.lineno))
                p.drawText(QRect(0, y, width, lh),
                           int(Qt.AlignmentFlag.AlignCenter), fold_bar_label(item))
            else:
                row = item
                m = r.mapping[row]
                ln = m.left if self._side == "left" else m.right
                row_bg: QColor | None = None
                if sel is not None and sel[0] <= vi <= sel[1]:
                    row_bg = QColor(c.sel)
                elif row in self._moved_rows:  # 四期 T7:移动块行 BC 蓝(优先于 hunk 色)
                    row_bg = QColor(c.moved)
                elif m.hunk >= 0:
                    kind = self._hunk_kind(m)
                    row_bg = QColor(c.hunk_both if kind == "both"
                                    else c.hunk_left if kind == "left" else c.hunk_right)
                if row_bg is not None:
                    p.fillRect(0, y, width, h, row_bg)
                gw = self.gutter_w
                if gw:  # 行号关:gutter 背景与分隔线不画,行背景延展到全宽
                    p.fillRect(0, y, gw, h, QColor(c.gutter_bg))
                    if ln is not None:
                        p.setPen(QColor(c.lineno))
                        p.drawText(QRect(4, y, gw - 8, lh),
                                   int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                                   str(ln + 1))
                    p.setPen(QColor(c.gutter_bg))
                    p.drawLine(gw, y, gw, y + h)
                if ln is not None:
                    self._draw_row_text(p, r, row, m, ln, y, lh, gw + 6)
            vi += 1
            y += h

    def _inline_pair_lines(self, r: TextDiffResult, m: RowMapping) -> tuple[str, str, int | None]:
        """行内 span 的两侧取行(四期 T7):相似配对行按 pairs 对侧行号,否则位置对齐行。

        返回 (ml, mr, 配对行号);配对行号非 None 即「有 pair 的替换行」,行内
        染色路径据此强制开启(即使 hunk 级 kind 判定不为 both)。
        """
        ml = r.left_lines[m.left] if m.left is not None else ""
        mr = r.right_lines[m.right] if m.right is not None else ""
        ln = m.left if self._side == "left" else m.right
        other = self._pair_counterpart.get(ln) if ln is not None else None
        if other is not None:
            if self._side == "left":
                mr = r.right_lines[other]
            else:
                ml = r.left_lines[other]
        return ml, mr, other

    def _draw_row_text(self, p, r, row, m, ln: int, y: int, lh: int, x: float) -> int:
        """画一行文本 + 行内 diff 背景 + 语法高亮前景;x = 文本起点,返回文本右缘。

        显示变换(show_ws/wrap)关:与旧实现逐字节一致(恒等路径零额外开销);
        开:渲染文本经 expand_map 展开,span 按原偏移映射到展开域并按视觉段裁剪。
        """
        c = self._colors
        fm = self._metrics
        source = r.left_lines if self._side == "left" else r.right_lines
        text = strip_eol(source[ln])
        if not self._display.wrap and not self._display.show_ws:
            if m.hunk >= 0 and self._show_inline:
                ml, mr, other = self._inline_pair_lines(r, m)
                spans = self._inline.spans_for(row, ml, mr)
                side_spans = spans[0] if self._side == "left" else spans[1]
                if side_spans and (other is not None or self._hunk_kind(m) == "both"):
                    inline_c = QColor(c.inline_left if self._side == "left" else c.inline_right)
                    for s in side_spans:
                        sx = int(x + fm.horizontalAdvance(text[:s.start]))
                        w = int(fm.horizontalAdvance(text[s.start:s.end]))
                        p.fillRect(QRect(sx, y, w, lh), inline_c)
            p.setPen(QColor(c.fg))
            p.drawText(QPoint(int(x), y + int(fm.ascent())), text)
            if self._hl_colors is not None:
                # 前景分段染色:基线整行先画,彩色分段叠画其上(span 懒取自缓存)
                fg_pen = QColor(c.fg)
                for s0, s1, key in self.highlight_spans_for_row(row):
                    if s0 >= len(text):
                        break
                    seg = text[s0:s1]
                    if not seg:
                        continue
                    p.setPen(QColor(self._hl_colors[key]))
                    p.drawText(QPoint(int(x + fm.horizontalAdvance(text[:s0])),
                                      y + int(fm.ascent())), seg)
                p.setPen(fg_pen)
            return int(x + fm.horizontalAdvance(text))
        e, starts, breaks = self._row_layout(row)
        self._draw_expanded(p, r, row, m, y, lh, x, len(text), e, starts, breaks)
        return int(x + fm.horizontalAdvance(e))

    def _draw_expanded(self, p, r, row, m, y, lh, x, tlen, e, starts, breaks) -> None:
        """显示变换路径:逐视觉段画展开文本;span 原偏移映射到展开域后逐段裁剪。"""
        c = self._colors
        fm = self._metrics
        segs = [(breaks[k], breaks[k + 1]) for k in range(len(breaks) - 1)]
        if m.hunk >= 0 and self._show_inline:
            ml, mr, other = self._inline_pair_lines(r, m)
            spans = self._inline.spans_for(row, ml, mr)
            side_spans = spans[0] if self._side == "left" else spans[1]
            if side_spans and (other is not None or self._hunk_kind(m) == "both"):
                inline_c = QColor(c.inline_left if self._side == "left" else c.inline_right)
                for s in side_spans:
                    es0, es1 = self._to_expanded(starts, s.start, s.end, tlen)
                    for k, (a, b) in enumerate(segs):
                        lo, hi = max(es0, a), min(es1, b)
                        if lo >= hi:
                            continue  # span 与该视觉段不相交 → 裁剪
                        sx = int(x + fm.horizontalAdvance(e[a:lo]))
                        w = int(fm.horizontalAdvance(e[lo:hi]))
                        p.fillRect(QRect(sx, y + k * lh, w, lh), inline_c)
        asc = int(fm.ascent())
        nseg = len(segs)
        has_mark = self._display.show_ws and nseg > 0 and e.endswith("¶")
        for k, (a, b) in enumerate(segs):
            yk = y + k * lh
            p.setPen(QColor(c.fg))
            if has_mark and k == nseg - 1 and b > a:
                # 行尾 ¶ 用行号色,主文本仍 fg(§显示空白)
                p.drawText(QPoint(int(x), yk + asc), e[a:b - 1])
                p.setPen(QColor(c.lineno))
                p.drawText(QPoint(int(x + fm.horizontalAdvance(e[a:b - 1])), yk + asc), "¶")
            else:
                p.drawText(QPoint(int(x), yk + asc), e[a:b])
        if self._hl_colors is not None:
            fg_pen = QColor(c.fg)
            for s0, s1, key in self.highlight_spans_for_row(row):
                if s0 >= tlen:
                    break
                es0, es1 = self._to_expanded(starts, s0, s1, tlen)
                for k, (a, b) in enumerate(segs):
                    lo, hi = max(es0, a), min(es1, b)
                    if lo >= hi:
                        continue
                    p.setPen(QColor(self._hl_colors[key]))
                    p.drawText(QPoint(int(x + fm.horizontalAdvance(e[a:lo])),
                                      y + k * lh + asc), e[lo:hi])
            p.setPen(fg_pen)

    @staticmethod
    def _to_expanded(starts: list[int] | None, s0: int, s1: int, tlen: int) -> tuple[int, int]:
        """原文本偏移 [s0, s1) → 展开域偏移(夹取;未变换时恒等映射)。"""
        if starts is None:
            return max(0, min(s0, tlen)), max(0, min(s1, tlen))
        return (starts[max(0, min(s0, len(starts) - 1))],
                starts[max(0, min(s1, len(starts) - 1))])


class TextCompareView(QWidget):
    status_message = Signal(str)

    def __init__(self, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors
        self.left = DiffTextView("left", colors, self)
        self.right = DiffTextView("right", colors, self)
        self.gutter = CenterGutter(colors, self)
        # 差异概览条(FR-03-11 后半):两侧各嵌一条(各栏右缘追加)
        self.bar_left = OverviewBar(colors, self)
        self.bar_right = OverviewBar(colors, self)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.left, 1)
        lay.addWidget(self.bar_left)
        lay.addWidget(self.gutter)
        lay.addWidget(self.right, 1)
        lay.addWidget(self.bar_right)
        self._syncing = False
        self._hunk_pos = -1
        self._jumped = False
        self._find_row = -1  # 查找游标(逻辑屏行);-1 = 尚未命中
        self._eol_hunks: set[int] = set()  # 纯行尾符差异 hunk(用户报告 BUG 2 提示用)
        self._fold = None  # FoldController;attach_fold 由会话注入(Task 5)
        self.left._sibling = self.right
        self.right._sibling = self.left
        self.left.verticalScrollBar().valueChanged.connect(self._sync_from_left)
        self.right.verticalScrollBar().valueChanged.connect(self._sync_from_right)
        self.left.jump_requested.connect(self.jump_diff)
        self.right.jump_requested.connect(self.jump_diff)
        self.left.fold_clicked.connect(self._on_fold_clicked)
        self.right.fold_clicked.connect(self._on_fold_clicked)
        self.gutter.jump_to.connect(self._on_gutter_jump)
        self.bar_left.jump_requested.connect(self._on_overview_jump)
        self.bar_right.jump_requested.connect(self._on_overview_jump)

    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        self.left.set_colors(colors)
        self.right.set_colors(colors)
        self.gutter.set_colors(colors)
        self.bar_left.set_colors(colors)
        self.bar_right.set_colors(colors)

    def set_font(self, family: str, size: int) -> None:
        self.left.set_font(family, size)
        self.right.set_font(family, size)
        self.gutter.set_line_height(self.left.line_height)

    def set_result(self, result: TextDiffResult | None) -> None:
        self._hunk_pos = -1
        self._jumped = False
        self.left.set_result(result)
        self.right.set_result(result)
        self.gutter.set_result(result)
        self.gutter.set_line_height(self.left.line_height)
        self._update_overview_domain()
        self._update_gutter_viewport()
        # EOL 差异原因提示(用户报告 BUG 2):全文件均为纯行尾符差异时,
        # 行内容肉眼相同而整文件标差异,必须让用户知道原因与消除路径。
        self._eol_hunks = self._compute_eol_hunks(result)
        if result is not None and result.hunks \
                and len(self._eol_hunks) == len(result.hunks):
            self.status_message.emit(
                "差异仅为换行符差异(行内容相同,仅行尾 CRLF/LF 不同):"
                "在选项中开启『忽略换行符差异』并新建会话即可消除")

    def _compute_eol_hunks(self, res: TextDiffResult | None) -> set[int]:
        """纯行尾符差异 hunk 集合:无单侧增删行,且全部 changed 行对 strip_eol 后相等。"""
        if res is None:
            return set()
        seen: dict[int, bool] = {}
        for m in res.mapping:
            if m.hunk < 0:
                continue
            if m.left is None or m.right is None:
                seen[m.hunk] = False  # 单侧增删:内容差异,非 EOL 场景
                continue
            same = strip_eol(res.left_lines[m.left]) == strip_eol(res.right_lines[m.right])
            seen[m.hunk] = seen.get(m.hunk, True) and same
        return {h for h, ok in seen.items() if ok}

    def set_language(self, lang: str | None) -> None:
        """语法高亮语言(Task 2):转发左右两栏并清各自懒 span 缓存。"""
        self.left.set_language(lang)
        self.right.set_language(lang)

    def set_display(self, show_ws: bool, wrap: bool, tab_w: int) -> None:
        """显示控制(Task 6):转发左右两栏(各栏独立变高换行,同行错位已接受)。"""
        self.left.set_display(show_ws, wrap, tab_w)
        self.right.set_display(show_ws, wrap, tab_w)

    def set_inline_options(self, granularity: str, show: bool) -> None:
        """行内差异选项(四期 T7):转发左右两栏(各自重建 span 缓存并重绘)。"""
        self.left.set_inline_options(granularity, show)
        self.right.set_inline_options(granularity, show)

    def set_show_lineno(self, on: bool) -> None:
        """行号开关(五期菜单细化):转发左右两栏(折行宽随 gutter 消失重算)。"""
        self.left.set_show_lineno(on)
        self.right.set_show_lineno(on)

    def goto_row(self, row: int) -> None:
        """跳转逻辑屏行(「转到…」入口):滚动定位;滚动位未变时手动同步 gutter 色带。"""
        self.left.scroll_to_row(row)
        self._update_gutter_viewport()

    # ---- 查找(FR-03-12 子集):按投影行域在两侧匹配,命中即跳转+行选区 ----
    def find_text(
        self,
        query: str,
        forward: bool = True,
        is_regex: bool = False,
        case_sensitive: bool = False,
    ) -> tuple[str, int, int | None] | None:
        """在两侧投影行域内循环查找;命中 → 跳转 + 整行选区。

        折叠隐藏行不在投影中,天然不可命中;命中行若落在收拢段内先展开再定位。
        返回 (侧, 逻辑屏行, 原文行号 | None);查询为空或未命中 → None。
        """
        if not query:
            return None
        re_ = make_regex(query, is_regex, case_sensitive)
        items = self.left.visible_items()
        total = len(items)
        if total == 0:
            return None
        if self._find_row < 0:  # 首次:从当前屏首行起
            start_idx = self.left.row_to_visible_index(self.left.first_logical_row)
        else:  # 上次命中的逻辑行 → 可见项索引,再按方向步进一格
            base = self.left.row_to_visible_index(self._find_row)
            start_idx = (base + (1 if forward else -1)) % total
        order = (chain(range(start_idx, total), range(0, start_idx)) if forward
                 else chain(range(start_idx - 1, -1, -1),
                            range(total - 1, start_idx - 1, -1)))
        hit_row: int | None = None
        hit_side = "left"
        for idx in order:
            item = items[idx]
            if isinstance(item, tuple):
                continue  # 折叠条项不是文本行
            row = item
            if first_match(self.left.row_text(row), re_) is not None:
                hit_row, hit_side = row, "left"
                break
            if first_match(self.right.row_text(row), re_) is not None:
                hit_row, hit_side = row, "right"
                break
        if hit_row is None:
            return None
        self._find_row = hit_row
        self._ensure_row_visible(hit_row)
        self._scroll_both(hit_row)
        (self.left if hit_side == "left" else self.right).select_rows(hit_row, hit_row)
        res = self.left.result
        ln: int | None = None
        if res is not None and 0 <= hit_row < res.total_rows:
            m = res.mapping[hit_row]
            ln = m.left if hit_side == "left" else m.right
        return hit_side, hit_row, ln

    # ---- 折叠(Task 5):会话注入控制器,两栏可见项投影统一来自它 ----
    def attach_fold(self, controller) -> None:
        """注入 FoldController 并接线两栏投影 provider(会话 _build_view 时调用)。"""
        self._fold = controller
        self.left.set_visible_provider(self._visible_items)
        self.right.set_visible_provider(self._visible_items)

    def _visible_items(self) -> list[int | tuple[int, int]] | None:
        """两栏共用 provider:投影未就绪(无结果/总数不符)→ None=旧全量行为。

        set_result 与 apply_fold 在同一调用栈内先后发生(中间无绘制事件),
        总数不符仅出现在「结果已换、折叠未重放」窗口,回退全量渲染安全。
        """
        if self._fold is None or self.left.result is None:
            return None
        if self._fold.total != self.left.result.total_rows:
            return None
        return self._fold.visible_items()

    def apply_folding(self, segments: list[tuple[int, int]], total: int) -> None:
        """会话按阈值构建段后落地投影:set_total + on_result_replaced(锚保持)+ 刷新。"""
        if self._fold is None:
            return
        self._fold.set_total(total)
        self._fold.on_result_replaced(segments)
        self.refresh_folding()

    def refresh_folding(self) -> None:
        """控制器状态变化后刷新两栏投影与 gutter(滚动位尽量保持)。"""
        self.left.refresh_projection()
        self.right.refresh_projection()
        self._update_overview_domain()  # 投影变了 → hunk 投影行域重算
        self._update_gutter_viewport()

    def toggle_fold(self, seg_start: int) -> None:
        if self._fold is not None:
            self._fold.toggle(seg_start)
            self.refresh_folding()

    def collapse_all(self) -> None:
        if self._fold is not None:
            self._fold.collapse_all()
            self.refresh_folding()

    def expand_all(self) -> None:
        if self._fold is not None:
            self._fold.expand_all()
            self.refresh_folding()

    def _on_fold_clicked(self, seg_start: int) -> None:
        self.toggle_fold(seg_start)

    def _ensure_row_visible(self, row: int) -> None:
        """导航落点若在折叠段内 → 先展开该段(Task 5 自动展开),再滚动。"""
        if self._fold is not None and self._fold.ensure_row_visible(row):
            self.refresh_folding()

    def _sync_from_left(self, v: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self.right.verticalScrollBar().setValue(v)
            self._update_gutter_viewport()
        finally:
            self._syncing = False

    def _sync_from_right(self, v: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        try:
            self.left.verticalScrollBar().setValue(v)
            self._update_gutter_viewport()
        finally:
            self._syncing = False

    def _update_gutter_viewport(self) -> None:
        # gutter 仍按逻辑屏行定位色带:视口顶换算为逻辑行(折叠条 → 段起点锚)
        self.gutter.set_viewport(self.left.first_logical_row, self.left.visible_rows())
        self._update_overview_viewport()
        if not self._jumped:
            return
        first = self.left.first_logical_row
        pos = -1
        for i, rr in enumerate(self.left._hunk_rows):
            if rr <= first:
                pos = i
            else:
                break
        self._hunk_pos = pos

    # ---- 差异概览条(FR-03-11 后半):投影行域同步 + 点击/拖动跳转 ----
    def _overview_domain(self) -> tuple[int, list[tuple[int, int, str]]]:
        """投影行域 hunk 块表:(可见项总数, [(首可见项, 末+1, 侧色键)])。

        单趟 O(总行数) 求各 hunk 首行(与 row_for_hunk 逐个 O(N) 不同的更省路径),
        再逐 hunk 二分到可见项索引 —— 之后概览条绘制只消费块表,与总行数无关
        (10 万行域只传 hunks)。恒等快速路径(未接投影)二分退化为 O(1) 夹取。
        """
        v = self.left
        res = v.result
        if res is None:
            return 0, []
        firsts: dict[int, int] = {}
        for row, m in enumerate(res.mapping):
            if m.hunk >= 0 and m.hunk not in firsts:
                firsts[m.hunk] = row
        bands: list[tuple[int, int, str]] = []
        for i, h in enumerate(res.hunks):
            rs = firsts.get(i)
            if rs is None:
                continue
            rows = max(h.a_end - h.a_start, h.b_end - h.b_start)
            both = (h.a_end - h.a_start) > 0 and (h.b_end - h.b_start) > 0
            kind = "both" if both else ("left" if h.a_end > h.a_start else "right")
            s = v.row_to_visible_index(rs)
            e = v.row_to_visible_index(rs + rows - 1) + 1
            if e > s:
                bands.append((s, e, kind))
        return v.visible_count(), bands

    def _update_overview_domain(self) -> None:
        """重算并下发投影行域(set_result / 折叠投影变化两个同步点)。"""
        total, bands = self._overview_domain()
        self.bar_left.set_domain(total, bands)
        self.bar_right.set_domain(total, bands)

    def _update_overview_viewport(self) -> None:
        """两侧概览条视口框随各自栏滚动同步(滚动/重排共用 _update_gutter_viewport 漏斗)。"""
        # 复用已下发的域总数(bar._total)而非 v.visible_count():后者在折叠模式下
        # 每次调用经 provider 物化 O(N) 列表,滚动热路径上不可接受(评审 Important)。
        # 域同步点(_update_overview_domain)先于本漏斗,bar._total 恒为最新投影总数。
        for v, bar in ((self.left, self.bar_left), (self.right, self.bar_right)):
            total = bar._total
            if total <= 0:
                bar.set_viewport(0, -1)
                continue
            first = max(0, min(v.first_row, total - 1))
            bar.set_viewport(first, min(first + v.visible_rows() - 1, total - 1))

    def _on_overview_jump(self, vi: int) -> None:
        """概览条点击/拖动 → 投影行号换算逻辑行,视口中心对齐由宿主执行。

        落点为折叠条(收拢段)→ 先展开再滚(与 jump_diff 导航同语义);hunk 行
        落地时同步 F7 游标(gutter 跳转同款),后续差异导航从该处继续。
        """
        row = self.left.visible_index_to_row(vi)
        rows = self.left._hunk_rows
        if row in rows:
            self._hunk_pos = rows.index(row)
            self._jumped = True
        self._ensure_row_visible(row)
        self._scroll_both(row)

    def _scroll_both(self, row: int) -> None:
        self.left.scroll_centered(row)
        self.right.scroll_centered(row)

    def _on_gutter_jump(self, row: int) -> None:
        rows = self.left._hunk_rows
        if row in rows:
            self._hunk_pos = rows.index(row)
            self._jumped = True
        self._scroll_both(row)

    def jump_diff(self, direction: int) -> int | None:
        res = self.left.result
        if res is None:
            return None
        rows = self.left._hunk_rows
        n = len(rows)
        if n == 0:
            self.status_message.emit("没有更多差异块")
            return None
        pos = self._hunk_pos + direction
        if pos < 0 or pos >= n:
            self.status_message.emit("没有更多差异块")
            return None
        self._hunk_pos = pos
        self._jumped = True
        target = rows[pos]
        self._ensure_row_visible(target)  # Task 5:落点在折叠段内 → 先展开再滚
        # 精确落点:diff 导航要求 first_row == 目标行(brief 测试锚定该语义);
        # _scroll_both 的 1/3 偏移居中会把小行号滚动到 0,与测试矛盾,故此处不用。
        self.left.scroll_to_row(target)
        self.right.scroll_to_row(target)
        self._update_gutter_viewport()
        # 落点为纯行尾符差异 hunk 时附带原因(BUG 2):行内容肉眼相同,须说明差异来源
        hi = res.mapping[target].hunk if 0 <= target < len(res.mapping) else -1
        if hi in self._eol_hunks:
            self.status_message.emit(
                f"差异 {pos + 1}/{n} —— 换行符差异(行内容相同,仅行尾 CRLF/LF 不同)")
        else:
            self.status_message.emit(f"差异 {pos + 1}/{n}")
        return target

    def copy_selection(self) -> str:
        if self.left.selection() is not None:
            return self.left.copy_selection()
        return self.right.copy_selection()
