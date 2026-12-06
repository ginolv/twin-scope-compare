"""图片比较会话视图:并排/差异混合、容差滑杆、信息栏(一期规格 §4.3)。"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QSlider,
    QVBoxLayout,
)

from ..core.image import ImageDiffResult, diff_images
from .session import SessionKind, SessionView
from .theme import ViewColors, view_colors


def array_to_qimage(arr: np.ndarray) -> QImage:
    h, w = arr.shape[0], arr.shape[1]
    contiguous = np.ascontiguousarray(arr)
    img = QImage(contiguous.data, w, h, w * 4, QImage.Format.Format_RGBA8888)
    return img.copy()  # 脱离 numpy 缓冲区生命周期


def diff_box_rgba(colors: ViewColors) -> tuple[int, int, int, int]:
    """image_diff_box 角色 → RGBA 四元组(numpy 布尔掩码叠色用;四期 T4 角色化,
    旧硬编码 (255,0,0,255)=默认值)。"""
    r, g, b, a = QColor(colors.image_diff_box).getRgb()
    return (r, g, b, a)


def render_diff_overlay(base_rgba: np.ndarray, mask: np.ndarray,
                        colors: ViewColors | None = None) -> np.ndarray:
    out = base_rgba.copy()
    out[mask] = diff_box_rgba(colors if colors is not None else view_colors("light"))
    return out


def _place_top_left(img: np.ndarray, h: int, w: int) -> np.ndarray:
    """补齐到 (h, w) 画布,TOP_LEFT 假设:图像对齐画布左上角,不足处补透明黑。

    与 core 的 AlignMode.TOP_LEFT 画布语义一致(居中/缩放对齐为引擎预留扩展);
    前提 h ≥ img.shape[0] 且 w ≥ img.shape[1](画布尺寸来自同一 diff 结果,恒成立),
    使两侧数组与返回掩码可安全同形布尔索引。
    """
    canvas = np.zeros((h, w, 4), dtype=np.uint8)
    canvas[:img.shape[0], :img.shape[1]] = img
    return canvas


class ImageSessionView(SessionView):
    can_reload = True

    def __init__(self, colors: ViewColors) -> None:
        super().__init__(SessionKind.IMAGE, "图片比较")
        self._colors = colors
        self._left: np.ndarray | None = None
        self._right: np.ndarray | None = None
        self._result: ImageDiffResult | None = None
        self.tolerance = 0
        self.mode = "side"
        self.params: tuple | None = None  # (左路径, 右路径);主窗口填充

        self.canvas = QLabel()
        self.canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info_label = QLabel("")
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 255)
        self.slider.setValue(0)
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["并排", "差异混合"])
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        self.slider.valueChanged.connect(self._on_tolerance_changed)

        controls = QHBoxLayout()
        controls.addWidget(QLabel("容差"))
        controls.addWidget(self.slider)
        controls.addWidget(self.mode_combo)
        controls.addStretch()
        lay = QVBoxLayout(self)
        lay.addLayout(controls)
        lay.addWidget(self.canvas, 1)
        lay.addWidget(self.info_label)

    def _on_mode_changed(self, idx: int) -> None:
        self.mode = "side" if idx == 0 else "blend"
        self._render()

    def _on_tolerance_changed(self, value: int) -> None:
        self.tolerance = value
        self.recompute()

    def resizeEvent(self, event) -> None:  # noqa: N802 —— Qt 命名惯例(gutter.py 先例)
        """视口尺寸变化 → 重渲染(积压收尾)。

        延迟一拍(QTimer 0ms):resizeEvent 先于布局落定触发,画布此时仍是旧尺寸;
        定时器在布局 LayoutRequest 处理之后执行,按新画布尺寸重新缩放。
        """
        super().resizeEvent(event)
        QTimer.singleShot(0, self._render)

    def set_pair(self, a: np.ndarray, b: np.ndarray, result) -> None:
        # 掩码按 diff 画布尺寸返回;两侧数组补齐到画布,避免尺寸不一致时布尔索引越界
        self._left = _place_top_left(a, result.height, result.width)
        self._right = _place_top_left(b, result.height, result.width)
        self._result = result
        self._render()

    def set_colors(self, colors: ViewColors) -> None:
        """颜色定制广播(四期 T5):换差异叠色角色并按缓存数组即时重渲染。"""
        self._colors = colors
        self._render()

    def set_error(self, msg: str) -> None:
        self._left = self._right = self._result = None
        self.canvas.setText(msg)
        # 简报实现将 info_label 清空,与其测试断言(错误信息须出现在 info_label)冲突;以测试为准
        self.info_label.setText(msg)

    def recompute(self) -> None:
        """容差变化即时重算(数组已缓存,无需重新解码)。"""
        if self._left is None or self._right is None:
            return
        res = diff_images(self._left, self._right, self.tolerance)
        self._result = res
        self._render()

    def _render(self) -> None:
        if self._left is None or self._right is None or self._result is None:
            return
        r = self._result
        if self.mode == "side":
            canvas = self._left.copy()
            canvas[r.mask] = diff_box_rgba(self._colors)
            img = array_to_qimage(canvas)
        else:
            blended = self._left.copy()
            blended[~r.mask] = (
                (self._left[~r.mask].astype(np.int16) * 3 + self._right[~r.mask].astype(np.int16)) // 4
            ).astype(np.uint8)
            blended[r.mask] = diff_box_rgba(self._colors)
            img = array_to_qimage(blended)
        # PySide6 6.12 的 QLabel.setPixmap 声明接受 QImage,运行时仍拒绝 → 经 QPixmap.fromImage 转换
        self.canvas.setPixmap(QPixmap.fromImage(img.scaled(
            self.canvas.width(), self.canvas.height(),
            aspectMode=Qt.AspectRatioMode.KeepAspectRatio,
            mode=Qt.TransformationMode.SmoothTransformation,
        )))
        bbox = r.bbox
        bbox_s = f"({bbox[0]},{bbox[1]})-({bbox[2]},{bbox[3]})" if bbox else "无"
        self.info_label.setText(
            f"{r.width}×{r.height} | 差异像素 {r.diff_count}({r.diff_ratio * 100:.2f}%) | 包围盒 {bbox_s}"
        )
