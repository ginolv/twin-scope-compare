import codecs

from twinscope.core import types as T
from twinscope.core.text.encoding import decode_bytes, looks_binary


def test_utf8():
    r = decode_bytes("中文内容".encode("utf-8"))
    assert r.text == "中文内容"
    assert r.encoding == "utf-8"


def test_utf8_bom():
    r = decode_bytes("héllo".encode("utf-8-sig"))
    assert r.text == "héllo"
    assert r.encoding == "utf-8-sig"


def test_utf16_bom():
    r = decode_bytes("中文".encode("utf-16"))
    assert r.text == "中文"


def test_gbk_fallback():
    r = decode_bytes("中文".encode("gbk"))  # 非 utf-8 → 探测/回退
    assert r.text == "中文"


def test_latin1_never_fails():
    raw = bytes([0xFF, 0xFE, 0x00])[:2] + b"abc"  # 非法 utf-8/gbk 序列兜底
    r = decode_bytes(bytes(range(0x80, 0x100)))
    assert isinstance(r.text, str)


def test_looks_binary():
    assert looks_binary(b"abc\x00def")
    assert not looks_binary("纯文本".encode("utf-8"))


def test_decode_result_type():
    r = decode_bytes(b"ok")
    assert isinstance(r, T.DecodeResult)


def test_truncated_utf16_bom_falls_through():
    # UTF-16 BOM + 奇数长度载荷:BOM 分支必须回退而非崩溃(spec §7)
    r = decode_bytes(codecs.BOM_UTF16_LE + "中".encode("utf-16-le")[:1])
    assert isinstance(r.text, str)


def test_utf8_bom_on_non_utf8_body_falls_through():
    r = decode_bytes(codecs.BOM_UTF8 + "中文".encode("gbk"))
    assert isinstance(r.text, str)
