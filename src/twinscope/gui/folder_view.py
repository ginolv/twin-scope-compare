"""文件夹比较视图:树模型 + 过滤 + 双击下钻(spec §5.2)。"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

from PySide6.QtCore import (
    QAbstractItemModel,
    QItemSelectionModel,
    QModelIndex,
    Qt,
    Signal,
)
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTreeView

from ..core.types import AlignedRow, EntryStatus, FolderDiffResult

COLUMNS = ("名称", "左侧", "右侧", "结果", "大小", "修改时间")

STATUS_TEXT = {
    EntryStatus.SAME: "相同",
    EntryStatus.DIFFERENT: "不同",
    EntryStatus.LEFT_ONLY: "仅左侧",
    EntryStatus.RIGHT_ONLY: "仅右侧",
    EntryStatus.ERROR: "错误",
}
STATUS_COLOR = {
    EntryStatus.DIFFERENT: "#c62828",
    EntryStatus.LEFT_ONLY: "#1565c0",
    EntryStatus.RIGHT_ONLY: "#6a1b9a",
    EntryStatus.ERROR: "#ef6c00",
}
DIFF_BELOW_COLOR = "#b8860b"


def format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    v = float(n)
    for unit in ("KB", "MB", "GB"):
        v /= 1024
        if v < 1024:
            return f"{v:.1f} {unit}"
    return f"{v:.1f} TB"


@dataclass
class _Node:
    row: AlignedRow | None  # 根哨兵为 None
    parent: "_Node | None"
    children: list["_Node"] = field(default_factory=list)
    vis: list["_Node"] = field(default_factory=list)

    def visible_children(self, show: dict[EntryStatus, bool]) -> list["_Node"]:
        out: list[_Node] = []
        for ch in self.children:
            if ch.row.is_dir:
                ch.vis = ch.visible_children(show)
                if ch.vis or show.get(ch.row.status, True):
                    out.append(ch)
            elif show.get(ch.row.status, True):
                out.append(ch)
        return out


class FolderDiffModel(QAbstractItemModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._root = _Node(None, None)
        self._result: FolderDiffResult | None = None
        self.nodes: dict[str, _Node] = {}
        self._show = {
            EntryStatus.SAME: True,
            EntryStatus.DIFFERENT: True,
            EntryStatus.LEFT_ONLY: True,
            EntryStatus.RIGHT_ONLY: True,
            EntryStatus.ERROR: True,
        }

    @property
    def result(self) -> FolderDiffResult | None:
        return self._result

    def set_result(self, result: FolderDiffResult) -> None:
        self.beginResetModel()
        self._result = result
        self._root = _Node(None, None)
        self.nodes = {}
        if result is not None:
            for row in result.rows:
                parent_rel = row.relpath.rsplit("/", 1)[0] if "/" in row.relpath else ""
                pnode = self.nodes.get(parent_rel, self._root)
                node = _Node(row, pnode)
                pnode.children.append(node)
                self.nodes[row.relpath] = node
        self._apply_filter()
        self.endResetModel()

    def set_filter(self, same: bool, different: bool, left_only: bool, right_only: bool) -> None:
        self._show = {
            EntryStatus.SAME: same,
            EntryStatus.DIFFERENT: different,
            EntryStatus.LEFT_ONLY: left_only,
            EntryStatus.RIGHT_ONLY: right_only,
            EntryStatus.ERROR: True,
        }
        self.beginResetModel()
        self._apply_filter()
        self.endResetModel()

    def _apply_filter(self) -> None:
        self._root.vis = self._root.visible_children(self._show)

    # ---- QAbstractItemModel ----
    def index(self, row: int, column: int, parent: QModelIndex = QModelIndex()) -> QModelIndex:
        if parent.isValid():
            node = parent.internalPointer()
        else:
            node = self._root
        if 0 <= row < len(node.vis):
            return self.createIndex(row, column, node.vis[row])
        return QModelIndex()

    def parent(self, index: QModelIndex) -> QModelIndex:
        if not index.isValid():
            return QModelIndex()
        node = index.internalPointer()
        p = node.parent
        if p is None or p is self._root:
            return QModelIndex()
        grand = p.parent or self._root
        row = grand.vis.index(p) if p in grand.vis else 0
        return self.createIndex(row, 0, p)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.column() > 0:
            return 0
        node = parent.internalPointer() if parent.isValid() else self._root
        return len(node.vis)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(COLUMNS)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or self._result is None:
            return None
        row: AlignedRow = index.internalPointer().row
        if role == Qt.ItemDataRole.DisplayRole:
            col = index.column()
            if col == 0:
                return row.name
            if col == 1:
                return "●" if row.left is not None else ""
            if col == 2:
                return "●" if row.right is not None else ""
            if col == 3:
                if row.is_dir and row.has_diff_below:
                    return "含差异"
                return STATUS_TEXT.get(row.status, "")
            if col == 4:
                sizes = [
                    e.size for e in (row.left, row.right)
                    if e is not None and not e.is_dir and e.size >= 0
                ]
                return format_size(max(sizes)) if sizes else ""
            if col == 5:
                for e in (row.left, row.right):
                    if e is not None and e.mtime_ns:
                        return time.strftime("%Y-%m-%d %H:%M", time.localtime(e.mtime_ns / 1e9))
                return ""
        if role == Qt.ItemDataRole.ForegroundRole:
            if row.is_dir and row.has_diff_below:
                return QColor(DIFF_BELOW_COLOR)
            c = STATUS_COLOR.get(row.status)
            return QColor(c) if c else None
        return None

    def headerData(self, section: int, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return COLUMNS[section]
        return None

    def index_of_relpath(self, rel: str) -> QModelIndex:
        node = self.nodes.get(rel)
        if node is None or node.parent is None:
            return QModelIndex()
        p = node.parent
        if node not in p.vis:
            return QModelIndex()
        return self.createIndex(p.vis.index(node), 0, node)


class FolderView(QTreeView):
    open_text_compare = Signal(str, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._model = FolderDiffModel(self)
        self.setModel(self._model)
        self.setExpandsOnDoubleClick(False)
        self.setRootIsDecorated(True)
        self.doubleClicked.connect(self._on_double)
        # 按需重载(Task 8):待恢复的展开/选中快照,在下次 set_result 后消费
        # (expanded=捕获时已展开的目录;known_dirs=捕获时已存在的目录,
        #  用于区分「用户折叠」与「捕获后新增」的目录)
        self._pending_restore: tuple[set[str], set[str], list[str], str | None] | None = None

    def begin_state_capture(self) -> None:
        """捕获当前展开/选中状态;下一次 set_result 后恢复(供 reload)。"""
        self._pending_restore = self._capture_state()

    def _capture_state(self) -> tuple[set[str], set[str], list[str], str | None]:
        expanded: set[str] = set()
        known_dirs: set[str] = set()
        for rel, node in self._model.nodes.items():
            if node.row is None or not node.row.is_dir:
                continue
            known_dirs.add(rel)
            idx = self._model.index_of_relpath(rel)
            if idx.isValid() and self.isExpanded(idx):
                expanded.add(rel)
        selected = [
            i.internalPointer().row.relpath
            for i in self.selectionModel().selectedRows()
            if i.isValid() and i.internalPointer() is not None
        ]
        cur = self.currentIndex()
        current = (
            cur.internalPointer().row.relpath
            if cur.isValid() and cur.internalPointer() is not None
            else None
        )
        return expanded, known_dirs, selected, current

    def _restore_state(self, state: tuple[set[str], set[str], list[str], str | None]) -> None:
        expanded, known_dirs, selected, current = state
        # set_result 已 expandAll:仅把「捕获时已存在且处于折叠状态」的目录重新折叠;
        # 捕获后才出现的新目录(不在 known_dirs 中)保持展开
        for rel, node in self._model.nodes.items():
            if node.row is None or not node.row.is_dir:
                continue
            idx = self._model.index_of_relpath(rel)
            if not idx.isValid():
                continue  # 被过滤隐藏的目录无从展开/折叠,跳过
            if rel in expanded or rel not in known_dirs:
                self.expand(idx)
            else:
                self.collapse(idx)
        flags = (
            QItemSelectionModel.SelectionFlag.Select
            | QItemSelectionModel.SelectionFlag.Rows
        )
        sel_model = self.selectionModel()
        for rel in selected:  # 仅恢复仍存在(且可见)的行
            idx = self._model.index_of_relpath(rel)
            if idx.isValid():
                sel_model.select(idx, flags)
        if current is not None:
            idx = self._model.index_of_relpath(current)
            if idx.isValid():
                self.setCurrentIndex(idx)

    def set_result(self, result: FolderDiffResult) -> None:
        self._model.set_result(result)
        self.expandAll()
        pending, self._pending_restore = self._pending_restore, None
        if pending is not None:
            self._restore_state(pending)

    def set_filter(self, same: bool, different: bool, left_only: bool, right_only: bool) -> None:
        self._model.set_filter(same, different, left_only, right_only)
        self.expandAll()

    def _on_double(self, index: QModelIndex) -> None:
        if not index.isValid() or self._model.result is None:
            return
        row: AlignedRow = index.internalPointer().row
        if row.is_dir or row.status is EntryStatus.ERROR:
            return
        if row.left is not None and row.right is not None:
            lp = os.path.join(self._model.result.left_root, *row.relpath.split("/"))
            rp = os.path.join(self._model.result.right_root, *row.relpath.split("/"))
            self.open_text_compare.emit(lp, rp)
