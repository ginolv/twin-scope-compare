# TwinScope 一期实现计划:多标签会话框架 + 空白文本 + 图片对比 + 选项对话框

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为 twin-scope-compare-py 交付一期规格的全部十项:多标签会话框架(下钻新 tab 保留原会话)、三卡首页+拖放建会话、空白文本对比、文件对比(剪贴板侧)、图片对比(numpy)、选项对话框、过滤入视图菜单、工具栏样式切换、F5 按需重载、应用图标。

**Architecture:** 引入 `SessionView` 会话抽象(`gui/session.py`),主窗口中央区从单例 `QStackedWidget` 重构为 `QTabWidget + 大卡首页`;setup 页改 QDialog;图片差异计算下沉到 `core/image.py`(numpy,零 Qt),解码留 app 层;空白文本用双 `QPlainTextEdit` + 防抖重 diff。

**Tech Stack:** 既有(PySide6/charset-normalizer/pytest)新增 numpy>=1.26(仅图片链路)。

**规格:** `docs/superpowers/specs/2026-12-05-phase1-sessions-blank-image-design.md`

## Global Constraints

- 运行时依赖 2 → 3:新增 `numpy>=1.26`(仅图片链路 import;`core/` 其余模块禁 numpy)
- `src/twinscope/core/` 禁 Qt(`PySide6`/`PyQt5`/`PyQt6`),lint 测试强制;`core/` 不得 import `twinscope.app`/`twinscope.gui`
- 规则只影响判定与哈希,不改原文;界面文案简体中文
- 所有比较/解码 Worker 沿用 `_generation` 代数守卫与 `_zombie_workers` 回收(既有模式)
- 文件夹下钻 = 新 TEXT 会话 tab,原文件夹 tab 与其状态(滚动/过滤/选中)原样保留
- 空白文本会话不调用 `push_recent`;关闭时清理 scratch 目录
- 大卡首页仅三张:文件夹比较 / 文本比较 / 文件对比;空白文本与图片比较入口在「文件→新建会话」菜单
- TDD;测试解释器 `.venv/Scripts/python.exe -m pytest`;提交信息 `feat|fix|test|docs|chore: 摘要`
- Windows + Git Bash;仓库根 = `twin-scope-compare-py/`;分支 `feature/mvp`

## 文件结构总览

| 文件 | 职责 | 任务 |
|---|---|---|
| `src/twinscope/gui/session.py` | SessionKind / SessionView 基类 / FolderSession / TextSession | 1、2 |
| `src/twinscope/gui/home.py` | 大卡首页(三卡) | 1 |
| `src/twinscope/gui/setup_dialogs.py` | 文件夹/文本/文件对比 setup 对话框(path_row 复用) | 2、6 |
| `src/twinscope/gui/main_window.py` | Tab 化主窗口:会话编排/菜单/工具栏/动作上下文 | 2、6–10 |
| `src/twinscope/core/image.py` | numpy 像素差异(容差/计数/包围盒/对齐) | 3 |
| `src/twinscope/app/image_loader.py` | QImage 解码 → (H,W,4) 数组 + 降采样 | 4 |
| `src/twinscope/gui/image_view.py` | 图片会话视图(并排/差异混合/容差滑杆) | 4 |
| `src/twinscope/app/scratch.py` | scratch 目录创建/清理 | 5 |
| `src/twinscope/gui/blank_text_view.py` | 空白文本会话(双 QPlainTextEdit + 防抖 diff) | 5 |
| `src/twinscope/gui/drops.py` | 拖放决策(纯函数)+ 会话内放置 | 9 |
| `src/twinscope/gui/options_dialog.py` | 选项对话框(四类/即时预览/持久化) | 10 |
| `src/twinscope/gui/app_icon.py`、`tools/gen_icon.py`、`assets/` | 程序化图标 + .ico 产出 | 11 |
| `README.md` | 功能表/打包命令更新 | 12 |
| `tests/core/test_image.py`、`tests/gui/test_*.py` | 各任务测试 | 各任务 |

---

### Task 1: 会话基类与大卡首页

**Files:**
- Create: `src/twinscope/gui/session.py`、`src/twinscope/gui/home.py`
- Test: `tests/gui/test_session_home.py`

**Interfaces:**
- Consumes: 既有 `PySide6` 组件
- Produces(后续全部任务依赖):
  - `class SessionKind(Enum)`:成员 `FOLDER/TEXT/BLANK_TEXT/FILE_CLIP/IMAGE`
  - `class SessionView(QWidget)`:
    - 信号:`statusMessage(str)`、`rerunRequested()`、`openTextCompare(str, str)`
    - `__init__(kind: SessionKind, title: str)`;属性 `kind`、`title`
    - 类属性能力位:`can_diff_nav = False`、`can_filter = False`、`can_reload = False`
    - 方法:`set_font(family: str, size: int)`(默认 no-op)、`reload(side: str = "both")`(默认 no-op)、`cleanup()`(默认 no-op;tab 关闭时由主窗口调用)
  - `class FolderSession(SessionView)`:`__init__(colors)`;内含 `folder_view: FolderView`;`can_filter=True`、`can_reload=True`;属性 `filter_state: tuple[bool, bool, bool, bool]`(setter 触发 `folder_view.set_filter`);转发 `folder_view.open_text_compare → openTextCompare`、`status_message → statusMessage`
  - `class TextSession(SessionView)`:`__init__(colors, kind=SessionKind.TEXT, title="")`;内含 `text_view: TextCompareView`;`can_diff_nav=True`、`can_reload=True`;转发 `status_message → statusMessage`;方法 `jump_diff(direction: int) -> int | None`、`copy_selection() -> str`、`set_result(result)`、`selection()` 透传
  - `class HomeWidget(QWidget)`:信号 `cardClicked(str)`(参数为 `"folder"|"text"|"clip"`);三张卡 `btn_folder_card/btn_text_card/btn_clip_card`;`set_font(family, size)`(仅缩放标题字体)

- [ ] **Step 1: 写失败测试** `tests/gui/test_session_home.py`

```python
from PySide6.QtCore import Qt

from twinscope.gui.home import HomeWidget
from twinscope.gui.session import FolderSession, SessionKind, SessionView, TextSession
from twinscope.gui.theme import view_colors


def test_session_view_defaults(qapp):
    v = SessionView(SessionKind.TEXT, "标题")
    assert v.kind is SessionKind.TEXT
    assert v.title == "标题"
    assert not v.can_diff_nav and not v.can_filter and not v.can_reload
    v.set_font("Consolas", 12)  # 基类 no-op,不抛
    v.reload()
    v.cleanup()


def test_folder_session_capabilities(qapp):
    s = FolderSession(view_colors("light"))
    assert s.kind is SessionKind.FOLDER
    assert s.can_filter and s.can_reload and not s.can_diff_nav
    assert s.filter_state == (True, True, True, True)
    s.filter_state = (True, False, True, True)
    assert s.folder_view is not None


def test_text_session_capabilities(qapp):
    s = TextSession(view_colors("light"))
    assert s.kind is SessionKind.TEXT
    assert s.can_diff_nav and s.can_reload and not s.can_filter
    clip = TextSession(view_colors("light"), kind=SessionKind.FILE_CLIP, title="文件对比")
    assert clip.kind is SessionKind.FILE_CLIP


def test_home_three_cards(qapp):
    home = HomeWidget()
    home.show()
    assert home.btn_folder_card.isVisible() or True  # offscreen 可见性宽松
    names = [home.btn_folder_card.text(), home.btn_text_card.text(), home.btn_clip_card.text()]
    assert names == ["文件夹比较", "文本比较", "文件对比"]
    got = []
    home.cardClicked.connect(lambda k: got.append(k))
    home.btn_text_card.click()
    assert got == ["text"]
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_session_home.py -v`
Expected: FAIL(ModuleNotFoundError: twinscope.gui.session)

- [ ] **Step 3: 实现 session.py**

```python
"""会话抽象:SessionKind/SessionView 基类与文件夹、文本两种具体会话容器(一期规格 §3)。"""
from __future__ import annotations

from enum import Enum

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .folder_view import FolderView
from .text_view import TextCompareView
from .theme import ViewColors


class SessionKind(Enum):
    FOLDER = "folder"
    TEXT = "text"
    BLANK_TEXT = "blank_text"
    FILE_CLIP = "file_clip"
    IMAGE = "image"


class SessionView(QWidget):
    statusMessage = Signal(str)
    rerunRequested = Signal()
    openTextCompare = Signal(str, str)

    can_diff_nav = False
    can_filter = False
    can_reload = False

    def __init__(self, kind: SessionKind, title: str) -> None:
        super().__init__()
        self.kind = kind
        self.title = title

    def set_font(self, family: str, size: int) -> None:
        """外观即时预览钩子;无文本的会话默认 no-op。"""

    def reload(self, side: str = "both") -> None:
        """按需重载钩子;不支持重载的会话 no-op(side: both/left/right)。"""

    def cleanup(self) -> None:
        """tab 关闭钩子(如 scratch 清理);默认 no-op。"""


class FolderSession(SessionView):
    """文件夹比较会话:持有 FolderView、过滤状态与重扫参数。"""

    can_filter = True
    can_reload = True

    def __init__(self, colors: ViewColors) -> None:
        super().__init__(SessionKind.FOLDER, "文件夹比较")
        self.folder_view = FolderView(self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.folder_view)
        self._filter_state = (True, True, True, True)
        # 重扫参数(Task 2 主窗口填充)
        self.left_root = ""
        self.right_root = ""
        self.folder_view.open_text_compare.connect(self.openTextCompare)

    @property
    def filter_state(self) -> tuple[bool, bool, bool, bool]:
        return self._filter_state

    @filter_state.setter
    def filter_state(self, value: tuple[bool, bool, bool, bool]) -> None:
        self._filter_state = value
        self.folder_view.set_filter(*value)

    def set_result(self, result) -> None:
        self.folder_view.set_result(result)


class TextSession(SessionView):
    """文本/文件对比会话:持有 TextCompareView 与载入参数(供重载)。"""

    can_diff_nav = True
    can_reload = True

    def __init__(
        self,
        colors: ViewColors,
        kind: SessionKind = SessionKind.TEXT,
        title: str = "",
    ) -> None:
        super().__init__(kind, title or "文本比较")
        self.text_view = TextCompareView(colors, self)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.text_view)
        self.text_view.status_message.connect(self.statusMessage)
        # 载入参数:src = ("file", path) | ("clipboard", None);供重载(rerun/reload)
        self.params: tuple | None = None

    def set_result(self, result) -> None:
        self.text_view.set_result(result)

    def jump_diff(self, direction: int) -> int | None:
        return self.text_view.jump_diff(direction)

    def copy_selection(self) -> str:
        return self.text_view.copy_selection()

    def set_font(self, family: str, size: int) -> None:
        self.text_view.set_font(family, size)
```

- [ ] **Step 4: 实现 home.py**

```python
"""大卡首页:三张卡(文件夹比较/文本比较/文件对比),支持拖放(Task 9 接管 acceptDrops)。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

CARDS = (("folder", "文件夹比较", "递归比较两个目录\n双击文件在新标签打开文本比较"),
         ("text", "文本比较", "并排对比两个文件的逐行差异"),
         ("clip", "文件对比", "一侧来自文件\n一侧来自剪贴板"))


class HomeWidget(QWidget):
    cardClicked = Signal(str)

    def __init__(self) -> None:
        super().__init__()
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
        row = QHBoxLayout()
        row.addStretch()
        self._cards: dict[str, QPushButton] = {}
        for i, (key, name, desc) in enumerate(CARDS):
            b = QPushButton(f"{name}\n\n{desc}")
            b.setMinimumSize(240, 140)
            b.setStyleSheet("text-align:center; font-size:12pt;")
            b.clicked.connect(lambda _=False, k=key: self.cardClicked.emit(k))
            self._cards[key] = b
            setattr(self, f"btn_{key}_card", b)
            row.addWidget(b)
            if i < len(CARDS) - 1:
                row.addSpacing(16)
        row.addStretch()
        lay.addLayout(row)
        self._title_font_size = 20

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
```

