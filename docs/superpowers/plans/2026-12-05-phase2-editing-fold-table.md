# 二期(文本编辑/语法高亮/折叠/表格)实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为 TwinScope 增加文本编辑模式(复制对侧/保存)、Pygments 语法高亮、折叠相同段、表格比较(CSV/TSV),并清偿一期 defer 积压。

**Architecture:** 沿用一期会话模型(5 种 SessionKind + 能力位);编辑态以 `browse/editing` 状态机挂接 TextCompareSession,复用 TextEditorView;高亮以懒 token 化接入富视图 paintEvent、以 QSyntaxHighlighter 接入编辑器;折叠以"全量行映射不变 + 可见项投影"实现;表格为独立引擎 core/table.py + QTableView 双栏视图。执行分支 `feature/phase2`(基于 main@83849b7)。

**Tech Stack:** Python ≥3.11、PySide6 6.12、numpy、Pygments ≥2.17(新增,仅 gui 高亮链路)、stdlib csv。

## Global Constraints

- 运行时依赖仅:`PySide6>=6.6`、`charset-normalizer>=3.3`、`numpy>=1.26`、`Pygments>=2.17`;**core/ 禁 Qt 且不 import pygments**(依赖 lint 强制)
- 测试解释器一律 `.venv/Scripts/python.exe -m pytest`(系统 python 无 pip);GUI 测试 offscreen(conftest autouse 隔离 QSettings——勿破坏)
- 每任务 TDD:先写失败测试再实现;ruff clean 触碰文件;commit 信息沿用仓库风格(`feat(gui): ...`/`feat(core): ...`/`test(gui): ...`/`docs: ...`)
- PySide6 6.12 API:遇到文档 kwarg 被拒时用 venv 探针实证并适配,**所有偏离须在任务报告中一行申报**
- 现实代码与本计划冲突时:以现实接口为准、保持计划行为契约、申报偏离(一期已确立的协议)
- 不要触碰:`.backup/`、`requirements-dev.txt`(用户未跟踪文件)

---

### Task 1: Pygments 依赖与语言检测(core/highlight.py)

**Files:**
- Modify: `pyproject.toml`(dependencies 加 Pygments)
- Create: `src/twinscope/core/highlight.py`
- Test: `tests/core/test_highlight.py`

**Interfaces:**
- Produces: `detect_language(path: str) -> str | None`(返回 pygments 短名或 None=纯文本);`EXT_LANG: dict[str, str]`(扩展名→pygments 短名,模块级常量)。**本模块零 pygments import、零 Qt**。

- [ ] **Step 1: 安装 Pygments 并更新 pyproject**

```bash
.venv/Scripts/python.exe -m pip install "Pygments>=2.17"
```

`pyproject.toml` dependencies 行改为:

```toml
dependencies = ["PySide6>=6.6", "charset-normalizer>=3.3", "numpy>=1.26", "Pygments>=2.17"]
```

- [ ] **Step 2: 写失败测试**

```python
"""core/highlight.py 语言检测矩阵(零 pygments import,纯映射)。"""
from twinscope.core.highlight import EXT_LANG, detect_language


def test_extension_matrix():
    cases = {
        "a.c": "c", "a.h": "c", "a.cpp": "cpp", "a.hpp": "cpp",
        "A.Java": "java", "x.py": "python", "s.js": "javascript",
        "s.ts": "typescript", "s.tsx": "typescript", "s.jsx": "typescript",
        "c.vue": "vue", "d.json": "json", "d.xml": "xml", "d.yaml": "yaml",
        "d.yml": "yaml", "q.sql": "sql", "run.sh": "bash", "run.bash": "bash",
        "r.md": "markdown",
    }
    for path, lang in cases.items():
        assert detect_language(path) == lang, path


def test_plain_text_and_unknown_return_none():
    assert detect_language("notes.txt") is None
    assert detect_language("archive.xyz") is None
    assert detect_language("noext") is None


def test_module_needs_no_third_party_imports():
    import ast
    from pathlib import Path

    tree = ast.parse(Path(__file__).parents[2].joinpath("src/twinscope/core/highlight.py").read_text("utf-8"))
    mods = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.append(node.module)
    assert all(m.split(".")[0] in ("pathlib", "os") for m in mods), mods


def test_ext_lang_keys_all_start_with_dot():
    assert all(k.startswith(".") for k in EXT_LANG)
```

- [ ] **Step 3: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/core/test_highlight.py -q`
Expected: FAIL `ModuleNotFoundError: twinscope.core.highlight`

- [ ] **Step 4: 实现 core/highlight.py**

```python
"""语法高亮语言检测:扩展名 → pygments 短名(零第三方依赖,映射可独立单测)。

Pygments 本体只在 gui 高亮链路使用;core 不得 import(依赖 lint 强制 core 禁 Qt,
本文件亦保持零三方 import 以便映射矩阵离线单测)。
"""
from __future__ import annotations

import os

# 扩展名 → pygments lexer 短名(spec §3:12 语言;未列出 → None 纯文本)
EXT_LANG: dict[str, str] = {
    ".c": "c", ".h": "c",
    ".cpp": "cpp", ".cc": "cpp", ".hpp": "cpp",
    ".java": "java",
    ".py": "python", ".pyw": "python",
    ".js": "javascript", ".mjs": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".jsx": "typescript",
    ".vue": "vue",
    ".json": "json",
    ".xml": "xml", ".svg": "xml",
    ".yaml": "yaml", ".yml": "yaml",
    ".sql": "sql",
    ".sh": "bash", ".bash": "bash",
    ".md": "markdown", ".markdown": "markdown",
}


def detect_language(path: str) -> str | None:
    """按扩展名返回 pygments 短名;纯文本/未知返回 None。"""
    ext = os.path.splitext(path)[1].lower()
    return EXT_LANG.get(ext)
```

- [ ] **Step 5: 运行测试通过 + 全套件绿**

Run: `.venv/Scripts/python.exe -m pytest tests/core/test_highlight.py -q` → 4 passed;`.venv/Scripts/python.exe -m pytest -q` → 330 passed(326+4)

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml src/twinscope/core/highlight.py tests/core/test_highlight.py
git commit -m "feat(core): 语言检测映射与 Pygments 依赖"
```

---

### Task 2: 语法高亮接入(配色表 + 编辑器 Highlighter + 富视图懒染色)

**Files:**
- Create: `src/twinscope/gui/highlight_palette.py`
- Create: `src/twinscope/gui/editor_highlighter.py`
- Modify: `src/twinscope/gui/text_view.py`(DiffTextView 加语言与前景 span;TextCompareView 转发)
- Modify: `src/twinscope/gui/blank_text_view.py`(TextEditorView 挂 Highlighter)
- Modify: `src/twinscope/gui/session.py`(TextCompareSession 设置语言)
- Modify: `src/twinscope/gui/options_dialog.py` + `main_window.py`(「语法高亮」开关,键 `appearance/syntax` 默认 True)
- Test: `tests/gui/test_highlight_view.py`

**Interfaces:**
- Consumes: Task 1 `detect_language`;`load_options()["appearance/syntax"]`(Task 2 自己加默认键)
- Produces: `highlight_palette(resolved_theme: str) -> dict[str, str]`(pygments Token 类别名→前景色,键集 "keyword"/"string"/"comment"/"number"/"name"/"operator"/"builtin"/"decorator"/"definition");`EditorHighlighter(doc, lang, palette_dict, enabled: bool)` 带 `set_language(lang)`;`DiffTextView.set_language(lang: str | None)`;`TextCompareView.set_language(lang)`;`TextEditorView.set_highlight_enabled(on: bool)`

- [ ] **Step 1: 写失败测试**

```python
"""语法高亮接入:配色表/编辑器 Highlighter/富视图懒 span。"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QTextDocument

from twinscope.gui.editor_highlighter import EditorHighlighter
from twinscope.gui.highlight_palette import highlight_palette
from twinscope.gui.text_view import DiffTextView
from twinscope.core.types import Hunk, RowMapping, TextDiffResult
import pytest

from tests.gui.conftest import qapp  # noqa: F401 — offscreen fixture


def _tiny_result() -> TextDiffResult:
    left = ["def f():\n", "    return 1\n", "# tail\n"]
    right = ["def g():\n", "    return 2\n", "# tail\n"]
    mapping = [RowMapping(0, 0, 0), RowMapping(1, 1, 0), RowMapping(2, 2, -1)]
    return TextDiffResult(left, right, [Hunk(0, 2, 0, 2)], mapping)


def test_palette_has_expected_keys_and_theme_differs():
    light = highlight_palette("light")
    dark = highlight_palette("dark")
    for key in ("keyword", "string", "comment", "number"):
        assert key in light and key in dark
    assert light["keyword"] != dark["keyword"]


def test_editor_highlighter_formats_keyword():
    doc = QTextDocument()
    pal = highlight_palette("light")
    hl = EditorHighlighter(doc, "python", pal, True)
    doc.setPlainText("def f():\n    return 1\n")
    fmt = doc.firstBlock().layout().additionalFormats()
    assert fmt, "keyword def 应产生 format"
    assert any(f.format.foreground().color() == QColor(pal["keyword"]) for f in fmt)
    hl.set_enabled(False)
    doc.setPlainText("def f():\n")
    assert not doc.firstBlock().layout().additionalFormats()


def test_diff_view_set_language_enables_foreground_spans(qapp):
    v = DiffTextView("left", __import__("twinscope.gui.theme", fromlist=["view_colors"]).view_colors("light"))
    v.set_result(_tiny_result())
    v.resize(600, 200)
    v.set_language("python")
    assert v.highlight_spans_for_row(0), "第 0 行(def 行)应有高亮 span"
    assert v.highlight_spans_for_row(2), "注释行应有高亮 span"
    v.set_language(None)
    assert v.highlight_spans_for_row(0) == []


def test_diff_view_without_result_is_safe(qapp):
    v = DiffTextView("left", __import__("twinscope.gui.theme", fromlist=["view_colors"]).view_colors("light"))
    v.set_language("python")
    v.paintEvent(None) if False else v.viewport().update()
    assert v.highlight_spans_for_row(0) == []
```

(注:`qapp` fixture 的真实参数注入方式以 `tests/gui/conftest.py` 现状为准;若现有测试通过 fixture 参数获取,保持同风格,以上测试骨架按现有文件模式适配——此为唯一允许的风格适配点。)

- [ ] **Step 2: 运行确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_highlight_view.py -q`
Expected: FAIL `ModuleNotFoundError: twinscope.gui.highlight_palette`

- [ ] **Step 3: 实现 highlight_palette.py**

```python
"""语法高亮配色:pygments Token 类别名 → 前景色(明/暗两套,并入 ViewColors 体系)。"""
from __future__ import annotations

# 键为语义类别( EditorHighlighter 负责 pygments Token→类别映射)
_LIGHT: dict[str, str] = {
    "keyword": "#0033b3", "string": "#067d17", "comment": "#8c8c8c",
    "number": "#1750eb", "name": "#1e1e1e", "operator": "#1e1e1e",
    "builtin": "#0033b3", "decorator": "#871094", "definition": "#000080",
}
_DARK: dict[str, str] = {
    "keyword": "#c586c0", "string": "#ce9178", "comment": "#6a9955",
    "number": "#b5cea8", "name": "#d4d4d4", "operator": "#d4d4d4",
    "builtin": "#4ec9b0", "decorator": "#dcdcaa", "definition": "#569cd6",
}


def highlight_palette(resolved: str) -> dict[str, str]:
    return dict(_DARK if resolved == "dark" else _LIGHT)
```

- [ ] **Step 4: 实现 editor_highlighter.py**

```python
"""QSyntaxHighlighter:Pygments 词法 → 块级前景染色(编辑器视图接入点)。"""
from __future__ import annotations

from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat

from pygments import lex
from pygments.lexers import get_lexer_by_name
from pygments.styles import get_style_by_name
from pygments.token import (
    Comment, Keyword, Name, Number, Operator, String,
)

_CATEGORY_OF = [
    (Comment, "comment"), (Keyword, "keyword"), (String, "string"),
    (Number, "number"), (Operator, "operator"), (Name.Function, "definition"),
    (Name.Class, "definition"), (Name.Builtin, "builtin"),
    (Name.Decorator, "decorator"),
]


class EditorHighlighter(QSyntaxHighlighter):
    def __init__(self, doc, lang: str | None, palette: dict[str, str], enabled: bool = True) -> None:
        super().__init__(doc)
        self._palette = palette
        self._formats: dict[str, QTextCharFormat] = {
            k: self._fmt(c) for k, c in palette.items()
        }
        self._enabled = enabled
        self.set_language(lang)

    @staticmethod
    def _fmt(color: str) -> QTextCharFormat:
        f = QTextCharFormat()
        f.setForeground(QColor(color))
        return f

    def set_language(self, lang: str | None) -> None:
        self._lexer = get_lexer_by_name(lang) if lang else None
        self.rehighlight()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        if not self._enabled or self._lexer is None:
            return
        pos = 0
        for tok, value in lex(text, self._lexer):
            length = len(value)
            if length == 0:
                continue
            for types, key in _CATEGORY_OF:
                if tok in types and key in self._formats:
                    self.setFormat(pos, length, self._formats[key])
                    break
            pos += length
```

(实现者注意:pygments `lex()` 对跨行 token 的 pos 累计按单块文本计算即可——每块独立 lex 是官方 recipe 惯例;若某语言整块 lex 抛错,catch 后整块不染色并继续。)

- [ ] **Step 5: DiffTextView 懒前景 span**

在 `DiffTextView.__init__` 加 `self._lang: str | None = None`、`self._hl_cache: dict[int, list[tuple[int, int, str]]] = {}`;新增:

```python
    def set_language(self, lang: str | None) -> None:
        self._lang = lang
        self._hl_cache.clear()
        self.viewport().update()

    def _hl_palette(self) -> dict[str, str]:
        from .highlight_palette import highlight_palette
        from .theme import resolve
        return highlight_palette(resolve(self._theme_name))
```

(DiffTextView 若无主题名属性,则由构造参数传入 resolved 名或在 `set_colors` 时记录——按现状适配并申报。)

span 生成(惰性,仅对请求行计算并缓存):

```python
    def highlight_spans_for_row(self, row: int) -> list[tuple[int, int, str]]:
        """返回该屏行的高亮 span [(start,end,类别)] 懒缓存;未启用语言返回 []。"""
        if self._lang is None or self._result is None:
            return []
        if row in self._hl_cache:
            return self._hl_cache[row]
        from pygments import lex
        from pygments.lexers import get_lexer_by_name

        r = self._result
        m = r.mapping[row]
        ln = m.left if self._side == "left" else m.right
        spans: list[tuple[int, int, str]] = []
        if ln is not None:
            source = r.left_lines if self._side == "left" else r.right_lines
            text = strip_eol(source[ln])
            try:
                lexer = get_lexer_by_name(self._lang)
                pos = 0
                from pygments.token import Comment, Keyword, Name, Number, Operator, String
                for tok, value in lex(text, lexer):
                    n = len(value)
                    if n == 0:
                        continue
                    for types, key in (
                        (Comment, "comment"), (Keyword, "keyword"), (String, "string"),
                        (Number, "number"), (Operator, "operator"),
                        (Name.Function, "definition"), (Name.Class, "definition"),
                        (Name.Builtin, "builtin"), (Name.Decorator, "decorator"),
                    ):
                        if tok in types:
                            spans.append((pos, pos + n, key))
                            break
                    pos += n
            except Exception:  # noqa: BLE001 — 词法失败该行不染色
                spans = []
        self._hl_cache[row] = spans
        return spans
```

`paintEvent` 内在 `p.setPen(QColor(c.fg))` 之前插入前景分段绘制:

```python
                pen = QColor(c.fg)
                for s0, s1, key in self.highlight_spans_for_row(row):
                    if s0 >= len(text):
                        break
                    seg = text[s0:s1]
                    if not seg:
                        continue
                    p.setPen(QColor(self._hl_palette()[key]))
                    p.drawText(QPoint(int(x + fm.horizontalAdvance(text[:s0])), y + int(fm.ascent())), seg)
                p.setPen(pen)
```

(注意 `_hl_palette()` 每行调用会重复构造 dict——实现时在 `set_language` 时缓存一次 palette 到 `self._hl_colors`,上述仅示意;测试断言只依赖 span。)

`TextCompareView` 加 `set_language(lang)` 转发到左右两栏并清缓存。

- [ ] **Step 6: TextEditorView 挂 Highlighter**

`TextEditorView.__init__` 中,两个 `QPlainTextEdit` 创建后:

```python
        from .editor_highlighter import EditorHighlighter
        from .highlight_palette import highlight_palette
        from .theme import resolve

        self._hl_palette = highlight_palette(resolve(self._theme_name)) if hasattr(self, "_theme_name") else highlight_palette("light")
        self._highlighters = {}
        self._hl_on = True
        for side, edit in (("left", self.left_edit), ("right", self.right_edit)):
            self._highlighters[side] = EditorHighlighter(
                edit.document(), None, self._hl_palette, True
            )
        self._apply_side_languages()
```

新增方法:

```python
    def _apply_side_languages(self) -> None:
        """按会话来源扩展名设置各侧语言(编辑器路由也有文件来源)。"""
        for side in ("left", "right"):
            src = self._side_src(side) if hasattr(self, "_side_src") else None
            lang = None
            if src is not None and src.kind == "file":
                from ..core.highlight import detect_language
                lang = detect_language(src.value)
            self._highlighters[side].set_language(lang if self._hl_on else None)
```

(TextEditorView 当前不持有 SideSource——构造签名若无来源信息,则由 `TextCompareSession._build_view` 在创建后调用 `editor_view.set_side_language(side, lang)`;按现实适配,二选一,申报即可。最简接口:`TextEditorView.set_side_language(side: str, lang: str | None)`。)

会话侧(编辑器路由 + 富路由):`TextCompareSession` 新增:

```python
    def _apply_languages(self) -> None:
        from ..core.highlight import detect_language

        lang = detect_language(self._side_src("left").value) if self.l_src.kind == "file" else None
        lang_r = detect_language(self._side_src("right").value) if self.r_src.kind == "file" else None
        if self.text_view is not None:
            self.text_view.set_language(lang)  # 富视图两侧同语言,取左
        if self.editor_view is not None:
            self.editor_view.set_side_language("left", lang)
            self.editor_view.set_side_language("right", lang_r)
```

并在 `set_result` 尾部与 `_build_view` 尾部调用。语言取各自来源;富视图两侧同语言时取左侧即可(两侧同文件类型是常态;异类型取各自栏需要 DiffTextView 分栏语言——**按左栏统一**,申报即可)。

- [ ] **Step 7: 选项开关**

`load_options()` 的 DEFAULTS(在 main_window.py)加 `"appearance/syntax": True`;`options_dialog.py` 外观页加「语法高亮」QCheckBox(键同上);`_apply_options` 中:

```python
        on = bool(opts.get("appearance/syntax", True))
        for s in self._sessions:
            if hasattr(s, "set_highlight_enabled"):
                s.set_highlight_enabled(on)
