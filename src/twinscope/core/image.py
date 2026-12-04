"""图片像素差异:纯 numpy,零 Qt(一期规格 §4.3;QImage 解码在 app 层)。"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import numpy as np


class AlignMode(Enum):
    TOP_LEFT = "top_left"
    CENTER = "center"
    SCALE = "scale"


class ImageAlignError(Exception):
    """缩放对齐时出现空图像。"""


@dataclass
class ImageDiffResult:
    same_size: bool
    width: int
    height: int
    diff_count: int
    diff_ratio: float
    bbox: tuple[int, int, int, int] | None
    mask: np.ndarray


def _place_on_canvas(img: np.ndarray, h: int, w: int, align: AlignMode) -> np.ndarray:
    canvas = np.zeros((h, w, 4), dtype=np.uint8)
    ih, iw = img.shape[0], img.shape[1]
    y0 = x0 = 0
    if align is AlignMode.CENTER:
        y0 = max(0, (h - ih) // 2)
        x0 = max(0, (w - iw) // 2)
    canvas[y0:y0 + ih, x0:x0 + iw] = img
    return canvas


def _nearest_resize(img: np.ndarray, h: int, w: int) -> np.ndarray:
    ih, iw = img.shape[0], img.shape[1]
    if ih == 0 or iw == 0:
        raise ImageAlignError("缩放对齐不接受空图像")
    ys = (np.arange(h) * ih // h).clip(0, ih - 1)
    xs = (np.arange(w) * iw // w).clip(0, iw - 1)
    return img[ys[:, None], xs[None, :]]


def diff_images(
    a: np.ndarray,
    b: np.ndarray,
    tolerance: int = 0,
    align: AlignMode = AlignMode.TOP_LEFT,
) -> ImageDiffResult:
    if a.shape[:2] == b.shape[:2]:
        aa, bb = a, b
        same_size = True
    elif align is AlignMode.SCALE:
        h = max(a.shape[0], b.shape[0])
        w = max(a.shape[1], b.shape[1])
        aa = _nearest_resize(a, h, w)
        bb = _nearest_resize(b, h, w)
        same_size = False
    else:
        h = max(a.shape[0], b.shape[0])
        w = max(a.shape[1], b.shape[1])
        aa = _place_on_canvas(a, h, w, align)
        bb = _place_on_canvas(b, h, w, align)
        same_size = False

    diff = np.abs(aa.astype(np.int16) - bb.astype(np.int16))
    mask = (diff > tolerance).any(axis=2)
    count = int(mask.sum())
    if count:
        ys, xs = np.nonzero(mask)
        bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
    else:
        bbox = None
    total = mask.size
    return ImageDiffResult(
        same_size=same_size, width=int(mask.shape[1]), height=int(mask.shape[0]),
        diff_count=count, diff_ratio=count / total if total else 0.0,
        bbox=bbox, mask=mask,
    )
