"""文件夹比较视图:树模型 + 过滤 + 双击下钻(spec §5.2;四期 T7 扩展名路由)。"""
from __future__ import annotations

import fnmatch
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
from PySide6.QtWidgets import QMenu, QTreeView

from ..core.types import AlignedRow, EntryStatus, FolderDiffResult
from .theme import ViewColors, view_colors

COLUMNS = ("名称", "左侧", "右侧", "结果", "大小", "修改时间")

STATUS_TEXT = {
    EntryStatus.SAME: "相同",
    EntryStatus.DIFFERENT: "不同",
    EntryStatus.LEFT_ONLY: "仅左侧",
    EntryStatus.RIGHT_ONLY: "仅右侧",
    EntryStatus.ERROR: "错误",
    EntryStatus.IGNORED: "已忽略",
}

_IGNORED_COLOR = "#9e9e9e"  # 忽略项灰显(有意不走 ViewColors 角色:三处主题冻结面零改动)


def status_color(colors: ViewColors, status: EntryStatus) -> str | None:
    """EntryStatus → folder_status_* 角色色(四期 T4;SAME 无色返回 None)。

    旧硬编码 STATUS_COLOR 字典迁入 ViewColors:值来源改角色,取色逻辑不变。
    """
    m = {
        EntryStatus.DIFFERENT: colors.folder_status_different,
        EntryStatus.LEFT_ONLY: colors.folder_status_left_only,
        EntryStatus.RIGHT_ONLY: colors.folder_status_right_only,
        EntryStatus.ERROR: colors.folder_status_error,
        EntryStatus.IGNORED: _IGNORED_COLOR,
    }
    return m.get(status)


def format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    v = float(n)
    for unit in ("KB", "MB", "GB"):
        v /= 1024
        if v < 1024:
            return f"{v:.1f} {unit}"
    return f"{v:.1f} TB"


