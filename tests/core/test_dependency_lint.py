import ast
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[2] / "src" / "twinscope" / "core"
APP = Path(__file__).resolve().parents[2] / "src" / "twinscope" / "app"
SRC = CORE.parent  # src/twinscope
BANNED = ("PySide6", "PyQt5", "PyQt6")
UPWARD = ("twinscope.app", "twinscope.gui")
UPWARD_APP = ("twinscope.gui",)
STDLIB = frozenset(sys.stdlib_module_names)

# app 层结构性 Qt 白名单(模块 → 允许的 PySide6 子模块;偏离申报):
# 计划原稿断言「app 现模块禁 Qt 本就合规」,现实是 orchestrator.Worker 以
# QThread/Signal(QtCore)做线程编排、image_loader 以 QImageReader(QtGui)走
# Qt 图像插件解码 —— 二者为一期即有的结构性依赖。故 app 探针落地为:PyQt 备选
# 绑定全禁;PySide6 仅白名单模块的 QtCore/QtGui;QtWidgets(界面)全禁。
APP_QT_STRUCTURAL = {
    "orchestrator.py": ("PySide6.QtCore",),
    "image_loader.py": ("PySide6.QtCore", "PySide6.QtGui"),
}
# app 三方白名单(不含 pygments —— 语法高亮仅 gui 链路;PySide6 见上)
APP_THIRD_PARTY = {"charset_normalizer", "numpy"}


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
                       "pathlib", "io", "math", "shutil", "tempfile", "uuid", "csv",
                       "difflib"):  # difflib:相似行配对(四期 Task 1,标准库)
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


# ---- APP 探针(phase2 积压:src/twinscope/app 纳入扫描) ----

def _app_qt_outside_allowlist() -> list[str]:
    """PyQt 备选绑定全禁;PySide6 仅白名单模块的允许子模块(不含 QtWidgets)。"""
    bad = []
    for py in APP.rglob("*.py"):
        allowed = APP_QT_STRUCTURAL.get(py.name, ())
        for mod in _imports(py):
            top = mod.split(".")[0]
            if top in ("PyQt5", "PyQt6"):
                bad.append(f"{py.name}: {mod}")
            elif top == "PySide6" and not any(
                mod == a or mod.startswith(a + ".") for a in allowed
            ):
                bad.append(f"{py.name}: {mod}")
    return bad


def test_app_no_qt_outside_structural_allowlist():
    assert APP.is_dir(), f"目录不存在: {APP}"
    bad = _app_qt_outside_allowlist()
    assert not bad, f"app 出现白名单外 Qt 导入: {bad}"


def test_app_third_party_allowlist():
    """app 三方仅 {charset_normalizer, numpy}(不含 pygments);Qt 见结构白名单。"""
    bad = []
    for py in APP.rglob("*.py"):
        allowed_qt = APP_QT_STRUCTURAL.get(py.name, ())
        for mod in _imports(py):
            top = mod.split(".")[0]
            if top.startswith("twinscope") or top in STDLIB:
                continue
            if top == "PySide6" and any(
                mod == a or mod.startswith(a + ".") for a in allowed_qt
            ):
                continue
            if top not in APP_THIRD_PARTY:
                bad.append(f"{py.name}: {mod}")
    assert not bad, f"app 出现白名单外第三方导入: {bad}"


def test_app_does_not_import_upper_layers():
    bad = []
    for py in APP.rglob("*.py"):
        for mod in _imports(py):
            if mod.startswith(UPWARD_APP):
                bad.append(f"{py.name}: {mod}")
    assert not bad, f"app 反向依赖上层: {bad}"


def test_app_upward_check_sees_through_relative_imports(tmp_path):
    """app 内 `from ..gui.x import y` 必须被 UPWARD 检查捕获(相对导入解析为绝对名)。"""
    probe = APP / "_lint_probe.py"
    probe.write_text("from ..gui.main_window import MainWindow\n", encoding="utf-8")
    try:
        mods = _imports(probe)
        assert "twinscope.gui.main_window" in mods
        bad = [m for m in mods if m.startswith(UPWARD_APP)]
        assert bad  # UPWARD 检查能捕获
    finally:
        probe.unlink()
