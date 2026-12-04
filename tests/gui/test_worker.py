import time

from PySide6.QtCore import QEventLoop, QTimer

from twinscope.app.orchestrator import Worker


def _wait(w: Worker, ms: int = 8000) -> dict:
    got: dict = {}
    loop = QEventLoop()
    w.done.connect(lambda v: (got.__setitem__("v", v), loop.quit()))
    w.failed.connect(lambda m: (got.__setitem__("f", m), loop.quit()))
    w.was_cancelled.connect(lambda: (got.__setitem__("c", True), loop.quit()))
    QTimer.singleShot(ms, loop.quit)
    w.start()
    loop.exec()
    return got


def test_worker_done(qapp):
    w = Worker(lambda token, progress: 42)
    assert _wait(w) == {"v": 42}


def test_worker_failed(qapp):
    def fn(token, progress):
        raise OSError("磁盘坏了")

    w = Worker(fn)
    assert _wait(w) == {"f": "磁盘坏了"}


def test_worker_cancel(qapp):
    def fn(token, progress):
        for _ in range(200):
            token.check()
            time.sleep(0.005)
        return "finished"

    w = Worker(fn)
    QTimer.singleShot(50, w.cancel)
    assert _wait(w).get("c") is True


def test_worker_progress(qapp):
    msgs = []

    def fn(token, progress):
        progress(1, 2, "一半")
        return None

    w = Worker(fn)
    w.progressed.connect(lambda d, t, m: msgs.append((d, t, m)))
    _wait(w)
    assert msgs == [(1, 2, "一半")]