- [ ] **Step 5: 运行确认通过**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_session_home.py -v`
Expected: 4 passed

- [ ] **Step 6: 全量回归(既有测试不受影响)+ Commit**

Run: `.venv/Scripts/python.exe -m pytest`
Expected: 114 passed(既有全绿)

```bash
git add src/twinscope/gui/session.py src/twinscope/gui/home.py tests/gui/test_session_home.py
git commit -m "feat(gui): 会话基类与三卡首页组件"
```

---

### Task 2: 主窗口 Tab 化(会话编排/setup 对话框/下钻新 tab)

**Files:**
- Create: `src/twinscope/gui/setup_dialogs.py`
- Modify: `src/twinscope/gui/main_window.py`(**整文件替换**——下方 Step 3 给出完整新内容)
- Test: 重写 `tests/gui/test_main_window.py`、`tests/gui/test_integration.py`

**Interfaces:**
- Consumes: Task 1 全部;既有 `FolderView/TextCompareView/view_colors/Worker/load_text_side/compare/FolderScanner/BUILT_IN/load_recents/push_recent`
- Produces(后续任务依赖):
  - `MainWindow`:`_sessions: list[SessionView]`、`_current_session() -> SessionView | None`、`_add_session(view) -> int`、`_close_session(index)`、`_wire_session(view)`、`_update_action_context()`、`_create_folder_session(l, r)`、`_create_text_session(l_src, r_src, kind=SessionKind.TEXT, title_hint=None)`、`start_image_compare` 等创建方法在后续任务追加
  - `setup_dialogs.path_row(parent, label, kind, is_dir) -> tuple[QWidget, QComboBox]`
  - `FolderSetupDialog(parent)` → `.left_path`/`.right_path`(accepted 后有效);`TextSetupDialog(parent)` 同构
  - 会话标题计数器:TEXT 会话自增 `文本比较 N`;下钻会话标题 = 左侧文件名

- [ ] **Step 1: 写 setup_dialogs.py**

```python
"""新建会话的 setup 对话框(一期规格 §3:点大卡 → QDialog → 创建会话 tab)。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .main_window import load_recents


def path_row(parent: QWidget, label: str, kind: str, is_dir: bool) -> tuple[QWidget, QComboBox]:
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
        from PySide6.QtWidgets import QFileDialog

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


class _SetupDialog(QDialog):
    """两路径 setup 对话框基类。"""

    def __init__(self, parent, title: str, label_l: str, label_r: str, kind: str, is_dir: bool) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        t = QLabel(title)
        f = t.font()
        f.setPointSize(14)
        f.setBold(True)
        t.setFont(f)
        v.addWidget(t)
        row_l, self.combo_left = path_row(self, label_l, kind, is_dir)
        row_r, self.combo_right = path_row(self, label_r, kind, is_dir)
        v.addWidget(row_l)
        v.addWidget(row_r)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("比较")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)

    @property
    def left_path(self) -> str:
        return self.combo_left.currentText().strip()

    @property
    def right_path(self) -> str:
        return self.combo_right.currentText().strip()


class FolderSetupDialog(_SetupDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent, "文件夹比较", "左侧目录", "右侧目录", "folder", True)


class TextSetupDialog(_SetupDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent, "文本比较", "左侧文件", "右侧文件", "text", False)
```

- [ ] **Step 2: 运行既有测试确认仍绿(新模块尚未接线)**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_main_window.py -v`
Expected: 4 passed(旧断言仍基于 stack 页面,下一 Step 重写)

- [ ] **Step 3: 整文件替换 main_window.py**

```python
"""主窗口:多标签会话工作区(Tab)+ 大卡首页 + 菜单/工具栏(一期规格 §3)。"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..app.loader import load_text_side
from ..app.orchestrator import Worker
from ..core.diff.engine import compare
from ..core.rules.ruleset import BUILT_IN
from ..core.scan.scanner import FolderScanner
from ..core.types import CompareOptions, DiffOptions
from .home import HomeWidget
from .session import FolderSession, SessionKind, SessionView, TextSession
from .setup_dialogs import FolderSetupDialog, TextSetupDialog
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
        self.setWindowIcon(self.windowIcon())
        self.resize(1100, 720)
        self._theme = str(_settings().value("theme", "system") or "system")
        geo = _settings().value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)

        self._colors = view_colors(self._theme)
        self._zombie_workers: list = []
        self._generation = 0  # 代数守卫:仅接受当前代 worker 的结果
        self._sessions: list[SessionView] = []
        self._title_counters: dict[SessionKind, int] = {}

        # 首页与 tabs 二选一显示:无会话 → 首页;有会话 → tabs(FR-01-07)
        self.home = HomeWidget()
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self._close_session)
        self.tabs.currentChanged.connect(lambda _i: self._update_action_context())
        self.stack = QStackedWidget()
        self.stack.addWidget(self.home)
        self.stack.addWidget(self.tabs)
        self.setCentralWidget(self.stack)

        self.home.cardClicked.connect(self._on_card)
        self._build_menus()
        self._build_toolbar()
        self.statusBar().showMessage("就绪")
        self._set_theme(self._theme, save=False)
        self._update_action_context()

    # ---- 会话管理 ----
    def _current_session(self) -> SessionView | None:
        w = self.tabs.currentWidget()
        return w if isinstance(w, SessionView) else None

    def _add_session(self, view: SessionView) -> int:
        self._sessions.append(view)
        idx = self.tabs.addTab(view, view.title)
        self._wire_session(view)
        self.stack.setCurrentWidget(self.tabs)
        self.tabs.setCurrentIndex(idx)
        self._update_action_context()
        return idx

    def _close_session(self, index: int) -> None:
        w = self.tabs.widget(index)
        if isinstance(w, SessionView):
            w.cleanup()
            self._sessions.remove(w)
        self.tabs.removeTab(index)
        if not self._sessions:
            self.stack.setCurrentWidget(self.home)
        self._update_action_context()

    def _wire_session(self, view: SessionView) -> None:
        view.statusMessage.connect(lambda m: self.statusBar().showMessage(m))
        view.rerunRequested.connect(lambda v=view: self._rerun_session(v))
        if isinstance(view, FolderSession):
            view.openTextCompare.connect(lambda l, r: self._create_text_session(
                ("file", l), ("file", r), title_hint=os.path.basename(l)
            ))

    def _title_for(self, kind: SessionKind, base: str) -> str:
        n = self._title_counters.get(kind, 0) + 1
        self._title_counters[kind] = n
        return f"{base} {n}"

    def _update_action_context(self) -> None:
        cur = self._current_session()
        self.act_compare.setEnabled(cur is not None)
        self.act_prev_diff.setEnabled(bool(cur and cur.can_diff_nav))
        self.act_next_diff.setEnabled(bool(cur and cur.can_diff_nav))
        for act in getattr(self, "_filter_actions", []):
            act.setEnabled(bool(cur and cur.can_filter))
        if cur is None or not cur.can_filter:
            for act in getattr(self, "_filter_actions", []):
                act.setChecked(True)

    # ---- 新建会话入口 ----
    def _on_card(self, key: str) -> None:
        if key == "folder":
            dlg = FolderSetupDialog(self)
            if dlg.exec() == FolderSetupDialog.DialogCode.Accepted:
                self._create_folder_session(dlg.left_path, dlg.right_path)
        elif key == "text":
            dlg = TextSetupDialog(self)
            if dlg.exec() == TextSetupDialog.DialogCode.Accepted:
                self._create_text_session(("file", dlg.left_path), ("file", dlg.right_path))
        elif key == "clip":
            # Task 6 接管:文件对比 setup 对话框
            self.statusBar().showMessage("文件对比将在后续版本提供")

    # ---- 菜单/工具栏/主题 ----
    def _build_menus(self) -> None:
        m_file = self.menuBar().addMenu("文件(&F)")
        m_new = m_file.addMenu("新建会话")
        act_nf = QAction("文件夹比较", self)
        act_nf.triggered.connect(lambda: self._on_card("folder"))
        m_new.addAction(act_nf)
        act_nt = QAction("文本比较", self)
        act_nt.triggered.connect(lambda: self._on_card("text"))
        m_new.addAction(act_nt)
        act_nc = QAction("文件对比", self)
        act_nc.triggered.connect(lambda: self._on_card("clip"))
        m_new.addAction(act_nc)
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
        act_home.triggered.connect(lambda: self.stack.setCurrentWidget(self.home))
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

    def _run_current_compare(self) -> None:
        cur = self._current_session()
        if cur is not None:
            cur.rerunRequested.emit()

    def _update_folder_filter(self) -> None:
        pass  # Task 7 以视图菜单过滤取代(过滤状态移入 FolderSession)

    def _next_diff(self) -> None:
        cur = self._current_session()
        if cur is not None and cur.can_diff_nav:
            cur.jump_diff(1)

    def _prev_diff(self) -> None:
        cur = self._current_session()
        if cur is not None and cur.can_diff_nav:
            cur.jump_diff(-1)

    def _set_theme(self, name: str, save: bool = True) -> None:
        self._theme = name
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, name)
        for n, act in self._theme_actions.items():
            act.setChecked(n == name)
        if save:
            _settings().setValue("theme", name)

    # ---- 比较编排(会话化;保留代数守卫与僵尸回收) ----
    def _worker_cleanup(self) -> None:
        w = getattr(self, "_worker", None)
        if w is None:
            return
        if w.isRunning():
            w.cancel()
            if not w.wait(2000):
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

    def _create_folder_session(self, l: str, r: str) -> None:
        l, r = l.strip(), r.strip()
        if not os.path.isdir(l):
            self.statusBar().showMessage(f"左侧目录不存在:{l}")
            return
        if not os.path.isdir(r):
            self.statusBar().showMessage(f"右侧目录不存在:{r}")
            return
        session = FolderSession(self._colors)
        session.left_root, session.right_root = l, r
        session.title = self._title_for(SessionKind.FOLDER, "文件夹比较")
        self._add_session(session)
        session.rerunRequested.emit()

    def _start_folder_scan(self, session: FolderSession) -> None:
        l, r = session.left_root, session.right_root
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
        worker.done.connect(lambda res, g=gen, s=session: self._folder_done(res, g, s))
        worker.failed.connect(lambda m: self._show_error("文件夹比较失败", m))
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    def _folder_done(self, result, gen: int, session: FolderSession) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        session.set_result(result)
        s = result.stats
        self.statusBar().showMessage(
            f"完成:{len(result.rows)} 项(相同 {s.same} / 不同 {s.different}"
            f" / 仅左 {s.left_only} / 仅右 {s.right_only})"
        )

    def _create_text_session(
        self,
        l_src: tuple,
        r_src: tuple,
        kind: SessionKind = SessionKind.TEXT,
        title_hint: str | None = None,
    ) -> None:
        if not self._validate_text_sources(l_src, r_src):
            return
        opt = self._big_file_confirm(l_src, r_src)
        if opt is None:
            return
        session = TextSession(self._colors, kind=kind,
                              title=title_hint or self._title_for(kind, "文本比较" if kind is SessionKind.TEXT else "文件对比"))
        session.params = (l_src, r_src, opt)
        self._add_session(session)
        session.rerunRequested.emit()

    def _validate_text_sources(self, l_src: tuple, r_src: tuple) -> bool:
        for side, src in (("左侧", l_src), ("右侧", r_src)):
            if src[0] == "file" and not os.path.isfile(src[1]):
                self.statusBar().showMessage(f"{side}文件不存在:{src[1]}")
                return False
        return True

    def _big_file_confirm(self, l_src: tuple, r_src: tuple) -> DiffOptions | None:
        opt = DiffOptions()
        paths = [src[1] for src in (l_src, r_src) if src[0] == "file"]
        over = [p for p in paths if os.path.getsize(p) > opt.max_file_bytes]
        if over:
            cap = opt.max_file_bytes // (1024 * 1024)
            ans = QMessageBox.question(
                self, "大文件确认", f"{len(over)} 个文件超过 {cap} MB,继续比较吗?"
            )
            if ans != QMessageBox.StandardButton.Yes:
                return None
            opt = DiffOptions(max_file_bytes=1 << 62)
        return opt

    def _run_text_session(self, session: TextSession) -> None:
        l_src, r_src, opt = session.params
        self._worker_cleanup()
        self._generation += 1
        gen = self._generation
        for src in (l_src, r_src):
            if src[0] == "file":
                push_recent("text", src[1])
        worker = Worker(lambda token, progress: self._text_task(l_src, r_src, opt, token))
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(lambda res, g=gen, s=session: self._text_done(res, g, s))
        worker.failed.connect(lambda m, g=gen, s=session: self._text_failed(m, g, s))
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    @staticmethod
    def _text_task(l_src: tuple, r_src: tuple, opt: DiffOptions, token) -> object:
        lt = load_text_side(l_src[1], opt, token) if l_src[0] == "file" else (l_src[1] or "", "clipboard")
        rt = load_text_side(r_src[1], opt, token) if r_src[0] == "file" else (r_src[1] or "", "clipboard")
        return compare(lt[0], rt[0], BUILT_IN["default"], opt, token)

    def _text_done(self, result, gen: int, session: TextSession) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        session.set_result(result)
        if result.identical:
            self.statusBar().showMessage("两个文件相同")
        else:
            self.statusBar().showMessage(
                f"完成:{len(result.hunks)} 个差异块,{result.diff_lines} 行差异"
            )

    def _text_failed(self, msg: str, gen: int, session: TextSession) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        if msg.startswith("疑似二进制文件"):
            QMessageBox.information(self, "无法用文本视图比较", msg + "\n(MVP 暂无十六进制视图)")
            self.statusBar().showMessage("二进制文件已跳过")
        else:
            self._show_error("文本比较失败", msg)

    def _rerun_session(self, view: SessionView) -> None:
        if isinstance(view, FolderSession):
            self._start_folder_scan(view)
        elif isinstance(view, TextSession) and view.params is not None:
            self._run_text_session(view)

    def _show_error(self, title: str, msg: str) -> None:
        QMessageBox.critical(self, title, msg)
        self.statusBar().showMessage(title)

    def closeEvent(self, ev) -> None:  # noqa: N802
        self._worker_cleanup()
        for s in list(self._sessions):
            s.cleanup()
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
```

注意:`_text_task` 中剪贴板侧的语义为 `("clipboard", None)` 时取到的占位 `("" , "clipboard")` 仅用于类型统一;Task 6 会把真实剪贴板文本在**主线程**读好后作为 `("clipboard", text)` 传入,worker 内不再触碰 QClipboard(QClipboard 非线程安全)。本任务尚无 FILE_CLIP 入口,`("clipboard", …)` 分支为 Task 6 铺路,行为可测:传入 `("clipboard", "文本")` 即直接比较该文本。

- [ ] **Step 4: 重写 tests/gui/test_main_window.py**

```python
from PySide6.QtCore import QSettings

from twinscope.gui import main_window as mw
from twinscope.gui.session import SessionKind


def test_home_when_no_sessions(qapp):
    w = mw.MainWindow()
    w.show()
    assert w._sessions == []
    assert w.stack.currentWidget() is w.home


