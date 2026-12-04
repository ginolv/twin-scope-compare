import struct

import numpy as np
import pytest

from twinscope.app.image_loader import (
    ImageDecodeError,
    ImageTooLargeError,
    load_image_array,
)


def _write_png(tmp_path, w=4, h=4, color=(10, 20, 30, 255)):
    from PySide6.QtGui import QImage

    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    img.fill(0)
    for y in range(h):
        for x in range(w):
            img.setPixelColor(x, y, __import__("PySide6.QtGui", fromlist=["QColor"]).QColor(*color))
    p = tmp_path / "a.png"
    assert img.save(str(p))
    return str(p)


def _write_solid_png(tmp_path, w, h, name="solid.png"):
    from PySide6.QtGui import QImage

    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    img.fill(1)
    p = tmp_path / name
    assert img.save(str(p))
    return str(p)


def _write_bmp_header(tmp_path, w, h, name="big.bmp"):
    # 仅 BMP 头(BITMAPINFOHEADER 声明尺寸,像素数据缺失):解码前即可读出尺寸。
    header = struct.pack("<2sIHHI", b"BM", 14 + 40, 0, 0, 14 + 40)
    bih = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 32, 0, 0, 0, 0, 0, 0)
    p = tmp_path / name
    p.write_bytes(header + bih)
    return str(p)


def _write_png_header_only(tmp_path, w, h, name="hdr_only.png"):
    # 仅 PNG 签名 + IHDR(无 IDAT):可识别格式,但 size() 读不出有效尺寸。
    import zlib

    sig = b"\x89PNG\r\n\x1a\n"
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    chunk = b"IHDR" + ihdr
    data = sig + struct.pack(">I", 13) + chunk + struct.pack(">I", zlib.crc32(chunk) & 0xFFFFFFFF)
    p = tmp_path / name
    p.write_bytes(data)
    return str(p)


def test_load_png_rgba(tmp_path):
    p = _write_png(tmp_path)
    arr = load_image_array(p)
    assert arr.shape == (4, 4, 4) and arr.dtype == np.uint8
    assert tuple(arr[0, 0]) == (10, 20, 30, 255)


def test_decode_error(tmp_path):
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not an image")
    with pytest.raises(ImageDecodeError):
        load_image_array(str(bad))


def test_81mp_png_decodes_despite_qt_256mib_default(tmp_path):
    # Qt 6.12 QImageReader 默认 256 MiB 分配上限:9001×9001 RGBA ≈ 309 MiB,
    # 旧实现 QImage(path) 直接解码为 null → ImageDecodeError;此测试钉住不再发生。
    p = _write_solid_png(tmp_path, 9001, 9001, name="big81mp.png")
    arr = load_image_array(p)
    assert arr.shape == (9001, 9001, 4) and arr.dtype == np.uint8


def test_header_over_100mp_raises_before_decode(tmp_path):
    # 头部声明 11000×10000(110 MP)且不含像素数据:100 MP 门在解码前生效,
    # 抛 ImageTooLargeError 而非解码错误(文件本身根本不可解码,反证未走解码)。
    p = _write_bmp_header(tmp_path, 11000, 10000)
    with pytest.raises(ImageTooLargeError) as exc:
        load_image_array(p)
    assert exc.value.path == p
    assert exc.value.megapixels == pytest.approx(110.0)


def test_100mp_gate_allows_when_allow_large(tmp_path):
    # 同一头声明 110 MP 的文件:allow_large=True 旁路 100 MP 门(随后因无像素数据解码失败,
    # 证明门确实被旁路而非提前拦截)。
    p = _write_bmp_header(tmp_path, 11000, 10000)
    with pytest.raises(ImageDecodeError):
        load_image_array(p, allow_large=True)


def test_header_only_png_invalid_size_falls_back_to_decode_gate(tmp_path):
    # size() 读不出有效尺寸的罕见文件:回退「先解码再套门」,解码失败仍报 ImageDecodeError。
    p = _write_png_header_only(tmp_path, 11000, 10000)
    with pytest.raises(ImageDecodeError):
        load_image_array(p)


def test_long_side_over_10000_downsamples_via_scaled_size(tmp_path):
    # 长边 > 10000:解码时降采样,长边封顶 10000、等比保持(与旧 QImage.scaled 结果一致)。
    p = _write_solid_png(tmp_path, 10001, 200, name="wide.png")
    arr = load_image_array(p)
    assert arr.shape == (199, 10000, 4)
