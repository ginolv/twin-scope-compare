"""程序化动作/卡片图标:内嵌彩色 SVG 经 QSvgRenderer 渲染(单一定义点)。

零外部资产文件:SVG 字符串内嵌本模块,渐变/圆角/多彩直接可用;矢量渲染任意
尺寸清晰。卡片=鲜艳渐变圆角底+白色简形;动作图标=彩色简形。颜色固定不随
palette——鲜艳色在明暗两主题底色上均可读(PySide6 自带 QtSvg,零新依赖)。
"""
from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# ---- 动作图标(24 viewBox,彩色简形) ----

_ACTION_SVGS = {
    # 新建/首页:双镜品牌(蓝×紫渐变圆)
    "new": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><defs>'
            '<linearGradient id="b" x1="0" y1="0" x2="1" y2="1">'
            '<stop offset="0" stop-color="#5b9cff"/><stop offset="1" stop-color="#2b5fd9"/></linearGradient>'
            '<linearGradient id="p" x1="0" y1="0" x2="1" y2="1">'
            '<stop offset="0" stop-color="#b07cff"/><stop offset="1" stop-color="#7b3fe4"/></linearGradient></defs>'
            '<circle cx="9.2" cy="12" r="6.4" fill="url(#b)"/>'
            '<circle cx="14.8" cy="12" r="6.4" fill="url(#p)" fill-opacity="0.82"/></svg>'),
    # 比较:上橙右向 / 下青左向
    "compare": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
                '<g fill="#ff9f1a"><rect x="3" y="5.4" width="10.5" height="2.5" rx="1.25"/>'
                '<polygon points="12.2,3.2 17.4,6.65 12.2,10.1"/></g>'
                '<g fill="#22b8cf"><rect x="10.5" y="14.6" width="10.5" height="2.5" rx="1.25"/>'
                '<polygon points="11.8,12.4 6.6,15.85 11.8,19.3"/></g></svg>'),
    # 编辑:橙色铅笔(斜置)
    "edit": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
             '<g transform="rotate(45 12 12)">'
             '<rect x="9.8" y="2.6" width="4.4" height="13.2" rx="1.2" fill="#ff9f1a"/>'
             '<rect x="9.8" y="2.6" width="4.4" height="2.6" rx="1.2" fill="#e26d5a"/>'
             '<polygon points="9.8,15.8 14.2,15.8 12,20.6" fill="#ffd8a8"/>'
             '<polygon points="11.2,18.4 12.8,18.4 12,20.6" fill="#4d4d4d"/></g></svg>'),
    # 保存:蓝色渐变软盘
    "save": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><defs>'
             '<linearGradient id="s" x1="0" y1="0" x2="1" y2="1">'
             '<stop offset="0" stop-color="#5b9cff"/><stop offset="1" stop-color="#2b5fd9"/></linearGradient></defs>'
             '<rect x="2.8" y="2.8" width="18.4" height="18.4" rx="3" fill="url(#s)"/>'
             '<rect x="8" y="3.6" width="8" height="5.6" rx="1" fill="#fff" opacity="0.9"/>'
             '<rect x="8" y="13" width="8" height="7.4" rx="1" fill="#fff" opacity="0.75"/>'
             '<rect x="10" y="14.6" width="4" height="4.2" rx="0.8" fill="#2b5fd9"/></svg>'),
    # 复制到右侧:绿;复制到左侧:蓝(方向区分+动作分色)
    "copy_right": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
                   '<g fill="#2fb344"><rect x="2.8" y="10.7" width="12" height="2.6" rx="1.3"/>'
                   '<polygon points="13.4,7.6 19.4,12 13.4,16.4"/></g></svg>'),
    "copy_left": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
                  '<g fill="#4f8cff"><rect x="9.2" y="10.7" width="12" height="2.6" rx="1.3"/>'
                  '<polygon points="10.6,7.6 4.6,12 10.6,16.4"/></g></svg>'),
    # 上/下一个差异:青 ↑ / 紫 ↓
    "prev": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
             '<g fill="#22b8cf"><rect x="10.7" y="8" width="2.6" height="12" rx="1.3"/>'
             '<polygon points="7.6,9.4 12,3.6 16.4,9.4"/></g></svg>'),
    "next": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
             '<g fill="#8b5cf6"><rect x="10.7" y="4" width="2.6" height="12" rx="1.3"/>'
             '<polygon points="7.6,14.6 12,20.4 16.4,14.6"/></g></svg>'),
    # 展开:青双下 chevron;收起:橙双上 chevron
    "expand": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
               '<g fill="none" stroke="#22b8cf" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">'
               '<polyline points="5.5,5.5 12,11.5 18.5,5.5"/>'
               '<polyline points="5.5,12.5 12,18.5 18.5,12.5"/></g></svg>'),
    "collapse": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
                 '<g fill="none" stroke="#ff9f1a" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round">'
                 '<polyline points="5.5,18.5 12,12.5 18.5,18.5"/>'
                 '<polyline points="5.5,11.5 12,5.5 18.5,11.5"/></g></svg>'),
    # 重新加载:绿循环箭头
    "reload": ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
               '<path d="M18.4 7.2 A7.6 7.6 0 1 0 19.6 12" fill="none" stroke="#2fb344" '
               'stroke-width="2.6" stroke-linecap="round"/>'
               '<polygon points="16.2,3.2 21.4,6.4 16.2,9.6" fill="#2fb344"/></svg>'),
}

# ---- 卡片图标(48 viewBox,鲜艳渐变圆角底 + 白色简形) ----


