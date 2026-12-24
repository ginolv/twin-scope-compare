"""gui/hex_view 十六进制视图矩阵:三段渲染/分组列宽/跳转/查找循环/C数组/字节强调/
水平滚动生效/close 竞态降级/读取有界。

phase3 task-2 验收;offscreen grab 冒烟。渲染数学(hex_col_width/format_hex_row/
byte 列位)为模块级纯函数,与 paintEvent 共用同一套排版(单一定义点)。
"""
import random
from contextlib import closing

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QShortcut
from PySide6.QtWidgets import QApplication, QDialog

from twinscope.core.hexdiff import diff_hex, format_c_array
from twinscope.gui import hex_view as hv
from twinscope.gui.hex_view import (
    HexCompareView,
    HexFindDialog,
    format_ascii,
    format_hex_row,
    hex_col_width,
    normalize_query,
    parse_offset,
)
from twinscope.gui.theme import view_colors
from tests.gui.helpers import stub_dialog

_DATA16 = bytes(range(16))


def _mkfile(tmp_path, name, data: bytes) -> str:
    p = tmp_path / name
    p.write_bytes(data)
    return str(p)


def _pair(tmp_path, a: bytes, b: bytes, suffix: str = "") -> tuple[str, str]:
    return (
        _mkfile(tmp_path, f"a{suffix}.bin", a),
        _mkfile(tmp_path, f"b{suffix}.bin", b),
    )


def _view(w: int = 700, h: int = 320) -> HexCompareView:
    v = HexCompareView(view_colors("light"))
    v.resize(w, h)
    v.show()
    return v


def _key(grid, key: Qt.Key) -> None:
    grid.keyPressEvent(
        QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier)
    )


# ---- 1. 渲染数学纯函数:hex 列宽 / 组文本 / ASCII / 偏移解析 / 查找串 ----

def test_hex_col_width_and_group_text_matrix():
    # 组宽 2/5/9/17(组内半区拼接、半区间一空格),组间单空格 → 列宽 47/47/39/35
    assert [hex_col_width(g) for g in (1, 2, 4, 8)] == [47, 47, 39, 35]
    row = bytes.fromhex("4142434445464748494A4B4C4D4E4F50")
    assert format_hex_row(row, 1) == "41 42 43 44 45 46 47 48 49 4A 4B 4C 4D 4E 4F 50"
    assert format_hex_row(row, 2) == format_hex_row(row, 1)  # g1/g2 同宽同排版
    assert format_hex_row(row, 4) == "4142 4344 4546 4748 494A 4B4C 4D4E 4F50"
    assert format_hex_row(row, 8) == "41424344 45464748 494A4B4C 4D4E4F50"
    # 短尾行:缺字节空位补齐 → 定宽(ASCII 边栏列位不漂移)
    for g in (1, 2, 4, 8):
        assert len(format_hex_row(row[:10], g)) == hex_col_width(g)
    with pytest.raises(ValueError):
        hex_col_width(3)


def test_format_ascii_and_parse_offset():
    assert format_ascii(b"hi \x00\x7f\x80!") == "hi ...!"
    assert format_ascii(b"\xab" * 10) == "." * 10
    assert format_ascii(b"") == ""
    assert parse_offset("0") == 0
    assert parse_offset("400") == 400
    assert parse_offset("0xFF") == 255
    assert parse_offset("ffh") == 255
    assert parse_offset("DE AD") is None  # 偏移域不收 hex 串(十进制/0x/h 后缀)
    assert parse_offset("-4") is None
    assert parse_offset("") is None
    assert parse_offset("zz") is None


def test_normalize_query():
    assert normalize_query("DE AD", True) == b"\xde\xad"
    assert normalize_query("de,ad", True) == b"\xde\xad"
    assert normalize_query("AB CD", True) == b"\xab\xcd"
    assert normalize_query("ABC", False) == b"ABC"
    assert normalize_query("中", False) == b"\xe4\xb8\xad"  # utf-8 字节序列
    assert normalize_query("XY", True) is None
    assert normalize_query("ABC", True) is None  # 奇数长度
    assert normalize_query("", True) is None
    assert normalize_query("", False) is None


# ---- 2. 渲染冒烟 / 分组列宽 ----

def test_render_smoke(qapp, tmp_path):
    pa, pb = _pair(tmp_path, _DATA16 * 2, _DATA16 + bytes(range(16, 32)))
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        assert not v.grab().isNull()
        assert v.grid.first_row == 0
        assert v.grid.visible_rows() >= 1
        assert v.result is r
        v.set_result(None)
        assert not v.grab().isNull()  # 空态渲染不异常


