"""自绘十六进制比较视图:三段网格(偏移/hex/ASCII)+ 视口虚拟化(spec phase3 §4)。

HexCompareView(QWidget) 为门面(信号/对话框/快捷键),HexGridView(QAbstractScrollArea)
自绘网格。无折叠、恒定行高(1 屏行 = 16 字节);滚动条即行域(0..total_rows-1),
paintEvent 只画可见行——mapping 惰性属性按需读块(§3 分块契约,永不全量物化)。

行渲染取 merged 语义:same/changed 行显示 a 侧 bytes(left_only/right_only 只画
存在一侧,另一侧空);changed 行差异字节(经 group_spans 按 group 聚合)以强调
前景色叠画(手法同 DiffTextView 语法高亮:整行先画、彩色段覆盖)。

hex 列排版(group n):组内字节两两拼接、组中点一个空格、组间单空格——组宽
g1=2、g2=5、g4=9、g8=17;16 字节列宽 hex_col_width = 47/47/39/35。列位由
_byte_columns 纯函数给出,绘制与短尾行空位补齐共用同一套数学(单一定义点)。

reader 生命周期契约(§4):视图绝不 close 结果(close 归会话);会话 reload
必须**先 close 旧结果再 set_result(新)**(必要时先 set_result(None) 清引用);
结果被 close 后视图不得再持有——此后任何 mapping 访问抛 ValueError。close 后
迟到的 paint/find/copy 访问经 _degrade_closed 统一降级(清引用 + result_closed
信号),不向 Qt 事件循环抛错。

尾部差异标注(phase3 T3 增补):result.tail 非空时映射末渲染一条折叠条式标注
行(「⋯ 尾部追加/截断 N 字节 ⋯」,行号 = total_rows,占一格滚动域),点击 =
跳至尾部差异起点(首个单侧尾行的行首偏移)。
"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QAbstractScrollArea,
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QLineEdit,
    QWidget,
)

from ..core.hexdiff import ROW_BYTES, format_c_array, group_spans
from .theme import ViewColors, theme_name_of

_GROUPS = (1, 2, 4, 8)
_OFFSET_CHARS = 8  # 偏移列 8 位 hex
_PAD = 4  # 左右内边距(px)
_GAP_OFF = 2  # 偏移列与 hex 列间距(字符)
_GAP_ASC = 3  # hex 列与 ASCII 边栏间距(字符)
_ASCII_CHARS = ROW_BYTES  # ASCII 边栏 16 字符
_HEXDIGITS = "0123456789abcdefABCDEF"
# 差异字节前景强调色:ViewColors 的 inline_* 为背景色调,直接当前景对比度不足
# (申报点:按主题取两枚固定强对比色,非 ViewColors 字段)。
_DIFF_FG = {"light": "#b3261e", "dark": "#f28b82"}


def _check_group(group: int) -> None:
    if group not in _GROUPS:
        raise ValueError(f"分组仅支持 1/2/4/8: {group}")


def _group_width(group: int) -> int:
    """一组字符宽:单字节 2;多字节 = 组内两两拼接 + 组中点一空格 = 2n+1。"""
    return 2 if group == 1 else 2 * group + 1


def hex_col_width(group: int) -> int:
    """hex 列总字符宽(16 字节按 group 分组排版;format_hex_row 同源)。"""
    _check_group(group)
    n = ROW_BYTES // group
    return n * (_group_width(group) + 1) - 1


def _byte_columns(group: int) -> list[int]:
    """字节下标 → 其 hex 对在列内的起始字符位(强调叠画定位)。"""
    cols = []
    half = group // 2
    for p in range(ROW_BYTES):
        chunk, pos = p // group, p % group
        mid = 1 if group > 1 and pos >= half else 0
        cols.append(chunk * (_group_width(group) + 1) + pos * 2 + mid)
    return cols


def format_hex_row(data: bytes, group: int) -> str:
    """hex 列整行文本(定宽;短尾行缺字节以空位补齐,列宽与满行一致)。"""
    _check_group(group)
    pairs = [
        f"{data[i]:02X}" if i < len(data) else "  " for i in range(ROW_BYTES)
    ]
    half = group // 2
    chunks = [
        pairs[p] if group == 1
        else "".join(pairs[p:p + half]) + " " + "".join(pairs[p + half:p + group])
        for p in range(0, ROW_BYTES, group)
    ]
    return " ".join(chunks)


def format_ascii(data: bytes) -> str:
    """ASCII 边栏文本:可打印 ASCII(0x20..0x7E)原样,否则 '.';缺字节自然缺位。"""
    return "".join(chr(b) if 32 <= b <= 126 else "." for b in data)


def parse_offset(text: str) -> int | None:
    """Ctrl+G 偏移输入解析:十进制 / 0x 前缀 / h 后缀十六进制;非法或负 → None。"""
    t = (text or "").strip()
    if not t:
        return None
    try:
        if t[:2].lower() == "0x":
            v = int(t[2:], 16)
        elif t[-1:].lower() == "h" and t[:-1]:
            v = int(t[:-1], 16)
        else:
            v = int(t, 10)
    except ValueError:
        return None
    return v if v >= 0 else None


def normalize_query(query: str, is_hex: bool) -> bytes | None:
    """查找串 → 字节序列:hex 去空白/逗号后成对解码;ASCII 按 utf-8;非法 → None。"""
    if is_hex:
        hexs = "".join(query.split()).replace(",", "")
        if not hexs or len(hexs) % 2 or any(c not in _HEXDIGITS for c in hexs):
            return None
        return bytes.fromhex(hexs)
    return query.encode("utf-8") if query else None


def diff_fg_color(theme: str) -> str:
    """差异字节强调前景色(按主题;申报点见 _DIFF_FG 注)。"""
    return _DIFF_FG.get(theme, _DIFF_FG["light"])


class HexGridView(QAbstractScrollArea):
    """自绘三段网格:滚动条 = 行域(0..total_rows-1);只画视口可见行。"""

    OFFSET_CHARS = _OFFSET_CHARS
    result_closed = Signal()  # 绘制期发现结果已被 close(reload 竞态守卫)

    def __init__(self, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors
        self._result = None  # HexDiffResult;视图绝不 close(契约见模块 docstring)
        self._group = 1
        self._cols = _byte_columns(1)
        self._font = QFont("Consolas", 10)
        self._metrics = QFontMetricsF(self._font)
        self._lh = max(1, int(self._metrics.height()))
        self._cw = max(1.0, self._metrics.horizontalAdvance("0"))  # monospace 等宽
        self._sel: tuple[int, int] | None = None  # 行域选区(锚, 动端)
        self._cursor: int | None = None  # 光标行(点击/跳转/命中)
        self._mark: tuple[int, int] | None = None  # 跳转/查找高亮(行, 行内字节)
        self.verticalScrollBar().setSingleStep(1)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ---- 数据与外观 ----
    @property
    def result(self):
        return self._result

    @property
    def group(self) -> int:
        return self._group

    @property
    def line_height(self) -> int:
        return self._lh

    @property
    def char_w(self) -> float:
        return self._cw

    @property
    def hex_col_chars(self) -> int:
        return hex_col_width(self._group)

    @property
    def hex_x(self) -> int:
        """hex 列文本起点 px(偏移列底 + 间距)。"""
        return self._off_bg_w + int(_GAP_OFF * self._cw)

    @property
    def ascii_x(self) -> int:
        """ASCII 边栏起点 px(仅依赖字体/分组,与行数据无关 → 短尾行恒对齐)。"""
        return self.hex_x + int(self.hex_col_chars * self._cw) + int(_GAP_ASC * self._cw)

    @property
    def mark(self) -> tuple[int, int] | None:
        return self._mark

    @property
    def diff_fg(self) -> str:
        return diff_fg_color(theme_name_of(self._colors))

    @property
    def _off_bg_w(self) -> int:
        return int(_OFFSET_CHARS * self._cw) + 2 * _PAD

    def total_width(self) -> int:
        """整行内容像素宽(水平滚动范围 = max(0, total_width - 视口宽))。"""
        return 2 * _PAD + int((_OFFSET_CHARS + _GAP_OFF + self.hex_col_chars
                               + _GAP_ASC + _ASCII_CHARS) * self._cw)

    def _x_off(self) -> int:
        """水平滚动平移量(= hsb 值):三段内容段 x 坐标的统一左移,绘制消费点。"""
        return self.horizontalScrollBar().value()

    def set_result(self, result) -> None:
        """持结果(不 close;会话先 close 旧结果再换新,见模块 docstring)。"""
        self._result = result
        self._sel = None
        self._cursor = None
        self._mark = None
        self._relayout()
        self.verticalScrollBar().setValue(0)  # 新比较回到顶部
        self.viewport().update()

    def set_group(self, group: int) -> None:
        """切换字节分组(1/2/4/8):hex 列宽重算并重渲染。"""
        _check_group(group)
        self._group = group
        self._cols = _byte_columns(group)
        self._relayout()
        self.viewport().update()

    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        self.viewport().update()

    def set_font(self, family: str, point_size: int) -> None:
        self._font = QFont(family, point_size)
        self._metrics = QFontMetricsF(self._font)
        self._lh = max(1, int(self._metrics.height()))
        self._cw = max(1.0, self._metrics.horizontalAdvance("0"))
        self._relayout()
        self.viewport().update()

    # ---- 布局 ----
    def visible_rows(self) -> int:
        return max(1, self.viewport().height() // self._lh)

    @property
    def first_row(self) -> int:
        """视口顶可见屏行(滚动条即行域)。"""
        return self.verticalScrollBar().value()

    # ---- 尾部差异标注(phase3 T3 增补②) ----
    def tail_row(self) -> int | None:
        """标注条所在屏行(= total_rows,映射末下一行);无尾部差异 → None。"""
        if self._result is not None and self._result.tail is not None:
            return self._result.total_rows
        return None

    def tail_annotation(self) -> str:
        """标注条文案:「⋯ 尾部追加 N 字节 ⋯」/「⋯ 尾部截断 N 字节 ⋯」;无尾部差异 ""。"""
        r = self._result
        if r is None or r.tail is None:
            return ""
        label = "尾部追加" if r.tail[0] == "added" else "尾部截断"
        return f"⋯ {label} {r.tail[1]} 字节 ⋯"

    def tail_start_offset(self) -> int | None:
        """尾部差异起点字节偏移(映射末连续单侧区首行的行首偏移);无 → None。"""
        r = self._result
        if r is None or r.tail is None or not r.mapping:
            return None
        want = "right_only" if r.tail[0] == "added" else "left_only"
        cnt = 0
        for m in reversed(r.mapping):
            if m.kind != want:
                break
            cnt += 1
        first = r.mapping[len(r.mapping) - cnt]
        return first.b_off if want == "right_only" else first.a_off

    def _grid_rows(self) -> int:
        """滚动/绘制行域 = 数据行 + 尾部标注条(如有)。"""
        r = self._result
        if r is None:
            return 0
        return r.total_rows + (1 if r.tail is not None else 0)

    def _relayout(self) -> None:
        sb = self.verticalScrollBar()
        sb.setSingleStep(1)
        sb.setPageStep(max(1, self.visible_rows()))
        sb.setRange(0, max(0, self._grid_rows() - 1))
        hsb = self.horizontalScrollBar()
        hsb.setSingleStep(max(1, int(self._cw)))
        hsb.setRange(0, max(0, self.total_width() - self.viewport().width()))

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._relayout()

    # ---- 行数据(mapping 惰性属性;只在视口行上调用) ----
    def _row_data(self, row: int) -> bytes | None:
        """该屏行显示的 bytes:same/changed 取 a 侧,单侧行取存在一侧。"""
        m = self._result.mapping[row]
        return m.a if m.a is not None else m.b

    def _row_offset(self, row: int) -> int | None:
        m = self._result.mapping[row]
        return m.a_off if m.a_off is not None else m.b_off

    def diff_bytes(self, row: int) -> frozenset[int]:
        """该屏行需前景强调的字节下标:byte_spans 经 group_spans 聚合后展开到组内
        全部字节(same/单侧行/越界 → 空;group=1 即引擎逐字节原值)。"""
        if self._result is None or not (0 <= row < self._result.total_rows):
            return frozenset()
        raw = self._result.byte_spans.get(row, frozenset())
        if not raw:
            return frozenset()
        out: set[int] = set()
        for s in group_spans(raw, self._group):
            out.update(range(s, min(s + self._group, ROW_BYTES)))
        return frozenset(out)

    def _row_bg(self, kind: str) -> str | None:
        """整行底色(差异行 hunk 语义):changed→both,left/right_only→左/右。"""
        c = self._colors
        if kind == "changed":
            return c.hunk_both
        if kind == "left_only":
            return c.hunk_left
        if kind == "right_only":
            return c.hunk_right
        return None

    # ---- 跳转 ----
    def jump_to_offset(self, offset: int) -> int | None:
        """字节偏移 → 行 = off//16(越界夹取),滚动并高亮该字节;返回目标屏行。"""
        r = self._result
        if r is None or r.total_rows == 0:
            return None
        off = max(0, int(offset))
        row = min(off // ROW_BYTES, r.total_rows - 1)
        self.verticalScrollBar().setValue(row)
        b = off % ROW_BYTES if off < r.total_rows * ROW_BYTES else 0
        self._mark = (row, b)
        self._cursor = row
        self.viewport().update()
        return row

    # ---- 查找(行域循环;16 字节行窗口内匹配) ----
    def find_pattern(self, pattern: bytes, forward: bool = True) -> int | None:
        """自当前视口行相邻处沿行循环匹配;命中行滚动置顶并高亮首字节。"""
        r = self._result
        if r is None or r.total_rows == 0 or not pattern:
            return None
        n = r.total_rows
        start = self.first_row + (1 if forward else -1)
        for k in range(n):
            row = (start + k if forward else start - k) % n
            try:
                data = self._row_data(row)
            except ValueError:
                self._degrade_closed()  # close 竞态:同 paintEvent 降级,不炸槽
                return None
            if not data:
                continue
            idx = data.find(pattern)
            if idx >= 0:
                self._cursor = row
                self._mark = (row, idx)
                self.verticalScrollBar().setValue(row)
                return row
        return None

    # ---- 选择与复制(只读) ----
    def _row_at_y(self, y: int) -> int:
        rows = self._grid_rows()
        if rows == 0:
            return 0
        return max(0, min(self.first_row + y // self._lh, rows - 1))

    def select_rows(self, a: int, b: int) -> None:
        """选择屏行 [a, b](行域;夹取到有效范围)。"""
        total = self._result.total_rows if self._result is not None else 0
        if total == 0:
            self._sel = None
            return
        self._sel = (max(0, min(a, total - 1)), max(0, min(b, total - 1)))
        self.viewport().update()

    def selection(self) -> tuple[int, int] | None:
        if self._sel is None:
            return None
        a, b = self._sel
        return (min(a, b), max(a, b))

    def copy_as_c_array(self) -> str:
        """选区行域 bytes 拼接 → C 数组片段;无选区退光标行,再退视口顶行。"""
        r = self._result
        if r is None or r.total_rows == 0:
            return ""
        rng = self.selection()
        if rng is None:
            row = self._cursor if self._cursor is not None else self.first_row
            # 滚动域含尾部标注条(first_row 可达 total_rows):钳回数据行,同 mouseMoveEvent 口径
            row = min(row, r.total_rows - 1)
            rng = (row, row)
        try:
            data = b"".join(
                self._row_data(row) or b"" for row in range(rng[0], rng[1] + 1)
            )
        except ValueError:
            self._degrade_closed()  # close 竞态:同 paintEvent 降级,不炸槽
            return ""
        text = format_c_array(data)
        QApplication.clipboard().setText(text)
        return text

    # ---- 键盘/鼠标 ----
    def keyPressEvent(self, ev) -> None:
        sb = self.verticalScrollBar()
        k = ev.key()
        if k == Qt.Key.Key_Down:
            sb.setValue(sb.value() + 1)
            return
        if k == Qt.Key.Key_Up:
            sb.setValue(sb.value() - 1)
            return
        if k == Qt.Key.Key_PageDown:
            sb.setValue(sb.value() + sb.pageStep())
            return
        if k == Qt.Key.Key_PageUp:
            sb.setValue(sb.value() - sb.pageStep())
            return
        if k == Qt.Key.Key_Home:
            sb.setValue(sb.minimum())
            return
        if k == Qt.Key.Key_End:
            sb.setValue(sb.maximum())
            return
        super().keyPressEvent(ev)

    def mousePressEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton and self._result is not None:
            row = self._row_at_y(ev.position().toPoint().y())
            if row >= self._result.total_rows:
                # 尾部差异标注条:点击 = 跳至尾部差异起点(不产生行选区)
                off = self.tail_start_offset()
                if off is not None:
                    self.jump_to_offset(off)
                return
            self.select_rows(row, row)
            self._cursor = row

    def mouseMoveEvent(self, ev) -> None:
        r = self._result
        if self._sel is not None and r is not None \
                and ev.buttons() & Qt.MouseButton.LeftButton:
            # 拖选端点钳到末数据行:尾部标注条行(= total_rows)非数据行(press
            # 同款守卫),未钳制则选区含 total_rows → copy 走 mapping 越界 IndexError
            self._sel = (self._sel[0],
                         min(self._row_at_y(ev.position().toPoint().y()),
                             r.total_rows - 1))
            self.viewport().update()

    # ---- close 竞态降级(paint/find/copy 共用同一守卫路径) ----
    def _degrade_closed(self) -> None:
        """结果已被会话 close 后的竞态访问统一降级:清引用 + 上抛信号(状态文案
        由 view 层连接发出)+ 重排;会话契约不变(先关旧再换新,见模块 docstring)。"""
        self._result = None
        self.result_closed.emit()
        self._relayout()

    # ---- 绘制(只画视口行;mapping 惰性读块按需,spec §5.3 同型) ----
    def paintEvent(self, ev) -> None:
        p = QPainter(self.viewport())
        p.fillRect(self.viewport().rect(), QColor(self._colors.bg))
        r = self._result
        if r is not None:
            p.setFont(self._font)
            first = self.first_row
            total = r.total_rows
            try:
                for row in range(first, min(first + self.visible_rows() + 1, self._grid_rows())):
                    if row >= total:
                        self._paint_tail_bar(p, (row - first) * self._lh)
                    else:
                        self._paint_row(p, row, (row - first) * self._lh)
            except ValueError:
                # 结果已被会话 close(reload 竞态/延迟绘制事件):降级为空网格并
                # 上抛信号,不在 Qt 事件循环里炸(find/copy 竞态同走此路)。
                self._degrade_closed()
        # 垂直条隐现改变视口宽但无 widget resizeEvent → 绘制末自校正水平范围;
        # 段 x 由 _paint_row 统一减 _x_off()(hsb 值)→ 拖动真实平移内容
        # (DiffTextView 同手法:text_view 绘制同样减 hsb.value())
        need = max(0, self.total_width() - self.viewport().width())
        hsb = self.horizontalScrollBar()
        if need != hsb.maximum():
            hsb.setRange(0, need)
        p.end()

    def _paint_row(self, p: QPainter, row: int, y: int) -> None:
        c = self._colors
        lh = self._lh
        dx = self._x_off()  # 水平滚动:三段内容同一坐标系整体左移(hsb 消费点)
        m = self._result.mapping[row]
        sel = self.selection()
        if sel is not None and sel[0] <= row <= sel[1]:
            bg = c.sel  # 选区优先(同 DiffTextView)
        else:
            bg = self._row_bg(m.kind)
        if bg is not None:
            p.fillRect(0, y, self.viewport().width(), lh, QColor(bg))
        # 偏移列:gutter 底 + 8 位 hex(lineno 色)
        p.fillRect(-dx, y, self._off_bg_w, lh, QColor(c.gutter_bg))
        off = self._row_offset(row)
        if off is not None:
            p.setPen(QColor(c.lineno))
            p.drawText(
                QRect(_PAD - dx, y, int(_OFFSET_CHARS * self._cw), lh),
                int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                f"{off:08X}",
            )
        data = self._row_data(row)
        if not data:
            return
        asc = y + int(self._metrics.ascent())
        px = self._cw
        diff = self.diff_bytes(row)
        # 跳转/查找标记:目标字节的 hex 对 + ASCII 字符底色(选区色)
        if self._mark is not None and self._mark[0] == row:
            mb = min(self._mark[1], len(data) - 1)
            p.fillRect(int(self.hex_x - dx + self._cols[mb] * px), y, int(2 * px),
                       lh, QColor(c.sel))
            p.fillRect(int(self.ascii_x - dx + mb * px), y, int(px), lh,
                       QColor(c.sel))
        # hex 列:整行先画,差异组叠画强调前景(语法高亮同手法)
        text = format_hex_row(data, self._group)
        p.setPen(QColor(c.fg))
        p.drawText(QPoint(self.hex_x - dx, asc), text)
        if diff:
            p.setPen(QColor(self.diff_fg))
            for bi in sorted(diff):
                s = self._cols[bi]
                p.drawText(QPoint(int(self.hex_x - dx + s * px), asc), text[s:s + 2])
        # ASCII 边栏
        atext = format_ascii(data)
        p.setPen(QColor(c.fg))
        p.drawText(QPoint(self.ascii_x - dx, asc), atext)
        if diff:
            p.setPen(QColor(self.diff_fg))
            for bi in sorted(diff):
                if bi < len(atext):
                    p.drawText(QPoint(int(self.ascii_x - dx + bi * px), asc),
                               atext[bi])

    def _paint_tail_bar(self, p: QPainter, y: int) -> None:
        """尾部差异折叠条式标注行(行 = total_rows;点击 = 跳至尾部差异起点)。"""
        p.fillRect(0, y, self.viewport().width(), self._lh, QColor(self._colors.gutter_bg))
        text = self.tail_annotation()
        w = int(self._metrics.horizontalAdvance(text))
        p.setPen(QColor(self.diff_fg))
        p.drawText(QPoint((self.viewport().width() - w) // 2, y + int(self._metrics.ascent())),
                   text)


class HexFindDialog(QDialog):
    """hex 查找对话框(phase3 修复轮):查询串 + 模式(十六进制/ASCII)。

    视图 Ctrl+F 与主窗新建菜单「查找…」共用 HexCompareView.prompt_find 单漏斗
    弹出;类属性可被测试桩替换(stub_dialog module=hex_view),接线测试不弹真实模态。
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("查找")
        self.ed_query = QLineEdit(self)
        self.combo_mode = QComboBox(self)
        self.combo_mode.addItem("十六进制", True)
        self.combo_mode.addItem("ASCII", False)
        form = QFormLayout(self)
        form.addRow("查找内容:", self.ed_query)
        form.addRow("模式:", self.combo_mode)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    @property
    def query(self) -> str:
        return self.ed_query.text()

    @property
    def is_hex(self) -> bool:
        return bool(self.combo_mode.currentData())


class HexCompareView(QWidget):
    """十六进制比较门面:信号/对话框/快捷键内聚,网格与查找逻辑在 HexGridView。

    查找入口(phase3 修复轮):Ctrl+F / 主窗「查找…」→ prompt_find 对话框输入
    首查询串;F3/Shift+F3 仍只循环上次查询(语义不变)。
    """

    status_message = Signal(str)

    def __init__(self, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors
        self.grid = HexGridView(colors, self)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.grid)
        self._last_query: tuple[str, bool] | None = None  # F3/Shift+F3 复用
        self.grid.result_closed.connect(
            lambda: self.status_message.emit("比较结果已关闭,请重新加载")
        )
        self._wire_shortcuts()

    def _wire_shortcuts(self) -> None:
        for seq, slot in (
            ("Ctrl+G", self._prompt_jump),
            ("Ctrl+F", self.prompt_find),
            ("F3", lambda: self._repeat_find(True)),
            ("Shift+F3", lambda: self._repeat_find(False)),
            ("Ctrl+C", self.copy_as_c_array),
        ):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(slot)

    # ---- 数据与外观 ----
    @property
    def result(self):
        return self.grid.result

    @property
    def group(self) -> int:
        """当前字节分组(主窗分组动作勾选态同步用)。"""
        return self.grid.group

    def set_result(self, result) -> None:
        """持结果(不 close;会话 reload 先 close 旧结果,见模块 docstring)。"""
        self._last_query = None
        self.grid.set_result(result)

    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        self.grid.set_colors(colors)

    def set_font(self, family: str, size: int) -> None:
        self.grid.set_font(family, size)

    def set_group(self, group: int) -> None:
        self.grid.set_group(group)

    # ---- 跳转(Ctrl+G 对话框内聚在 view) ----
    def jump_to_offset(self, offset: int) -> int | None:
        return self.grid.jump_to_offset(offset)

    def _prompt_jump(self) -> None:
        if self.grid.result is None:
            self.status_message.emit("没有可跳转的比较结果")
            return
        text, ok = QInputDialog.getText(
            self, "跳转到偏移", "字节偏移(十进制,或 0x / …h 十六进制):"
        )
        if not ok:
            return
        off = parse_offset(text)
        if off is None:
            self.status_message.emit("无效的偏移")
            return
        row = self.grid.jump_to_offset(off)
        if row is None:
            self.status_message.emit("偏移超出范围")
        else:
            self.status_message.emit(f"跳转到 0x{off:08X}(行 {row + 1})")

    # ---- 查找(Ctrl+F/主窗「查找…」对话框 = 首查询入口;F3/Shift+F3 循环不变) ----
    def prompt_find(self) -> None:
        """查找对话框:确认后以 (query, is_hex) 调 find_next(取消无副作用)。"""
        if self.grid.result is None:
            self.status_message.emit("没有可查找的比较结果")
            return
        dlg = HexFindDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.find_next(dlg.query, dlg.is_hex)

    def find_next(self, query: str, is_hex: bool) -> bool:
        return self._find(query, is_hex, True)

    def find_prev(self, query: str, is_hex: bool) -> bool:
        return self._find(query, is_hex, False)

    def _find(self, query: str, is_hex: bool, forward: bool) -> bool:
        pat = normalize_query(query, is_hex)
        if pat is None:
            self.status_message.emit(
                "无效的十六进制串" if is_hex else "查找内容为空"
            )
            return False
        if self.grid.result is None:
            self.status_message.emit("没有可查找的比较结果")
            return False
        row = self.grid.find_pattern(pat, forward)
        if row is None:
            if self.grid.result is None:
                # close 竞态降级:状态已由 result_closed 发出,不补"未找到"
                return False
            self.status_message.emit("未找到匹配")
            return False
        self._last_query = (query, is_hex)
        off = self.grid._row_offset(row)
        col = self.grid.mark[1] if self.grid.mark is not None else 0
        if off is not None:
            self.status_message.emit(f"找到于偏移 0x{off + col:08X}(行 {row + 1})")
        return True

    def _repeat_find(self, forward: bool) -> None:
        if self._last_query is None:
            self.status_message.emit("无查找内容")
            return
        q, is_hex = self._last_query
        self._find(q, is_hex, forward)

    # ---- 复制 ----
    def copy_as_c_array(self) -> str:
        return self.grid.copy_as_c_array()
