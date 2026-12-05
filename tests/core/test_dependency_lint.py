import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[2] / "src" / "twinscope" / "core"
SRC = CORE.parent  # src/twinscope
BANNED = ("PySide6", "PyQt5", "PyQt6")
UPWARD = ("twinscope.app", "twinscope.gui")


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    rel = path.relative_to(SRC.parent)  # 例: twinscope/core/text/linesplit.py
    pkg = list(rel.with_suffix("").parts[:-1])  # 例: ['twinscope', 'core', 'text']
    mods: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.module == "__future__":
                continue  # __future__ 为编译器指令
            if node.level:
                n = max(0, len(pkg) - (node.level - 1))
                tail = node.module.split(".") if node.module else []
                mods.append(".".join([*pkg[:n], *tail]))
            else:
                mods.append(node.module or "")
    return mods


def test_core_imports_no_qt():
    assert CORE.is_dir(), f"目录不存在: {CORE}"
    bad = []
    for py in CORE.rglob("*.py"):
        for mod in _imports(py):
            if mod.split(".")[0] in BANNED:
                bad.append(f"{py.name}: {mod}")
    assert not bad, f"core 出现 Qt 导入: {bad}"


def test_core_does_not_import_upper_layers():
    bad = []
    for py in CORE.rglob("*.py"):
        for mod in _imports(py):
            if mod.startswith(UPWARD):
                bad.append(f"{py.name}: {mod}")
    assert not bad, f"core 反向依赖上层: {bad}"


def test_core_third_party_allowlist():
    """core 只允许 charset-normalizer 与 numpy 两个第三方库。"""
    allowed = {"charset_normalizer", "charset-normalizer", "numpy"}
    bad = []
    for py in CORE.rglob("*.py"):
        for mod in _imports(py):
            top = mod.split(".")[0]
            if top in BANNED or top.startswith("twinscope"):
                continue
            if top in ("os", "sys", "re", "json", "hashlib", "threading", "time",
                       "dataclasses", "enum", "typing", "codecs", "collections",
                       "pathlib", "io", "math", "shutil", "tempfile", "uuid", "csv"):
                continue
            if top not in allowed:
                bad.append(f"{py.name}: {mod}")
    assert not bad, f"core 出现白名单外第三方导入: {bad}"


def test_upward_check_sees_through_relative_imports(tmp_path):
    """core 内 `from ..gui.x import y` 必须被 UPWARD 检查捕获(相对导入解析为绝对名)。"""
    probe = CORE / "_lint_probe.py"
    probe.write_text("from ..gui.main_window import MainWindow\n", encoding="utf-8")
    try:
        mods = _imports(probe)
        assert "twinscope.gui.main_window" in mods
        bad = [m for m in mods if m.startswith(UPWARD)]
        assert bad  # UPWARD 检查能捕获
    finally:
        probe.unlink()
