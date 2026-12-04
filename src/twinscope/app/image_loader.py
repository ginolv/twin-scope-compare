"""图片解码:QImageReader(RGBA8888)→ numpy (H,W,4);大图降采样(一期规格 §4.3)。"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QImageReader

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


def _decode(reader: QImageReader, path: str) -> QImage:
    """read() 并解除 Qt 6.8+ 的分配上限再解码。

    上限是 QImageReader 的进程级静态设置,默认 256 MiB:约 >67 MP 的图
    RGBA 便超过它,read() 直接返回 null,100 MP 门根本来不及生效。
    """
    reader.setAllocationLimit(0)
    img = reader.read()
    if img.isNull():
        raise ImageDecodeError(f"无法解码图片:{path}({reader.errorString()})")
    return img


def load_image_array(
    path: str,
    token: CancellationToken | None = None,
    allow_large: bool = False,
) -> np.ndarray:
    reader = QImageReader(path)
    if not reader.canRead():
        raise ImageDecodeError(f"无法解码图片:{path}({reader.errorString()})")
    size = reader.size()
    if size.isValid():
        # 头部尺寸解码前可读:先套 100 MP 门,超限图不产生任何解码分配。
        mp = (size.width() * size.height()) / 1_000_000
        if mp > _MAX_MEGAPIXELS and not allow_large:
            raise ImageTooLargeError(path, mp)
        if max(size.width(), size.height()) > _MAX_LONG_SIDE:
            # 长边封顶 10000、等比保持(QSize.scaled 与 QImage.scaled 同一规则),
            # 交 setScaledSize 解码时降采样,不分配超限中间缓冲。
            reader.setScaledSize(size.scaled(
                min(size.width(), _MAX_LONG_SIDE),
                min(size.height(), _MAX_LONG_SIDE),
                Qt.AspectRatioMode.KeepAspectRatio,
            ))
        img = _decode(reader, path)
    else:
        # 罕见格式读不出头部尺寸:回退「先解码再套门」,
        # 代价是超限图会先完整分配一次内存。
        img = _decode(reader, path)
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
