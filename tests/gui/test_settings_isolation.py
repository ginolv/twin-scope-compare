"""冒烟隔离守卫:环境变量 TWINSCOPE_SETTINGS_DIR 让两条 QSettings 路径都改道
<dir>/settings.ini(IniFormat)——设置漏斗 `_settings()` 与 `main()` 的启动主题读取,
独立验收冒烟(不走 pytest)不再污染真实用户配置。
"""

import sys
from pathlib import Path

from PySide6.QtCore import QSettings

from twinscope.gui import main_window as mw

ENV = "TWINSCOPE_SETTINGS_DIR"

# conftest autouse 在测试装配期才 monkeypatch mw._settings;模块导入发生在收集期,
# 此处捕获的是真实实现,供直接检验漏斗本体(绕开 conftest 的隔离替身)。
_REAL_SETTINGS = mw._settings


def test_env_override_redirects_settings_to_ini(tmp_path, monkeypatch):
    d = tmp_path / "iso"
    monkeypatch.setenv(ENV, str(d))
    s = _REAL_SETTINGS()
    assert s.format() == QSettings.Format.IniFormat
    assert Path(s.fileName()) == d / "settings.ini"
    s.setValue("probe", "1")
    s.sync()
    assert (d / "settings.ini").exists(), "写入必须落在隔离目录"


def test_env_override_absent_keeps_user_scope(tmp_path, monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    assert "settings.ini" not in _REAL_SETTINGS().fileName()


def test_env_override_empty_string_keeps_user_scope(tmp_path, monkeypatch):
    monkeypatch.setenv(ENV, "")
    assert "settings.ini" not in _REAL_SETTINGS().fileName()


def test_main_reads_theme_through_settings_seam(qapp, monkeypatch):
    seen = []

    class _StubSettings:
        def value(self, key, default=None):
            seen.append((key, default))
            return "dark"

    def _boom(*a, **k):
        raise AssertionError("main() 不得原生构造 QSettings,必须经 _settings() 漏斗")

    class _FakeWin:
        def show(self) -> None:
            pass

    monkeypatch.setattr(mw, "_settings", _StubSettings)
    monkeypatch.setattr(mw, "QSettings", _boom)  # 任何漏斗外的原生构造即刻暴露
    monkeypatch.setattr(mw, "MainWindow", _FakeWin)
    monkeypatch.setattr(mw, "_startup_sessions", lambda w, argv: None)
    monkeypatch.setattr(mw.QApplication, "exec", staticmethod(lambda: 0))
    monkeypatch.setattr(sys, "argv", ["twinscope"])
    assert mw.main() == 0
    assert ("theme", "system") in seen, "main() 的主题读取必须走 _settings()"