def allowed_copy_directions(rows: list[AlignedRow]) -> set[str]:
    """行级复制方向允许集(纯函数):全行可行才启用对应菜单项。

    to_right ⇔ 每行 LEFT_ONLY(文件/目录均可,目录整树展开)或 DIFFERENT 文件;
    to_left 镜像。SAME/ERROR/IGNORED/DIFFERENT 目录(类型冲突)永不可复制。
    """
    to_right, to_left = True, True
    for row in rows:
        if row.status is EntryStatus.LEFT_ONLY:
            to_left = False
        elif row.status is EntryStatus.RIGHT_ONLY:
            to_right = False
        elif row.status is EntryStatus.DIFFERENT and not row.is_dir:
            pass  # DIFFERENT 文件双向可复制(目标侧覆盖,策略在同步对话框选择)
        else:
            return set()  # SAME/ERROR/IGNORED/DIFFERENT 目录混入 → 整组不可复制
    return {d for d, ok in (("to_right", to_right), ("to_left", to_left)) if ok}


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
    def __init__(self, parent=None, colors: ViewColors | None = None) -> None:
        super().__init__(parent)
        self._colors = colors if colors is not None else view_colors("light")
        self._root = _Node(None, None)
        self._result: FolderDiffResult | None = None
        self.nodes: dict[str, _Node] = {}
        # 忽略项显隐(五期任务):独立于 4 态 filter_state;默认隐藏
        self._show_ignored = False
        self._show = {
            EntryStatus.SAME: True,
            EntryStatus.DIFFERENT: True,
            EntryStatus.LEFT_ONLY: True,
            EntryStatus.RIGHT_ONLY: True,
            EntryStatus.ERROR: True,
            EntryStatus.IGNORED: self._show_ignored,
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
            EntryStatus.IGNORED: self._show_ignored,  # 4 态过滤不重置忽略项显隐
        }
        self.beginResetModel()
        self._apply_filter()
        self.endResetModel()

    def set_show_ignored(self, on: bool) -> None:
        """忽略项显隐开关(五期任务):切换后 IGNORED 行按新值重过滤。"""
        self._show_ignored = bool(on)
        self._show[EntryStatus.IGNORED] = self._show_ignored
        self.beginResetModel()
        self._apply_filter()
        self.endResetModel()

    def set_colors(self, colors: ViewColors) -> None:
        """新配色套用已有结果(重置刷新;展开态由 FolderView.set_colors 负责恢复)。"""
        self._colors = colors
        self.beginResetModel()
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
                return QColor(self._colors.folder_aggregate)
            c = status_color(self._colors, row.status)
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
    # 四期 T7 下钻路由:图片扩展名命中 → 直建图片会话;二进制命中 → 提示不建会话
    open_image_compare = Signal(str, str)
    status_hint = Signal(str)
    # 五期任务行级操作:rows(list[AlignedRow])+ 方向("to_right"/"to_left")/
    # 忽略级别("session"/"user");主窗接线 SyncDialog 预演与忽略列表落盘
    copy_rows_requested = Signal(object, str)
    ignore_rows_requested = Signal(object, str)

    def __init__(self, parent=None, colors: ViewColors | None = None) -> None:
        super().__init__(parent)
        self._model = FolderDiffModel(self, colors=colors)
        self.setModel(self._model)
        self.setExpandsOnDoubleClick(False)
        self.setRootIsDecorated(True)
        self.doubleClicked.connect(self._on_double)
        # 五期任务:多选 + 右键菜单(行级复制/加入忽略列表)
        self.setSelectionMode(QTreeView.SelectionMode.ExtendedSelection)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)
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

    def set_show_ignored(self, on: bool) -> None:
        self._model.set_show_ignored(on)
        self.expandAll()

    def set_colors(self, colors: ViewColors) -> None:
        """新配色套用已有结果(模型重置刷新;重置会折叠全部 → 展开态先捕获后恢复)。"""
        expanded = [
            rel for rel, node in self._model.nodes.items()
            if node.row is not None and node.row.is_dir
            and (idx := self._model.index_of_relpath(rel)).isValid()
            and self.isExpanded(idx)
        ]
        self._model.set_colors(colors)
        for rel in expanded:
            idx = self._model.index_of_relpath(rel)
            if idx.isValid():
                self.expand(idx)

    def _drilldown_globs(self) -> tuple[list[str], list[str]]:
        """下钻路由扩展名表(四期 T7):沿 load_options 实时读(变更只影响之后的下钻)。

        延迟导入:main_window 反向依赖本模块链(FolderView←session←main_window),
        模块级导入成环;load_options 仅 QSettings 读取,运行期调用无环。
        """
        from .main_window import load_options

        o = load_options()
        image = [g for g in str(o["filetypes/image_exts"]).split() if g]
        binary = [g for g in str(o["filetypes/binary_exts"]).split() if g]
        return image, binary

    def _on_double(self, index: QModelIndex) -> None:
        if not index.isValid() or self._model.result is None:
            return
        row: AlignedRow = index.internalPointer().row
        if row.is_dir or row.status in (EntryStatus.ERROR, EntryStatus.IGNORED):
            return  # 忽略项不参与下钻(不建文本/图片比较会话)
        if row.left is None or row.right is None:
            return
        lp = os.path.join(self._model.result.left_root, *row.relpath.split("/"))
        rp = os.path.join(self._model.result.right_root, *row.relpath.split("/"))
        name = row.relpath.rsplit("/", 1)[-1]
        image_globs, binary_globs = self._drilldown_globs()
        if any(fnmatch.fnmatch(name, g) for g in image_globs):
            self.open_image_compare.emit(lp, rp)  # 图片 → IMAGE 会话直建(主窗接线)
            return
        if any(fnmatch.fnmatch(name, g) for g in binary_globs):
            self.status_hint.emit("二进制文件,请用十六进制比较")  # 不建会话
            return
        self.open_text_compare.emit(lp, rp)  # 其余:文本下钻(现状)

    # ---- 五期任务:右键菜单(行级复制 / 加入忽略列表) ----
    def _selected_rows(self) -> list[AlignedRow]:
        """选中行集;无选区回退光标所在行,再无则空(菜单不弹)。"""
        sel = self.selectionModel().selectedRows()
        rows = [i.internalPointer().row for i in sel
                if i.isValid() and i.internalPointer() is not None]
        if rows:
            return rows
        cur = self.currentIndex()
        if cur.isValid() and cur.internalPointer() is not None:
            return [cur.internalPointer().row]
        return []

    def _on_context_menu(self, pos) -> None:
        if self._model.result is None:
            return  # 无扫描结果(首页)不弹
        rows = self._selected_rows()
        if not rows:
            return  # 空白区不弹
        menu = QMenu(self)
        dirs = allowed_copy_directions(rows)
        act_right = menu.addAction("复制到右侧")
        act_right.setEnabled("to_right" in dirs)
        act_left = menu.addAction("复制到左侧")
        act_left.setEnabled("to_left" in dirs)
        menu.addSeparator()
        ig_menu = menu.addMenu("添加至忽略列表")
        act_ig_session = ig_menu.addAction("会话级别")
        act_ig_user = ig_menu.addAction("用户级别(含新会话)")
        ignorable = any(r.status is not EntryStatus.IGNORED for r in rows)
        for a in (act_ig_session, act_ig_user):
            a.setEnabled(ignorable)
        chosen = menu.exec(self.viewport().mapToGlobal(pos))
        if chosen is act_right:
            self.copy_rows_requested.emit(rows, "to_right")
        elif chosen is act_left:
            self.copy_rows_requested.emit(rows, "to_left")
        elif chosen is act_ig_session:
            self.ignore_rows_requested.emit(rows, "session")
        elif chosen is act_ig_user:
            self.ignore_rows_requested.emit(rows, "user")
