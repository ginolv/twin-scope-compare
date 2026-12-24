"""后台线程编排:QThread worker,进度/取消/结果经信号回 UI 线程(spec §6)。"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QThread, Signal

from ..core.types import CancellationToken, CancelledError

ProgressFn = Callable[[int, int, str], None]
TaskFn = Callable[[CancellationToken, ProgressFn], object]


class Worker(QThread):
    progressed = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)
    was_cancelled = Signal()

    def __init__(self, fn: TaskFn, parent=None) -> None:
        super().__init__(parent)
        self._fn = fn
        self._token = CancellationToken()  # 启动前取消亦有效

    def run(self) -> None:
        try:
            result = self._fn(self._token, lambda d, t, m: self.progressed.emit(d, t, m))
            self.done.emit(result)
        except CancelledError:
            self.was_cancelled.emit()
        except Exception as e:  # noqa: BLE001 —— 跨线程只能传字符串
            self.failed.emit(str(e))

    def cancel(self) -> None:
        self._token.cancel()
