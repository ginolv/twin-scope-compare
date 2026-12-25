"""新建会话的 setup 对话框(一期规格 §3;10A:文本比较 setup 三源化)。

- FileCompareSetupDialog:文件比较 setup,两个文件选择器(原文本比较 setup 更名语义)。
- TextCompareSetupDialog:文本比较 setup,每侧来源三选一(文件|粘贴板|空白)+ 联动控件。
- TableSetupDialog:表格比较 setup(phase2 §5),双文件 + 分隔符 + 行序/主键对齐模式。
- HexSetupDialog:十六进制比较 setup(phase3 §5),双文件(即时存在性校验)。
"""
from __future__ import annotations

import os

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .session import SideSource


def path_row(parent: QWidget, label: str, kind: str, is_dir: bool) -> tuple[QWidget, QComboBox]:
    # 延迟导入:main_window 反向导入本模块,模块级导入会形成循环(main_window 先加载时失败)
    from .main_window import load_recents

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


def _check_path(hint: QLabel, path: str) -> bool:
    """单路径即时校验:空 / 不存在 → 红字提示;返回是否有效(表格/十六进制 setup 共用)。"""
    msg, red = "", False
    if not path:
        msg, red = "未选择文件", True
    elif not os.path.isfile(path):
        msg, red = f"文件不存在:{path}", True
    hint.setText(msg)
    hint.setStyleSheet("color: #d32f2f;" if red else "")
    return not red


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


class FileCompareSetupDialog(_SetupDialog):
    """文件比较 setup(10A,原文本比较 setup 更名语义):两侧均为真实存在的文件。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent, "文件比较", "左侧文件", "右侧文件", "text", False)


class TripleFileSetupDialog(QDialog):
    """三方文件比较 setup(10C):三个文件选择器(左=基准 / 中 / 右),复用 path_row
    与最近列表。存在性校验沿用两方对话框做法不做即时校验,由创建入口状态栏提示。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("三方文件比较")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        t = QLabel("三方文件比较:左栏为基准")
        f = t.font()
        f.setPointSize(14)
        f.setBold(True)
        t.setFont(f)
        v.addWidget(t)
        row_a, self.combo_left = path_row(self, "左侧文件(基准)", "text", False)
        row_b, self.combo_mid = path_row(self, "中间文件", "text", False)
        row_c, self.combo_right = path_row(self, "右侧文件", "text", False)
        v.addWidget(row_a)
        v.addWidget(row_b)
        v.addWidget(row_c)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("比较")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)

    @property
    def path_a(self) -> str:
        return self.combo_left.currentText().strip()

    @property
    def path_b(self) -> str:
        return self.combo_mid.currentText().strip()

    @property
    def path_c(self) -> str:
        return self.combo_right.currentText().strip()