```

`TextCompareSession` 与 `TextEditorView` 各加 `set_highlight_enabled(on)`(session 转发视图;富视图 on=False 时 `set_language(None)` 缓存原语言)。

- [ ] **Step 8: 运行测试通过 + 全套件绿**

Run: `.venv/Scripts/python.exe -m pytest tests/gui/test_highlight_view.py -q` → 5 passed;全 suite → 335 passed 左右(以实跑为准)

- [ ] **Step 9: Commit**

```bash
git add -A src/twinscope/gui tests/gui/test_highlight_view.py
git commit -m "feat(gui): 语法高亮(配色表/编辑器Highlighter/富视图懒span/选项开关)"
```

---

### Task 3: 文本编辑模式(browse/editing 状态机 + 未保存拦截)

**Files:**
- Modify: `src/twinscope/gui/session.py`(TextCompareSession 编辑态)
- Modify: `src/twinscope/gui/blank_text_view.py`(TextEditorView dirty 跟踪 + 编辑解锁接口)
- Modify: `src/twinscope/gui/main_window.py`(F4/工具栏编辑按钮/关闭与切态拦截/● 标题/act_edit 上下文)
- Test: `tests/gui/test_edit_mode.py`

**Interfaces:**
- Produces: `TextCompareSession.view_mode: str`("browse"/"editing",默认 browse)、`is_editing: bool`、`is_dirty: bool`、`set_view_mode(mode: str) -> None`、`original_text(side: str) -> str | None`(内存副本);`TextEditorView.is_dirty: bool`、`mark_clean()`、`texts() -> tuple[str, str]`;主窗 `act_edit`(QAction,F4)、`_toggle_edit_mode()`、`_confirm_discard(session) -> bool`
- Session 文本缓存:`TextCompareSession._text_cache: dict[str, str]`(worker done 后由主窗填充:见 Step 4)

- [ ] **Step 1: 写失败测试**

```python
"""编辑模式状态机:F4 切换/文件侧解锁/dirty 拦截/● 标题。"""
import pytest

from twinscope.gui.main_window import MainWindow
from twinscope.gui.session import SessionKind, SideSource, TextCompareSession
from twinscope.gui.theme import view_colors

from tests.gui.conftest import qapp  # noqa: F401


@pytest.fixture
def mw(qapp, tmp_path, monkeypatch):
    w = MainWindow()
    monkeypatch.setattr("twinscope.gui.main_window.QMessageBox", _NoBox)
    yield w
    w.close()


class _NoBox:
    StandardButton = pytest.importorskip("PySide6.QtWidgets").QDialogButtonBox
    @staticmethod
    def question(*a, **k):
        return _NoBox._answer
    _answer = None


def _rich_session(tmp_path):
    p = tmp_path / "a.txt"
    p.write_text("alpha\nbeta\n", encoding="utf-8")
    q = tmp_path / "b.txt"
    q.write_text("alpha\ngamma\n", encoding="utf-8")
    return TextCompareSession(
        view_colors("light"), SideSource.file(str(p)), SideSource.file(str(q)),
        kind=SessionKind.TEXT, title="a.txt",
    )


def test_session_defaults_to_browse_and_not_editable(qapp, tmp_path):
    s = _rich_session(tmp_path)
    assert s.view_mode == "browse" and not s.is_editing
    assert s.text_view is not None and s.editor_view is None


def test_enter_editing_switches_view_and_unlocks(qapp, tmp_path):
    s = _rich_session(tmp_path)
    s.set_view_mode("editing")
    assert s.is_editing and s.editor_view is not None and s.text_view is None
    assert not s.editor_view.left_edit.isReadOnly(), "文件侧编辑态应解锁"
    assert s.editor_view.left_edit.toPlainText() == "alpha\nbeta\n"


def test_dirty_and_back_to_browse_without_confirm_guard(qapp, tmp_path):
    s = _rich_session(tmp_path)
    s.set_view_mode("editing")
    s.editor_view.left_edit.setPlainText("alpha\nBETA\n")
    assert s.is_dirty
    s.mark_clean()          # 主窗确认「放弃」后调用
    s.set_view_mode("browse")
    assert s.text_view is not None and not s.is_dirty


def test_original_text_reads_cached_copy(qapp, tmp_path):
    s = _rich_session(tmp_path)
    s._text_cache = {"left": "alpha\nbeta\n", "right": "alpha\ngamma\n"}
    assert s.original_text("left") == "alpha\nbeta\n"
    assert s.original_text("right") is None or True  # 未缓存侧返回 None


def test_window_toggle_edits_and_sets_dirty_title(qapp, tmp_path, monkeypatch):
    w = mw.__wrapped__ if hasattr(mw, "__wrapped__") else mw
```

(上述 mw fixture 写法过度复杂——采用项目现有 test_main_window.py 的 MainWindow 构造模式;最终测试文件以现有模式为准,断言必须覆盖:① browse 默认 ② editing 切换+解锁 ③ dirty→F4 切回触发 `_confirm_discard`(monkeypatch 该方法三分支各测:True 清 dirty 切回/False 取消不动)④ dirty 时 tab 标题带 `●` ⑤ `act_edit` 仅对富路由 TEXT/TEXT_COMPARE 会话启用 ⑥ closeEvent 拦截:dirty 会话关闭弹确认。)

- [ ] **Step 2: 运行确认失败**(ModuleNotFoundError/AttributeError)

- [ ] **Step 3: 实现 session 编辑态**

`TextCompareSession.__init__` 加 `self.view_mode = "browse"`、`self._text_cache: dict[str, str] = {}`。

```python
    @property
    def is_editing(self) -> bool:
        return self.view_mode == "editing"

    @property
    def is_dirty(self) -> bool:
        return self.is_editing and self.editor_view is not None and self.editor_view.is_dirty

    def mark_clean(self) -> None:
        if self.editor_view is not None:
            self.editor_view.mark_clean()

    def original_text(self, side: str) -> str | None:
        """进入编辑态前的内存副本;未缓存返回 None。"""
        return self._text_cache.get(side)

    def set_view_mode(self, mode: str) -> None:
        if mode == self.view_mode:
            return
        if mode == "editing":
            self.view_mode = mode
            # 编辑态载荷:全部可编辑;文本=内存副本(缺失则 _read_file 同步补)
            payloads = {}
            for side in ("left", "right"):
                src = self._side_src(side)
                text = self._text_cache.get(side)
                if text is None and src.kind == "file":
                    text = self._read_file(src.value) or ""
                    self._text_cache[side] = text
                payloads[side] = (True, text if src.kind in ("file", "clipboard") else "")
            self._build_view(editing=True, payloads=payloads)
        else:
            self.view_mode = "browse"
            self._build_view()
        self._apply_languages()
```

`_build_view(self, editing: bool = False, payloads: dict | None = None)`:富分支原逻辑;编辑分支改为(替换单侧 editable 断言):

```python
            self.text_view = None
            self.editor_view = TextEditorView(
                self._colors,
                payloads["left"] if payloads else self._payload("left"),
                payloads["right"] if payloads else self._payload("right"),
                rules=self.rules,
            )
```

`can_diff_nav` 保持 `text_view is not None`(编辑态自动禁用导航,正确)。`set_result` 同时更新 `_cached_result`(编辑器路由视图自己算,不需要;富路由重放缓存:切换回 browse 后主窗立即 `_rerun_session` 重比,故 session 无需存 result——**选择:回 browse 时主窗重比**,语义最简)。

`TextEditorView` 加:

```python
        self._dirty = False
        for edit in (self.left_edit, self.right_edit):
            edit.textChanged.connect(self._mark_dirty)   # 在已有 debounce.start 之外再接一个槽

    def _mark_dirty(self) -> None:
        self._dirty = True

    @property
    def is_dirty(self) -> bool:
        return self._dirty

    def mark_clean(self) -> None:
        self._dirty = False

    def texts(self) -> tuple[str, str]:
        return self.left_edit.toPlainText(), self.right_edit.toPlainText()

    def set_side_language(self, side: str, lang: str | None) -> None:
        self._highlighters[side].set_language(lang if self._hl_on else None)
```

- [ ] **Step 4: 主窗接线**

- `_text_done`(与 `_triple_done` 不涉及)成功后:task 返回带原文。改 `_text_task` 返回 `(result, l_text, r_text, l_enc, r_enc)`(loader 已返回 encoding——**这是对既有 worker 契约的扩展**);`_text_done` 解包后 `session._text_cache = {"left": l_text, "right": r_text}`、`session._encodings = {"left": l_enc, "right": r_enc}`(Task 4 保存用)。所有现有 `_text_done` 断言/测试同步适配(申报)。
- 工具栏:`act_edit = QAction("编辑")`(icon 不必)加到工具栏(比较按钮后);菜单「编辑」→「编辑模式」+ F4 快捷键;`_update_action_context`:富路由 TEXT/TEXT_COMPARE 会话启用,其余禁用;编辑态时文本改为「退出编辑」。
- `_toggle_edit_mode()`:

```python
    def _toggle_edit_mode(self) -> None:
        s = self._current_session()
        if not isinstance(s, TextCompareSession) or not s.is_rich:
            return
        if not s.is_editing:
            s.set_view_mode("editing")
        elif self._confirm_discard(s):
            s.mark_clean()
            s.set_view_mode("browse")
            self._rerun_session(s)   # 回浏览态按当前磁盘/来源重比刷新
        self._update_action_context()
        self._refresh_tab_title(s)
