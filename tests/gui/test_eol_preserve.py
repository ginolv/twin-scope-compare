"""终审 I1:保存换行样式保留(spec §2.3「换行符样式保留」)——CRLF 往返/主流 EOL 契约。

声明语义(与 README 同步):
- 装载时按侧记录主流换行样式(``_eols``:``\r\n`` 严格多于孤立 ``\n`` → ``\r\n``,
  否则 ``\n``;worker 路径与 _read_file 同步兜底路径同源);
- 保存前把 Qt 归一后的 ``\n`` 缓冲还原为记录的主流样式(QPlainTextEdit setPlainText
  把 ``\r\n`` 归一为 ``\n``,直接落盘会把 CRLF 文件改写为 LF)——混合换行按主流
  样式归一(接受并申报的语义);
- blank 侧另存为:用户键入内容无原始 EOL 可循 → 缓冲原样落盘(newline="")。
"""

from twinscope.gui import main_window as mw
from twinscope.gui.session import SessionKind, SideSource, TextCompareSession
from twinscope.gui.theme import view_colors
from tests.gui.helpers import make_mw


def _crlf_session(tmp_path, **kw):
    a = tmp_path / "a.txt"
    a.write_bytes(b"alpha\r\nbeta\r\n")
    b = tmp_path / "b.txt"
    b.write_bytes(b"alpha\r\ngamma\r\n")
    kw.setdefault("kind", SessionKind.TEXT)
    return TextCompareSession(
        view_colors("light"), SideSource.file(str(a)), SideSource.file(str(b)), **kw
    )


def test_dominant_eol_matrix():
    from twinscope.gui.session import dominant_eol

    assert dominant_eol("a\r\nb\r\n") == "\r\n"  # 纯 CRLF
    assert dominant_eol("a\nb\n") == "\n"  # 纯 LF
    assert dominant_eol("a\r\nb\r\nc\r\nd\n") == "\r\n", "3 CRLF vs 1 LF → 主流 CRLF"
    assert dominant_eol("a\r\nb\nc\nd\n") == "\n", "1 CRLF vs 3 LF → 主流 LF"
    assert dominant_eol("no newline") == "\n"  # 无换行 → 缺省 \n
    assert dominant_eol("") == "\n"


def test_sync_read_records_dominant_eol(qapp, tmp_path):
    """装载即记录:_read_file 同步兜底路径(F4/换源/F5)与 worker 同源。"""
    s = _crlf_session(tmp_path)
    assert s._eols == {}, "未装载前无记录"
    s.set_view_mode("editing")  # 冷缓存 → _read_file 同步兜底
    assert s._eols == {"left": "\r\n", "right": "\r\n"}


def test_save_crlf_file_roundtrips_crlf(qapp, tmp_path):
    """终审 I1 主回归:CRLF 文件编辑保存后磁盘仍为 CRLF(修复前被改写为 LF)。"""
    s = _crlf_session(tmp_path)
    s.set_view_mode("editing")
    assert s.editor_view.left_edit.toPlainText() == "alpha\nbeta\n", "Qt 缓冲已归一为 \\n 域"
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    assert s.save_side("left") == "saved"
    a = s.l_src.value
    with open(a, "rb") as f:
        assert f.read() == b"alpha\r\nBETA\r\n", "CRLF 往返:缓冲 \\n 还原为记录的主流 \\r\\n"
    assert s._text_cache["left"] == "alpha\r\nBETA\r\n", "缓存 = 盘上真实文本"


def test_save_lf_file_stays_lf(qapp, tmp_path):
    """LF 文件行为不变:原样落盘,不得引入 \\r。"""
    a = tmp_path / "a.txt"
    a.write_bytes(b"l1\nl2\n")
    b = tmp_path / "b.txt"
    b.write_bytes(b"r1\n")
    s = TextCompareSession(
        view_colors("light"), SideSource.file(str(a)), SideSource.file(str(b)),
        kind=SessionKind.TEXT,
    )
    s.set_view_mode("editing")
    assert s._eols == {"left": "\n", "right": "\n"}
    s.editor_view.left_edit.setPlainText("l1\nL2\n")
    assert s.save_side("left") == "saved"
    with open(str(a), "rb") as f:
        assert f.read() == b"l1\nL2\n"


