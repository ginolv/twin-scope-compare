import hashlib

import pytest

from twinscope.core import types as T
from twinscope.core.hashring import bytes_hash, file_hash


def test_bytes_hash_matches_blake2b():
    assert bytes_hash(b"abc") == hashlib.blake2b(b"abc", digest_size=16).hexdigest()


def test_bytes_hash_differs():
    assert bytes_hash(b"a") != bytes_hash(b"b")


def test_file_hash(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"hello" * 1000)
    assert file_hash(str(f)) == bytes_hash(b"hello" * 1000)


def test_file_hash_limit_prefixes(tmp_path):
    big = tmp_path / "big.bin"
    small = tmp_path / "small.bin"
    big.write_bytes(b"A" * 100000)
    small.write_bytes(b"A" * 100)
    assert file_hash(str(big), limit=100) == file_hash(str(small), limit=100)


def test_file_hash_cancel(tmp_path):
    f = tmp_path / "y.bin"
    f.write_bytes(b"data")
    tk = T.CancellationToken()
    tk.cancel()
    with pytest.raises(T.CancelledError):
        file_hash(str(f), token=tk)