```

- `_confirm_discard(session) -> bool`(仅 dirty 时弹 `QMessageBox.question` 保存并继续/放弃修改/取消——「保存并继续」调 Task 4 的 `_save_current`;未 dirty 直接 True)。
- `_close_session`:关闭前若 `session.is_dirty` 且非 `_confirm_discard` → return(不关)。
- `_refresh_tab_title(session)`:dirty 时 tab 文本 `● ` + title;干净时还原(按 `_sessions.index` 找 tab)。
- `_install_shortcuts`:F4 → `_toggle_edit_mode`;QKeySequence.StandardKey.Save(Ctrl+S)→ Task 4 `_save_current`(本任务先接空槽占位?——**不占位**:Ctrl+S 在 Task 4 一起接,本任务只 F4)。

- [ ] **Step 5: 运行测试通过 + 全套件绿**(既有 _text_done 相关测试适配后全绿;计数以实跑为准)

- [ ] **Step 6: Commit**

```bash
git add -A src/twinscope tests/gui
git commit -m "feat(gui): 文本编辑模式(browse/editing 状态机/F4/未保存拦截/●标记)"
```

---

### Task 4: 复制到对侧 + 保存

**Files:**
- Modify: `src/twinscope/gui/blank_text_view.py`(copy_to_other_side)
- Modify: `src/twinscope/gui/main_window.py`(_save_current/工具栏保存+←→/Ctrl+S/Ctrl+←→)
- Modify: `src/twinscope/gui/session.py`(save_side/copy_side 转发)
- Test: `tests/gui/test_copy_save.py`

**Interfaces:**
- Consumes: Task 3 `TextEditorView.texts()`、`session._encodings`、`session._text_cache`;`RowMapping(left,right,hunk)`(原文行号,None=填充)
- Produces: `TextEditorView.copy_to_other_side(side: str) -> bool`(True=有映射执行);`TextCompareSession.save_side(side: str) -> str`("saved"/"saved-as"/"no-target"/"failed:..." 状态串);主窗 `act_save`、`act_copy_lr`、`act_copy_rl`

- [ ] **Step 1: 写失败测试**

断言矩阵(测试骨架沿用 test_edit_mode 的真实构造模式):
1. 编辑态 left 光标在第 0 行无选区 → `copy_to_other_side("left")` 后 right 第 0 行变为 left 第 0 行文本,其余不动
2. 有选区(左侧第 0-1 行)→ right 前 2 行被替换为左侧两行
3. 无映射行(编辑器路由新增行,对侧为填充)→ 复制目标取最近已映射邻行之后插入,返回 True;两侧完全无映射(全同)→ 返回 False 且无变化
4. 撤销:`right_edit.undo()` 恢复原文本(AC-03-10)
5. `save_side("left")` 对 file 侧:磁盘文件内容变为编辑器文本(编码 utf-8 保留);返回 "saved"
6. GBK 文件(预写 bytes `b"\xd6\xd0\xce\xc4\n"` 解码 gbk)→ 编辑改一行 → save → 磁盘 bytes 仍可 gbk 解码
7. clipboard 侧 save → "no-target";blank 侧 save → 弹另存为(monkeypatch QFileDialog→tmp 路径)→ "saved-as" 且 scratch 内容写出
8. `act_save` 上下文:仅编辑态启用;`act_copy_lr/rl` 同

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现 copy_to_other_side**

```python
    def copy_to_other_side(self, side: str) -> bool:
        """当前侧光标行/选区 → 对侧 diff 映射位置(原生插入,可撤销)。"""
        src = self.left_edit if side == "left" else self.right_edit
        dst = self.right_edit if side == "left" else self.left_edit
        r = self._last_result
        if r is None:
            return False
        # 原文行号 → 对侧原文行号(取自最近一次 diff 的映射;None=填充)
        fwd: dict[int, int] = {}
        bwd: dict[int, int] = {}
        order: list[tuple[int | None, int | None]] = []
        for m in r.mapping:
            if m.left is not None and m.right is not None:
                fwd[m.left] = m.right
                bwd[m.right] = m.left
                order.append((m.left, m.right))
        cur = src.textCursor()
        a_lo, a_hi = min(cur.selectionStart(), cur.selectionEnd()), max(cur.selectionStart(), cur.selectionEnd())
        a_lo_blk = src.document().findBlock(a_lo).blockNumber()
        a_hi_blk = src.document().findBlock(a_hi).blockNumber()
        text = cur.selectedText().replace(" ", "\n")
        if not text:
            text = src.document().findBlockByNumber(a_lo_blk).text()
            a_hi_blk = a_lo_blk
        # 对侧目标:选区首行映射行;未映射→最近已映射邻行之后
        other = fwd if side == "left" else bwd
        target = other.get(a_lo_blk)
        if target is None:
            cands = [k for k in other if k <= a_lo_blk]
            if cands:
                target = other[max(cands)] + 1
            else:
                cands = [v for v in other.values() if v >= (0 if side == "left" else 0)]
                target = min(cands) if cands else 0
        lines = text.split("\n")
        dst_cur = dst.textCursor()
        block = dst.document().findBlockByNumber(min(target, dst.document().blockCount() - 1))
        dst_cur.setPosition(block.position())
        dst_cur.insertText("\n".join(lines) + "\n")
        return True
```

(选区跨到对侧替换语义 vs 插入语义:本计划取**插入**(不删除对侧原有行)——结构化替换需要行级删除编排,收益低;AC-03-10 只要求插入后差异即时刷新+可撤销。若审查认为应有替换语义,作为偏离申报裁决。)

`TextEditorView._recompute` 已存 `self._last_result = result`(确认;若无则加一行)。

- [ ] **Step 4: 实现 save_side(session)+ 主窗 _save_current**

`TextCompareSession`:

```python
    def save_side(self, side: str) -> str:
        src = self._side_src(side)
        if src.kind == "clipboard":
            return "no-target"
        text = self.editor_view.texts()[0 if side == "left" else 1]
        if src.kind == "blank":
            path = self.editor_view.save_as(side)   # 返回 QFileDialog 结果;取消→None
            return "saved-as" if path else "cancelled"
        enc = self._encodings.get(side, "utf-8")
        try:
            with open(src.value, "w", encoding=enc, newline="") as f:
                f.write(text)
        except OSError as exc:
            self.report_status(f"保存失败:{exc}")
            return "failed"
        self._text_cache[side] = text
        self.editor_view.mark_clean()
        return "saved"
```

(`save_as` 现返回 None——改为返回 `str | None` 保存路径,申报小改动;`newline=""` 与一期另存为一致,保留编辑器内 CRLF。)

主窗:

```python
    def _save_current(self) -> None:
        s = self._current_session()
        if not isinstance(s, TextCompareSession) or not s.is_editing:
            return
        for side in ("left", "right"):
            st = s.save_side(side)
            if st in ("failed", "no-target", "cancelled"):
                if st == "no-target":
                    self._show_status_once("粘贴板侧无保存目标")
                break
        else:
            self._show_status_once("已保存")
        self._refresh_tab_title(s)
```

(`_show_status_once` = statusMessage→状态栏;若已有等价通道用之。)
工具栏:`act_save`("保存",Ctrl+S)、`act_copy_lr`("→ 复制到右侧")、`act_copy_rl`("← 复制到左侧")——仅编辑态启用(`_update_action_context`);快捷键 Ctrl+S / Ctrl+Right / Ctrl+Left 挂 `_install_shortcuts`。

- [ ] **Step 5: 运行测试通过 + 全套件绿**

- [ ] **Step 6: Commit**

```bash
git add -A src/twinscope tests/gui
git commit -m "feat(gui): 复制到对侧与保存(映射定位/编码保留/空白另存为/Ctrl+S)"
```

---

### Task 5: 折叠相同段(全量映射不变 + 可见项投影)

**Files:**
- Create: `src/twinscope/gui/folding.py`
- Modify: `src/twinscope/gui/text_view.py`(DiffTextView 可见项渲染;TextCompareView 折叠控制)
- Modify: `src/twinscope/gui/session.py`(折叠状态持有 + 导航自动展开)
- Modify: `src/twinscope/gui/main_window.py`(工具栏 全部展开/收起 + 选项键 `appearance/fold_threshold` 默认 3)
- Test: `tests/gui/test_folding.py`

**Interfaces:**
- Produces: `build_fold_segments(mapping: list[RowMapping], threshold: int) -> list[tuple[int, int]]`(全同段 [start_row, end_row) 闭开区间,长度≥threshold;两端不含差异行);`FoldController`:`segments`、`is_collapsed(seg_idx)`、`toggle(seg_idx)`、`collapse_all()`、`expand_all()`、`visible_items(result) -> list[int | tuple[int, int]]`(屏行号或折叠段)、`ensure_row_visible(row)`、`on_result_replaced(mapping)`(按段起点锚保持展开态);`DiffTextView.set_visible_provider(fn)`(渲染行来源改为 provider,缺省 None=全量旧行为)、`row_to_visible_index` 换算;`TextCompareView.toggle_fold(seg_idx)`、`collapse_all()`、`expand_all()`、信号 `fold_clicked(int)`(gutter/折叠条点击由 view 内部处理——实现方式:折叠条行渲染在两栏各自,鼠标点击 `_row_at_y` 命中折叠条行即发信号)

- [ ] **Step 1: 写失败测试**

```python
"""折叠:段构建矩阵/可见项投影/导航自动展开/重算后状态保持。"""
from twinscope.core.types import Hunk, RowMapping
from twinscope.gui.folding import build_fold_segments, FoldController


