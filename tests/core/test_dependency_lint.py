import ast
from pathlib import Path

CORE = Path(__file__).resolve().parents[2] / "src" / "twinscope" / "core"
BANNED = ("PySide6", "PyQt5", "PyQt6")
UPWARD = ("twinscope.app", "twinscope.gui")


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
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
