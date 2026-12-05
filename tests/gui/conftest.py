import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture(autouse=True)
def _fresh_settings(tmp_path, monkeypatch):
    """所有 GUI 测试默认使用 tmp_path 隔离的 QSettings(与各测试内局部 _fresh_settings
    打同一属性 mw._settings)。

    测试体内再次 monkeypatch.setattr(mw, "_settings", ...) 时后写者胜出;
    monkeypatch 首次 setattr 记录原实现,撤销时统一还原,不污染真实用户配置。
    """
    from PySide6.QtCore import QSettings

    from twinscope.gui import main_window as mw

    monkeypatch.setattr(
        mw,
        "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )
