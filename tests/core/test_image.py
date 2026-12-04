import numpy as np
import pytest

from twinscope.core.image import AlignMode, ImageAlignError, diff_images


def _img(h=4, w=4, rgba=(10, 20, 30, 255)) -> np.ndarray:
    return np.full((h, w, 4), rgba, dtype=np.uint8)


def test_identical_no_diff():
    a = _img()
    r = diff_images(a, a.copy())
    assert r.diff_count == 0 and r.diff_ratio == 0.0
    assert r.bbox is None and r.mask.shape == (4, 4)
    assert not r.mask.any()


def test_single_pixel_diff_and_bbox():
    a = _img()
    b = a.copy()
    b[1, 2, 0] = 200  # R 通道改变
    r = diff_images(a, b)
    assert r.diff_count == 1
    assert r.bbox == (2, 1, 2, 1)  # x0,y0,x1,y1
    assert r.mask[1, 2] and r.mask.sum() == 1


def test_tolerance_boundary():
    a = _img(rgba=(100, 100, 100, 255))
    b = a.copy()
    b[0, 0] = (105, 100, 100, 255)   # 差 5
    r = diff_images(a, b, tolerance=4)
    assert r.diff_count == 1
    r2 = diff_images(a, b, tolerance=5)
    assert r2.diff_count == 0


def test_alpha_counts_as_diff():
    a = _img()
    b = a.copy()
    b[2, 2, 3] = 128
    assert diff_images(a, b).diff_count == 1


def test_top_left_align():
    a = _img(4, 4)
    b = _img(2, 2, rgba=(250, 0, 0, 255))
    r = diff_images(a, b, align=AlignMode.TOP_LEFT)
    assert r.same_size is False and (r.height, r.width) == (4, 4)
    assert r.diff_count == 16  # 2×2 区域与 a 全异 + 超出画布视为差异


def test_center_align():
    a = _img(6, 6)
    b = _img(2, 2, rgba=(250, 0, 0, 255))
    r = diff_images(a, b, align=AlignMode.CENTER)
    assert r.diff_count == 36  # 全图均异(中心 2×2 红块 + 周围透明填充区)


def test_scale_align():
    a = _img(4, 4)
    b = _img(2, 2, rgba=(250, 0, 0, 255))
    r = diff_images(a, b, align=AlignMode.SCALE)
    assert (r.height, r.width) == (4, 4)
    assert r.diff_count == 16  # 红块放大至全图


def test_scale_empty_raises():
    with pytest.raises(ImageAlignError):
        diff_images(_img(0, 0), _img(2, 2), align=AlignMode.SCALE)


def test_ratio():
    a = _img()
    b = a.copy()
    b[0, 0, 1] = 255
    r = diff_images(a, b)
    assert r.diff_ratio == pytest.approx(1 / 16)