def test_set_group_recomputes_hex_width(qapp, tmp_path):
    pa, pb = _pair(tmp_path, _DATA16, _DATA16)
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        assert v.grid.group == 1 and v.grid.hex_col_chars == 47
        v.set_group(8)
        assert v.grid.group == 8 and v.grid.hex_col_chars == 35
        assert not v.grab().isNull()  # 重渲染不异常
        v.set_group(4)
        assert v.grid.hex_col_chars == 39
        with pytest.raises(ValueError):
            v.set_group(3)
        assert v.grid.group == 4  # 非法分组不落地


# ---- 3. 跳转偏移 ----

def test_jump_to_offset_scrolls_and_marks(qapp, tmp_path):
    pa, pb = _pair(tmp_path, _DATA16 * 32, _DATA16 * 32)  # 32 行
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        assert v.jump_to_offset(400) == 25  # 400 // 16
        assert v.grid.first_row == 25
        assert r.mapping[25].a_off == 400  # 首可见行偏移断言
        assert v.grid.mark == (25, 0)  # 高亮目标字节(行内下标)
        v.jump_to_offset(405)
        assert v.grid.mark == (25, 5)
        v.jump_to_offset(10**9)  # 越界夹取到末行
        assert v.grid.first_row == r.total_rows - 1
        v.set_result(None)
        assert v.jump_to_offset(0) is None


# ---- 4. 查找(hex 循环 / ASCII utf-8 / 未找到状态) ----

def test_find_hex_cycles_with_status(qapp, tmp_path):
    blob = bytearray(2048)
    blob[40:42] = b"\xde\xad"  # 行 2 列 8
    blob[90:92] = b"\xde\xad"  # 行 5 列 10
    pa, pb = _pair(tmp_path, bytes(blob), bytes(blob))
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        msgs: list[str] = []
        v.status_message.connect(msgs.append)
        assert v.find_next("DE AD", True) is True
        assert v.grid.first_row == 2 and v.grid.mark == (2, 8)
        assert v.find_next("DE AD", True) is True
        assert v.grid.first_row == 5
        assert v.find_next("DE AD", True) is True  # 回绕
        assert v.grid.first_row == 2
        assert v.find_prev("DE AD", True) is True  # 自行 2 前扫回绕到行 5
        assert v.grid.first_row == 5
        assert v.find_prev("DE AD", True) is True
        assert v.grid.first_row == 2
        n0 = len(msgs)
        assert v.find_next("CA FE", True) is False
        assert "未找到" in msgs[-1]
        assert v.find_next("ZZ", True) is False  # 非法 hex 串
        assert "无效" in msgs[-1]
        assert len(msgs) == n0 + 2


def test_find_ascii_and_utf8(qapp, tmp_path):
    blob = bytearray(2048)
    blob[48:50] = b"AB"  # 行 3
    blob[100:103] = "中".encode("utf-8")  # 行 6 列 4
    pa, pb = _pair(tmp_path, bytes(blob), bytes(blob))
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        assert v.find_next("AB", False) is True
        assert v.grid.first_row == 3
        assert v.find_next("中", False) is True  # utf-8 字节序列命中
        assert v.grid.first_row == 6 and v.grid.mark == (6, 4)
        assert v.find_prev("AB", False) is True
        assert v.grid.first_row == 3


# ---- 4b. 查找对话框入口(修复轮):Ctrl+F / 主窗「查找…」→ prompt_find 单漏斗 ----

def test_find_dialog_query_and_mode(qapp):
    dlg = HexFindDialog()
    assert dlg.is_hex is True  # 默认十六进制模式
    dlg.ed_query.setText("de ad")
    assert dlg.query == "de ad" and dlg.is_hex is True
    dlg.combo_mode.setCurrentIndex(1)  # 切 ASCII 模式
    assert dlg.is_hex is False


def test_prompt_find_accepted_jumps_and_feeds_f3(qapp, tmp_path, monkeypatch):
    blob = bytearray(2048)
    blob[40:42] = b"\xde\xad"  # 行 2 列 8
    blob[90:92] = b"\xde\xad"  # 行 5 列 10
    pa, pb = _pair(tmp_path, bytes(blob), bytes(blob))
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        msgs: list[str] = []
        v.status_message.connect(msgs.append)
        stub_dialog(monkeypatch, "HexFindDialog", {"query": "DE AD", "is_hex": True},
                    module=hv)
        v.prompt_find()
        assert v.grid.first_row == 2 and v.grid.mark == (2, 8)  # 首查询命中跳转
        assert "找到于偏移" in msgs[-1]
        v._repeat_find(True)  # 对话框查询入 F3 循环(循环语义不变)
        assert v.grid.first_row == 5


