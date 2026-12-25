"""会话抽象:SessionKind/SideSource/渲染路由与各会话容器(一期规格 §3 + 10A 会话模型修订)。

10A 修订:文件比较(TEXT)= 两侧真实文件(含文件夹下钻);文本比较(TEXT_COMPARE)=
每侧来源三选一(文件/粘贴板/空白),按 is_rich_route 自动选富视图或编辑器视图。
一期 BLANK_TEXT / FILE_CLIP 移除,能力并入 TEXT_COMPARE。
"""
from __future__ import annotations

import os
from enum import Enum
from typing import TYPE_CHECKING, NamedTuple

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from ..app.loader import load_text_side
from ..app.scratch import cleanup_scratch
from ..core.rules.ruleset import BUILT_IN, RuleSet
from ..core.types import CompareOptions, DiffOptions
from .address_bar import AddressBar, source_label
from .folder_view import FolderView
from .folding import FoldController, build_fold_segments
from .text_view import TextCompareView
from .theme import ViewColors
from .triple_view import TripleTextView

if TYPE_CHECKING:
    from .blank_text_view import TextEditorView


class SessionKind(Enum):
    FOLDER = "folder"
    TEXT = "text"  # 文件比较:两侧真实文件(含文件夹下钻会话)
    TEXT_COMPARE = "text_compare"  # 文本比较:每侧来源三选一(文件/粘贴板/空白)
    IMAGE = "image"
    TRIPLE = "triple"  # 三方文件比较:三个真实文件,左=基准(10C)
    TABLE = "table"  # 表格比较:CSV/TSV 双文件(phase2 §5)
    HEX = "hex"  # 十六进制比较:双二进制文件(phase3 §5)


class SideSource(NamedTuple):
    """一侧来源:kind ∈ {file, clipboard, blank}。

    file → value=真实文件路径;clipboard → value=接受时快照文本;blank → value=scratch 路径。
    二元组形态与旧 ("file", path)/("clipboard", text) 参数兼容([0]/[1] 取用不变)。
    """

    kind: str
    value: str = ""

    @classmethod
    def file(cls, path: str) -> SideSource:
        return cls("file", path)

    @classmethod
    def clipboard(cls, text: str) -> SideSource:
        return cls("clipboard", text)

    @classmethod
    def blank(cls, scratch_path: str) -> SideSource:
        return cls("blank", scratch_path)


def is_rich_route(l_src: SideSource, r_src: SideSource) -> bool:
    """渲染路由纯函数:双文件 → 富视图;任一侧 clipboard/blank → 编辑器视图。"""
    return l_src.kind == "file" and r_src.kind == "file"


def dominant_eol(text: str) -> str:
    """主流换行样式(终审 I1):\r\n 严格多于孤立 \n → "\r\n",否则 "\n"。

    保存还原的基准(Qt 缓冲一律 \n 域);混合换行按主流样式归一(申报语义),
    无换行/纯 LF/纯孤 \r → "\n"。
    """
    crlf = text.count("\r\n")
    return "\r\n" if crlf > text.count("\n") - crlf else "\n"


class SessionView(QWidget):
    statusMessage = Signal(str)
    rerunRequested = Signal()
    openTextCompare = Signal(str, str)

    can_diff_nav = False
    can_filter = False
    can_reload = False
    # 构造期(信号未接线)产生的状态提示暂存;主窗口接线后补发一次
    pending_status: str | None = None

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

    def report_status(self, msg: str) -> None:
        """状态提示:构造期先暂存(pending_status),接线后由主窗口补发。"""
        self.pending_status = msg
        self.statusMessage.emit(msg)


