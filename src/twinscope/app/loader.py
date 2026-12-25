"""文本侧装载:大小护栏 → 二进制探测 → 解码(spec §6/§7)。"""
import os

from ..core.text.encoding import decode_bytes, looks_binary
from ..core.types import (
    BinaryFileError,
    CancellationToken,
    DiffOptions,
    FileTooLargeError,
)


def load_text_side(
    path: str,
    opt: DiffOptions,
    token: CancellationToken | None = None,
) -> tuple[str, str]:
    size = os.path.getsize(path)  # 不存在时 OSError 交上层
    if size > opt.max_file_bytes:
        mb = size / (1024 * 1024)
        cap = opt.max_file_bytes / (1024 * 1024)
        raise FileTooLargeError(f"文件 {mb:.1f} MB 超过 {cap:.0f} MB 上限:{path}")
    with open(path, "rb") as f:
        if looks_binary(f.read(8192)):
            raise BinaryFileError(f"疑似二进制文件:{path}")
        if token is not None:
            token.check()
        f.seek(0)
        data = f.read()
    if token is not None:
        token.check()
    dr = decode_bytes(data)
    return dr.text, dr.encoding
