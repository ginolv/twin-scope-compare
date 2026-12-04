"""图片解码:QImage(RGBA8888)→ numpy (H,W,4);大图降采样(一期规格 §4.3)。"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from ..core.types import CancellationToken

_MAX_LONG_SIDE = 10000
_MAX_MEGAPIXELS = 100


class ImageDecodeError(Exception):
    """无法解码或不是图片。"""


class ImageTooLargeError(Exception):
    def __init__(self, path: str, megapixels: float) -> None:
        super().__init__(f"图片 {megapixels:.0f} MP 超过 100 MP 上限:{path}")
        self.path = path
        self.megapixels = megapixels


def load_image_array(
    path: str,
    token: CancellationToken | None = None,
    allow_large: bool = False,
) -> np.ndarray:
    img = QImage(path)
    if img.isNull():
        raise ImageDecodeError(f"无法解码图片:{path}")
    mp = (img.width() * img.height()) / 1_000_000
    if mp > _MAX_MEGAPIXELS and not allow_large:
        raise ImageTooLargeError(path, mp)
    if max(img.width(), img.height()) > _MAX_LONG_SIDE:
        img = img.scaled(
            min(img.width(), _MAX_LONG_SIDE), min(img.height(), _MAX_LONG_SIDE),
            aspectMode=Qt.AspectRatioMode.KeepAspectRatio,
            mode=Qt.TransformationMode.SmoothTransformation,
        )
    if token is not None:
        token.check()
    rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = rgba.width(), rgba.height()
    arr = np.frombuffer(rgba.constBits(), dtype=np.uint8, count=w * h * 4)
    return arr.reshape(h, w, 4).copy()