class FolderSession(SessionView):
    """文件夹比较会话:持有 FolderView、过滤状态与重扫参数。"""

    can_filter = True
    can_reload = True

    openImageCompare = Signal(str, str)  # 四期 T7:图片扩展名下钻直建图片会话(主窗接线)
    # 五期任务行级操作转发:行级复制(预演)与加入忽略列表(会话级/用户级)
    copyRowsRequested = Signal(object, str)
    ignoreRowsRequested = Signal(object, str)

    def __init__(self, colors: ViewColors, rules: RuleSet | None = None) -> None:
        super().__init__(SessionKind.FOLDER, "文件夹比较")
        self.folder_view = FolderView(self, colors=colors)
        # 顶部地址条(五期追加 §8.2):左右根地址,换根后刷新
        self.address_bar = AddressBar(2)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.address_bar)
        lay.addWidget(self.folder_view)
        self._filter_state = (True, True, True, True)
        # 重扫参数(Task 2 主窗口填充);私有属性直写,避免 setter 在另一侧尚未
        # 初始化时刷新地址条
        self._left_root = ""
        self._right_root = ""
        # 创建时(首扫)钉住的比较选项(_start_folder_scan 填充);F5 重扫沿用,
        # 不随选项对话框默认值漂移(同 TextCompareSession.opt/TripleSession.opt 语义)
        self.opt: CompareOptions | None = None
        # 扫描面快照(四期 T7):包含子目录/忽略代码页,首扫与 opt 同处钉住;
        # F5 重扫沿用,不随选项对话框默认值漂移
        self.recursive = True
        self.ignore_codepage = False
        # 忽略规则快照(五期任务):创建时钉住;选项对话框/右键加入经主窗更新本属性,
        # F5 重新加载后生效。默认无自定义排除(BUILT_IN["default"])
        self.rules = rules if rules is not None else BUILT_IN["default"]
        # 拖放重设根目录 → 下次 rerun 前需主窗口确认(Task 9)
        self._confirm_rescan = False
        # 拖放已替换的 (side, 旧根):拒绝确认时回滚用;接受后清除
        self._pending_root: tuple[str, str] | None = None
        self._drop_cancelled = False
        self.setAcceptDrops(True)
        self.folder_view.open_text_compare.connect(self.openTextCompare)
        self.folder_view.open_image_compare.connect(self.openImageCompare)  # 四期 T7
        self.folder_view.status_hint.connect(self.statusMessage)  # 下钻提示转状态栏
        self.folder_view.copy_rows_requested.connect(self.copyRowsRequested)  # 五期任务
        self.folder_view.ignore_rows_requested.connect(self.ignoreRowsRequested)

    @property
    def left_root(self) -> str:
        return self._left_root

    @left_root.setter
    def left_root(self, value: str) -> None:
        self._left_root = value
        self._refresh_addresses()

    @property
    def right_root(self) -> str:
        return self._right_root

    @right_root.setter
    def right_root(self, value: str) -> None:
        self._right_root = value
        self._refresh_addresses()

    def _refresh_addresses(self) -> None:
        """地址条刷新:两侧根目录原文(左→右)。"""
        self.address_bar.set_addresses((self._left_root, self._right_root))

    @property
    def filter_state(self) -> tuple[bool, bool, bool, bool]:
        return self._filter_state

    @filter_state.setter
    def filter_state(self, value: tuple[bool, bool, bool, bool]) -> None:
        self._filter_state = value
        self.folder_view.set_filter(*value)

    def set_result(self, result) -> None:
        self.folder_view.set_result(result)

    def set_colors(self, colors: ViewColors) -> None:
        """颜色定制广播(四期 T5):转发 FolderView(模型重置刷新,展开态恢复)。"""
        self.folder_view.set_colors(colors)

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