class TextCompareSetupDialog(QDialog):
    """文本比较 setup(10A):每侧来源三选一(文件 | 粘贴板 | 空白)+ 联动控件。

    文件 → 路径选择器;粘贴板 → 字符数预览;空白 → 无需输入。
    """

    SOURCE_ITEMS = ("文件", "粘贴板", "空白")
    MODES = ("file", "clipboard", "blank")

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("文本比较")
        self.setMinimumWidth(620)
        v = QVBoxLayout(self)
        t = QLabel("文本比较:每侧来源可选 文件 / 粘贴板 / 空白")
        f = t.font()
        f.setPointSize(14)
        f.setBold(True)
        t.setFont(f)
        v.addWidget(t)

        self._rows: dict[str, dict] = {}
        # 默认来源 = 空白(五期追加需求):两侧都无需先选文件即可开比较
        self._modes: dict[str, str] = {"left": "blank", "right": "blank"}
        sides = QVBoxLayout()
        for side, label in (("left", "左侧来源"), ("right", "右侧来源")):
            wrap = QWidget()
            wl = QVBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            h = QHBoxLayout()
            h.addWidget(QLabel(label))
            mode = QComboBox()
            mode.addItems(list(self.SOURCE_ITEMS))
            mode.currentIndexChanged.connect(lambda idx, s=side: self._on_mode_changed(s, idx))
            h.addWidget(mode)
            h.addStretch(1)
            wl.addLayout(h)
            row, combo = path_row(self, "路径", "text", False)
            wl.addWidget(row)
            clip_label = QLabel("")
            wl.addWidget(clip_label)
            hint = QLabel("")
            wl.addWidget(hint)
            self._rows[side] = {
                "mode": mode,
                "combo": combo,
                "row": row,
                "clip_label": clip_label,
                "hint": hint,
            }
            sides.addWidget(wrap)
        v.addLayout(sides)
        # 左右路径下拉别名(与 _SetupDialog 一致;path_row 逐侧构建后回填)
        self.combo_left = self._rows["left"]["combo"]
        self.combo_right = self._rows["right"]["combo"]
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("比较")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)
        for side in ("left", "right"):
            self._rows[side]["combo"].editTextChanged.connect(lambda _t: self.refresh_state())
        # 下拉显示同步到默认模式(须在按钮创建后:联动回调会读取确定按钮可用性)
        for side, mode in self._modes.items():
            self._rows[side]["mode"].setCurrentIndex(self.MODES.index(mode))
        self.refresh_state()

    # ---- 来源切换与联动 ----
    def _on_mode_changed(self, side: str, idx: int) -> None:
        self._modes[side] = self.MODES[idx]
        self.refresh_state()

    def set_side_mode(self, side: str, mode: str) -> None:
        idx = self.MODES.index(mode)
        cb = self._rows[side]["mode"]  # 同步下拉显示;屏蔽信号避免回调递归
        cb.blockSignals(True)
        cb.setCurrentIndex(idx)
        cb.blockSignals(False)
        self._on_mode_changed(side, idx)

    def refresh_state(self) -> None:
        """联动与即时校验(矩阵 5):文件 → 路径行 + 存在性校验;粘贴板 → 字符数预览
        + 空剪贴板红字;空白 → 无需输入。任一侧无效 → 红字提示并禁用确定。"""
        from PySide6.QtWidgets import QApplication

        clip_text = QApplication.clipboard().text()
        all_valid = True
        for side in ("left", "right"):
            mode = self._modes[side]
            self._rows[side]["row"].setVisible(mode == "file")
            self._rows[side]["clip_label"].setVisible(mode == "clipboard")
            hint = self._rows[side]["hint"]
            red = False
            msg = ""
            if mode == "clipboard":
                self._rows[side]["clip_label"].setText(f"剪贴板:{len(clip_text)} 字符")
                if not clip_text:  # 空剪贴板侧不可比较(沿用一期交互)
                    msg, red = "剪贴板为空——该侧将不可比较", True
            elif mode == "file":
                p = self._rows[side]["combo"].currentText().strip()
                if not p:
                    msg, red = "未选择文件", True
                elif not os.path.isfile(p):
                    msg, red = f"文件不存在:{p}", True
            hint.setText(msg)
            hint.setStyleSheet("color: #d32f2f;" if red else "")
            all_valid = all_valid and not red
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(all_valid)

    # ---- 结果 ----
    def sources(self) -> tuple[SideSource, SideSource]:
        def src(side: str) -> SideSource:
            mode = self._modes[side]
            if mode == "file":
                return SideSource.file(self._rows[side]["combo"].currentText().strip())
            if mode == "clipboard":
                return SideSource.clipboard("")  # 占位:主线程创建会话时快照剪贴板
            return SideSource.blank("")  # 占位:主线程创建会话时分配 scratch

        return src("left"), src("right")


