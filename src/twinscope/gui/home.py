"""大卡首页:五张卡(文件夹比较/文件比较/文本比较/表格比较/十六进制比较),支持拖放(Task 9 接管 acceptDrops)。

10A:文本/文件比较语义修订——文件比较 = 两侧真实文件;文本比较 = 每侧来源三选一。
phase2 §5:表格比较第四卡;phase3 §5:十六进制比较第五卡(三方/图片比较无卡片,入口在新建会话菜单)。
"""
from __future__ import annotations

import os

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .icons import card_icon

CARDS = (("folder", "文件夹比较", "递归比较两个目录\n双击文件在新标签打开文件比较"),
         ("text", "文件比较", "并排对比两个文件的逐行差异"),
         ("compare", "文本比较", "每侧来源可选:文件 / 粘贴板 / 空白\n非全文件来源实时编辑比较"),
         ("table", "表格比较", "CSV/TSV 双表逐单元格对比"),
         ("hex", "十六进制比较", "字节级网格对比\n支持大文件分块读取"),
         ("triple", "三方文件比较", "三栏同步只读对比\na(左栏)为基准配对差异"),
         ("image", "图片比较", "PNG/JPEG/BMP/GIF/WebP/TIFF\n容差重算与差异统计"))


class HomeWidget(QWidget):
    cardClicked = Signal(str)
    homeDropped = Signal(tuple)  # 拖放决策(classify_drop 的结果),主窗口解释执行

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
        self._title_font_size = 20
        self.refresh_icons()  # 构造期即配图标(主窗按主题再刷新重建)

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