def test_save_mixed_eol_normalizes_to_dominant(qapp, tmp_path):
    """混合换行(3 CRLF + 1 LF)→ 按主流样式归一(申报语义)。"""
    a = tmp_path / "a.txt"
    a.write_bytes(b"l1\r\nl2\r\nl3\r\nl4\n")
    b = tmp_path / "b.txt"
    b.write_bytes(b"r1\n")
    s = TextCompareSession(
        view_colors("light"), SideSource.file(str(a)), SideSource.file(str(b)),
        kind=SessionKind.TEXT,
    )
    s.set_view_mode("editing")
    s.editor_view.left_edit.setPlainText("l1\nl2\nl3\nl4\n")
    assert s.save_side("left") == "saved"
    with open(str(a), "rb") as f:
        assert f.read() == b"l1\r\nl2\r\nl3\r\nl4\r\n", "主流 CRLF 归一"


def test_save_single_line_no_trailing_newline_untouched(qapp, tmp_path):
    """无换行的单行文件:缓冲原样写,不得补换行符。"""
    a = tmp_path / "a.txt"
    a.write_bytes(b"lonely")
    b = tmp_path / "b.txt"
    b.write_bytes(b"r")
    s = TextCompareSession(
        view_colors("light"), SideSource.file(str(a)), SideSource.file(str(b)),
        kind=SessionKind.TEXT,
    )
    s.set_view_mode("editing")
    s.editor_view.left_edit.setPlainText("lonely-edited")
    assert s.save_side("left") == "saved"
    with open(str(a), "rb") as f:
        assert f.read() == b"lonely-edited"


def test_blank_side_save_as_writes_buffer_verbatim(qapp, tmp_path, monkeypatch):
    """blank 侧另存为:键入内容无原始 EOL → \\n 原样落盘(声明语义)。"""
    from PySide6.QtWidgets import QFileDialog

    s = TextCompareSession(
        view_colors("light"), SideSource.blank(""), SideSource.blank(""),
        kind=SessionKind.TEXT_COMPARE,
    )
    s.set_view_mode("editing")
    s.editor_view.left_edit.setPlainText("d1\nd2\n")
    out = tmp_path / "out.txt"
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        staticmethod(lambda *a, **k: (str(out), "")))
    assert s.save_side("left") == "saved-as"
    with open(str(out), "rb") as f:
        assert f.read() == b"d1\nd2\n"
    assert s._eols.get("left") is None, "blank 侧无原始 EOL 记录"


# ---- worker 契约:主流 EOL 随原文/编码一并回填 ----


def test_text_task_returns_eols(qapp, tmp_path):
    from twinscope.core.rules.ruleset import BUILT_IN
    from twinscope.core.types import DiffOptions

    a = tmp_path / "a.txt"
    a.write_bytes(b"a\r\nb\r\n")
    b = tmp_path / "b.txt"
    b.write_bytes(b"x\n")
    payload = mw.MainWindow._text_task(
        SideSource.file(str(a)), SideSource.file(str(b)), DiffOptions(),
        BUILT_IN["default"], None,
    )
    assert len(payload) == 7
    assert payload[5:7] == ("\r\n", "\n"), "逐侧主流 EOL 随载荷携带"


def test_text_done_fills_eols(qapp, tmp_path, monkeypatch):
    from twinscope.core.diff.engine import compare
    from twinscope.core.rules.ruleset import BUILT_IN

    w = make_mw(qapp, monkeypatch)
    s = _crlf_session(tmp_path)
    w._add_session(s)
    res = compare("x\r\n", "y\n", BUILT_IN["default"])
    w._text_done((res, "x\r\n", "y\n", "utf-8", "utf-8", "\r\n", "\n"), w._generation, s)
    assert s._eols == {"left": "\r\n", "right": "\n"}, "worker 路径的 EOL 回填"


def test_reload_side_refreshes_eol(qapp, tmp_path):
    """F5 重载后 EOL 记录随盘上最新内容刷新(外部 CRLF→LF 改写后保存不再还原 CRLF)。"""
    s = _crlf_session(tmp_path)
    s.set_view_mode("editing")
    assert s._eols["left"] == "\r\n"
    a = s.l_src.value
    with open(a, "wb") as f:
        f.write(b"alpha\nBETA\n")  # 外部改写为 LF
    s.reload("left")
    assert s._eols["left"] == "\n", "重载按新盘文重记主流 EOL"
    s.editor_view.left_edit.setPlainText("alpha\nBETA2\n")
    assert s.save_side("left") == "saved"
    with open(a, "rb") as f:
        assert f.read() == b"alpha\nBETA2\n", "新记录生效:不再还原旧 CRLF"
