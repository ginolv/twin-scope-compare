"""Task 2:语法高亮接入:配色表/编辑器 Highlighter/富视图懒 span/选项开关。"""
import time

from PySide6.QtGui import QColor, QTextDocument

from twinscope.core.types import Hunk, RowMapping, TextDiffResult
from twinscope.gui.blank_text_view import TextEditorView
from twinscope.gui.editor_highlighter import EditorHighlighter
from twinscope.gui.highlight_palette import highlight_palette
from twinscope.gui.session import SessionKind, SideSource, TextCompareSession
from twinscope.gui.text_view import DiffTextView
from twinscope.gui.theme import view_colors


def _tiny_result() -> TextDiffResult:
    left = ["def f():\n", "    return 1\n", "# tail\n"]
    right = ["def g():\n", "    return 2\n", "# tail\n"]
    mapping = [RowMapping(0, 0, 0), RowMapping(1, 1, 0), RowMapping(2, 2, -1)]
    return TextDiffResult(left, right, [Hunk(0, 2, 0, 2)], mapping)


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


# ---- 配色表 ----
def test_palette_has_expected_keys_and_theme_differs():
    light = highlight_palette("light")
    dark = highlight_palette("dark")
    for key in ("keyword", "string", "comment", "number"):
        assert key in light and key in dark
    assert light["keyword"] != dark["keyword"]


# ---- 编辑器 Highlighter ----
def test_editor_highlighter_formats_keyword():
    doc = QTextDocument()
    pal = highlight_palette("light")
    hl = EditorHighlighter(doc, "python", pal, True)
    doc.setPlainText("def f():\n    return 1\n")
    # Qt6:QSyntaxHighlighter 对 setPlainText 的染色为延迟派发(offscreen 不随
    # processEvents 落地),显式 rehighlight 同步落盘以断言;additionalFormats 已移除,
    # Qt6 等价 API 为 layout().formats()
    hl.rehighlight()
    fmt = doc.firstBlock().layout().formats()
    assert fmt, "keyword def 应产生 format"
    assert any(f.format.foreground().color() == QColor(pal["keyword"]) for f in fmt)
    hl.set_enabled(False)
    doc.setPlainText("def f():\n")
    hl.rehighlight()
    assert not doc.firstBlock().layout().formats()


# ---- 富视图懒 span ----
def test_diff_view_set_language_enables_foreground_spans(qapp):
    v = DiffTextView("left", view_colors("light"))
    v.set_result(_tiny_result())
    v.resize(600, 200)
    v.set_language("python")
    assert v.highlight_spans_for_row(0), "第 0 行(def 行)应有高亮 span"
    assert v.highlight_spans_for_row(2), "注释行应有高亮 span"
    v.set_language(None)
    assert v.highlight_spans_for_row(0) == []


def test_diff_view_without_result_is_safe(qapp):
    v = DiffTextView("left", view_colors("light"))
    v.set_language("python")
    v.viewport().update()  # 无 result 时绘制路径不取 span、不崩
    assert v.highlight_spans_for_row(0) == []


def test_diff_view_paint_with_spans_smoke(qapp):
    v = DiffTextView("left", view_colors("light"))
    v.set_result(_tiny_result())
    v.resize(600, 200)
    v.show()
    v.set_language("python")
    assert v.highlight_spans_for_row(0)
    assert not v.grab().isNull()  # 前景分段绘制路径不崩


def test_diff_view_out_of_range_row_is_safe(qapp):
    v = DiffTextView("left", view_colors("light"))
    v.set_result(_tiny_result())
    v.set_language("python")
    assert v.highlight_spans_for_row(99) == []  # 越界屏行安全返回 []


# ---- 编辑器视图接线 ----
def test_editor_view_set_side_language_and_toggle(qapp):
    v = TextEditorView(view_colors("light"), (True, "def f():\n    return 1\n"), (True, ""))
    v.set_side_language("left", "python")
    doc = v.left_edit.document()
    fmt = doc.firstBlock().layout().formats()
    assert fmt and any(
        f.format.foreground().color() == QColor(highlight_palette("light")["keyword"])
        for f in fmt
    )
    v.set_highlight_enabled(False)
    assert not doc.firstBlock().layout().formats()  # 关闭即清空染色
    v.set_highlight_enabled(True)
    assert doc.firstBlock().layout().formats()  # 重新打开恢复(语言已缓存)


# ---- 会话接线(富路由取左 / 编辑器路由逐侧) ----
def test_session_rich_route_applies_left_language_and_toggle(qapp, tmp_path):
    f = tmp_path / "a.py"
    f.write_text("def f():\n    return 1\n", encoding="utf-8")
    g = tmp_path / "b.py"
    g.write_text("def g():\n    return 2\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(f)), SideSource.file(str(g)))
    assert s.is_rich and s.text_view is not None
    assert s.text_view.left._lang == "python"  # 富视图两侧同语言,取左(申报的简化)
    s.set_highlight_enabled(False)
    assert s.text_view.left._lang is None
    s.set_highlight_enabled(True)
    assert s.text_view.left._lang == "python"


def test_session_editor_route_per_side_languages(qapp, tmp_path):
    f = tmp_path / "a.py"
    f.write_text("def f():\n", encoding="utf-8")
    s = TextCompareSession(view_colors("light"), SideSource.file(str(f)), SideSource.blank(""))
    assert s.editor_view is not None
    assert s.editor_view._side_langs["left"] == "python"
    assert s.editor_view._side_langs["right"] is None  # blank 侧无语言
    s.set_highlight_enabled(False)
    assert s.editor_view._highlighters["left"]._lexer is None
    s.set_highlight_enabled(True)
    assert s.editor_view._highlighters["left"]._lexer is not None


# ---- 选项开关 ----
def test_syntax_option_defaults_on(qapp):
    from twinscope.gui.main_window import load_options

    assert load_options()["appearance/syntax"] is True


def test_syntax_checkbox_updates_preview(qapp):
    from twinscope.gui.options_dialog import OPTION_DEFAULTS, OptionsDialog

    calls = []
    dlg = OptionsDialog(dict(OPTION_DEFAULTS), on_preview=lambda o: calls.append(o))
    assert dlg.chk_syntax.isChecked()
    dlg.chk_syntax.setChecked(False)
    assert calls and calls[-1]["appearance/syntax"] is False
    assert dlg.result_options()["appearance/syntax"] is False


def test_main_window_broadcasts_syntax_toggle(qapp, tmp_path):
    from twinscope.gui import main_window as mw
    from twinscope.gui.options_dialog import OPTION_DEFAULTS

    f = tmp_path / "a.py"
    f.write_text("x = 1\n", encoding="utf-8")
    g = tmp_path / "b.py"
    g.write_text("y = 2\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(SideSource.file(str(f)), SideSource.file(str(g)), kind=SessionKind.TEXT)
    s = w._sessions[0]
    _wait_until(lambda: s.text_view.left.result is not None, qapp)
    opts = dict(OPTION_DEFAULTS)
    opts["appearance/syntax"] = False
    w._apply_options(opts)
    assert s.text_view.left._lang is None  # 广播关闭
    opts["appearance/syntax"] = True
    w._apply_options(opts)
    assert s.text_view.left._lang == "python"  # 广播重开
