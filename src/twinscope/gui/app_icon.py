"""程序化双镜应用图标:深蓝圆角底 + 左右镜片 + 差异行意象(一期规格 §4.6)。

任意尺寸按 size/256 参数化独立重绘(非位图缩放),运行时供
QApplication/MainWindow 使用,离线由 tools/gen_icon.py 产出打包资产。
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
)

# 设计常量(§4.6):深蓝渐变底、青蓝/琥珀双镜、中位红绿异色行
_BG_TOP = QColor("#1E2A44")
_BG_BOTTOM = QColor("#2C3E5C")
_LENS_LEFT = QColor("#4FC3F7")
_LENS_RIGHT = QColor("#FFB74D")
_BAR = QColor(255, 255, 255, 200)
_BAR_DIFF_LEFT = QColor("#EF5350")
_BAR_DIFF_RIGHT = QColor("#66BB6A")

ICON_SIZES: tuple[int, ...] = (16, 24, 32, 48, 64, 128, 256)

# 256 基准几何(绘制时按 size/256 缩放);镜外缘 66+56+3(描边半宽)=125 < 128,不出画布
_BASE = 256.0
_CORNER_RADIUS = 48.0
_LENS_RADIUS = 56.0
_LENS_OFFSET = 66.0  # 镜心距画布中线
_RING_PEN = 6.0
_BAR_WIDTH = 76.0
_BAR_HEIGHT = 12.0
_BAR_OFFSETS = (-26.0, 0.0, 26.0)  # 三条横行,中位为差异行


def render_icon_pixmap(size: int) -> QPixmap:
    """在 size×size 透明画布上独立重绘双镜图标(逐尺寸原生清晰度)。"""
    if size <= 0:
        raise ValueError(f"icon size must be positive, got {size}")
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = size / _BASE

    # 圆角方形深蓝渐变底
    grad = QLinearGradient(QPointF(0, 0), QPointF(0, size))
    grad.setColorAt(0.0, _BG_TOP)
    grad.setColorAt(1.0, _BG_BOTTOM)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(0, 0, size, size), _CORNER_RADIUS * s, _CORNER_RADIUS * s)

    # 左右双圆镜片(白色半透明描边勾出镜框;缝隙即中线两侧镜缘之间)
    cy = size / 2
    half = _LENS_OFFSET * s
    lens_r = _LENS_RADIUS * s
    ring = QPen(QColor(255, 255, 255, 180), max(1.0, _RING_PEN * s))
    for cx, color in ((cy - half, _LENS_LEFT), (cy + half, _LENS_RIGHT)):
        p.setBrush(color)
        p.setPen(ring)
        p.drawEllipse(QPointF(cx, cy), lens_r, lens_r)

    # 镜内三条横向文本行;中位行左右异色(差异意象)
    bar_w, bar_h = _BAR_WIDTH * s, _BAR_HEIGHT * s
    p.setPen(Qt.PenStyle.NoPen)
    for i, dy in enumerate(_BAR_OFFSETS):
        y = cy + dy * s - bar_h / 2
        if i == 1:
            colors = (_BAR_DIFF_LEFT, _BAR_DIFF_RIGHT)
        else:
            colors = (_BAR, _BAR)
        for cx, color in ((cy - half, colors[0]), (cy + half, colors[1])):
            p.setBrush(color)
            p.drawRoundedRect(
                QRectF(cx - bar_w / 2, y, bar_w, bar_h), bar_h / 2, bar_h / 2
            )
    p.end()
    return pm


def build_icon() -> QIcon:
    """多尺寸 QIcon:每个规格独立绘制,窗口/任务栏按需取用最近尺寸。"""
    icon = QIcon()
    for size in ICON_SIZES:
        icon.addPixmap(render_icon_pixmap(size))
    return icon


# 任务接口别名(Phase-1 Task 11 要求的 build_app_icon 命名)
build_app_icon = build_icon
