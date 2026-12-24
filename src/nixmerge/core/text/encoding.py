"""编码检测与回退链:BOM → charset-normalizer → utf-8 → gbk → latin-1(spec §4.2)。"""
import codecs

from charset_normalizer import from_bytes

from ..types import DecodeResult

_BOMS = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)

_GB_ENCODINGS = ("gb18030", "gbk", "gb2312", "hz")


def decode_bytes(data: bytes) -> DecodeResult:
    for bom, enc in _BOMS:
        if data.startswith(bom):
            try:
                return DecodeResult(data.decode(enc), enc)
            except UnicodeDecodeError:
                pass  # BOM 与内容不符(如截断的 UTF-16):落入回退链(spec §7)
    try:
        return DecodeResult(data.decode("utf-8"), "utf-8")
    except UnicodeDecodeError:
        pass
    matches = from_bytes(data)
    best = matches.best()
    if best is not None:
        # 短样本下 big5/cp949 等可能以更高置信度压过 gb 家族(charset-normalizer 3.5.3
        # 对 gbk 字节 best() 命中 big5,解码出错误汉字);本项目以中文为主,
        # 存在干净 gb 家族候选时优先——正确解码优于置信度排名。
        best = next((m for m in matches if m.encoding in _GB_ENCODINGS), best)
        try:
            return DecodeResult(data.decode(best.encoding), best.encoding)
        except (UnicodeDecodeError, LookupError):
            pass
    for enc in ("gbk", "latin-1"):
        try:
            return DecodeResult(data.decode(enc), enc)
        except UnicodeDecodeError:
            continue
    return DecodeResult(data.decode("latin-1"), "latin-1")


def looks_binary(data: bytes) -> bool:
    return b"\x00" in data[:8192]