class TextCompareSession(SessionView):
    """文本比较会话(TEXT_COMPARE 三源)/ 文件比较会话(TEXT 双文件,含下钻)。

    渲染路由 is_rich_route:双 file → TextCompareView(worker 重比,支持差异导航);
    任一侧 clipboard/blank → TextEditorView(视图内 300ms 防抖实时 diff)。
    blank 侧背后是 scratch 临时文件,由本会话持有并在关闭/该侧换源时清理。

    编辑模式状态机(Task 3):view_mode ∈ {browse, editing}。富路由会话可经主窗
    (F4/工具栏)切入 editing:重建 TextEditorView 且全部侧解锁;回 browse 时主窗
    立即重比刷新。脏跟踪委托当前 TextEditorView(dirtyChanged 翻转时转发)。
    """

    dirtyChanged = Signal(bool)  # 编辑器视图脏状态翻转(主窗据此刷新 ● 标题)

    def __init__(
        self,
        colors: ViewColors,
        l_src: SideSource,
        r_src: SideSource,
        *,
        kind: SessionKind = SessionKind.TEXT_COMPARE,
        title: str = "",
        rules=None,
        opt: DiffOptions | None = None,
        detect_moves: bool = False,
        similar_lines: bool = False,
    ) -> None:
        super().__init__(kind, title)
        self._colors = colors
        self.l_src = l_src
        self.r_src = r_src
        self.opt = opt if opt is not None else DiffOptions()
        self.rules = rules  # 富视图 worker 规则;编辑器路由视图内同规则实时 diff
        # 比较策略快照(四期 T7,创建时由主窗钉住):worker 重比经 _text_task
        # 透传 compare(detect_moves=/similar_pairs=);F5 重比沿用,不随默认值漂移
        self.detect_moves = bool(detect_moves)
        self.similar_lines = bool(similar_lines)
        self.text_view: TextCompareView | None = None
        self.editor_view: TextEditorView | None = None
        # 语法高亮(Task 2):开关默认开;_hl_lang 为富视图统一语言(取左,见 _apply_languages)
        self._hl_on = True
        self._hl_lang: str | None = None
        # 编辑模式状态机(Task 3):browse(默认)/editing(仅富路由会话经主窗切换)
        self.view_mode = "browse"
        # 两侧原文缓存(worker done 由主窗回填;进编辑态缺失时 _read_file 兜底)
        self._text_cache: dict[str, str] = {}
        # 各侧装载编码(_text_done 回填;Task 4 另存为用)
        self._encodings: dict[str, str] = {}
        # 各侧主流换行样式(终审 I1:_load_side_text/_text_done 回填;保存还原用)
        self._eols: dict[str, str] = {}
        # blank 侧 scratch 目录(按侧记;blank 的 value 即 scratch 文件路径)
        self._scratch_dirs: dict[str, str] = {}
        for side, src in (("left", l_src), ("right", r_src)):
            if src.kind == "blank" and src.value:
                self._scratch_dirs[side] = os.path.dirname(src.value)
        # 拖放接线钩子:handle_drop 换源后由主窗口负责重比/状态提示
        self._drop_handler = None
        # TEXT_COMPARE 换文件来源前的确认钩子(「切换该侧来源为文件?」),主窗口注入
        self._confirm_switch = None
        # 编辑态拖放门禁钩子(终审 C1):is_editing 时 handle_drop 先经此三选确认
        # (保存并继续/放弃/取消),主窗口注入(复用 _confirm_discard)
        self._confirm_editing_drop = None
        # 折叠相同段(Task 5):控制器随会话持有,富视图经 attach_fold 共享同一实例;
        # _fold_threshold 记录上次应用阈值(None=尚未应用,set_result 不自动折叠)
        self.fold = FoldController([])
        self._fold_threshold: int | None = None
        # 显示控制(Task 6):默认全关;主窗创建钩子/选项广播会覆盖并缓存
        self._display_opts = (False, False, 4)
        # 行号开关(五期菜单细化):默认开 = 旧行为;仅富视图消费(编辑器路由只缓存)
        self._show_lineno = True
        # 行内差异选项(四期 T7):粒度/显示开关缓存(路由重建重放);Tab 空格同理
        self._inline_opts = ("word", True)
        self._tab_spaces = False
        # 顶部地址条(五期追加 §8.2):file 侧显示真实路径,其余占位文案;换源后刷新
        self.address_bar = AddressBar(2)
        lay = self.layout()
        if lay is None:
            lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.address_bar)
        self._refresh_addresses()
        self.setAcceptDrops(True)
        self._build_view()

    # ---- 渲染路由 ----
    @property
    def is_rich(self) -> bool:
        return is_rich_route(self.l_src, self.r_src)

    @property
    def can_diff_nav(self) -> bool:
        return self.text_view is not None

    @property
    def can_reload(self) -> bool:
        if self.text_view is not None:
            return True  # 富视图:worker 按参数重比
        # 编辑器视图:含 file/clipboard 侧才有重载语义(双空白 = 内容即所见)
        return any(s.kind in ("file", "clipboard") for s in (self.l_src, self.r_src))

    def _build_view(self, editing: bool = False, payloads: dict | None = None) -> None:
        lay = self.layout()
        if lay is None:
            lay = QVBoxLayout(self)
            lay.setContentsMargins(0, 0, 0, 0)
        old = getattr(self, "_view", None)
        if old is not None:
            lay.removeWidget(old)
            old.deleteLater()
        if self.is_rich and not editing:
            self.editor_view = None
            self.text_view = TextCompareView(self._colors, self)
            self.text_view.status_message.connect(self.statusMessage)
            self.text_view.attach_fold(self.fold)  # Task 5:折叠投影接线(共享控制器)
            self._view = self.text_view
        else:
            # 延迟导入:blank_text_view 反向依赖 SessionView,避免循环(同 path_row 模式)
            from .blank_text_view import TextEditorView

            self.text_view = None
            self.editor_view = TextEditorView(
                self._colors,
                payloads["left"] if payloads else self._payload("left"),
                payloads["right"] if payloads else self._payload("right"),
                rules=self.rules,
            )
            self.editor_view.statusMessage.connect(self.statusMessage)
            self.editor_view.dirtyChanged.connect(self.dirtyChanged)  # Task 3:脏转发
            self._view = self.editor_view
        lay.addWidget(self._view)
        self._apply_languages()  # Task 2:按各侧来源设置语法高亮语言(含编辑态重建后的重套)
        self._apply_display()  # Task 6:新建/切换路由的视图按会话缓存值套用显示控制
        self._apply_lineno()  # 五期:行号开关随路由重建重放(仅富路由有视图)
        self._apply_inline()  # 四期 T7:行内差异粒度/开关按会话缓存值重放(富视图)
        self._apply_tab_spaces()  # 四期 T7(评审 I1):编辑器重建后重放 Tab 空格缓存

    # ---- 编辑模式状态机(Task 3) ----
    @property
    def is_editing(self) -> bool:
        return self.view_mode == "editing"

    @property
    def is_dirty(self) -> bool:
        """仅编辑态可脏:委托当前编辑器视图(浏览态恒干净)。"""
        return self.is_editing and self.editor_view is not None and self.editor_view.is_dirty

    def mark_clean(self) -> None:
        """主窗确认「放弃修改」后调用:清脏标记(视图销毁前)。"""
        if self.editor_view is not None:
            self.editor_view.mark_clean()

    # ---- 保存与复制到对侧(Task 4,Ctrl+S / →← 按钮经主窗转发) ----
    def save_side(self, side: str) -> str:
        """保存该侧:file 写回原文件,blank 走「另存为…」,clipboard 无保存目标。

        file 侧按 worker 回填的探测编码写回(_encodings;未回填时兜底 utf-8);
        换行样式保留(终审 I1):Qt 缓冲一律 \n 域,落盘前还原装载记录的主流
        EOL(_eols;混合换行按主流归一 —— 申报语义),CRLF 文件不再被改写为 LF;
        newline="" 全程不做平台换行翻译。blank 侧弹另存为对话框(取消/拒绝覆盖
        → cancelled),键入内容原样落盘。返回 "saved"/"saved-as"/"cancelled"/
        "no-target"/"failed";成功即同步原文缓存并回写该侧基线分量
        (Fix round 2:脏 = texts() vs 基线的状态计算,只净该侧 —— 另一侧
        未保存编辑不受影响,部分失败时整视图仍脏受 ● 保护)。
        """
        src = self._side_src(side)
        if src.kind == "clipboard" or self.editor_view is None:
            return "no-target"  # 粘贴板侧无写回目标 / 浏览态无编辑器文本可保存
        if src.kind == "file" and side not in self._text_cache:
            # 终审 C2 防线(纵深防御):从未成功读取的 file 侧拒绝写回 ——
            # 缓冲可能是陈旧/空内容,写回会覆盖或截断磁盘上的原文件。
            self.report_status("该侧文件未能读取,已拒绝保存")
            return "failed"
        text = self.editor_view.texts()[0 if side == "left" else 1]
        if src.kind == "blank":
            if self.editor_view.save_as(side) is None:  # 另存为对话框取消/拒绝覆盖
                return "cancelled"
            write_text = text  # 用户键入内容无原始 EOL 可循 → 缓冲原样落盘(申报语义)
        else:
            write_text = text
            if self._eols.get(side, "\n") == "\r\n":
                # 终审 I1 换行样式保留:Qt 缓冲一律 \n 域(QPlainTextEdit 归一),
                # 落盘前还原装载时记录的主流样式(混合换行按主流归一,申报语义)
                write_text = text.replace("\n", "\r\n")
            enc = self._encodings.get(side, "utf-8")
            try:
                with open(src.value, "w", encoding=enc, newline="") as f:
                    f.write(write_text)
            except OSError as exc:
                self.report_status(f"保存失败:{exc}")
                return "failed"
        self._text_cache[side] = write_text  # 缓存 = 盘上真实文本(CRLF 侧为 \r\n 域)
        self.editor_view.set_side_baseline(side, text)  # 基线 = 缓冲(\n 域);另一侧脏状态独立保留
        return "saved-as" if src.kind == "blank" else "saved"

    def copy_side(self, side: str) -> str:
        """该侧光标行/选区复制到对侧映射位置(Task 4)。

        返回视图层三态:"inserted"/"duplicate"(差异已消除,重复复制 no-op)/
        "none"(浏览态无编辑器视图或无从定位)。
        """
        if self.editor_view is None:
            return "none"
        return self.editor_view.copy_to_other_side(side)

    def original_text(self, side: str) -> str | None:
        """进入编辑态前的内存副本;未缓存返回 None。"""
        return self._text_cache.get(side)

    def set_view_mode(self, mode: str) -> None:
        """browse ↔ editing 切换;editing 载荷全部解锁,文本取缓存(缺失按来源兜底)。

        终审 C2:file 侧缓存缺失且同步读取失败(超大/二进制/消失/IO)→ 拒绝进入
        (留在 browse,逐侧状态提示)—— 绝不缓存/加载 ""(否则 Ctrl+S 会以空
        缓冲写回原文件,把原文件截断为 0 字节)。
        """
        if mode == self.view_mode:
            return
        if mode == "editing":
            payloads: dict[str, tuple[bool, str]] = {}
            blocked: list[tuple[str, str]] = []
            for side in ("left", "right"):
                src = self._side_src(side)
                text = self._text_cache.get(side)
                if text is None and src.kind == "file":
                    # 缓存缺失按来源兜底:file 同步读 / clipboard 快照 / blank 空
                    text, err = self._load_side_text(side, src.value)
                    if text is None:
                        blocked.append((side, err))
                        continue  # 读取失败:不缓存 ""(终审 C2)
                    self._text_cache[side] = text
                elif text is None:
                    text = src.value if src.kind == "clipboard" else ""
                payloads[side] = (True, text)  # 编辑态载荷:全部可写
            if blocked:
                for side, err in blocked:
                    label = "左侧" if side == "left" else "右侧"
                    self.report_status(f"{label}文件无法读取,无法进入编辑模式:{err}")
                return  # 拒绝进入:view_mode 保持 browse,原视图原样
            self.view_mode = mode
            self._build_view(editing=True, payloads=payloads)
        else:
            self.view_mode = "browse"
            self._build_view()  # 富路由:重建富视图,主窗随后立即重比刷新

    def _side_src(self, side: str) -> SideSource:
        return self.l_src if side == "left" else self.r_src

    def _set_side_src(self, side: str, src: SideSource) -> None:
        if side == "left":
            self.l_src = src
        else:
            self.r_src = src
        self._refresh_addresses()

    def _refresh_addresses(self) -> None:
        """地址条刷新:两侧被比较对象(file=真实路径,粘贴板/空白=占位文案)。"""
        self.address_bar.set_addresses(
            (
                source_label(self.l_src.kind, self.l_src.value),
                source_label(self.r_src.kind, self.r_src.value),
            )
        )

    def _payload(self, side: str) -> tuple[bool, str]:
        """编辑器视图载荷 (editable, initial_text):file 侧 (False, 内容);clipboard/blank (True, 快照|"")。"""
        src = self._side_src(side)
        if src.kind == "file":
            return (False, self._read_file(side, src.value) or "")
        if src.kind == "clipboard":
            return (True, src.value or "")
        return (True, "")

    def _load_side_text(self, side: str, path: str) -> tuple[str | None, str]:
        """loader 护栏读单侧:成功 (text, "") 并回填探测编码;失败 (None, 原因)。

        与 _read_file 的差别:不报状态 —— 由调用方决定提示口径(set_view_mode
        拒进编辑态用「无法进入编辑模式」,其余走「读取失败」)。
        """
        try:
            text, enc = load_text_side(path, self.opt)
        except Exception as exc:  # noqa: BLE001 — 任何装载失败(大小/二进制/IO)统一降级
            return None, str(exc)
        self._encodings[side] = enc
        self._eols[side] = dominant_eol(text)  # 终审 I1:装载即记录主流换行样式
        return text, ""

    def _read_file(self, side: str, path: str) -> str | None:
        """loader 护栏读文件;失败(None)仅状态栏提示,调用方保留原内容。

        顺带回填该侧探测编码(Task 4 保存用):worker 未回填(_encodings 缺失)时的
        同步兜底读取(F4 进编辑态/换源/F5 重载)也能拿到真实编码,保存不致误写 utf-8。
        """
        text, err = self._load_side_text(side, path)
        if text is None:
            self.report_status(f"读取失败:{err}")
            return None
        return text

    # ---- 结果与外观 ----
    def set_result(self, result) -> None:
        if self.text_view is not None:
            self.text_view.set_result(result)
        self._apply_languages()  # 换源/重比后语言可能变化(Task 2)
        # 尾部重放折叠(Task 5):已应用过阈值时按段起点锚重建投影(首次不自动折叠)
        if self._fold_threshold is not None:
            self.apply_fold(self._fold_threshold)

    # ---- 折叠相同段(Task 5):富路由 only,编辑器路由不折叠 ----
    def apply_fold(self, threshold: int) -> None:
        """按阈值重建折叠段并落地视图投影(≥阈值段收拢;展开态按段起点锚保持)。

        记录阈值供后续 set_result 尾部重放;主窗 _text_done 在结果就绪后按选项
        调用,选项对话框即时预览广播亦复用。
        """
        self._fold_threshold = int(threshold)
        tv = self.text_view
        if tv is None or tv.left.result is None:
            return
        result = tv.left.result
        if result.identical:
            tv.apply_folding([], result.total_rows)  # 全同文件:整文件一段,折叠无意义
            return
        tv.apply_folding(build_fold_segments(result.mapping, int(threshold)),
                         result.total_rows)

    def collapse_all(self) -> None:
        if self.text_view is not None:
            self.text_view.collapse_all()

    def expand_all(self) -> None:
        if self.text_view is not None:
            self.text_view.expand_all()

    def _apply_languages(self) -> None:
        """按各侧来源扩展名设置语法高亮语言(Task 2)。

        富视图两侧共用同一语言:DiffTextView 按侧取行,但语言统一取左栏
        (两侧同为 file 是常态;异类型分栏语言需 DiffTextView 记双语言,按左栏统一)。
        编辑器路由逐侧设置;非 file 侧(clipboard/blank)一律 None。
        """
        from ..core.highlight import detect_language

        def _lang_of(src: SideSource) -> str | None:
            return detect_language(src.value) if src.kind == "file" else None

        langs = {"left": _lang_of(self.l_src), "right": _lang_of(self.r_src)}
        # 文本比较三源(用户报告 BUG):粘贴板/空白侧无扩展名可依 → 沿用文件侧
        # 语言(同会话两侧同类型是常态),否则编辑模式该侧永远无语法颜色。
        fallback = next((v for v in langs.values() if v), None)
        langs = {k: v if v is not None else fallback for k, v in langs.items()}
        self._hl_lang = langs["left"]
        if self.text_view is not None:
            self.text_view.set_language(self._hl_lang if self._hl_on else None)
        if self.editor_view is not None:
            self.editor_view.set_side_language("left", langs["left"])
            self.editor_view.set_side_language("right", langs["right"])

    def set_highlight_enabled(self, on: bool) -> None:
        """语法高亮开关(Task 2):转发当前视图;富视图关 = set_language(None) 缓存原语言。"""
        self._hl_on = bool(on)
        if self.text_view is not None:
            self.text_view.set_language(self._hl_lang if self._hl_on else None)
        if self.editor_view is not None:
            self.editor_view.set_highlight_enabled(self._hl_on)

    # ---- 显示控制(Task 6):空白符号/自动换行/Tab 宽度 ----
    def set_display_options(self, show_ws: bool, wrap: bool, tab_w: int) -> None:
        """转发当前路由视图(免重建);缓存值供路由重建(_build_view)后重放。"""
        self._display_opts = (bool(show_ws), bool(wrap), int(tab_w))
        self._apply_display()

    def _apply_display(self) -> None:
        sw, wr, tw = self._display_opts
        if self.text_view is not None:
            self.text_view.set_display(sw, wr, tw)
        elif self.editor_view is not None:
            self.editor_view.set_display(sw, wr, tw)

    # ---- 行号开关(五期菜单细化):仅富视图有 gutter;编辑器路由只缓存重放 ----
    def set_lineno_visible(self, on: bool) -> None:
        """行号显隐广播:缓存并转发富视图(编辑器路由无 gutter,路由重建后重放)。"""
        self._show_lineno = bool(on)
        self._apply_lineno()

    def _apply_lineno(self) -> None:
        if self.text_view is not None:
            self.text_view.set_show_lineno(self._show_lineno)

    # ---- 行内差异选项 / Tab 空格(四期 T7):沿 set_display_options 广播面 ----
    def set_inline_options(self, granularity: str, show: bool) -> None:
        """行内差异选项广播:缓存并转发富视图(编辑器路由无行内渲染,仅缓存重放)。"""
        self._inline_opts = (str(granularity), bool(show))
        self._apply_inline()

    def _apply_inline(self) -> None:
        g, sh = self._inline_opts
        if self.text_view is not None:
            self.text_view.set_inline_options(g, sh)

    def _apply_tab_spaces(self) -> None:
        """编辑器视图重建后重放 Tab 空格缓存(评审 I1:与 _apply_display/_apply_inline 同构)。"""
        if self.editor_view is not None:
            self.editor_view.set_tab_spaces(self._tab_spaces)

    def set_tab_spaces(self, on: bool) -> None:
        """Tab 键插入空格广播:缓存并转发编辑器视图(富视图只读无 Tab 行为,仅缓存)。"""
        self._tab_spaces = bool(on)
        self._apply_tab_spaces()

    def set_colors(self, colors: ViewColors) -> None:
        """颜色定制广播(四期 T5):缓存(路由重建复用)+ 转发当前路由视图。"""
        self._colors = colors
        if self.text_view is not None:
            self.text_view.set_colors(colors)
        if self.editor_view is not None:
            self.editor_view.set_colors(colors)

    def jump_diff(self, direction: int) -> int | None:
        if self.text_view is None:
            return None
        return self.text_view.jump_diff(direction)

    def copy_selection(self) -> str:
        if self.text_view is None:
            return ""
        return self.text_view.copy_selection()

    def set_font(self, family: str, size: int) -> None:
        if self._view is not None:
            self._view.set_font(family, size)

    # ---- 交换左右窗格(五期菜单细化 Step 4) ----
    def swap_sides(self) -> bool:
        """交换左右来源:脏/编辑态拒绝(返回 False,来源不动)。

        交换 l_src/r_src 与左右分量的缓存(原文/编码/换行样式/scratch 目录),
        刷新地址条并重建视图;富路由由调用方 rerun 重比,编辑器路由重建即生效。
        """
        if self.is_editing or self.is_dirty:
            return False
        self.l_src, self.r_src = self.r_src, self.l_src
        for store in (self._text_cache, self._encodings, self._eols, self._scratch_dirs):
            store["left"], store["right"] = store.get("right"), store.get("left")
        self._refresh_addresses()
        self._build_view()
        return True

    # ---- 重载(F5):file 侧重读(loader 护栏);clipboard 侧重取剪贴板并替换内容;blank no-op ----
    def reload(self, side: str = "both") -> None:
        for s in (("left", "right") if side == "both" else (side,)):
            self._reload_side(s)
        if self.text_view is not None:
            self.rerunRequested.emit()  # 富视图:worker 重比(file 侧经 loader 自然重读)

    def _reload_side(self, side: str) -> None:
        src = self._side_src(side)
        if src.kind == "clipboard":
            text = QApplication.clipboard().text()
            self._set_side_src(side, SideSource.clipboard(text))
            if self.editor_view is not None:
                self.editor_view.set_side_text(side, text)
                self._after_reload_side(side, text)
        elif src.kind == "file" and self.editor_view is not None:
            text = self._read_file(side, src.value)
            if text is not None:
                self.editor_view.set_side_text(side, text)  # 失败保留原内容(仅状态栏提示)
                self._after_reload_side(side, text)
        # blank 侧:无重载语义(内容即所见);富视图 file 侧由 worker 经 loader 重读

    def _after_reload_side(self, side: str, text: str) -> None:
        """编辑器路由重载收尾(Task 4,Fix round 2 修订):仅同步原文缓存。

        「重载语义 = 该侧重置为来源文本」由 set_side_text 的基线分量更新承担
        (内容变化即该侧新基线 → 该侧干净),不再整视图 mark_clean —— 否则另一侧
        未保存编辑会同时失去 ● 保护(Fix round 2 修订前的静默丢失窗口)。
        缓存同步仍必须:编辑态 F5 跳过 worker(reload 仅在 text_view 为 None 时
        免 rerun),_text_cache 不同步则后续以陈旧缓存为基线的比较会把磁盘新内容
        误报为脏。
        """
        self._text_cache[side] = text

    # ---- 拖放:文件 → 该半区换源;文件夹 → 不支持 ----
    def set_drop_handler(self, handler) -> None:
        """主窗口注入:handle_drop 换源后由主窗口负责重比与状态提示。"""
        self._drop_handler = handler

    def set_confirm_switch(self, hook) -> None:
        """主窗口注入:TEXT_COMPARE 换文件来源前的确认(「切换该侧来源为文件?」)。"""
        self._confirm_switch = hook

    def set_confirm_editing_drop(self, hook) -> None:
        """主窗口注入:编辑态拖放门禁(终审 C1)——脏会话三选确认,True=继续拖放。"""
        self._confirm_editing_drop = hook

    def _confirm_editing_proceed(self) -> bool:
        """编辑态拖放门禁:脏会话经三选确认;未接线(单元测试)不拦截只归一。"""
        if self._confirm_editing_drop is not None:
            return bool(self._confirm_editing_drop())
        return True

    def handle_drop(self, path: str, side: str) -> str:
        if not os.path.isfile(path):
            return "hint-folder-only"
        # 终审 C1:编辑态拖放先经三选确认(脏会话);取消 → 拒绝拖放,零变更
        if self.is_editing and self.editor_view is not None \
                and not self._confirm_editing_proceed():
            return "declined-editing"
        if self.kind is SessionKind.TEXT:
            # 文件比较:拖放 = 该侧重载文件(现行行为)。编辑态须同步编辑器缓冲
            # (终审 C1a:只换来源不动缓冲 → 下次 Ctrl+S 把陈旧缓冲写进新路径,
            # 摧毁被拖入的文件),先读后改 —— 读取失败零变更。
            if self.is_editing and self.editor_view is not None:
                text = self._read_file(side, path)
                if text is None:
                    return "failed-text"
                self._set_side_src(side, SideSource.file(path))
                self.editor_view.set_side_text(side, text)  # 编辑态全侧解锁:仅换内容
                self._text_cache[side] = text  # 原文缓存同步(同 _reload_side 契约)
                self._apply_languages()
                self._after_source_change(side, path)
                return "ok-text"
            self._set_side_src(side, SideSource.file(path))
            self._after_source_change(side, path)
            return "ok-text"
        # 文本比较:确认「切换该侧来源为文件?」→ 是 → 该侧变 file 来源重比较
        if self._confirm_switch is not None and not self._confirm_switch(side, path):
            return "declined-text"
        old = self._side_src(side)
        # 编辑器路由(换源后另一侧仍非 file):先读后改 —— 读取失败零变更
        # (来源/scratch 登记不变,编辑器草稿保留),仅经 _read_file 报「读取失败」状态;
        # 富视图路由仍由 worker 经 loader 读取(失败在其内报告),不在换源前预读。
        text: str | None = None
        if self._side_src("right" if side == "left" else "left").kind != "file":
            text = self._read_file(side, path)
            if text is None:
                return "failed-text"
        self._set_side_src(side, SideSource.file(path))
        if old.kind == "blank":
            self._discard_side_scratch(side)  # 被替换的空白侧 scratch 立即清理
        if self.is_rich and self.editor_view is not None:
            # 双文件 → 升级富视图(旧编辑器废弃)。编辑态先归一浏览态
            # (终审 C1b:残留 view_mode="editing" 且 text_view 非 None →
            # 状态机矛盾,act_edit 文案卡死/act_save 失效),未保存编辑已经门禁处置。
            self.view_mode = "browse"
            self._build_view()
        elif self.editor_view is not None:
            if self.is_editing:
                # 编辑态(终审 C1):全侧解锁保持,仅换该侧内容(同 _reload_side
                # 契约:先读后改、同文跳过);不得锁回只读。
                self.editor_view.set_side_text(side, text)
                self._text_cache[side] = text or ""
            else:
                self.editor_view.set_side_text(side, text, editable=False)
            self._apply_languages()  # 该侧换为 file 来源 → 语法语言随之更新(编辑器路由无 set_result)
        self._after_source_change(side, path)
        return "ok-text"

    def _after_source_change(self, side: str, path: str) -> None:
        if self._drop_handler is not None:
            self._drop_handler(side, path)
        else:
            self.rerunRequested.emit()  # 未接线(单元测试)时的兜底

    def _discard_side_scratch(self, side: str) -> None:
        d = self._scratch_dirs.pop(side, None)
        if d is not None and not cleanup_scratch(d):
            self.report_status("清理临时文件失败")

    def cleanup(self) -> None:
        """tab 关闭:清理 blank 侧 scratch;失败仅状态栏提示。"""
        for d in list(self._scratch_dirs.values()):
            if not cleanup_scratch(d):
                self.report_status("清理临时文件失败")
        self._scratch_dirs.clear()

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
        if result == "declined-text":
            self.statusMessage.emit("已取消切换来源")
        elif result == "declined-editing":
            self.statusMessage.emit("已取消拖放(存在未保存修改)")
        elif result == "hint-folder-only":
            self.statusMessage.emit("此处仅支持拖入文件")
        # ok-text:状态提示由主窗口 _on_text_side_dropped 发出(「已载入拖放文件到…」)
        # failed-text:「读取失败:…」已由 _read_file 报告,零变更不另发成功/取消提示
        ev.acceptProposedAction()