def _card(body: str, c1: str, c2: str) -> str:
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><defs>'
            f'<linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
            f'<stop offset="0" stop-color="{c1}"/><stop offset="1" stop-color="{c2}"/></linearGradient></defs>'
            '<rect x="2" y="2" width="44" height="44" rx="10" fill="url(#g)"/>'
            f'{body}</svg>')


_CARD_SVGS = {
    # 文件夹比较:蓝渐变 + 白双文件夹错位
    "folder": _card('<g stroke="#fff" stroke-width="2.6" stroke-linejoin="round" fill="none">'
                    '<path d="M9 17 h7 l2.5 3 H27 v13 H9 Z" opacity="0.55"/>'
                    '<path d="M19 21 h7 l2.5 3 H37 v13 H19 Z"/></g>', "#5b9cff", "#2b5fd9"),
    # 文件比较:绿渐变 + 白双文件页
    "text": _card('<g stroke="#fff" stroke-width="2.4" stroke-linejoin="round" fill="none">'
                  '<path d="M10 10 h9 l4 4 v24 h-13 Z"/>'
                  '<path d="M25 15 h8 l4 4 v14 h-12 Z" opacity="0.75"/></g>'
                  '<g stroke="#fff" stroke-width="2" stroke-linecap="round">'
                  '<line x1="13.5" y1="21" x2="19.5" y2="21"/>'
                  '<line x1="13.5" y1="26" x2="19.5" y2="26"/></g>', "#2fb344", "#1a7a2e"),
    # 文本比较:橙渐变 + 白双栏编辑器
    "compare": _card('<g stroke="#fff" stroke-width="2.6" fill="none" stroke-linecap="round">'
                     '<rect x="9" y="10" width="12" height="28" rx="2"/>'
                     '<rect x="27" y="10" width="12" height="28" rx="2"/></g>'
                     '<g stroke="#fff" stroke-width="2" stroke-linecap="round">'
                     '<line x1="12" y1="17" x2="18" y2="17"/><line x1="12" y1="22" x2="18" y2="22"/>'
                     '<line x1="30" y1="17" x2="36" y2="17"/><line x1="30" y1="26" x2="36" y2="26"/></g>',
                     "#ff9f1a", "#f0731a"),
    # 表格比较:紫渐变 + 白网格
    "table": _card('<g stroke="#fff" stroke-width="2.4" fill="none">'
                   '<rect x="8" y="10" width="32" height="28" rx="2"/>'
                   '<line x1="8" y1="19.5" x2="40" y2="19.5"/>'
                   '<line x1="8" y1="29" x2="40" y2="29"/>'
                   '<line x1="24" y1="19.5" x2="24" y2="38"/></g>', "#8b5cf6", "#6d3fd4"),
    # 十六进制比较:青渐变 + 白字节网格(一格高亮)
    "hex": _card('<g stroke="#fff" stroke-width="2.2" fill="none">'
                 '<rect x="8" y="8" width="32" height="32" rx="2"/>'
                 '<line x1="8" y1="19" x2="40" y2="19"/><line x1="8" y1="30" x2="40" y2="30"/>'
                 '<line x1="19" y1="8" x2="19" y2="40"/><line x1="29.5" y1="8" x2="29.5" y2="40"/></g>'
                 '<rect x="19.8" y="19.8" width="8.9" height="9.4" rx="1.5" fill="#ffd8a8"/>',
                 "#22b8cf", "#0e7d94"),
    # 三方文件比较:玫红渐变 + 白三栏
    "triple": _card('<g stroke="#fff" stroke-width="2.6" fill="none">'
                    '<rect x="6" y="12" width="10" height="24" rx="2"/>'
                    '<rect x="19" y="12" width="10" height="24" rx="2"/>'
                    '<rect x="32" y="12" width="10" height="24" rx="2"/></g>'
                    '<g stroke="#fff" stroke-width="2" stroke-linecap="round">'
                    '<line x1="8.5" y1="18" x2="13.5" y2="18"/><line x1="21.5" y1="18" x2="26.5" y2="18"/>'
                    '<line x1="34.5" y1="18" x2="39.5" y2="18"/></g>', "#f0439c", "#c2247a"),
    # 图片比较:天蓝渐变 + 白相片双山
    "image": _card('<g stroke="#fff" stroke-width="2.6" fill="none" stroke-linejoin="round">'
                   '<rect x="8" y="10" width="32" height="28" rx="2.5"/></g>'
                   '<circle cx="17" cy="17.5" r="2.6" fill="#fff"/>'
                   '<g fill="#fff">'
                   '<polygon points="12,32 19.5,22 25,29 28.5,25 36,32 36,34 12,34"/>'
                   '<polygon points="25,34 31,28.5 36,33 36,34 25,34" opacity="0.7"/></g>',
                   "#38bdf8", "#0284c7"),
}

ACTION_KEYS = tuple(_ACTION_SVGS)
CARD_KEYS = tuple(_CARD_SVGS)


def _svg_icon(svg: str, size: int) -> QIcon:
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    ic = QIcon()
    # 多尺寸位图:菜单(16/20)与工具栏(24)取小图不糊,卡片取大图
    for s in sorted({16, 24, 32, max(size, 48)}):
        pm = QPixmap(s, s)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(p, QRectF(0, 0, s, s))
        p.end()
        ic.addPixmap(pm)
    return ic


def action_icon(name: str, size: int = 24) -> QIcon:
    svg = _ACTION_SVGS.get(name)
    if svg is None:
        raise KeyError(f"未知动作图标: {name}")
    return _svg_icon(svg, size)


def card_icon(key: str, size: int = 48) -> QIcon:
    svg = _CARD_SVGS.get(key)
    if svg is None:
        raise KeyError(f"未知卡片图标: {key}")
    return _svg_icon(svg, size)