def test_prompt_find_cancel_or_empty_no_jump(qapp, tmp_path, monkeypatch):
    blob = bytearray(2048)
    blob[40:42] = b"\xde\xad"
    pa, pb = _pair(tmp_path, bytes(blob), bytes(blob))
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        msgs: list[str] = []
        v.status_message.connect(msgs.append)
        stub_dialog(monkeypatch, "HexFindDialog", code=QDialog.DialogCode.Rejected,
                    module=hv)
        v.prompt_find()  # 取消:无异常、无跳转、无状态
        assert v.grid.first_row == 0 and msgs == []
        stub_dialog(monkeypatch, "HexFindDialog", {"query": "", "is_hex": False},
                    module=hv)
        v.prompt_find()  # 空查询确认:_find 既有守卫文案,不跳转
        assert v.grid.first_row == 0
        assert "查找内容为空" in msgs[-1]


def test_prompt_find_without_result_never_opens_dialog(qapp, monkeypatch):
    created: list = []
    stub_dialog(monkeypatch, "HexFindDialog", created=created, module=hv)
    v = _view()
    msgs: list[str] = []
    v.status_message.connect(msgs.append)
    v.prompt_find()
    assert created == []  # 无比较结果不弹对话框
    assert "没有可查找" in msgs[-1]


def test_f3_without_query_reports_no_content(qapp, tmp_path):
    """无上次查询时 F3/Shift+F3 = 状态提示不跳转(修复轮前后语义保持,回归锁定)。"""
    pa, pb = _pair(tmp_path, _DATA16, _DATA16)
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        msgs: list[str] = []
        v.status_message.connect(msgs.append)
        v._repeat_find(True)
        v._repeat_find(False)
        assert v.grid.first_row == 0
        assert len(msgs) == 2 and all("无查找内容" in m for m in msgs)


# ---- 5. 复制为 C 数组 ----

def test_copy_as_c_array(qapp, tmp_path):
    rows2 = _DATA16 + bytes(range(16, 32))  # 两行互异
    pa, pb = _pair(tmp_path, rows2, rows2)
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        assert v.copy_as_c_array() == format_c_array(_DATA16)  # 当前视口顶行
        v.jump_to_offset(16)  # 光标落行 1
        assert v.copy_as_c_array() == format_c_array(bytes(range(16, 32)))
        v.grid.select_rows(0, 1)  # 选区行域优先
        both = format_c_array(rows2)
        assert v.grid.selection() == (0, 1)
        assert v.copy_as_c_array() == both
        assert QApplication.clipboard().text() == both
        v.set_result(None)
        assert v.copy_as_c_array() == ""


# ---- 6. 差异字节强调(span 助手直测 + 像素断言) ----

def test_diff_bytes_emphasis_helper(qapp, tmp_path):
    b = bytearray(_DATA16 * 3)
    b[4] ^= 0xFF  # 行 0 字节 4(行数相同 → kinds 确定性 [changed, same, same])
    pa, pb = _pair(tmp_path, _DATA16 * 3, bytes(b))
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        assert [m.kind for m in r.mapping] == ["changed", "same", "same"]
        assert v.grid.diff_bytes(0) == frozenset({4})
        assert v.grid.diff_bytes(1) == frozenset()  # same 行
        assert v.grid.diff_bytes(2) == frozenset()
        assert v.grid.diff_bytes(99) == frozenset()
        v.set_group(2)
        assert v.grid.diff_bytes(0) == frozenset({4, 5})  # 组内任一字节异 → 整组强调
        v.set_group(4)
        assert v.grid.diff_bytes(0) == frozenset({4, 5, 6, 7})
        v.set_group(8)
        assert v.grid.diff_bytes(0) == frozenset(range(8))
    pa2, pb2 = _pair(tmp_path, _DATA16 * 2, _DATA16, suffix="2")  # 单侧行
    with closing(diff_hex(pa2, pb2)) as r2:
        v.set_result(r2)
        assert r2.mapping[1].kind == "left_only"
        assert v.grid.diff_bytes(1) == frozenset()  # 单侧行无 byte span


