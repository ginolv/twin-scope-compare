import numpy as np

from twinscope.core.image import diff_images
from twinscope.gui.image_view import ImageSessionView, array_to_qimage, render_diff_overlay
from twinscope.gui.theme import view_colors


def _pair():
    a = np.full((4, 4, 4), (10, 20, 30, 255), dtype=np.uint8)
    b = a.copy()
    b[0, 0] = (250, 0, 0, 255)
    return a, b, diff_images(a, b)


def test_array_to_qimage(qapp):
    arr = np.zeros((2, 3, 4), dtype=np.uint8)
    img = array_to_qimage(arr)
    assert img.width() == 3 and img.height() == 2


def test_render_overlay_marks_masked(qapp):
    a, b, res = _pair()
    out = render_diff_overlay(a, res.mask)
    # 差异像素被叠红:R 通道显著高于原图
    assert out[0, 0, 0] > a[0, 0, 0]


def test_image_session_view(qapp):
    v = ImageSessionView(view_colors("light"))
    v.show()
    a, b, res = _pair()
    v.set_pair(a, b, res)
    assert v.info_label.text() != ""
    v.set_error("无法解码")
    assert "无法解码" in v.info_label.text()
    assert v.can_reload


def test_size_mismatch_pair_renders(qapp):
    """尺寸不一致(TOP_LEFT 补画布)时并排/混合两种模式均不得崩溃。"""
    v = ImageSessionView(view_colors("light"))
    v.show()
    small = np.full((4, 4, 4), (10, 20, 30, 255), dtype=np.uint8)
    big = np.full((6, 8, 4), (10, 20, 30, 255), dtype=np.uint8)
    big[0, 0] = (250, 0, 0, 255)
    # 左小右大:并排模式按画布尺寸掩码叠红
    v.set_pair(small, big, diff_images(small, big))
    assert v.canvas.pixmap() is not None
    # 差异混合模式同样以画布尺寸索引两侧数组
    v.mode_combo.setCurrentIndex(1)
    assert v.canvas.pixmap() is not None


def test_resize_event_re_renders_scaled_pixmap(qapp):
    """积压收尾:尺寸变化 → 重渲染(缓存对保留,pixmap 按新视口重新缩放)。"""
    v = ImageSessionView(view_colors("light"))
    v.resize(400, 300)
    v.show()
    qapp.processEvents()
    a, b, res = _pair()
    v.set_pair(a, b, res)
    before = v.canvas.pixmap().width()
    assert before > 0
    v.resize(800, 600)
    qapp.processEvents()  # 布局落定 + singleShot 重渲染
    after = v.canvas.pixmap().width()
    assert after > before, "resize 后须按新视口重新缩放(KeepAspectRatio)"


def test_parametersChanged_dead_signal_removed():
    """积压收尾:死信号 parametersChanged 已删(容差滑杆走 valueChanged → recompute)。"""
    assert not hasattr(ImageSessionView, "parametersChanged")
