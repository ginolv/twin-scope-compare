"""GUI 测试公共 helpers(二期积压收尾):合并各测试文件散落的等待/替身/造数工具。

签名取现实现中最通用者,各测试文件以 import 替换本地副本;断言一律不改。
"""
from __future__ import annotations

import os
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, Signal


def wait_until(pred: Callable[[], bool], qapp, timeout_s: float = 10.0,
               msg: str = "") -> None:
    """泵事件循环直至 pred() 为真;超时 raise AssertionError(msg 或默认文案)。"""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError(msg or "等待超时")


class FakeWorker(QObject):
    """替身 Worker:只保留信号挂接面,不发线程(守卫连线测试用)。

    签名兼容原两变体:test_main_window 的 ``__init__(fn, parent=None)`` 与
    test_edit_mode/test_copy_save 的 ``__init__(*a, **k)``。
    """

    progressed = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)
    was_cancelled = Signal()

    def __init__(self, fn=None, parent=None, *a, **k) -> None:
        super().__init__(parent)

    def start(self) -> None:
        pass

    def cancel(self) -> None:
        pass

    def isRunning(self) -> bool:
        return False

    def wait(self, ms: int = 0) -> bool:
        return True


def make_mw(qapp, monkeypatch):
    """构造 MainWindow 并以 FakeWorker 替换 Worker(不发真线程)。

    qapp 形参为调用面兼容保留(原 ``_window`` 生成器签名);QSettings 已由
    tests/gui/conftest.py 的 autouse fixture 按 tmp_path 隔离。
    """
    from twinscope.gui import main_window as mw

    monkeypatch.setattr(mw, "Worker", FakeWorker)
    return mw.MainWindow()


class FakeCombo:
    """QComboBox 替身:记录 setEditText 最后一次文本(setup 预填断言用)。"""

    def __init__(self) -> None:
        self.text = ""

    def setEditText(self, t: str) -> None:
        self.text = t


def stub_dialog(monkeypatch, name: str, returns: dict | None = None, *,
                code=None, created: list | None = None, combos: tuple = (),
                module=None):
    """把 ``<module>.<name>``(module 缺省为 mw)替换为对话框桩(接线测试不弹真实模态)。

    - name: 模块上的属性名(如 mw.FolderSetupDialog / hex_view.HexFindDialog)
    - module: 承载该对话框类属性的模块;None = main_window(既有全部 setup 对话框;
      视图内聚对话框传其视图模块,如 hex_view)
    - returns: 属性 → 值,实例化时逐一直读(setup_dialogs 桩面:路径/分隔符等;
      hex 查找桩面:query/is_hex)
    - combos: 以 FakeCombo 充当的属性名(mw 在 exec 前会 setEditText 预填)
    - code: exec() 返回值;None 视为 Accepted
    - created: 传入 list 时收集每次实例化(供预填断言)
    """
    from PySide6.QtWidgets import QDialog

    from twinscope.gui import main_window as mw

    resolved = QDialog.DialogCode.Accepted if code is None else code

    class _StubDlg:
        DialogCode = QDialog.DialogCode

        def __init__(self, parent=None) -> None:
            for attr in combos:
                setattr(self, attr, FakeCombo())
            for attr, value in (returns or {}).items():
                setattr(self, attr, value)
            if created is not None:
                created.append(self)

        def exec(self):
            return resolved

    monkeypatch.setattr(mw if module is None else module, name, _StubDlg)
    return _StubDlg


def two_files(tmp_path, left_text: str = "alpha\n", right_text: str = "beta\n",
              *, ext: str = "txt") -> tuple[str, str]:
    """写一对文本文件并返回两侧路径字符串(newline="\\n" 钉住 LF,不经平台翻译)。"""
    a = tmp_path / f"a.{ext}"
    a.write_text(left_text, encoding="utf-8", newline="\n")
    b = tmp_path / f"b.{ext}"
    b.write_text(right_text, encoding="utf-8", newline="\n")
    return str(a), str(b)


def write_tree(root, files: dict[str, str]) -> None:
    """在 root 下按 {"相对/路径": "内容"} 造文件树(newline="" 原样写入)。"""
    for rel, content in files.items():
        p = os.path.join(str(root), *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)


def stub_question(monkeypatch, answer):
    """QMessageBox.question 替身:返回预设按钮并记录调用参数。"""
    from PySide6.QtWidgets import QMessageBox

    calls: list = []
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: (calls.append(a), answer)[1]),
    )
    return calls