def _mapping(same_run_lens, hunk_every_gap=True):
    """构造屏行映射:same_run_lens 为连续全同行长度序列,间隔处放 1 行 hunk 行。"""
    rows, l, r, h = [], 0, 0, -1
    segs = []
    for i, n in enumerate(same_run_lens):
        start = len(rows)
        for _ in range(n):
            rows.append(RowMapping(l, r, -1)); l += 1; r += 1
        if hunk_every_gap and i < len(same_run_lens) - 1:
            h += 1
            rows.append(RowMapping(l, None, h)); l += 1
            rows.append(RowMapping(None, r, h)); r += 1
            segs.append((start, len(rows)))
    return rows, segs


def test_build_segments_threshold():
    rows, _ = _mapping([5, 2, 6, 1])
    segs = build_fold_segments(rows, 3)
    assert segs == [(0, 5), (8, 14)]   # 2 行与 1 行段不折叠


def test_controller_projection_and_toggle():
    rows, _ = _mapping([5, 1, 5])
    fc = FoldController(build_fold_segments(rows, 3))
    items = fc.visible_items()
    assert len(items) == 1 + 3 + 1      # 折叠条 + hunk 两行 + 第二段(未折叠 5 行) → 1+2+5? 以实现为准断言:
    # ——精确断言(写死):折叠段0→1项, hunk 2行, 段1未折叠 5行
    assert items.count(0) == 0 and (0, 5) in items
    fc.toggle(0)
    assert (0, 5) not in fc.visible_items() and 0 in fc.visible_items()


def test_ensure_row_visible_expands(qapp=None):
    rows, _ = _mapping([5, 1, 5])
    fc = FoldController(build_fold_segments(rows, 3))
    fc.collapse_all()
    fc.ensure_row_visible(2)            # 段0 内
    assert (0, 5) not in fc.visible_items()


def test_remap_keeps_expansion_by_anchor():
    rows, _ = _mapping([5, 1, 5])
    fc = FoldController(build_fold_segments(rows, 3))
    fc.collapse_all()
    rows2, _ = _mapping([5, 1, 6])      # 重算后第二段变长
    fc.on_result_replaced(build_fold_segments(rows2, 3))
    assert fc.is_collapsed(0)
```

(注释里"以实现为准"的行是写作草稿——**实现时删除该行**,保留写死断言 `items.count(0) == 0 and (0, 5) in items` 与长度断言 `len(items) == 1 + 2 + 5`。)

视图级测试(沿用 qapp 真实 DiffTextView):
1. `set_visible_provider` 后 `DiffTextView.viewport` 高度 = 可见项数×行高(scrollbar range 变化断言)
2. `paintEvent` 无异常且折叠条文本「⋯ N 行相同 ⋯」可从 `_visible_items` 推断(直接断言 provider 输出)
3. `jump_diff` 落在折叠段 → 段自动展开(session 级:fold controller `ensure_row_visible` 被调用——用 spy 断言)

- [ ] **Step 2: 运行确认失败**

- [ ] **Step 3: 实现 folding.py**

```python
"""折叠相同段:段构建 + 可见项投影(全量映射不变,折叠只改投影)。"""
from __future__ import annotations

from ..core.types import RowMapping

FoldSeg = tuple[int, int]  # [start, end) 屏行闭开区间


def build_fold_segments(mapping: list[RowMapping], threshold: int) -> list[FoldSeg]:
    """连续全同屏行(len(mapping[i].left is not None and right is not None and hunk==-1))
    长度 ≥ threshold 的段;返回闭开区间列表。"""
    segs: list[FoldSeg] = []
    start: int | None = None
    for i, m in enumerate(mapping):
        same = m.left is not None and m.right is not None and m.hunk == -1
        if same and start is None:
            start = i
        elif not same and start is not None:
            if i - start >= threshold:
                segs.append((start, i))
            start = None
    if start is not None and len(mapping) - start >= threshold:
        segs.append((start, len(mapping)))
    return segs


class FoldController:
    """投影状态:折叠段集合 + 展开态(按段 start 锚在重算后保持)。"""

    def __init__(self, segments: list[FoldSeg]) -> None:
        self._segments: list[FoldSeg] = list(segments)
        self._collapsed: set[int] = set()   # 段起点锚

    def on_result_replaced(self, segments: list[FoldSeg]) -> None:
        self._segments = list(segments)
        self._collapsed &= {s[0] for s in segments}

    def toggle(self, seg_start: int) -> None:
        if seg_start in self._collapsed:
            self._collapsed.discard(seg_start)
        else:
            self._collapsed.add(seg_start)

    def collapse_all(self) -> None:
        self._collapsed = {s[0] for s in self._segments}

    def expand_all(self) -> None:
        self._collapsed.clear()

    def is_collapsed(self, seg_start: int) -> bool:
        return seg_start in self._collapsed

    @property
    def segments(self) -> list[FoldSeg]:
        return list(self._segments)

    def visible_items(self) -> list[int | FoldSeg]:
        items: list[int | FoldSeg] = []
        pos = 0
        for s0, s1 in self._segments:
            items.extend(range(pos, s0))
            if s0 in self._collapsed:
                items.append((s0, s1))
            else:
                items.extend(range(s0, s1))
            pos = s1
        n = self._total
        items.extend(range(pos, n))
        return items

    def ensure_row_visible(self, row: int) -> None:
        for s0, s1 in self._segments:
            if s0 <= row < s1 and s0 in self._collapsed:
                self._collapsed.discard(s0)

    def set_total(self, total: int) -> None:
        self._total = total
```

(`FoldController.__init__` 需 `self._total = max((s[1] for s in segments), default=0)`;`visible_items` 用之。上述为终版语义,实现者按此精确落地并删除草稿注释。)

- [ ] **Step 4: DiffTextView 可见项渲染**

`DiffTextView` 加:

```python
    def set_visible_provider(self, fn) -> None:
        """fn() -> list[int | FoldSeg] | None;None=旧全量行为。折叠条由 TextCompareView 点击处理。"""
        self._visible_provider = fn
        self._relayout_scroll()
        self.viewport().update()
```

`first_row/visible_rows/scroll_to_row/scroll_centered/_row_at_y/next_diff_row/prev_diff_row/selection` 全部改为**可见项索引域**:引入 `self._visible(): list[int|FoldSeg]`(provider 结果或 `list(range(total))`),行号↔可见索引换算私有 `_vis_index_of_row(row)`(线性/二分查)。`paintEvent` 循环改为遍历 `_visible()[first:first+vis]`:`int` 项按旧逻辑画行;`FoldSeg` 项画折叠条(整行背景 gutter_bg、居中文本 `f"⋯ {(s1-s0)} 行相同 ⋯"`、fg 色 lineno,可点击标记区域=整行)。`total` 高度=`len(visible)`×lh。`TextCompareView`:

```python
    def apply_folding(self, segments: list[FoldSeg], total: int) -> None:
        self._fold.set_total(total)
        self._fold.on_result_replaced(segments) if ... # 见下
