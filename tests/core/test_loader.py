import pytest

from twinscope.app.loader import load_text_side
from twinscope.core.types import BinaryFileError, DiffOptions, FileTooLargeError


def test_loader_too_large(tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x" * 300, encoding="utf-8")
    with pytest.raises(FileTooLargeError):
        load_text_side(str(f), DiffOptions(max_file_bytes=100))


def test_loader_binary(tmp_path):
    f = tmp_path / "b.bin"
    f.write_bytes(b"\x00\x01binary")
    with pytest.raises(BinaryFileError):
        load_text_side(str(f), DiffOptions())


def test_loader_ok_gbk(tmp_path):
    f = tmp_path / "ok.txt"
    f.write_bytes("中文".encode("gbk"))
    text, enc = load_text_side(str(f), DiffOptions())
    assert text == "中文"
    assert enc.lower().startswith("gb")
