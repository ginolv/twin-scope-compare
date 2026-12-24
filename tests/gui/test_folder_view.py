from PySide6.QtCore import QModelIndex, QItemSelectionModel, Qt

from twinscope.core import types as T
from twinscope.core.rules.ruleset import BUILT_IN, RuleSet
from twinscope.core.scan.scanner import FolderScanner
from twinscope.gui.folder_view import FolderView, format_size
from tests.gui.helpers import write_tree


def _fixture(tmp_path):
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"same.txt": "1", "diff.txt": "x", "sub/inner.txt": "i"})
    write_tree(rp, {"same.txt": "1", "diff.txt": "y"})  # inner.txt 仅左侧 → sub 目录聚合染色
    res = FolderScanner().compare(
        str(lp), str(rp), T.CompareOptions(mode=T.CompareMode.CONTENT), BUILT_IN["default"]
    )
    view = FolderView()
    view.set_result(res)
    return res, view


def _ignored_fixture(tmp_path):
    """含忽略项的视图:*.log 文件忽略 + build 目录忽略(不递归)。"""
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"keep.txt": "1", "a.log": "2", "build/x.txt": "3"})
    write_tree(rp, {"keep.txt": "2", "a.log": "3"})
    rules = RuleSet(rule_id="t", exclude_globs=("*.log",), exclude_dir_globs=("build",))
    res = FolderScanner().compare(
        str(lp), str(rp), T.CompareOptions(mode=T.CompareMode.CONTENT), rules
    )
    view = FolderView()
    view.set_result(res)
    return res, view


def test_format_size():
    assert format_size(512) == "512 B"
    assert format_size(2048) == "2.0 KB"
    assert format_size(5 * 1024 * 1024) == "5.0 MB"


def test_tree_and_data(qapp, tmp_path):
    res, view = _fixture(tmp_path)
    m = view.model()
    assert m.rowCount() == 3  # same.txt / diff.txt / sub
    sub = m.index_of_relpath("sub")
    assert sub.isValid()
    assert m.rowCount(sub) == 1  # inner.txt
    assert m.data(m.index_of_relpath("diff.txt").siblingAtColumn(3)) == "不同"
    assert m.data(m.index_of_relpath("same.txt").siblingAtColumn(3)) == "相同"
    assert m.data(sub.siblingAtColumn(3)) == "含差异"  # 目录聚合染色


def test_filter(qapp, tmp_path):
    _, view = _fixture(tmp_path)
    m = view.model()
    view.set_filter(same=True, different=False, left_only=True, right_only=True)
    names = [m.data(m.index(row, 0)) for row in range(m.rowCount())]
    assert names == ["same.txt", "sub"]  # diff.txt 被隐藏;sub 因子树可见保留
    view.set_filter(same=False, different=True, left_only=False, right_only=False)
    names = [m.data(m.index(row, 0)) for row in range(m.rowCount())]
    assert names == ["diff.txt"]  # inner.txt 仅左侧被隐藏,子树无可见 → sub 隐藏


def test_double_click_emits(qapp, tmp_path):
    res, view = _fixture(tmp_path)
    got = []
    view.open_text_compare.connect(lambda lp, rp: got.append((lp, rp)))
    view._on_double(view.model().index_of_relpath("diff.txt"))
    assert len(got) == 1
    assert got[0][0].endswith("diff.txt") and str(res.left_root) in got[0][0]
    assert got[0][1].endswith("diff.txt") and str(res.right_root) in got[0][1]
    view._on_double(view.model().index_of_relpath("sub"))  # 目录不下钻
    assert len(got) == 1


# ---- 五期任务:忽略项渲染/显隐/下钻屏蔽 ----

def test_ignored_rows_hidden_by_default(qapp, tmp_path):
    res, view = _ignored_fixture(tmp_path)
    m = view.model()
    names = [m.data(m.index(row, 0)) for row in range(m.rowCount())]
    assert names == ["keep.txt"], "忽略项默认隐藏(仅普通行可见)"
    assert res.stats.ignored == 2  # a.log + build