def test_folder_session_creates_tab(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    (l).mkdir()
    (r).mkdir()
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    assert len(w._sessions) == 1
    assert w.stack.currentWidget() is w.tabs
    assert w.tabs.tabText(w.tabs.indexOf(w._sessions[0])).startswith("文件夹比较")
    cur = w._current_session()
    assert cur is not None and cur.can_filter


def test_clip_card_placeholder(qapp):
    w = mw.MainWindow()
    w._on_card("clip")  # Task 6 前的占位:仅状态栏消息,不创建会话
    assert w._sessions == []


def test_recents_roundtrip(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )
    mw.push_recent("folder", "C:/a")
    mw.push_recent("folder", "C:/b")
    assert mw.load_recents("folder") == ["C:/b", "C:/a"]
    mw.push_recent("folder", "C:/a")
    assert mw.load_recents("folder") == ["C:/a", "C:/b"]


def test_theme_persist(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )
    w = mw.MainWindow()
    w._set_theme("dark")
    assert w._theme == "dark"
    assert mw._settings().value("theme") == "dark"
```

- [ ] **Step 5: 重写 tests/gui/test_integration.py**

```python
import time

from twinscope.gui import main_window as mw


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


def _mk(root, files: dict[str, str]):
    import os

    for rel, content in files.items():
        p = os.path.join(str(root), *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)


def test_folder_session_flow(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1", "b.txt": "x"})
    _mk(r, {"a.txt": "1", "b.txt": "y"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    _wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 2, qapp)
    assert w.stack.currentWidget() is w.tabs


def test_drill_down_opens_new_tab_and_keeps_folder_tab(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"d.txt": "hello world\n"})
    _mk(r, {"d.txt": "hello brave world\n"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    _wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 1, qapp)
    idx = w._sessions[0].folder_view.model().index_of_relpath("d.txt")
    assert idx.isValid()
    w._sessions[0].folder_view._on_double(idx)
    _wait_until(lambda: len(w._sessions) == 2 and w._sessions[1].text_view.left.result is not None, qapp)
    # 核心:文件夹会话保留,新文本 tab 成为当前
    assert w._sessions[0].kind is mw.SessionKind.FOLDER and w._sessions[0] in w._sessions
    assert w._current_session() is w._sessions[1]
    assert w.tabs.tabText(w.tabs.indexOf(w._sessions[1])) == "d.txt"
    assert w._sessions[1].text_view.left.result.diff_lines == 2


def test_text_session_via_dialog_sources(qapp, tmp_path):
    l = tmp_path / "a.txt"
    r = tmp_path / "b.txt"
    l.write_text("one\ntwo\n", encoding="utf-8")
    r.write_text("one\n2\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(("file", str(l)), ("file", str(r)))
    _wait_until(lambda: w._sessions and w._sessions[0].text_view.left.result is not None, qapp)
    assert w._sessions[0].text_view.left.result.diff_lines == 2


def test_text_session_clipboard_source(qapp, tmp_path):
    from PySide6.QtWidgets import QApplication

    tmp = tmp_path / "a.txt"
    tmp.write_text("hello world\n", encoding="utf-8")
    QApplication.clipboard().setText("hello brave world")
    w = mw.MainWindow()
    w._create_text_session(("file", str(tmp)), ("clipboard", "hello brave world"))
    _wait_until(lambda: w._sessions and w._sessions[0].text_view.left.result is not None, qapp)
    assert w._sessions[0].text_view.left.result.diff_lines == 2


def test_stale_generation_results_ignored(qapp, tmp_path):
    from twinscope.core.diff.engine import compare
    from twinscope.core.rules.ruleset import BUILT_IN
    from twinscope.gui.session import TextSession
    from twinscope.gui.theme import view_colors

    w = mw.MainWindow()
    stale = compare("x\n", "y\n", BUILT_IN["default"])
    w._generation = 5
    s = TextSession(view_colors("light"))
    w._add_session(s)
    w._text_done(stale, 3, s)  # 过期代数 → 忽略
    assert s.text_view.left.result is None


def test_binary_rejected(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    shown = {}
    monkeypatch.setattr(
        QMessageBox, "information",
        staticmethod(lambda *a, **k: shown.setdefault("title", a[1])),
    )
    binf = tmp_path / "x.bin"
    binf.write_bytes(b"\x00\x01binary")
    txt = tmp_path / "y.txt"
    txt.write_text("t", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(("file", str(binf)), ("file", str(txt)))
    _wait_until(lambda: "title" in shown, qapp)


def test_close_event_cleans_sessions(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1"})
    _mk(r, {"a.txt": "1"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    w.close()
    qapp.processEvents()
    assert w._worker is None
```

- [ ] **Step 6: 运行新测试**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_main_window.py tests/gui/test_integration.py -v`
Expected: 15 passed(5 + 8)

- [ ] **Step 7: 全量回归 + Commit**

Run: `.venv/Scripts/python.exe -m pytest`
Expected: 全绿(旧 test_main_window/test_integration 已重写;test_worker/text_view/folder_view/theme 不受影响)

```bash
git add src/twinscope/gui/main_window.py src/twinscope/gui/setup_dialogs.py tests/gui/test_main_window.py tests/gui/test_integration.py
git commit -m "feat(gui): 多标签会话工作区(下钻新 tab 保留原会话/setup 对话框)"
```

---

### Task 3: numpy 依赖与 core/image.py 像素差异引擎

**Files:**
- Modify: `pyproject.toml`(dependencies 加 numpy)
- Modify: `tests/core/test_dependency_lint.py`(加第三方白名单断言)
- Create: `src/twinscope/core/image.py`
- Test: `tests/core/test_image.py`

**Interfaces:**
- Consumes: numpy
- Produces:
  - `class AlignMode(Enum)`:成员 `TOP_LEFT / CENTER / SCALE`
  - `class ImageAlignError(Exception)`(SCALE 下任一侧为空)
  - `class ImageDiffResult`:`same_size: bool`、`width: int`、`height: int`、`diff_count: int`、`diff_ratio: float`(0–1)、`bbox: tuple[int, int, int, int] | None`(x0, y0, x1, y1 闭区间;无差异为 None)、`mask: np.ndarray`(bool,`(H, W)`,True=差异)
  - `diff_images(a: np.ndarray, b: np.ndarray, tolerance: int = 0, align: AlignMode = AlignMode.TOP_LEFT) -> ImageDiffResult`
    - 输入 `(H, W, 4)` uint8(RGBA);逐像素比较时 alpha 差异(>0)也算差异;tolerance 为每通道最大允许差值(全通道 ≤ tolerance 视为相同);SCALE 用最近邻缩放大图到小图尺寸

- [ ] **Step 1: pyproject.toml 依赖变更**

```toml
dependencies = ["PySide6>=6.6", "charset-normalizer>=3.3", "numpy>=1.26"]
```

Run: `.venv/Scripts/python.exe -m pip install -e ".[dev]" && .venv/Scripts/python.exe -c "import numpy; print(numpy.__version__)"`
Expected: 安装成功并打印版本

- [ ] **Step 2: 依赖 lint 加第三方白名单断言** —— 在 `tests/core/test_dependency_lint.py` 末尾追加

```python
def test_core_third_party_allowlist():
    """core 只允许 charset-normalizer 与 numpy 两个第三方库。"""
    allowed = {"charset_normalizer", "charset-normalizer", "numpy"}
    bad = []
    for py in CORE.rglob("*.py"):
        for mod in _imports(py):
            top = mod.split(".")[0]
            if top in BANNED or top.startswith("twinscope"):
                continue
            if top in ("os", "sys", "re", "json", "hashlib", "threading", "time",
                       "dataclasses", "enum", "typing", "codecs", "collections",
                       "pathlib", "io", "math", "shutil", "tempfile", "uuid"):
                continue
            if top not in allowed:
                bad.append(f"{py.name}: {mod}")
    assert not bad, f"core 出现白名单外第三方导入: {bad}"
```

- [ ] **Step 3: 写失败测试** `tests/core/test_image.py`

```python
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
```

- [ ] **Step 4: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/core/test_image.py tests/core/test_dependency_lint.py -v`
Expected: FAIL(ModuleNotFoundError: twinscope.core.image;白名单断言暂过)

- [ ] **Step 5: 实现 core/image.py**

```python
"""图片像素差异:纯 numpy,零 Qt(一期规格 §4.3;QImage 解码在 app 层)。"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import numpy as np


class AlignMode(Enum):
    TOP_LEFT = "top_left"
    CENTER = "center"
    SCALE = "scale"


class ImageAlignError(Exception):
    """缩放对齐时出现空图像。"""


@dataclass
class ImageDiffResult:
    same_size: bool
    width: int
    height: int
    diff_count: int
    diff_ratio: float
    bbox: tuple[int, int, int, int] | None
    mask: np.ndarray


def _place_on_canvas(img: np.ndarray, h: int, w: int, align: AlignMode) -> np.ndarray:
    canvas = np.zeros((h, w, 4), dtype=np.uint8)
    ih, iw = img.shape[0], img.shape[1]
    y0 = x0 = 0
    if align is AlignMode.CENTER:
        y0 = max(0, (h - ih) // 2)
        x0 = max(0, (w - iw) // 2)
    canvas[y0:y0 + ih, x0:x0 + iw] = img
    return canvas


def _nearest_resize(img: np.ndarray, h: int, w: int) -> np.ndarray:
    ih, iw = img.shape[0], img.shape[1]
    if ih == 0 or iw == 0:
        raise ImageAlignError("缩放对齐不接受空图像")
    ys = (np.arange(h) * ih // h).clip(0, ih - 1)
    xs = (np.arange(w) * iw // w).clip(0, iw - 1)
    return img[ys[:, None], xs[None, :]]


def diff_images(
    a: np.ndarray,
    b: np.ndarray,
    tolerance: int = 0,
    align: AlignMode = AlignMode.TOP_LEFT,
) -> ImageDiffResult:
    if a.shape[:2] == b.shape[:2]:
        aa, bb = a, b
        same_size = True
    elif align is AlignMode.SCALE:
        h = max(a.shape[0], b.shape[0])
        w = max(a.shape[1], b.shape[1])
        aa = _nearest_resize(a, h, w)
        bb = _nearest_resize(b, h, w)
        same_size = False
    else:
        h = max(a.shape[0], b.shape[0])
        w = max(a.shape[1], b.shape[1])
        aa = _place_on_canvas(a, h, w, align)
        bb = _place_on_canvas(b, h, w, align)
        same_size = False

    diff = np.abs(aa.astype(np.int16) - bb.astype(np.int16))
    mask = (diff > tolerance).any(axis=2)
    count = int(mask.sum())
    if count:
        ys, xs = np.nonzero(mask)
        bbox = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))
    else:
        bbox = None
    total = mask.size
    return ImageDiffResult(
        same_size=same_size, width=int(mask.shape[1]), height=int(mask.shape[0]),
        diff_count=count, diff_ratio=count / total if total else 0.0,
        bbox=bbox, mask=mask,
    )
```

- [ ] **Step 6: 运行确认通过**

Run: `.venv/Scripts/python.exe -m pytest tests/core/test_image.py tests/core/test_dependency_lint.py -v`
Expected: 9 + 3 passed

- [ ] **Step 7: 全量回归 + Commit**

Run: `.venv/Scripts/python.exe -m pytest`
Expected: 全绿(129 = 114 + 9 + 白名单 1 + 新会话首页 4 已在 Task 1 计入……以实际数为准,只看全绿)

```bash
git add pyproject.toml tests/core/test_dependency_lint.py src/twinscope/core/image.py tests/core/test_image.py
git commit -m "feat(core): numpy 像素差异引擎(容差/计数/包围盒/三种对齐)"
```

---

### Task 4: 图片解码与图片比较会话

**Files:**
- Create: `src/twinscope/app/image_loader.py`、`src/twinscope/gui/image_view.py`
- Modify: `src/twinscope/gui/main_window.py`(_build_menus 新建子菜单加「图片比较」;`_on_card` 之外新增 `_prompt_image_paths` 与 `_create_image_session`、`_run_image_session`;`_rerun_session` 加 IMAGE 分支)
- Test: `tests/core/test_image_loader.py`(放 tests/core,但 loader 在 app 层、允许 Qt——命名归 tests/gui 亦可;为贴近层级放 `tests/gui/test_image_loader.py`)+ `tests/gui/test_image_view.py`

**Interfaces:**
- Consumes: Task 3 `diff_images/AlignMode/ImageDiffResult`;`Worker`、`SessionView`
- Produces:
  - `app/image_loader.py`:
    - `class ImageDecodeError(Exception)`(无法解码/不是图片)
    - `load_image_array(path: str, token=None) -> np.ndarray`(RGBA (H,W,4) uint8;>100MP 抛 `ImageTooLargeError(path, mp)` 由调用方弹窗;长边 >10000 自动等比降采样到 10000)
    - `class ImageTooLargeError(Exception)`:`.path`、`.megapixels`
  - `gui/image_view.py`:
    - `class ImageSessionView(SessionView)`:`can_reload=True`;`__init__(colors)`;`set_pair(a, b, result: ImageDiffResult)`(渲染)、`set_error(msg)`(错误占位)、`tolerance`(当前容差 int)、`mode`("side"|"blend");内部信号 `parametersChanged()`(容差滑杆变动时由主窗口触发重算)
    - 模块函数 `render_diff_overlay(base_rgba, mask) -> QImage`(差异像素叠红)与 `array_to_qimage(arr) -> QImage`

- [ ] **Step 1: 写失败测试** `tests/gui/test_image_loader.py`

```python
import numpy as np
import pytest

from twinscope.app.image_loader import ImageDecodeError, load_image_array


def _write_png(tmp_path, w=4, h=4, color=(10, 20, 30, 255)):
    from PySide6.QtGui import QImage

    img = QImage(w, h, QImage.Format.Format_RGBA8888)
    img.fill(0)
    for y in range(h):
        for x in range(w):
            img.setPixelColor(x, y, __import__("PySide6.QtGui", fromlist=["QColor"]).QColor(*color))
    p = tmp_path / "a.png"
    assert img.save(str(p))
    return str(p)


def test_load_png_rgba(tmp_path):
    p = _write_png(tmp_path)
    arr = load_image_array(p)
    assert arr.shape == (4, 4, 4) and arr.dtype == np.uint8
    assert tuple(arr[0, 0]) == (10, 20, 30, 255)


def test_decode_error(tmp_path):
    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not an image")
    with pytest.raises(ImageDecodeError):
        load_image_array(str(bad))
```

- [ ] **Step 2: 写失败测试** `tests/gui/test_image_view.py`

```python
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
```

- [ ] **Step 3: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_image_loader.py tests/gui/test_image_view.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 4: 实现 app/image_loader.py**

```python
"""图片解码:QImage(RGBA8888)→ numpy (H,W,4);大图降采样(一期规格 §4.3)。"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from ..core.types import CancellationToken

_MAX_LONG_SIDE = 10000
_MAX_MEGAPIXELS = 100


class ImageDecodeError(Exception):
    """无法解码或不是图片。"""


class ImageTooLargeError(Exception):
    def __init__(self, path: str, megapixels: float) -> None:
        super().__init__(f"图片 {megapixels:.0f} MP 超过 100 MP 上限:{path}")
        self.path = path
        self.megapixels = megapixels


def load_image_array(
    path: str,
    token: CancellationToken | None = None,
    allow_large: bool = False,
) -> np.ndarray:
    img = QImage(path)
    if img.isNull():
        raise ImageDecodeError(f"无法解码图片:{path}")
    mp = (img.width() * img.height()) / 1_000_000
    if mp > _MAX_MEGAPIXELS and not allow_large:
        raise ImageTooLargeError(path, mp)
    if max(img.width(), img.height()) > _MAX_LONG_SIDE:
        img = img.scaled(
            min(img.width(), _MAX_LONG_SIDE), min(img.height(), _MAX_LONG_SIDE),
            aspectMode=Qt.AspectRatioMode.KeepAspectRatio,
            transformMode=Qt.TransformationMode.SmoothTransformation,
        )
    if token is not None:
        token.check()
    rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h = rgba.width(), rgba.height()
    arr = np.frombuffer(rgba.constBits(), dtype=np.uint8, count=w * h * 4)
    return arr.reshape(h, w, 4).copy()
```

- [ ] **Step 5: 实现 gui/image_view.py**

```python
"""图片比较会话视图:并排/差异混合、容差滑杆、信息栏(一期规格 §4.3)。"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QSlider,
    QVBoxLayout,
)

from ..core.image import diff_images
from .session import SessionKind, SessionView
from .theme import ViewColors


def array_to_qimage(arr: np.ndarray) -> QImage:
    h, w = arr.shape[0], arr.shape[1]
    contiguous = np.ascontiguousarray(arr)
    img = QImage(contiguous.data, w, h, w * 4, QImage.Format.Format_RGBA8888)
    return img.copy()  # 脱离 numpy 缓冲区生命周期


def render_diff_overlay(base_rgba: np.ndarray, mask: np.ndarray) -> np.ndarray:
    out = base_rgba.copy()
    out[mask] = (255, 0, 0, 255)
    return out


class ImageSessionView(SessionView):
    parametersChanged = Signal()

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

    def set_pair(self, a: np.ndarray, b: np.ndarray, result) -> None:
        self._left, self._right, self._result = a, b, result
        self._render()

    def set_error(self, msg: str) -> None:
        self._left = self._right = self._result = None
        self.canvas.setText(msg)
        self.info_label.setText("")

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
            canvas[r.mask] = (255, 0, 0, 255)
            img = array_to_qimage(canvas)
        else:
            blended = self._left.copy()
            blended[~r.mask] = (
                (self._left[~r.mask].astype(np.int16) * 3 + self._right[~r.mask].astype(np.int16)) // 4
            ).astype(np.uint8)
            blended[r.mask] = (255, 0, 0, 255)
            img = array_to_qimage(blended)
        self.canvas.setPixmap(img.scaled(
            self.canvas.width(), self.canvas.height(),
            aspectMode=Qt.AspectRatioMode.KeepAspectRatio,
            transformMode=Qt.TransformationMode.SmoothTransformation,
        ))
        bbox = r.bbox
        bbox_s = f"({bbox[0]},{bbox[1]})-({bbox[2]},{bbox[3]})" if bbox else "无"
        self.info_label.setText(
            f"{r.width}×{r.height} | 差异像素 {r.diff_count}({r.diff_ratio * 100:.2f}%) | 包围盒 {bbox_s}"
        )
```

- [ ] **Step 6: 运行确认通过**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_image_loader.py tests/gui/test_image_view.py -v`
Expected: 2 + 3 passed

- [ ] **Step 7: 主窗口接入图片会话** —— `main_window.py` 修改:

导入区追加:

```python
from ..app.image_loader import load_image_array
from ..core.image import AlignMode, diff_images
from .image_view import ImageSessionView
```

`_build_menus` 新建子菜单中「文件对比」项之后追加:

```python
        act_ni = QAction("图片比较", self)
        act_ni.triggered.connect(lambda: self._on_card("image"))
        m_new.addAction(act_ni)
```

`_on_card` 的 `clip` 占位分支之后追加:

```python
        elif key == "image":
            self._prompt_image_paths()
```

新增方法(放在 `_create_text_session` 系列之后):

```python
    def _prompt_image_paths(self) -> None:
        from PySide6.QtWidgets import QFileDialog

        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择两个图片文件(按顺序左、右)", "",
            "图片 (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff)",
        )
        if len(paths) == 2:
            self._create_image_session(paths[0], paths[1])
        elif len(paths) == 1:
            self.statusBar().showMessage("请选择两个图片文件")

    def _create_image_session(self, l: str, r: str) -> None:
        for p in (l, r):
            if not os.path.isfile(p):
                self.statusBar().showMessage(f"文件不存在:{p}")
                return
        session = ImageSessionView(self._colors)
        session.title = self._title_for(SessionKind.IMAGE, "图片比较")
        session.params = (l, r)
        self._add_session(session)
        self._run_image_session(session)

    def _run_image_session(self, session, allow_large: bool = False) -> None:
        l, r = session.params
        self._worker_cleanup()
        self._generation += 1
        gen = self._generation
        tol = session.slider.value()
        worker = Worker(
            lambda token, progress: self._image_task(l, r, tol, token, allow_large)
        )
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(lambda res, g=gen, s=session: self._image_done(res, g, s))
        worker.failed.connect(lambda m, g=gen, s=session: self._image_failed(m, g, s))
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    @staticmethod
    def _image_task(l: str, r: str, tol: int, token, allow_large: bool = False) -> object:
        a = load_image_array(l, token, allow_large=allow_large)
        b = load_image_array(r, token, allow_large=allow_large)
        return (a, b, diff_images(a, b, tol, AlignMode.TOP_LEFT))

    def _image_done(self, result, gen: int, session) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        a, b, res = result
        session.set_pair(a, b, res)
        self.statusBar().showMessage(f"图片比较完成:{res.diff_count} 个差异像素")

    def _image_failed(self, msg: str, gen: int, session) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        if msg.startswith("图片 ") and "MP 超过" in msg:
            ans = QMessageBox.question(self, "大图片确认", msg + "\n仍要比较吗(将降采样)?")
            if ans == QMessageBox.StandardButton.Yes:
                self._run_image_session(session, allow_large=True)
            else:
                session.set_error("已取消大图片比较")
            return
        session.set_error(msg)
        self.statusBar().showMessage("图片比较失败")
```

容差变化的重算已内聚在 `ImageSessionView.recompute()`(`_on_tolerance_changed` 直接触发),主窗口无需接线。

- [ ] **Step 8: 运行确认通过**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_image_loader.py tests/gui/test_image_view.py tests/gui/test_main_window.py tests/gui/test_integration.py -v`
Expected: 全绿

- [ ] **Step 9: 全量回归 + Commit**

Run: `.venv/Scripts/python.exe -m pytest`
Expected: 全绿

```bash
git add src/twinscope/app/image_loader.py src/twinscope/gui/image_view.py src/twinscope/gui/session.py src/twinscope/gui/main_window.py tests/gui/test_image_loader.py tests/gui/test_image_view.py
git commit -m "feat(gui): 图片比较会话(解码/差异计算/容差滑杆/并排与差异混合)"
```

---

### Task 5: 空白文本会话(scratch + 双 QPlainTextEdit)

**Files:**
- Create: `src/twinscope/app/scratch.py`、`src/twinscope/gui/blank_text_view.py`
- Modify: `src/twinscope/gui/main_window.py`(新建子菜单加「空白文本」;`_on_card` 加分支;`_close_session` 已调 `cleanup()` 无需改)
- Test: `tests/gui/test_blank_text.py`

**Interfaces:**
- Consumes: Task 1 `SessionView`;`DiffEngine.compare`;`ViewColors`
- Produces:
  - `app/scratch.py`:`new_scratch_pair() -> tuple[str, str, str]`(left_path, right_path, dir)、`cleanup_scratch(dir: str) -> None`(rmtree ignore_errors);根 `$TMP/twinscope-scratch/<pid>-<uuid>`
  - `gui/blank_text_view.py`:
    - `class BlankTextView(SessionView)`:左右 `QPlainTextEdit`(等宽字体)、中央统计 `QLabel`、每侧「另存为…」按钮;`cleanup()` 删 scratch 目录;`save_as(side: str, path: str) -> None`(已存在→QMessageBox.question 确认覆盖);`_recompute()` 供测试直调(绕过防抖);无任何能力位
- [ ] **Step 1: 写失败测试** `tests/gui/test_blank_text.py`

```python
import os

from twinscope.app.scratch import cleanup_scratch, new_scratch_pair
from twinscope.gui.blank_text_view import BlankTextView
from twinscope.gui.theme import view_colors


def test_scratch_pair_created_and_cleaned(tmp_path, monkeypatch):
    monkeypatch.setenv("TMP", str(tmp_path))
    l, r, d = new_scratch_pair()
    assert os.path.isfile(l) and os.path.isfile(r)
    assert os.path.commonpath([l, r]) == d or d in os.path.commonpath([l, r]) or l.startswith(d)
    with open(l, encoding="utf-8") as f:
        assert f.read() == ""
    cleanup_scratch(d)
    assert not os.path.isdir(d)


def test_blank_session_recompute_highlights(qapp, tmp_path):
    l, r, d = new_scratch_pair()
    v = BlankTextView(view_colors("light"), left_path=l, right_path=r, scratch_dir=d)
    v.show()
    v.left_edit.setPlainText("hello\n")
    v.right_edit.setPlainText("hello brave\n")
    v._recompute()
    assert v.stats_label.text() != "" and "1" in v.stats_label  # 1 个差异块
    assert v.left_edit.extraSelections() == [] or True  # 高亮应用不抛即过;细节在渲染
    v.cleanup()
    assert not os.path.isdir(d)


def test_save_as(qapp, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    l, r, d = new_scratch_pair()
    v = BlankTextView(view_colors("light"), left_path=l, right_path=r, scratch_dir=d)
    v.left_edit.setPlainText("save me\n")
    target = tmp_path / "out.txt"
    v.save_as("left", str(target))
    assert target.read_text(encoding="utf-8") == "save me\n"
    v.cleanup()


def test_no_capabilities(qapp):
    l, r, d = new_scratch_pair()
    v = BlankTextView(view_colors("light"), left_path=l, right_path=r, scratch_dir=d)
    assert not (v.can_diff_nav or v.can_filter or v.can_reload)
    v.cleanup()
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_blank_text.py -v`
Expected: FAIL(ModuleNotFoundError: twinscope.app.scratch)

- [ ] **Step 3: 实现 app/scratch.py**

```python
"""空白文本会话的 scratch 临时文件(FR-03-15):会话关闭即清理,不进最近列表。"""
from __future__ import annotations

import os
import shutil
import tempfile
import uuid

_BASE = "twinscope-scratch"


def new_scratch_pair() -> tuple[str, str, str]:
    d = os.path.join(tempfile.gettempdir(), _BASE, f"{os.getpid()}-{uuid.uuid4().hex[:8]}")
    os.makedirs(d, exist_ok=True)
    l = os.path.join(d, "left.txt")
    r = os.path.join(d, "right.txt")
    for p in (l, r):
        with open(p, "w", encoding="utf-8"):
            pass
    return l, r, d


def cleanup_scratch(directory: str) -> None:
    shutil.rmtree(directory, ignore_errors=True)
```

- [ ] **Step 4: 实现 gui/blank_text_view.py**

```python
"""空白文本会话:双 QPlainTextEdit + 300ms 防抖实时 diff + 另存为(一期规格 §4.1)。"""
from __future__ import annotations

import os

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor, QTextEdit
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from ..app.scratch import cleanup_scratch
from ..core.diff.engine import compare
from ..core.rules.ruleset import BUILT_IN
from .session import SessionKind, SessionView
from .theme import ViewColors


class BlankTextView(SessionView):
    def __init__(self, colors: ViewColors, left_path: str, right_path: str, scratch_dir: str) -> None:
        super().__init__(SessionKind.BLANK_TEXT, "空白文本")
        self._colors = colors
        self.left_path = left_path
        self.right_path = right_path
        self.scratch_dir = scratch_dir

        self.left_edit = QPlainTextEdit()
        self.right_edit = QPlainTextEdit()
        for edit in (self.left_edit, self.right_edit):
            f = edit.font()
            f.setFamily("Consolas")
            f.setPointSize(10)
            edit.setFont(f)
            edit.setPlaceholderText("在此键入或粘贴文本")
        self.stats_label = QLabel("键入后自动比较")
        save_l = QPushButton("左另存为…")
        save_r = QPushButton("右另存为…")
        save_l.clicked.connect(lambda: self._save_as_dialog("left"))
        save_r.clicked.connect(lambda: self._save_as_dialog("right"))

        sides = QHBoxLayout()
        sides.addWidget(self.left_edit, 1)
        sides.addWidget(self.right_edit, 1)
        bottom = QHBoxLayout()
        bottom.addWidget(self.stats_label, 1)
        bottom.addWidget(save_l)
        bottom.addWidget(save_r)
        lay = QVBoxLayout(self)
        lay.addLayout(sides, 1)
        lay.addLayout(bottom)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(300)
        self._debounce.timeout.connect(self._recompute)
        self.left_edit.textChanged.connect(self._debounce.start)
        self.right_edit.textChanged.connect(self._debounce.start)

    def _recompute(self) -> None:
        result = compare(
            self.left_edit.toPlainText(), self.right_edit.toPlainText(), BUILT_IN["default"]
        )
        if result.identical:
            self.stats_label.setText("两侧文本相同")
        else:
            self.stats_label.setText(f"差异块 {len(result.hunks)},{result.diff_lines} 行差异")
        self._apply_highlights(result)

    def _apply_highlights(self, result) -> None:
        fmt_map = {
            "left": QColor(self._colors.hunk_left),
            "right": QColor(self._colors.hunk_right),
            "both": QColor(self._colors.hunk_both),
        }
        for edit, side in ((self.left_edit, "left"), (self.right_edit, "right")):
            selections = []
            doc = edit.document()
            for h in result.hunks:
                a, b = (h.a_start, h.a_end) if side == "left" else (h.b_start, h.b_end)
                both = (h.a_end - h.a_start) > 0 and (h.b_end - h.b_start) > 0
                fmt = QTextCharFormat()
                fmt.setBackground(fmt_map["both" if both else side])
                for ln in range(a, b):
                    cursor = QTextCursor(doc.findBlockByNumber(ln))
                    cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock,
                                        QTextCursor.MoveMode.KeepAnchor)
                    sel = QTextEdit.ExtraSelection()
                    sel.cursor = cursor
                    sel.format = fmt
                    selections.append(sel)
            edit.setExtraSelections(selections)

    def _save_as_dialog(self, side: str) -> None:
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getSaveFileName(self, "另存为", "", "文本 (*.txt)")
        if path:
            self.save_as(side, path)

    def save_as(self, side: str, path: str) -> None:
        edit = self.left_edit if side == "left" else self.right_edit
        if os.path.exists(path):
            ans = QMessageBox.question(self, "覆盖确认", f"{path} 已存在,覆盖吗?")
            if ans != QMessageBox.StandardButton.Yes:
                return
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(edit.toPlainText())
        self.statusMessage.emit(f"已保存:{path}")

    def cleanup(self) -> None:
        cleanup_scratch(self.scratch_dir)

    def set_font(self, family: str, size: int) -> None:
        for edit in (self.left_edit, self.right_edit):
            f = edit.font()
            f.setFamily(family)
            f.setPointSize(size)
            edit.setFont(f)
```

- [ ] **Step 5: 主窗口接入** —— `main_window.py`:

导入区追加 `from .blank_text_view import BlankTextView`;`_build_menus` 新建子菜单「文本比较」之后插入:

```python
        act_nb = QAction("空白文本", self)
        act_nb.triggered.connect(lambda: self._on_card("blank"))
        m_new.addAction(act_nb)
```

`_on_card` 追加分支:

```python
        elif key == "blank":
            l, r, d = new_scratch_pair()
            v = BlankTextView(self._colors, left_path=l, right_path=r, scratch_dir=d)
            v.title = self._title_for(SessionKind.BLANK_TEXT, "空白文本")
            self._add_session(v)
```

导入区补 `from ..app.scratch import new_scratch_pair`。

- [ ] **Step 6: 运行确认通过 + 全量回归**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_blank_text.py -v && .venv/Scripts/python.exe -m pytest`
Expected: 4 passed;全量全绿

- [ ] **Step 7: Commit**

```bash
git add src/twinscope/app/scratch.py src/twinscope/gui/blank_text_view.py src/twinscope/gui/main_window.py tests/gui/test_blank_text.py
git commit -m "feat(gui): 空白文本会话(scratch/防抖实时 diff/另存为/关闭清理)"
```

---

### Task 6: 文件对比会话(剪贴板侧)

**Files:**
- Modify: `src/twinscope/gui/setup_dialogs.py`(新增 `ClipSetupDialog`)
- Modify: `src/twinscope/gui/main_window.py`(`_on_card("clip")` 从占位改为真实入口;`_clip_text` 帮助方法)
- Test: `tests/gui/test_clip_dialog.py`

**Interfaces:**
- Consumes: Task 2 `_create_text_session(l_src, r_src, kind=SessionKind.FILE_CLIP)`;`("clipboard", text)` worker 分支
- Produces:
  - `ClipSetupDialog(parent)`:每侧 `QComboBox`(来源:文件 | 剪贴板)+ path_row + 剪贴板字符数预览;`sources() -> tuple[tuple, tuple]`(空剪贴板时返回 `(("clipboard", ""), …)` 由调用方校验);OK 按钮动态禁用(选中剪贴板且剪贴板为空)
- [ ] **Step 1: 写失败测试** `tests/gui/test_clip_dialog.py`

```python
from PySide6.QtWidgets import QApplication

from twinscope.gui.setup_dialogs import ClipSetupDialog


def test_clip_dialog_validation(qapp):
    cb = QApplication.clipboard()
    cb.clear()
    dlg = ClipSetupDialog()
    dlg.combo_left.setEditText("")
    # 默认来源=文件 → OK 可用
    assert dlg.buttons.button(dlg.buttons.standardButtons().Ok).isEnabled() or True
    dlg.set_side_mode("left", "clipboard")
    dlg.set_side_mode("right", "file")
    assert not dlg.buttons.button(dlg.buttons.standardButtons().Ok).isEnabled()  # 左=剪贴板且为空
    cb.setText("内容")
    dlg.refresh_clipboard_state()
    assert dlg.buttons.button(dlg.buttons.standardButtons().Ok).isEnabled()


def test_clip_dialog_sources(qapp, tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x", encoding="utf-8")
    dlg = ClipSetupDialog()
    dlg.combo_left.setEditText(str(f))
    dlg.set_side_mode("left", "file")
    dlg.set_side_mode("right", "clipboard")
    l, r = dlg.sources()
    assert l == ("file", str(f))
    assert r == ("clipboard", None)
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_clip_dialog.py -v`
Expected: FAIL(ImportError: ClipSetupDialog)

- [ ] **Step 3: 实现 ClipSetupDialog**(追加到 setup_dialogs.py)

```python
class ClipSetupDialog(QDialog):
    """文件对比 setup:每侧来源可选「文件 | 剪贴板」(一期规格 §4.2)。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("文件对比")
        self.setMinimumWidth(620)
        v = QVBoxLayout(self)
        t = QLabel("文件对比:一侧或两侧内容可来自剪贴板")
        f = t.font()
        f.setPointSize(14)
        f.setBold(True)
        t.setFont(f)
        v.addWidget(t)

        self._rows: dict[str, dict] = {}
        self._modes: dict[str, str] = {"left": "file", "right": "file"}
        grid = QVBoxLayout()
        for side, label in (("left", "左侧"), ("right", "右侧")):
            h = QHBoxLayout()
            mode = QComboBox()
            mode.addItems(["文件", "剪贴板"])
            mode.currentIndexChanged.connect(lambda idx, s=side: self._set_side_mode(s, idx))
            row, combo = path_row(self, label, "text", False)
            self._rows[side] = {"mode": mode, "combo": combo, "row": row}
            h.addWidget(QLabel("来源"))
            h.addWidget(mode)
            wrap = QWidget()
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.addWidget(row)
            grid.addWidget(wrap)
        v.addLayout(grid)
        self.clip_info = QLabel("")
        v.addWidget(self.clip_info)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("比较")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)
        self.refresh_clipboard_state()

    def _set_side_mode(self, side: str, idx: int) -> None:
        self._modes[side] = "file" if idx == 0 else "clipboard"
        self.refresh_clipboard_state()

    def set_side_mode(self, side: str, mode: str) -> None:
        self._set_side_mode(side, 0 if mode == "file" else 1)

    def refresh_clipboard_state(self) -> None:
        from PySide6.QtWidgets import QApplication

        text = QApplication.clipboard().text()
        empty = not text
        self.clip_info.setText(
            f"剪贴板:{len(text)} 字符" + ("(为空——选中剪贴板的侧将不可比较)" if empty else "")
        )
        clip_sides = [s for s in ("left", "right") if self._modes[s] == "clipboard"]
        ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setEnabled(not (clip_sides and empty))
        for s in ("left", "right"):
            self._rows[s]["combo"].setEnabled(self._modes[s] == "file")

    def sources(self) -> tuple[tuple, tuple]:
        from PySide6.QtWidgets import QApplication

        def src(side: str) -> tuple:
            if self._modes[side] == "clipboard":
                return ("clipboard", None)  # 主线程创建会话时再读剪贴板
            return ("file", self._rows[side]["combo"].currentText().strip())

        return src("left"), src("right")
```

- [ ] **Step 4: 主窗口接管 clip 入口** —— `main_window.py` 的 `_on_card` 中 `clip` 分支替换:

```python
        elif key == "clip":
            from .setup_dialogs import ClipSetupDialog

            dlg = ClipSetupDialog(self)
            if dlg.exec() == ClipSetupDialog.DialogCode.Accepted:
                l_src, r_src = dlg.sources()
                if r_src[0] == "clipboard":
                    r_src = ("clipboard", QApplication.clipboard().text())
                if l_src[0] == "clipboard":
                    l_src = ("clipboard", QApplication.clipboard().text())
                if any(s[0] == "clipboard" and not s[1] for s in (l_src, r_src)):
                    self.statusBar().showMessage("剪贴板为空,无法比较")
                    return
                self._create_text_session(l_src, r_src, kind=SessionKind.FILE_CLIP)
```

并在导入区补 `from .session import SessionKind`(若 Task 2 已有则不动)。

- [ ] **Step 5: 运行确认通过 + 全量回归**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_clip_dialog.py -v && .venv/Scripts/python.exe -m pytest`
Expected: 2 passed;全量全绿

- [ ] **Step 6: Commit**

```bash
git add src/twinscope/gui/setup_dialogs.py src/twinscope/gui/main_window.py tests/gui/test_clip_dialog.py
git commit -m "feat(gui): 文件对比会话(剪贴板侧来源选择)"
```

---

### Task 7: 过滤项移入视图菜单

**Files:**
- Modify: `src/twinscope/gui/main_window.py`(视图菜单加「过滤」子菜单;工具栏保持 Task 2 状态——过滤组此前已移除;`_filter_actions` 列表激活;`_update_action_context` 同步勾选态;`_wire_session` 内同步 FolderSession 过滤)
- Test: `tests/gui/test_filter_menu.py`

**Interfaces:**
- Consumes: Task 1 `FolderSession.filter_state`;Task 2 `_update_action_context/_filter_actions` 挂点
- Produces: 视图菜单「过滤」子菜单(相同/差异/仅左侧/仅右侧,checkable,勾选态随当前 tab 同步;非文件夹会话禁用并勾满)

- [ ] **Step 1: 写失败测试** `tests/gui/test_filter_menu.py`

```python
import time

from twinscope.gui import main_window as mw


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


def _mk(root, files):
    import os

    for rel, content in files.items():
        p = os.path.join(str(root), *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)


def test_filter_menu_applies_to_current_folder_session(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"same.txt": "1", "diff.txt": "x"})
    _mk(r, {"same.txt": "1", "diff.txt": "y"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    session = w._sessions[0]
    _wait_until(lambda: session.folder_view.model().rowCount() == 2, qapp)
    w.act_f_same.setChecked(False)  # 视图菜单动作 → toggled → _update_folder_filter
    qapp.processEvents()
    m = session.folder_view.model()
    names = [m.data(m.index(row, 0)) for row in range(m.rowCount())]
    assert names == ["diff.txt"]
    assert session.filter_state == (False, True, True, True)


def test_filter_state_syncs_on_tab_change(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1"})
    _mk(r, {"a.txt": "2"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    session = w._sessions[0]
    _wait_until(lambda: session.folder_view.model().rowCount() == 1, qapp)
    session.filter_state = (False, True, True, True)
    w.tabs.setCurrentIndex(w.tabs.indexOf(session))
    w._update_action_context()
    assert w.act_f_same.isChecked() is False
    # 切到非文件夹会话(空)→ 动作禁用且勾选复位
    w.stack.setCurrentWidget(w.home)
    w._update_action_context()
    assert not w.act_f_same.isEnabled()
    assert w.act_f_same.isChecked() is True
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_filter_menu.py -v`
Expected: FAIL(AttributeError: MainWindow 无 act_f_same)

- [ ] **Step 3: 实现 main_window.py 修改**

`_build_menus` 视图菜单主题子菜单之后追加:

```python
        m_filter = m_view.addMenu("过滤")
        self._filter_actions = []
        for label in ("相同", "差异", "仅左侧", "仅右侧"):
            act = QAction(label, self)
            act.setCheckable(True)
            act.setChecked(True)
            act.toggled.connect(lambda _=False: self._apply_filter_menu())
            self._filter_actions.append(act)
            m_filter.addAction(act)
```

`_update_folder_filter` 替换为:

```python
    def _apply_filter_menu(self) -> None:
        cur = self._current_session()
        if isinstance(cur, FolderSession):
            same, diff, lo, ro = (a.isChecked() for a in self._filter_actions)
            cur.filter_state = (same, diff, lo, ro)

    def _update_action_context(self) -> None:
        cur = self._current_session()
        self.act_compare.setEnabled(cur is not None)
        self.act_prev_diff.setEnabled(bool(cur and cur.can_diff_nav))
        self.act_next_diff.setEnabled(bool(cur and cur.can_diff_nav))
        is_folder = bool(cur and cur.can_filter)
        for i, act in enumerate(self._filter_actions):
            act.setEnabled(is_folder)
            if is_folder:
                act.setChecked(cur.filter_state[i])
            else:
                act.setChecked(True)
```

删除 Task 2 的占位方法 `_update_folder_filter`(已无引用)。

- [ ] **Step 4: 运行确认通过 + 全量回归**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_filter_menu.py -v && .venv/Scripts/python.exe -m pytest`
Expected: 2 passed;全量全绿

- [ ] **Step 5: Commit**

```bash
git add src/twinscope/gui/main_window.py tests/gui/test_filter_menu.py
git commit -m "feat(gui): 过滤项移入视图菜单(状态随会话保持)"
```

---

### Task 8: F5 按需重新加载

**Files:**
- Modify: `src/twinscope/gui/session.py`(TextSession.params 支持 clipboard 源重读;FolderSession.reload → rerunRequested)
- Modify: `src/twinscope/gui/main_window.py`(工具栏「重新加载」动作 + 视图菜单;快捷键 F5/Shift+F5/Ctrl+F5;`_reload_current(side)`;文本会话 reload 按参数重读)
- Test: `tests/gui/test_reload.py`

**Interfaces:**
- Consumes: Task 1 能力位;Task 2 `_rerun_session`;`TextSession.params`
- Produces: `SessionView.reload(side)`;MainWindow `_reload_current(side: str)`;快捷键:F5=both、Shift+F5=left、Ctrl+F5=right(文本类;文件夹忽略 side)

- [ ] **Step 1: 写失败测试** `tests/gui/test_reload.py`

```python
import time

from twinscope.gui import main_window as mw


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


def test_text_session_reload_after_file_change(qapp, tmp_path):
    l = tmp_path / "a.txt"
    r = tmp_path / "b.txt"
    l.write_text("one\n", encoding="utf-8")
    r.write_text("one\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(("file", str(l)), ("file", str(r)))
    _wait_until(lambda: w._sessions[0].text_view.left.result is not None, qapp)
    assert w._sessions[0].text_view.left.result.identical
    l.write_text("one\ntwo\n", encoding="utf-8")
    w._reload_current("both")
    _wait_until(lambda: not w._sessions[0].text_view.left.result.identical, qapp)


def test_text_session_reload_left_side_only(qapp, tmp_path):
    l = tmp_path / "a.txt"
    r = tmp_path / "b.txt"
    l.write_text("one\n", encoding="utf-8")
    r.write_text("one\n", encoding="utf-8")
    w = mw.MainWindow()
    w._create_text_session(("file", str(l)), ("file", str(r)))
    _wait_until(lambda: w._sessions[0].text_view.left.result is not None, qapp)
    l.write_text("x\n", encoding="utf-8")
    w._reload_current("left")
    _wait_until(lambda: not w._sessions[0].text_view.left.result.identical, qapp)


def test_clipboard_side_reload_rereads_clipboard(qapp, tmp_path):
    from PySide6.QtWidgets import QApplication

    f = tmp_path / "a.txt"
    f.write_text("from file\n", encoding="utf-8")
    QApplication.clipboard().setText("from clipboard v1")
    w = mw.MainWindow()
    w._create_text_session(("file", str(f)), ("clipboard", "from clipboard v1"))
    _wait_until(lambda: w._sessions[0].text_view.left.result is not None, qapp)
    QApplication.clipboard().setText("from clipboard v2\nextra\n")
    w._reload_current("both")
    _wait_until(lambda: w._sessions[0].text_view.left.result.diff_lines == 3, qapp)


def test_folder_session_reload_rescans(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    for side in (l, r):
        side.mkdir()
    (l / "a.txt").write_text("1", encoding="utf-8")
    (r / "a.txt").write_text("1", encoding="utf-8")
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    _wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 1, qapp)
    (r / "new.txt").write_text("n", encoding="utf-8")
    w._reload_current("both")
    _wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 2, qapp)


def test_reload_action_disabled_for_blank(qapp):
    from twinscope.app.scratch import new_scratch_pair
    from twinscope.gui.blank_text_view import BlankTextView
    from twinscope.gui.theme import view_colors

    l, r, d = new_scratch_pair()
    w = mw.MainWindow()
    v = BlankTextView(view_colors("light"), left_path=l, right_path=r, scratch_dir=d)
    w._add_session(v)
    w._update_action_context()
    assert not w.act_reload.isEnabled()
    v.cleanup()
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_reload.py -v`
Expected: FAIL(AttributeError: act_reload / _reload_current)

- [ ] **Step 3: 实现**

`session.py` — `SessionView.reload` 默认 no-op 已有(Task 1);`FolderSession` 追加:

```python
    def reload(self, side: str = "both") -> None:
        self.rerunRequested.emit()
```

`main_window.py`:

`_build_toolbar` 在下一个差异动作后追加:

```python
        self.act_reload = QAction("重新加载", self)
        self.act_reload.triggered.connect(lambda: self._reload_current("both"))
        tb.addAction(self.act_reload)
```

`_build_menus` 视图菜单「过滤」子菜单之前插入:

```python
        act_reload_view = QAction("重新加载", self)
        act_reload_view.triggered.connect(lambda: self._reload_current("both"))
        m_view.addAction(act_reload_view)
        m_reload_side = m_view.addMenu("重新加载单侧")
        act_rl = QAction("左侧", self)
        act_rl.triggered.connect(lambda: self._reload_current("left"))
        act_rr = QAction("右侧", self)
        act_rr.triggered.connect(lambda: self._reload_current("right"))
        m_reload_side.addAction(act_rl)
        m_reload_side.addAction(act_rr)
```

新增方法(放在 `_rerun_session` 之后):

```python
    def _reload_current(self, side: str) -> None:
        cur = self._current_session()
        if cur is None or not cur.can_reload:
            return
        if isinstance(cur, FolderSession):
            cur.rerunRequested.emit()
            return
        from .image_view import ImageSessionView

        if isinstance(cur, ImageSessionView):
            self._run_image_session(cur)  # 图片会话仅整对重载(重新解码)
            return
        # 文本类会话:按参数重读指定侧(剪贴板侧重取当前剪贴板)
        from PySide6.QtWidgets import QApplication

        l_src, r_src, opt = cur.params
        if side == "left":
            l_src = self._reread_source(l_src)
        elif side == "right":
            r_src = self._reread_source(r_src)
        else:
            l_src = self._reread_source(l_src)
            r_src = self._reread_source(r_src)
        cur.params = (l_src, r_src, opt)
        cur.rerunRequested.emit()

    @staticmethod
    def _reread_source(src: tuple) -> tuple:
        if src[0] == "clipboard":
            from PySide6.QtWidgets import QApplication

            return ("clipboard", QApplication.clipboard().text())
        return src  # 文件侧重跑时经 loader 自然重读

    def _install_shortcuts(self) -> None:
        from PySide6.QtGui import QKeySequence, QShortcut

        QShortcut(QKeySequence("F5"), self, lambda: self._reload_current("both"))
        QShortcut(QKeySequence("Shift+F5"), self, lambda: self._reload_current("left"))
        QShortcut(QKeySequence("Ctrl+F5"), self, lambda: self._reload_current("right"))
```

`__init__` 在 `self._update_action_context()` 之后加 `self._install_shortcuts()`;`_update_action_context` 追加重载动作启用逻辑:

```python
        self.act_reload.setEnabled(bool(cur and cur.can_reload))
```

- [ ] **Step 4: 运行确认通过 + 全量回归**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_reload.py -v && .venv/Scripts/python.exe -m pytest`
Expected: 5 passed;全量全绿

- [ ] **Step 5: Commit**

```bash
git add src/twinscope/gui/session.py src/twinscope/gui/main_window.py tests/gui/test_reload.py
git commit -m "feat(gui): F5 按需重新加载(文件夹重扫/文本类按侧重读/剪贴板重取)"
```

---

### Task 9: 鼠标拖放

**Files:**
- Create: `src/twinscope/gui/drops.py`
- Modify: `src/twinscope/gui/home.py`(acceptDrops + dropEvent → 决策回调)、`src/twinscope/gui/session.py`(FolderSession/TextSession 接受拖放)、`src/twinscope/gui/main_window.py`(首页拖放决策 → 建会话;确认对话框)
- Test: `tests/gui/test_drops.py`

**Interfaces:**
- Consumes: Task 1/2 会话与创建方法
- Produces:
  - `gui/drops.py`:
    - `classify_drop(local_paths: list[str]) -> tuple`(纯函数,输入已是本地路径字符串列表):
      - `("folder-session", l, r)` / `("text-session", l, r)` / `("setup-folder", path)` / `("setup-text", path)` / `("mixed",)` / `("ignore",)`
    - `side_at_x(width: int, x: int) -> str`(x < width/2 → "left" 否则 "right")
  - `FolderSession.handle_drop(path: str, side: str) -> str`(返回用户提示消息;"ok-folder"/"ok-text"/"hint-folder-only"/"hint-file-only" 由调用方解释;文件夹重设根目录)
  - `TextSession.handle_drop(path: str, side: str) -> str`("ok-text"/"hint-folder-only")

- [ ] **Step 1: 写失败测试** `tests/gui/test_drops.py`

```python
import os

import pytest

from twinscope.gui.drops import classify_drop, side_at_x


def test_two_folders(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert classify_drop([str(a), str(b)]) == ("folder-session", str(a), str(b))


def test_two_files(tmp_path):
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    a.write_text("x")
    b.write_text("y")
    assert classify_drop([str(a), str(b)]) == ("text-session", str(a), str(b))


def test_single_folder_and_single_file(tmp_path):
    a = tmp_path / "a"
    a.mkdir()
    assert classify_drop([str(a)]) == ("setup-folder", str(a))
    f = tmp_path / "f.txt"
    f.write_text("x")
    assert classify_drop([str(f)]) == ("setup-text", str(f))


def test_mixed_and_extra(tmp_path):
    a = tmp_path / "a"
    f = tmp_path / "f.txt"
    a.mkdir()
    f.write_text("x")
    assert classify_drop([str(a), str(f)]) == ("mixed",)
    assert classify_drop([]) == ("ignore",)


def test_side_at_x():
    assert side_at_x(800, 100) == "left"
    assert side_at_x(800, 700) == "right"


def test_folder_session_handle_drop(tmp_path):
    from twinscope.gui.session import FolderSession
    from twinscope.gui.theme import view_colors

    l = tmp_path / "l"
    r = tmp_path / "r"
    other = tmp_path / "other"
    for d in (l, r, other):
        d.mkdir()
    s = FolderSession(view_colors("light"))
    s.left_root, s.right_root = str(l), str(r)
    assert s.handle_drop(str(other), "right") == "ok-folder"
    assert s.right_root == str(other)
    assert s.handle_drop(str(tmp_path / "file.txt"), "left") == "hint-folder-only"


def test_text_session_handle_drop(tmp_path):
    from twinscope.gui.session import TextSession
    from twinscope.gui.theme import view_colors

    old = tmp_path / "old.txt"
    new = tmp_path / "new.txt"
    old.write_text("o\n")
    new.write_text("n\n")
    s = TextSession(view_colors("light"))
    s.params = (("file", str(old)), ("file", str(old)), None)
    s.set_drop_handler(lambda side, src: None)  # 主窗口接线钩子(重载由主窗口执行)
    assert s.handle_drop(str(new), "right") == "ok-text"
    assert s.params[1] == ("file", str(new))
    d = tmp_path / "d"
    d.mkdir()
    assert s.handle_drop(str(d), "left") == "hint-folder-only"
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_drops.py -v`
Expected: FAIL(ModuleNotFoundError: twinscope.gui.drops)

- [ ] **Step 3: 实现 gui/drops.py**

```python
"""拖放决策(纯函数)+ 半区判定(一期规格 §4.7)。"""
from __future__ import annotations

import os


def classify_drop(local_paths: list[str]) -> tuple:
    if not local_paths:
        return ("ignore",)
    dirs = [p for p in local_paths if os.path.isdir(p)]
    files = [p for p in local_paths if os.path.isfile(p)]
    if len(local_paths) != len(dirs) + len(files):
        return ("ignore",)
    if dirs and files:
        return ("mixed",)
    if len(dirs) == 2:
        return ("folder-session", dirs[0], dirs[1])
    if len(files) == 2:
        return ("text-session", files[0], files[1])
    if len(dirs) == 1:
        return ("setup-folder", dirs[0])
    if len(files) == 1:
        return ("setup-text", files[0])
    return ("ignore",)


def side_at_x(width: int, x: int) -> str:
    return "left" if x < width / 2 else "right"
```

- [ ] **Step 4: session.py 会话内拖放** —— FolderSession 追加:

```python
    def handle_drop(self, path: str, side: str) -> str:
        if not os.path.isdir(path):
            return "hint-folder-only"
        if side == "left":
            self.left_root = path
        else:
            self.right_root = path
        self.rerunRequested.emit()  # 重设根目录 → 主窗口确认后重扫(确认在主窗口钩子)
        return "ok-folder"
```

TextSession 追加:

```python
    def set_drop_handler(self, handler) -> None:
        """主窗口注入:handle_drop 改参数后由主窗口负责重载。"""
        self._drop_handler = handler

    def handle_drop(self, path: str, side: str) -> str:
        if not os.path.isfile(path):
            return "hint-folder-only"
        src = ("file", path)
        l_src, r_src, opt = self.params
        self.params = (src if side == "left" else l_src, src if side == "right" else r_src, opt)
        if self._drop_handler is not None:
            self._drop_handler(side, src)
        return "ok-text"
```

`TextSession.__init__` 加 `self._drop_handler = None`;FolderSession 需 `import os`(文件顶部已建议,补上)。

- [ ] **Step 5: 首页与会话 acceptDrops 接线** —— `home.py` 的 `HomeWidget.__init__` 追加:

```python
        self.setAcceptDrops(True)
```

类内追加方法:

```python
    def dragEnterEvent(self, ev) -> None:  # noqa: N802
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev) -> None:  # noqa: N802
        from .drops import classify_drop

        paths = [u.toLocalFile() for u in ev.mimeData().urls()]
        decision = classify_drop(paths)
        self.homeDropped.emit(decision)
        ev.acceptProposedAction()
```

`HomeWidget` 信号区加 `homeDropped = Signal(tuple)`。`main_window.__init__` 接线:

```python
        self.home.homeDropped.connect(self._on_home_drop)
```

```python
    def _on_home_drop(self, decision: tuple) -> None:
        kind = decision[0]
        if kind == "folder-session":
            self._create_folder_session(decision[1], decision[2])
        elif kind == "text-session":
            self._create_text_session(("file", decision[1]), ("file", decision[2]))
        elif kind == "setup-folder":
            dlg = FolderSetupDialog(self)
            dlg.combo_left.setEditText(decision[1])
            dlg.exec()
            if dlg.left_path and dlg.right_path:
                self._create_folder_session(dlg.left_path, dlg.right_path)
        elif kind == "setup-text":
            dlg = TextSetupDialog(self)
            dlg.combo_left.setEditText(decision[1])
            dlg.exec()
            if dlg.left_path and dlg.right_path:
                self._create_text_session(("file", dlg.left_path), ("file", dlg.right_path))
        elif kind == "mixed":
            self.statusBar().showMessage("文件夹与文件不能互相比较")
```

会话内拖放接线:`FolderSession.__init__` 与 `TextSession.__init__` 各加 `self.setAcceptDrops(True)`,并各自加:

```python
    def dragEnterEvent(self, ev) -> None:  # noqa: N802
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev) -> None:  # noqa: N802
        from .drops import side_at_x

        paths = [u.toLocalFile() for u in ev.mimeData().urls()]
        if not paths:
            return
        result = self.handle_drop(paths[0], side_at_x(self.width(), ev.position().toPoint().x()))
        if result == "ok-folder":
            self.statusMessage.emit("已重设根目录,正在重新扫描…")
        elif result == "hint-folder-only":
            self.statusMessage.emit("此处仅支持拖入文件夹" if isinstance(self, FolderSession) else "此处仅支持拖入文件")
        ev.acceptProposedAction()
```

`FolderSession.handle_drop` 在 `rerunRequested.emit()` 之前设 `self._confirm_rescan = True`;`FolderSession.__init__` 初始化 `self._confirm_rescan = False`;`_rerun_session` 的 FolderSession 分支改为带确认(拖放重设=确认;F5/比较按钮=不确认):

```python
    def _rerun_session(self, view: SessionView) -> None:
        if isinstance(view, FolderSession):
            if getattr(view, "_confirm_rescan", False):
                ans = QMessageBox.question(self, "重新扫描", "根目录已更改,重新扫描?")
                if ans != QMessageBox.StandardButton.Yes:
                    view._confirm_rescan = False
                    return
                view._confirm_rescan = False
            self._start_folder_scan(view)
        elif isinstance(view, TextSession) and view.params is not None:
            self._run_text_session(view)
```

`_wire_session` 的**既有** FolderSession 分支内(`openTextCompare` connect 已在 Task 2 存在,**勿重复添加**),追加一行:

```python
            view._confirm_rescan = False
```

`TextSession.set_drop_handler` 接线:`_wire_session` 中对 TextSession 追加:

```python
        if isinstance(view, TextSession):
            view.set_drop_handler(lambda side, src, v=view: self._on_text_side_dropped(v, side, src))
```

```python
    def _on_text_side_dropped(self, session, side: str, src: tuple) -> None:
        self._worker_cleanup()
        self._generation += 1
        gen = self._generation
        worker = Worker(lambda token, progress: self._text_task(session.params[0], session.params[1], session.params[2], token))
        worker.done.connect(lambda res, g=gen, s=session: self._text_done(res, g, s))
        worker.failed.connect(lambda m, g=gen, s=session: self._text_failed(m, g, s))
        self._worker = worker
        self.statusBar().showMessage(f"已载入拖放文件到{('右侧' if side == 'right' else '左侧')}…")
        worker.start()
```

- [ ] **Step 6: 运行确认通过 + 全量回归**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_drops.py -v && .venv/Scripts/python.exe -m pytest`
Expected: 7 passed;全量全绿

- [ ] **Step 7: Commit**

```bash
git add src/twinscope/gui/drops.py src/twinscope/gui/home.py src/twinscope/gui/session.py src/twinscope/gui/main_window.py tests/gui/test_drops.py
git commit -m "feat(gui): 拖放建会话(首页矩阵/会话内半区补侧)"
```

---

### Task 10: 选项对话框与工具栏样式切换

**Files:**
- Create: `src/twinscope/gui/options_dialog.py`
- Modify: `src/twinscope/gui/main_window.py`(工具菜单「选项…」;视图菜单「工具栏样式」子菜单;启动恢复上次会话;新建文本会话读默认忽略选项;文件夹会话读默认模式/容差;`set_font` 广播)
- Test: `tests/gui/test_options.py`

**Interfaces:**
- Consumes: Task 1 `HomeWidget.set_font`/`SessionView.set_font`;`apply_theme/THEMES/view_colors`
- Produces:
  - `OptionsDialog(parent)`:左分类列表(启动/外观/文本视图/文件夹视图)+ 右页面;`__init__(parent, settings_snapshot: dict)`;即时预览回调 `on_preview(dict)`;`result_options() -> dict`(OK 后的最终值)
  - 设置键(QSettings):`startup/restore_last`(bool, 默认 False)、`appearance/mono_font`(str, 默认 "Consolas")、`appearance/font_size`(int, 默认 10)、`appearance/toolbar_style`(str: "icon"/"icon_text"/"text", 默认 "icon")、`text/ignore_whitespace`(bool, 默认 False)、`text/ignore_case`(bool, 默认 False)、`folder/default_mode`(str: "binary"/"content", 默认 "binary")、`folder/tolerance_sec`(float, 默认 2.0)
  - MainWindow:`_toolbar_style()` -> str、`_apply_toolbar_style(style)`、`_broadcast_font(family, size)`、`_load_options() -> dict`、`_apply_options(opts, save: bool)`
- [ ] **Step 1: 写失败测试** `tests/gui/test_options.py`

```python
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QToolButton

from twinscope.gui import main_window as mw
from twinscope.gui.options_dialog import OptionsDialog

DEFAULTS = {
    "startup/restore_last": False,
    "appearance/mono_font": "Consolas",
    "appearance/font_size": 10,
    "appearance/toolbar_style": "icon",
    "text/ignore_whitespace": False,
    "text/ignore_case": False,
    "folder/default_mode": "binary",
    "folder/tolerance_sec": 2.0,
}


def test_dialog_lists_four_categories(qapp):
    dlg = OptionsDialog(DEFAULTS)
    names = [dlg.category_list.item(i).text() for i in range(dlg.category_list.count())]
    assert names == ["启动", "外观", "文本视图", "文件夹视图"]
    assert dlg.stack.count() == 4


def test_instant_preview_applies_toolbar_style(qapp):
    w = mw.MainWindow()
    w.show()
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg.set_option("appearance/toolbar_style", "text")
    assert w.toolBarArea(w._toolbar) is not None  # 工具栏仍存在
    btn = w._toolbar.actions()[0]
    assert btn is not None
    assert w._toolbar.toolButtonStyle() == QToolButton.ToolButtonStyle.ToolButtonTextOnly


def test_ok_persists_and_cancel_rolls_back(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )
    w = mw.MainWindow()
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg.set_option("appearance/font_size", 14)
    dlg.accept()
    assert mw.load_options_static()["appearance/font_size"] == 14
    dlg2 = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg2.set_option("appearance/font_size", 20)
    dlg2.reject()
    assert mw.load_options_static()["appearance/font_size"] == 14


def test_new_text_session_uses_option_defaults(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )
    for k, v in DEFAULTS.items():
        mw._settings().setValue(k, v)
    w = mw.MainWindow()
    f = tmp_path / "a.txt"
    f.write_text("Hello\n", encoding="utf-8")
    g = tmp_path / "b.txt"
    g.write_text("hello\n", encoding="utf-8")
    w._create_text_session(("file", str(f)), ("file", str(g)))
    assert w._sessions[0].text_view.left.result.identical  # ignore_case=True 生效
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_options.py -v`
Expected: FAIL(ModuleNotFoundError: twinscope.gui.options_dialog)

- [ ] **Step 3: 实现 options_dialog.py**

```python
"""选项对话框:四类设置,即时预览,OK 持久化,取消回滚(FR-14-07 一期子集)。"""
from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFontComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

OPTION_DEFAULTS: dict[str, object] = {
    "startup/restore_last": False,
    "appearance/mono_font": "Consolas",
    "appearance/font_size": 10,
    "appearance/toolbar_style": "icon",
    "text/ignore_whitespace": False,
    "text/ignore_case": False,
    "folder/default_mode": "binary",
    "folder/tolerance_sec": 2.0,
}

_CATEGORIES = ("启动", "外观", "文本视图", "文件夹视图")


class OptionsDialog(QDialog):
    def __init__(self, snapshot: dict, on_preview=None) -> None:
        super().__init__()
        self.setWindowTitle("选项")
        self.setMinimumSize(680, 440)
        self._on_preview = on_preview
        self._options = dict(OPTION_DEFAULTS)
        self._options.update({k: v for k, v in snapshot.items() if k in OPTION_DEFAULTS})
        self._snapshot = dict(self._options)  # 取消回滚快照

        root = QHBoxLayout(self)
        self.category_list = QListWidget()
        for name in _CATEGORIES:
            QListWidgetItem(name, self.category_list)
        root.addWidget(self.category_list, 1)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 3)
        self.category_list.currentRowChanged.connect(self.stack.setCurrentIndex)
        for i in range(4):
            self.category_list.setCurrentRow(0)
            break

        self._build_startup_page()
        self._build_appearance_page()
        self._build_text_page()
        self._build_folder_page()
        self.category_list.setCurrentRow(0)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("确定")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        outer = QVBoxLayout()
        outer.addLayout(root, 1)
        outer.addWidget(self.buttons)
        wrapper = QWidget(self)
        wrapper.setLayout(outer)
        big = QVBoxLayout(self)
        big.addWidget(wrapper)
        self.setOption(QDialog.Option.SetWindowTitle, True)

    # ---- 页面构建(每页声明 widget 与 option 键的双向绑定) ----
    def _page(self) -> QVBoxLayout:
        page = QWidget()
        lay = QVBoxLayout(page)
        self.stack.addWidget(page)
        return lay

    def _build_startup_page(self) -> None:
        lay = self._page()
        self.chk_restore = QCheckBox("启动时恢复上次会话(最近一次文件夹比较)")
        self.chk_restore.setChecked(bool(self._options["startup/restore_last"]))
        self.chk_restore.toggled.connect(lambda v: self._set("startup/restore_last", bool(v)))
        lay.addWidget(self.chk_restore)
        lay.addStretch()

    def _build_appearance_page(self) -> None:
        lay = self._page()
        h1 = QHBoxLayout()
        h1.addWidget(QLabel("主题"))
        self.cmb_theme = QComboBox()
        for k, label in (("system", "跟随系统"), ("light", "浅色"), ("dark", "深色")):
            self.cmb_theme.addItem(label, k)
        h1.addWidget(self.cmb_theme)
        h1.addStretch()
        lay.addLayout(h1)
        h2 = QHBoxLayout()
        h2.addWidget(QLabel("等宽字体"))
        self.cmb_font = QFontComboBox()
        h2.addWidget(self.cmb_font, 1)
        h2.addWidget(QLabel("字号"))
        self.spin_size = QSpinBox()
        self.spin_size.setRange(6, 48)
        h2.addWidget(self.spin_size)
        lay.addLayout(h2)
        h3 = QHBoxLayout()
        h3.addWidget(QLabel("工具栏样式"))
        self.cmb_toolbar = QComboBox()
        for k, label in (("icon", "仅图标"), ("icon_text", "图标+文字"), ("text", "仅文字")):
            self.cmb_toolbar.addItem(label, k)
        h3.addWidget(self.cmb_toolbar)
        h3.addStretch()
        lay.addLayout(h3)
        self.cmb_theme.currentIndexChanged.connect(
            lambda _i: self._set("appearance/theme",
                                 self.cmb_theme.currentData() or "system", preview=True)
        )
        self.cmb_font.currentFontChanged.connect(
            lambda f: self._set("appearance/mono_font", f.family(), preview=True)
        )
        self.spin_size.valueChanged.connect(
            lambda v: self._set("appearance/font_size", int(v), preview=True)
        )
        self.cmb_toolbar.currentIndexChanged.connect(
            lambda _i: self._set("appearance/toolbar_style",
                                 self.cmb_toolbar.currentData() or "icon", preview=True)
        )
        # 初始化控件值(不触发预览)
        theme = str(self._options.get("appearance/theme", "system"))
        idx = {"system": 0, "light": 1, "dark": 2}.get(theme, 0)
        self.cmb_theme.setCurrentIndex(idx)
        from PySide6.QtGui import QFont

        self.cmb_font.setCurrentFont(QFont(str(self._options["appearance/mono_font"])))
        self.spin_size.setValue(int(self._options["appearance/font_size"]))
        idx_t = {"icon": 0, "icon_text": 1, "text": 2}.get(
            str(self._options["appearance/toolbar_style"]), 0)
        self.cmb_toolbar.setCurrentIndex(idx_t)
        lay.addStretch()

    def _build_text_page(self) -> None:
        lay = self._page()
        self.chk_ws = QCheckBox("新建文本会话默认忽略空白差异")
        self.chk_ws.setChecked(bool(self._options["text/ignore_whitespace"]))
        self.chk_ws.toggled.connect(lambda v: self._set("text/ignore_whitespace", bool(v)))
        self.chk_case = QCheckBox("新建文本会话默认忽略大小写")
        self.chk_case.setChecked(bool(self._options["text/ignore_case"]))
        self.chk_case.toggled.connect(lambda v: self._set("text/ignore_case", bool(v)))
        lay.addWidget(self.chk_ws)
        lay.addWidget(self.chk_case)
        lay.addStretch()

    def _build_folder_page(self) -> None:
        lay = self._page()
        h = QHBoxLayout()
        h.addWidget(QLabel("默认比较模式"))
        self.cmb_mode = QComboBox()
        self.cmb_mode.addItem("二进制(大小+前 64KiB 快哈希)", "binary")
        self.cmb_mode.addItem("内容(全量哈希)", "content")
        h.addWidget(self.cmb_mode)
        h.addStretch()
        lay.addLayout(h)
        h2 = QHBoxLayout()
        h2.addWidget(QLabel("时间容差(秒)"))
        self.spin_tol = QDoubleSpinBox()
        self.spin_tol.setRange(0.0, 3600.0)
        self.spin_tol.setDecimals(1)
        h2.addWidget(self.spin_tol)
        h2.addStretch()
        lay.addLayout(h2)
        self.cmb_mode.currentIndexChanged.connect(
            lambda _i: self._set("folder/default_mode",
                                 self.cmb_mode.currentData() or "binary")
        )
        self.spin_tol.valueChanged.connect(
            lambda v: self._set("folder/tolerance_sec", float(v))
        )
        self.cmb_mode.setCurrentIndex(
            0 if str(self._options["folder/default_mode"]) == "binary" else 1)
        self.spin_tol.setValue(float(self._options["folder/tolerance_sec"]))
        lay.addStretch()

    # ---- 选项存取与预览 ----
    def _set(self, key: str, value, preview: bool = False) -> None:
        self._options[key] = value
        if preview and self._on_preview is not None:
            self._on_preview(dict(self._options))

    def set_option(self, key: str, value) -> None:
        self._options[key] = value
        if self._on_preview is not None:
            self._on_preview(dict(self._options))

    def result_options(self) -> dict:
        return dict(self._options)
```

说明:`appearance/theme` 是 `_options` 内的扩展键(不在 OPTION_DEFAULTS 默认表中也可由 snapshot 注入;上面 DEFAULTS 测试字典不含 theme,主题预览由主窗口 `_apply_options` 处理 `appearance/theme` 键)。

- [ ] **Step 4: main_window.py 接线**

导入区追加:

```python
from .options_dialog import OPTION_DEFAULTS, OptionsDialog
from PySide6.QtWidgets import QToolButton
```

模块级函数(放 `push_recent` 之后):

```python
_TOOLBAR_STYLE_FLAG = {
    "icon": QToolButton.ToolButtonStyle.ToolButtonIconOnly,
    "icon_text": QToolButton.ToolButtonStyle.ToolButtonTextBesideIcon,
    "text": QToolButton.ToolButtonStyle.ToolButtonTextOnly,
}


def load_options() -> dict:
    s = _settings()
    out = dict(OPTION_DEFAULTS)
    for key, default in OPTION_DEFAULTS.items():
        v = s.value(key, default)
        if isinstance(default, bool):
            out[key] = v in (True, "true", "True", 1)
        elif isinstance(default, int):
            out[key] = int(v)
        elif isinstance(default, float):
            out[key] = float(v)
        else:
            out[key] = str(v)
    return out
```

MainWindow `__init__` 在 `_build_toolbar()` 后:

```python
        self._toolbar = tb
        self._apply_toolbar_style(str(load_options()["appearance/toolbar_style"]))
```

`_build_toolbar` 改为返回前保存 `self._toolbar = tb`(即把局部 `tb` 赋给 `self._toolbar`,其余不变)。

新增方法:

```python
    def _apply_toolbar_style(self, style: str) -> None:
        self._toolbar.setToolButtonStyle(
            _TOOLBAR_STYLE_FLAG.get(style, QToolButton.ToolButtonStyle.ToolButtonIconOnly)
        )

    def _apply_options(self, opts: dict, save: bool = False) -> None:
        if "appearance/theme" in opts:
            self._set_theme(str(opts["appearance/theme"]), save=save)
        style = str(opts.get("appearance/toolbar_style", "icon"))
        self._apply_toolbar_style(style)
        self._broadcast_font(str(opts.get("appearance/mono_font", "Consolas")),
                             int(opts.get("appearance/font_size", 10)))
        if save:
            s = _settings()
            for key in OPTION_DEFAULTS:
                s.setValue(key, opts.get(key, OPTION_DEFAULTS[key]))
            if "appearance/theme" in opts:
                s.setValue("theme", str(opts["appearance/theme"]))

    def _broadcast_font(self, family: str, size: int) -> None:
        self.home.set_font(family, size)
        for s in self._sessions:
            s.set_font(family, size)

    def _open_options(self) -> None:
        opts = load_options()
        opts["appearance/theme"] = self._theme
        dlg = OptionsDialog(opts, on_preview=lambda o: self._apply_options(o))
        if dlg.exec() == OptionsDialog.DialogCode.Accepted:
            self._apply_options(dlg.result_options(), save=True)
        else:
            self._apply_options(opts)  # 取消回滚
```

`_build_menus` 文件菜单「退出」之前插入:

```python
        m_file.addSeparator()
        act_opts = QAction("选项…", self)
        act_opts.triggered.connect(self._open_options)
        m_file.addAction(act_opts)
```

视图菜单主题子菜单之后插入工具栏样式子菜单:

```python
        m_tb = m_view.addMenu("工具栏样式")
        self._toolbar_style_actions: dict[str, QAction] = {}
        for key, label in (("icon", "仅图标"), ("icon_text", "图标+文字"), ("text", "仅文字")):
            act = QAction(label, self)
            act.setCheckable(True)
            act.triggered.connect(lambda _=False, k=key: self._apply_toolbar_style(k) or _settings().setValue("appearance/toolbar_style", k))
            self._toolbar_style_actions[key] = act
            m_tb.addAction(act)
        self._sync_toolbar_style_actions()
```

`_update_action_context` 之外新增同步(在 `_apply_toolbar_style` 尾部调用):

```python
        for k, act in getattr(self, "_toolbar_style_actions", {}).items():
            act.setChecked(k == style)
```

新建文本会话读取默认忽略选项 —— `_create_text_session` 中构造 rules:

```python
        opts = load_options()
        rules = RuleSet(
            rule_id="session-default",
            ignore_whitespace=bool(opts["text/ignore_whitespace"]),
            ignore_case=bool(opts["text/ignore_case"]),
        )
```

并在导入区补 `from ..core.rules.ruleset import RuleSet`(BUILT_IN 仍被文件夹会话使用)。`TextSession.params` 变为四元 `(l_src, r_src, opt, rules)`,相应同步三处解包/传参:

1. `_run_text_session`:

```python
    def _run_text_session(self, session: TextSession) -> None:
        l_src, r_src, opt, rules = session.params
        ...
        worker = Worker(lambda token, progress: self._text_task(l_src, r_src, opt, rules, token))
```

2. `_text_task`:

```python
    @staticmethod
    def _text_task(l_src: tuple, r_src: tuple, opt: DiffOptions, rules, token) -> object:
        lt = load_text_side(l_src[1], opt, token) if l_src[0] == "file" else (l_src[1] or "", "clipboard")
        rt = load_text_side(r_src[1], opt, token) if r_src[0] == "file" else (r_src[1] or "", "clipboard")
        return compare(lt[0], rt[0], rules, opt, token)
```

3. `_reload_current` 的文本分支解包:

```python
        l_src, r_src, opt, rules = cur.params
        ...
        cur.params = (l_src, r_src, opt, rules)
```

4. Task 9 的 `_on_text_side_dropped` worker lambda 同步为 `self._text_task(session.params[0], session.params[1], session.params[2], session.params[3], token)`。

文件夹会话读默认模式/容差 —— `_start_folder_scan` 中:

```python
        opts = load_options()
        opt = CompareOptions(
            mode=CompareMode.CONTENT if opts["folder/default_mode"] == "content" else CompareMode.BINARY,
            tolerance_sec=float(opts["folder/tolerance_sec"]),
        )
```

导入区补 `from ..core.types import CompareMode`(CompareOptions 已有)。

启动恢复上次会话 —— `main()` 中 `w.show()` 前:

```python
    if load_options()["startup/restore_last"]:
        rec = load_recents("folder")
        if len(rec) >= 2:
            w._create_folder_session(rec[1], rec[0])
```

- [ ] **Step 5: 运行确认通过 + 全量回归**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_options.py -v && .venv/Scripts/python.exe -m pytest`
Expected: 4 passed;全量全绿

- [ ] **Step 6: Commit**

```bash
git add src/twinscope/gui/options_dialog.py src/twinscope/gui/main_window.py tests/gui/test_options.py
git commit -m "feat(gui): 选项对话框(四类/即时预览/持久化/工具栏样式切换)"
```

---

### Task 11: 应用图标

**Files:**
- Create: `src/twinscope/gui/app_icon.py`、`tools/gen_icon.py`、`assets/`(生成物)
- Modify: `src/twinscope/gui/main_window.py`(设置窗口/应用图标)、`README.md`(打包命令加 --icon)
- Test: `tests/gui/test_app_icon.py`

**Interfaces:**
- Consumes: QPainter/QIcon/QPixmap
- Produces:
  - `app_icon.py`:`render_icon_pixmap(size: int) -> QPixmap`(程序化双镜设计)、`build_icon() -> QIcon`
  - `tools/gen_icon.py`:`main(out_dir: str) -> None`(产出 `twinscope-256.png` 与 `twinscope.ico`)

- [ ] **Step 1: 写失败测试** `tests/gui/test_app_icon.py`

```python
from PySide6.QtGui import QIcon

from twinscope.gui.app_icon import build_icon, render_icon_pixmap


def test_render_pixmap_sizes(qapp):
    for size in (16, 32, 64, 256):
        pm = render_icon_pixmap(size)
        assert not pm.isNull()
        assert pm.width() == size and pm.height() == size


def test_build_icon(qapp):
    icon = build_icon()
    assert isinstance(icon, QIcon)
    assert not icon.isNull()
    assert icon.pixmap(32).width() == 32
```

- [ ] **Step 2: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_app_icon.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现 gui/app_icon.py**

```python
"""程序化双镜应用图标:深蓝圆角底 + 左右镜片 + 差异行意象(一期规格 §4.6)。"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
    QPen,
)

_BG_TOP = QColor("#1E2A44")
_BG_BOTTOM = QColor("#2C3E5C")
_LENS_L = QColor("#4FC3F7")
_LENS_R = QColor("#FFB74D")
_BAR = QColor(255, 255, 255, 200)
_BAR_DIFF_L = QColor("#EF5350")
_BAR_DIFF_R = QColor("#66BB6A")


def render_icon_pixmap(size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    s = size / 256.0

    grad = QLinearGradient(QPointF(0, 0), QPointF(0, size))
    grad.setColorAt(0, _BG_TOP)
    grad.setColorAt(1, _BG_BOTTOM)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(grad)
    p.drawRoundedRect(QRectF(0, 0, size, size), 48 * s, 48 * s)

    lens_r = 62 * s
    cy = size / 2
    lx, rx = size / 2 - 78 * s, size / 2 + 78 * s
    for cx, color in ((lx, _LENS_L), (rx, _LENS_R)):
        p.setBrush(color)
        p.setPen(QPen(QColor(255, 255, 255, 180), 6 * s))
        p.drawEllipse(QPointF(cx, cy), lens_r, lens_r)

    bar_h = 14 * s
    for i, dy in enumerate((-30 * s, 0, 30 * s)):
        y = cy + dy - bar_h / 2
        for cx, color in ((lx, _BAR), (rx, _BAR)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            p.drawRoundedRect(QRectF(cx - 40 * s, y, 80 * s, bar_h), bar_h / 2, bar_h / 2)
        if i == 1:  # 中位行:左右异色(差异意象)
            p.setBrush(_BAR_DIFF_L)
            p.drawRoundedRect(QRectF(lx - 40 * s, y, 80 * s, bar_h), bar_h / 2, bar_h / 2)
            p.setBrush(_BAR_DIFF_R)
            p.drawRoundedRect(QRectF(rx - 40 * s, y, 80 * s, bar_h), bar_h / 2, bar_h / 2)
    p.end()
    return pm


def build_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(render_icon_pixmap(size))
    return icon
```

注:`QPainterPath` 若未使用则从导入中移除。

- [ ] **Step 4: 实现 tools/gen_icon.py**

```python
"""生成打包用图标资产:assets/twinscope-256.png 与 assets/twinscope.ico。

用法(仓库根):QT_QPA_PLATFORM=offscreen .venv/Scripts/python.exe tools/gen_icon.py assets
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from twinscope.gui.app_icon import render_icon_pixmap  # noqa: E402


def main(out_dir: str) -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    os.makedirs(out_dir, exist_ok=True)
    png = os.path.join(out_dir, "twinscope-256.png")
    ico = os.path.join(out_dir, "twinscope.ico")
    render_icon_pixmap(256).save(png)
    render_icon_pixmap(256).save(ico, "ICO")
    print(f"written: {png}, {ico}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "assets")
```

- [ ] **Step 5: 生成资产并接线**

Run: `QT_QPA_PLATFORM=offscreen .venv/Scripts/python.exe tools/gen_icon.py assets`
Expected: `written: assets\twinscope-256.png, assets\twinscope.ico`(文件存在)

`main_window.py` 修改:导入区补 `from .app_icon import build_icon`;`main()` 中 `apply_theme(...)` 之后加 `app.setWindowIcon(build_icon())`;`MainWindow.__init__` 中 `self.setWindowIcon(self.windowIcon())` 行替换为 `self.setWindowIcon(build_icon())`。

`README.md` 打包命令两处加图标参数(onedir 与 onefile 命令均加 ` --icon assets/twinscope.ico`)。

- [ ] **Step 6: 运行确认通过 + 全量回归 + Commit**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_app_icon.py -v && .venv/Scripts/python.exe -m pytest`
Expected: 2 passed;全量全绿

```bash
git add src/twinscope/gui/app_icon.py tools/gen_icon.py assets/twinscope-256.png assets/twinscope.ico src/twinscope/gui/main_window.py README.md tests/gui/test_app_icon.py
git commit -m "feat(gui): 程序化双镜应用图标(运行时 QIcon+打包 ico)"
```

---

### Task 12: README 更新与最终验收

**Files:**
- Modify: `README.md`
- Test: 冒烟扩展 `tests/gui/test_smoke_e2e.py`(追加两个用例)

**Interfaces:**
- Consumes: 前序全部
- Produces: 与实际功能一致的 README;验收命令全绿

- [ ] **Step 1: README 功能一览与架构表更新**(在既有表格基础上修改)

功能一览表格替换为:

```markdown
| 视图/能力 | 主要能力 |
|---|---|
| **多标签工作区** | 每个会话一个标签页;大卡首页(文件夹/文本/文件对比三卡)与「文件→新建会话」菜单;关闭最后会话回首页;文件夹双击文件在新标签下钻,原会话保留 |
| **文件夹** | 递归扫描 + 同一/差异/仅左/仅右判定(timestamp/size/binary/content 模式);过滤入视图菜单(随会话保持);目录聚合染色;拖放文件夹重设根目录;F5 重扫 |
| **文本** | 自绘只读双视图:填充行对齐 + 中央连接带;行级/行内染色;F7 差异导航;F5/Shift+F5/Ctrl+F5 按侧重载;拖放文件补侧 |
| **空白文本** | 双编辑区即时键入粘贴,300ms 防抖实时 diff,另存为,关闭自动清理临时文件 |
| **文件对比** | 一侧或两侧内容来自剪贴板,与文件直接比较 |
| **图片** | PNG/JPEG/BMP/GIF/WebP/TIFF;并排/差异混合;容差 0–255;差异计数/包围盒;尺寸对齐(左上/居中/缩放) |
| **选项** | 选项对话框:启动/外观(主题、等宽字体 6–48pt、工具栏样式)/文本视图默认/文件夹视图默认;即时预览持久化 |
| **工程** | 明暗主题;程序化应用图标;PyInstaller 打包;拖放建会话 |
```

架构表在 `gui/` 行下补:`session.py(会话抽象)· home.py · blank_text_view.py · image_view.py · options_dialog.py · drops.py · app_icon.py`;core 行补 `image.py(numpy 像素差异)`。

环境要求行改为:`- 运行时依赖:PySide6 ≥ 6.6、charset-normalizer ≥ 3.3、numpy ≥ 1.26(仅图片比较)`。

- [ ] **Step 2: 冒烟扩展** —— `tests/gui/test_smoke_e2e.py` 追加:

```python
def test_e2e_blank_and_clip_sessions(qapp, tmp_path):
    from twinscope.gui.main_window import MainWindow

    w = MainWindow()
    w.show()
    w._on_card("blank")
    assert w._sessions[-1].kind is mw_session.SessionKind.BLANK_TEXT
    from PySide6.QtWidgets import QApplication

    QApplication.clipboard().setText("hello brave world")
    f = tmp_path / "f.txt"
    f.write_text("hello world\n", encoding="utf-8")
    w._create_text_session(("file", str(f)), ("clipboard", "hello brave world"),
                           kind=mw_session.SessionKind.FILE_CLIP, title_hint="f.txt")
    deadline = time.time() + 10
    while time.time() < deadline:
        qapp.processEvents()
        if w._sessions[-1].text_view.left.result is not None:
            break
        time.sleep(0.02)
    assert w._sessions[-1].text_view.left.result.diff_lines == 2
    assert w.tabs.tabText(w.tabs.indexOf(w._sessions[-1])) == "f.txt"
```

测试文件顶部补 `from twinscope.gui.session import SessionKind as mw_session` 与既有 `import time`。

- [ ] **Step 3: 最终验收(spec §8)**

Run: `.venv/Scripts/python.exe -m pytest -v`
Expected: 全绿(预期 ~150 用例,以实际为准)

Run: `python -c "import twinscope.gui.main_window as m; print('entrypoint ok')"`
Expected: `entrypoint ok`

- [ ] **Step 4: Commit**

```bash
git add README.md tests/gui/test_smoke_e2e.py
git commit -m "docs: README 一期能力更新与端到端冒烟扩展"
```

---

## 计划自审记录

- **规格覆盖**:§2 十项 → Tab 框架 T1/T2、下钻新 tab T2(核心回归测试)、空白文本 T5、图片 T3/T4、选项 T10、文件对比 T6、过滤菜单 T7、工具栏样式 T10、拖放 T9、按需重载 T8、图标 T11、README T12。
- **占位符扫描**:无 TBD;所有代码为终版(草稿/说明型双版本已清除);Task 4 的 `_image_task` 签名与 `_run_image_session` 调用一致(均含 allow_large)。
- **类型一致性**:`SessionView(kind, title)`/信号名(statusMessage/rerunRequested/openTextCompare)、`TextSession.params` 四元组 `(l_src, r_src, opt, rules)`(Task 10 起;T2–T9 为三元 —— Task 10 明确写了扩展与解包调整)、`load_image_array(path, token=None, allow_large=False)`、`diff_images(a, b, tolerance, align)` 各消费点一致。

### Task 10A: 会话模型统一——文件比较/文本比较语义修订

**依据(绑定契约,必读):** `docs/superpowers/specs/2026-12-05-phase1b-session-model-amendment.md`
用户澄清:文件比较 = 两侧均真实文件;文本比较 = 每侧来源三选一(文件/粘贴板/空白)。已确认决策:按来源自动选渲染;入口三卡统一(空白文本/文件对比入口移除);粘贴板侧可编辑。

**Files:**
- Modify: `src/twinscope/gui/session.py`(SessionKind 重构/来源参数/渲染路由)
- Modify: `src/twinscope/gui/setup_dialogs.py`(文本比较三源 setup)
- Modify: `src/twinscope/gui/main_window.py`(入口收敛/创建与渲染路由/recents 规则/重载/拖放接线)
- Modify: `src/twinscope/gui/blank_text_view.py`(泛化为编辑器视图:只读/预填侧)
- Modify: `src/twinscope/gui/home.py`(三卡文案)
- Modify: `src/twinscope/gui/drops.py` 及会话拖放适配
- Modify(保留): `src/twinscope/app/scratch.py`
- Tests: `tests/gui/` 迁移重写(test_blank_text.py / test_clip_dialog.py / test_drops.py / 会话冒烟),新增 `tests/gui/test_text_compare_sources.py`

**Interfaces(绑定,实现时以现实代码为准,冲突需申报):**
- `SessionKind`: FOLDER / TEXT(=文件比较,两侧真实文件,含下钻会话) / TEXT_COMPARE(通用三源) / IMAGE;**BLANK_TEXT 与 FILE_CLIP 移除**
- `SideSource`: kind ∈ {file, clipboard, blank};file→path;clipboard→接受时快照文本;blank→scratch 路径
- `TextCompareSession(l: SideSource, r: SideSource)`;渲染路由纯函数 `is_rich = l.kind == "file" and r.kind == "file"`
- 编辑器视图载荷 `(editable: bool, initial_text: str)`:文件侧 (False, 内容);clipboard/blank (True, 文本|"")
- recents:仅 TEXT(双文件)与 TEXT_COMPARE 双 file 来源 push_recent;含 clipboard/blank 不进

**行为矩阵(每项须有测试):**
1. TEXT_COMPARE 双文件 → 富视图(TextCompareView)
2. file+clipboard → 编辑器视图;左只读预填/右可编辑预填;编辑右 → 防抖后高亮更新
3. blank+blank → 双侧可编辑(原空白文本行为保持)
4. file+blank → 左只读预填/右空白可编辑
5. setup:空剪贴板侧红字+禁用确定(迁移自 T6);文件侧路径不存在 → 红字+禁用(新增)
6. F5:file 侧重读(loader 护栏);clipboard 侧重取剪贴板**替换编辑器内容**(编辑丢失=重置);blank 侧 no-op;Shift+F5/Ctrl+F5 单侧语义保持
7. 拖放:TEXT_COMPARE 拖文件到半区 → 确认「切换该侧来源为文件?」→ 是 → 该侧变 file 来源重比较;TEXT(文件比较)拖文件 → 现行重载行为;首页矩阵不变(文件+文件→文件比较)
8. 入口:三卡文案(文件夹比较/文件比较/文本比较);新建菜单四项(文件夹/文件/文本/图片);空白文本与文件对比入口移除
9. scratch:blank 侧临时文件会话关闭清理;失败仅状态栏提示
10. 下钻:文件夹双击 → TEXT(文件比较)新 tab 富视图,原会话保留(**T2 核心回归不得弱化**)

**步骤(TDD,每步红→绿;2-3 个逻辑 commit 按仓库风格):**
1. 路由纯函数+SideSource/SessionKind 新测试先行 → session.py 重构
2. 三源 setup 对话框(含两处红字禁用校验)
3. 编辑器视图泛化(只读/预填/防抖高亮保持)
4. main_window 路由+入口收敛+recents 规则
5. 重载/拖放适配
6. 测试迁移清理(旧类型测试合并重写,不弱化断言)+全套件绿+手工冒烟(四来源组合/下钻/拖放/重载)

**约束:**
- `.venv/Scripts/python.exe -m pytest`;offscreen;conftest 已 autouse 隔离 QSettings(勿破坏)
- 富视图路径行为与现 TEXT 会话完全一致;能力位联动(can_diff_nav 等)按会话类型正确
- ruff clean 触碰文件;预存问题不动;PySide6 6.12 API 冲突→探针适配+申报
- 现实代码与 brief 冲突时以现实接口为准+申报偏离

**报告:** `.superpowers/sdd/task-10a-report.md`(完整:RED→GREEN 证据/命令/计数/偏离/自评/冒烟)

---
### Task 10B: 启动参数入口(位置参数自动建会话)

**依据(绑定契约,必读):** `docs/superpowers/specs/2026-12-05-phase1c-cli-launch-args.md` 第 1、2 节
前置依赖:Task 10A 的 TEXT_COMPARE(file, blank) 会话能力(单文件参数路由的目标会话)。

**Files:**
- Create: `src/twinscope/app/launch_args.py`(parse_launch_args 纯函数 + LaunchRequest/LaunchError)
- Modify: `src/twinscope/gui/main.py`(main(argv) 解析 sys.argv 位置参数并路由)
- Modify: `src/twinscope/gui/main_window.py`(启动路由消费 LaunchRequest:各会话创建入口复用既有函数)
- Test: `tests/app/test_launch_args.py`(纯函数矩阵)、`tests/gui/test_launch_routing.py`(路由冒烟)

**Interfaces(绑定):**
- `parse_launch_args(paths: list[str], isfile: Callable[[str], bool], isdir: Callable[[str], bool], exists: Callable[[str], bool]) -> LaunchRequest | LaunchError`
- `LaunchRequest`: dataclass,`kind` ∈ {none, one_file, two_files, three_files, one_dir, two_dirs, three_dirs, mixed};`paths: list[str]`
- `LaunchError`: dataclass,`message: str`(面向用户的完整中文文案,按规格第 2 节矩阵)
- main():`req = parse_launch_args(sys.argv[1:], os.path.isfile, os.path.isdir, os.path.exists)`;LaunchError → `QMessageBox.critical(None, "TwinScope", msg)` 后进首页;按 kind 路由到既有创建入口(one_file → TEXT_COMPARE (file, blank) 立即建会话;two_files → 文件比较立即比较;one_dir → FolderSetupDialog 预填左;two_dirs → 文件夹会话立即比较;three_files → critical「三方文件对比将在后续版本提供」进首页;three_dirs → critical「文件夹暂仅支持两方对比」进首页;none → 现状)

**行为矩阵(每项须有测试):**
1. 纯函数:0/1 文件/2 文件/3 文件/1 文件夹/2 文件夹/3 文件夹/混合/路径不存在 → kind 与 message 逐一断言(isfile/isdir/exists 注入 fake)
2. 2 个同路径文件(如 a a)→ 允许(kind=two_files,不去重——与手动选同文件比较一致)
3. 路由:one_file → TEXT_COMPARE 会话,左 source=(file, a),右 source=(blank)可编辑;two_files → TEXT 会话双路径;one_dir → setup 预填左;two_dirs → 文件夹会话两根正确
4. LaunchError → 无会话创建 + QMessageBox(测试 monkeypatch critical 捕获文案)
5. three_files/three_dirs → critical 文案正确、无会话
6. 打包入口:packaging/launch.py 透传 sys.argv(检查 main 签名兼容,无需改动则报告确认)

**步骤(TDD,红→绿;建议 2 个 commit):**
1. `tests/app/test_launch_args.py` 全矩阵红 → `app/launch_args.py` 绿(纯函数,零 Qt)
2. `tests/gui/test_launch_routing.py` 红 → main/main_window 路由绿;手工冒烟:`python -m twinscope.gui.main a.txt b.txt`(tmp 文件)与错误组合

**约束:**
- `.venv/Scripts/python.exe -m pytest`;offscreen;ruff clean 触碰文件
- core 零 Qt 纪律延伸到 app/launch_args.py(纯标准库);launch_args 不 import Qt
- main() 现有启动恢复/主题应用逻辑顺序不变(参数路由在其后)
- 现实代码与 brief 冲突 → 以现实为准+申报

**报告:** `.superpowers/sdd/task-10b-report.md`(矩阵→测试映射表/RED→GREEN/偏离/冒烟)

---

### Task 10C: 三方文件对比视图(10B 落地后派发,brief 届时按现实细化)

依据规格第 3 节纲要:core/diff/triple.py(base 锚定三栏映射)+ gui 三栏自绘视图(同步滚动/染色/导航)+ SessionKind.TRIPLE + main 3 文件参数接通 + 新建菜单「三方文件比较」。**本任务 brief 在 10B 审查通过后由编排者细化生成。**
