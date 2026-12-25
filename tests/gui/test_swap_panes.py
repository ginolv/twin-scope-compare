"""交换左右窗格(五期菜单细化 Step 4)。

覆盖:TextCompareSession.swap_sides(来源/缓存/地址条对调,脏与编辑态拒绝,
编辑器路由视图内容即时对调)、主窗 _swap_current 逐会话分派与 rerun 发出、
门控矩阵(首页/富/编辑器/hex/table/image/folder/triple)、拖放换根待确认期禁用。
"""
from __future__ import annotations

from PySide6.QtTest import QTest

from twinscope.core.diff.engine import compare
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.gui.image_view import ImageSessionView
from twinscope.gui.session import (
    FolderSession,
    HexSession,
    SessionKind,
    SideSource,
    TableSession,
    TextCompareSession,
    TripleSession,
)
from twinscope.gui.theme import view_colors
from tests.gui.helpers import make_mw, two_files

LEFT = "apple\nberry\ncherry\n"
RIGHT = "apple\ncherry\nberry\n"


def _rich_session(tmp_path) -> TextCompareSession:
    a, b = two_files(tmp_path, LEFT, RIGHT)
    return TextCompareSession(
        view_colors("light"), SideSource.file(a), SideSource.file(b),
        kind=SessionKind.TEXT, title="a.txt",
    )


def _editor_session() -> TextCompareSession:
    return TextCompareSession(
        view_colors("light"), SideSource.clipboard("aa\n"), SideSource.clipboard("bb\n"),
    )


def _spied(session, seen: list) -> None:
    session.rerunRequested.connect(lambda: seen.append(1))


# ---- 会话层 swap_sides ----

def test_swap_sides_swaps_sources_and_caches(qapp, tmp_path):
    s = _rich_session(tmp_path)
    l_src, r_src = s.l_src, s.r_src
    s._text_cache = {"left": "L", "right": "R"}
    s._encodings = {"left": "utf-8", "right": "gbk"}
    assert s.swap_sides() is True
    assert s.l_src is r_src and s.r_src is l_src
    assert s._text_cache == {"left": "R", "right": "L"}
    assert s._encodings == {"left": "gbk", "right": "utf-8"}


def test_swap_sides_rejects_editing_and_dirty(qapp, tmp_path):
    s = _rich_session(tmp_path)
    s.set_view_mode("editing")
    assert s.swap_sides() is False, "编辑态(未脏)仍拒绝:视图重建会丢编辑上下文"
    QTest.keyClicks(s.editor_view.left_edit, "X")
    assert s.is_dirty
    assert s.swap_sides() is False


def test_editor_route_swap_shows_swapped_texts(qapp):
    s = _editor_session()
    assert s.swap_sides() is True
    qapp.processEvents()
    assert s.editor_view.texts() == ("bb\n", "aa\n")


# ---- 主窗分派与门控 ----

def test_main_window_swap_rich_session(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    s = _rich_session(tmp_path)
    w._add_session(s)
    s.text_view.set_result(compare(LEFT, RIGHT, BUILT_IN["default"]))
    qapp.processEvents()
    assert w.act_swap.isEnabled()
    seen: list = []
    _spied(s, seen)
    l_src, r_src = s.l_src, s.r_src
    w.act_swap.trigger()
    assert seen == [1], "交换后须发出 rerun(worker 重比新投影)"
    assert s.l_src is r_src and s.r_src is l_src
    assert s.text_view is not None and s.text_view.left.result is None, "富视图重建待重比"


def test_main_window_swap_folder_session(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    s = FolderSession(view_colors("light"))
    s.left_root = str(tmp_path / "L")
    s.right_root = str(tmp_path / "R")
    w._add_session(s)
    seen: list = []
    _spied(s, seen)
    w.act_swap.trigger()
    assert seen == [1]
    assert s.left_root == str(tmp_path / "R")
    assert s.right_root == str(tmp_path / "L")


def test_folder_swap_gated_while_pending_root(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    s = FolderSession(view_colors("light"))
    s.left_root = str(tmp_path / "L")
    s.right_root = str(tmp_path / "R")
    s._pending_root = ("left", str(tmp_path / "L"))  # 拖放换根待确认
    w._add_session(s)
    assert not w.act_swap.isEnabled()


def test_main_window_swap_hex_and_table(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    hs = HexSession(view_colors("light"), {"l": "a.bin", "r": "b.bin"})
    w._add_session(hs)
    seen: list = []
    _spied(hs, seen)
    w.act_swap.trigger()
    assert seen == [1]
    assert hs.params == {"l": "b.bin", "r": "a.bin"}

    ts = TableSession(view_colors("light"), {"l": "a.csv", "r": "b.csv"})
    w._add_session(ts)
    seen.clear()
    _spied(ts, seen)
    w.act_swap.trigger()
    assert seen == [1]
    assert ts.params["l"] == "b.csv" and ts.params["r"] == "a.csv"


def test_main_window_swap_image(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    s = ImageSessionView(view_colors("light"))
    s.params = ("left.png", "right.png")
    w._add_session(s)
    seen: list = []
    _spied(s, seen)
    w.act_swap.trigger()
    assert seen == [1]
    assert s.params == ("right.png", "left.png")


def test_swap_gates_by_session_type(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    qapp.processEvents()
    assert not w.act_swap.isEnabled()  # 首页

    s = _editor_session()
    w._add_session(s)
    qapp.processEvents()
    assert w.act_swap.isEnabled()  # 编辑器路由(非脏非编辑)可换

    t = TripleSession(view_colors("light"), ("a.txt", "b.txt", "c.txt"))
    w._add_session(t)
    qapp.processEvents()
    assert not w.act_swap.isEnabled()  # 三方比较不适用