def test_ignored_rows_shown_when_toggled(qapp, tmp_path):
    _, view = _ignored_fixture(tmp_path)
    m = view.model()
    view.set_show_ignored(True)
    names = [m.data(m.index(row, 0)) for row in range(m.rowCount())]
    assert names == ["a.log", "build", "keep.txt"]  # relpath 排序
    ig = m.index_of_relpath("a.log")
    assert m.data(ig.siblingAtColumn(3)) == "已忽略"
    fg = m.data(ig, Qt.ItemDataRole.ForegroundRole)
    assert fg is not None and fg.name() == "#9e9e9e"
    view.set_show_ignored(False)
    names = [m.data(m.index(row, 0)) for row in range(m.rowCount())]
    assert names == ["keep.txt"]


def test_set_filter_keeps_ignored_visibility(qapp, tmp_path):
    """4 态过滤切换不重置忽略项显隐(独立开关)。"""
    _, view = _ignored_fixture(tmp_path)
    view.set_show_ignored(True)
    view.set_filter(same=False, different=True, left_only=True, right_only=True)
    m = view.model()
    names = [m.data(m.index(row, 0)) for row in range(m.rowCount())]
    assert "a.log" in names and "build" in names  # 显隐保持开


def test_ignored_double_click_blocked(qapp, tmp_path):
    _, view = _ignored_fixture(tmp_path)
    view.set_show_ignored(True)
    got = []
    view.open_text_compare.connect(lambda lp, rp: got.append((lp, rp)))
    view._on_double(view.model().index_of_relpath("a.log"))  # 忽略文件不下钻
    view._on_double(view.model().index_of_relpath("build"))  # 忽略目录本就不下钻
    assert got == []


def test_ignored_dir_children_absent(qapp, tmp_path):
    """忽略目录整树一个条目:子文件不入 rows,目录行不参与聚合染色。"""
    _, view = _ignored_fixture(tmp_path)
    view.set_show_ignored(True)
    m = view.model()
    build = m.index_of_relpath("build")
    assert build.isValid()
    assert m.rowCount(build) == 0  # x.txt 不存在
    assert m.data(build.siblingAtColumn(3)) == "已忽略"  # 非聚合「含差异」


# ---- 五期任务:右键菜单(行级复制方向矩阵 / 加入忽略列表两级) ----

def _row(rel, status, is_dir=False):
    e = T.VfsEntry(rel, rel.rsplit("/", 1)[-1], is_dir)
    le, ri = (e, None) if status is T.EntryStatus.LEFT_ONLY else \
             (None, e) if status is T.EntryStatus.RIGHT_ONLY else (e, e)
    return T.AlignedRow(rel, rel.rsplit("/", 1)[-1], is_dir, status, le, ri)


def test_allowed_copy_directions_matrix():
    from twinscope.gui.folder_view import allowed_copy_directions
    L, R, D, S = (T.EntryStatus.LEFT_ONLY, T.EntryStatus.RIGHT_ONLY,
                  T.EntryStatus.DIFFERENT, T.EntryStatus.SAME)
    assert allowed_copy_directions([_row("a", L)]) == {"to_right"}
    assert allowed_copy_directions([_row("a", R)]) == {"to_left"}
    assert allowed_copy_directions([_row("a", D)]) == {"to_right", "to_left"}
    assert allowed_copy_directions([_row("d", D, True)]) == set()  # DIFFERENT 目录类型冲突
    assert allowed_copy_directions([_row("d", L, True)]) == {"to_right"}  # 单侧目录可整树复制
    assert allowed_copy_directions([_row("a", S)]) == set()  # SAME 无可复制
    assert allowed_copy_directions([_row("a", L), _row("b", D)]) == {"to_right"}
    assert allowed_copy_directions([_row("a", L), _row("b", R)]) == set()  # 混合方向互斥
    ig = T.AlignedRow("i", "i", False, T.EntryStatus.IGNORED, _row("i", L).left, _row("i", L).left)
    assert allowed_copy_directions([ig]) == set()  # IGNORED 不可复制