def test_diff_emphasis_rendered_pixels(qapp, tmp_path):
    b = bytearray(_DATA16)
    b[4] ^= 0xFF
    pa, pb = _pair(tmp_path, _DATA16, bytes(b))
    with closing(diff_hex(pa, pb)) as r:
        v = _view(500, 200)
        v.set_result(r)
        img = v.grid.grab().toImage()
        fg = int(QColor(v.grid.diff_fg).rgba())
        bg = int(QColor(view_colors("light").hunk_both).rgba())
        fg_hits = bg_hits = 0
        for y in range(img.height()):
            for x in range(img.width()):
                px = img.pixel(x, y)
                fg_hits += px == fg
                bg_hits += px == bg
        assert fg_hits > 0  # 差异字节前景强调上屏
        assert bg_hits > 0  # changed 行整行 hunk_both 底色


# ---- 7. 短尾行 ASCII 对齐 ----

def test_short_tail_ascii_alignment(qapp, tmp_path):
    pa, pb = _pair(tmp_path, _DATA16, _DATA16 + b"\xab" * 10)
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        assert r.mapping[1].b == b"\xab" * 10  # 尾部短行
        x_hex, x_asc = v.grid.hex_x, v.grid.ascii_x
        assert len(format_hex_row(b"\xab" * 10, 1)) == 47  # 定宽,边栏列位不漂移
        v.grid.verticalScrollBar().setValue(1)
        assert not v.grid.grab().isNull()  # 短尾行绘制不异常
        pa2, pb2 = _pair(tmp_path, _DATA16, _DATA16, suffix="2")  # 全行结果
        with closing(diff_hex(pa2, pb2)) as r2:
            v.set_result(r2)
            assert (v.grid.hex_x, v.grid.ascii_x) == (x_hex, x_asc)  # 与数据无关


# ---- 8. 虚拟化:小滚动不暴增物理读 ----

def test_reads_bounded_after_viewport_scroll(qapp, tmp_path):
    data = random.Random(9).randbytes(3 * 1024 * 1024)  # 48 块(64KiB)> LRU 上限 32
    pa, pb = _pair(tmp_path, data, data)
    with closing(diff_hex(pa, pb)) as r:
        assert r.total_rows == 196608
        base_a, base_b = r.reader_a.reads, r.reader_b.reads
        v = _view(700, 320)
        v.set_result(r)
        v.grab()  # 首屏物化:只读视口行
        after_paint = r.reader_a.reads
        assert after_paint - base_a <= 6  # 顶块已被构建期扫描驱逐 → 补读 ≤ 视口跨块数
        v.grid.verticalScrollBar().setValue(40)  # 滚一屏
        v.grab()
        assert r.reader_a.reads - after_paint <= 6
        v.jump_to_offset((r.total_rows - 40) * 16)  # 跳到底部
        v.grab()
        assert r.reader_a.reads < base_a + 16  # 全程不整文件重读(48 块)
        assert r.reader_b.reads < base_b + 16  # 非显示侧不被视图触碰


# ---- 9. 键盘滚动 / 快捷键接线 / reader 生命周期 ----

def test_keyboard_scroll(qapp, tmp_path):
    pa, pb = _pair(tmp_path, _DATA16 * 32, _DATA16 * 32)  # 32 行(滚动域足够)
    with closing(diff_hex(pa, pb)) as r:
        v = _view(700, 100)
        v.set_result(r)
        g = v.grid
        _key(g, Qt.Key.Key_Down)
        assert g.verticalScrollBar().value() == 1
        _key(g, Qt.Key.Key_Up)
        assert g.verticalScrollBar().value() == 0
        _key(g, Qt.Key.Key_Down)
        _key(g, Qt.Key.Key_End)
        assert g.verticalScrollBar().value() == r.total_rows - 1
        _key(g, Qt.Key.Key_Home)
        assert g.verticalScrollBar().value() == 0
        _key(g, Qt.Key.Key_PageDown)
        assert g.verticalScrollBar().value() == g.visible_rows()


def test_shortcuts_wired(qapp):
    v = _view()
    seqs = {s.key().toString() for s in v.findChildren(QShortcut)}
    # Ctrl+G 已并入主窗编辑菜单「转到…」(五期菜单细化),视图内不再注册
    assert {"Ctrl+F", "F3", "Shift+F3", "Ctrl+C"} <= seqs


