"""Task 10B 启动参数解析纯函数矩阵(规格 2026-12-05-phase1c §2;文件系统谓词注入,零 Qt)。"""
from dataclasses import is_dataclass

from twinscope.app.launch_args import LaunchError, LaunchRequest, parse_launch_args


def _fs(files=(), dirs=()):
    """注入用假文件系统谓词(集合成员判定,与真实 IO 无关)。"""
    files, dirs = set(files), set(dirs)

    def isfile(p):
        return p in files

    def isdir(p):
        return p in dirs

    def exists(p):
        return p in files or p in dirs

    return isfile, isdir, exists


def _parse(paths, files=(), dirs=()):
    return parse_launch_args(paths, *_fs(files, dirs))


# ---- 绑定接口形态 ----

def test_launch_request_is_dataclass_with_kind_paths():
    req = LaunchRequest("two_files", ["a", "b"])
    assert is_dataclass(req)
    assert req.kind == "two_files"
    assert req.paths == ["a", "b"]
    assert req.message == ""  # 有效 kind 无弹窗文案


def test_launch_error_is_dataclass_with_message():
    err = LaunchError("路径不存在: x")
    assert is_dataclass(err)
    assert err.message == "路径不存在: x"


# ---- 行为矩阵(规格 §2 逐行) ----

def test_no_args_none():
    req = _parse([])
    assert isinstance(req, LaunchRequest)
    assert req.kind == "none"
    assert req.paths == []
    assert req.message == ""


def test_one_file():
    req = _parse(["a.txt"], files=["a.txt"])
    assert isinstance(req, LaunchRequest)
    assert req.kind == "one_file"
    assert req.paths == ["a.txt"]
    assert req.message == ""


def test_two_files():
    req = _parse(["a.txt", "b.txt"], files=["a.txt", "b.txt"])
    assert isinstance(req, LaunchRequest)
    assert req.kind == "two_files"
    assert req.paths == ["a.txt", "b.txt"]
    assert req.message == ""


def test_three_files_deferred_message():
    req = _parse(["a", "b", "c"], files=["a", "b", "c"])
    assert isinstance(req, LaunchRequest)
    assert req.kind == "three_files"
    assert req.paths == ["a", "b", "c"]
    assert req.message == "三方文件对比将在后续版本提供"


def test_one_dir():
    req = _parse(["d"], dirs=["d"])
    assert isinstance(req, LaunchRequest)
    assert req.kind == "one_dir"
    assert req.paths == ["d"]
    assert req.message == ""


def test_two_dirs():
    req = _parse(["d1", "d2"], dirs=["d1", "d2"])
    assert isinstance(req, LaunchRequest)
    assert req.kind == "two_dirs"
    assert req.paths == ["d1", "d2"]
    assert req.message == ""


def test_three_dirs_deferred_message():
    req = _parse(["d1", "d2", "d3"], dirs=["d1", "d2", "d3"])
    assert isinstance(req, LaunchRequest)
    assert req.kind == "three_dirs"
    assert req.message == "文件夹暂仅支持两方对比"


def test_mixed_types_message():
    req = _parse(["a.txt", "d"], files=["a.txt"], dirs=["d"])
    assert isinstance(req, LaunchRequest)
    assert req.kind == "mixed"
    assert req.message == "参数类型必须一致"


def test_nonexistent_path_error_message():
    err = _parse(["ghost.txt"])
    assert isinstance(err, LaunchError)
    assert err.message == "路径不存在: ghost.txt"


def test_nonexistent_reported_for_first_missing_among_valid():
    err = _parse(["a.txt", "ghost"], files=["a.txt"])
    assert isinstance(err, LaunchError)
    assert err.message == "路径不存在: ghost"


def test_same_path_twice_allowed_no_dedup():
    """规格矩阵:2 个同路径文件(如 a a)→ 允许,不去重。"""
    req = _parse(["a.txt", "a.txt"], files=["a.txt"])
    assert isinstance(req, LaunchRequest)
    assert req.kind == "two_files"
    assert req.paths == ["a.txt", "a.txt"]


# ---- 矩阵之外的现实防护(申报决策) ----

def test_more_than_three_paths_rejected():
    err = _parse(["a", "b", "c", "d"], files=["a", "b", "c", "d"])
    assert isinstance(err, LaunchError)
    assert "3" in err.message


def test_exists_but_neither_file_nor_dir_treated_missing():
    err = _parse(["weird"], files=set(), dirs=set())
    # exists 注入为 False → 与不存在同路(真实 FS 中 fifo/socket 等特殊条目同理降级)
    fake = parse_launch_args(
        ["weird"],
        isfile=lambda p: False,
        isdir=lambda p: False,
        exists=lambda p: True,
    )
    assert isinstance(err, LaunchError)
    assert isinstance(fake, LaunchError)
    assert fake.message == "路径不存在: weird"