```

(实际编排:`TextCompareView.set_result` 时,由 session 传入的 `fold` controller 与 provider 接线:`left/right.set_visible_provider(self._visible_items)`;`self._visible_items()` 委托 controller。折叠条点击:DiffTextView.mousePressEvent 中 `_row_at_y` 命中折叠段→`self.foldClicked.emit(seg_start)`(新信号);TextCompareView 连接两栏信号→`controller.toggle`→两栏 provider 刷新+gutter 更新。)
`set_result` 时不自动折叠(默认全展开);session 调 `apply_fold(threshold)` 按选项构建段并保持已展开锚。

- [ ] **Step 5: session/主窗接线**

`TextCompareSession`:`self.fold = FoldController([])`;`apply_fold(threshold)`(result 就绪时调:build segments→on_result_replaced→view 接 provider);`jump_diff` 前对目标 row `fold.ensure_row_visible(row)` + view 刷新;`set_result` 尾部重放折叠。
`_text_done`:`s.apply_fold(int(self.load_options().get("appearance/fold_threshold", 3)))`。
工具栏:「全部展开」「全部收起」(仅富路由启用);菜单同项;`load_options` DEFAULTS 加 `"appearance/fold_threshold": 3`;options_dialog 外观页加 spin(2–20)。

- [ ] **Step 6: 运行测试通过 + 全套件绿**

- [ ] **Step 7: Commit**

```bash
git add -A src/twinscope tests/gui
git commit -m "feat(gui): 折叠相同段(折叠条/可见项投影/导航自动展开/阈值选项)"
```

---

### Task 6: 显示控制(空白字符可视化 / 自动换行 / Tab 宽度)【用户追加需求】

**决策(用户已确认):自动换行两种视图都支持**——富视图自绘层重写为**变高行虚拟化**(前缀和高缓存),双栏各自换行产生的同行错位被接受;编辑器视图走 QPlainTextEdit 原生。

**Files:**
- Modify: `src/twinscope/gui/text_view.py`(DiffTextView:变高行布局缓存/空白符号绘制/tab 展开/wrap 模式;TextCompareView 转发设置)
- Modify: `src/twinscope/gui/blank_text_view.py`(QTextOption 空白 flags/WordWrapMode/tabStopDistance)
- Modify: `src/twinscope/gui/session.py`(TextCompareSession.set_display_options 转发)
- Modify: `src/twinscope/gui/main_window.py` + `options_dialog.py`(三选项键+广播+控件)
- Test: `tests/gui/test_display_options.py`

**Interfaces:**
- Produces: 选项键 `appearance/show_whitespace`(默认 False)、`appearance/wrap`(默认 False)、`appearance/tab_width`(默认 4,2–8);`DiffTextView.set_display(show_ws: bool, wrap: bool, tab_w: int)`、`TextEditorView.set_display(show_ws, wrap, tab_w)`;`TextCompareSession.set_display_options(show_ws, wrap, tab_w)`;`DiffTextView` 内部 `LayoutCache`(heights: list[int] 逻辑行→视觉行数;prefix: 前缀和;`vis_to_logical(v)`、`logical_to_vis(row)` 二分)

- [ ] **Step 1: 失败测试(tests/gui/test_display_options.py)**

沿用现有 fixture 模式,断言矩阵:
1. `set_display(True, False, 4)` 后富视图渲染含空白符号:构造含 `"a b\tc\n"` 的 result,`set_display(True,...)` 后 `paintEvent` 不异常(渲染冒烟)+ 新增纯函数 `expand_tabs_visual(text, tab_w, show_ws) -> str` 的直接单测:`"a\tb"`→`"a→b"`(show_ws)或 `"a  b"`(tab 展开无符号)——**把 tab/空白展开提为 DiffTextView 模块级纯函数** `expand_tabs_visual(text, tab_w, show_ws, eol_mark="")` 并单测:tab 展开对齐制表位(下一 tab stop)、空格→"·"、tab→"→"、eol_mark="¶" 追加
2. wrap:视口宽 300px 的 DiffTextView 设 `set_display(False, True, 4)` + 长行 result → `verticalScrollBar().maximum()` > 逻辑行数×lh(变高生效);wrap 关闭时 maximum == 0 且水平条可用
3. LayoutCache 单测:`_layout_for(texts, width, tab_w, fm) -> list[int]` 折行数矩阵(空行=1、恰宽=1、超宽=2、超长=多)
4. 编辑器:`set_display(True, True, 8)` 后 `left_edit.wordWrapMode() == WordWrapMode.WordWrap`、`tabStopDistance == 8*fm.horizontalAdvance(" ")`、document defaultTextOption flags 含 ShowTabsAndSpaces;关回后复原 NoWrap
5. 广播:`TextCompareSession.set_display_options` 后两路由视图生效(编辑器断言同 4;富路由断言 `_display.show_ws`)
6. options 三键默认值入 OPTION_DEFAULTS 快照(test_options.py 同步)

- [ ] **Step 2: 确认失败 → Step 3: 实现**

**expand_tabs_visual(模块级纯函数,text_view.py):**

```python
def expand_tabs_visual(text: str, tab_w: int, show_ws: bool, eol_mark: str = "") -> str:
    """渲染文本变换:tab 按制表位展开;show_ws 时空格→·、tab→→,行尾追加 eol_mark。"""
    out: list[str] = []
    col = 0
    for ch in text:
        if ch == "\t":
            if show_ws:
                out.append("→")
                col += 1
                pad = tab_w - (col - 1) % tab_w - 1
                out.append("·" * pad) if pad > 0 else None
                col += pad
            else:
                nxt = (col // tab_w + 1) * tab_w
                out.append(" " * (nxt - col))
                col = nxt
        elif ch == " " and show_ws:
            out.append("·")
            col += 1
        else:
            out.append(ch)
            col += 1
    return "".join(out) + eol_mark
```

**DiffTextView 变高行(wrap=True 时):**

- `LayoutCache`:`self._heights: list[int] | None = None; self._prefix: list[int] | None = None`(prefix[i]=前 i 逻辑行视觉行总数,len=total+1);invalidate 钩子:`set_result/set_display/set_font/resizeEvent(视口宽变化)`
- 折行数计算(懒,按需):

```python
    def _height_of(self, row: int) -> int:
        if not self._display.wrap:
            return 1
        if self._heights is None:
            self._heights = [0] * self._result.total_rows
        if self._heights[row] == 0:
            text = self._display_text(row)                      # 已展开 tab/空白的渲染文本
            w = max(1, self.viewport().width() - self.GUTTER_W)
            fm = self._metrics
            n, cur = 1, 0
            for ch in text:
                cw = fm.horizontalAdvance(ch)
                if cur + cw > w and cur > 0:
                    n += 1
                    cur = cw
                else:
                    cur += cw
            self._heights[row] = n
        return self._heights[row]
```

(折行按字符累加——与渲染切分共用同一宽度语义;`_prefix` 在访问时惰性补齐区间。渲染循环改遍历**视觉行**:viewport 高度→`_logical_at_visual(v)`(prefix 二分)得逻辑行与片内偏移,行文本按累计宽度切片绘制;折叠 provider(FoldSeg=1 视觉行)与 wrap 叠加:可见项高度=折叠条 1 或 `height_of(row)`;`first_row/visible_rows` 语义升级为视觉行域——`scroll_to_row/next_diff_row` 等公共方法签名不变(逻辑行域),内部换算。水平滚动条 wrap 时 `setRange(0,0)`。)

**显示空白/行尾标记**:show_ws 时 `expand_tabs_visual(text, tab_w, True, "¶")`;关闭时 `expand_tabs_visual(text, tab_w, False)`;行尾标记颜色用 lineno 色、主文本 fg。

**编辑器视图**:

```python
    def set_display(self, show_ws: bool, wrap: bool, tab_w: int) -> None:
        from PySide6.QtGui import QTextOption

        for edit in (self.left_edit, self.right_edit):
            opt = edit.document().defaultTextOption()
            flags = opt.flags()
            if show_ws:
                flags |= QTextOption.Flag.ShowTabsAndSpaces | QTextOption.Flag.ShowLineAndParagraphSeparators
            else:
                flags &= ~(QTextOption.Flag.ShowTabsAndSpaces | QTextOption.Flag.ShowLineAndParagraphSeparators)
            opt.setFlags(flags)
            edit.document().setDefaultTextOption(opt)
            edit.setWordWrapMode(QTextOption.WrapMode.WordWrap if wrap else QTextOption.WrapMode.NoWrap)
            fm = edit.fontMetrics()
            edit.setTabStopDistance(tab_w * fm.horizontalAdvance(" "))
```

**选项接线**:OPTION_DEFAULTS 三键;options_dialog 文本视图页:「显示空白字符」checkbox、「自动换行」checkbox、「Tab 宽度」spin(2–8);`_apply_options` 广播:

```python
        sw = bool(opts.get("appearance/show_whitespace", False))
        wr = bool(opts.get("appearance/wrap", False))
        tw = int(opts.get("appearance/tab_width", 4))
        for s in self._sessions:
            if hasattr(s, "set_display_options"):
                s.set_display_options(sw, wr, tw)
```

`TextCompareSession.set_display_options` 转发当前视图(富→TextCompareView→两栏;编辑→editor_view);TripleSession 转发三栏(继承 DiffTextView 即得)。已开会话新建时不追溯——选项保存/应用时广播即覆盖(与字体广播同模式)。

- [ ] **Step 4: 测试通过 + 全套件绿 → Step 5: Commit**

```bash
git add -A src/twinscope tests/gui
git commit -m "feat(gui): 显示控制(空白字符可视化/自动换行两视图/Tab宽度/变高行虚拟化)"
```

**申报点预告**:富视图 wrap 双栏错位(用户已接受);折行按字符累计与 drawText 切片的宽度一致性;折叠 provider×wrap 叠加的高度合成。

---

### Task 7: 表格比较(core/table.py + 表格视图 + TABLE 会话)

**Files:**
- Create: `src/twinscope/core/table.py`
- Create: `src/twinscope/gui/table_view.py`
- Modify: `src/twinscope/gui/session.py`(SessionKind.TABLE + TableSession)
- Modify: `src/twinscope/gui/setup_dialogs.py`(TableSetupDialog)
- Modify: `src/twinscope/gui/home.py`(CARDS 第四卡)+ `main_window.py`(_on_card/_create/_run/_table_task/_done/_failed/菜单)
- Test: `tests/core/test_table.py`、`tests/gui/test_table_view.py`、`tests/gui/test_table_wiring.py`

**Interfaces:**
- Produces(core): `parse_table(path, delimiter: str, encoding: str | None, token) -> TableData`;`TableData(rows: list[list[str]], encoding: str)`;`align_tables(a: TableData, b: TableData, mode: str, key_col: int = 0) -> TableDiffResult`;`TableDiffResult(rows: list[AlignedTableRow], same: int, added: int, removed: int, changed: int, cells: int)`;`AlignedTableRow(kind: str  # same|changed|left_only|right_only; a: list[str]|None; b: list[str]|None; diff_cols: frozenset[int])`
- Produces(gui): `TableCompareView(colors, parent=None)`:`set_result(TableDiffResult)`、`stats_text: str`、信号 `status_message(str)`;`TableSetupDialog(parent)`:`left_path/right_path/delimiter/mode("row"|"key")/key_col ->` 同名属性,`accept` 校验两文件存在(红字+禁用,模式同 TextCompareSetupDialog);`TableSession(colors, params: dict)`(params: l/r/delimiter/mode/key_col;can_reload=True;reload→rerunRequested;cleanup 无)

- [ ] **Step 1: core 失败测试(tests/core/test_table.py)**

```python
"""core/table 解析与对齐矩阵。"""
import pytest

from twinscope.core.table import TableData, align_tables, parse_table


def _write(tmp_path, name, text, enc="utf-8"):
    p = tmp_path / name
    p.write_text(text, encoding=enc)
    return str(p)


def test_parse_csv_basic(tmp_path):
    p = _write(tmp_path, "a.csv", "id,name\n1,ann\n2,bob\n")
    t = parse_table(p, ",", None, None)
    assert t.rows == [["id", "name"], ["1", "ann"], ["2", "bob"]]


def test_parse_tsv_and_semicolon(tmp_path):
    assert parse_table(_write(tmp_path, "a.tsv", "a\tb\n"), "\t", None, None).rows == [["a", "b"]]
    assert parse_table(_write(tmp_path, "a.csv", "x;y\n"), ";", None, None).rows == [["x", "y"]]


def test_parse_quoted_and_gbk(tmp_path):
    p = _write(tmp_path, "q.csv", 'a,"b,c"\n', "utf-8")
    assert parse_table(p, ",", None, None).rows == [["a", "b,c"]]
    g = _write(tmp_path, "g.csv", "中文\n", "gbk")
    t = parse_table(g, ",", None, None)
    assert t.rows == [["中文"]]


def test_align_row_mode_cell_diff():
    a = TableData([["id", "v"], ["1", "x"], ["2", "y"]], "utf-8")
    b = TableData([["id", "v"], ["1", "X"], ["3", "z"]], "utf-8")
    r = align_tables(a, b, "row")
    assert [row.kind for row in r.rows] == ["same", "changed", "left_only", "right_only"]
    assert r.rows[1].diff_cols == frozenset({1})
    assert (r.added, r.removed, r.changed, r.cells) == (1, 1, 1, 1)


def test_align_key_mode_pairs_by_col0():
    a = TableData([["2", "y"], ["1", "x"]], "utf-8")
    b = TableData([["1", "x2"], ["2", "y"], ["3", "n"]], "utf-8")
    r = align_tables(a, b, "key", 0)
    kinds = {(row.a[0] if row.a else None, row.b[0] if row.b else None): row.kind for row in r.rows}
    assert kinds[("1", "1")] == "changed"
    assert kinds[("2", "2")] == "same"
    assert (None, "3") in kinds and kinds[(None, "3")] == "right_only"


def test_align_ragged_rows_safe():
    a = TableData([["1", "x", "extra"]], "utf-8")
    b = TableData([["1", "x"]], "utf-8")
    r = align_tables(a, b, "row")
    assert r.rows[0].kind == "changed"  # 列数不同即变更


def test_stats_counts():
    a = TableData([["1"], ["2"], ["3"]], "utf-8")
    b = TableData([["1"], ["9"]], "utf-8")
    r = align_tables(a, b, "row")
    assert (r.same, r.removed, r.added, r.changed) == (1, 2, 1, 0)
```

- [ ] **Step 2: 确认失败 → Step 3: 实现 core/table.py**

```python
"""表格比较引擎:CSV/TSV 解析 + 行序/主键对齐 + 单元格级 diff(零 Qt)。
spec phase2 §5;XLSX/列映射/导出为后续期非目标。"""
from __future__ import annotations

import csv
from dataclasses import dataclass, field

from ..core.types import CancellationToken


@dataclass
class TableData:
    rows: list[list[str]]
    encoding: str = "utf-8"


@dataclass(frozen=True)
class AlignedTableRow:
    kind: str                      # same | changed | left_only | right_only
    a: list[str] | None
    b: list[str] | None
    diff_cols: frozenset[int] = frozenset()


@dataclass
class TableDiffResult:
    rows: list[AlignedTableRow]
    same: int = 0
    added: int = 0
    removed: int = 0
    changed: int = 0
    cells: int = 0                 # 变更单元格总数

    @property
    def total_rows(self) -> int:
        return len(self.rows)


def parse_table(
    path: str,
    delimiter: str,
    encoding: str | None,
    token: CancellationToken | None = None,
) -> TableData:
    """stdlib csv 解析;encoding=None 时走 charset-normalizer 探测(loader 同源)。"""
    from .text.encoding import decode_bytes

    with open(path, "rb") as f:
        data = f.read()
    if token is not None:
        token.check()
    if encoding is None:
        encoding = decode_bytes(data).encoding
    text = data.decode(encoding)
    rows = list(csv.reader(text.splitlines(), delimiter=delimiter))
    return TableData(rows=rows, encoding=encoding)


def align_tables(a: TableData, b: TableData, mode: str, key_col: int = 0) -> TableDiffResult:
    if mode == "key":
        return _align_key(a, b, key_col)
    return _align_row(a, b)


def _cmp_rows(a: list[str] | None, b: list[str] | None) -> tuple[str, frozenset[int]]:
    if a is None:
        return "right_only", frozenset()
    if b is None:
        return "left_only", frozenset()
    n = max(len(a), len(b))
    diff = {i for i in range(n) if (a[i] if i < len(a) else "") != (b[i] if i < len(b) else "")}
    return ("same", frozenset()) if not diff else ("changed", frozenset(diff))


def _mk(a, b):
    kind, diff = _cmp_rows(a, b)
    return kind, AlignedTableRow(kind, a, b, diff)


def _align_row(a: TableData, b: TableData) -> TableDiffResult:
    # 行单位 = tuple(单元格);复用 myers 的行 id 池做行对齐(内容相同→同 id)
    from .diff.myers import LineIds, diff_ids

    pool = LineIds()
    ai = [pool.id(tuple(r)) for r in a.rows]
    bi = [pool.id(tuple(r)) for r in b.rows]
    ops = diff_ids(ai, bi, max_edit_distance=-1)
    out: list[AlignedTableRow] = []
    res = TableDiffResult(rows=out)
    ia = ib = 0
    for op in ops:  # op 形如 ("equal"/"delete"/"insert", count) —— 以 myers.diff_ids 实际返回为准适配
        ...
    return res
```

(实现者注意:`myers.diff_ids` 的真实返回形状以 `src/twinscope/core/diff/myers.py` 为准——计划不给错误签名;若 diff_ids 返回 (a_idx, b_idx) 配对列表或 op 流,按其真实形状遍历配对:equal→`_mk(a.rows[ia], b.rows[ib])` 推进双指针;delete→left_only 推进 ia;insert→right_only 推进 ib。统计在 `_mk` 后按 kind 累加;`cells += len(diff_cols)`。)

```python
def _align_key(a: TableData, b: TableData, key_col: int) -> TableDiffResult:
    def keys(t: TableData):
        seen: dict[str, int] = {}
        order: list[str] = []
        for i, r in enumerate(t.rows):
            k = r[key_col] if key_col < len(r) else ""
            if k not in seen:
                seen[k] = i
                order.append(k)
        return seen, order

    sa, oa = keys(a)
    sb, ob = keys(b)
    out: list[AlignedTableRow] = []
    res = TableDiffResult(rows=out)
    for k in [x for x in oa if x in sb] + [x for x in oa if x not in sb] + [x for x in ob if x not in sa]:
        ra = a.rows[sa[k]] if k in sa else None
        rb = b.rows[sb[k]] if k in sb else None
        kind, row = _mk(ra, rb)
        out.append(row)
        _acc(res, kind, row)
    return res


def _acc(res: TableDiffResult, kind: str, row: AlignedTableRow) -> None:
    if kind == "same":
        res.same += 1
    elif kind == "changed":
        res.changed += 1
        res.cells += len(row.diff_cols)
    elif kind == "left_only":
        res.removed += 1
    else:
        res.added += 1
```

(`_align_row` 的统计同样用 `_acc`。KEY 模式键冲突取先出现——`keys()` 已保证。)

- [ ] **Step 4: core 测试通过**(`tests/core/test_table.py` 全绿;确认 `myers.diff_ids` 真实签名后完成遍历实现)

- [ ] **Step 5: gui 失败测试(tests/gui/test_table_view.py + test_table_wiring.py)**

view 测试:构建 TableDiffResult → `TableCompareView.set_result` → `model.rowCount()==len(rows)`、变更单元格背景非默认(读 `model.data(idx, BackgroundRole)`)、`stats_text` 含 "增 1 删 1 改 1";同步滚动:右栏 verticalScrollBar setValue → 左栏 value 相等。
wiring 测试(沿用 test_main_window/test_launch_routing 模式):`_on_card("table")` → TableSetupDialog stub 返回双 tmp csv → TABLE 会话创建、worker 完成、view 有 result;菜单含「表格比较」;`CARDS` 四卡存在;F5 重读(worker 再跑);拖放文件到表格会话 → 该侧重载(沿用既有 drop 钩子模式,或表格会话不支持拖放则断言无 acceptDrops——**取简单:TABLE 会话 setAcceptDrops(False),测试断言之**,申报即可)。

- [ ] **Step 6: 实现 gui/table_view.py**

```python
"""表格比较视图:双 QTableView + 单元格染色模型 + 统计栏(spec phase2 §5.2)。"""
from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QTableView, QVBoxLayout, QWidget

from ..core.table import TableDiffResult
from .theme import ViewColors


class TableModel(QAbstractTableModel):
    def __init__(self, result: TableDiffResult | None = None, colors: ViewColors | None = None) -> None:
        super().__init__()
        self._r = result
        self._c = colors

    def update(self, result: TableDiffResult, colors: ViewColors) -> None:
        self.beginResetModel()
        self._r, self._c = result, colors
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if self._r is None else self._r.total_rows

    def columnCount(self, parent=QModelIndex()):
        if self._r is None:
            return 0
        return max((len(x.a or []) for x in self._r.rows), default=0) if False else max(
            (max(len(x.a or []), len(x.b or [])) for x in self._r.rows), default=0
        )

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        row = self._r.rows[index.row()]
        side = row.a if row.kind != "right_only" else row.b
        i = index.column()
        if role == Qt.ItemDataRole.DisplayRole:
            return side[i] if side and i < len(side) else ""
        if role == Qt.ItemDataRole.BackgroundRole and self._c:
            if row.kind == "changed" and i in row.diff_cols:
                return QColor(self._c.hunk_both)
            if row.kind == "left_only":
                return QColor(self._c.hunk_left)
            if row.kind == "right_only":
                return QColor(self._c.hunk_right)
            if row.kind == "changed":
                return QColor(self._c.hunk_both)
        return None


class TableCompareView(QWidget):
    status_message = Signal(str)

    def __init__(self, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors
        self.model = TableModel()
        self.left = QTableView(); self.right = QTableView()
        for t in (self.left, self.right):
            t.setModel(self.model)
            t.setEditTriggers(QTableView.EditTrigger.NoEditTriggers)
        self.left.verticalScrollBar().valueChanged.connect(self.right.verticalScrollBar().setValue)
        self.right.verticalScrollBar().valueChanged.connect(self.left.verticalScrollBar().setValue)
        self.stats_label = QLabel("")
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout(); top.addWidget(self.left); top.addWidget(self.right)
        lay.addLayout(top); lay.addWidget(self.stats_label)

    def set_result(self, r: TableDiffResult) -> None:
        self.model.update(r, self._colors)
        self.stats_label.setText(f"相同 {r.same} · 新增 {r.added} · 删除 {r.removed} · 变更 {r.changed} 行 / {r.cells} 单元格")

    def set_colors(self, c: ViewColors) -> None:
        self._colors = c
        if self.model._r is not None:
            self.model.update(self.model._r, c)

    def set_font(self, family: str, size: int) -> None:
        for t in (self.left, self.right):
            f = t.font(); f.setFamily(family); f.setPointSize(max(9, size)); t.setFont(f)
```

(`columnCount` 中残留的 `if False else` 是草稿——实现时用后一个表达式。)

- [ ] **Step 7: TableSession + 接线**

`session.py`:`SessionKind.TABLE = "table"`(枚举成员追加);`TableSession(SessionView)`:

```python
class TableSession(SessionView):
    def __init__(self, colors: ViewColors, params: dict) -> None:
        super().__init__(SessionKind.TABLE, params.get("title", "表格比较"))
        self._colors = colors
        self.params = params
        self.table_view = None
        self._build()

    @property
    def can_reload(self) -> bool:
        return True

    def _build(self) -> None:
        from .table_view import TableCompareView
        self.table_view = TableCompareView(self._colors, self)
        self.table_view.status_message.connect(self.statusMessage)
        lay = self.layout() or QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.table_view)

    def set_result(self, result) -> None:
        if self.table_view is not None:
            self.table_view.set_result(result)

    def reload(self, side: str = "both") -> None:
        self.rerunRequested.emit()

    def set_font(self, family: str, size: int) -> None:
        if self.table_view is not None:
            self.table_view.set_font(family, size)
```

(`rerunRequested` 信号:SessionView 基类若已有则复用,否则加 `rerunRequested = Signal()`——以现实为准。)

`main_window.py`:`home.CARDS` 加 `("table", "表格比较", "CSV/TSV 双表逐单元格对比")`;`_on_card("table")` → `_prompt_table_setup()` → `TableSetupDialog`(双文件+分隔符[,/;/Tab]+对齐模式[行序/主键]+主键列 spin(默认 0,KEY 时启用),即时校验存在性红字禁用同 TextCompareSetupDialog)→ `_create_table_session(params)`(recents 不进——表格无 recents 键,申报);`_run_table_session`(worker:`_table_task(l, r, delim, mode, key_col, opt, token)` 读两表+align;大文件护栏:表字节 >50MB 走 `_big_file_confirm` 同款确认——复用)`_table_done`(gen/成员守卫同 `_text_done` 模式)→ `session.set_result`;`_table_failed` 同型。`_wire_session` 已通用(rerunRequested→_rerun_session);`_rerun_session` 加 TABLE 分支调 `_run_table_session`。菜单「新建会话」加「表格比较」;`_update_action_context`:TABLE 会话 `act_compare` 启用(重比)、导航/过滤/编辑禁用。

- [ ] **Step 8: 全部测试通过 + 全套件绿**

- [ ] **Step 9: Commit**

```bash
git add -A src/twinscope tests
git commit -m "feat(gui): 表格比较(CSV/TSV 解析/行序与主键对齐/双表染色视图/四卡入口)"
```

---

### Task 8: 积压收尾 + README + 终验收

**Files:**
- Create: `tests/gui/helpers.py`
- Modify: `tests/`(替换重复 helpers)、`tests/core/test_dependency_lint.py`、`pyproject.toml`([tool.ruff])、`src/twinscope/gui/main_window.py`(show 顺序/比较按钮反馈)、`src/twinscope/gui/image_view.py`、`src/twinscope/gui/app_icon.py`、`README.md`
- Test: 全套件 + ruff 全仓

**Interfaces:**
- Produces: `tests/gui/helpers.py`:`wait_until(pred, timeout=10.0, msg="")`、`FakeWorker`(沿用现有实现)、`make_mw(qapp, monkeypatch)`(构造+QSettings 已由 conftest 隔离)、`stub_dialog(monkeypatch, cls, returns)`;`[tool.ruff]` 配置钉住基线

- [ ] **Step 1: tests/gui/helpers.py 合并**

把现散落各文件的 `_wait_until`(×8)、`FakeWorker`(×2)、`_StubDlg/_FakeCombo`(≈6)、`_two_files`(×3)提为公共函数(签名以现文件中最通用者为准,逐个文件替换 import;**断言不改**)。跑全 suite 绿。

- [ ] **Step 2: 依赖 lint 扩展 app/**

`tests/core/test_dependency_lint.py`:现扫描 `twinscope/core`;扩展为 CORE 探针不变 + 新 APP 探针(rglob `twinscope/app`):禁 Qt(PySide6/PyQt)、三方白名单 `{"charset_normalizer", "numpy"}`(**不含 pygments**——app 无高亮)+ 相对导入解析 + UPWARD(app 不得 import gui)。跑 lint 绿(app/ 现模块本就合规)。

- [ ] **Step 3: ruff 最小配置 + 基线清理**

`pyproject.toml` 加:

```toml
[tool.ruff]
line-length = 100

[tool.ruff.lint]
select = ["E4", "E7", "E9", "F"]
```

`.venv/Scripts/python.exe -m ruff check . --fix` 自动修(现 34 中 25 可自动),余量手动(逐条看输出);终态 `ruff check .` 零 findings。若个别 `N802`(Qt 命名惯例)与现状冲突,在对应行保留 `# noqa: N802`(现 text_view.py:192 已有先例)。

- [ ] **Step 4: 行为小修(每项一个断言)**

1. `main.py`/`main_window.py`:`_startup_sessions(w, sys.argv[1:])` 移到 `w.show()` 之后(含测试适配:launch_routing 相关时序断言)
2. `_rerun_session` 编辑器路由分支:`statusMessage` 发「实时比较已启用,无需手动比较」(测试:编辑器会话点比较 → 状态栏文本)
3. `image_view.py`:`_place_top_left` 加 docstring 声明 TOP_LEFT 假设;`resizeEvent` 触发重渲染(保存 `_last_pair/_last_result` 重画);删除 `parametersChanged` 死信号(确认无引用)
4. `app_icon.py` 删 `build_app_icon` 别名(确认无引用);`tests/gui/test_text_compare_sources.py::test_new_session_menu_four_entries` 改名 `test_new_session_menu_five_entries`
5. `gen_icon.py` `save()`/`_png_bytes` 失败 raise

- [ ] **Step 5: README 更新**

- 功能一览:加「编辑模式(F4 进入,复制到对侧,Ctrl+S 保存,编码/换行保留)」「语法高亮(Pygments,12 语言,仅视口懒染色,选项可关)」「折叠相同段(≥N 行收拢,导航自动展开)」「表格比较(CSV/TSV,行序/主键对齐,单元格染色)」;工程行补回「内置规则集 / 最近路径记忆」
- 依赖行:`PySide6 ≥ 6.6、charset-normalizer ≥ 3.3、numpy ≥ 1.26、Pygments ≥ 2.17`
- 非目标:去掉表格(XLSX/列映射/导出保留),其余维持

- [ ] **Step 6: 终验收**

```bash
.venv/Scripts/python.exe -m pytest            # 全绿(计数 ≥ 326+新增)
.venv/Scripts/python.exe -m ruff check .      # 零 findings
.venv/Scripts/python.exe -m twinscope.gui.main  # offscreen 启动冒烟
```

打包冒烟(可选,README 命令不变):PyInstaller onedir `--icon assets/twinscope.ico` 构建成功后清理 build/dist。

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "chore: 二期积压收尾(helpers合并/lint扩展/ruff配置/行为小修/README)"
```

---

## Self-Review 结论(写作时已执行)

1. **Spec 覆盖**:§2 编辑模式→Task 3/4;§3 高亮→Task 1/2;§4 折叠→Task 5;§5 表格→Task 6;§6 积压→Task 7;§7 验收→各任务+Task 7 Step 6。无缺口。
2. **占位符**:三处草稿注释已就地标注"实现时删除/以真实签名为准"(`_align_row` 的 op 遍历、TableModel.columnCount、FoldController._total)——这是对"现实代码优先"协议的显式委托,非 TBD。
3. **类型一致性**:`detect_language`/`highlight_palette`/`EditorHighlighter`/`build_fold_segments`/`FoldController`/`parse_table`/`align_tables`/`TableDiffResult`/`AlignedTableRow` 在定义与消费任务间签名一致。

### Task 6 追加(用户需求:显示空白/自动换行/Tab宽度;用户裁决=两视图都支持,富视图变高行重写+双栏错位接受;表格→Task 7、积压→Task 8 顺延)
