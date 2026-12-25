"""主窗口:多标签会话工作区(Tab)+ 大卡首页 + 菜单/工具栏(一期规格 §3)。"""
from __future__ import annotations

import importlib.metadata
import json
import os
import re
import sys
import tempfile
from dataclasses import replace as dc_replace

from PySide6.QtCore import QSettings, Qt, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QInputDialog,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..app.image_loader import load_image_array
from ..app.launch_args import LaunchError, LaunchRequest, parse_launch_args
from ..app.loader import load_text_side
from ..app.orchestrator import Worker
from ..app.scratch import new_scratch_side, scratch_base
from ..core.diff.engine import compare
from ..core.diff.triple import diff_triple
from ..core.hexdiff import diff_hex
from ..core.image import AlignMode, diff_images
from ..core.rules.ruleset import BUILT_IN, RuleSet
from ..core.scan.scanner import FolderScanner
from ..core.sync import SyncAction
from ..core.table import TableDiffResult, align_tables, parse_table
from ..core.types import CompareMode, CompareOptions, DiffOptions, EntryStatus
from .app_icon import build_icon
from .find_bar import FindBar
from .help_dialogs import ShortcutSheetDialog
from .home import HomeWidget
from .ignore_dialog import IgnorePatternDialog
from .icons import action_icon, card_icon
from .image_view import ImageSessionView
from .options_dialog import OPTION_DEFAULTS, OptionsDialog
from .session import (
    FolderSession,
    HexSession,
    SessionKind,
    SessionView,
    SideSource,
    TableSession,
    TextCompareSession,
    TripleSession,
    dominant_eol,
    is_rich_route,
)
from .setup_dialogs import (
    FileCompareSetupDialog,
    FolderSetupDialog,
    HexSetupDialog,
    TableSetupDialog,
    TextCompareSetupDialog,
    TripleFileSetupDialog,
)
from .sync_dialog import SYNC_MENU_ITEMS, SyncDialog
from .theme import THEMES, THEME_LABELS, apply_theme, view_colors

ORG = "TwinScope"
APP = "TwinScopePy"


def _settings() -> QSettings:
    """统一设置漏斗。设 TWINSCOPE_SETTINGS_DIR=<dir> 时改道 <dir>/settings.ini(IniFormat),
    供独立验收冒烟(不走 pytest)隔离真实用户配置;缺省为用户原生作用域(Windows 注册表)。"""
    d = os.environ.get("TWINSCOPE_SETTINGS_DIR")
    if d:
        os.makedirs(d, exist_ok=True)
        return QSettings(os.path.join(d, "settings.ini"), QSettings.Format.IniFormat)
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


# 最近对比会话(五期):recents/sessions 存 JSON 记录串列表(最新在前,复用 push_recent
# 去重/上限 10;会话级参数仅收可重开面 —— 路径两侧,blank/clipboard 来源不入列)
KIND_LABELS = {
    "folder": "文件夹",
    "text": "文件",
    "text_compare": "文本",
    "image": "图片",
    "hex": "十六进制",
    "table": "表格",
    "triple": "三方",
}


def load_recent_sessions() -> list[dict]:
    out: list[dict] = []
    for s in load_recents("sessions"):
        try:
            rec = json.loads(s)
        except ValueError:
            continue  # 手改/脏数据条目跳过,不影响其余
        if isinstance(rec, dict) and rec.get("kind"):
            out.append(rec)
    return out


def push_recent_session(rec: dict) -> None:
    push_recent("sessions", json.dumps(rec, ensure_ascii=False, sort_keys=True))


def session_label(rec: dict) -> str:
    kind = str(rec.get("kind", ""))
    if kind == "triple":
        paths = [str(rec.get(k, "")) for k in ("a", "b", "c")]
    else:
        paths = [str(rec.get(k, "")) for k in ("l", "r")]
    names = [os.path.basename(p) or p or "?" for p in paths]
    sep = " / " if kind == "triple" else " ⇄ "
    return f"{KIND_LABELS.get(kind, kind or '?')}:{sep.join(names)}"


_TOOLBAR_STYLE_FLAG = {
    "icon": Qt.ToolButtonStyle.ToolButtonIconOnly,
    "icon_text": Qt.ToolButtonStyle.ToolButtonTextBesideIcon,
    "text": Qt.ToolButtonStyle.ToolButtonTextOnly,
}