class TableSetupDialog(QDialog):
    """表格比较 setup(phase2 §5):双文件 + 分隔符(,/;/Tab)+ 对齐模式(行序/主键)。

    主键列 spin 仅主键模式可用(默认 0);任一路径不存在 → 红字提示并禁用确定
    (即时校验,同 TextCompareSetupDialog 模式)。
    """

    DELIMITERS = (",", ";", "Tab")  # 显示值;Tab → "\t"
    MODES = ("row", "key")
    MODE_ITEMS = ("行序对齐", "主键对齐")

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("表格比较")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        t = QLabel("表格比较:CSV/TSV 双表逐单元格对比")
        f = t.font()
        f.setPointSize(14)
        f.setBold(True)
        t.setFont(f)
        v.addWidget(t)

        row_l, self.combo_left = path_row(self, "左侧文件", "table", False)
        row_r, self.combo_right = path_row(self, "右侧文件", "table", False)
        v.addWidget(row_l)
        v.addWidget(row_r)
        self._hints: dict[str, QLabel] = {}
        for side in ("left", "right"):
            hint = QLabel("")
            v.addWidget(hint)
            self._hints[side] = hint

        opt_row = QHBoxLayout()
        opt_row.addWidget(QLabel("分隔符"))
        self._delim_combo = QComboBox()
        self._delim_combo.addItems(list(self.DELIMITERS))
        opt_row.addWidget(self._delim_combo)
        opt_row.addSpacing(16)
        opt_row.addWidget(QLabel("对齐模式"))
        self._mode_combo = QComboBox()
        self._mode_combo.addItems(list(self.MODE_ITEMS))
        self._mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        opt_row.addWidget(self._mode_combo)
        opt_row.addSpacing(16)
        opt_row.addWidget(QLabel("主键列"))
        self.key_spin = QSpinBox()
        self.key_spin.setRange(0, 9999)
        self.key_spin.setValue(0)
        opt_row.addWidget(self.key_spin)
        opt_row.addStretch(1)
        v.addLayout(opt_row)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("比较")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)

        self.combo_left.editTextChanged.connect(lambda _t: self.refresh_state())
        self.combo_right.editTextChanged.connect(lambda _t: self.refresh_state())
        self._delim_combo.currentIndexChanged.connect(lambda _i: self.refresh_state())
        self.refresh_state()

    def _on_mode_changed(self, idx: int) -> None:
        self.refresh_state()

    def refresh_state(self) -> None:
        """即时校验:两文件均需存在;任一无效 → 红字 + 确定禁用(主键列随模式启用)。"""
        valid = _check_path(self._hints["left"], self.combo_left.currentText().strip())
        valid = _check_path(self._hints["right"], self.combo_right.currentText().strip()) and valid
        self.key_spin.setEnabled(self.mode == "key")
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(valid)

    # ---- 结果 ----
    @property
    def left_path(self) -> str:
        return self.combo_left.currentText().strip()

    @property
    def right_path(self) -> str:
        return self.combo_right.currentText().strip()

    @property
    def delimiter(self) -> str:
        item = self._delim_combo.currentText()
        return "\t" if item == "Tab" else item

    @property
    def mode(self) -> str:
        return self.MODES[self._mode_combo.currentIndex()]

    @property
    def key_col(self) -> int:
        return self.key_spin.value()


class HexSetupDialog(QDialog):
    """十六进制比较 setup(phase3 §5):双二进制文件 + 即时存在性校验。

    任一路径不存在 → 红字提示并禁用确定(即时校验,同 TableSetupDialog 模式,
    共用 _check_path);最近列表用 "hex" 键(创建成功后由主窗口推进)。
    """

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("十六进制比较")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        t = QLabel("十六进制比较:字节级网格对比(16 字节/行)")
        f = t.font()
        f.setPointSize(14)
        f.setBold(True)
        t.setFont(f)
        v.addWidget(t)

        row_l, self.combo_left = path_row(self, "左侧文件", "hex", False)
        row_r, self.combo_right = path_row(self, "右侧文件", "hex", False)
        v.addWidget(row_l)
        v.addWidget(row_r)
        self._hints: dict[str, QLabel] = {}
        for side in ("left", "right"):
            hint = QLabel("")
            v.addWidget(hint)
            self._hints[side] = hint

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setText("比较")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        v.addWidget(self.buttons)

        self.combo_left.editTextChanged.connect(lambda _t: self.refresh_state())
        self.combo_right.editTextChanged.connect(lambda _t: self.refresh_state())
        self.refresh_state()

    def refresh_state(self) -> None:
        """即时校验:两文件均需存在;任一无效 → 红字 + 确定禁用。"""
        valid = _check_path(self._hints["left"], self.left_path)
        valid = _check_path(self._hints["right"], self.right_path) and valid
        self.buttons.button(QDialogButtonBox.StandardButton.Ok).setEnabled(valid)

    # ---- 结果 ----
    @property
    def left_path(self) -> str:
        return self.combo_left.currentText().strip()

    @property
    def right_path(self) -> str:
        return self.combo_right.currentText().strip()
