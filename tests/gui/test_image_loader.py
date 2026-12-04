import numpy as np
import pytest

from twinscope.app.image_loader import ImageDecodeError, load_image_array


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