class TripleSession(SessionView):
    """三方文件比较会话(TRIPLE,10C):paths=(a,b,c),a=左栏基准 / b=中栏 / c=右栏。

    富视图 TripleTextView 由 worker 重比(loader 护栏逐侧读,单侧二进制/超大 →
    既有一侧失败路径);F5 重载 = 三侧经 worker 全部重读(side 参数忽略)。
    """

    can_diff_nav = True
    can_reload = True

    def __init__(
        self,
        colors: ViewColors,
        paths: tuple[str, str, str],
        *,
        title: str = "",
        rules=None,
        opt: DiffOptions | None = None,
    ) -> None:
        super().__init__(SessionKind.TRIPLE, title)
        self._colors = colors
        self.paths = tuple(paths)
        self.opt = opt if opt is not None else DiffOptions()
        self.rules = rules  # worker 重比用的行归一化规则(与文本管线一致)
        self.triple_view = TripleTextView(colors, self)
        self.triple_view.status_message.connect(self.statusMessage)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.triple_view)

    def set_result(self, result) -> None:
        self.triple_view.set_result(result)

    def jump_diff(self, direction: int) -> int | None:
        return self.triple_view.jump_diff(direction)

    def copy_selection(self) -> str:
        return self.triple_view.copy_selection()

    def set_font(self, family: str, size: int) -> None:
        self.triple_view.set_font(family, size)

    def set_display_options(self, show_ws: bool, wrap: bool, tab_w: int) -> None:
        """显示控制(Task 6):三栏均为 DiffTextView,继承 set_display。"""
        self.triple_view.set_display(show_ws, wrap, tab_w)

    def set_lineno_visible(self, on: bool) -> None:
        """行号开关(五期菜单细化):三栏均为 DiffTextView,转发 set_show_lineno。"""
        self.triple_view.set_show_lineno(on)

    def set_inline_options(self, granularity: str, show: bool) -> None:
        """行内差异选项(四期 T7):三栏均为 DiffTextView,继承 set_inline_options。"""
        self.triple_view.set_inline_options(granularity, show)

    def set_colors(self, colors: ViewColors) -> None:
        """颜色定制广播(四期 T5):缓存 + 转发三栏。"""
        self._colors = colors
        self.triple_view.set_colors(colors)

    def reload(self, side: str = "both") -> None:
        """三方重载:无单侧语义,三侧 file 来源一律经 worker 重读重比。"""
        self.rerunRequested.emit()


