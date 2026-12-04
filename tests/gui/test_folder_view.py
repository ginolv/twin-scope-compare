from twinscope.core import types as T
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.core.scan.scanner import FolderScanner
from twinscope.gui.folder_view import FolderView, format_size


def _mk(root, files: dict[str, str]):
    import os

    for rel, content in files.items():
        p = os.path.join(str(root), *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)


def _fixture(tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"same.txt": "1", "diff.txt": "x", "sub/inner.txt": "i"})
    _mk(r, {"same.txt": "1", "diff.txt": "y"})  # inner.txt 仅左侧 → sub 目录聚合染色
    res = FolderScanner().compare(
        str(l), str(r), T.CompareOptions(mode=T.CompareMode.CONTENT), BUILT_IN["default"]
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
    names = [m.data(m.index(r, 0)) for r in range(m.rowCount())]
    assert names == ["same.txt", "sub"]  # diff.txt 被隐藏;sub 因子树可见保留
    view.set_filter(same=False, different=True, left_only=False, right_only=False)
    names = [m.data(m.index(r, 0)) for r in range(m.rowCount())]
    assert names == ["diff.txt"]  # inner.txt 仅左侧被隐藏,子树无可见 → sub 隐藏


def test_double_click_emits(qapp, tmp_path):
    res, view = _fixture(tmp_path)
    got = []
    view.open_text_compare.connect(lambda l, r: got.append((l, r)))
    view._on_double(view.model().index_of_relpath("diff.txt"))
    assert len(got) == 1
    assert got[0][0].endswith("diff.txt") and str(res.left_root) in got[0][0]
    assert got[0][1].endswith("diff.txt") and str(res.right_root) in got[0][1]
    view._on_double(view.model().index_of_relpath("sub"))  # 目录不下钻
    assert len(got) == 1
