"""主窗口:大卡首页 + 路径页 + 视图区 + 菜单/工具栏 + QSettings(spec §5.1)。"""
from __future__ import annotations

import os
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
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..app.loader import load_text_side
from ..app.orchestrator import Worker
from ..core.diff.engine import compare
from ..core.rules.ruleset import BUILT_IN
from ..core.scan.scanner import FolderScanner
from ..core.types import CompareOptions, DiffOptions
from .folder_view import FolderView
from .text_view import TextCompareView
from .theme import THEMES, apply_theme, view_colors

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
        self._zombie_workers: list = []
        self._generation = 0  # 代数守卫:仅接受当前代 worker 的结果,丢弃过期信号

        self._build_home()
        self._build_folder_setup()
        self._build_text_setup()
        self._build_view_pages()
        self._wire_drill_down()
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
        self.btn_folder_compare = QPushButton("比较")
        self.btn_folder_compare.clicked.connect(self.start_folder_compare)
        v.addWidget(self.btn_folder_compare)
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
        self.btn_text_compare = QPushButton("比较")
        self.btn_text_compare.clicked.connect(self.start_text_compare)
        v.addWidget(self.btn_text_compare)
        back = QPushButton("返回首页")
        back.clicked.connect(lambda: self.goto("home"))
        h = QHBoxLayout()
        h.addWidget(back)
        h.addStretch()
        v.addLayout(h)
        v.addStretch()
        self._add_page("text_setup", page)
        self.btn_text_back = back

    def _build_view_pages(self) -> None:
        self._colors = view_colors(self._theme)
        folder_page = QWidget()
        fv = QVBoxLayout(folder_page)
        fv.setContentsMargins(0, 0, 0, 0)
        self.folder_view = FolderView(folder_page)
        fv.addWidget(self.folder_view)
        self._add_page("folder_view", folder_page)

        self.text_view = TextCompareView(self._colors)
        self._add_page("text_view", self.text_view)
        self.text_view.status_message.connect(
            lambda m: self.statusBar().showMessage(m)
        )

    def _wire_drill_down(self) -> None:
        self.folder_view.open_text_compare.connect(self._open_from_folder)

    def _open_from_folder(self, l: str, r: str) -> None:
        self.start_text_compare(l, r)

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
        self.act_compare = QAction("比较", self)
        self.act_compare.triggered.connect(self._run_current_compare)
        tb.addAction(self.act_compare)
        self.act_prev_diff = QAction("上一个差异", self)
        self.act_prev_diff.triggered.connect(self._prev_diff)
        self.act_next_diff = QAction("下一个差异", self)
        self.act_next_diff.triggered.connect(self._next_diff)
        tb.addAction(self.act_prev_diff)
        tb.addAction(self.act_next_diff)
        tb.addSeparator()
        self.act_f_same = QAction("相同", self)
        self.act_f_diff = QAction("差异", self)
        self.act_f_left = QAction("仅左侧", self)
        self.act_f_right = QAction("仅右侧", self)
        for act in (self.act_f_same, self.act_f_diff, self.act_f_left, self.act_f_right):
            act.setCheckable(True)
            act.setChecked(True)
            act.toggled.connect(lambda _=False: self._update_folder_filter())
            tb.addAction(act)

    def _run_current_compare(self) -> None:
        cur = self.stack.currentWidget()
        if cur is self._pages["folder_setup"]:
            self.start_folder_compare()
        elif cur is self._pages["text_setup"]:
            self.start_text_compare()

    def _update_folder_filter(self) -> None:
        self.folder_view.set_filter(
            self.act_f_same.isChecked(),
            self.act_f_diff.isChecked(),
            self.act_f_left.isChecked(),
            self.act_f_right.isChecked(),
        )

    def _next_diff(self) -> None:
        self.text_view.jump_diff(1)

    def _prev_diff(self) -> None:
        self.text_view.jump_diff(-1)

    def _set_theme(self, name: str, save: bool = True) -> None:
        self._theme = name
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, name)
        for n, act in self._theme_actions.items():
            act.setChecked(n == name)
        if save:
            _settings().setValue("theme", name)

    # ---- 比较编排(spec §6) ----
    def _worker_cleanup(self) -> None:
        w = getattr(self, "_worker", None)
        if w is None:
            return
        if w.isRunning():
            w.cancel()
            if not w.wait(2000):
                # 超时:保留引用直至线程真正结束再回收
                # (finished→deleteLater 连接不持有引用;运行中的 QThread 被 GC 会原生崩溃)
                self._zombie_workers.append(w)
                w.finished.connect(lambda ww=w: self._reap_zombie(ww))
                self._worker = None
                return
        self._worker = None

    def _reap_zombie(self, w) -> None:
        try:
            self._zombie_workers.remove(w)
        except ValueError:
            pass
        w.deleteLater()

    def start_folder_compare(self) -> None:
        l = self.folder_left.currentText().strip()
        r = self.folder_right.currentText().strip()
        if not os.path.isdir(l):
            self.statusBar().showMessage(f"左侧目录不存在:{l}")
            return
        if not os.path.isdir(r):
            self.statusBar().showMessage(f"右侧目录不存在:{r}")
            return
        self._worker_cleanup()
        self._generation += 1
        gen = self._generation
        push_recent("folder", l)
        push_recent("folder", r)
        scanner = FolderScanner()
        opt = CompareOptions()
        rules = BUILT_IN["default"]
        worker = Worker(
            lambda token, progress: scanner.compare(l, r, opt, rules, token, progress)
        )
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(lambda res, g=gen: self._folder_done(res, g))
        worker.failed.connect(lambda m: self._show_error("文件夹比较失败", m))
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    def _folder_done(self, result, gen: int) -> None:
        if gen != self._generation:
            return
        self.folder_view.set_result(result)
        s = result.stats
        self.statusBar().showMessage(
            f"完成:{len(result.rows)} 项(相同 {s.same} / 不同 {s.different}"
            f" / 仅左 {s.left_only} / 仅右 {s.right_only})"
        )
        self.goto("folder_view")

    def start_text_compare(self, l: str | None = None, r: str | None = None) -> None:
        l = l or self.text_left.currentText().strip()
        r = r or self.text_right.currentText().strip()
        if not os.path.isfile(l):
            self.statusBar().showMessage(f"左侧文件不存在:{l}")
            return
        if not os.path.isfile(r):
            self.statusBar().showMessage(f"右侧文件不存在:{r}")
            return
        opt = DiffOptions()
        over = [p for p in (l, r) if os.path.getsize(p) > opt.max_file_bytes]
        if over:
            cap = opt.max_file_bytes // (1024 * 1024)
            ans = QMessageBox.question(
                self, "大文件确认",
                f"{len(over)} 个文件超过 {cap} MB,继续比较吗?",
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
            opt = DiffOptions(max_file_bytes=1 << 62)
        self._worker_cleanup()
        self._generation += 1
        gen = self._generation
        push_recent("text", l)
        push_recent("text", r)
        worker = Worker(lambda token, progress: self._text_task(l, r, opt, token))
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(lambda res, g=gen: self._text_done(res, g))
        worker.failed.connect(lambda m, g=gen: self._text_failed(m, g))
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    @staticmethod
    def _text_task(l: str, r: str, opt: DiffOptions, token) -> object:
        lt, _ = load_text_side(l, opt, token)
        rt, _ = load_text_side(r, opt, token)
        return compare(lt, rt, BUILT_IN["default"], opt, token)

    def _text_done(self, result, gen: int) -> None:
        if gen != self._generation:
            return
        self.text_view.set_result(result)
        if result.identical:
            self.statusBar().showMessage("两个文件相同")
        else:
            self.statusBar().showMessage(
                f"完成:{len(result.hunks)} 个差异块,{result.diff_lines} 行差异"
            )
        self.goto("text_view")

    def _text_failed(self, msg: str, gen: int) -> None:
        if gen != self._generation:
            return
        if msg.startswith("疑似二进制文件"):
            QMessageBox.information(
                self, "无法用文本视图比较", msg + "\n(MVP 暂无十六进制视图)"
            )
            self.statusBar().showMessage("二进制文件已跳过")
        else:
            self._show_error("文本比较失败", msg)

    def _show_error(self, title: str, msg: str) -> None:
        QMessageBox.critical(self, title, msg)
        self.statusBar().showMessage(title)

    def closeEvent(self, ev) -> None:  # noqa: N802
        self._worker_cleanup()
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