def test_view_never_closes_result(qapp, tmp_path):
    pa, pb = _pair(tmp_path, _DATA16, _DATA16)
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        v.grab()
        assert r.mapping[0].a == _DATA16  # 视图未关 reader(仍可物化)
        v.set_result(None)  # 只清引用,不 close(close 归会话)
        assert r.mapping[0].a == _DATA16


def test_paint_after_close_degrades_to_empty(qapp, tmp_path):
    """结果被 close 后仍到的延迟绘制事件 → 守卫降级空网格(不炸 Qt 事件循环)。

    正常会话契约是先 close 旧再 set_result(新);此守卫只兜 reload 竞态窗口。
    """
    pa, pb = _pair(tmp_path, _DATA16, _DATA16)
    r = diff_hex(pa, pb)
    v = _view()
    v.set_result(r)
    msgs: list[str] = []
    v.status_message.connect(msgs.append)
    r.close()  # 竞态窗口:close 后未及换新,绘制事件先到
    assert not v.grab().isNull()
    assert v.grid.result is None  # 绘制期自清引用,不再触碰关闭的 reader
    assert msgs and "已关闭" in msgs[-1]
    v.set_result(None)  # 幂等


def test_find_and_copy_after_close_degrade(qapp, tmp_path):
    """close 后未及换新的竞态窗口:find/copy 先到 → 与 paintEvent 同一降级路径。

    不向 Qt 槽抛 ValueError;引用自清、状态文案经 result_closed 信号统一
    (view 层连接),find 不再补发"未找到匹配"。
    """
    pa, pb = _pair(tmp_path, _DATA16 * 8, _DATA16 * 8)
    msgs: list[str] = []
    v = _view()
    v.status_message.connect(msgs.append)
    r = diff_hex(pa, pb)
    v.set_result(r)
    r.close()  # 竞态窗口:close 后 find/copy 先到
    assert v.copy_as_c_array() == ""  # 不抛 ValueError
    assert v.grid.result is None  # 降级自清引用,不再触碰关闭的 reader
    assert msgs and "已关闭" in msgs[-1]
    v.set_result(None)  # 幂等
    r2 = diff_hex(pa, pb)
    v.set_result(r2)
    r2.close()
    assert v.find_next("41", True) is False  # 不抛 ValueError
    assert v.grid.result is None
    assert "已关闭" in msgs[-1]  # 未被"未找到匹配"覆盖
    v.set_result(None)


def test_empty_result_render(qapp, tmp_path):
    pa, pb = _pair(tmp_path, b"", b"")
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        assert not v.grab().isNull()
        v.set_group(2)
        assert v.grid.hex_col_chars == 47
        assert v.find_next("41", True) is False
        assert v.jump_to_offset(0) is None
        assert v.copy_as_c_array() == ""


# ---- 10. 水平滚动:绘制消费 hsb 值(三段内容真实平移) ----

def test_horizontal_scroll_translates_content(qapp, tmp_path):
    """窄视口下 hsb 有有效滚动域,滚动值必须被绘制消费。

    回归:hsb 范围按 total_width-视口宽 设置,但 _paint_row 恒画固定 x ——
    拖动是视觉 no-op,ASCII 边栏在窄视口下永远被裁掉。
    """
    pa, pb = _pair(tmp_path, _DATA16, _DATA16)
    with closing(diff_hex(pa, pb)) as r:
        v = _view(400, 200)  # 网格内容 ~616px(10pt)→ 窄视口必有水平滚动域
        v.set_result(r)
        g = v.grid
        hsb = g.horizontalScrollBar()
        assert hsb.maximum() > 0  # 几何前置:窄视口确有水平滚动域
        at_rest = g.viewport().grab().toImage()  # 不含滚动条 → 差异只来自内容
        hsb.setValue(hsb.maximum())
        assert g._x_off() == hsb.value() > 0  # 平移量即 hsb 值(绘制消费点)
        scrolled = g.viewport().grab().toImage()
        assert not scrolled.isNull()  # value>0 绘制不异常
        assert scrolled != at_rest  # 滚动真的移动了内容(非视觉 no-op)


# ---- 11. 尾部差异标注条(phase3 T3 编排者增补②):映射末渲染 + 点击跳至尾部起点 ----

