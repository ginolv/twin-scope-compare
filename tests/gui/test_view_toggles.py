"""视图菜单显示开关族与缩放(五期菜单细化 Step 2)。

覆盖:五开关接线(勾选 → QSettings → 会话广播)、_apply_options 单点勾选回写
(含选项对话框取消回滚)、行号开关 gutter_w 归零与 wrap 折行宽回归、
缩放夹紧/落盘/重置与快捷键、路由重建后的行号开关重放与三栏转发。
"""
from __future__ import annotations

from PySide6.QtWidgets import QDialog

from twinscope.core.diff.engine import compare
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.gui import main_window as mw
from twinscope.gui.main_window import load_options
from twinscope.gui.options_dialog import OPTION_DEFAULTS
from twinscope.gui.session import SessionKind, SideSource, TextCompareSession
from twinscope.gui.text_view import TextCompareView, _wrap_breaks
from twinscope.gui.triple_view import TripleTextView
from twinscope.gui.theme import view_colors
from tests.gui.helpers import make_mw, two_files

LEFT = "apple\nberry\ncherry\n"
RIGHT = "apple\ncherry\nberry\n"

TOGGLES = (
    ("act_show_ws", "appearance/show_whitespace"),
    ("act_show_lineno", "appearance/show_lineno"),
    ("act_show_inline", "text/show_inline"),
    ("act_wrap", "appearance/wrap"),
    ("act_syntax", "appearance/syntax"),
)


def _view() -> TextCompareView:
    v = TextCompareView(view_colors("light"))
    v.resize(400, 200)
    v.set_display(False, True, 4)
    v.set_result(compare("x" * 80 + "\n", "x" * 80 + "\n", BUILT_IN["default"]))
    return v


def _rich_session(tmp_path) -> TextCompareSession:
    a, b = two_files(tmp_path, LEFT, RIGHT)
    return TextCompareSession(
        view_colors("light"), SideSource.file(a), SideSource.file(b),
        kind=SessionKind.TEXT, title="a.txt",
    )


# ---- 动作注册与默认勾选态 ----

def test_toggle_actions_checkable_with_default_state(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    labels = [act.text() for act in w.menuBar().actions()[2].menu().actions()]
    for label in ("显示空白字符", "显示行号", "显示行内差异", "自动换行", "显示语法高亮"):
        assert label in labels
    for attr, key in TOGGLES:
        act = getattr(w, attr)
        assert act.isCheckable()
        assert act.isChecked() == bool(OPTION_DEFAULTS[key])


# ---- 勾选 → QSettings + 会话广播 ----

def test_toggle_persists_and_broadcasts(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    s = _rich_session(tmp_path)
    w._add_session(s)
    s.text_view.set_result(compare(LEFT, RIGHT, BUILT_IN["default"]))
    qapp.processEvents()
    assert s.text_view.left.gutter_w == s.text_view.left.GUTTER_W

    w.act_show_lineno.setChecked(False)  # toggled → 持久化 + 广播
    assert load_options()["appearance/show_lineno"] is False
    assert s.text_view.left.gutter_w == 0
    assert s.text_view.right.gutter_w == 0
    w.act_show_lineno.setChecked(True)
    assert load_options()["appearance/show_lineno"] is True
    assert s.text_view.left.gutter_w == s.text_view.left.GUTTER_W

    w.act_wrap.setChecked(True)
    assert load_options()["appearance/wrap"] is True
    assert s.text_view.left._display.wrap is True

    w.act_syntax.setChecked(False)
    assert load_options()["appearance/syntax"] is False
    assert s._hl_on is False


# ---- 行号关 → 折行文本区变宽(wrap 折行宽回归) ----

def test_lineno_off_widens_wrap_width(qapp):
    v = _view()
    v.show()
    qapp.processEvents()
    e, _starts, breaks_on = v.left._row_layout(0)
    w = v.left.viewport().width()
    assert breaks_on == _wrap_breaks(e, w - v.left.GUTTER_W - 6, v.left._metrics)
    v.left.set_show_lineno(False)
    e2, _starts2, breaks_off = v.left._row_layout(0)
    assert v.left.gutter_w == 0
    assert breaks_off == _wrap_breaks(e2, w - 6, v.left._metrics), "折行宽须随 gutter 消失重算"
    assert breaks_off != breaks_on


def test_lineno_forward_to_triple_panes(qapp):
    tv = TripleTextView(view_colors("light"))
    assert all(p.gutter_w == p.GUTTER_W for p in tv.panes)
    tv.set_show_lineno(False)
    assert all(p.gutter_w == 0 for p in tv.panes)


def test_lineno_replayed_after_route_rebuild(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    s = _rich_session(tmp_path)
    w._add_session(s)
    s.set_lineno_visible(False)
    assert s.text_view.left.gutter_w == 0
    s._build_view()  # 路由重建(同富路由):新视图按会话缓存重放
    assert s.text_view.left.gutter_w == 0
    assert s.text_view.right.gutter_w == 0


# ---- 选项对话框取消 → 勾选回滚(回显单点 _apply_options) ----

def test_options_cancel_rolls_back_toggle_echo(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    assert load_options()["text/show_inline"] is True  # 默认开(菜单与对话框同键)

    mid: list[bool] = []

    def _exec_flip_then_reject(self):
        self.set_option("text/show_inline", False)  # 对话框内改值:预览即时回写勾选
        mid.append(w.act_show_inline.isChecked())
        self.reject()  # 取消 → rejected → _emit_result(snapshot=True) 构造快照广播
        mid.append(w.act_show_inline.isChecked())
        return QDialog.DialogCode.Rejected

    monkeypatch.setattr(mw.OptionsDialog, "exec", _exec_flip_then_reject)
    w._open_options()
    assert mid == [False, True], "预览即时回写勾选,取消回滚勾回"
    assert load_options()["text/show_inline"] is True, "取消不落盘:QSettings 不受预览扰动"


# ---- 缩放:夹紧、落盘、重置与快捷键 ----

def test_zoom_clamps_persists_and_reset(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    seen: list[int] = []
    monkeypatch.setattr(w, "_broadcast_font", lambda _f, sz: seen.append(sz))
    w._zoom(2)
    w._zoom(200)
    w._zoom(-200)
    assert seen == [12, 48, 6]
    assert load_options()["appearance/font_size"] == 6
    w._zoom_reset()
    assert seen[-1] == OPTION_DEFAULTS["appearance/font_size"]
    assert load_options()["appearance/font_size"] == OPTION_DEFAULTS["appearance/font_size"]


def test_zoom_shortcuts(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    assert {k.toString() for k in w.act_zoom_in.shortcuts()} == {"Ctrl++", "Ctrl+="}
    assert w.act_zoom_out.shortcut().toString() == "Ctrl+-"
    assert w.act_zoom_reset.shortcut().toString() == "Ctrl+0"