class TableSession(SessionView):
    """表格比较会话(TABLE,phase2 §5):params = l/r/delimiter/mode/key_col(+title)。

    两侧均为真实 CSV/TSV 文件,worker 重读重比(F5 = 双侧重读重比,side 参数忽略);
    无差异导航(can_diff_nav=False)、无过滤、无拖放(入口仅首页卡片/新建菜单);
    recents 不进(申报:表格无 recents 键);cleanup 无(scratch 不涉及)。
    """

    can_diff_nav = False
    can_reload = True

    def __init__(self, colors: ViewColors, params: dict) -> None:
        super().__init__(SessionKind.TABLE, params.get("title", "表格比较"))
        self._colors = colors
        self.params = dict(params)
        self.table_view = None
        self._build()
        self.setAcceptDrops(False)  # 表格会话不支持拖放(与文本/文件夹会话不同)

    def _build(self) -> None:
        from .table_view import TableCompareView

        self.table_view = TableCompareView(self._colors, self)
        self.table_view.status_message.connect(self.statusMessage)
        lay = self.layout() or QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.table_view)

    def set_result(self, result) -> None:
        if self.table_view is not None:
            self.table_view.set_result(result)

    def reload(self, side: str = "both") -> None:
        """双侧重读重比:worker 经 parse_table 重读文件,side 参数忽略。"""
        self.rerunRequested.emit()

    def set_font(self, family: str, size: int) -> None:
        if self.table_view is not None:
            self.table_view.set_font(family, size)

    def set_colors(self, colors: ViewColors) -> None:
        """颜色定制广播(四期 T5):缓存 + 转发表格视图。"""
        self._colors = colors
        if self.table_view is not None:
            self.table_view.set_colors(colors)


