"""大卡首页:五张卡(文件夹比较/文件比较/文本比较/表格比较/十六进制比较),支持拖放(Task 9 接管 acceptDrops)。

10A:文本/文件比较语义修订——文件比较 = 两侧真实文件;文本比较 = 每侧来源三选一。
phase2 §5:表格比较第四卡;phase3 §5:十六进制比较第五卡(三方/图片比较无卡片,入口在新建会话菜单)。
"""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .icons import card_icon

CARDS = (("folder", "文件夹比较", "递归比较两个目录\n双击文件在新标签打开文件比较"),
         ("text", "文件比较", "并排对比两个文件的逐行差异"),
         ("compare", "文本比较", "每侧来源可选:文件 / 粘贴板 / 空白\n非全文件来源实时编辑比较"),
         ("table", "表格比较", "CSV/TSV 双表逐单元格对比"),
         ("hex", "十六进制比较", "字节级网格对比\n支持大文件分块读取"),
         ("triple", "三方文件比较", "三栏同步只读对比\na(左栏)为基准配对差异"),
         ("image", "图片比较", "PNG/JPEG/BMP/GIF/WebP/TIFF\n容差重算与差异统计"))

# 最近会话 kind → 卡片图标 key(text_compare 建卡名 compare)
_KIND_ICON = {"folder": "folder", "text": "text", "text_compare": "compare",
              "image": "image", "hex": "hex", "table": "table", "triple": "triple"}


