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

    def reload(self, side: str = "both") -> None:
        """重扫目录(忽略 side);先捕获展开/选中状态,新结果到达后恢复。"""
        self.folder_view.begin_state_capture()
        self.rerunRequested.emit()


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
        # 载入参数:src = ("file", path) | ("clipboard", 建会话时捕获的文本);供重载(rerun/reload)
        self.params: tuple | None = None

    def set_result(self, result) -> None:
        self.text_view.set_result(result)

    def jump_diff(self, direction: int) -> int | None:
        return self.text_view.jump_diff(direction)

    def copy_selection(self) -> str:
        return self.text_view.copy_selection()

    def set_font(self, family: str, size: int) -> None:
        self.text_view.set_font(family, size)