def _fake_menu(monkeypatch, choose_text=None):
    """QMenu 替身:记录全部 action(text+enabled),exec 按 choose_text 返回(None=关闭)。"""
    captured = {"all_actions": []}

    class FakeAction:
        def __init__(self, text):
            self.text = text
            self._enabled = True

        def setEnabled(self, on):
            self._enabled = bool(on)

    class FakeMenu:
        def __init__(self, _parent=None):
            self.actions = []

        def addAction(self, text):
            a = FakeAction(text)
            self.actions.append(a)
            captured["all_actions"].append(a)
            return a

        def addSeparator(self):
            return None

        def addMenu(self, _text):
            return FakeMenu()

        def exec(self, _gp):
            if choose_text is None:
                return None
            return next((a for a in captured["all_actions"]
                         if a.text == choose_text), None)

    import twinscope.gui.folder_view as fv_mod
    monkeypatch.setattr(fv_mod, "QMenu", FakeMenu)
    return captured


def _select(view, rel):
    idx = view.model().index_of_relpath(rel)
    view.selectionModel().select(
        idx, QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows)
    view.setCurrentIndex(idx)
    return idx


def test_context_menu_labels_and_enable_matrix(qapp, tmp_path, monkeypatch):
    _, view = _ignored_fixture(tmp_path)
    view.set_show_ignored(True)
    _select(view, "keep.txt")  # DIFFERENT 文件 → 双向可复制,可加入忽略
    captured = _fake_menu(monkeypatch)  # choose None:仅看菜单不选择
    view._on_context_menu(view.viewport().rect().center())
    acts = {a.text: a._enabled for a in captured["all_actions"]}
    # 「添加至忽略列表」是子菜单标题(QMenu 非 QAction),其条目即后两项
    assert acts == {
        "复制到右侧": True, "复制到左侧": True,
        "会话级别": True, "用户级别(含新会话)": True,
    }


def test_context_menu_ignore_disabled_for_ignored_rows(qapp, tmp_path, monkeypatch):
    _, view = _ignored_fixture(tmp_path)
    view.set_show_ignored(True)
    _select(view, "a.log")  # IGNORED 文件:不可复制也不可再忽略
    captured = _fake_menu(monkeypatch)
    view._on_context_menu(view.viewport().rect().center())
    acts = {a.text: a._enabled for a in captured["all_actions"]}
    assert acts["复制到右侧"] is False and acts["复制到左侧"] is False
    assert acts["会话级别"] is False and acts["用户级别(含新会话)"] is False


def test_context_menu_copy_emit(qapp, tmp_path, monkeypatch):
    _, view = _ignored_fixture(tmp_path)
    copied = []
    view.copy_rows_requested.connect(lambda rows, d: copied.append((list(rows), d)))
    _select(view, "keep.txt")
    _fake_menu(monkeypatch, choose_text="复制到左侧")
    view._on_context_menu(view.viewport().rect().center())
    assert len(copied) == 1 and copied[0][1] == "to_left"
    assert copied[0][0][0].relpath == "keep.txt"


def test_context_menu_ignore_emit_levels(qapp, tmp_path, monkeypatch):
    _, view = _ignored_fixture(tmp_path)
    ignored = []
    view.ignore_rows_requested.connect(lambda rows, lv: ignored.append((list(rows), lv)))
    _select(view, "keep.txt")
    _fake_menu(monkeypatch, choose_text="会话级别")
    view._on_context_menu(view.viewport().rect().center())
    assert len(ignored) == 1 and ignored[0][1] == "session"
    assert ignored[0][0][0].relpath == "keep.txt"
    _fake_menu(monkeypatch, choose_text="用户级别(含新会话)")
    view._on_context_menu(view.viewport().rect().center())
    assert ignored[-1][1] == "user"


def test_context_menu_no_popup_without_result_or_selection(qapp, tmp_path, monkeypatch):
    _, view = _ignored_fixture(tmp_path)
    view.set_show_ignored(True)
    view.selectionModel().clearSelection()
    view.setCurrentIndex(view.model().index_of_relpath("keep.txt"))  # 光标兜底 → 弹
    captured = _fake_menu(monkeypatch)
    view._on_context_menu(view.viewport().rect().center())
    assert captured["all_actions"], "有光标行 → 菜单弹出"
    captured2 = _fake_menu(monkeypatch)
    view.selectionModel().clearSelection()
    view.setCurrentIndex(QModelIndex())  # 无选区无光标 → 不弹
    view._on_context_menu(view.viewport().rect().center())
    assert captured2["all_actions"] == []
