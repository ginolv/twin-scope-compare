"""blake2b 哈希:文件/字节串,分块读取,支持取消(spec §2/§4.3)。"""
import hashlib

from .types import CancellationToken


def bytes_hash(data: bytes) -> str:
    return hashlib.blake2b(data, digest_size=16).hexdigest()


def file_hash(
    path: str,
    limit: int | None = None,
    chunk: int = 1024 * 1024,
    token: CancellationToken | None = None,
) -> str:
    h = hashlib.blake2b(digest_size=16)
    remaining = limit
    with open(path, "rb") as f:
        while True:
            if token is not None:
                token.check()
            n = chunk if remaining is None else min(chunk, remaining)
            if n <= 0:
                break
            data = f.read(n)
            if not data:
                break
            h.update(data)
            if remaining is not None:
                remaining -= len(data)
    return h.hexdigest()
