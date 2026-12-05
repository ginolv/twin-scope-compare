"""会话抽象:SessionKind/SessionView 基类与文件夹、文本两种具体会话容器(一期规格 §3)。"""
from __future__ import annotations

import os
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
        # 拖放重设根目录 → 下次 rerun 前需主窗口确认(Task 9)
        self._confirm_rescan = False
        # 拖放已替换的 (side, 旧根):拒绝确认时回滚用;接受后清除
        self._pending_root: tuple[str, str] | None = None
        self._drop_cancelled = False
        self.setAcceptDrops(True)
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

    # ---- 拖放(Task 9):拖入文件夹 → 重设该半区根目录;文件 → 不支持 ----
    def handle_drop(self, path: str, side: str) -> str:
        if not os.path.isdir(path):
            return "hint-folder-only"
        old = self.left_root if side == "left" else self.right_root
        self._pending_root = None  # 先丢弃陈旧待回滚,再记录本次替换
        self._drop_cancelled = False
        if side == "left":
            self.left_root = path
        else:
            self.right_root = path
        self._pending_root = (side, old)  # 拒绝确认时回滚用(cancel_root_reset)
        self._confirm_rescan = True  # 重设根目录 → 主窗口确认后重扫(确认在主窗口钩子)
        self.rerunRequested.emit()
        return "ok-folder"

    def cancel_root_reset(self) -> str:
        """拒绝确认 → 回滚拖放重设的根目录(无待回滚则安全 no-op);返回状态提示。"""
        if self._pending_root is None:
            return ""
        side, old = self._pending_root
        self._pending_root = None
        self._confirm_rescan = False
        if side == "left":
            self.left_root = old
        else:
            self.right_root = old
        self._drop_cancelled = True  # dropEvent 据此不再提示「正在重新扫描」
        return "已取消重设根目录"

    def dragEnterEvent(self, ev) -> None:
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev) -> None:
        from .drops import side_at_x

        # toLocalFile 返回 URL 风格分隔符,normpath 归一为平台原生路径;非本地 URL 忽略
        paths = [os.path.normpath(lf) for lf in (u.toLocalFile() for u in ev.mimeData().urls()) if lf]
        if not paths:
            return
        result = self.handle_drop(paths[0], side_at_x(self.width(), ev.position().toPoint().x()))
        if result == "ok-folder":
            if not self._drop_cancelled:
                self.statusMessage.emit("已重设根目录,正在重新扫描…")
            # 已取消:状态提示「已取消重设根目录」由主窗口拒绝分支经 cancel_root_reset 发出
        elif result == "hint-folder-only":
            self.statusMessage.emit("此处仅支持拖入文件夹")
        ev.acceptProposedAction()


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
        # 拖放接线钩子(Task 9):handle_drop 改参数后由主窗口负责重载
        self._drop_handler = None
        self.setAcceptDrops(True)

    def set_result(self, result) -> None:
        self.text_view.set_result(result)

    def jump_diff(self, direction: int) -> int | None:
        return self.text_view.jump_diff(direction)

    def copy_selection(self) -> str:
        return self.text_view.copy_selection()

    def set_font(self, family: str, size: int) -> None:
        self.text_view.set_font(family, size)

    # ---- 拖放(Task 9):拖入文件 → 该半区换源并由主窗口重载;文件夹 → 不支持 ----
    def set_drop_handler(self, handler) -> None:
        """主窗口注入:handle_drop 改参数后由主窗口负责重载。"""
        self._drop_handler = handler

    def handle_drop(self, path: str, side: str) -> str:
        if not os.path.isfile(path):
            return "hint-folder-only"
        src = ("file", path)
        l_src, r_src, opt, rules = self.params
        self.params = (src if side == "left" else l_src,
                       src if side == "right" else r_src, opt, rules)
        if self._drop_handler is not None:
            self._drop_handler(side, src)
        return "ok-text"

    def dragEnterEvent(self, ev) -> None:
        if ev.mimeData().hasUrls():
            ev.acceptProposedAction()

    def dropEvent(self, ev) -> None:
        from .drops import side_at_x

        # toLocalFile 返回 URL 风格分隔符,normpath 归一为平台原生路径;非本地 URL 忽略
        paths = [os.path.normpath(lf) for lf in (u.toLocalFile() for u in ev.mimeData().urls()) if lf]
        if not paths:
            return
        result = self.handle_drop(paths[0], side_at_x(self.width(), ev.position().toPoint().x()))
        if result == "ok-text":
            pass  # 状态提示由主窗口 _on_text_side_dropped 发出(「已载入拖放文件到…」)
        elif result == "hint-folder-only":
            self.statusMessage.emit("此处仅支持拖入文件")
        ev.acceptProposedAction()
