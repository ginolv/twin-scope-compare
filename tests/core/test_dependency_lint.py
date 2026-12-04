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
            if node.level or node.module == "__future__":
                continue  # 相对导入必属 twinscope 包内;__future__ 为编译器指令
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
                       "pathlib", "io", "math", "shutil", "tempfile", "uuid"):
                continue
            if top not in allowed:
                bad.append(f"{py.name}: {mod}")
    assert not bad, f"core 出现白名单外第三方导入: {bad}"