class HomeWidget(QWidget):
    cardClicked = Signal(str)
    homeDropped = Signal(tuple)  # 拖放决策(classify_drop 的结果),主窗口解释执行
    recentClicked = Signal(dict)  # 五期:重开最近对比会话(整条记录交主窗分派)

    def __init__(self) -> None:
        super().__init__()
        self.setAcceptDrops(True)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel("TwinScope 双镜比对")
        f = title.font()
        f.setPointSize(20)
        f.setBold(True)
        title.setFont(f)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub = QLabel("选择一种比较方式开始,或直接拖入文件 / 文件夹")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        lay.addWidget(sub)
        lay.addSpacing(24)
        # 7 张卡两行网格(4+3):单行 7 张过宽;行列间距与卡片尺寸沿用一期观感
        grid = QGridLayout()
        grid.setAlignment(Qt.AlignmentFlag.AlignCenter)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(16)
        self._cards: dict[str, QPushButton] = {}
        for i, (key, name, desc) in enumerate(CARDS):
            b = QPushButton(name)
            b.setToolTip(desc)
            b.setMinimumSize(240, 140)
            # 仅布局性样式,不写 font-size:字号由 set_font 广播(QFont)统一控制(选项对话框)
            b.setStyleSheet("text-align:center;")
            b.clicked.connect(lambda _=False, k=key: self.cardClicked.emit(k))
            self._cards[key] = b
            setattr(self, f"btn_{key}_card", b)
            grid.addWidget(b, i // 4, i % 4)
        lay.addLayout(grid)
        # 五期:最近对比会话面板(空历史整块隐藏;按钮由 set_recent_sessions 重建)
        self.recent_header = QLabel("最近对比")
        self.recent_header.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.recent_list = QVBoxLayout()
        self.recent_list.setAlignment(Qt.AlignmentFlag.AlignTop)
        lay.addSpacing(12)
        lay.addWidget(self.recent_header)
        lay.addLayout(self.recent_list)
        self._recent_btns: list[QPushButton] = []
        self.recent_header.hide()  # 构造期无数据 → 隐藏
        self._title_font_size = 20
        self._card_opacity = 100  # 卡片背景不透明度(%);启动 _apply_options 广播真值
        self.refresh_icons()  # 构造期即配图标(主窗按主题再刷新重建)
        self.refresh_card_style()

    def set_card_opacity(self, pct: int) -> None:
        """卡片背景不透明度(百分比:100 = 完全不透,默认 75)。存值并重建 QSS。"""
        self._card_opacity = max(0, min(100, int(pct)))
        self.refresh_card_style()

    def refresh_card_style(self) -> None:
        """按当前 palette Button 色 + _card_opacity 重建卡片 QSS(主题切换后重算)。

        走 QSS rgba 而非 palette 带透明色:样式引擎绘制按钮面板时对带 alpha 的
        Button 角色叠加渐变/高光,透明度不可控(实测杂色);QSS 三态显式定义。
        仅作用于 7 张主卡,不碰最近会话扁平按钮。
        """
        qss = self._card_qss()
        for b in self._cards.values():
            b.setStyleSheet(qss)
        self.refresh_recent_style()

    def refresh_recent_style(self) -> None:
        """最近会话列表与主卡同款半透明面板(左对齐小圆角;用户报告颜色未适配)。"""
        qss = self._panel_qss("left", 6)
        for b in self._recent_btns:
            b.setStyleSheet(qss)

    def _card_qss(self) -> str:
        return self._panel_qss("center", 8)

    def _panel_qss(self, align: str, radius: int) -> str:
        from PySide6.QtWidgets import QApplication

        # 取 app 级 palette:widget 级 palette 经队列事件传播,apply_theme 后
        # 本方法同步执行时 widget 值尚未刷新(QApplication.setPalette 本身即时)
        app = QApplication.instance()
        pal = app.palette() if app is not None else self.palette()
        win = pal.color(QPalette.ColorRole.Window)
        # 卡片基色不能直接用 Button:各主题 palette 中 Button == Window,与空白
        # 背景同色,叠透明度后卡片消失(用户报告)。按窗口亮度自适应派生对比色:
        # 浅背景压暗 / 深背景提亮,75% 透明混合后仍保有可见亮度差。
        if win.lightness() < 128:
            c = win.lighter(145)
            border = win.lighter(160)
        else:
            c = win.darker(108)
            border = win.darker(118)
        hl = pal.color(QPalette.ColorRole.Highlight)

        def rgba(col: QColor, a: float) -> str:
            return f"rgba({col.red()},{col.green()},{col.blue()},{a:.2f})"

        a = self._card_opacity / 100
        return (
            f"QPushButton {{ text-align:{align}; padding:6px 12px;"
            f" background-color:{rgba(c, a)};"
            f" border:1px solid {border.name()}; border-radius:{radius}px; }}"
            f"QPushButton:hover {{ background-color:{rgba(c.lighter(112), a)};"
            f" border-color:{hl.name()}; }}"
            f"QPushButton:pressed {{ background-color:{rgba(c.darker(112), a)}; }}"
        )

    def set_recent_sessions(self, recs: list[dict]) -> None:
        """重建最近会话按钮(最新在前;空列表隐藏整块)。"""
        from .main_window import session_label  # 延迟导入防环(home←main_window)

        for b in self._recent_btns:
            b.deleteLater()
        self._recent_btns = []
        self.recent_header.setVisible(bool(recs))
        for rec in recs:
            b = QPushButton(session_label(rec))
            b.setFlat(True)
            b.setIcon(card_icon(_KIND_ICON.get(str(rec.get("kind", "")), "text")))
            paths = [str(rec.get(k, "")) for k in ("l", "r", "a", "b", "c") if rec.get(k)]
            b.setToolTip("\n".join(paths))
            b.clicked.connect(lambda _=False, r=rec: self.recentClicked.emit(r))
            self._recent_btns.append(b)
            self.recent_list.addWidget(b)
        self.refresh_recent_style()  # 建完统一套半透明面板样式(随主题/透明度)

    def refresh_icons(self) -> None:
        """卡片程序化图标(用户报告:卡片未添加图标支持);随主题由主窗刷新重建。"""
        for key, b in self._cards.items():
            b.setIcon(card_icon(key))
            b.setIconSize(QSize(48, 48))

    def set_font(self, family: str, size: int) -> None:
        for b in self._cards.values():
            f = b.font()
            f.setFamily(family)
            f.setPointSize(max(9, size))
            b.setFont(f)
        for b in self._recent_btns:  # 五期:最近会话按钮随字体广播
            f = b.font()
            f.setFamily(family)
            f.setPointSize(max(9, size))
            b.setFont(f)
        t = self.findChild(QLabel)
        if t is not None:
            f = t.font()
            f.setFamily(family)
            f.setPointSize(self._title_font_size)
            t.setFont(f)

    # ---- 拖放(Task 9):只做 URL→路径转换与决策,建会话由主窗口回调执行 ----
    def dragEnterEvent(self, ev) -> None:
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev) -> None:
        from .drops import classify_drop

        # 规格要求按前 2 个 URL 判定(多拖只取前两个);
        # toLocalFile 返回 URL 风格分隔符,normpath 归一为平台原生路径;
        # 非本地 URL(如 http)无本地路径 → 忽略
        paths = [
            os.path.normpath(lf)
            for lf in (u.toLocalFile() for u in ev.mimeData().urls()[:2])
            if lf
        ]
        decision = classify_drop(paths)
        self.homeDropped.emit(decision)
        ev.acceptProposedAction()