def load_options() -> dict:
    """读选项(QSettings,带默认值兜底与类型还原;PySide6 6.12 跨实例可能回读字符串)。"""
    s = _settings()
    out = dict(OPTION_DEFAULTS)
    for key, default in OPTION_DEFAULTS.items():
        v = s.value(key, default)
        if isinstance(default, bool):  # bool 先于 int 判断(bool 是 int 子类)
            out[key] = v in (True, "true", "True", 1)
        elif isinstance(default, int):
            out[key] = int(v)
        elif isinstance(default, float):
            out[key] = float(v)
        else:
            out[key] = str(v)
    return out


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("TwinScope 双镜比对(Python 版)")
        self.setWindowIcon(build_icon())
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
        # 查找/替换栏(FR-03-12 子集):底部非模态,默认隐藏,按当前会话路由
        self.find_bar = FindBar()
        self.find_bar.nextRequested.connect(lambda: self._find_step(True))
        self.find_bar.prevRequested.connect(lambda: self._find_step(False))
        self.find_bar.replaceRequested.connect(lambda: self._find_replace(False))
        self.find_bar.replaceAllRequested.connect(lambda: self._find_replace(True))
        self.find_bar.closeRequested.connect(self.find_bar.hide)
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.stack)
        lay.addWidget(self.find_bar)
        self.setCentralWidget(central)
        self.stack.currentChanged.connect(lambda _i: self._update_action_context())
        self.find_bar.hide()

        self.home.cardClicked.connect(self._on_card)
        self.home.homeDropped.connect(self._on_home_drop)
        self.home.recentClicked.connect(self._reopen_session)
        self.home.set_recent_sessions(load_recent_sessions())  # 五期:最近对比会话
        self._build_menus()
        self._build_toolbar()
        self.statusBar().showMessage("就绪")
        self._set_theme(self._theme, save=False)
        self._refresh_icons()  # palette 就绪后重建程序化图标(工具栏+卡片)
        self._apply_options(load_options())  # 启动即套用持久化外观(工具栏样式/字体)
        self._update_action_context()
        self._install_shortcuts()

    # ---- 会话管理 ----
    def _current_session(self) -> SessionView | None:
        if self.stack.currentWidget() is not self.tabs:
            return None  # 首页可见 → 无当前会话(上下文动作随之禁用)
        w = self.tabs.currentWidget()
        return w if isinstance(w, SessionView) else None

    def _add_session(self, view: SessionView) -> int:
        self._sessions.append(view)
        idx = self.tabs.addTab(view, view.title)
        self._wire_session(view)
        if view.pending_status:
            self.statusBar().showMessage(view.pending_status)  # 构造期暂存的状态补发
            view.pending_status = None
        self.stack.setCurrentWidget(self.tabs)
        self.tabs.setCurrentIndex(idx)
        self._update_action_context()
        return idx

    def _close_session(self, index: int) -> bool:
        """关闭标签(脏三选确认);返回是否已关闭(全部关闭据此中断连环弹窗)。"""
        w = self.tabs.widget(index)
        if isinstance(w, SessionView):
            if getattr(w, "is_dirty", False) and not self._confirm_discard(w):
                return False  # 未保存修改且用户取消 → 不关闭
            w.cleanup()
            self._sessions.remove(w)
        self.tabs.removeTab(index)
        if not self._sessions:
            self.home.set_recent_sessions(load_recent_sessions())  # 回首页刷新最近会话
            self.stack.setCurrentWidget(self.home)
        self._update_action_context()
        return True

    def _wire_session(self, view: SessionView) -> None:
        view.statusMessage.connect(lambda m: self.statusBar().showMessage(m))
        view.rerunRequested.connect(lambda v=view: self._rerun_session(v))
        if isinstance(view, TextCompareSession):
            view.dirtyChanged.connect(lambda _d, v=view: self._refresh_tab_title(v))
        if isinstance(view, FolderSession):
            view.openTextCompare.connect(lambda lp, rp: self._create_text_session(
                SideSource.file(lp), SideSource.file(rp),
                kind=SessionKind.TEXT, title_hint=os.path.basename(lp),
            ))
            # 四期 T7 下钻路由:图片扩展名命中 → IMAGE 会话直建(扩展现有入口)
            view.openImageCompare.connect(lambda lp, rp: self._create_image_session(lp, rp))
            # 五期任务行级操作:右键复制 → SyncDialog 仅注入行预演;右键忽略 →
            # 会话级改 rules 快照 / 用户级落 QSettings,均重扫刷新
            view.copyRowsRequested.connect(
                lambda rows, d, v=view: self._run_sync(v, SyncAction(d, "copy"), rows=rows))
            view.ignoreRowsRequested.connect(
                lambda rows, lv, v=view: self._ignore_rows(v, rows, lv))
            view._confirm_rescan = False  # 拖放重设根目录才需要确认,初始无需
        if isinstance(view, TextCompareSession):
            view.set_drop_handler(lambda side, path, v=view: self._on_text_side_dropped(v, side, path))
            view.set_confirm_switch(lambda side, path, v=view: self._confirm_source_switch(v, side, path))
            view.set_confirm_editing_drop(lambda v=view: self._confirm_discard(v))  # 终审 C1:编辑态拖放门禁

    def _title_for(self, kind: SessionKind, base: str) -> str:
        n = self._title_counters.get(kind, 0) + 1
        self._title_counters[kind] = n
        return f"{base} {n}"

    def _update_action_context(self) -> None:
        # 换会话即收栏:查找游标绑定上一会话,跨会话沿用会误命中
        self.find_bar.hide()
        cur = self._current_session()
        self.act_compare.setEnabled(cur is not None)
        self.act_prev_diff.setEnabled(bool(cur and cur.can_diff_nav))
        self.act_next_diff.setEnabled(bool(cur and cur.can_diff_nav))
        self.act_reload.setEnabled(bool(cur and cur.can_reload))
        can_edit = isinstance(cur, TextCompareSession) and cur.is_rich  # Task 3
        self.act_edit.setEnabled(can_edit)
        self.act_edit.setText("退出编辑" if can_edit and cur.is_editing else "编辑")
        # 保存/复制到对侧(Task 4):仅编辑态(存在编辑器视图)可用
        editing = isinstance(cur, TextCompareSession) and cur.is_editing \
            and cur.editor_view is not None
        self.act_save.setEnabled(editing)
        self.act_copy_lr.setEnabled(editing)
        self.act_copy_rl.setEnabled(editing)
        # 折叠全部展开/收起(Task 5):仅富路由浏览态(富视图存在)可用
        can_fold = isinstance(cur, TextCompareSession) and cur.text_view is not None
        self.act_expand_all.setEnabled(can_fold)
        self.act_collapse_all.setEnabled(can_fold)
        is_folder = bool(cur and cur.can_filter)
        # 程序化同步期间阻断 toggled:避免回写 _apply_filter_menu 造成多余重过滤
        for i, act in enumerate(self._filter_actions):
            act.blockSignals(True)
            act.setEnabled(is_folder)
            act.setChecked(cur.filter_state[i] if is_folder else True)
            act.blockSignals(False)
        # 同步(phase5 T2):写操作仅 FolderSession 会话启用(isinstance 显式门控)
        can_sync = isinstance(cur, FolderSession)
        for act in self._sync_actions.values():
            act.setEnabled(can_sync)
        # 分组切换(phase3 T3 增补①):仅 HEX 会话启用;勾选态随当前视图分组同步
        # (HEX 以外其余动作矩阵经能力位/isinstance 守卫天然归位,零改动)
        is_hex = isinstance(cur, HexSession)
        for g, act in self._group_actions.items():
            act.setEnabled(is_hex)
            act.setChecked(is_hex and cur.hex_view.grid.group == g)
        # 查找/替换(五期菜单细化):hex 与文本会话启用——hex 走视图内查找对话框
        # (编辑菜单入口与视图内 Ctrl+F 同 prompt_find 漏斗),文本走底部查找栏;
        # 替换仅编辑器路由(富视图只读)
        rich = isinstance(cur, TextCompareSession) and cur.text_view is not None
        editor = isinstance(cur, TextCompareSession) and cur.editor_view is not None
        self.act_find.setEnabled(is_hex or rich or editor)
        self.act_replace.setEnabled(editor)
        # 撤销/剪贴板族/全选(五期菜单细化 Step 3):编辑器路由会话启用(浏览态
        # blank/clipboard 侧本就可编辑,比 act_save 的 editing 门控宽);复制放宽到
        # 富视图(只读选区复制);转到 = hex / 富视图 / 编辑器。动作禁用时快捷键
        # 不拦截 → 焦点控件(如 find_bar 输入框)仍吃原生按键
        self.act_undo.setEnabled(editor)
        self.act_redo.setEnabled(editor)
        self.act_cut.setEnabled(editor)
        self.act_paste.setEnabled(editor)
        self.act_select_all.setEnabled(editor)
        self.act_copy.setEnabled(editor or rich)
        self.act_goto.setEnabled(is_hex or rich or editor)
        # 交换左右窗格(五期菜单细化 Step 4):Folder(无待确认拖放换根)/文本
        # (非编辑非脏)/Hex/Table/Image(有比较参数)启用;Triple 禁用
        if isinstance(cur, FolderSession):
            can_swap = cur._pending_root is None
        elif isinstance(cur, TextCompareSession):
            can_swap = not cur.is_editing and not cur.is_dirty
        elif isinstance(cur, (HexSession, TableSession, ImageSessionView)):
            can_swap = cur.params is not None
        else:
            can_swap = False
        self.act_swap.setEnabled(can_swap)
        # 窗口组(五期菜单细化 Step 5):关闭随标签数,循环切换需 ≥2 个标签
        n_tabs = self.tabs.count()
        self.act_close_tab.setEnabled(n_tabs > 0)
        self.act_close_all.setEnabled(n_tabs > 0)
        self.act_next_tab.setEnabled(n_tabs > 1)
        self.act_prev_tab.setEnabled(n_tabs > 1)

    def _set_group_current(self, group: int) -> None:
        """分组切换(phase3 T3 增补①):HEX 会话 → HexCompareView.set_group。"""
        cur = self._current_session()
        if isinstance(cur, HexSession):
            cur.hex_view.set_group(group)
        self._update_action_context()  # 勾选态同步

    def _find_menu_open(self) -> None:
        """编辑菜单「查找…」:HEX 会话 → 视图内查找对话框;文本会话 → 底部查找栏。

        与既有快捷键同一漏斗(hex prompt_find / _find_open),门控见
        _update_action_context(hex 或文本会话启用)。
        """
        cur = self._current_session()
        if isinstance(cur, HexSession):
            cur.hex_view.prompt_find()
            return
        self._find_open(False)

    # ---- 编辑路由(五期菜单细化 Step 3):撤销/剪贴板族/全选/转到… ----
    def _edit_focus_widget(self):
        """当前聚焦的文本控件(编辑器/查找栏/地址条输入框);非文本控件 → None。

        撤销外的剪贴板槽先经此分派:焦点在 find_bar 等输入框时按原生控件行为,
        不误路由到会话视图。
        """
        fw = QApplication.focusWidget()
        return fw if isinstance(fw, (QPlainTextEdit, QTextEdit, QLineEdit)) else None

    def _edit_undo(self) -> None:
        """撤销/重作:编辑器路由会话的焦点侧编辑器(富视图只读,动作禁用)。"""
        cur = self._current_session()
        if isinstance(cur, TextCompareSession) and cur.editor_view is not None:
            cur.editor_view.focused_editor().undo()

    def _edit_redo(self) -> None:
        cur = self._current_session()
        if isinstance(cur, TextCompareSession) and cur.editor_view is not None:
            cur.editor_view.focused_editor().redo()

    def _edit_clipboard(self, op: str) -> None:
        """剪切/粘贴:仅作用于焦点文本控件的原生槽,无文本焦点不动作。"""
        fw = self._edit_focus_widget()
        if fw is not None:
            getattr(fw, op)()

    def _edit_copy(self) -> None:
        """复制:焦点文本控件 → 原生 copy;否则当前会话视图选区复制(富视图/三栏)。"""
        fw = self._edit_focus_widget()
        if fw is not None:
            fw.copy()
            return
        cur = self._current_session()
        if cur is not None and hasattr(cur, "copy_selection"):
            text = cur.copy_selection()
            if text:
                QApplication.clipboard().setText(text)

    def _edit_select_all(self) -> None:
        """全选:焦点文本控件原生槽;无文本焦点不动作。"""
        fw = self._edit_focus_widget()
        if fw is not None:
            fw.selectAll()

    def _goto_current(self) -> None:
        """转到…(Ctrl+G 统一入口):hex → 偏移对话框;富视图 → 投影行域;
        编辑器路由 → 焦点侧行首定位。"""
        cur = self._current_session()
        if isinstance(cur, HexSession):
            cur.hex_view.prompt_jump()
            return
        if isinstance(cur, TextCompareSession):
            if cur.text_view is not None:
                n = cur.text_view.left.visible_count()
                row, ok = QInputDialog.getInt(
                    self, "转到行", f"行号(1-{max(1, n)}):", 1, 1, max(1, n))
                if ok:
                    cur.text_view.goto_row(row - 1)
            elif cur.editor_view is not None:
                n = cur.editor_view.focused_editor().blockCount()
                line, ok = QInputDialog.getInt(
                    self, "转到行", f"行号(1-{max(1, n)}):", 1, 1, max(1, n))
                if ok:
                    cur.editor_view.jump_to_line(line)

    def _swap_current(self) -> None:
        """交换左右窗格(五期菜单细化 Step 4):按会话类型对调来源后统一 rerun。

        在途 worker 走 _worker_cleanup 代数守卫,陈旧结果天然丢弃。
        """
        cur = self._current_session()
        if isinstance(cur, FolderSession):
            cur.left_root, cur.right_root = cur.right_root, cur.left_root
        elif isinstance(cur, TextCompareSession):
            if not cur.swap_sides():
                return
        elif isinstance(cur, (HexSession, TableSession)):
            cur.params["l"], cur.params["r"] = cur.params["r"], cur.params["l"]
        elif isinstance(cur, ImageSessionView):
            cur.params = (cur.params[1], cur.params[0])
        else:  # Triple 等不适用:动作禁用,双保险拦截
            return
        cur.rerunRequested.emit()

    # ---- 窗口 / 帮助(五期菜单细化 Step 5) ----
    def _close_current_tab(self) -> None:
        idx = self.tabs.currentIndex()
        if idx >= 0:
            self._close_session(idx)

    def _close_all_tabs(self) -> None:
        # 倒序:移除不位移未关索引;脏标签确认取消 → 中断(避免连环弹窗)
        for i in reversed(range(self.tabs.count())):
            if not self._close_session(i):
                break

    def _cycle_tab(self, delta: int) -> None:
        """标签循环切换(Ctrl+Tab 族);currentChanged → _update_action_context。"""
        n = self.tabs.count()
        if n >= 2:
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + delta) % n)

    def _collect_shortcuts(self) -> list[tuple[str, str]]:
        """快捷键表条目:菜单 QAction(带快捷键的可见项,菜单名分组)+ 视图内 QShortcut。"""
        entries: list[tuple[str, str]] = []
        for menu_act in self.menuBar().actions():
            menu_name = re.sub(r"\s*\(&.\)", "", menu_act.text())  # 去 (&F) 助记符
            for act in menu_act.menu().actions():
                if act.text() and not act.shortcut().isEmpty():
                    entries.append((f"{menu_name} > {act.text()}", act.shortcut().toString()))
        for sc in self.findChildren(QShortcut):
            entries.append(("(视图内)", sc.key().toString()))
        return entries

    def _show_shortcut_sheet(self) -> None:
        ShortcutSheetDialog(self._collect_shortcuts(), self).exec()

    def _open_config_dir(self) -> None:
        """打开配置目录:TWINSCOPE_SETTINGS_DIR 优先;原生作用域无 ini 文件
        (Windows 注册表)→ 状态栏降级提示,不阻塞。"""
        d = os.environ.get("TWINSCOPE_SETTINGS_DIR")
        if d:
            os.makedirs(d, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(d))
            return
        ini = _settings().fileName()
        if ini and os.path.isfile(ini):
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(ini)))
        else:
            self.statusBar().showMessage(
                "当前平台配置存于注册表等原生作用域,无目录可开"
                "(可设环境变量 TWINSCOPE_SETTINGS_DIR 使用 ini 目录)")

    def _open_scratch_dir(self) -> None:
        """打开临时文件目录:scratch 根不存在(尚无空白侧会话)→ 系统临时目录。"""
        base = scratch_base()
        target = base if os.path.isdir(base) else tempfile.gettempdir()
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    def _about(self) -> None:
        try:
            ver = importlib.metadata.version("twinscope")
        except importlib.metadata.PackageNotFoundError:
            ver = "0.1.0"
        QMessageBox.about(self, "关于 TwinScope", f"TwinScope 双镜比对(Python 版)\n版本 {ver}")

    # ---- 新建会话入口(10A 收敛:三卡 = 文件夹比较/文件比较/文本比较) ----
    def _on_card(self, key: str) -> None:
        if key == "folder":
            dlg = FolderSetupDialog(self)
            if dlg.exec() == FolderSetupDialog.DialogCode.Accepted:
                self._create_folder_session(dlg.left_path, dlg.right_path)
        elif key == "text":
            dlg = FileCompareSetupDialog(self)
            if dlg.exec() == FileCompareSetupDialog.DialogCode.Accepted:
                self._create_text_session(
                    SideSource.file(dlg.left_path), SideSource.file(dlg.right_path),
                    kind=SessionKind.TEXT,
                )
        elif key == "compare":
            dlg = TextCompareSetupDialog(self)
            if dlg.exec() == TextCompareSetupDialog.DialogCode.Accepted:
                l_src, r_src = dlg.sources()
                self._create_text_session(l_src, r_src, kind=SessionKind.TEXT_COMPARE)
        elif key == "table":  # 表格比较(phase2 §5):双文件 setup
            dlg = TableSetupDialog(self)
            if dlg.exec() == TableSetupDialog.DialogCode.Accepted:
                self._create_table_session({
                    "l": dlg.left_path,
                    "r": dlg.right_path,
                    "delimiter": dlg.delimiter,
                    "mode": dlg.mode,
                    "key_col": dlg.key_col,
                })
        elif key == "hex":  # 十六进制比较(phase3 §5):双二进制文件 setup
            dlg = HexSetupDialog(self)
            if dlg.exec() == HexSetupDialog.DialogCode.Accepted:
                self._create_hex_session({"l": dlg.left_path, "r": dlg.right_path})
        elif key == "triple":  # 三方文件比较(10C):三路径 setup
            dlg = TripleFileSetupDialog(self)
            if dlg.exec() == TripleFileSetupDialog.DialogCode.Accepted:
                self._create_triple_session(dlg.path_a, dlg.path_b, dlg.path_c)
        elif key == "image":
            self._prompt_image_paths()

    # ---- 首页拖放决策落地(Task 9:决策由 HomeWidget 发出,建会话在此执行) ----
    def _on_home_drop(self, decision: tuple) -> None:
        kind = decision[0]
        if kind == "folder-session":
            self._create_folder_session(decision[1], decision[2])
        elif kind == "text-session":
            self._create_text_session(
                SideSource.file(decision[1]), SideSource.file(decision[2]),
                kind=SessionKind.TEXT,
            )
        elif kind == "setup-folder":
            dlg = FolderSetupDialog(self)
            dlg.combo_left.setEditText(decision[1])  # 预填被拖一侧(默认左)
            accepted = dlg.exec() == FolderSetupDialog.DialogCode.Accepted
            if accepted and dlg.left_path and dlg.right_path:
                self._create_folder_session(dlg.left_path, dlg.right_path)
        elif kind == "setup-text":
            dlg = FileCompareSetupDialog(self)
            dlg.combo_left.setEditText(decision[1])
            accepted = dlg.exec() == FileCompareSetupDialog.DialogCode.Accepted
            if accepted and dlg.left_path and dlg.right_path:
                self._create_text_session(
                    SideSource.file(dlg.left_path), SideSource.file(dlg.right_path),
                    kind=SessionKind.TEXT,
                )
        elif kind == "mixed":
            self.statusBar().showMessage("文件夹与文件不能互相比较")

    # ---- 启动参数路由(Task 10B/10C):消费 parse_launch_args 结果,复用既有创建入口 ----
    def apply_launch_request(self, req: LaunchRequest | LaunchError) -> None:
        """按 kind 建会话;错误/暂缓 kind → critical 后回首页(应用不退出)。

        10C:three_files 落地为三方会话,解析层暂缓文案对该 kind 不再触发
        (文案保留在解析层仅供回退,主路径已死)。
        """
        if isinstance(req, LaunchError):  # 错误文案由解析层单源携带
            QMessageBox.critical(None, "TwinScope", req.message)
            return
        kind, paths = req.kind, req.paths
        if kind == "three_files":  # 三方文件比较:a=左基准 / b=中 / c=右
            self._create_triple_session(paths[0], paths[1], paths[2])
            return
        if req.message:  # 剩余暂缓 kind(three_dirs)→ critical 后回首页
            QMessageBox.critical(None, "TwinScope", req.message)
            return
        if kind == "one_file":  # 文本比较:(file, blank)——file 侧只读预填,blank 侧可实时输入
            self._create_text_session(
                SideSource.file(paths[0]), SideSource.blank(""),
                kind=SessionKind.TEXT_COMPARE,
            )
        elif kind == "two_files":  # 文件比较:双真实文件,立即比较
            self._create_text_session(
                SideSource.file(paths[0]), SideSource.file(paths[1]), kind=SessionKind.TEXT
            )
        elif kind == "one_dir":  # 文件夹 setup 预填该侧(默认左),用户补另一侧
            dlg = FolderSetupDialog(self)
            dlg.combo_left.setEditText(paths[0])
            accepted = dlg.exec() == FolderSetupDialog.DialogCode.Accepted
            if accepted and dlg.left_path and dlg.right_path:
                self._create_folder_session(dlg.left_path, dlg.right_path)
        elif kind == "two_dirs":  # 文件夹会话:立即比较
            self._create_folder_session(paths[0], paths[1])
        # none → 现状(首页)

    # ---- 菜单/工具栏/主题 ----
    def _build_menus(self) -> None:
        m_file = self.menuBar().addMenu("文件(&F)")
        m_new = m_file.addMenu("新建会话")
        self.m_new = m_new  # 工具栏「新建」弹出复用(BUG 修复:不再切首页)
        act_nf = QAction("文件夹比较", self)
        act_nf.setIcon(card_icon("folder"))
        act_nf.triggered.connect(lambda: self._on_card("folder"))
        m_new.addAction(act_nf)
        act_nt = QAction("文件比较", self)
        act_nt.setIcon(card_icon("text"))
        act_nt.triggered.connect(lambda: self._on_card("text"))
        m_new.addAction(act_nt)
        act_ntc = QAction("文本比较", self)
        act_ntc.setIcon(card_icon("compare"))
        act_ntc.triggered.connect(lambda: self._on_card("compare"))
        m_new.addAction(act_ntc)
        act_ntb = QAction("表格比较", self)  # 表格比较(phase2 §5)
        act_ntb.setIcon(card_icon("table"))
        act_ntb.triggered.connect(lambda: self._on_card("table"))
        m_new.addAction(act_ntb)
        act_nhx = QAction("十六进制比较", self)  # 十六进制比较(phase3 §5)
        act_nhx.setIcon(card_icon("hex"))
        act_nhx.triggered.connect(lambda: self._on_card("hex"))
        m_new.addAction(act_nhx)
        act_ntr = QAction("三方文件比较", self)
        act_ntr.setIcon(card_icon("triple"))
        act_ntr.triggered.connect(lambda: self._on_card("triple"))
        m_new.addAction(act_ntr)
        act_ni = QAction("图片比较", self)
        act_ni.setIcon(card_icon("image"))
        act_ni.triggered.connect(lambda: self._on_card("image"))
        m_new.addAction(act_ni)
        m_file.addSeparator()
        # 五期:最近对比会话(展开时动态重建;tooltip 全路径,menu.setToolTipsVisible)
        self.m_recent = m_file.addMenu("最近对比")
        self.m_recent.setToolTipsVisible(True)
        self.m_recent.aboutToShow.connect(self._refresh_recent_menu)
        m_file.addSeparator()
        act_quit = QAction("退出", self)
        act_quit.setShortcut("Ctrl+Q")
        act_quit.triggered.connect(self.close)
        m_file.addAction(act_quit)

        # 编辑菜单(五期菜单细化,WinMerge 同款结构):撤销/剪贴板族/全选作用于
        # 编辑器路由(槽内先查焦点文本控件,防 find_bar 输入框被误路由);
        # 查找/替换统一入口(Ctrl+F/Ctrl+H 自 QShortcut 迁入,与 hex 视图内快捷键
        # 并存语义不变);转到… 统一 hex/文本(hex 视图内 Ctrl+G 已并入);
        # 选项… 自文件菜单迁入(编辑菜单底部同款位)
        m_edit = self.menuBar().addMenu("编辑(&E)")
        self.act_undo = QAction("撤销", self)
        self.act_undo.setShortcut("Ctrl+Z")
        self.act_undo.triggered.connect(self._edit_undo)
        m_edit.addAction(self.act_undo)
        self.act_redo = QAction("重作", self)
        self.act_redo.setShortcut("Ctrl+Y")
        self.act_redo.triggered.connect(self._edit_redo)
        m_edit.addAction(self.act_redo)
        m_edit.addSeparator()
        self.act_cut = QAction("剪切", self)
        self.act_cut.setShortcut("Ctrl+X")
        self.act_cut.triggered.connect(lambda: self._edit_clipboard("cut"))
        m_edit.addAction(self.act_cut)
        self.act_copy = QAction("复制", self)
        self.act_copy.setShortcut("Ctrl+C")
        self.act_copy.triggered.connect(self._edit_copy)
        m_edit.addAction(self.act_copy)
        self.act_paste = QAction("粘贴", self)
        self.act_paste.setShortcut("Ctrl+V")
        self.act_paste.triggered.connect(lambda: self._edit_clipboard("paste"))
        m_edit.addAction(self.act_paste)
        m_edit.addSeparator()
        self.act_select_all = QAction("全选", self)
        self.act_select_all.setShortcut("Ctrl+A")
        self.act_select_all.triggered.connect(self._edit_select_all)
        m_edit.addAction(self.act_select_all)
        m_edit.addSeparator()
        self.act_find = QAction("查找…", self)
        self.act_find.setShortcut("Ctrl+F")
        self.act_find.triggered.connect(self._find_menu_open)
        m_edit.addAction(self.act_find)
        self.act_replace = QAction("替换…", self)
        self.act_replace.setShortcut("Ctrl+H")
        self.act_replace.triggered.connect(lambda: self._find_open(True))
        m_edit.addAction(self.act_replace)
        self.act_goto = QAction("转到…", self)
        self.act_goto.setShortcut("Ctrl+G")
        self.act_goto.triggered.connect(self._goto_current)
        m_edit.addAction(self.act_goto)
        m_edit.addSeparator()
        self.act_opts = QAction("选项…", self)
        self.act_opts.setShortcut("Ctrl+,")
        self.act_opts.triggered.connect(self._open_options)
        m_edit.addAction(self.act_opts)

        m_view = self.menuBar().addMenu("视图(&V)")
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

        # 编辑模式开关(Task 3):富路由文本会话可用;文本随状态切换 编辑↔退出编辑;
        # 同一 QAction 同时挂视图菜单与工具栏(_build_toolbar 追加),F4 走 _install_shortcuts
        self.act_edit = QAction("编辑", self)
        self.act_edit.triggered.connect(self._toggle_edit_mode)
        m_view.addAction(self.act_edit)

        # 折叠相同段(Task 5):全部展开/收起(同一 QAction 挂工具栏,富路由启用)
        self.act_expand_all = QAction("全部展开", self)
        self.act_expand_all.triggered.connect(self._expand_all_current)
        m_view.addAction(self.act_expand_all)
        self.act_collapse_all = QAction("全部收起", self)
        self.act_collapse_all.triggered.connect(self._collapse_all_current)
        m_view.addAction(self.act_collapse_all)

        # 显示开关族(五期菜单细化):即时生效 + 持久化,与选项对话框同键双入口;
        # show_lineno 为五期新键(默认开,仅富视图/三方视图有 gutter),其余复用既有键
        m_view.addSeparator()
        self.act_show_ws = self._view_toggle(m_view, "显示空白字符", "appearance/show_whitespace")
        self.act_show_lineno = self._view_toggle(m_view, "显示行号", "appearance/show_lineno")
        self.act_show_inline = self._view_toggle(m_view, "显示行内差异", "text/show_inline")
        self.act_wrap = self._view_toggle(m_view, "自动换行", "appearance/wrap")
        self.act_syntax = self._view_toggle(m_view, "显示语法高亮", "appearance/syntax")

        # 缩放(五期菜单细化):字号 ±2(6-48 夹紧)落盘并广播,与选项对话框字号同键
        m_view.addSeparator()
        m_zoom = m_view.addMenu("缩放")
        self.act_zoom_in = QAction("放大", self)
        self.act_zoom_in.setShortcuts(["Ctrl++", "Ctrl+="])
        self.act_zoom_in.triggered.connect(lambda: self._zoom(2))
        m_zoom.addAction(self.act_zoom_in)
        self.act_zoom_out = QAction("缩小", self)
        self.act_zoom_out.setShortcut("Ctrl+-")
        self.act_zoom_out.triggered.connect(lambda: self._zoom(-2))
        m_zoom.addAction(self.act_zoom_out)
        self.act_zoom_reset = QAction("重置", self)
        self.act_zoom_reset.setShortcut("Ctrl+0")
        self.act_zoom_reset.triggered.connect(self._zoom_reset)
        m_zoom.addAction(self.act_zoom_reset)

        # 交换左右窗格(五期菜单细化 Step 4):按会话类型对调来源后统一 rerun
        # (门控见 _update_action_context;Triple 不适用)
        m_view.addSeparator()
        self.act_swap = QAction("交换左右窗格", self)
        self.act_swap.triggered.connect(self._swap_current)
        m_view.addAction(self.act_swap)

        # 分组切换(phase3 T3 增补①):HEX 会话字节分组 1/2/4/8 → HexCompareView.set_group;
        # 仅 HEX 会话启用(_update_action_context 门控),勾选态随当前视图分组同步
        m_group = m_view.addMenu("分组")
        self._group_actions: dict[int, QAction] = {}
        for g in (1, 2, 4, 8):
            act = QAction(f"{g} 字节", self)
            act.setCheckable(True)
            act.triggered.connect(lambda _=False, n=g: self._set_group_current(n))
            self._group_actions[g] = act
            m_group.addAction(act)

        m_filter = m_view.addMenu("过滤")
        self._filter_actions: list[QAction] = []
        for label, name in (
            ("相同", "act_f_same"),
            ("差异", "act_f_diff"),
            ("仅左侧", "act_f_left"),
            ("仅右侧", "act_f_right"),
        ):
            act = QAction(label, self)
            act.setCheckable(True)
            act.setChecked(True)
            act.toggled.connect(lambda _=False: self._apply_filter_menu())
            setattr(self, name, act)
            self._filter_actions.append(act)
            m_filter.addAction(act)

        # 主题/工具栏样式(五期重组:移至视图菜单尾部,WinMerge 同款位)
        m_view.addSeparator()
        m_theme = m_view.addMenu("主题")
        self._theme_actions: dict[str, QAction] = {}
        for name in THEMES:
            act = QAction(THEME_LABELS[name], self)
            act.setCheckable(True)
            act.triggered.connect(lambda _=False, n=name: self._set_theme(n))
            self._theme_actions[name] = act
            m_theme.addAction(act)
        m_tb = m_view.addMenu("工具栏样式")
        self._toolbar_style_actions: dict[str, QAction] = {}
        for key, label in (("icon", "仅图标"), ("icon_text", "图标+文字"), ("text", "仅文字")):
            act = QAction(label, self)
            act.setCheckable(True)
            act.triggered.connect(lambda _=False, k=key: self._set_toolbar_style(k))
            self._toolbar_style_actions[key] = act
            m_tb.addAction(act)

        # 工具菜单(五期菜单细化):同步(phase5 T2)自视图菜单迁入——WinMerge
        # 「合并(M)」菜单的对应位;四动作×双方向 8 项,文案与 SyncAction 映射
        # 单一事实源 SYNC_MENU_ITEMS(sync_dialog 模块),触发 → SyncDialog 预演/执行
        m_tools = self.menuBar().addMenu("工具(&T)")
        m_sync = m_tools.addMenu("同步")
        self._sync_menu = m_sync
        self._sync_actions: dict[str, QAction] = {}
        for key, label, _action in SYNC_MENU_ITEMS:
            act = QAction(label, self)
            act.triggered.connect(lambda _=False, k=key: self._open_sync_dialog(k))
            self._sync_actions[key] = act
            m_sync.addAction(act)

        # 窗口菜单(五期菜单细化 Step 5):标签生命周期与循环切换
        m_window = self.menuBar().addMenu("窗口(&W)")
        self.act_close_tab = QAction("关闭标签", self)
        self.act_close_tab.setShortcut("Ctrl+W")
        self.act_close_tab.triggered.connect(self._close_current_tab)
        m_window.addAction(self.act_close_tab)
        self.act_close_all = QAction("全部关闭", self)
        self.act_close_all.triggered.connect(self._close_all_tabs)
        m_window.addAction(self.act_close_all)
        m_window.addSeparator()
        self.act_next_tab = QAction("下一个标签", self)
        self.act_next_tab.setShortcut("Ctrl+Tab")
        self.act_next_tab.triggered.connect(lambda: self._cycle_tab(1))
        m_window.addAction(self.act_next_tab)
        self.act_prev_tab = QAction("上一个标签", self)
        self.act_prev_tab.setShortcut("Ctrl+Shift+Tab")
        self.act_prev_tab.triggered.connect(lambda: self._cycle_tab(-1))
        m_window.addAction(self.act_prev_tab)

        # 帮助菜单(五期菜单细化 Step 5):快捷键一览/配置与临时目录/关于
        m_help = self.menuBar().addMenu("帮助(&H)")
        self.act_shortcuts = QAction("快捷键一览", self)
        self.act_shortcuts.setShortcut("F1")
        self.act_shortcuts.triggered.connect(self._show_shortcut_sheet)
        m_help.addAction(self.act_shortcuts)
        self.act_config_dir = QAction("打开配置目录", self)
        self.act_config_dir.triggered.connect(self._open_config_dir)
        m_help.addAction(self.act_config_dir)
        self.act_scratch_dir = QAction("打开临时文件目录", self)
        self.act_scratch_dir.triggered.connect(self._open_scratch_dir)
        m_help.addAction(self.act_scratch_dir)
        m_help.addSeparator()
        self.act_about = QAction("关于", self)
        self.act_about.triggered.connect(self._about)
        m_help.addAction(self.act_about)

    def _build_toolbar(self) -> None:
        tb = self.addToolBar("主工具栏")
        tb.setMovable(False)
        act_home = QAction("新建", self)
        # BUG 修复(用户报告):原实现 stack.setCurrentWidget(home)——有会话时把
        # QStackedWidget 切到首页,tabs 整体隐藏且无返回路径,用户视角=会话全部丢失
        # (违反 FR-01-07「有会话时首页让位」)。改为弹出新建会话菜单,不打断当前标签。
        act_home.triggered.connect(self._on_toolbar_new)
        tb.addAction(act_home)
        self.act_compare = QAction("比较", self)
        self.act_compare.triggered.connect(self._run_current_compare)
        tb.addAction(self.act_compare)
        tb.addAction(self.act_edit)  # 编辑模式(Task 3):与视图菜单共用同一 QAction
        # 保存与复制到对侧(Task 4):仅编辑态启用(_update_action_context 门控)
        self.act_save = QAction("保存", self)
        self.act_save.triggered.connect(lambda: self._save_current())
        tb.addAction(self.act_save)
        self.act_copy_lr = QAction("→ 复制到右侧", self)
        self.act_copy_lr.triggered.connect(lambda: self._copy_to_other_side("left"))
        tb.addAction(self.act_copy_lr)
        self.act_copy_rl = QAction("← 复制到左侧", self)
        self.act_copy_rl.triggered.connect(lambda: self._copy_to_other_side("right"))
        tb.addAction(self.act_copy_rl)
        self.act_prev_diff = QAction("上一个差异", self)
        self.act_prev_diff.triggered.connect(self._prev_diff)
        self.act_next_diff = QAction("下一个差异", self)
        self.act_next_diff.triggered.connect(self._next_diff)
        tb.addAction(self.act_prev_diff)
        tb.addAction(self.act_next_diff)
        # 全部展开/收起(Task 5):与视图菜单共用同一 QAction,仅富路由文本会话启用
        tb.addAction(self.act_expand_all)
        tb.addAction(self.act_collapse_all)
        self.act_reload = QAction("重新加载", self)
        self.act_reload.triggered.connect(lambda: self._reload_current("both"))
        tb.addAction(self.act_reload)
        # 程序化图标(用户报告:工具栏/卡片未添加图标支持):单一定义点 icons.py,
        # 颜色随 palette;主题切换经 _refresh_icons 重建
        self._icon_actions = (
            ("new", act_home), ("compare", self.act_compare), ("edit", self.act_edit),
            ("save", self.act_save), ("copy_right", self.act_copy_lr),
            ("copy_left", self.act_copy_rl), ("prev", self.act_prev_diff),
            ("next", self.act_next_diff), ("expand", self.act_expand_all),
            ("collapse", self.act_collapse_all), ("reload", self.act_reload),
        )
        self.act_home = act_home  # 图标刷新映射需要引用
        self._refresh_icons()
        self._toolbar = tb

    def _on_toolbar_new(self) -> None:
        """工具栏「新建」:在按钮旁弹出新建会话菜单(会话保持,类型选后直开 setup)。"""
        self._show_new_menu(self.m_new)

    def _show_new_menu(self, menu) -> None:
        menu.exec(self.cursor().pos())

    def _refresh_icons(self) -> None:
        """按当前 palette 重建工具栏动作与首页卡片图标(主题切换时调用)。"""
        for key, act in self._icon_actions:
            act.setIcon(action_icon(key))
        self.home.refresh_icons()
        self.home.refresh_card_style()  # 卡片 QSS 内嵌 Button 色值,主题切换需重算

    def _run_current_compare(self) -> None:
        cur = self._current_session()
        if cur is not None:
            cur.rerunRequested.emit()

    def _apply_filter_menu(self) -> None:
        cur = self._current_session()
        if isinstance(cur, FolderSession):
            same, diff, lo, ro = (a.isChecked() for a in self._filter_actions)
            cur.filter_state = (same, diff, lo, ro)

    def _open_sync_dialog(self, key: str) -> None:
        """同步(phase5 T2):当前 FolderSession → SyncDialog 预演/执行(全量行)。"""
        cur = self._current_session()
        if not isinstance(cur, FolderSession):
            return
        action = next(a for k, _label, a in SYNC_MENU_ITEMS if k == key)
        self._run_sync(cur, action)

    def _run_sync(self, cur: FolderSession, action: SyncAction, rows=None) -> None:
        """SyncDialog 预演/执行(菜单全量入口与右键行级子集共用)。

        对话框关闭后:apply 已启动过(executed,含完成/失败/取消)→ 直接触发重扫
        (FolderSession.reload:恢复展开/选中态;申报选择「直接 rerun」而非仅提示 F5)。
        """
        dlg = SyncDialog(cur, action, parent=self, rows=rows)
        if dlg._invalid:
            # 构造期 plan_sync ValueError:错误框已在 _replan 内弹出;Qt 语义 exec
            # 无论此前 reject 都会 show,故此处须显式跳过模态并清理
            dlg.deleteLater()
            return
        dlg.exec()
        if dlg.executed:
            cur.reload("both")

    def _ignore_rows(self, session: FolderSession, rows, level: str) -> None:
        """右键加入忽略列表(五期任务;样式确认对话框可改写后生效)。

        应用前经 IgnorePatternDialog:文件/目录两组预填选中项 relpath(一行一
        样式),可改写为任意 glob(如 build → **/build);取消则零变更,确定按
        新样式应用并重扫刷新。会话级:改本会话 rules 快照(F5 沿用,不影响其他
        会话);用户级:追加落 QSettings(选项对话框同键 = 管理面,可查看/移除),
        当前会话经 _folder_rules 读入,之后新建的文件夹会话自动生效。
        空格路径与空格分隔存储冲突,与选项对话框同一约束。
        """
        files = [r.relpath for r in rows if not r.is_dir and r.status is not EntryStatus.IGNORED]
        dirs = [r.relpath for r in rows if r.is_dir and r.status is not EntryStatus.IGNORED]
        if not files and not dirs:
            return
        dlg = IgnorePatternDialog(files, dirs, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return  # 取消改样式 → 零变更(不落规则、不重扫)
        files, dirs = dlg.file_patterns(), dlg.dir_patterns()
        if not files and not dirs:
            return
        if level == "user":
            opts = load_options()
            eg = tuple(str(opts.get("folder/exclude_globs", "")).split())
            edg = tuple(str(opts.get("folder/exclude_dir_globs", "")).split())
            eg += tuple(dict.fromkeys(files))
            edg += tuple(dict.fromkeys(dirs))
            st = _settings()
            st.setValue("folder/exclude_globs", " ".join(eg))
            st.setValue("folder/exclude_dir_globs", " ".join(edg))
            st.sync()
            session.rules = self._folder_rules(load_options())
        else:
            session.rules = dc_replace(
                session.rules,
                exclude_globs=session.rules.exclude_globs + tuple(files),
                exclude_dir_globs=session.rules.exclude_dir_globs + tuple(dirs),
            )
        session.rerunRequested.emit()

    def _next_diff(self) -> None:
        cur = self._current_session()
        if cur is not None and cur.can_diff_nav:
            cur.jump_diff(1)

    def _prev_diff(self) -> None:
        cur = self._current_session()
        if cur is not None and cur.can_diff_nav:
            cur.jump_diff(-1)

    def _expand_all_current(self) -> None:
        cur = self._current_session()
        if isinstance(cur, TextCompareSession):
            cur.expand_all()

    def _collapse_all_current(self) -> None:
        cur = self._current_session()
        if isinstance(cur, TextCompareSession):
            cur.collapse_all()

    def _set_theme(self, name: str, save: bool = True) -> None:
        self._theme = name
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, name)
        # 主题变化即重建解析色板(含 QSettings 覆盖)并广播全部开视图:整体换装
        # 要求切换即时生效,而非仅新建会话取新色(四期 T5 相邻修正的延续)
        self._colors = view_colors(self._theme)
        for s in self._sessions:
            if hasattr(s, "set_colors"):
                s.set_colors(self._colors)
        for n, act in self._theme_actions.items():
            act.setChecked(n == name)
        self._refresh_icons()  # 程序化图标随 palette 重绘(明暗文字色)
        if save:
            _settings().setValue("theme", name)

    # ---- 选项(FR-14-07 一期子集):即时预览、OK 持久化、取消回滚 ----
    def _apply_toolbar_style(self, style: str) -> None:
        self._toolbar.setToolButtonStyle(
            _TOOLBAR_STYLE_FLAG.get(style, Qt.ToolButtonStyle.ToolButtonIconOnly)
        )
        for k, act in getattr(self, "_toolbar_style_actions", {}).items():
            act.setChecked(k == style)

    def _set_toolbar_style(self, style: str) -> None:
        """视图菜单快捷切换:即时生效并持久化(对话框之外的快速入口)。"""
        self._apply_toolbar_style(style)
        _settings().setValue("appearance/toolbar_style", style)

    # ---- 视图菜单显示开关族 / 缩放(五期菜单细化) ----
    def _view_toggle(self, menu, label: str, key: str) -> QAction:
        """显示开关动作构造:勾选即持久化并重放 _apply_options(对话框同键双入口)。"""
        act = QAction(label, self)
        act.setCheckable(True)
        act.toggled.connect(lambda on, k=key: self._toggle_display_option(k, on))
        menu.addAction(act)
        return act

    def _toggle_display_option(self, key: str, on: bool) -> None:
        """显示开关即时生效:落盘后重放 _apply_options(广播会话 + 勾选回写)。"""
        _settings().setValue(key, bool(on))
        self._apply_options(load_options())

    def _zoom(self, step: int) -> None:
        """缩放:字号 ±2(6-48 夹紧)落盘并广播(含首页;与选项对话框字号同键)。"""
        o = load_options()
        size = max(6, min(48, int(o["appearance/font_size"]) + step))
        _settings().setValue("appearance/font_size", size)
        self._broadcast_font(str(o["appearance/mono_font"]), size)

    def _zoom_reset(self) -> None:
        """重置缩放:字号回默认值(OPTION_DEFAULTS 同源)。"""
        size = int(OPTION_DEFAULTS["appearance/font_size"])
        _settings().setValue("appearance/font_size", size)
        self._broadcast_font(
            str(load_options()["appearance/mono_font"]), size)

    def _apply_options(self, opts: dict, save: bool = False) -> None:
        # 视图菜单勾选回写(五期菜单细化):单一回显点挂本方法(启动/预览/回滚均流经);
        # blockSignals 防程序化回显再触发 toggled 的持久化回环
        for act, key in (
            (self.act_show_ws, "appearance/show_whitespace"),
            (self.act_show_lineno, "appearance/show_lineno"),
            (self.act_show_inline, "text/show_inline"),
            (self.act_wrap, "appearance/wrap"),
            (self.act_syntax, "appearance/syntax"),
        ):
            act.blockSignals(True)
            act.setChecked(bool(opts.get(key, OPTION_DEFAULTS[key])))
            act.blockSignals(False)
        if "appearance/theme" in opts:
            self._set_theme(str(opts["appearance/theme"]), save=save)
        self._apply_toolbar_style(str(opts.get("appearance/toolbar_style", "icon")))
        self._broadcast_font(str(opts.get("appearance/mono_font", "Consolas")),
                             int(opts.get("appearance/font_size", 10)))
        self.home.set_card_opacity(
            int(opts.get("appearance/home_card_opacity",
                         OPTION_DEFAULTS["appearance/home_card_opacity"])))
        # 语法高亮广播(Task 2):即时预览/OK 后统一套用到所有文本会话
        on = bool(opts.get("appearance/syntax", True))
        for s in self._sessions:
            if hasattr(s, "set_highlight_enabled"):
                s.set_highlight_enabled(on)
        # 折叠阈值广播(Task 5):按新阈值重建各富会话折叠段(展开态按段起点锚保持)
        threshold = int(opts.get("appearance/fold_threshold", 3))
        for s in self._sessions:
            if isinstance(s, TextCompareSession) and s.text_view is not None:
                s.apply_fold(threshold)
        # 显示控制广播(Task 6):空白符号/自动换行/Tab 宽度套用所有文本/三方会话
        sw = bool(opts.get("appearance/show_whitespace", False))
        wr = bool(opts.get("appearance/wrap", False))
        tw = int(opts.get("appearance/tab_width", 4))
        for s in self._sessions:
            if hasattr(s, "set_display_options"):
                s.set_display_options(sw, wr, tw)
        # 行内差异选项广播(四期 T7):粒度换挡重建 span 缓存 + 显示开关;
        # Tab 空格套编辑器路由(富视图只读,会话仅缓存)
        g = str(opts.get("text/inline_granularity", "word"))
        si = bool(opts.get("text/show_inline", True))
        for s in self._sessions:
            if hasattr(s, "set_inline_options"):
                s.set_inline_options(g, si)
        ts = bool(opts.get("text/tab_inserts_spaces", False))
        for s in self._sessions:
            if hasattr(s, "set_tab_spaces"):
                s.set_tab_spaces(ts)
        # 行号开关广播(五期菜单细化):富视图/三方视图转发(set_show_lineno);
        # Hex/Table/Image/编辑器路由会话无该方法,hasattr 守卫天然跳过
        lineno = bool(opts.get("appearance/show_lineno", True))
        for s in self._sessions:
            if hasattr(s, "set_lineno_visible"):
                s.set_lineno_visible(lineno)
        # 文件夹忽略规则广播(五期任务):用户级黑名单编辑即时更新会话 rules
        # (不自动重扫,F5 生效);show_ignored 显隐开关在视图接线后同处广播
        for s in self._sessions:
            if isinstance(s, FolderSession):
                s.rules = self._folder_rules(opts)
                if hasattr(s.folder_view, "set_show_ignored"):
                    s.folder_view.set_show_ignored(
                        bool(opts.get("folder/show_ignored", False)))
        if save:
            # 颜色定制广播(四期 T5):仅确定时按 QSettings 覆盖重建 ViewColors 并套用
            # 全部开视图(颜色键在对话框预览态已落盘,读侧经 view_colors 漏斗);
            # 预览态不广播(简化申报:改色反馈止于对话框色块,取消不扰动开视图)
            self._colors = view_colors(self._theme)
            for s in self._sessions:
                if hasattr(s, "set_colors"):
                    s.set_colors(self._colors)
            s = _settings()
            for key in OPTION_DEFAULTS:
                s.setValue(key, opts.get(key, OPTION_DEFAULTS[key]))
            if "appearance/theme" in opts:
                s.setValue("theme", str(opts["appearance/theme"]))

    def _broadcast_font(self, family: str, size: int) -> None:
        self.home.set_font(family, size)
        for s in self._sessions:
            s.set_font(family, size)

    def _apply_display_options(self, session) -> None:
        """新会话按当前持久化选项套用显示控制(Task 6;与折叠阈值同模式)。"""
        o = load_options()
        if hasattr(session, "set_display_options"):
            session.set_display_options(
                bool(o["appearance/show_whitespace"]),
                bool(o["appearance/wrap"]),
                int(o["appearance/tab_width"]),
            )
        # 行号开关(五期菜单细化):新会话按持久化值重放(hasattr 同上守卫)
        if hasattr(session, "set_lineno_visible"):
            session.set_lineno_visible(bool(o["appearance/show_lineno"]))

    def _apply_inline_options(self, session) -> None:
        """新会话按当前持久化选项套用行内差异粒度/开关与 Tab 空格(四期 T7;同上模式)。"""
        o = load_options()
        if hasattr(session, "set_inline_options"):
            session.set_inline_options(
                str(o["text/inline_granularity"]), bool(o["text/show_inline"]))
        if hasattr(session, "set_tab_spaces"):
            session.set_tab_spaces(bool(o["text/tab_inserts_spaces"]))

    def _open_options(self) -> None:
        opts = load_options()
        opts["appearance/theme"] = self._theme  # 对话框内扩展键;预览/回滚均含主题
        dlg = OptionsDialog(opts, on_preview=self._apply_options, parent=self)
        # OK→accepted(save=True 持久化),取消/Esc→rejected(按构造快照回滚)
        dlg.exec()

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

    def _folder_rules(self, opts: dict | None = None):
        """文件夹会话忽略规则:BUILT_IN 默认 + 用户级黑名单(空格分隔 glob)合成。"""
        o = opts if opts is not None else load_options()
        # .get 防御:_apply_options 可能收到部分键 dict(如颜色预览仅含颜色键)
        return dc_replace(
            BUILT_IN["default"],
            exclude_globs=tuple(str(o.get("folder/exclude_globs", "")).split()),
            exclude_dir_globs=tuple(str(o.get("folder/exclude_dir_globs", "")).split()),
        )

    # ---- 最近对比会话(五期):文件菜单子菜单 + 首页列表,点击重开 ----
    def _refresh_recent_menu(self) -> None:
        m = self.m_recent
        m.clear()
        recs = load_recent_sessions()
        if not recs:
            act = m.addAction("(暂无最近对比会话)")
            act.setEnabled(False)
            return
        for rec in recs:
            act = m.addAction(session_label(rec))
            paths = [str(rec.get(k, "")) for k in ("l", "r", "a", "b", "c") if rec.get(k)]
            act.setToolTip("\n".join(paths))
            act.triggered.connect(lambda _=False, r=rec: self._reopen_session(r))
        m.addSeparator()
        act_clear = m.addAction("清除最近会话")
        act_clear.triggered.connect(self._clear_recent_sessions)

    def _clear_recent_sessions(self) -> None:
        _settings().setValue("recents/sessions", [])
        self.home.set_recent_sessions([])
        self.statusBar().showMessage("已清除最近会话")

    def _reopen_session(self, rec: dict) -> None:
        """重开最近对比会话:按 kind 分派既有创建入口(存在性校验/大文件确认沿用);
        路径已失效时由创建入口状态栏提示,不建会话。"""
        kind = str(rec.get("kind", ""))
        p = {k: v for k, v in rec.items() if k != "kind"}
        if kind == "folder":
            self._create_folder_session(str(p.get("l", "")), str(p.get("r", "")))
        elif kind in ("text", "text_compare"):
            self._create_text_session(
                SideSource.file(str(p.get("l", ""))),
                SideSource.file(str(p.get("r", ""))),
                kind=SessionKind(kind),
            )
        elif kind == "image":
            self._create_image_session(str(p.get("l", "")), str(p.get("r", "")))
        elif kind == "hex":
            self._create_hex_session({"l": str(p.get("l", "")), "r": str(p.get("r", ""))})
        elif kind == "table":
            self._create_table_session(p)
        elif kind == "triple":
            self._create_triple_session(
                str(p.get("a", "")), str(p.get("b", "")), str(p.get("c", "")))

    def _create_folder_session(self, lp: str, rp: str) -> None:
        lp, rp = lp.strip(), rp.strip()
        if not os.path.isdir(lp):
            self.statusBar().showMessage(f"左侧目录不存在:{lp}")
            return
        if not os.path.isdir(rp):
            self.statusBar().showMessage(f"右侧目录不存在:{rp}")
            return
        push_recent_session({"kind": "folder", "l": lp, "r": rp})  # 五期:最近会话
        session = FolderSession(self._colors, rules=self._folder_rules(load_options()))
        session.left_root, session.right_root = lp, rp
        session.folder_view.set_show_ignored(
            bool(load_options()["folder/show_ignored"]))  # 新会话按持久化值显隐忽略项
        session.title = self._title_for(SessionKind.FOLDER, "文件夹比较")
        self._add_session(session)
        session.rerunRequested.emit()

    def _start_folder_scan(self, session: FolderSession) -> None:
        l_root, r_root = session.left_root, session.right_root
        self._worker_cleanup()
        self._generation += 1
        gen = self._generation
        push_recent("folder", l_root)
        push_recent("folder", r_root)
        scanner = FolderScanner()
        if session.opt is None:
            # 新会话首扫:取选项对话框的默认模式/容差并钉住(FR-14-07);
            # 之后 F5 重扫沿用创建时选项,不随默认值漂移(同文本会话 opt 语义)
            defaults = load_options()
            session.opt = CompareOptions(
                mode=(CompareMode.CONTENT
                      if defaults["folder/default_mode"] == "content" else CompareMode.BINARY),
                tolerance_sec=float(defaults["folder/tolerance_sec"]),
            )
            # 四期 T7:扫描面快照同处钉住(包含子目录/忽略代码页);F5 重扫沿用
            session.recursive = bool(defaults["folder/include_subdirs"])
            session.ignore_codepage = bool(defaults["folder/ignore_codepage"])
        opt = session.opt
        rules = session.rules  # 忽略规则快照(创建时钉住,可经选项/右键更新,F5 沿用)
        worker = Worker(
            lambda token, progress: scanner.compare(
                l_root, r_root, opt, rules, token, progress,
                recursive=session.recursive, ignore_codepage=session.ignore_codepage)
        )
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(lambda res, g=gen, s=session: self._folder_done(res, g, s))
        worker.failed.connect(lambda m, g=gen, s=session: self._folder_failed(m, g, s))
        worker.was_cancelled.connect(
            lambda g=gen, s=session: self._folder_cancelled(g, s)
        )
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    def _folder_done(self, result, gen: int, session: FolderSession) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        session.set_result(result)
        s = result.stats
        msg = (f"完成:{len(result.rows)} 项(相同 {s.same} / 不同 {s.different}"
               f" / 仅左 {s.left_only} / 仅右 {s.right_only}")
        if s.ignored:
            msg += f" / 已忽略 {s.ignored}"
        self.statusBar().showMessage(msg + ")")

    def _folder_failed(self, msg: str, gen: int, session: FolderSession) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        self._show_error("文件夹比较失败", msg)

    def _folder_cancelled(self, gen: int, session: FolderSession) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        self.statusBar().showMessage("已取消")

    def _create_text_session(
        self,
        l_src: SideSource,
        r_src: SideSource,
        kind: SessionKind = SessionKind.TEXT_COMPARE,
        title_hint: str | None = None,
    ) -> None:
        if not self._validate_text_sources(l_src, r_src):
            return
        opt = self._big_file_confirm(l_src, r_src)
        if opt is None:
            return
        resolved = self._resolve_sources(l_src, r_src)
        if resolved is None:
            return
        l_src, r_src = resolved
        rules = self._session_rules()
        defaults = load_options()  # 四期 T7:比较策略快照(创建时;会话 params 承载)
        base = "文件比较" if kind is SessionKind.TEXT else "文本比较"
        session = TextCompareSession(
            self._colors, l_src, r_src, kind=kind,
            title=title_hint or self._title_for(kind, base),
            rules=rules, opt=opt,
            detect_moves=bool(defaults["text/detect_moves"]),
            similar_lines=bool(defaults["text/similar_lines"]),
        )
        self._add_session(session)
        self._apply_display_options(session)  # Task 6:创建即按持久化选项套用
        self._apply_inline_options(session)  # 四期 T7:行内粒度/开关 + Tab 空格
        # 五期:最近会话只收两侧真实文件(blank/scratch、clipboard 不可重开)
        if l_src.kind == "file" and r_src.kind == "file":
            push_recent_session({"kind": kind.value, "l": l_src.value, "r": r_src.value})
        if is_rich_route(l_src, r_src):
            session.rerunRequested.emit()  # 富视图:worker 重比
        # 编辑器路由:视图已按载荷预填并实时 diff,无需 worker

    def _resolve_sources(
        self, l_src: SideSource, r_src: SideSource
    ) -> tuple[SideSource, SideSource] | None:
        """占位来源落地:clipboard 空值占位 → 主线程快照(worker 不触碰 QClipboard);blank → 分配 scratch。"""
        out: list[SideSource] = []
        for side, src in (("左", l_src), ("右", r_src)):
            if src.kind == "clipboard":
                if src.value:  # 已带快照文本(程序化创建)→ 原样使用
                    out.append(src)
                    continue
                text = QApplication.clipboard().text()  # 单次快照(setup 对话框占位)
                if not text:
                    self.statusBar().showMessage("剪贴板为空,无法比较")
                    return None
                out.append(SideSource.clipboard(text))
            elif src.kind == "blank":
                path, _d = new_scratch_side()
                out.append(SideSource.blank(path))
            else:
                out.append(src)
        return out[0], out[1]

    def _validate_text_sources(self, l_src: SideSource, r_src: SideSource) -> bool:
        for side, src in (("左侧", l_src), ("右侧", r_src)):
            if src.kind == "file" and not os.path.isfile(src.value):
                self.statusBar().showMessage(f"{side}文件不存在:{src.value}")
                return False
        return True

    def _session_rules(self) -> RuleSet:
        """新会话默认忽略规则(选项对话框 FR-14-07;文本与三方会话共用)。

        五键全接线(Task 4):空白两 bool + 大小写 + 空行 + 换行符;load_options()
        每次实时读盘 → 改选项默认值只影响之后新建的会话(快照语义)。
        """
        defaults = load_options()
        return RuleSet(
            rule_id="session-default",
            ignore_whitespace=bool(defaults["text/ignore_whitespace"]),
            ignore_all_whitespace=bool(defaults["text/ignore_all_whitespace"]),
            ignore_case=bool(defaults["text/ignore_case"]),
            ignore_blank_lines=bool(defaults["text/ignore_blank_lines"]),
            ignore_eol=bool(defaults["text/ignore_eol"]),
        )

    # ---- 三方文件比较(Task 10C):TRIPLE 会话,worker 三侧 loader 重读重比 ----
    def _create_triple_session(self, a: str, b: str, c: str) -> None:
        for label, p in (("左侧", a), ("中间", b), ("右侧", c)):
            if not os.path.isfile(p):
                self.statusBar().showMessage(f"{label}文件不存在:{p}")
                return
        opt = self._big_file_confirm(
            SideSource.file(a), SideSource.file(b), SideSource.file(c)
        )
        if opt is None:
            return
        push_recent_session({"kind": "triple", "a": a, "b": b, "c": c})  # 五期:最近会话
        session = TripleSession(
            self._colors, (a, b, c),
            title=self._title_for(SessionKind.TRIPLE, "三方文件比较"),
            rules=self._session_rules(), opt=opt,
        )
        self._add_session(session)
        self._apply_display_options(session)  # Task 6:创建即按持久化选项套用
        self._apply_inline_options(session)  # 四期 T7:行内粒度/开关(三栏富视图)
        session.rerunRequested.emit()  # 创建即比较(与双文件一致)

    def _run_triple_session(self, session: TripleSession) -> None:
        a, b, c = session.paths
        opt, rules = session.opt, session.rules
        self._worker_cleanup()
        self._generation += 1
        gen = self._generation
        for p in session.paths:  # 三路径均入最近列表(与双文件一致)
            push_recent("text", p)
        worker = Worker(lambda token, progress: self._triple_task(a, b, c, opt, rules, token))
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(lambda res, g=gen, s=session: self._triple_done(res, g, s))
        worker.failed.connect(
            lambda m, g=gen, s=session: self._text_failed(m, g, s, "三方文件比较失败")
        )
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    @staticmethod
    def _triple_task(a: str, b: str, c: str, opt: DiffOptions, rules, token) -> object:
        at = load_text_side(a, opt, token)  # 单侧二进制/超大 → 既有失败路径
        bt = load_text_side(b, opt, token)
        ct = load_text_side(c, opt, token)
        return diff_triple(at[0], bt[0], ct[0], rules, opt, token)

    def _triple_done(self, result, gen: int, session: TripleSession) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        session.set_result(result)
        if result.identical:
            self.statusBar().showMessage("三个文件相同")
        else:
            self.statusBar().showMessage(
                f"完成:中栏 {len(result.hunks_b)} 个差异块,"
                f"右栏 {len(result.hunks_c)} 个差异块"
            )

    # ---- 表格比较(phase2 §5):TABLE 会话,worker 双表解析对齐 ----
    def _create_table_session(self, params: dict) -> None:
        lp, rp = str(params.get("l", "")), str(params.get("r", ""))
        for label, p in (("左侧", lp), ("右侧", rp)):
            if not os.path.isfile(p):
                self.statusBar().showMessage(f"{label}文件不存在:{p}")
                return
        if not self._table_big_file_confirm(lp, rp):
            return
        push_recent_session({"kind": "table", "l": lp, "r": rp,
                             "delimiter": str(params.get("delimiter", ",")),
                             "mode": str(params.get("mode", "row")),
                             "key_col": int(params.get("key_col", 0))})  # 五期:最近会话
        params = dict(params)
        params["title"] = self._title_for(SessionKind.TABLE, "表格比较")
        session = TableSession(self._colors, params)
        self._add_session(session)
        session.rerunRequested.emit()  # 创建即比较(与文件比较一致)

    def _run_table_session(self, session: TableSession) -> None:
        p = session.params
        lp, rp = str(p.get("l", "")), str(p.get("r", ""))
        delimiter, mode = str(p.get("delimiter", ",")), str(p.get("mode", "row"))
        key_col = int(p.get("key_col", 0))
        self._worker_cleanup()
        self._generation += 1
        gen = self._generation
        # recents 规则(申报):表格会话不进最近列表 —— 无 recents 键,重开经首页卡片/新建菜单
        worker = Worker(
            lambda token, progress: self._table_task(lp, rp, delimiter, mode, key_col, token)
        )
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(lambda res, g=gen, s=session: self._table_done(res, g, s))
        worker.failed.connect(lambda m, g=gen, s=session: self._table_failed(m, g, s))
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    @staticmethod
    def _table_task(
        lp: str, rp: str, delimiter: str, mode: str, key_col: int, token
    ) -> TableDiffResult:
        ta = parse_table(lp, delimiter, None, token)  # encoding=None → loader 同源探测
        tb = parse_table(rp, delimiter, None, token)
        return align_tables(ta, tb, mode, key_col)

    def _table_done(self, result: TableDiffResult, gen: int, session: TableSession) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        session.set_result(result)
        if result.total_rows == result.same:
            self.statusBar().showMessage("两个表格相同")
        else:
            self.statusBar().showMessage(
                f"完成:相同 {result.same} · 新增 {result.added}"
                f" · 删除 {result.removed} · 变更 {result.changed} 行"
            )

    def _table_failed(self, msg: str, gen: int, session: TableSession) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        self._show_error("表格比较失败", msg)

    def _table_big_file_confirm(self, lp: str, rp: str) -> bool:
        """大表确认:表字节 >50MB 走 _big_file_confirm 同款确认(表格无 loader opt → 返回 bool)。"""
        cap = 50 * 1024 * 1024
        over = [p for p in (lp, rp) if os.path.getsize(p) > cap]
        if not over:
            return True
        ans = QMessageBox.question(
            self, "大文件确认", f"{len(over)} 个文件超过 {cap // (1024 * 1024)} MB,继续比较吗?"
        )
        return ans == QMessageBox.StandardButton.Yes

    # ---- 十六进制比较(phase3 §2/§5):HEX 会话,worker 分块读取重读重比 ----
    def _create_hex_session(self, params: dict) -> None:
        lp, rp = str(params.get("l", "")), str(params.get("r", ""))
        for label, p in (("左侧", lp), ("右侧", rp)):
            if not os.path.isfile(p):
                self.statusBar().showMessage(f"{label}文件不存在:{p}")
                return
        if not self._hex_big_file_confirm(lp, rp):
            return
        push_recent_session({"kind": "hex", "l": lp, "r": rp})  # 五期:最近会话
        params = dict(params)
        params["title"] = self._title_for(SessionKind.HEX, "十六进制比较")
        session = HexSession(self._colors, params)
        self._add_session(session)
        session.rerunRequested.emit()  # 创建即比较(与文件/表格比较一致)

    def _run_hex_session(self, session: HexSession) -> None:
        p = session.params
        lp, rp = str(p.get("l", "")), str(p.get("r", ""))
        self._worker_cleanup()
        self._generation += 1
        gen = self._generation
        for path in (lp, rp):  # 双真实路径均入最近列表(重开可重现)
            push_recent("hex", path)
        worker = Worker(lambda token, progress: self._hex_task(lp, rp, token))
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(lambda res, g=gen, s=session: self._hex_done(res, g, s))
        worker.failed.connect(lambda m, g=gen, s=session: self._hex_failed(m, g, s))
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    @staticmethod
    def _hex_task(lp: str, rp: str, token) -> object:
        return diff_hex(lp, rp, token=token)  # 结果持两侧 reader;异常已确定性关闭

    def _hex_done(self, result, gen: int, session: HexSession) -> None:
        if gen != self._generation or session not in self._sessions:
            # 迟到结果被守卫拒绝(tab 已关 / 僵尸 gen 失配):结果持两侧 reader,
            # 不会再经 set_result 换新被关 → 拒绝路径必须自行 close(否则句柄泄漏)
            result.close()
            return
        # 会话先 close 旧结果再换新(hex reader 生命周期契约,HexSession.set_result 单点承担)
        session.set_result(result)
        if result.identical:
            self.statusBar().showMessage("两个文件相同")
        else:
            self.statusBar().showMessage(
                f"完成:相同 {result.same} · 变更 {result.changed}"
                f" · 新增 {result.added} · 删除 {result.removed} 行"
            )

    def _hex_failed(self, msg: str, gen: int, session: HexSession) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        self._show_error("十六进制比较失败", msg)

    def _hex_big_file_confirm(self, lp: str, rp: str) -> bool:
        """大文件确认:200MB 阈值复用 `_big_file_confirm`(hex 无 DiffOptions → 返回 bool)。"""
        return self._big_file_confirm(SideSource.file(lp), SideSource.file(rp)) is not None

    def _big_file_confirm(self, *sources: tuple) -> DiffOptions | None:
        """大文件确认;10C 起接受任意数量来源(三方逐侧检查)。"""
        opt = DiffOptions()
        paths = [src[1] for src in sources if src[0] == "file"]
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

    def _run_text_session(self, session: TextCompareSession) -> None:
        if not is_rich_route(session.l_src, session.r_src):
            return  # 编辑器路由:视图内实时 diff,无 worker
        l_src, r_src, opt, rules = session.l_src, session.r_src, session.opt, session.rules
        dm, sl = session.detect_moves, session.similar_lines  # 四期 T7:创建时快照透传
        self._worker_cleanup()
        self._generation += 1
        gen = self._generation
        # recents 规则(10A):仅双文件来源(文件比较/双文件的文本比较)进最近列表;
        # 含 clipboard/blank 侧的会话不进(重开不可重现)
        for src in (l_src, r_src):
            push_recent("text", src.value)
        worker = Worker(lambda token, progress: self._text_task(
            l_src, r_src, opt, rules, token, dm, sl))
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(lambda res, g=gen, s=session: self._text_done(res, g, s))
        worker.failed.connect(lambda m, g=gen, s=session: self._text_failed(m, g, s))
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    @staticmethod
    def _text_task(l_src: SideSource, r_src: SideSource, opt: DiffOptions, rules, token,
                   detect_moves: bool = False, similar_pairs: bool = False) -> tuple:
        """比较并随结果携带两侧原文/编码/主流换行(Task 3 契约扩展;终审 I1 加 EOL)。

        四期 T7:创建会话时钉住的 detect_moves/similar_lines 经此透传引擎
        (keyword-only;False=零调用 no-op,引擎后处理字段保持空默认)。
        """
        lt = load_text_side(l_src.value, opt, token) if l_src.kind == "file" else (l_src.value or "", "clipboard")
        rt = load_text_side(r_src.value, opt, token) if r_src.kind == "file" else (r_src.value or "", "clipboard")
        return (compare(lt[0], rt[0], rules, opt, token,
                        detect_moves=detect_moves, similar_pairs=similar_pairs),
                lt[0], rt[0], lt[1], rt[1],
                dominant_eol(lt[0]), dominant_eol(rt[0]))

    def _text_done(self, payload, gen: int, session: TextCompareSession) -> None:
        if gen != self._generation or session not in self._sessions:
            return
        result, l_text, r_text, l_enc, r_enc, l_eol, r_eol = payload
        session._text_cache = {"left": l_text, "right": r_text}  # 编辑态原文缓存(Task 3)
        session._encodings = {"left": l_enc, "right": r_enc}  # Task 4 另存为用
        session._eols = {"left": l_eol, "right": r_eol}  # 终审 I1:保存按主流样式还原
        session.set_result(result)
        # 折叠相同段(Task 5):按当前选项阈值应用(≥阈值段收拢,导航自动展开)
        session.apply_fold(int(load_options().get("appearance/fold_threshold", 3)))
        if result.identical:
            self.statusBar().showMessage("两个文件相同")
        else:
            self.statusBar().showMessage(
                f"完成:{len(result.hunks)} 个差异块,{result.diff_lines} 行差异"
            )

    def _text_failed(self, msg: str, gen: int, session, title: str = "文本比较失败") -> None:
        if gen != self._generation or session not in self._sessions:
            return
        if msg.startswith("疑似二进制文件"):
            QMessageBox.information(
                self, "无法用文本视图比较",
                msg + "\n如需字节级查看,可新建十六进制比较会话。",
            )
            self.statusBar().showMessage("二进制文件已跳过")
        else:
            self._show_error(title, msg)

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

    def _create_image_session(self, lp: str, rp: str) -> None:
        for p in (lp, rp):
            if not os.path.isfile(p):
                self.statusBar().showMessage(f"文件不存在:{p}")
                return
        push_recent_session({"kind": "image", "l": lp, "r": rp})  # 五期:最近会话
        session = ImageSessionView(self._colors)
        session.title = self._title_for(SessionKind.IMAGE, "图片比较")
        session.params = (lp, rp)
        self._add_session(session)
        self._run_image_session(session)

    def _run_image_session(self, session, allow_large: bool = False) -> None:
        lp, rp = session.params
        self._worker_cleanup()
        self._generation += 1
        gen = self._generation
        tol = session.slider.value()
        worker = Worker(
            lambda token, progress: self._image_task(lp, rp, tol, token, allow_large)
        )
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(lambda res, g=gen, s=session: self._image_done(res, g, s))
        worker.failed.connect(lambda m, g=gen, s=session: self._image_failed(m, g, s))
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    @staticmethod
    def _image_task(lp: str, rp: str, tol: int, token, allow_large: bool = False) -> object:
        a = load_image_array(lp, token, allow_large=allow_large)
        b = load_image_array(rp, token, allow_large=allow_large)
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

    def _rerun_session(self, view: SessionView) -> None:
        if isinstance(view, FolderSession):
            if getattr(view, "_confirm_rescan", False):
                ans = QMessageBox.question(self, "重新扫描", "根目录已更改,重新扫描?")
                view._confirm_rescan = False
                if ans != QMessageBox.StandardButton.Yes:
                    msg = view.cancel_root_reset()  # 拒绝 → 回滚根目录,杜绝后续静默重扫新根
                    if msg:
                        self.statusBar().showMessage(msg)
                    return
            view._pending_root = None  # 重扫即启:清除待回滚,防后续事件误恢复旧根
            self._start_folder_scan(view)
        elif isinstance(view, TextCompareSession) and view.is_rich:
            self._run_text_session(view)
        elif isinstance(view, TextCompareSession):
            # 编辑器路由:视图内实时 diff,rerun 无需 worker;给明确反馈而非静默 no-op(积压收尾)
            self.statusBar().showMessage("实时比较已启用,无需手动比较")
        elif isinstance(view, TripleSession):
            self._run_triple_session(view)
        elif isinstance(view, ImageSessionView) and view.params is not None:
            self._run_image_session(view)
        elif isinstance(view, TableSession):
            self._run_table_session(view)
        elif isinstance(view, HexSession):
            self._run_hex_session(view)

    def _on_text_side_dropped(self, session: TextCompareSession, side: str, path: str) -> None:
        """拖放换侧(Task 9/10A):来源已由 handle_drop 更新;富视图由 worker 重比。"""
        self.statusBar().showMessage(f"已载入拖放文件到{('右侧' if side == 'right' else '左侧')}…")
        if is_rich_route(session.l_src, session.r_src):
            self._run_text_session(session)

    def _confirm_source_switch(self, session: TextCompareSession, side: str, path: str) -> bool:
        """文本比较(10A):拖文件入半区 → 确认「切换该侧来源为文件?」。"""
        ans = QMessageBox.question(
            self, "切换来源",
            f"切换该侧来源为文件?\n{('右侧' if side == 'right' else '左侧')}: {path}",
        )
        return ans == QMessageBox.StandardButton.Yes

    # ---- 编辑模式(Task 3:F4/工具栏/视图菜单开关 + 未保存拦截 + ● 标题) ----
    def _toggle_edit_mode(self) -> None:
        s = self._current_session()
        if not isinstance(s, TextCompareSession) or not s.is_rich:
            return
        if not s.is_editing:
            s.set_view_mode("editing")  # 进入编辑:直接切,全部侧解锁
        elif self._confirm_discard(s):
            s.mark_clean()
            s.set_view_mode("browse")
            self._rerun_session(s)  # 回浏览态按当前磁盘/来源重比刷新
        self._update_action_context()
        self._refresh_tab_title(s)

    def _confirm_discard(self, session: SessionView) -> bool:
        """未保存修改三选确认(spec §2.3:保存并继续/放弃修改/取消)。

        True=继续:未 dirty 直接放行;选「放弃修改」;或选「保存并继续」且
        无 failed/cancelled 且至少一侧 saved/saved-as(clipboard 侧 no-target
        不阻断另一侧落盘后的放行)。False=留在原状态:取消;「保存并继续」中
        保存失败/被取消(视同取消,保持编辑态与脏标记);或全部侧 no-target
        (什么都没落盘,不能视同已保存 —— 提示「无保存目标」,用户应改选
        放弃/取消)。
        """
        if not getattr(session, "is_dirty", False):
            return True
        ans = QMessageBox.question(
            self, "未保存的修改", "有未保存的修改:保存并继续 / 放弃修改 / 取消?",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if ans == QMessageBox.StandardButton.Save:
            statuses = self._save_current(session) or {}
            if not any(st in ("failed", "cancelled") for st in statuses.values()) \
                    and any(st in ("saved", "saved-as") for st in statuses.values()):
                session.mark_clean()  # 放行前基线快照(save_side 已回写该侧基线,此处幂等)
                return True
            if statuses and all(st == "no-target" for st in statuses.values()):
                self.statusBar().showMessage("无保存目标")
            return False
        return ans == QMessageBox.StandardButton.Discard

    # ---- 保存与复制到对侧(Task 4:Ctrl+S / 工具栏 →←) ----
    def _save_current(self, session: SessionView | None = None) -> dict[str, str] | None:
        """保存当前编辑会话两侧(Ctrl+S 与「保存并继续」共用)。

        逐侧 save_side;返回各侧状态,None=无编辑中的文本会话(不动作)。
        failed/cancelled → 停止保存另一侧;no-target → 提示一次「粘贴板侧无保存
        目标」后**继续**下一侧(Fix round 2:clipboard 侧无写回目标不阻断另一侧
        落盘,否则 Ctrl+S 永远存不了含 clipboard 侧会话的文件侧)。至少一侧
        saved/saved-as → 「已保存」收尾并刷新 ● 标题(● 现按基线状态计算,
        部分失败时另一侧未保存编辑保持 ●)。
        """
        s = session if session is not None else self._current_session()
        if not isinstance(s, TextCompareSession) or not s.is_editing \
                or s.editor_view is None:
            return None
        statuses: dict[str, str] = {}
        hinted = False
        for side in ("left", "right"):
            st = s.save_side(side)
            statuses[side] = st
            if st in ("failed", "cancelled"):
                break
            if st == "no-target" and not hinted:
                hinted = True
                self.statusBar().showMessage("粘贴板侧无保存目标")
        if any(st in ("saved", "saved-as") for st in statuses.values()):
            self.statusBar().showMessage("已保存")
        self._refresh_tab_title(s)  # 基线回写后的脏状态 → ● 标记即时刷新
        return statuses

    def _copy_to_other_side(self, side: str) -> None:
        """→/← 复制到对侧(FR-03-10):仅编辑态;浏览态提示 F4 进入。"""
        s = self._current_session()
        if not isinstance(s, TextCompareSession) or not s.is_editing \
                or s.editor_view is None:
            self.statusBar().showMessage("进入编辑模式(F4)后可复制到对侧")
            return
        st = s.copy_side(side)
        if st == "none":
            self.statusBar().showMessage("两侧无已映射行,无法复制到对侧")
        elif st == "duplicate":
            self.statusBar().showMessage("该差异已消除(对侧已含相同内容),无需再次复制")

    def _refresh_tab_title(self, session: SessionView) -> None:
        """dirty 会话标题加 ● 前缀;干净还原(编辑器视图脏翻转时经 dirtyChanged 驱动)。"""
        idx = self.tabs.indexOf(session)
        if idx < 0:
            return
        title = session.title
        if getattr(session, "is_dirty", False):
            title = f"● {title}"
        self.tabs.setTabText(idx, title)

    def _reload_current(self, side: str) -> None:
        cur = self._current_session()
        if cur is None or not cur.can_reload:
            return
        if isinstance(cur, FolderSession):
            cur.reload(side)  # 重扫并恢复展开/选中状态(文件夹忽略 side)
            return
        if isinstance(cur, ImageSessionView):
            self._run_image_session(cur)  # 图片会话仅整对重载(重新解码两侧)
            return
        if isinstance(cur, TextCompareSession):
            cur.reload(side)  # 文本会话:file 侧重读 / clipboard 侧重取 / blank no-op(10A)
            return
        if isinstance(cur, TripleSession):
            cur.reload(side)  # 三方会话(10C):忽略 side,三侧经 worker 全部重读
            return
        if isinstance(cur, TableSession):
            cur.reload(side)  # 表格会话(phase2 §5):忽略 side,双侧重读重比
            return
        if isinstance(cur, HexSession):
            cur.reload(side)  # 十六进制会话(phase3 §5):忽略 side,双侧重读重比

    def _install_shortcuts(self) -> None:
        from PySide6.QtGui import QKeySequence, QShortcut

        QShortcut(QKeySequence("F5"), self, lambda: self._reload_current("both"))
        QShortcut(QKeySequence("Shift+F5"), self, lambda: self._reload_current("left"))
        QShortcut(QKeySequence("Ctrl+F5"), self, lambda: self._reload_current("right"))
        QShortcut(QKeySequence("F4"), self, self._toggle_edit_mode)  # 编辑模式开关(Task 3)
        QShortcut(QKeySequence("Ctrl+S"), self, lambda: self._save_current())  # 保存(Task 4)
        # 复制到对侧(Task 4):编辑器内 Ctrl+←/→ 被文本控件原生词移动优先
        # (ShortcutOverride),焦点在编辑器外时快捷键生效;工具栏按钮为主入口
        QShortcut(QKeySequence("Ctrl+Right"), self, lambda: self._copy_to_other_side("left"))
        QShortcut(QKeySequence("Ctrl+Left"), self, lambda: self._copy_to_other_side("right"))
        # 查找循环(FR-03-12 子集):F3/Shift+F3;Ctrl+F/Ctrl+H 已迁编辑菜单 QAction
        QShortcut(QKeySequence("F3"), self, lambda: self._find_step(True))
        QShortcut(QKeySequence("Shift+F3"), self, lambda: self._find_step(False))

    # ---- 查找/替换(FR-03-12 子集,五期追加 §8.3) ----
    def _find_open(self, replace: bool) -> None:
        """Ctrl+F / Ctrl+H:按当前会话路由开栏;替换仅编辑器路由(富视图只读)。"""
        cur = self._current_session()
        rich = isinstance(cur, TextCompareSession) and cur.text_view is not None
        editor = isinstance(cur, TextCompareSession) and cur.editor_view is not None
        if not (rich or editor):
            return  # hex 会话由其视图内 Ctrl+F 处理;其余类型无查找语义
        if replace and not editor:
            return
        self.find_bar.set_replace_mode(replace)
        self.find_bar.show()
        self.find_bar.focus_input()

    def _find_step(self, forward: bool) -> None:
        """栏内条件查下一个/上一个;栏收起则忽略(F3 同时服务 hex 视图内查找)。"""
        if self.find_bar.isHidden():
            return
        cur = self._current_session()
        if not isinstance(cur, TextCompareSession):
            return
        query = self.find_bar.query
        if not query:
            self.statusBar().showMessage("查找内容为空")
            return
        is_regex = self.find_bar.is_regex
        case = self.find_bar.case_sensitive
        if cur.text_view is not None:
            hit = cur.text_view.find_text(query, forward, is_regex, case)
            if hit is None:
                self.statusBar().showMessage("未找到")
                return
            side, _row, ln = hit
            at = str(ln + 1) if ln is not None else "-"
            self.statusBar().showMessage(f"{'左' if side == 'left' else '右'}侧行 {at}")
        elif cur.editor_view is not None:
            hit = cur.editor_view.find_in_focus(query, forward, is_regex, case)
            if hit is None:
                self.statusBar().showMessage("未找到")
                return
            side, line = hit
            self.statusBar().showMessage(f"{'左' if side == 'left' else '右'}侧行 {line + 1}")

    def _find_replace(self, all_: bool) -> None:
        """替换下一个/全部:仅编辑器路由(富视图只读,无可写文档)。"""
        cur = self._current_session()
        ev = getattr(cur, "editor_view", None) if cur is not None else None
        if not isinstance(cur, TextCompareSession) or ev is None:
            return
        is_regex = self.find_bar.is_regex
        case = self.find_bar.case_sensitive
        if all_:
            side, n = ev.replace_all_in_focus(
                self.find_bar.query, self.find_bar.replacement, is_regex, case
            )
            self.statusBar().showMessage(
                f"{'左' if side == 'left' else '右'}侧替换 {n} 处"
                if n else "未找到可替换项"
            )
            return
        hit = ev.replace_in_focus(
            self.find_bar.query, self.find_bar.replacement, is_regex, case
        )
        if hit is None:
            self.statusBar().showMessage("未找到可替换项")
            return
        side, line = hit
        self.statusBar().showMessage(
            f"{'左' if side == 'left' else '右'}侧行 {line + 1} 已替换"
        )

    def _show_error(self, title: str, msg: str) -> None:
        QMessageBox.critical(self, title, msg)
        self.statusBar().showMessage(title)

    def closeEvent(self, ev) -> None:
        # 终审 I3:脏编辑会话先行三选拦截(同 _close_session 口径,逐会话询问);
        # 任一取消 → 中止关闭(会话与未保存编辑原样保留)
        for s in list(self._sessions):
            if getattr(s, "is_dirty", False) and not self._confirm_discard(s):
                ev.ignore()
                return
        self._worker_cleanup()
        for s in list(self._sessions):
            s.cleanup()
        _settings().setValue("geometry", self.saveGeometry())
        _settings().setValue("theme", self._theme)
        super().closeEvent(ev)


def _startup_sessions(w: MainWindow, argv: list[str]) -> None:
    """启动会话装配(Task 10B):有位置参数 → 参数路由建会话;无参数 → 现状启动恢复。"""
    if not argv:
        if load_options()["startup/restore_last"]:  # FR-14-07:启动恢复最近一次文件夹比较
            rec = load_recents("folder")
            if len(rec) >= 2:
                w._create_folder_session(rec[1], rec[0])  # rec[0]=右根(后压栈),rec[1]=左根
        return
    req = parse_launch_args(argv, os.path.isfile, os.path.isdir, os.path.exists)
    w.apply_launch_request(req)


def main() -> int:
    # Wayland 下 QtWayland 默认选 adwaita CSD 装饰,标题栏跟随系统 color-scheme
    # (portal),不随应用调色板;bradient 在 paint 时现取默认 QPalette(其值跟随
    # app.setPalette),标题栏才能整体换装。仅 Wayland 平台读此变量,X11/Windows
    # 忽略;setdefault 保留用户显式指定其他装饰的余地。
    os.environ.setdefault("QT_WAYLAND_DECORATION", "bradient")
    app = QApplication.instance() or QApplication(sys.argv)
    app.setOrganizationName(ORG)
    app.setApplicationName(APP)
    apply_theme(app, str(_settings().value("theme", "system") or "system"))
    app.setWindowIcon(build_icon())
    w = MainWindow()
    w.show()  # 先 show 再装配启动会话:参数对话框/critical 拿到可见父窗(积压收尾)
    _startup_sessions(w, sys.argv[1:])
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
