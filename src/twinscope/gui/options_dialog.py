"""选项对话框:五类设置,即时预览,OK 持久化,取消回滚(FR-14-07 + 四期键面)。"""
from __future__ import annotations

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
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
    QRadioButton,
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
    "appearance/syntax": True,
    "appearance/fold_threshold": 3,
    "appearance/show_whitespace": False,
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
    "filetypes/image_exts": "*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff",
    "filetypes/binary_exts": "*.bin *.frx",
}

_CATEGORIES = ("启动", "外观", "文本视图", "文件夹视图", "文件类型")

_CODEPAGE_NOTE = "仅内容模式;UTF-16 与二进制文件不适用"  # T2 审查披露盲区文案

_THEME_LABELS = (("system", "跟随系统"), ("light", "浅色"), ("dark", "深色"))
_TOOLBAR_LABELS = (("icon", "仅图标"), ("icon_text", "图标+文字"), ("text", "仅文字"))
_WS_MODE_LABELS = (("compare", "不忽略"), ("collapse", "折叠空白"), ("all", "删除全部空白"))
_WS_MODE_INDEX = {"compare": 0, "collapse": 1, "all": 2}


def ws_mode_to_bools(mode: str) -> tuple[bool, bool]:
    """空白处理三态 → (text/ignore_whitespace, text/ignore_all_whitespace) 两 bool。"""
    return {"compare": (False, False), "collapse": (True, False), "all": (True, True)}.get(
        mode, (False, False)
    )


def bools_to_ws_mode(ignore_ws: bool, ignore_all: bool) -> str:
    """两 bool → 三态;存量脏数据(all=True 且 ws=False)按 all 归位。"""
    return "all" if ignore_all else ("collapse" if ignore_ws else "compare")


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
        self.setMinimumSize(680, 440)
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
        for k, label in _THEME_LABELS:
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
        for k, label in _TOOLBAR_LABELS:
            self.cmb_toolbar.addItem(label, k)
        h3.addWidget(self.cmb_toolbar)
        h3.addStretch()
        lay.addLayout(h3)

        # 初始化控件值(先赋值后连线,不触发预览)
        theme = str(self._options.get("appearance/theme", "system"))
        self.cmb_theme.setCurrentIndex({"system": 0, "light": 1, "dark": 2}.get(theme, 0))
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
        # 编辑器组(四期 Task 3):行内粒度 radio + 显示行内差异 + Tab 空格
        # 粒度/显示开关按设计属渲染层即时广播面,但广播接线在 T7——本期零广播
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
            lambda on: on and self._set("text/inline_granularity", "word"))
        self.rb_char.toggled.connect(
            lambda on: on and self._set("text/inline_granularity", "char"))
        self.chk_show_inline.toggled.connect(
            lambda v: self._set("text/show_inline", bool(v)))
        self.chk_tab_spaces.toggled.connect(
            lambda v: self._set("text/tab_inserts_spaces", bool(v)))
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

    def result_options(self) -> dict:
        return dict(self._options)

    def _emit_result(self, save: bool, snapshot: bool = False) -> None:
        if self._on_preview is None:
            return
        data = self._snapshot if snapshot else self._options
        self._on_preview(dict(data), save=save)
