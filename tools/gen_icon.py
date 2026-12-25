"""生成打包用图标资产:twinscope-256.png 与 twinscope.ico(多尺寸)。

用法(仓库根):
    QT_QPA_PLATFORM=offscreen .venv/Scripts/python.exe tools/gen_icon.py assets

ICO 写法说明(实测 PySide6 6.12):Qt 的 ICO 写入器(QPixmap.save(..., "ICO") 与
QImageWriter 顺序写多图)只会产出单条目文件——顺序写多张时目录仍为 count=1、
仅首张被索引。因此本脚本按 ICO 容器规范手工组装多尺寸条目(每条目为 PNG 编码,
Windows Vista+ 支持;PyInstaller --icon 按目录逐条目拷贝)。
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # 无显示器环境也可离线绘制

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtWidgets import QApplication

from twinscope.gui.app_icon import ICON_SIZES, render_icon_pixmap


_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _png_bytes(size: int) -> bytes:
    """渲染 size×size 图标并编码为 PNG 字节(PNG 支持全彩含 alpha)。

    编码失败或产物非法(空/签名缺失)→ raise(积压收尾:静默空字节会把坏 ICO
    一路带进打包资产)。
    """
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    if not render_icon_pixmap(size).save(buf, "PNG"):
        buf.close()
        raise RuntimeError(f"图标 PNG 编码失败:size={size}")
    buf.close()
    data = bytes(ba)
    if not data.startswith(_PNG_MAGIC):
        raise RuntimeError(f"图标 PNG 字节非法(size={size},{len(data)} bytes,签名缺失)")
    return data


def _write_ico(path: str, sizes: tuple[int, ...] = ICON_SIZES) -> None:
    """手工组装多尺寸 ICO:ICONDIR + ICONDIRENTRY* + 各条目 PNG 数据。"""
    blobs = [_png_bytes(s) for s in sizes]
    offset = 6 + 16 * len(sizes)
    entries = bytearray()
    for s, blob in zip(sizes, blobs):
        v = s % 256  # ICO 目录中 256 编码为 0
        entries += struct.pack("<BBBBHHII", v, v, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
    header = struct.pack("<HHH", 0, 1, len(sizes))  # reserved=0, type=1(icon), count
    with open(path, "wb") as f:
        f.write(header + bytes(entries))
        f.write(b"".join(blobs))


def main(out_dir: str) -> None:
    """离线生成 PNG(256px)与多尺寸 ICO 到 out_dir(默认 assets/),幂等确定。"""
    app = QApplication.instance() or QApplication([])
    assert app  # 离屏 QPixmap 生成需存活的 QGuiApplication
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    png_path = out / "twinscope-256.png"
    ico_path = out / "twinscope.ico"
    if not render_icon_pixmap(256).save(str(png_path), "PNG"):
        raise RuntimeError(f"图标 PNG 落盘失败:{png_path}")
    _write_ico(str(ico_path))
    print(f"written: {png_path}, {ico_path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "assets")
