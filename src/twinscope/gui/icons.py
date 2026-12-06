"""程序化动作/卡片图标:QPainter 简笔矢量,颜色随主题 palette(单一定义点)。

tools/gen_icon.py(exe 应用图标)的风格化延续——运行时绘制,取当前 palette
WindowText 色,明暗主题自动适配;主题切换由主窗 _refresh_icons 重建实例。
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap

# 几何约定:painter_fn(painter, r) 在 r(正方形内缩区)内以当前 pen 画简笔;
# 线宽由 _icon 按尺寸缩放,Cap/Join 圆角。


def _new(p, r: QRectF) -> None:  # 双镜(品牌):两圆重叠
    d = r.width() * 0.52
    p.drawEllipse(r.left() + r.width() * 0.04, r.top() + r.height() * 0.12, d, d)
    p.drawEllipse(r.left() + r.width() * 0.44, r.top() + r.height() * 0.12, d, d)


def _compare(p, r: QRectF) -> None:  # ⇄:上下对向箭头
    y1, y2 = r.top() + r.height() * 0.32, r.top() + r.height() * 0.68
    w = r.width()
    p.drawLine(r.left(), y1, r.right() - w * 0.28, y1)
    p.drawLine(r.right() - w * 0.28, y1, r.right() - w * 0.14, y1 - r.height() * 0.14)
    p.drawLine(r.right() - w * 0.28, y1, r.right() - w * 0.14, y1 + r.height() * 0.14)
    p.drawLine(r.right(), y2, r.left() + w * 0.28, y2)
    p.drawLine(r.left() + w * 0.28, y2, r.left() + w * 0.14, y2 - r.height() * 0.14)
    p.drawLine(r.left() + w * 0.28, y2, r.left() + w * 0.14, y2 + r.height() * 0.14)


def _edit(p, r: QRectF) -> None:  # 铅笔:斜杆+笔尖
    x1, y1, x2, y2 = r.left() + 2, r.bottom() - 2, r.right() - 2, r.top() + 2
    p.drawLine(x1, y1, x2, y2)
    tip = r.width() * 0.16
    p.drawLine(x1, y1, x1 + tip, y1)
    p.drawLine(x1, y1, x1, y1 - tip)


def _save(p, r: QRectF) -> None:  # 软盘:外框+上标签+下内框
    p.drawRect(r)
    t = r.height() * 0.34
    p.drawRect(r.left() + r.width() * 0.28, r.top(), r.width() * 0.34, t)
    b = r.height() * 0.34
    p.drawRect(r.left() + r.width() * 0.22, r.bottom() - b, r.width() * 0.56, b)


def _arrow_right(p, r: QRectF) -> None:
    y = (r.top() + r.bottom()) / 2
    w = r.width()
    p.drawLine(r.left(), y, r.right() - w * 0.30, y)
    p.drawLine(r.right() - w * 0.30, y, r.right() - w * 0.12, y - r.height() * 0.22)
    p.drawLine(r.right() - w * 0.30, y, r.right() - w * 0.12, y + r.height() * 0.22)


def _arrow_left(p, r: QRectF) -> None:
    p.save()
    p.translate((r.left() + r.right()) / 2, (r.top() + r.bottom()) / 2)
    p.scale(-1.0, 1.0)
    p.translate(-((r.left() + r.right()) / 2), -((r.top() + r.bottom()) / 2))
    _arrow_right(p, r)
    p.restore()


def _arrow_up(p, r: QRectF) -> None:
    x = (r.left() + r.right()) / 2
    h = r.height()
    p.drawLine(x, r.bottom(), x, r.top() + h * 0.30)
    p.drawLine(x, r.top() + h * 0.30, x - r.width() * 0.22, r.top() + h * 0.30 + h * 0.18)
    p.drawLine(x, r.top() + h * 0.30, x + r.width() * 0.22, r.top() + h * 0.30 + h * 0.18)


def _arrow_down(p, r: QRectF) -> None:
    p.save()
    p.translate((r.left() + r.right()) / 2, (r.top() + r.bottom()) / 2)
    p.scale(1.0, -1.0)
    p.translate(-((r.left() + r.right()) / 2), -((r.top() + r.bottom()) / 2))
    _arrow_up(p, r)
    p.restore()


def _expand(p, r: QRectF) -> None:  # 双 chevron 向下
    w, h = r.width(), r.height()
    for k in (0.0, 0.42):
        y = r.top() + h * (0.16 + k)
        p.drawLine(r.left() + w * 0.10, y, r.left() + w * 0.50, y + h * 0.26)
        p.drawLine(r.left() + w * 0.50, y + h * 0.26, r.right() - w * 0.10, y)


def _collapse(p, r: QRectF) -> None:  # 双 chevron 向上
    p.save()
    p.translate((r.left() + r.right()) / 2, (r.top() + r.bottom()) / 2)
    p.scale(1.0, -1.0)
    p.translate(-((r.left() + r.right()) / 2), -((r.top() + r.bottom()) / 2))
    _expand(p, r)
    p.restore()


def _reload(p, r: QRectF) -> None:  # ↻ 圆弧+箭头
    p.drawArc(r.adjusted(2, 2, -2, -2), 45 * 16, 270 * 16)
    x, y = r.right() - r.width() * 0.16, (r.top() + r.bottom()) / 2 - r.height() * 0.34
    s = r.width() * 0.22
    p.drawLine(x, y - s, x + s, y)
    p.drawLine(x, y + s, x + s, y)


def _card_folder(p, r: QRectF) -> None:  # 两文件夹并排错位
    for k, dx in ((0.0, 0.0), (0.12, 0.46)):
        x = r.left() + r.width() * dx
        y = r.top() + r.height() * (0.22 + k)
        w, h = r.width() * 0.46, r.height() * 0.42
        p.drawLine(x, y + r.height() * 0.06, x + w * 0.30, y + r.height() * 0.06)
        p.drawRect(QRectF(x, y, w, h).adjusted(0, r.height() * 0.06, 0, 0))


def _card_text(p, r: QRectF) -> None:  # 两文件页并排
    for dx in (0.10, 0.54):
        x = r.left() + r.width() * dx
        y = r.top() + r.height() * 0.18
        w, h = r.width() * 0.36, r.height() * 0.62
        p.drawRect(QRectF(x, y, w, h))
        p.drawLine(x + w * 0.2, y + h * 0.25, x + w * 0.8, y + h * 0.25)
        p.drawLine(x + w * 0.2, y + h * 0.5, x + w * 0.8, y + h * 0.5)
        p.drawLine(x + w * 0.2, y + h * 0.75, x + w * 0.65, y + h * 0.75)


def _card_compare(p, r: QRectF) -> None:  # 双栏面板
    w, h = r.width(), r.height()
    p.drawRect(QRectF(r.left(), r.top(), w * 0.42, h))
    p.drawRect(QRectF(r.right() - w * 0.42, r.top(), w * 0.42, h))
    y = r.top() + h * 0.5
    p.drawLine(r.left() + w * 0.06, y, r.left() + w * 0.36, y)
    p.drawLine(r.right() - w * 0.36, y, r.right() - w * 0.06, y)


def _card_table(p, r: QRectF) -> None:  # 表格网格
    p.drawRect(r)
    p.drawLine(r.left(), r.top() + r.height() / 3, r.right(), r.top() + r.height() / 3)
    p.drawLine(r.left(), r.top() + r.height() * 2 / 3, r.right(), r.top() + r.height() * 2 / 3)
    p.drawLine(r.left() + r.width() / 2, r.top() + r.height() / 3,
               r.left() + r.width() / 2, r.bottom())


def _card_hex(p, r: QRectF) -> None:  # 字节网格:外框+高亮格
    p.drawRect(r)
    c = r.width() / 4
    for k in (1, 2, 3):
        p.drawLine(r.left() + c * k, r.top(), r.left() + c * k, r.bottom())
        p.drawLine(r.left(), r.top() + c * k, r.right(), r.top() + c * k)
    p.drawRect(QRectF(r.left() + c * 2, r.top() + c, c, c).adjusted(-1, -1, 1, 1))


ACTION_KEYS = ("new", "compare", "edit", "save", "copy_right", "copy_left",
               "prev", "next", "expand", "collapse", "reload")
CARD_KEYS = ("folder", "text", "compare", "table", "hex")

_ACTION_PAINTERS = {
    "new": _new, "compare": _compare, "edit": _edit, "save": _save,
    "copy_right": _arrow_right, "copy_left": _arrow_left,
    "prev": _arrow_up, "next": _arrow_down,
    "expand": _expand, "collapse": _collapse, "reload": _reload,
}
_CARD_PAINTERS = {
    "folder": _card_folder, "text": _card_text, "compare": _card_compare,
    "table": _card_table, "hex": _card_hex,
}


def current_color() -> QColor:
    """图标线条色 = 当前 palette 文字色(明暗主题自动适配)。"""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return QColor("#1e1e1e")
    return app.palette().color(app.palette().ColorRole.WindowText)


def _icon(painter_fn, size: int) -> QIcon:
    color = current_color()
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(color, max(1.6, size / 14.0))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    inset = size * 0.14
    painter_fn(p, QRectF(inset, inset, size - 2 * inset, size - 2 * inset))
    p.end()
    ic = QIcon()
    ic.addPixmap(pm)
    return ic


def action_icon(name: str, size: int = 24) -> QIcon:
    fn = _ACTION_PAINTERS.get(name)
    if fn is None:
        raise KeyError(f"未知动作图标: {name}")
    return _icon(fn, size)


def card_icon(key: str, size: int = 48) -> QIcon:
    fn = _CARD_PAINTERS.get(key)
    if fn is None:
        raise KeyError(f"未知卡片图标: {key}")
    return _icon(fn, size)
