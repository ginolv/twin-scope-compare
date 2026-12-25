"""选项对话框:五类设置,即时预览,OK 持久化,取消回滚(FR-14-07 + 四期键面)。

四期 T5(FR-14-08 UI 面):外观页颜色定制三子 tab(文件夹视图/文件视图/图片比较)。
颜色覆盖不进 OPTION_DEFAULTS(逐角色动态键 ``appearance/color/<role>``):合法色值
编辑即时落 QSettings(预览态),取消按构造期颜色快照恢复,确定由主窗广播刷新开视图。
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFontComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .theme import (
    THEMES,
    THEME_LABELS,
    ViewColors,
    base_colors,
    color_override,
    set_color_override,
    text_fits,
)

OPTION_DEFAULTS: dict[str, object] = {
    "startup/restore_last": False,
    "appearance/mono_font": "Consolas",
    "appearance/font_size": 10,
    "appearance/toolbar_style": "icon",
    "appearance/home_card_opacity": 75,  # 首页卡片背景不透明度(%;100 = 不透)
    "appearance/syntax": True,
    "appearance/fold_threshold": 3,
    "appearance/show_whitespace": False,
    "appearance/show_lineno": True,  # 五期菜单细化:视图菜单专属开关(对话框不收录)
    "appearance/wrap": False,
    "appearance/tab_width": 4,
    "text/ignore_whitespace": False,
    "text/ignore_all_whitespace": False,
    "text/ignore_case": False,
    "text/ignore_blank_lines": False,
    "text/ignore_eol": False,
    "folder/default_mode": "binary",
    "folder/tolerance_sec": 2.0,
    # 四期键面(Task 3):仅 GUI 存取,引擎/会话透传在 T7,广播亦在 T7
    "text/detect_moves": True,  # 移动块检测(用户裁决默认开)
    "text/similar_lines": False,  # 相似行配对(BC 同款默认关)
    "text/inline_granularity": "word",  # 行内差异粒度 word|char
    "text/show_inline": True,
    "text/tab_inserts_spaces": False,
    "folder/include_subdirs": True,
    "folder/ignore_codepage": False,
    # 五期任务:忽略黑名单(用户级,空格分隔 glob;右键「添加至忽略列表(用户级别)」
    # 也写这两键,对话框文件夹页是管理面);show_ignored 为列表显隐开关
    "folder/exclude_globs": "",
    "folder/exclude_dir_globs": "",
    "folder/show_ignored": False,
    "filetypes/image_exts": "*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff",
    "filetypes/binary_exts": "*.bin *.frx",
}

_CATEGORIES = ("启动", "外观", "文本视图", "文件夹视图", "文件类型")

_CODEPAGE_NOTE = "仅内容模式;UTF-16 与二进制文件不适用"  # T2 审查披露盲区文案

_TOOLBAR_LABELS = (("icon", "仅图标"), ("icon_text", "图标+文字"), ("text", "仅文字"))
_WS_MODE_LABELS = (("compare", "不忽略"), ("collapse", "折叠空白"), ("all", "删除全部空白"))
_WS_MODE_INDEX = {"compare": 0, "collapse": 1, "all": 2}

# 颜色角色 → 三子页分配表(四期 T5;= T4 盘点 18 角色按消费视图归组):
# kind ∈ {"fg" 文字色, "bg" 背景色}(T4 角色语义;BC 双控件不硬凑,单值角色单控件)
_COLOR_GROUPS: dict[str, tuple[str, list[tuple[str, list[tuple[str, str, str]]]]]] = {
    "folder": ("文件夹视图", [
        ("比较颜色", [
            ("folder_status_different", "fg", "状态:内容不同"),
            ("folder_status_left_only", "fg", "状态:仅左侧"),
            ("folder_status_right_only", "fg", "状态:仅右侧"),
            ("folder_status_error", "fg", "状态:错误"),
            ("folder_aggregate", "fg", "目录聚合含差异"),
        ]),
    ]),
    "file": ("文件视图", [
        ("比较颜色", [
            ("hunk_left", "bg", "差异块(左)"),
            ("hunk_right", "bg", "差异块(右)"),
            ("hunk_both", "bg", "差异块(双侧)"),
            ("inline_left", "bg", "行内差异(左)"),
            ("inline_right", "bg", "行内差异(右)"),
            ("moved", "bg", "移动的区块"),
            ("hex_diff_fg", "fg", "十六进制差异字节"),
        ]),
        ("文本与界面", [
            ("bg", "bg", "编辑区背景"),
            ("fg", "fg", "文本前景"),
            ("lineno", "fg", "行号"),
            ("sel", "bg", "选区"),
            ("gutter_bg", "bg", "装订线背景"),
        ]),
    ]),
    "image": ("图片比较", [
        ("比较颜色", [
            ("image_diff_box", "bg", "差异像素叠色"),
        ]),
    ]),
}
_ALL_COLOR_ROLES = [role for _, groups in _COLOR_GROUPS.values()
                    for _, roles in groups for role, _, _ in roles]
_KIND_LABELS = {"fg": "文字色", "bg": "背景色"}


def ws_mode_to_bools(mode: str) -> tuple[bool, bool]:
    """空白处理三态 → (text/ignore_whitespace, text/ignore_all_whitespace) 两 bool。"""
    return {"compare": (False, False), "collapse": (True, False), "all": (True, True)}.get(
        mode, (False, False)
    )


def bools_to_ws_mode(ignore_ws: bool, ignore_all: bool) -> str:
    """两 bool → 三态;存量脏数据(all=True 且 ws=False)按 all 归位。"""
    return "all" if ignore_all else ("collapse" if ignore_ws else "compare")


class ColorRolePage(QWidget):
    """颜色定制子页:左角色分组树(值列随覆盖刷新),右选中角色取色控件。

    取色控件 = 色块预览按钮(点击弹 QColorDialog)+ QLineEdit 十六进制直输;
    写侧校验(四期 T4 约束):经 QColor.isValid,非法输入不落盘仅红字提示,
    合法值经 ``on_change(role, value)`` 回调即时写 QSettings(预览态)。
    文字色/背景色单控件按选中角色语义切换标签(角色均为单值色,申报不硬凑双控件)。
    """

    def __init__(self, groups, defaults: ViewColors, on_change, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._defaults = defaults
        self._on_change = on_change
        self._roles: list[str] = []
        self._kind: dict[str, str] = {}
        self._label: dict[str, str] = {}
        self._item_of: dict[str, QTreeWidgetItem] = {}
        self._current: str | None = None
        self._loading = False  # 程序化回填编辑框时抑制 textChanged 落盘

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(2)
        self.tree.setColumnWidth(0, 150)
        for group, roles in groups:
            top = QTreeWidgetItem([group, ""])
            top.setFlags(top.flags() & ~Qt.ItemFlag.ItemIsSelectable)  # 分组仅作标题
            self.tree.addTopLevelItem(top)
            for role, kind, label in roles:
                self._roles.append(role)
                self._kind[role] = kind
                self._label[role] = label
                child = QTreeWidgetItem([label, ""])
                child.setData(0, Qt.ItemDataRole.UserRole, role)
                top.addChild(child)
                self._item_of[role] = child
        self.tree.currentItemChanged.connect(self._on_select)

        self.role_label = QLabel()
        self.kind_label = QLabel()
        self.swatch = QPushButton()
        self.swatch.setFixedWidth(72)
        self.swatch.setToolTip("点击选取颜色")
        self.editor = QLineEdit()
        self.editor.setPlaceholderText("#RRGGBB")
        self.hint = QLabel("")
        self.hint.setStyleSheet("color:#d32f2f;")
        row = QHBoxLayout()
        row.addWidget(self.kind_label)
        row.addWidget(self.swatch)
        row.addWidget(self.editor, 1)
        col = QVBoxLayout()
        col.addWidget(self.role_label)
        col.addLayout(row)
        col.addWidget(self.hint)
        col.addStretch()

        lay = QHBoxLayout(self)
        lay.addWidget(self.tree, 1)
        lay.addLayout(col, 1)

        self.editor.textChanged.connect(self._on_hex_edited)
        self.swatch.clicked.connect(self._pick_color)
        self.tree.setCurrentItem(self.tree.topLevelItem(0).child(0))  # 选中首角色 → 右侧填充

    # ---- 访问器(测试/外部用) ----
    def roles(self) -> list[str]:
        return list(self._roles)

    def current_role(self) -> str | None:
        return self._current

    def select(self, role: str) -> None:
        """选中角色(测试/外部编程入口):等价于树点击。"""
        self.tree.setCurrentItem(self._item_of[role])

    def effective_value(self, role: str) -> str:
        """显示值 = 覆盖优先,否则主题默认。"""
        return color_override(role) or getattr(self._defaults, role)

    # ---- 值刷新(不回写编辑框,免打断输入) ----
    def refresh_role(self, role: str) -> None:
        ov = color_override(role)
        val = self.effective_value(role)
        self._item_of[role].setText(1, ("* " if ov else "") + val)
        if self._current == role:
            self._set_swatch(val)

    def refresh_all(self) -> None:
        for role in self._roles:
            self.refresh_role(role)
        if self._current is not None:
            self._populate_editor(self._current)

    def reset_role(self, role: str) -> None:
        """重置单角色:删覆盖键并回填主题默认值(编辑框/色块/树值列同步)。"""
        set_color_override(role, None)
        if self._current == role:
            self._populate_editor(role)
        self.refresh_role(role)

    # ---- 内部 ----
    def _populate_editor(self, role: str) -> None:
        self._loading = True
        try:
            self.editor.setText(self.effective_value(role))
            self.hint.setText("")
        finally:
            self._loading = False

    def _set_swatch(self, value: str) -> None:
        self.swatch.setStyleSheet(
            f"QPushButton {{ background-color: {value}; color: {text_fits(value)}; }}")
        self.swatch.setText(value)

    def _on_select(self, cur: QTreeWidgetItem | None, _prev) -> None:
        role = cur.data(0, Qt.ItemDataRole.UserRole) if cur is not None else None
        self._current = role
        if role is None:
            self.role_label.setText("")
            self.kind_label.setText("")
            return
        self.role_label.setText(self._label[role])
        self.kind_label.setText(_KIND_LABELS[self._kind[role]])
        self._populate_editor(role)
        self._set_swatch(self.effective_value(role))

    def _on_hex_edited(self, text: str) -> None:
        if self._loading or self._current is None:
            return
        s = text.strip()
        if not s:
            self.hint.setText("")  # 清空输入不写不清:恢复默认走「重置」(申报)
            return
        c = QColor(s)
        if not c.isValid():  # 写侧校验:非法不落盘(T4 约束)
            self.hint.setText("无效颜色值(十六进制,如 #1e1e1e)")
            return
        self.hint.setText("")
        value = c.name(QColor.NameFormat.HexArgb) if c.alpha() < 255 else c.name()
        self._on_change(self._current, value)
        self.refresh_role(self._current)

    def _pick_color(self) -> None:
        if self._current is None:
            return
        c = QColorDialog.getColor(
            QColor(self.effective_value(self._current)), self, "选择颜色")
        if c.isValid():  # 用户取消 → 非法 → 零变更
            self.editor.setText(c.name())


class GlobListEdit(QGroupBox):
    """忽略样式列表管理(五期优化):一行一样式,支持增/删/改。

    增:输入行 + 「添加」(回车同;空白/重复忽略);删:选中项 + 「删除」
    (多选,Delete 键同);改:双击条目内联编辑。任何变更经 ``on_change``
    (空格连接串)上报,沿选项即时预览面写回 QSettings —— 存储格式不变,
    与右键「用户级别」写入面及主窗 _folder_rules 读取面完全兼容。
    """

    def __init__(self, title: str, values, on_change, parent=None) -> None:
        super().__init__(title, parent)
        self._on_change = on_change
        self._loading = False  # 程序化重建条目期间抑制 itemChanged 上报
        v = QVBoxLayout(self)
        self.lst = QListWidget(self)
        self.lst.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked)
        self.lst.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.lst.itemChanged.connect(lambda _it: self._emit())
        v.addWidget(self.lst)
        row = QHBoxLayout()
        self.ed_new = QLineEdit(self)
        self.ed_new.setPlaceholderText("新样式,如 *.log 或 build")
        self.ed_new.returnPressed.connect(self._add)
        row.addWidget(self.ed_new, 1)
        btn_add = QPushButton("添加", self)
        btn_add.clicked.connect(self._add)
        row.addWidget(btn_add)
        btn_del = QPushButton("删除", self)
        btn_del.clicked.connect(self._remove_selected)
        row.addWidget(btn_del)
        v.addLayout(row)
        del_sc = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.lst)
        del_sc.activated.connect(self._remove_selected)
        self.set_values(values)

    def values(self) -> list[str]:
        return [self.lst.item(i).text() for i in range(self.lst.count())]

    def set_values(self, vals) -> None:
        """重建条目(构造回填;不发 on_change——初始化不属于用户变更)。"""
        self._loading = True
        self.lst.clear()
        for s in vals:
            QListWidgetItem(str(s), self.lst)
        self._loading = False

    def _add(self) -> None:
        text = self.ed_new.text().strip()
        self.ed_new.clear()
        if not text or text in self.values():
            return
        QListWidgetItem(text, self.lst)
        self.lst.scrollToBottom()
        self._emit()

    def _remove_selected(self) -> None:
        if not self.lst.selectedItems():
            return
        for it in self.lst.selectedItems():
            self.lst.takeItem(self.lst.row(it))
        self._emit()

    def _emit(self) -> None:
        if not self._loading:
            self._on_change(" ".join(self.values()))


class OptionsDialog(QDialog):
    """左侧分类 + 右页面的选项对话框。

    - 构造期用 snapshot 填控件,不触发预览;
    - 控件变更经 ``on_preview(options)`` 即时预览(外观类即时生效);
    - ``accept()`` → ``on_preview(options, save=True)`` 持久化;
    - ``reject()``(取消/Esc/关窗)→ ``on_preview(snapshot, save=False)`` 回滚。
    即预览回调协议为 ``on_preview(options: dict, save: bool = False)``。
    """

    def __init__(self, snapshot: dict, on_preview=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("选项")
        self.setMinimumSize(760, 560)
        self._on_preview = on_preview
        self._options = dict(OPTION_DEFAULTS)
        # snapshot 可注入扩展键 appearance/theme(与 OPTION_DEFAULTS 并行,主题沿用主窗口 "theme" 键)
        for k, v in snapshot.items():
            if k in OPTION_DEFAULTS or k == "appearance/theme":
                self._options[k] = v
        self._snapshot = dict(self._options)  # 取消回滚快照

        self.category_list = QListWidget()
        for name in _CATEGORIES:
            QListWidgetItem(name, self.category_list)
        self.stack = QStackedWidget()
        self.category_list.currentRowChanged.connect(self.stack.setCurrentIndex)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("确定")
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        root = QHBoxLayout()
        root.addWidget(self.category_list, 1)
        root.addWidget(self.stack, 3)
        outer = QVBoxLayout(self)
        outer.addLayout(root, 1)
        outer.addWidget(self.buttons)

        self._build_startup_page()
        self._build_appearance_page()
        self._build_text_page()
        self._build_folder_page()
        self._build_filetypes_page()
        self.category_list.setCurrentRow(0)

        # 颜色覆盖回滚(四期 T5,申报方案):颜色键不走 _options 快照(非
        # OPTION_DEFAULTS 键),构造期另立颜色快照,取消/Esc/关窗时恢复原 QSettings 值。
        # 连接顺序在 _emit_result 之前:rejected 时先回滚 QSettings 再广播构造快照,
        # 广播中的 _set_theme → view_colors 读到的即已回滚的覆盖(主窗 _colors 不残留在途色)
        self._color_snapshot = {role: color_override(role) for role in _ALL_COLOR_ROLES}
        # 回滚槽先于 _emit_result 连接:rejected 时先恢复 QSettings 再广播构造快照,
        # 广播中的 _set_theme → view_colors 读到的即已回滚的覆盖(主窗 _colors 不残留在途色)
        self.rejected.connect(self._restore_color_snapshot)

        self.accepted.connect(lambda: self._emit_result(save=True))
        self.rejected.connect(lambda: self._emit_result(save=False, snapshot=True))

    # ---- 页面构建(每页先赋初值,后连线,构造期不触发预览) ----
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
        for k in THEMES:
            self.cmb_theme.addItem(THEME_LABELS[k], k)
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
        for k, label in _TOOLBAR_LABELS:
            self.cmb_toolbar.addItem(label, k)
        h3.addWidget(self.cmb_toolbar)
        h3.addStretch()
        lay.addLayout(h3)

        # 初始化控件值(先赋值后连线,不触发预览)
        theme = str(self._options.get("appearance/theme", "system"))
        idx = self.cmb_theme.findData(theme)
        self.cmb_theme.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_font.setCurrentFont(QFont(str(self._options["appearance/mono_font"])))
        self.spin_size.setValue(int(self._options["appearance/font_size"]))
        self.cmb_toolbar.setCurrentIndex(
            {"icon": 0, "icon_text": 1, "text": 2}.get(
                str(self._options["appearance/toolbar_style"]), 0)
        )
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
        # 首页卡片背景不透明度(用户需求:空白页对比卡面背景透明度可设,默认 75%)
        h_op = QHBoxLayout()
        h_op.addWidget(QLabel("首页卡片不透明度"))
        self.spin_card_opacity = QSpinBox()
        self.spin_card_opacity.setRange(25, 100)
        self.spin_card_opacity.setSuffix(" %")
        h_op.addWidget(self.spin_card_opacity)
        h_op.addStretch()
        lay.addLayout(h_op)
        self.spin_card_opacity.setValue(int(self._options["appearance/home_card_opacity"]))
        self.spin_card_opacity.valueChanged.connect(
            lambda v: self._set("appearance/home_card_opacity", int(v), preview=True)
        )
        self.chk_syntax = QCheckBox("语法高亮")
        self.chk_syntax.setChecked(bool(self._options["appearance/syntax"]))
        self.chk_syntax.toggled.connect(
            lambda v: self._set("appearance/syntax", bool(v), preview=True)
        )
        lay.addWidget(self.chk_syntax)
        # 折叠相同段阈值(Task 5):连续全同行数 ≥ 该值收拢为折叠条
        h4 = QHBoxLayout()
        h4.addWidget(QLabel("折叠相同段阈值(行)"))
        self.spin_fold_threshold = QSpinBox()
        self.spin_fold_threshold.setRange(2, 20)
        h4.addWidget(self.spin_fold_threshold)
        h4.addStretch()
        lay.addLayout(h4)

        self.spin_fold_threshold.setValue(int(self._options["appearance/fold_threshold"]))
        self.spin_fold_threshold.valueChanged.connect(
            lambda v: self._set("appearance/fold_threshold", int(v), preview=True)
        )

        # 颜色定制三子页(四期 T5;FR-14-08 UI 面):文件夹视图/文件视图/图片比较
        # 默认值 = 无覆盖基础色板(base_colors;view_colors 会套用既有覆盖,重置后
        # 将回退到旧覆盖值而非主题默认——必须用纯净单例),resolved 主题在重开对话框时更新
        self.color_tabs = QTabWidget()
        self._color_pages: dict[str, ColorRolePage] = {}
        defaults = base_colors("system")
        for key, (title, groups) in _COLOR_GROUPS.items():
            page = ColorRolePage(groups, defaults, self._on_color_change)
            self._color_pages[key] = page
            self.color_tabs.addTab(page, title)
        h5 = QHBoxLayout()
        self.btn_color_reset = QPushButton("重置")
        self.btn_color_reset.setToolTip("清除当前选中角色的颜色覆盖(恢复主题默认)")
        self.btn_color_reset_all = QPushButton("全部恢复默认")
        self.btn_color_reset_all.setToolTip("清除全部颜色覆盖(取消对话框仍可回滚)")
        h5.addWidget(self.btn_color_reset)
        h5.addWidget(self.btn_color_reset_all)
        h5.addStretch()
        lay.addLayout(h5)
        lay.addWidget(self.color_tabs, 1)
        # 先赋值后连线(构造期不触发写入)
        self.btn_color_reset.clicked.connect(self._on_color_reset)
        self.btn_color_reset_all.clicked.connect(self._on_color_reset_all)
        lay.addStretch()

    def _build_text_page(self) -> None:
        lay = self._page()
        # 比较策略组(Task 4):三态空白 combo + 换行符/空行/大小写,均为新建会话默认值
        grp = QGroupBox("比较策略")
        glay = QVBoxLayout(grp)
        h = QHBoxLayout()
        h.addWidget(QLabel("空白处理"))
        self.cmb_ws_mode = QComboBox()
        for k, label in _WS_MODE_LABELS:
            self.cmb_ws_mode.addItem(label, k)
        h.addWidget(self.cmb_ws_mode)
        h.addStretch()
        glay.addLayout(h)
        self.chk_eol = QCheckBox("忽略换行符差异")
        self.chk_blank = QCheckBox("忽略空行")
        self.chk_case = QCheckBox("忽略大小写")
        # 四期(Task 3):移动块检测(默认开)/相似行配对(默认关)
        self.chk_detect_moves = QCheckBox("检测移动的区块")
        self.chk_similar = QCheckBox("匹配相似行的行")
        # 初始化控件值(先赋值后连线,构造期不触发预览)
        self.cmb_ws_mode.setCurrentIndex(_WS_MODE_INDEX[bools_to_ws_mode(
            bool(self._options["text/ignore_whitespace"]),
            bool(self._options["text/ignore_all_whitespace"]),
        )])
        self.chk_eol.setChecked(bool(self._options["text/ignore_eol"]))
        self.chk_blank.setChecked(bool(self._options["text/ignore_blank_lines"]))
        self.chk_case.setChecked(bool(self._options["text/ignore_case"]))
        self.chk_detect_moves.setChecked(bool(self._options["text/detect_moves"]))
        self.chk_similar.setChecked(bool(self._options["text/similar_lines"]))
        self.cmb_ws_mode.currentIndexChanged.connect(lambda _i: self._set_ws_mode())
        self.chk_eol.toggled.connect(lambda v: self._set("text/ignore_eol", bool(v)))
        self.chk_blank.toggled.connect(lambda v: self._set("text/ignore_blank_lines", bool(v)))
        self.chk_case.toggled.connect(lambda v: self._set("text/ignore_case", bool(v)))
        self.chk_detect_moves.toggled.connect(
            lambda v: self._set("text/detect_moves", bool(v)))
        self.chk_similar.toggled.connect(lambda v: self._set("text/similar_lines", bool(v)))
        glay.addWidget(self.chk_eol)
        glay.addWidget(self.chk_blank)
        glay.addWidget(self.chk_case)
        glay.addWidget(self.chk_detect_moves)
        glay.addWidget(self.chk_similar)
        lay.addWidget(grp)
        # 编辑器组(四期 Task 3 键面 + T7 广播接线):行内粒度 radio + 显示行内差异
        # + Tab 空格 —— 三键即时广播面(T7:set_inline_options / set_tab_spaces)
        grp_ed = QGroupBox("编辑器")
        glay_ed = QVBoxLayout(grp_ed)
        h_gran = QHBoxLayout()
        h_gran.addWidget(QLabel("行内差异粒度"))
        self.rb_word = QRadioButton("词级")
        self.rb_char = QRadioButton("字符级")
        h_gran.addWidget(self.rb_word)
        h_gran.addWidget(self.rb_char)
        h_gran.addStretch()
        glay_ed.addLayout(h_gran)
        self.chk_show_inline = QCheckBox("显示行内差异")
        self.chk_tab_spaces = QCheckBox("Tab 键插入空格")
        (self.rb_char if str(self._options["text/inline_granularity"]) == "char"
         else self.rb_word).setChecked(True)
        self.chk_show_inline.setChecked(bool(self._options["text/show_inline"]))
        self.chk_tab_spaces.setChecked(bool(self._options["text/tab_inserts_spaces"]))
        self.rb_word.toggled.connect(
            lambda on: on and self._set("text/inline_granularity", "word", preview=True))
        self.rb_char.toggled.connect(
            lambda on: on and self._set("text/inline_granularity", "char", preview=True))
        self.chk_show_inline.toggled.connect(
            lambda v: self._set("text/show_inline", bool(v), preview=True))
        self.chk_tab_spaces.toggled.connect(
            lambda v: self._set("text/tab_inserts_spaces", bool(v), preview=True))
        glay_ed.addWidget(self.chk_show_inline)
        glay_ed.addWidget(self.chk_tab_spaces)
        lay.addWidget(grp_ed)
        # 显示控制(Task 6):空白符号可视化 / 自动换行 / Tab 宽度(即时预览 → 广播)
        self.chk_show_ws = QCheckBox("显示空白字符")
        self.chk_wrap = QCheckBox("自动换行")
        self.chk_show_ws.setChecked(bool(self._options["appearance/show_whitespace"]))
        self.chk_wrap.setChecked(bool(self._options["appearance/wrap"]))
        h3 = QHBoxLayout()
        h3.addWidget(QLabel("Tab 宽度"))
        self.spin_tab_width = QSpinBox()
        self.spin_tab_width.setRange(2, 8)
        h3.addWidget(self.spin_tab_width)
        h3.addStretch()
        lay.addLayout(h3)
        # 初始化控件值后连线(构造期不触发预览)
        self.chk_show_ws.toggled.connect(
            lambda v: self._set("appearance/show_whitespace", bool(v), preview=True)
        )
        self.chk_wrap.toggled.connect(
            lambda v: self._set("appearance/wrap", bool(v), preview=True)
        )
        self.spin_tab_width.setValue(int(self._options["appearance/tab_width"]))
        self.spin_tab_width.valueChanged.connect(
            lambda v: self._set("appearance/tab_width", int(v), preview=True)
        )
        lay.addWidget(self.chk_show_ws)
        lay.addWidget(self.chk_wrap)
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

        self.cmb_mode.setCurrentIndex(
            0 if str(self._options["folder/default_mode"]) == "binary" else 1)
        self.spin_tol.setValue(float(self._options["folder/tolerance_sec"]))
        self.cmb_mode.currentIndexChanged.connect(
            lambda _i: self._set("folder/default_mode",
                                 self.cmb_mode.currentData() or "binary")
        )
        self.spin_tol.valueChanged.connect(
            lambda v: self._set("folder/tolerance_sec", float(v))
        )
        # 四期(Task 3):包含子目录 / 忽略代码页差异(T2 审查盲区文案入 tooltip)
        self.chk_subdirs = QCheckBox("包含子目录")
        self.chk_codepage = QCheckBox("忽略代码页差异")
        self.chk_codepage.setToolTip(_CODEPAGE_NOTE)
        self.chk_subdirs.setChecked(bool(self._options["folder/include_subdirs"]))
        self.chk_codepage.setChecked(bool(self._options["folder/ignore_codepage"]))
        self.chk_subdirs.toggled.connect(
            lambda v: self._set("folder/include_subdirs", bool(v)))
        self.chk_codepage.toggled.connect(
            lambda v: self._set("folder/ignore_codepage", bool(v)))
        lay.addWidget(self.chk_subdirs)
        lay.addWidget(self.chk_codepage)
        # 五期任务:忽略黑名单管理面(用户级持久化;会话级忽略仅在会话内存,不经此)
        # 五期优化:空格分隔文本框 → 列表控件逐条管理(增/删/改,见 GlobListEdit)
        note = QLabel(
            "忽略规则用 glob 通配符(* 任意段、** 跨目录、? 单字符),一行一样式:"
            "文件样式匹配相对路径,目录样式匹配目录路径或目录名。"
            "命中项标为「已忽略」——不参与比较判定与同步;右键菜单"
            "「添加至忽略列表(用户级别)」写入的条目也在此管理。"
            "规则对当前会话按 F5 重新加载后生效。"
        )
        note.setWordWrap(True)
        lay.addWidget(note)
        for label_text, attr, key in (
            ("忽略文件样式", "lst_exclude_globs", "folder/exclude_globs"),
            ("忽略目录样式", "lst_exclude_dir_globs", "folder/exclude_dir_globs"),
        ):
            w = GlobListEdit(
                label_text, str(self._options[key]).split(),
                on_change=lambda text, k=key: self._set(k, str(text), preview=True))
            setattr(self, attr, w)
            lay.addWidget(w)
        self.chk_show_ignored = QCheckBox("显示已忽略项")
        self.chk_show_ignored.setChecked(bool(self._options["folder/show_ignored"]))
        self.chk_show_ignored.toggled.connect(
            lambda v: self._set("folder/show_ignored", bool(v), preview=True))
        lay.addWidget(self.chk_show_ignored)
        lay.addStretch()

    def _build_filetypes_page(self) -> None:
        """文件类型页(四期 Task 3):下钻路由的图片/二进制 glob 扩展名表(空格分隔)。"""
        lay = self._page()
        note = QLabel(
            "用于文件夹比较双击下钻路由:命中图片扩展名直接打开图片比较,"
            "命中二进制扩展名提示改用十六进制比较,其余建文本比较。"
            "扩展名用 glob 通配符,以空格分隔;变更仅影响之后的下钻。"
        )
        note.setWordWrap(True)
        lay.addWidget(note)
        for label_text, attr, key in (
            ("图片扩展名", "ed_image_exts", "filetypes/image_exts"),
            ("二进制扩展名", "ed_binary_exts", "filetypes/binary_exts"),
        ):
            row = QHBoxLayout()
            row.addWidget(QLabel(label_text))
            edit = QLineEdit(str(self._options[key]))
            setattr(self, attr, edit)
            row.addWidget(edit, 1)
            lay.addLayout(row)
            # 初始化在上循环已先于连线;QLineEdit 每键独立闭包捕获 key
            edit.textChanged.connect(
                lambda text, k=key: self._set(k, str(text)))
        lay.addStretch()

    # ---- 选项存取与预览 ----
    def _set_ws_mode(self) -> None:
        """空白处理三态 → 两 bool(与旧 chk_ws 一样不触发即时预览:策略键仅影响新会话)。"""
        ws, all_ws = ws_mode_to_bools(str(self.cmb_ws_mode.currentData() or "compare"))
        self._options["text/ignore_whitespace"] = ws
        self._options["text/ignore_all_whitespace"] = all_ws

    def _set(self, key: str, value, preview: bool = False) -> None:
        self._options[key] = value
        if preview and self._on_preview is not None:
            self._on_preview(dict(self._options))

    def set_option(self, key: str, value) -> None:
        """程序化改值(测试/外部用):与控件变更一样即时预览。"""
        self._options[key] = value
        if self._on_preview is not None:
            self._on_preview(dict(self._options))

    # ---- 颜色定制(四期 T5):写侧校验后即时落 QSettings(预览态),取消快照回滚 ----
    def color_page(self, key: str) -> ColorRolePage:
        """颜色子页访问器(测试/外部用):key ∈ {"folder", "file", "image"}。"""
        return self._color_pages[key]

    def _on_color_change(self, role: str, value: str) -> None:
        """合法色值落盘:即时写 QSettings(预览态);不触发 on_preview(简化申报:
        预览反馈止于对话框色块,开视图在确定时统一广播刷新,取消走颜色快照回滚)。"""
        set_color_override(role, value)

    def _on_color_reset(self) -> None:
        """重置当前子页当前选中角色(删该键 = 恢复主题默认)。"""
        page = self.color_tabs.currentWidget()
        if isinstance(page, ColorRolePage) and page.current_role() is not None:
            page.reset_role(page.current_role())

    def _on_color_reset_all(self) -> None:
        """全部恢复默认:清全部 appearance/color/* 键(取消对话框仍可快照回滚)。"""
        for page in self._color_pages.values():
            for role in page.roles():
                set_color_override(role, None)
            page.refresh_all()

    def _restore_color_snapshot(self) -> None:
        """取消/Esc/关窗 → 颜色覆盖恢复构造期快照:未设角色删键,已设角色回写原值。"""
        for role, value in self._color_snapshot.items():
            set_color_override(role, value)

    def result_options(self) -> dict:
        return dict(self._options)

    def _emit_result(self, save: bool, snapshot: bool = False) -> None:
        if self._on_preview is None:
            return
        data = self._snapshot if snapshot else self._options
        self._on_preview(dict(data), save=save)
