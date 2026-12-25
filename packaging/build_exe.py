"""一键生成 Twinscope 可执行程序(PyInstaller),并可直接部署到系统目录。

依赖全部随包收集(PySide6/PySide6-Essentials 插件与翻译、numpy、charset-normalizer、
Pygments 数据),生成的产物不依赖构建机的 Python 环境,切换工作目录后也能直接运行。

用法(任意目录均可执行,路径一律相对本文件定位):
    python packaging/build_exe.py                    目录模式,产出 dist/Twinscope/(默认)
    python packaging/build_exe.py onefile            单文件,产出 dist/Twinscope-onefile
    python packaging/build_exe.py debug              调试版(onedir + 控制台),产出 dist/Twinscope-debug/
    python packaging/build_exe.py onefile --clean    先清 build/ 与 dist/
    python packaging/build_exe.py --install /usr/local/bin   构建后部署到该目录

部署须知:
  - onefile 模式拷一个文件即可,从任何目录启动都会自动解压到临时目录。
  - onedir 模式必须整目录部署(可执行文件 + 同级的 _internal/):PyInstaller 只在
    可执行文件所在目录里找 _internal 与 libpython,只拷 exe 会报
    "Failed to load Python shared library .../_internal/libpython3.14.so.1.0"。
  - 想让 `twinscope` 出现在 PATH(如 /usr/sbin),对 onedir 用符号链接:
      python packaging/build_exe.py onedir --install /usr/lib/twinscope --link /usr/sbin/twinscope
    链接可指向任意位置的产物,产物本身不必改。安装需要目录写权限,否则先 sudo。
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

ENTRY = ROOT / "packaging" / "launch.py"
ICON = ROOT / "assets" / "twinscope.ico"

NAMES = {"onedir": "Twinscope", "onefile": "Twinscope-onefile", "debug": "Twinscope-debug"}

# src 布局 + `pip install -e .`:PyInstaller 不追踪 editable 安装,必须显式给
# --paths src 并收集包本身,否则产物报 ModuleNotFoundError: twinscope
APP_COLLECT = ["twinscope"]

# PyInstaller 钩子已覆盖的运行时依赖,此处显式声明,避免钩子版本差异导致漏收
COLLECT_ALL = ["PySide6", "PySide6-Essentials", "numpy", "charset_normalizer"]
COLLECT_DATA = ["Pygments"]
HIDDEN = [
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "PySide6.QtNetwork",
    "PySide6.QtSvg",
    "PySide6.QtPdf",
    "charset_normalizer",
    "numpy",
    "pygments",
    "pygments.util",
    "pygments.lexers",
]


def ensure_python_library(cmd: list[str]) -> None:
    """显式带上有版本号的 Python 共享库(供 Qt 的 Python 绑定 dlopen)。"""
    lib = shutil.which(sys.executable, mode=os.X_OK)
    if lib is None:
        return
    lib_dir = os.path.join(os.path.dirname(lib), "lib")
    for name in ("libpython.so.1.0", "libpython3.so", "libpython3.dll"):
        if os.path.isfile(os.path.join(lib_dir, name)):
            cmd += ["--collect-dynlib", name]
            return


def build(mode: str, clean: bool) -> int:
    """调用本机 PyInstaller,返回其退出码。"""
    if not ENTRY.is_file() or not ICON.is_file():
        print(f"缺少入口或图标:{ENTRY} / {ICON}", file=sys.stderr)
        return 1
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean"]
    if mode != "debug":
        cmd.append("--windowed")
    if clean:
        for sub in ("build", "dist"):
            shutil.rmtree(ROOT / sub, ignore_errors=True)
    cmd += ["--distpath", "dist", "--workpath", "build", "--specpath", "."]
    cmd += ["--paths", str(ROOT / "src")]
    cmd += ["--name", NAMES[mode], f"--icon={ICON}", f"{ENTRY}"]
    if mode == "onefile":
        cmd.append("--onefile")
    ensure_python_library(cmd)
    cmd += [f"--collect-all={name}" for name in APP_COLLECT]
    cmd += [f"--collect-all={name}" for name in COLLECT_ALL]
    cmd += [f"--collect-data={name}" for name in COLLECT_DATA]
    cmd += [f"--hidden-import={name}" for name in HIDDEN]
    print("+", " ".join(str(part) for part in cmd), flush=True)
    return subprocess.call(cmd, cwd=ROOT)


def deploy(mode: str, dest: Path, link: Path | None) -> None:
    """把 dist 产物复制到目标目录;onedir 可选在目标 PATH 里放链接。"""
    source = ROOT / "dist" / NAMES[mode]
    if not source.exists():
        raise SystemExit(f"未找到产物 {source}(构建未成功?)")
    dest = dest.expanduser().resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink() or dest.is_file():
        dest.unlink()
    elif dest.is_dir():
        shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(source, dest, symlinks=True)
    print(f"已部署:{dest}")
    if link is not None:
        link = link.expanduser().resolve()
        if not link.is_file() and not link.is_symlink():
            link.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(dest / NAMES[mode], link)
            print(f"已链接:{link} -> {dest / NAMES[mode]}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="生成 Twinscope 可执行程序(依赖全收集,任意工作目录可运行)",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument(
        "mode",
        nargs="?",
        default="onedir",
        choices=sorted(NAMES),
        help="onedir=目录模式(启动快,部署需含同级 _internal/);onefile=单文件;debug=调试版(onedir + 保留控制台,便于查看 stdout/报错)",
    )
    parser.add_argument("--clean", action="store_true", help="构建前删除 build/ 与 dist/")
    parser.add_argument(
        "--install",
        type=Path,
        metavar="DIR",
        help="构建后把产物部署到该目录(onedir 请部署整目录,不要只拷可执行文件)",
    )
    parser.add_argument(
        "--link",
        type=Path,
        metavar="PATH",
        help="onedir:在 PATH 位置创建指向产物的符号链接(需可写目标目录)",
    )
    args = parser.parse_args(argv)

    code = build(args.mode, args.clean)
    if code != 0:
        print(f"构建失败(PyInstaller 退出码 {code})", file=sys.stderr)
        return code
    if args.install is not None:
        try:
            deploy(args.mode, args.install, args.link)
        except PermissionError as error:
            print(f"无写权限({error}),请用 sudo 重跑 --install/--link", file=sys.stderr)
            return 1
    print("完成。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())