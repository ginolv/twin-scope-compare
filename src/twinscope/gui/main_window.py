"""主窗口:大卡首页 + 路径页 + 视图区 + 菜单/工具栏 + QSettings(spec §5.1)。"""
from __future__ import annotations

import sys

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .theme import THEMES, apply_theme

ORG = "TwinScope"
APP = "TwinScopePy"


def _settings() -> QSettings:
    return QSettings(ORG, APP)


def load_recents(kind: str) -> list[str]:
    v = _settings().value(f"recents/{kind}", [])
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v else []
    return [str(x) for x in v]


def push_recent(kind: str, path: str) -> None:
    if not path:
        return
    items = [p for p in load_recents(kind) if p != path]
    items.insert(0, path)
    _settings().setValue(f"recents/{kind}", items[:10])


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("TwinScope 双镜比对(Python 版)")
        self.resize(1100, 720)
        self._theme = str(_settings().value("theme", "system") or "system")
        geo = _settings().value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self._pages: dict[str, QWidget] = {}

        self._build_home()
        self._build_folder_setup()
        self._build_text_setup()
        self._build_menus()
        self._build_toolbar()
        self.statusBar().showMessage("就绪")
        self._set_theme(self._theme, save=False)

    # ---- 页面构建 ----
    def _add_page(self, name: str, page: QWidget) -> None:
        self._pages[name] = page
        self.stack.addWidget(page)

    def goto(self, name: str) -> None:
        self.stack.setCurrentWidget(self._pages[name])

    def _card(self, title: str, desc: str) -> QPushButton:
        b = QPushButton(f"{title}\n\n{desc}")
        b.setMinimumSize(280, 140)
        b.setStyleSheet("text-align:center; font-size:12pt;")
        return b

    def _build_home(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel("TwinScope 双镜比对")
        f = title.font()
        f.setPointSize(20)
        f.setBold(True)
        title.setFont(f)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub = QLabel("选择一种比较方式开始")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        lay.addWidget(sub)
        lay.addSpacing(24)
        row = QHBoxLayout()
        row.addStretch()
        self.btn_folder_card = self._card("文件夹比较", "递归比较两个目录\n双击文件下钻文本比较")
        self.btn_text_card = self._card("文本比较", "并排对比两个文件的逐行差异")
        row.addWidget(self.btn_folder_card)
        row.addSpacing(16)
        row.addWidget(self.btn_text_card)
        row.addStretch()
        lay.addLayout(row)
        self.btn_folder_card.clicked.connect(lambda: self.goto("folder_setup"))
        self.btn_text_card.clicked.connect(lambda: self.goto("text_setup"))
        self._add_page("home", page)

    def _path_row(self, label: str, kind: str, is_dir: bool) -> tuple[QWidget, QComboBox]:
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QLabel(label))
        combo = QComboBox()
        combo.setEditable(True)
        for p in load_recents(kind):
            combo.addItem(p)
        browse = QPushButton("浏览…")

        def on_browse() -> None:
            if is_dir:
                path = QFileDialog.getExistingDirectory(box, "选择目录", combo.currentText())
            else:
                path, _ = QFileDialog.getOpenFileName(box, "选择文件", combo.currentText())
            if path:
                combo.setEditText(path)

        browse.clicked.connect(on_browse)
        h.addWidget(combo, 1)
        h.addWidget(browse)
        return box, combo

    def _build_folder_setup(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        title = QLabel("文件夹比较")
        f = title.font()
        f.setPointSize(14)
        f.setBold(True)
        title.setFont(f)
        v.addWidget(title)
        row_l, self.folder_left = self._path_row("左侧目录", "folder", True)
        row_r, self.folder_right = self._path_row("右侧目录", "folder", True)
        v.addWidget(row_l)
        v.addWidget(row_r)
        back = QPushButton("返回首页")
        back.clicked.connect(lambda: self.goto("home"))
        h = QHBoxLayout()
        h.addWidget(back)
        h.addStretch()
        v.addLayout(h)
        v.addStretch()
        self._add_page("folder_setup", page)
        self.btn_folder_back = back

    def _build_text_setup(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        title = QLabel("文本比较")
        f = title.font()
        f.setPointSize(14)
        f.setBold(True)
        title.setFont(f)
        v.addWidget(title)
        row_l, self.text_left = self._path_row("左侧文件", "text", False)
        row_r, self.text_right = self._path_row("右侧文件", "text", False)
        v.addWidget(row_l)
        v.addWidget(row_r)
        back = QPushButton("返回首页")
        back.clicked.connect(lambda: self.goto("home"))
        h = QHBoxLayout()
        h.addWidget(back)
        h.addStretch()
        v.addLayout(h)
        v.addStretch()
        self._add_page("text_setup", page)
        self.btn_text_back = back

    # ---- 菜单/工具栏/主题 ----
    def _build_menus(self) -> None:
        m_file = self.menuBar().addMenu("文件(&F)")
        act_new = QAction("新建会话", self)
        act_new.triggered.connect(lambda: self.goto("home"))
        m_file.addAction(act_new)
        act_quit = QAction("退出", self)
        act_quit.triggered.connect(self.close)
        m_file.addAction(act_quit)

        m_view = self.menuBar().addMenu("视图(&V)")
        m_theme = m_view.addMenu("主题")
        self._theme_actions: dict[str, QAction] = {}
        for name in THEMES:
            act = QAction({"system": "跟随系统", "light": "浅色", "dark": "深色"}[name], self)
            act.setCheckable(True)
            act.triggered.connect(lambda _=False, n=name: self._set_theme(n))
            self._theme_actions[name] = act
            m_theme.addAction(act)

    def _build_toolbar(self) -> None:
        tb = self.addToolBar("主工具栏")
        tb.setMovable(False)
        act_home = QAction("新建", self)
        act_home.triggered.connect(lambda: self.goto("home"))
        tb.addAction(act_home)

    def _set_theme(self, name: str, save: bool = True) -> None:
        self._theme = name
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, name)
        for n, act in self._theme_actions.items():
            act.setChecked(n == name)
        if save:
            _settings().setValue("theme", name)

    def closeEvent(self, ev) -> None:  # noqa: N802
        _settings().setValue("geometry", self.saveGeometry())
        _settings().setValue("theme", self._theme)
        super().closeEvent(ev)


def main() -> int:
    app = QApplication(sys.argv)
    app.setOrganizationName(ORG)
    app.setApplicationName(APP)
    apply_theme(app, str(QSettings(ORG, APP).value("theme", "system") or "system"))
    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