def _click(grid, y: float) -> None:
    ev = QMouseEvent(
        QEvent.Type.MouseButtonPress, QPointF(10.0, float(y)), QPointF(10.0, float(y)),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    grid.mousePressEvent(ev)


def _drag_to(grid, y: float) -> None:
    """按住左键拖动(mouseMoveEvent;buttons=LeftButton,同真实拖选)。"""
    ev = QMouseEvent(
        QEvent.Type.MouseMove, QPointF(10.0, float(y)), QPointF(10.0, float(y)),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    grid.mouseMoveEvent(ev)


def test_tail_bar_added_rendered_and_click_jumps(qapp, tmp_path):
    pa, pb = _pair(tmp_path, _DATA16, _DATA16 + b"\xab" * 10)  # 尾部追加 10 字节
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        assert r.tail == ("added", 10)
        assert v.grid.tail_row() == r.total_rows == 2  # 标注条 = 映射末下一行
        assert v.grid.tail_annotation() == "⋯ 尾部追加 10 字节 ⋯"
        assert v.grid.verticalScrollBar().maximum() == r.total_rows  # 滚动域含标注条
        v.grid.verticalScrollBar().setValue(v.grid.tail_row())
        assert not v.grid.grab().isNull()  # 标注条上屏不异常
        # 点击标注条 → 跳至尾部差异起点(行 1,行首偏移 0x10),不产生行选区
        _click(v.grid, 2)
        assert v.grid.first_row == 1
        assert v.grid.mark == (1, 0)
        assert v.grid.selection() is None


def test_copy_at_tail_bar_row_clamps_to_last_data_row(qapp, tmp_path):
    """终审 Finding 1:有尾部标注条时滚到底(first_row==total_rows)+无光标无选区,
    复制不抛 IndexError,钳回末数据行(与 mouseMoveEvent 钳制同口径)。"""
    pa, pb = _pair(tmp_path, _DATA16, _DATA16 + b"\xab" * 10)  # 尾部追加 → total_rows=2
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        v.grid.verticalScrollBar().setValue(r.total_rows)  # 滚动域含标注条:滚到底
        assert v.grid.first_row == r.total_rows
        assert v.grid.selection() is None
        text = v.grid.copy_as_c_array()  # 修复前:mapping[total_rows] → IndexError
        assert text == format_c_array(v.grid._row_data(r.total_rows - 1) or b"")


def test_tail_bar_removed_and_no_tail_cases(qapp, tmp_path):
    pa, pb = _pair(tmp_path, _DATA16 + b"\xcd" * 5, _DATA16, suffix="x")  # 尾部截断
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        assert r.tail == ("removed", 5)
        assert v.grid.tail_annotation() == "⋯ 尾部截断 5 字节 ⋯"
        assert v.grid.tail_row() == r.total_rows == 2
        v.grid.verticalScrollBar().setValue(v.grid.tail_row())
        _click(v.grid, 2)
        assert v.grid.first_row == 1  # 尾部起点 = 左侧行 1(偏移 0x10)
        assert v.grid.mark == (1, 0)
    pa2, pb2 = _pair(tmp_path, _DATA16, _DATA16, suffix="y")  # 全同:无尾部标注
    with closing(diff_hex(pa2, pb2)) as r2:
        v.set_result(r2)
        assert r2.tail is None
        assert v.grid.tail_row() is None
        assert v.grid.tail_annotation() == ""
        assert v.grid.verticalScrollBar().maximum() == r2.total_rows - 1  # 滚动域不含标注条
        _click(v.grid, 2)  # 无标注条时点击即普通行选区,不异常
        assert v.grid.selection() == (0, 0)


def test_drag_over_tail_bar_row_clamps_selection(qapp, tmp_path):
    """拖选端点压在尾部标注条行(= total_rows)→ 钳到末数据行(press 同款守卫)。

    回归:mouseMoveEvent 把未钳制行写入 _sel → _sel=(a, total_rows) →
    copy_as_c_array 走 _row_data(total_rows)=mapping[total_rows] IndexError
    (其 except 只接 ValueError)。
    """
    pa, pb = _pair(tmp_path, _DATA16, _DATA16 + b"\xab" * 10)  # 2 数据行 + 尾条
    with closing(diff_hex(pa, pb)) as r:
        v = _view()
        v.set_result(r)
        g = v.grid
        assert g.tail_row() == r.total_rows == 2  # 前置:确有尾部标注条行
        _click(g, 2)  # 按下:有效数据行 0(锚)
        assert g.selection() == (0, 0)
        _drag_to(g, r.total_rows * g.line_height + 2)  # 拖到尾部标注条行
        assert g.selection() == (0, r.total_rows - 1)  # 端点钳到末数据行
        assert v.copy_as_c_array()  # 不抛 IndexError:选区行域全为有效数据行