class HexSession(SessionView):
    """十六进制比较会话(phase3 §2/§5):params = l/r 真实文件路径(+title)。

    worker 经 diff_hex 重读重比(F5 = 双侧重读重比,side 参数忽略);结果持有
    两侧 reader(惰性物化行 bytes)——reader 生命周期契约(hex_view 模块
    docstring):换新结果前必须先 close 旧结果(set_result 单点承担),tab 关闭
    时 cleanup() close 当前结果;视图绝不 close。无差异导航(can_diff_nav=False)、
    无过滤、无拖放(入口仅首页第五卡/新建菜单);不参与编辑/折叠/显示控制广播
    (set_display_options/set_highlight_enabled 缺席 → 主窗 hasattr/isinstance
    守卫天然跳过);recents:双路径入 "hex" 键(真实文件,重开可重现)。
    """

    can_diff_nav = False
    can_reload = True

    def __init__(self, colors: ViewColors, params: dict) -> None:
        super().__init__(SessionKind.HEX, params.get("title", "十六进制比较"))
        self._colors = colors
        self.params = dict(params)
        self.hex_view = None
        self._result = None  # 当前 HexDiffResult(持两侧 reader;替换前先 close)
        self._build()
        self.setAcceptDrops(False)  # 十六进制会话不支持拖放(同表格会话)

    def _build(self) -> None:
        from .hex_view import HexCompareView

        self.hex_view = HexCompareView(self._colors, self)
        self.hex_view.status_message.connect(self.statusMessage)
        lay = self.layout() or QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.hex_view)

    # ---- 结果与 reader 生命周期(契约见类 docstring / hex_view 模块 docstring) ----
    @property
    def result(self):
        return self._result

    def set_result(self, result) -> None:
        """换新结果:先 close 旧结果(先关旧再换新)再落视图;set_result(None) 即释放。"""
        old = self._result
        self._result = result
        if old is not None and old is not result:
            old.close()
        if self.hex_view is not None:
            self.hex_view.set_result(result)

    def reload(self, side: str = "both") -> None:
        """双侧重读重比:worker 经 diff_hex 重读文件,side 参数忽略。"""
        self.rerunRequested.emit()

    def set_font(self, family: str, size: int) -> None:
        if self.hex_view is not None:
            self.hex_view.set_font(family, size)

    def set_colors(self, colors: ViewColors) -> None:
        """颜色定制广播(四期 T5):缓存 + 转发十六进制视图。"""
        self._colors = colors
        if self.hex_view is not None:
            self.hex_view.set_colors(colors)

    def cleanup(self) -> None:
        """tab 关闭:close 当前 HexDiffResult(结果持两侧 reader)。"""
        self.set_result(None)
