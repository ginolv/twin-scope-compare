"""应用图标测试(Task 11):多尺寸程序化绘制、确定性、生成脚本产物与运行时接线。"""
from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path

import pytest

from PySide6.QtCore import QSize
from PySide6.QtGui import QIcon, QImage

from twinscope.gui.app_icon import ICON_SIZES, build_icon, render_icon_pixmap

ROOT = Path(__file__).resolve().parents[2]


def _load_gen_icon():
    """tools/gen_icon.py 为独立脚本(非包成员),按路径加载。"""
    path = ROOT / "tools" / "gen_icon.py"
    spec = importlib.util.spec_from_file_location("gen_icon", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ico_entries(data: bytes) -> list[tuple[int, int, bytes]]:
    """解析 ICO 容器:返回 (宽, 高, 条目原始数据) 列表(ICO 目录中 256 编码为 0)。"""
    _res, typ, count = struct.unpack("<HHH", data[:6])
    assert typ == 1, "ICO 文件类型应为 1(icon)"
    entries = []
    off = 6
    for _ in range(count):
        w, h, _colors, _r, _planes, _bpp, nbytes, doff = struct.unpack(
            "<BBBBHHII", data[off:off + 16]
        )
        entries.append((w or 256, h or 256, data[doff:doff + nbytes]))
        off += 16
    return entries


# ---- 运行时 QIcon(程序化绘制) ----

def test_render_pixmap_sizes(qapp):
    for size in ICON_SIZES:
        pm = render_icon_pixmap(size)
        assert not pm.isNull()
        assert pm.width() == size and pm.height() == size


def test_render_pixmap_deterministic(qapp):
    """同尺寸两次独立绘制逐像素一致(无时间/字体等非确定源)。"""
    a = render_icon_pixmap(64).toImage()
    b = render_icon_pixmap(64).toImage()
    assert a == b


def test_build_icon_multi_size(qapp):
    icon = build_icon()
    assert isinstance(icon, QIcon)
    assert not icon.isNull()
    assert set(icon.availableSizes()) == {QSize(s, s) for s in ICON_SIZES}
    assert icon.pixmap(32).width() == 32
    assert icon.pixmap(256).width() == 256


# ---- 运行时接线(main() 与 MainWindow) ----

def test_main_window_icon(qapp):
    from twinscope.gui import main_window as mw

    w = mw.MainWindow()
    assert not w.windowIcon().isNull()
    assert QSize(256, 256) in w.windowIcon().availableSizes()


def test_main_sets_app_icon(qapp, monkeypatch):
    from PySide6.QtWidgets import QApplication

    from twinscope.gui import main_window as mw

    monkeypatch.setattr(QApplication, "exec", lambda self: 0)
    monkeypatch.setattr(sys, "argv", ["twinscope"])
    assert mw.main() == 0
    app = QApplication.instance()
    assert app is not None
    assert not app.windowIcon().isNull()
    assert QSize(256, 256) in app.windowIcon().availableSizes()


# ---- 生成脚本(tools/gen_icon.py)与资产 ----

def test_gen_icon_main_produces_artifacts(qapp, tmp_path):
    gen = _load_gen_icon()
    gen.main(str(tmp_path))
    png = tmp_path / "twinscope-256.png"
    ico = tmp_path / "twinscope.ico"
    assert png.is_file() and png.stat().st_size > 0
    assert ico.is_file() and ico.stat().st_size > 0
    img = QImage(str(png))
    assert not img.isNull() and img.width() == 256 and img.height() == 256
    sizes = sorted(w for w, _h, blob in _ico_entries(ico.read_bytes()) if blob)
    assert sizes == sorted(ICON_SIZES)


def test_gen_icon_ico_entries_are_valid_png(qapp, tmp_path):
    gen = _load_gen_icon()
    gen.main(str(tmp_path))
    for w, h, blob in _ico_entries((tmp_path / "twinscope.ico").read_bytes()):
        img = QImage.fromData(blob)
        assert not img.isNull()
        assert img.width() == w and img.height() == h


def test_gen_icon_idempotent(qapp, tmp_path):
    gen = _load_gen_icon()
    gen.main(str(tmp_path))
    first = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    gen.main(str(tmp_path))
    second = {p.name: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    assert first == second


# ---- 积压收尾:save/_png_bytes 失败必须 raise(不静默产出空字节) ----

def test_gen_icon_png_bytes_signed_for_all_sizes(qapp):
    gen = _load_gen_icon()
    for size in ICON_SIZES:
        blob = gen._png_bytes(size)
        assert blob.startswith(gen._PNG_MAGIC), f"size={size} 产物无 PNG 签名"
        assert len(blob) > 100


def test_gen_icon_png_encode_failure_raises(qapp, monkeypatch):
    from PySide6.QtGui import QPixmap

    gen = _load_gen_icon()
    monkeypatch.setattr(gen, "render_icon_pixmap", lambda size: QPixmap())  # null → save False
    with pytest.raises(RuntimeError):
        gen._png_bytes(32)


def test_gen_icon_main_png_save_failure_raises(qapp, tmp_path, monkeypatch):
    from PySide6.QtGui import QPixmap

    gen = _load_gen_icon()
    monkeypatch.setattr(gen, "render_icon_pixmap", lambda size: QPixmap())
    with pytest.raises(RuntimeError):
        gen.main(str(tmp_path))


def test_committed_assets_match_regeneration(qapp, tmp_path):
    """assets/ 内已提交产物必须与当前绘制程序再生成结果逐字节一致。"""
    gen = _load_gen_icon()
    gen.main(str(tmp_path))
    for name in ("twinscope-256.png", "twinscope.ico"):
        committed = ROOT / "assets" / name
        assert committed.is_file(), f"缺少已提交资产:{committed}"
        assert committed.read_bytes() == (tmp_path / name).read_bytes(), (
            f"assets/{name} 与再生成结果不一致:请运行 tools/gen_icon.py 重新生成"
        )
