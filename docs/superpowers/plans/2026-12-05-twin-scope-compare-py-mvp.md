# TwinScope Python 版核心 MVP 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 `twin-scope-compare-py` 用 PySide6 复刻 TwinScope 核心 MVP:文件夹比较(只读浏览+下钻)与自绘只读文本比较视图。

**Architecture:** 镜像 C++ 版四层结构:`core`(纯标准库引擎,零 Qt)/ `app`(QThread 编排)/ `gui`(PySide6 Widgets + QAbstractScrollArea 自绘)。依赖 lint 测试强制 core 无 Qt 导入。

**Tech Stack:** Python ≥ 3.11、PySide6 ≥ 6.6、charset-normalizer、pytest。

**规格:** `docs/superpowers/specs/2026-12-05-twin-scope-compare-py-design.md`(任务里引用的 §编号均指该文档)。

## Global Constraints

- Python ≥ 3.11;运行时第三方依赖仅 `PySide6>=6.6`、`charset-normalizer>=3.3`(spec §2)
- `src/twinscope/core/` **禁止 import 任何 Qt 模块**(`PySide6`/`PyQt5`/`PyQt6`),由 `tests/core/test_dependency_lint.py` 强制(spec §3)
- `core/` 不得 import `twinscope.app` / `twinscope.gui`
- 规则只影响判定与哈希,不改原文(spec §4.3):切行后原文保留在结果里,归一化只用于 id 分配
- 文本文件 > 200 MB(`DiffOptions.max_file_bytes`)须弹窗确认(spec §7)
- 界面文案简体中文(spec §1);MVP 无 CLI(spec §1 非目标)
- 测试先于实现(TDD);每个任务结束必须 `git commit`
- 所有命令在仓库根 `twin-scope-compare-py/` 下执行;Windows + Git Bash 环境,用 `python -m pytest`
- 提交信息格式:`feat|fix|test|docs|chore: 摘要`

## 文件结构总览

| 文件 | 职责 | 任务 |
|---|---|---|
| `pyproject.toml` / `.gitignore` / `tests/conftest.py` | 骨架与测试环境 | 1 |
| `tests/core/test_dependency_lint.py` | core 禁 Qt 的 AST lint | 2 |
| `src/twinscope/core/types.py` | 全部枚举/dataclass/异常/取消令牌 | 3 |
| `src/twinscope/core/text/linesplit.py` | 保 EOL 切行 | 4 |
| `src/twinscope/core/text/encoding.py` | 编码回退链 + 二进制探测 | 5 |
| `src/twinscope/core/rules/ruleset.py` | glob→regex、RuleSet、内置规则、行归一化 | 6 |
| `src/twinscope/core/diff/myers.py` | 行 id 压缩 + Myers O(ND) | 7 |
| `src/twinscope/core/diff/engine.py` | compare → hunks + 填充行映射 | 8 |
| `src/twinscope/core/diff/inline.py` | 词/字符级行内 span + 惰性缓存 | 9 |
| `src/twinscope/core/hashring.py` | blake2b 分块哈希 | 10 |
| `src/twinscope/core/scan/scanner.py` | classify_entry + FolderScanner + 目录聚合 | 11 |
| `src/twinscope/app/orchestrator.py` | Worker(QThread)+ 取消/进度/信号 | 12 |
| `src/twinscope/app/loader.py` | 文本侧装载(大小护栏/二进制探测/解码) | 17 |
| `src/twinscope/gui/theme.py` | 明暗主题 + 视图调色 | 13 |
| `src/twinscope/gui/main_window.py` | 主窗口/大卡首页/路径页/QSettings | 14、17 |
| `src/twinscope/gui/folder_view.py` | 文件夹树模型/过滤/下钻 | 15 |
| `src/twinscope/gui/text_view.py` | 自绘 DiffTextView + TextCompareView | 16 |
| `src/twinscope/gui/gutter.py` | 中央连接带 | 16 |
| `tests/gui/` | offscreen 冒烟 | 16、18 |
| `README.md` | 使用说明 | 18 |

---

### Task 1: 项目骨架

**Files:**
- Create: `pyproject.toml`、`.gitignore`、`tests/conftest.py`、`src/twinscope/__init__.py`、`src/twinscope/core/__init__.py`、`src/twinscope/core/text/__init__.py`、`src/twinscope/core/diff/__init__.py`、`src/twinscope/core/rules/__init__.py`、`src/twinscope/core/scan/__init__.py`、`src/twinscope/app/__init__.py`、`src/twinscope/gui/__init__.py`、`tests/core/__init__.py` 不需要(pytest 无需 __init__)

**Interfaces:**
- Produces: 可安装的 `twinscope` 包;`python -m pytest` 可运行;后续所有任务的可导入基础

- [ ] **Step 1: 写 pyproject.toml**

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "twinscope"
version = "0.1.0"
description = "TwinScope 双镜比对套件(Python/PySide6 版)"
requires-python = ">=3.11"
dependencies = ["PySide6>=6.6", "charset-normalizer>=3.3"]

[project.optional-dependencies]
dev = ["pytest>=8"]

[project.scripts]
twinscope = "twinscope.gui.main:main"

[tool.hatch.build.targets.wheel]
packages = ["src/twinscope"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-q"
```

- [ ] **Step 2: 写 .gitignore 与各 __init__.py**

`.gitignore`:

```
__pycache__/
*.pyc
.pytest_cache/
build/
dist/
*.egg-info/
.venv/
```

每个 `__init__.py` 只放一行文档字符串,例如 `src/twinscope/__init__.py`:

```python
"""TwinScope 双镜比对套件(Python 版)。"""
```

`core/text/`、`core/diff/`、`core/rules/`、`core/scan/`、`app/`、`gui/` 各建空 `__init__.py`(同样一行 docstring,内容分别为引擎/文本/diff/规则/扫描/应用层/界面层的说明)。

- [ ] **Step 3: 写 tests/conftest.py**

```python
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
```

- [ ] **Step 4: 安装并验证**

Run: `python -m pip install -e ".[dev]" && python -m pytest`
Expected: `no tests ran`(收集为空,退出码 5 属预期,无导入错误)

- [ ] **Step 5: Commit**

```bash
git add -A && git commit -m "chore: 项目骨架(pyproject/src 布局/conftest)"
```

---

### Task 2: 依赖 lint 测试

**Files:**
- Test: `tests/core/test_dependency_lint.py`

**Interfaces:**
- Consumes: Task 1 的目录结构
- Produces: 守护 `core/` 零 Qt、不反向依赖 app/gui 的回归测试(后续任务全部受它约束)

- [ ] **Step 1: 写测试**

```python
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
```

- [ ] **Step 2: 运行验证(应直接通过——core 还没代码)**

Run: `python -m pytest tests/core/test_dependency_lint.py -v`
Expected: 2 passed

- [ ] **Step 3: Commit**

```bash
git add tests/core/test_dependency_lint.py && git commit -m "test: core 层依赖 lint(禁 Qt/禁反向依赖)"
```

---

### Task 3: core/types.py — 类型与取消令牌

**Files:**
- Create: `src/twinscope/core/types.py`
- Test: `tests/core/test_types.py`

**Interfaces:**
- Consumes: 仅标准库
- Produces(后续任务全部依赖,签名固定):
  - `EntryStatus`(枚举 `SAME/DIFFERENT/LEFT_ONLY/RIGHT_ONLY/ERROR`)
  - `CompareMode`(枚举 `TIMESTAMP/SIZE/BINARY/CONTENT`)、`Granularity`(枚举 `WORD/CHAR`)
  - `CancellationToken()`:`cancel()`、`cancelled: bool`、`check()`(取消时抛 `CancelledError`)
  - `Hunk(a_start, a_end, b_start, b_end)`(0 基半开区间)
  - `RowMapping(left, right, hunk)`:左右原文行号(`None`=填充行),`hunk` 为 hunk 序号(`-1`=非差异行)
  - `TextDiffResult(left_lines, right_lines, hunks, mapping, identical, same_lines, diff_lines)`;方法 `hunk_index_at_row(row)->int`、`row_for_hunk(i)->int`(找不到返回 `-1`)、`total_rows`(= `len(mapping)`)
  - `InlineSpan(is_left, start, end)`(行内差异 span,去除行尾 EOL 后的字符偏移,半开)
  - `VfsEntry(relpath, name, is_dir, size=0, mtime_ns=0)`;`AlignedRow(relpath, name, is_dir, status, left, right, has_diff_below=False)`;`FolderStats(same, different, left_only, right_only, errors)`;`FolderDiffResult(rows, stats, left_root, right_root)`;方法 `index_by_relpath() -> dict[str, int]`
  - `DiffOptions(max_edit_distance=-1, max_file_bytes=200*1024*1024)`
  - `CompareOptions(mode=CompareMode.BINARY, tolerance_sec=2.0, quick_hash_bytes=65536)`
  - 异常:`CancelledError`、`ScanError`、`FileTooLargeError`、`BinaryFileError`(均继承 `Exception`)

- [ ] **Step 1: 写失败测试** `tests/core/test_types.py`

```python
import pytest

from twinscope.core import types as T


def test_token_cancel_and_check():
    tk = T.CancellationToken()
    tk.check()  # 不抛
    tk.cancel()
    assert tk.cancelled
    with pytest.raises(T.CancelledError):
        tk.check()


def test_text_diff_result_locators():
    hunks = [T.Hunk(0, 1, 0, 2)]  # 左第0行 ↔ 右第0、1行
    mapping = [
        T.RowMapping(0, 0, 0),
        T.RowMapping(None, 1, 0),
        T.RowMapping(1, 2, -1),
    ]
    r = T.TextDiffResult(
        left_lines=["a\n", "c\n"], right_lines=["a\n", "b\n", "c\n"],
        hunks=hunks, mapping=mapping, identical=False,
        same_lines=1, diff_lines=3,
    )
    assert r.total_rows == 3
    assert r.hunk_index_at_row(0) == 0
    assert r.hunk_index_at_row(1) == 0
    assert r.hunk_index_at_row(2) == -1
    assert r.hunk_index_at_row(99) == -1
    assert r.row_for_hunk(0) == 0
    assert r.row_for_hunk(7) == -1


def test_folder_diff_result_index():
    rows = [
        T.AlignedRow("sub", "sub", True, T.EntryStatus.SAME, None, None),
        T.AlignedRow("sub/a.txt", "a.txt", False, T.EntryStatus.DIFFERENT, None, None),
    ]
    fr = T.AlignedRow("b.txt", "b.txt", False, T.EntryStatus.LEFT_ONLY, None, None)
    rows.append(fr)
    res = T.FolderDiffResult(rows=rows, stats=T.FolderStats(), left_root="L", right_root="R")
    assert res.index_by_relpath()["sub/a.txt"] == 1


def test_defaults():
    do = T.DiffOptions()
    assert do.max_edit_distance == -1
    assert do.max_file_bytes == 200 * 1024 * 1024
    co = T.CompareOptions()
    assert co.mode is T.CompareMode.BINARY
    assert co.tolerance_sec == 2.0
    assert co.quick_hash_bytes == 65536
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/core/test_types.py -v`
Expected: FAIL(`ModuleNotFoundError: twinscope.core.types` 或 AttributeError)

- [ ] **Step 3: 实现 types.py**

```python
"""引擎层公共类型:枚举、数据类、异常、取消令牌(spec §3 core/types.py)。"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum


class EntryStatus(Enum):
    SAME = "same"
    DIFFERENT = "different"
    LEFT_ONLY = "left_only"
    RIGHT_ONLY = "right_only"
    ERROR = "error"


class CompareMode(Enum):
    TIMESTAMP = "timestamp"
    SIZE = "size"
    BINARY = "binary"
    CONTENT = "content"


class Granularity(Enum):
    WORD = "word"
    CHAR = "char"


class CancelledError(Exception):
    """用户取消。"""


class ScanError(Exception):
    """根路径不存在或不可读。"""


class FileTooLargeError(Exception):
    """文本文件超过大小护栏。"""


class BinaryFileError(Exception):
    """目标文件疑似二进制,文本视图不可用。"""


class CancellationToken:
    """线程安全的取消令牌(spec §6)。"""

    def __init__(self) -> None:
        self._ev = threading.Event()

    def cancel(self) -> None:
        self._ev.set()

    @property
    def cancelled(self) -> bool:
        return self._ev.is_set()

    def check(self) -> None:
        if self._ev.is_set():
            raise CancelledError("用户取消")


@dataclass(frozen=True)
class Hunk:
    a_start: int
    a_end: int
    b_start: int
    b_end: int


@dataclass(frozen=True)
class RowMapping:
    left: int | None
    right: int | None
    hunk: int  # -1 表示不在差异内


@dataclass(frozen=True)
class InlineSpan:
    is_left: bool
    start: int
    end: int


@dataclass
class TextDiffResult:
    left_lines: list[str]
    right_lines: list[str]
    hunks: list[Hunk]
    mapping: list[RowMapping]
    identical: bool = False
    same_lines: int = 0
    diff_lines: int = 0

    @property
    def total_rows(self) -> int:
        return len(self.mapping)

    def hunk_index_at_row(self, row: int) -> int:
        """第 row 屏行所属 hunk 序号;-1 表示不在差异内。"""
        if 0 <= row < len(self.mapping):
            return self.mapping[row].hunk
        return -1

    def row_for_hunk(self, i: int) -> int:
        """hunk i 在映射中的起始屏行;找不到返回 -1。"""
        for r, m in enumerate(self.mapping):
            if m.hunk == i:
                return r
        return -1


@dataclass(frozen=True)
class VfsEntry:
    relpath: str  # posix 风格 '/' 分隔
    name: str
    is_dir: bool
    size: int = 0
    mtime_ns: int = 0


@dataclass
class AlignedRow:
    relpath: str
    name: str
    is_dir: bool
    status: EntryStatus
    left: VfsEntry | None
    right: VfsEntry | None
    has_diff_below: bool = False  # 目录聚合:子树含差异


@dataclass
class FolderStats:
    same: int = 0
    different: int = 0
    left_only: int = 0
    right_only: int = 0
    errors: int = 0


@dataclass
class FolderDiffResult:
    rows: list[AlignedRow]
    stats: FolderStats
    left_root: str
    right_root: str

    def index_by_relpath(self) -> dict[str, int]:
        return {row.relpath: i for i, row in enumerate(self.rows)}


@dataclass(frozen=True)
class DiffOptions:
    max_edit_distance: int = -1  # <0 自适应(Myers D 熔断)
    max_file_bytes: int = 200 * 1024 * 1024  # 200 MB 护栏(spec §7)


@dataclass(frozen=True)
class CompareOptions:
    mode: CompareMode = CompareMode.BINARY
    tolerance_sec: float = 2.0
    quick_hash_bytes: int = 64 * 1024  # BINARY 模式只哈希前 64 KiB(spec §4.3)
```

- [ ] **Step 4: 运行确认通过**

Run: `python -m pytest tests/core/test_types.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add src/twinscope/core/types.py tests/core/test_types.py
git commit -m "feat(core): 公共类型/异常/取消令牌"
```

---

### Task 4: 保 EOL 切行

**Files:**
- Create: `src/twinscope/core/text/linesplit.py`
- Test: `tests/core/test_linesplit.py`

**Interfaces:**
- Produces: `split_lines(text: str) -> list[str]` —— 单遍 O(n);`\r\n`/`\n`/`\r` 都成行尾;末行无换行符也成行;空串返回 `[]`;EOL 保留在行尾(Task 8 直接展示原文)

- [ ] **Step 1: 写失败测试**

```python
from twinscope.core.text.linesplit import split_lines


def test_lf():
    assert split_lines("a\nb\n") == ["a\n", "b\n"]


def test_crlf_and_cr():
    assert split_lines("a\r\nb\rc\n") == ["a\r\n", "b\r", "c\n"]


def test_last_line_no_eol():
    assert split_lines("a\nb") == ["a\n", "b"]


def test_empty():
    assert split_lines("") == []


def test_only_eol_chars():
    assert split_lines("\n\n") == ["\n", "\n"]
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/core/test_linesplit.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现**

```python
"""保 EOL 切行:原文行(含行尾符)是 diff 与展示的最小单元(spec §4.2)。"""


def split_lines(text: str) -> list[str]:
    lines: list[str] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c == "\r":
            end = i + 2 if i + 1 < n and text[i + 1] == "\n" else i + 1
            lines.append(text[start:end])
            start = i = end
        elif c == "\n":
            i += 1
            lines.append(text[start:i])
            start = i
        else:
            i += 1
    if start < n:
        lines.append(text[start:])
    return lines
```

- [ ] **Step 4: 运行确认通过**

Run: `python -m pytest tests/core/test_linesplit.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add src/twinscope/core/text/linesplit.py tests/core/test_linesplit.py
git commit -m "feat(core): 保 EOL 切行"
```

---

### Task 5: 编码回退链与二进制探测

**Files:**
- Create: `src/twinscope/core/text/encoding.py`
- Test: `tests/core/test_encoding.py`

**Interfaces:**
- Consumes: Task 3 的 `DecodeResult`(在 types.py 中定义)
- Produces:
  - `decode_bytes(data: bytes) -> DecodeResult` —— 链序严格按 spec §4.2:BOM → charset-normalizer → utf-8 → gbk → latin-1(latin-1 永不失败)
  - `looks_binary(data: bytes) -> bool` —— 前 8 KiB 含 `\x00` 即判二进制(spec §7 下钻探测)

`DecodeResult` 补充定义(Task 3 未含,本任务加入 types.py):

```python
@dataclass(frozen=True)
class DecodeResult:
    text: str
    encoding: str
```

- [ ] **Step 1: 在 types.py 末尾追加 DecodeResult**(与测试同步写)

- [ ] **Step 2: 写失败测试** `tests/core/test_encoding.py`

```python
from twinscope.core import types as T
from twinscope.core.text.encoding import decode_bytes, looks_binary


def test_utf8():
    r = decode_bytes("中文内容".encode("utf-8"))
    assert r.text == "中文内容"
    assert r.encoding == "utf-8"


def test_utf8_bom():
    r = decode_bytes("héllo".encode("utf-8-sig"))
    assert r.text == "héllo"
    assert r.encoding == "utf-8-sig"


def test_utf16_bom():
    r = decode_bytes("中文".encode("utf-16"))
    assert r.text == "中文"


def test_gbk_fallback():
    r = decode_bytes("中文".encode("gbk"))  # 非 utf-8 → 探测/回退
    assert r.text == "中文"


def test_latin1_never_fails():
    raw = bytes([0xFF, 0xFE, 0x00])[:2] + b"abc"  # 非法 utf-8/gbk 序列兜底
    r = decode_bytes(bytes(range(0x80, 0x100)))
    assert isinstance(r.text, str)


def test_looks_binary():
    assert looks_binary(b"abc\x00def")
    assert not looks_binary("纯文本".encode("utf-8"))


def test_decode_result_type():
    r = decode_bytes(b"ok")
    assert isinstance(r, T.DecodeResult)
```

- [ ] **Step 3: 运行确认失败**

Run: `python -m pytest tests/core/test_encoding.py -v`
Expected: FAIL(ImportError: encoding / DecodeResult 未定义)

- [ ] **Step 4: 实现**

```python
"""编码检测与回退链:BOM → charset-normalizer → utf-8 → gbk → latin-1(spec §4.2)。"""
import codecs

from charset_normalizer import from_bytes

from ..types import DecodeResult

_BOMS = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)


def decode_bytes(data: bytes) -> DecodeResult:
    for bom, enc in _BOMS:
        if data.startswith(bom):
            return DecodeResult(data.decode(enc), enc)
    try:
        return DecodeResult(data.decode("utf-8"), "utf-8")
    except UnicodeDecodeError:
        pass
    best = from_bytes(data).best()
    if best is not None:
        try:
            return DecodeResult(data.decode(best.encoding), best.encoding)
        except (UnicodeDecodeError, LookupError):
            pass
    for enc in ("gbk", "latin-1"):
        try:
            return DecodeResult(data.decode(enc), enc)
        except UnicodeDecodeError:
            continue
    return DecodeResult(data.decode("latin-1", errors="replace"), "latin-1")


def looks_binary(data: bytes) -> bool:
    return b"\x00" in data[:8192]
```

注:strict utf-8 放在 charset-normalizer 之前的取舍——若 normalizer 先行,合法 utf-8 偶被误报为 cp1252;此处顺序以 spec §4.2 为准(normalizer 对合法 utf-8 内部亦优先给出 utf-8)。

- [ ] **Step 5: 运行确认通过**

Run: `python -m pytest tests/core/test_encoding.py -v`
Expected: 7 passed(如 `test_gbk_fallback` 因 normalizer 命中 gb18030 亦通过——解码成功即可)

- [ ] **Step 6: Commit**

```bash
git add src/twinscope/core/types.py src/twinscope/core/text/encoding.py tests/core/test_encoding.py
git commit -m "feat(core): 编码回退链与二进制探测"
```

---

### Task 6: 规则集与 glob 匹配

**Files:**
- Create: `src/twinscope/core/rules/ruleset.py`
- Test: `tests/core/test_ruleset.py`

**Interfaces:**
- Produces:
  - `glob_to_regex(pattern: str) -> re.Pattern[str]`:支持 `*`(不跨 `/`)、`**`(跨目录)、`?`;调用前路径统一正斜杠
  - `RuleSet(rule_id, include_globs, exclude_globs, exclude_dir_globs, ignore_whitespace, ignore_all_whitespace, ignore_case, ignore_blank_lines)`;方法:
    - `matches(relpath: str) -> bool`(include 且不在 exclude)
    - `excludes_dir(relpath: str) -> bool`
    - `normalize_line(line: str) -> str`(**只影响判定,不改原文** spec §4.3;去行尾 EOL 后归一)
    - `should_ignore_blank_lines -> bool`
  - `get_rule(name_or_path: str) -> RuleSet`:命中 `BUILT_IN` 键返回内置;`.json` 后缀从文件加载(字段缺省);否则 `ValueError`(spec §7 规则错误语义)
  - `BUILT_IN: dict[str, RuleSet]`,含 `default / text / source-code / binary` 四套(spec §3)

- [ ] **Step 1: 写失败测试**

```python
import pytest

from twinscope.core.rules.ruleset import BUILT_IN, RuleSet, get_rule, glob_to_regex


def test_glob_star_not_cross_dir():
    rx = glob_to_regex("*.py")
    assert rx.match("a.py")
    assert not rx.match("sub/a.py")


def test_glob_doublestar_cross_dir():
    rx = glob_to_regex("src/**/*.py")
    assert rx.match("src/x/a.py")
    assert rx.match("src/a.py")
    assert not rx.match("doc/a.py")


def test_question_mark():
    assert glob_to_regex("a?c").match("abc")
    assert not glob_to_regex("a?c").match("ac")


def test_ruleset_matches():
    rs = RuleSet(rule_id="t", include_globs=("*.txt",), exclude_globs=("secrets/*.txt",))
    assert rs.matches("a.txt")
    assert not rs.matches("a.py")
    assert not rs.matches("secrets/a.txt")


def test_excludes_dir():
    rs = RuleSet(rule_id="t", exclude_dir_globs=("build", ".git"))
    assert rs.excludes_dir("build")
    assert rs.excludes_dir("sub/build")
    assert not rs.excludes_dir("src")


def test_normalize_line_noop_by_default():
    rs = BUILT_IN["default"]
    assert rs.normalize_line("  a  b \n") == "  a  b \n"


def test_normalize_ignore_whitespace():
    rs = BUILT_IN["text"]
    assert rs.normalize_line(" a \t b \n") == "a b"
    assert rs.normalize_line("a b", ) == "a b"


def test_normalize_all_whitespace_and_case():
    rs = RuleSet(rule_id="x", ignore_all_whitespace=True, ignore_case=True)
    assert rs.normalize_line("A  B\n") == "ab"
    assert rs.normalize_line("Ā\n") == rs.normalize_line("ā\n")


def test_get_rule_builtin():
    assert get_rule("default").rule_id == "default"
    with pytest.raises(ValueError):
        get_rule("nonexistent-rule-id")


def test_get_rule_from_json(tmp_path):
    f = tmp_path / "my-rules.json"
    f.write_text('{"id": "my-rules", "excludeGlobs": ["*.log"]}', encoding="utf-8")
    rs = get_rule(str(f))
    assert rs.rule_id == "my-rules"
    assert not rs.matches("x.log")
    assert rs.matches("x.txt")
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/core/test_ruleset.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现**

```python
"""规则集:glob 过滤 + 行归一化;只影响判定与哈希,不改原文(spec §4.3)。"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass


def glob_to_regex(pattern: str) -> re.Pattern[str]:
    i = 0
    out: list[str] = []
    n = len(pattern)
    while i < n:
        c = pattern[i]
        if c == "*":
            if i + 1 < n and pattern[i + 1] == "*":
                out.append(".*")
                i += 2
                while i < n and pattern[i] == "*":
                    i += 1
            else:
                out.append("[^/]*")
                i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("".join(out) + r"\Z")


_BLANK = re.compile(r"\s+")


@dataclass(frozen=True)
class RuleSet:
    rule_id: str = "default"
    include_globs: tuple[str, ...] = ("*",)
    exclude_globs: tuple[str, ...] = ()
    exclude_dir_globs: tuple[str, ...] = ()
    ignore_whitespace: bool = False       # 折叠连续空白、去首尾
    ignore_all_whitespace: bool = False   # 删除全部空白
    ignore_case: bool = False
    ignore_blank_lines: bool = False

    def _rx(self, globs: tuple[str, ...]) -> list[re.Pattern[str]]:
        return [glob_to_regex(g) for g in globs]

    def matches(self, relpath: str) -> bool:
        p = relpath.replace("\\", "/")
        if not any(rx.match(p) for rx in self._rx(self.include_globs)):
            return False
        return not any(rx.match(p) for rx in self._rx(self.exclude_globs))

    def excludes_dir(self, relpath: str) -> bool:
        p = relpath.replace("\\", "/")
        return any(rx.match(p) or rx.match(p.rsplit("/", 1)[-1])
                   for rx in self._rx(self.exclude_dir_globs))

    @property
    def should_ignore_blank_lines(self) -> bool:
        return self.ignore_blank_lines

    def normalize_line(self, line: str) -> str:
        """归一化仅用于 diff 判定;结果绝不回写原文。"""
        s = line
        if s.endswith("\r\n"):
            s = s[:-2]
        elif s.endswith("\n") or s.endswith("\r"):
            s = s[:-1]
        if self.ignore_all_whitespace:
            s = _BLANK.sub("", s)
        elif self.ignore_whitespace:
            s = _BLANK.sub(" ", s).strip(" ")
        if self.ignore_case:
            s = s.casefold()
        return s


BUILT_IN: dict[str, RuleSet] = {
    "default": RuleSet(rule_id="default"),
    "text": RuleSet(rule_id="text", ignore_whitespace=True, ignore_blank_lines=False),
    "source-code": RuleSet(
        rule_id="source-code",
        ignore_whitespace=True,
        exclude_globs=("*.pyc", "*.pyo", "*.o", "*.obj", "*.class", "*.exe"),
    ),
    "binary": RuleSet(rule_id="binary"),
}


def get_rule(name_or_path: str) -> RuleSet:
    if name_or_path in BUILT_IN:
        return BUILT_IN[name_or_path]
    if name_or_path.lower().endswith(".json"):
        with open(name_or_path, encoding="utf-8") as f:
            data = json.load(f)
        rid = data.get("id", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", rid):
            raise ValueError(f"规则 id 非法: {rid!r}")
        return RuleSet(
            rule_id=rid,
            include_globs=tuple(data.get("includeGlobs", ("*",))),
            exclude_globs=tuple(data.get("excludeGlobs", ())),
            exclude_dir_globs=tuple(data.get("excludeDirGlobs", ())),
            ignore_whitespace=bool(data.get("ignoreWhitespace", False)),
            ignore_all_whitespace=bool(data.get("ignoreAllWhitespace", False)),
            ignore_case=bool(data.get("ignoreCase", False)),
            ignore_blank_lines=bool(data.get("ignoreBlankLines", False)),
        )
    raise ValueError(f"未知规则: {name_or_path!r}")
```

- [ ] **Step 4: 运行确认通过**

Run: `python -m pytest tests/core/test_ruleset.py -v`
Expected: 10 passed

- [ ] **Step 5: Commit**

```bash
git add src/twinscope/core/rules/ruleset.py tests/core/test_ruleset.py
git commit -m "feat(core): 规则集/glob 匹配/行归一化"
```

---

### Task 7: 行 id 压缩 + Myers O(ND)

**Files:**
- Create: `src/twinscope/core/diff/myers.py`
- Test: `tests/core/test_myers.py`

**Interfaces:**
- Consumes: 无(仅标准库)
- Produces:
  - `class LineIds`:`add(line: str) -> int`(相同行返回同一 id),`ids: list[int]`
  - `diff_ids(a: Sequence[int], b: Sequence[int], max_d: int = -1) -> list[tuple[str, int]] | None`
    —— 返回合并后的编辑脚本 runs(`'='`/`'-'`/`'+'`,计数);公共前后缀已裁剪;`max_d ≥ 0` 时超出熔断返回 `None`(spec §4.1);`a`/`b` 为行 id 序列(整数比较,spec §4.1 行压缩)

- [ ] **Step 1: 写失败测试**

```python
from twinscope.core.diff.myers import LineIds, diff_ids


def _ids(seq: list[str], pool: LineIds | None = None) -> list[int]:
    pool = pool or LineIds()
    return [pool.add(s) for s in seq]


def test_line_ids_dedup():
    p = LineIds()
    assert p.add("a\n") == p.add("a\n")
    assert p.add("b\n") != p.add("a\n")


def test_equal_sequences():
    a = _ids(["a", "b", "c"])
    runs = diff_ids(a, a)
    assert runs == [("=", 3)]


def test_insert_middle():
    a = _ids(["a", "c"])
    b = _ids(["a", "X", "c"])
    assert diff_ids(a, b) == [("=", 1), ("+", 1), ("=", 1)]


def test_delete_middle():
    a = _ids(["a", "X", "c"])
    b = _ids(["a", "c"])
    assert diff_ids(a, b) == [("=", 1), ("-", 1), ("=", 1)]


def test_replace():
    a = _ids(["a", "b"])
    b = _ids(["a", "X", "Y"])
    runs = diff_ids(a, b)
    assert runs == [("=", 1), ("-", 1), ("+", 2)]


def test_empty_vs_content():
    a = _ids(["a"])
    b: list[int] = []
    assert diff_ids(a, b) == [("-", 1)]
    assert diff_ids(b, a) == [("+", 1)]
    assert diff_ids([], []) == []


def test_runs_merged():
    a = _ids(["a", "p", "q", "d"])
    b = _ids(["a", "x", "y", "d"])
    runs = diff_ids(a, b)
    assert runs == [("=", 1), ("-", 2), ("+", 2), ("=", 1)]


def test_cutoff_returns_none():
    a = _ids(["a", "b", "c", "d"])
    b = _ids(["w", "x", "y", "z"])
    assert diff_ids(a, b, max_d=2) is None
    assert diff_ids(a, b) is not None  # 不熔断时正常出脚本
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/core/test_myers.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现**

```python
"""Myers O(ND) diff:整数 id 序列 + 公共前后缀裁剪 + D 熔断(spec §4.1)。"""
from __future__ import annotations

from typing import Sequence


class LineIds:
    """行文本 → 稳定 int id;比较退化为整数(spec §4.1 关键移植决策)。"""

    def __init__(self) -> None:
        self._map: dict[str, int] = {}
        self.ids: list[int] = []

    def add(self, line: str) -> int:
        i = self._map.get(line)
        if i is None:
            i = len(self._map)
            self._map[line] = i
        return i


def diff_ids(a: Sequence[int], b: Sequence[int], max_d: int = -1) -> list[tuple[str, int]] | None:
    n, m = len(a), len(b)
    if n == 0 and m == 0:
        return []

    # 公共前后缀裁剪
    pre = 0
    while pre < n and pre < m and a[pre] == b[pre]:
        pre += 1
    suf = 0
    while suf < (n - pre) and suf < (m - pre) and a[n - 1 - suf] == b[m - 1 - suf]:
        suf += 1

    ca, cb = a[pre:n - suf], b[pre:m - suf]
    cn, cm = len(ca), len(cb)
    if cn == 0 or cm == 0:
        runs: list[tuple[str, int]] = []
        if pre:
            runs.append(("=", pre))
        if cn:
            runs.append(("-", cn))
        if cm:
            runs.append(("+", cm))
        if suf:
            runs.append(("=", suf))
        return _merge(runs)

    limit = cn + cm if max_d < 0 else min(max_d, cn + cm)
    v = {1: 0, -1: 0}
    trace: list[dict[int, int]] = []
    found = False
    d_final = 0
    for d in range(limit + 1):
        trace.append(dict(v))
        for k in range(-d, d + 1, 2):
            if k == -d or (k != d and v.get(k - 1, 0) < v.get(k + 1, 0)):
                x = v[k + 1]
            else:
                x = v[k - 1] + 1
            y = x - k
            while x < cn and y < cm and y >= 0 and ca[x] == cb[y]:
                x += 1
                y += 1
            v[k] = x
            if x >= cn and y >= cm:
                found = True
                d_final = d
                break
        if found:
            break
    if not found:
        return None  # D 熔断:调用方回退为整块替换

    # 回溯编辑脚本(倒序收集单步,再合并)
    steps: list[tuple[str, int]] = []  # ('-'|'+'|'=', 单条计数), 倒序
    px, py = cn, cm
    for d in range(d_final, 0, -1):
        vd = trace[d]
        k = px - py
        if k == -d or (k != d and vd.get(k - 1, 0) < vd.get(k + 1, 0)):
            pk = k + 1  # 来自 y+1:插入 b[py-1]
        else:
            pk = k - 1  # 来自 x+1:删除 a[px-1]
        pxx = vd[pk]
        pyy = pxx - pk
        if pk == k - 1:
            steps.append(("-", 1))
            mx, my = pxx + 1, pyy
        else:
            steps.append(("+", 1))
            mx, my = pxx, pyy + 1
        diag = px - mx
        if diag > 0:
            steps.append(("=", diag))
        px, py = pxx, pyy
    if px > 0 and py > 0:
        steps.append(("=", min(px, py)))
    return _merge(list(reversed(steps)))


def _merge(runs: list[tuple[str, int]]) -> list[tuple[str, int]]:
    out: list[list] = []
    for k, c in runs:
        if c <= 0:
            continue
        if out and out[-1][0] == k:
            out[-1][1] += c
        else:
            out.append([k, c])
    return [(k, c) for k, c in out]
```

- [ ] **Step 4: 运行确认通过**

Run: `python -m pytest tests/core/test_myers.py -v`
Expected: 8 passed

- [ ] **Step 5: Commit**

```bash
git add src/twinscope/core/diff/myers.py tests/core/test_myers.py
git commit -m "feat(core): Myers diff(行 id 压缩/前后缀裁剪/D 熔断)"
```

---

### Task 8: DiffEngine — hunks 与填充行映射

**Files:**
- Create: `src/twinscope/core/diff/engine.py`
- Test: `tests/core/test_engine.py`

**Interfaces:**
- Consumes: Task 3 `Hunk/RowMapping/TextDiffResult/DiffOptions/CancellationToken/CancelledError`;Task 4 `split_lines`;Task 6 `RuleSet`(normalize_line/should_ignore_blank_lines);Task 7 `LineIds/diff_ids`
- Produces:
  - `build_hunks(runs: list[tuple[str, int]]) -> list[Hunk]`
  - `build_mapping(hunks: list[Hunk], left_len: int, right_len: int, ignored: list[Hunk] = ()) -> list[RowMapping]`(填充行对齐:替换区按行序配对,余量单侧填充——spec §4.1 映射不变量;`ignored` 中的 hunk 生成 `hunk=-1` 的中性行,并推进两侧游标,保证后续行不错位配对)
  - `compare(left_text: str, right_text: str, rules: RuleSet, opt: DiffOptions | None = None, token: CancellationToken | None = None) -> TextDiffResult`
    - `identical=True` 当归一化后 id 序列相等;`ignore_blank_lines` 时纯空行 hunk 转入 `ignored`(判定层过滤,hunks 列表不含它们);熔断回退为整块替换 hunk

- [ ] **Step 1: 写失败测试**

```python
from twinscope.core.diff.engine import build_hunks, build_mapping, compare
from twinscope.core.rules.ruleset import BUILT_IN, RuleSet
from twinscope.core import types as T


def test_build_hunks_basic():
    runs = [("=", 1), ("-", 1), ("+", 2), ("=", 1)]
    assert build_hunks(runs) == [T.Hunk(1, 2, 1, 3)]


def test_build_mapping_replace_fill():
    # 左 1 行 ↔ 右 2 行:1 对 + 右侧 1 填充
    mapping = build_mapping([T.Hunk(0, 1, 0, 2)], 1, 2)
    assert mapping == [
        T.RowMapping(0, 0, 0),
        T.RowMapping(None, 1, 0),
    ]
    assert all(0 <= i < 2 for i in [m.right for m in mapping])


def test_identical():
    r = compare("a\nb\n", "a\nb\n", BUILT_IN["default"])
    assert r.identical and not r.hunks
    assert r.same_lines == 2 and r.diff_lines == 0
    assert r.mapping == [T.RowMapping(0, 0, -1), T.RowMapping(1, 1, -1)]


def test_insert_middle_full_result():
    r = compare("a\nb\nc\n", "a\nX\nY\nc\n", BUILT_IN["default"])
    assert not r.identical
    assert r.hunks == [T.Hunk(1, 2, 1, 3)]
    assert r.total_rows == 4
    assert r.same_lines == 2
    assert r.diff_lines == 3
    # 映射不变量:两侧原文行各出现且仅出现一次
    lefts = [m.left for m in r.mapping if m.left is not None]
    rights = [m.right for m in r.mapping if m.right is not None]
    assert lefts == [0, 1, 2]
    assert rights == [0, 1, 2, 3]
    assert r.hunk_index_at_row(1) == 0
    assert r.hunk_index_at_row(0) == -1
    assert r.row_for_hunk(0) == 1


def test_ignore_whitespace_makes_identical():
    r = compare("a  b\n", "a b\n", BUILT_IN["text"])
    assert r.identical


def test_ignore_case():
    rules = RuleSet(rule_id="x", ignore_case=True)
    r = compare("Hello\n", "hello\n", rules)
    assert r.identical


def test_ignore_blank_lines_filters_hunks():
    rules = RuleSet(rule_id="x", ignore_blank_lines=True)
    r2 = compare("a\n\nb\n", "a\nb\n", rules)
    assert r2.hunks == []
    assert not r2.identical  # 原文确实不同,仅判定层过滤
    # 中性行不破坏对齐:左侧 'b'(索引 2)仍与右侧 'b'(索引 1)配对
    assert r2.mapping == [
        T.RowMapping(0, 0, -1),
        T.RowMapping(1, None, -1),  # 被忽略的空行 → 左侧填充
        T.RowMapping(2, 1, -1),
    ]


def test_cutoff_fallback_single_hunk():
    opt = T.DiffOptions(max_edit_distance=1)
    r = compare("a\nb\nc\n", "x\ny\nz\n", BUILT_IN["default"], opt)
    assert r.hunks == [T.Hunk(0, 3, 0, 3)]
    assert r.diff_lines == 6


def test_empty_vs_content():
    r = compare("", "a\n", BUILT_IN["default"])
    assert r.hunks == [T.Hunk(0, 0, 0, 1)]
    assert r.total_rows == 1


def test_cancel():
    tk = T.CancellationToken()
    tk.cancel()
    import pytest
    with pytest.raises(T.CancelledError):
        compare("a\n", "b\n", BUILT_IN["default"], token=tk)
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/core/test_engine.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现**

```python
"""DiffEngine:行 id 序列 diff → hunks → 填充行映射(spec §4.1,对齐 C++ DiffEngine.h)。"""
from __future__ import annotations

from ..types import (
    CancellationToken,
    DiffOptions,
    Hunk,
    RowMapping,
    TextDiffResult,
)
from ..text.linesplit import split_lines
from ..rules.ruleset import RuleSet
from .myers import LineIds, diff_ids


def build_hunks(runs: list[tuple[str, int]]) -> list[Hunk]:
    hunks: list[Hunk] = []
    ai = bi = 0
    i = 0
    while i < len(runs):
        kind, cnt = runs[i]
        if kind == "=":
            ai += cnt
            bi += cnt
            i += 1
            continue
        a0, b0 = ai, bi
        while i < len(runs) and runs[i][0] != "=":
            kind2, cnt2 = runs[i]
            if kind2 == "-":
                ai += cnt2
            else:
                bi += cnt2
            i += 1
        hunks.append(Hunk(a0, ai, b0, bi))
    return hunks


def build_mapping(
    hunks: list[Hunk],
    left_len: int,
    right_len: int,
    ignored: list[Hunk] = (),
) -> list[RowMapping]:
    """填充行对齐:替换区按序配对,余量单侧填充;总屏行数 = len(mapping)。

    ignored(被空行规则过滤的 hunk)生成 hunk=-1 的中性行并推进游标,
    保证其后的等号区不会错位配对。
    """
    mapping: list[RowMapping] = []
    ai = bi = 0
    hi = ig = 0

    def emit(h: Hunk, idx: int) -> None:
        nonlocal ai, bi
        while ai < h.a_start and bi < h.b_start:
            mapping.append(RowMapping(ai, bi, -1))
            ai += 1
            bi += 1
        ad, bd = h.a_end - h.a_start, h.b_end - h.b_start
        pair = min(ad, bd)
        for k in range(pair):
            mapping.append(RowMapping(h.a_start + k, h.b_start + k, idx))
        for k in range(pair, ad):
            mapping.append(RowMapping(h.a_start + k, None, idx))
        for k in range(pair, bd):
            mapping.append(RowMapping(None, h.b_start + k, idx))
        ai, bi = h.a_end, h.b_end

    while hi < len(hunks) or ig < len(ignored):
        take_ignored = hi >= len(hunks) or (
            ig < len(ignored) and ignored[ig].a_start <= hunks[hi].a_start
        )
        if take_ignored:
            emit(ignored[ig], -1)
            ig += 1
        else:
            emit(hunks[hi], hi)
            hi += 1

    while ai < left_len and bi < right_len:
        mapping.append(RowMapping(ai, bi, -1))
        ai += 1
        bi += 1
    while ai < left_len:
        mapping.append(RowMapping(ai, None, -1))
        ai += 1
    while bi < right_len:
        mapping.append(RowMapping(None, bi, -1))
        bi += 1
    return mapping


def _all_blank(h: Hunk, la: list[str], rb: list[str]) -> bool:
    return (
        all(not la[i].strip() for i in range(h.a_start, h.a_end))
        and all(not rb[i].strip() for i in range(h.b_start, h.b_end))
    )


def compare(
    left_text: str,
    right_text: str,
    rules: RuleSet,
    opt: DiffOptions | None = None,
    token: CancellationToken | None = None,
) -> TextDiffResult:
    opt = opt or DiffOptions()
    if token is not None:
        token.check()

    la = split_lines(left_text)
    rb = split_lines(right_text)

    norm_l = [rules.normalize_line(x) for x in la]
    if token is not None:
        token.check()
    norm_r = [rules.normalize_line(x) for x in rb]
    if token is not None:
        token.check()

    pool = LineIds()
    li = [pool.add(s) for s in norm_l]
    ri = [pool.add(s) for s in norm_r]

    if li == ri:
        mapping = [RowMapping(i, i, -1) for i in range(len(la))]
        return TextDiffResult(
            left_lines=la, right_lines=rb, hunks=[], mapping=mapping,
            identical=True, same_lines=len(la), diff_lines=0,
        )

    runs = diff_ids(li, ri, opt.max_edit_distance)
    if runs is None:  # 熔断:整块替换(spec §4.1)
        runs = []
        if li:
            runs.append(("-", len(li)))
        if ri:
            runs.append(("+", len(ri)))

    hunks = build_hunks(runs)
    kept: list[Hunk] = []
    ignored: list[Hunk] = []
    if rules.should_ignore_blank_lines:
        for h in hunks:
            (ignored if _all_blank(h, la, rb) else kept).append(h)
    else:
        kept = hunks

    mapping = build_mapping(kept, len(la), len(rb), ignored)
    same = sum(
        1 for m in mapping
        if m.left is not None and m.right is not None and m.hunk == -1
    )
    diff = sum((h.a_end - h.a_start) + (h.b_end - h.b_start) for h in hunks)
    return TextDiffResult(
        left_lines=la, right_lines=rb, hunks=hunks, mapping=mapping,
        identical=False, same_lines=same, diff_lines=diff,
    )
```

- [ ] **Step 4: 运行确认通过**

Run: `python -m pytest tests/core/test_engine.py -v`
Expected: 10 passed

- [ ] **Step 5: 全量回归 + Commit**

Run: `python -m pytest`
Expected: 全部通过(lint 测试仍绿——engine 只 import 标准库与 core 内模块)

```bash
git add src/twinscope/core/diff/engine.py tests/core/test_engine.py
git commit -m "feat(core): DiffEngine(hunks+填充行映射+空行过滤+熔断回退)"
```

---

### Task 9: 行内 diff(词/字符级)与惰性缓存

**Files:**
- Create: `src/twinscope/core/diff/inline.py`
- Test: `tests/core/test_inline.py`

**Interfaces:**
- Consumes: Task 3 `InlineSpan/Granularity`;Task 7 `LineIds/diff_ids`
- Produces:
  - `strip_eol(line: str) -> str`(供 inline 与 GUI 复用)
  - `inline_spans(left_line: str, right_line: str, granularity: Granularity = Granularity.WORD) -> tuple[InlineSpan, ...]` —— `start/end` 为去 EOL 后的字符偏移(半开);两侧 span 交错出现,顺序按左侧行进
  - `class InlineSpanCache`:`__init__(granularity=Granularity.WORD)`、`spans_for(row: int, left_line: str, right_line: str) -> tuple[tuple[InlineSpan, ...], tuple[InlineSpan, ...]]`(按 row 缓存,Task 16 视口内惰性调用)、`clear()`

- [ ] **Step 1: 写失败测试**

```python
from twinscope.core import types as T
from twinscope.core.diff.inline import InlineSpanCache, inline_spans, strip_eol


def test_strip_eol():
    assert strip_eol("a\r\n") == "a"
    assert strip_eol("a\n") == "a"
    assert strip_eol("a\r") == "a"
    assert strip_eol("a") == "a"
    assert strip_eol("") == ""


def _left(spans):
    return [s for s in spans if s.is_left]


def _right(spans):
    return [s for s in spans if not s.is_left]


def test_word_level_change():
    spans = inline_spans("hello world\n", "hello brave world\n")
    assert _left(spans) == [T.InlineSpan(True, 6, 11)]          # "world"
    assert _right(spans) == [T.InlineSpan(False, 6, 12)]        # "brave "


def test_char_level():
    spans = inline_spans("cat\n", "cap\n", T.Granularity.CHAR)
    assert _left(spans) == [T.InlineSpan(True, 2, 3)]
    assert _right(spans) == [T.InlineSpan(False, 2, 3)]


def test_identical_lines_no_spans():
    assert inline_spans("same\n", "same\n") == ()


def test_deleted_word():
    spans = inline_spans("one two\n", "one\n")
    assert _left(spans) == [T.InlineSpan(True, 3, 7)]
    assert _right(spans) == []


def test_cache_rows_and_clear():
    c = InlineSpanCache()
    ls, rs = c.spans_for(3, "a b\n", "a x\n")
    assert len(ls) == len(rs) == 1
    again, _ = c.spans_for(3, "a b\n", "a x\n")
    assert again == ls
    c.clear()
    other, _ = c.spans_for(3, "a b\n", "a x\n")
    assert other == ls  # 重算结果一致
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/core/test_inline.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现**

```python
"""行内 diff:词/字符级 span,视口内惰性计算 + 缓存(对应 C++ InlineDiffCache)。"""
from __future__ import annotations

import re

from ..types import Granularity, InlineSpan
from .myers import LineIds, diff_ids

_TOKEN = re.compile(r"\w+|\s+|[^\w\s]+")


def strip_eol(line: str) -> str:
    if line.endswith("\r\n"):
        return line[:-2]
    if line.endswith("\n") or line.endswith("\r"):
        return line[:-1]
    return line


def _tokens(line: str, g: Granularity) -> list[tuple[int, int]]:
    if g is Granularity.CHAR:
        return [(i, i + 1) for i in range(len(line))]
    return [(m.start(), m.end()) for m in _TOKEN.finditer(line)]


def inline_spans(
    left_line: str,
    right_line: str,
    granularity: Granularity = Granularity.WORD,
) -> tuple[InlineSpan, ...]:
    l2, r2 = strip_eol(left_line), strip_eol(right_line)
    tl, tr = _tokens(l2, granularity), _tokens(r2, granularity)
    pool = LineIds()
    li = [pool.add(l2[s:e]) for s, e in tl]
    ri = [pool.add(r2[s:e]) for s, e in tr]
    runs = diff_ids(li, ri)
    if runs is None:  # 不可能(li/ri 均非超长场景),防御性整块替换
        return (
            InlineSpan(True, 0, len(l2)),
            InlineSpan(False, 0, len(r2)),
        )
    spans: list[InlineSpan] = []
    ai = bi = 0
    for kind, cnt in runs:
        if kind == "=":
            ai += cnt
            bi += cnt
        elif kind == "-":
            s, e = tl[ai][0], tl[ai + cnt - 1][1]
            spans.append(InlineSpan(True, s, e))
            ai += cnt
        else:
            s, e = tr[bi][0], tr[bi + cnt - 1][1]
            spans.append(InlineSpan(False, s, e))
            bi += cnt
    return tuple(spans)


class InlineSpanCache:
    def __init__(self, granularity: Granularity = Granularity.WORD) -> None:
        self._g = granularity
        self._cache: dict[int, tuple[tuple[InlineSpan, ...], tuple[InlineSpan, ...]]] = {}

    def spans_for(
        self, row: int, left_line: str, right_line: str
    ) -> tuple[tuple[InlineSpan, ...], tuple[InlineSpan, ...]]:
        hit = self._cache.get(row)
        if hit is None:
            all_spans = inline_spans(left_line, right_line, self._g)
            hit = (
                tuple(s for s in all_spans if s.is_left),
                tuple(s for s in all_spans if not s.is_left),
            )
            self._cache[row] = hit
        return hit

    def clear(self) -> None:
        self._cache.clear()
```

- [ ] **Step 4: 运行确认通过**

Run: `python -m pytest tests/core/test_inline.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add src/twinscope/core/diff/inline.py tests/core/test_inline.py
git commit -m "feat(core): 行内词/字符级 diff 与惰性缓存"
```

---

### Task 10: blake2b 分块哈希

**Files:**
- Create: `src/twinscope/core/hashring.py`
- Test: `tests/core/test_hashring.py`

**Interfaces:**
- Consumes: Task 3 `CancellationToken`
- Produces:
  - `bytes_hash(data: bytes) -> str`(blake2b hex,替代 xxHash spec §4.3)
  - `file_hash(path: str, limit: int | None = None, chunk: int = 1048576, token: CancellationToken | None = None) -> str` —— 分块读取;`limit` 非 None 时最多读 `limit` 字节(Task 11 BINARY 模式用 64 KiB 快哈希);读取循环检查取消

- [ ] **Step 1: 写失败测试**

```python
import hashlib

import pytest

from twinscope.core import types as T
from twinscope.core.hashring import bytes_hash, file_hash


def test_bytes_hash_matches_blake2b():
    assert bytes_hash(b"abc") == hashlib.blake2b(b"abc", digest_size=16).hexdigest()


def test_bytes_hash_differs():
    assert bytes_hash(b"a") != bytes_hash(b"b")


def test_file_hash(tmp_path):
    f = tmp_path / "x.bin"
    f.write_bytes(b"hello" * 1000)
    assert file_hash(str(f)) == bytes_hash(b"hello" * 1000)


def test_file_hash_limit_prefixes(tmp_path):
    big = tmp_path / "big.bin"
    small = tmp_path / "small.bin"
    big.write_bytes(b"A" * 100000)
    small.write_bytes(b"A" * 100)
    assert file_hash(str(big), limit=100) == file_hash(str(small), limit=100)


def test_file_hash_cancel(tmp_path):
    f = tmp_path / "y.bin"
    f.write_bytes(b"data")
    tk = T.CancellationToken()
    tk.cancel()
    with pytest.raises(T.CancelledError):
        file_hash(str(f), token=tk)
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/core/test_hashring.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现**

```python
"""blake2b 哈希:文件/字节串,分块读取,支持取消(spec §2/§4.3)。"""
import hashlib

from .types import CancellationToken


def bytes_hash(data: bytes) -> str:
    return hashlib.blake2b(data, digest_size=16).hexdigest()


def file_hash(
    path: str,
    limit: int | None = None,
    chunk: int = 1024 * 1024,
    token: CancellationToken | None = None,
) -> str:
    h = hashlib.blake2b(digest_size=16)
    remaining = limit
    with open(path, "rb") as f:
        while True:
            if token is not None:
                token.check()
            n = chunk if remaining is None else min(chunk, remaining)
            if n <= 0:
                break
            data = f.read(n)
            if not data:
                break
            h.update(data)
            if remaining is not None:
                remaining -= len(data)
    return h.hexdigest()
```

- [ ] **Step 4: 运行确认通过**

Run: `python -m pytest tests/core/test_hashring.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add src/twinscope/core/hashring.py tests/core/test_hashring.py
git commit -m "feat(core): blake2b 分块哈希"
```

---

### Task 11: FolderScanner — classify + 扫描 + 目录聚合

**Files:**
- Create: `src/twinscope/core/scan/scanner.py`
- Test: `tests/core/test_scanner.py`

**Interfaces:**
- Consumes: Task 3 `VfsEntry/AlignedRow/EntryStatus/CompareMode/CompareOptions/FolderStats/FolderDiffResult/ScanError/CancellationToken`;Task 6 `RuleSet`;Task 10 `file_hash`
- Produces:
  - `classify_entry(l: VfsEntry | None, r: VFSEntry | None, opt: CompareOptions, left_root: str = "", right_root: str = "", token: CancellationToken | None = None) -> EntryStatus`(spec §4.3:size<0 → ERROR;类型不同 → DIFFERENT;目录双在 → SAME;SIZE 比大小;TIMESTAMP 比大小+容差;BINARY 大小相同+前 64 KiB 哈希;CONTENT 大小相同+全量哈希;单侧 → LEFT_ONLY/RIGHT_ONLY)
  - `class FolderScanner`:
    - `scan_side(root: str, rules: RuleSet, token=None, progress=None) -> list[VfsEntry]`(根不存在抛 `ScanError`;`progress(done, total, msg)`,total=0 表示不定)
    - `compare(left_root, right_root, opt, rules, token=None, progress=None) -> FolderDiffResult`(相对路径归并对齐 + `classify_entry` + `_mark_diff_below` 目录聚合染色 spec §4.3)

- [ ] **Step 1: 写失败测试**

```python
import os
import time

import pytest

from twinscope.core import types as T
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.core.scan.scanner import FolderScanner, classify_entry


def _entry(rel, is_dir=False, size=10, mtime_ns=0, side="l"):
    return T.VfsEntry(rel, rel.rsplit("/", 1)[-1], is_dir, size, mtime_ns)


class TestClassify:
    def test_missing_side(self):
        e = _entry("a.txt")
        assert classify_entry(e, None, T.CompareOptions()) is T.EntryStatus.LEFT_ONLY
        assert classify_entry(None, e, T.CompareOptions()) is T.EntryStatus.RIGHT_ONLY

    def test_type_mismatch(self):
        assert classify_entry(_entry("a", True), _entry("a", False), T.CompareOptions()) is T.EntryStatus.DIFFERENT

    def test_dirs_same(self):
        assert classify_entry(_entry("a", True), _entry("a", True), T.CompareOptions()) is T.EntryStatus.SAME

    def test_size_mode(self):
        co = T.CompareOptions(mode=T.CompareMode.SIZE)
        assert classify_entry(_entry("a", size=1), _entry("a", size=1), co) is T.EntryStatus.SAME
        assert classify_entry(_entry("a", size=1), _entry("a", size=2), co) is T.EntryStatus.DIFFERENT

    def test_timestamp_mode(self):
        co = T.CompareOptions(mode=T.CompareMode.TIMESTAMP, tolerance_sec=2.0)
        now = time.time_ns()
        assert classify_entry(_entry("a", mtime_ns=now), _entry("a", mtime_ns=now - 10**9), co) is T.EntryStatus.SAME
        assert classify_entry(_entry("a", mtime_ns=now), _entry("a", mtime_ns=now - 10**10), co) is T.EntryStatus.DIFFERENT
        co20 = T.CompareOptions(mode=T.CompareMode.TIMESTAMP, tolerance_sec=20.0)
        assert classify_entry(_entry("a", mtime_ns=now), _entry("a", mtime_ns=now - 10**10), co20) is T.EntryStatus.SAME

    def test_error_status(self):
        assert classify_entry(_entry("a", size=-1), _entry("a"), T.CompareOptions()) is T.EntryStatus.ERROR


def _mk(root, files: dict[str, str]):
    for rel, content in files.items():
        p = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)


class TestScanner:
    def test_missing_root_raises(self, tmp_path):
        with pytest.raises(T.ScanError):
            FolderScanner().scan_side(str(tmp_path / "nope"), BUILT_IN["default"])

    def test_compare_basic(self, tmp_path):
        l = tmp_path / "l"
        r = tmp_path / "r"
        _mk(str(l), {"same.txt": "x", "diff.txt": "one", "onlyleft.txt": "o",
                      "sub/inner.txt": "i"})
        _mk(str(r), {"same.txt": "x", "diff.txt": "two", "onlyright.txt": "o",
                      "sub/inner.txt": "j"})
        res = FolderScanner().compare(
            str(l), str(r), T.CompareOptions(mode=T.CompareMode.CONTENT),
            BUILT_IN["default"],
        )
        by = res.index_by_relpath()
        assert by["same.txt"].status is T.EntryStatus.SAME
        assert by["diff.txt"].status is T.EntryStatus.DIFFERENT
        assert by["onlyleft.txt"].status is T.EntryStatus.LEFT_ONLY
        assert by["onlyright.txt"].status is T.EntryStatus.RIGHT_ONLY
        assert by["sub"].is_dir and by["sub"].status is T.EntryStatus.SAME
        assert by["sub"].has_diff_below  # 目录聚合染色
        assert not by["same.txt"].has_diff_below
        assert res.stats.different == 2  # diff.txt + sub/inner.txt
        assert res.stats.left_only == 1 and res.stats.right_only == 1
        assert res.stats.same == 2  # same.txt + sub 目录本身

    def test_exclude_dir_and_globs(self, tmp_path):
        l = tmp_path / "l"
        r = tmp_path / "r"
        _mk(str(l), {"a.txt": "1", "build/x.txt": "2", "b.log": "3"})
        _mk(str(r), {"a.txt": "1", "build/y.txt": "2", "b.log": "3"})
        rules = T.RuleSet(rule_id="t", exclude_globs=("*.log",), exclude_dir_globs=("build",))
        res = FolderScanner().compare(
            str(l), str(r), T.CompareOptions(mode=T.CompareMode.SIZE), rules
        )
        rels = set(res.index_by_relpath())
        assert rels == {"a.txt"}

    def test_cancel(self, tmp_path):
        l = tmp_path / "l"
        _mk(str(l), {"a.txt": "1"})
        tk = T.CancellationToken()
        tk.cancel()
        with pytest.raises(T.CancelledError):
            FolderScanner().scan_side(str(l), BUILT_IN["default"], token=tk)
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/core/test_scanner.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现**

```python
"""目录扫描:双侧递归 + 相对路径归并对齐 + 状态判定 + 目录聚合(spec §4.3)。"""
import os

from ..types import (
    AlignedRow,
    CancellationToken,
    CompareMode,
    CompareOptions,
    EntryStatus,
    FolderDiffResult,
    FolderStats,
    RuleSet,
    ScanError,
    VfsEntry,
)
from ..hashring import file_hash
from ..rules.ruleset import RuleSet


def _to_os_path(root: str, relpath: str) -> str:
    return os.path.join(root, *relpath.split("/"))


def classify_entry(
    l: VfsEntry | None,
    r: VfsEntry | None,
    opt: CompareOptions,
    left_root: str = "",
    right_root: str = "",
    token: CancellationToken | None = None,
) -> EntryStatus:
    if l is None and r is None:
        raise ValueError("两侧均为空")
    if l is None:
        return EntryStatus.RIGHT_ONLY
    if r is None:
        return EntryStatus.LEFT_ONLY
    if l.size < 0 or r.size < 0:
        return EntryStatus.ERROR
    if l.is_dir != r.is_dir:
        return EntryStatus.DIFFERENT
    if l.is_dir:
        return EntryStatus.SAME
    if opt.mode is CompareMode.SIZE:
        return EntryStatus.SAME if l.size == r.size else EntryStatus.DIFFERENT
    if l.size != r.size:
        return EntryStatus.DIFFERENT  # 大小门闩:TIMESTAMP/BINARY/CONTENT 共用
    if opt.mode is CompareMode.TIMESTAMP:
        tol = int(opt.tolerance_sec * 1_000_000_000)
        return EntryStatus.SAME if abs(l.mtime_ns - r.mtime_ns) <= tol else EntryStatus.DIFFERENT
    limit = opt.quick_hash_bytes if opt.mode is CompareMode.BINARY else None
    h1 = file_hash(_to_os_path(left_root, l.relpath), limit=limit, token=token)
    h2 = file_hash(_to_os_path(right_root, r.relpath), limit=limit, token=token)
    return EntryStatus.SAME if h1 == h2 else EntryStatus.DIFFERENT


class FolderScanner:
    def scan_side(
        self,
        root: str,
        rules: RuleSet,
        token: CancellationToken | None = None,
        progress=None,
    ) -> list[VfsEntry]:
        root_abs = os.path.abspath(root)
        if not os.path.isdir(root_abs):
            raise ScanError(f"目录不存在或不可读: {root}")
        out: list[VfsEntry] = []
        count = 0

        def walk(path: str, rel: str) -> None:
            nonlocal count
            if token is not None:
                token.check()
            with os.scandir(path) as it:
                for e in it:
                    r = f"{rel}/{e.name}" if rel else e.name
                    try:
                        is_dir = e.is_dir(follow_symlinks=False)
                    except OSError:
                        is_dir = False
                    if is_dir:
                        if rules.excludes_dir(r):
                            continue
                        out.append(VfsEntry(r, e.name, True))
                        walk(e.path, r)
                    else:
                        if not rules.matches(r):
                            continue
                        try:
                            st = e.stat(follow_symlinks=False)
                            out.append(VfsEntry(r, e.name, False, st.st_size, st.st_mtime_ns))
                        except OSError:
                            out.append(VfsEntry(r, e.name, False, size=-1))
                    count += 1
                    if progress is not None and count % 200 == 0:
                        progress(count, 0, f"已扫描 {count} 项")

        walk(root_abs, "")
        return out

    def compare(
        self,
        left_root: str,
        right_root: str,
        opt: CompareOptions,
        rules: RuleSet,
        token: CancellationToken | None = None,
        progress=None,
    ) -> FolderDiffResult:
        if progress is not None:
            progress(0, 0, "扫描左侧…")
        left = self.scan_side(left_root, rules, token, progress)
        if progress is not None:
            progress(0, 0, "扫描右侧…")
        right = self.scan_side(right_root, rules, token, progress)
        lm = {e.relpath: e for e in left}
        rm = {e.relpath: e for e in right}
        if progress is not None:
            progress(0, 0, "对齐与判定…")

        rows: list[AlignedRow] = []
        stats = FolderStats()
        for rel in sorted(set(lm) | set(rm)):
            l, r = lm.get(rel), rm.get(rel)
            status = classify_entry(l, r, opt, left_root, right_root, token)
            name = rel.rsplit("/", 1)[-1]
            is_dir = (l or r).is_dir
            rows.append(AlignedRow(rel, name, is_dir, status, l, r))
            if status is EntryStatus.SAME:
                stats.same += 1
            elif status is EntryStatus.DIFFERENT:
                stats.different += 1
            elif status is EntryStatus.LEFT_ONLY:
                stats.left_only += 1
            elif status is EntryStatus.RIGHT_ONLY:
                stats.right_only += 1
            else:
                stats.errors += 1

        _mark_diff_below(rows)
        return FolderDiffResult(rows=rows, stats=stats,
                                left_root=os.path.abspath(left_root),
                                right_root=os.path.abspath(right_root))


def _mark_diff_below(rows: list[AlignedRow]) -> None:
    """目录聚合:子树含差异/仅单侧/错误的目录行标 has_diff_below(spec §4.3)。"""
    dirs = {row.relpath: row for row in rows if row.is_dir}
    marked = (EntryStatus.DIFFERENT, EntryStatus.LEFT_ONLY,
              EntryStatus.RIGHT_ONLY, EntryStatus.ERROR)
    for row in rows:
        if row.is_dir or row.status not in marked:
            continue
        parts = row.relpath.split("/")
        for i in range(1, len(parts)):
            d = dirs.get("/".join(parts[:i]))
            if d is not None:
                d.has_diff_below = True
```

- [ ] **Step 4: 运行确认通过**

Run: `python -m pytest tests/core/test_scanner.py -v`
Expected: 10 passed

- [ ] **Step 5: 全量回归 + Commit**

Run: `python -m pytest`
Expected: 全部通过,依赖 lint 仍绿

```bash
git add src/twinscope/core/scan/scanner.py tests/core/test_scanner.py
git commit -m "feat(core): FolderScanner(判定/扫描/聚合染色)"
```

---

### Task 12: 后台线程编排 Worker

**Files:**
- Create: `src/twinscope/app/orchestrator.py`、`tests/gui/conftest.py`
- Test: `tests/gui/test_worker.py`

**Interfaces:**
- Consumes: Task 3 `CancellationToken/CancelledError`
- Produces:
  - `TaskFn = Callable[[CancellationToken, ProgressFn], object]`,`ProgressFn = Callable[[int, int, str], None]`
  - `class Worker(QThread)`:`__init__(fn: TaskFn)`;信号 `progressed(int, int, str)`、`done(object)`、`failed(str)`、`was_cancelled()`;方法 `cancel()`(令牌在 `__init__` 创建,启动前取消亦有效)
  - `tests/gui/conftest.py` 提供 session 级 `qapp` 夹具(强制 `QT_QPA_PLATFORM=offscreen`),后续 GUI 测试共用

- [ ] **Step 1: 写 tests/gui/conftest.py**

```python
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
```

- [ ] **Step 2: 写失败测试** `tests/gui/test_worker.py`

```python
import time

from PySide6.QtCore import QEventLoop, QTimer

from twinscope.app.orchestrator import Worker


def _wait(w: Worker, ms: int = 8000) -> dict:
    got: dict = {}
    loop = QEventLoop()
    w.done.connect(lambda v: (got.__setitem__("v", v), loop.quit()))
    w.failed.connect(lambda m: (got.__setitem__("f", m), loop.quit()))
    w.was_cancelled.connect(lambda: (got.__setitem__("c", True), loop.quit()))
    QTimer.singleShot(ms, loop.quit)
    w.start()
    loop.exec()
    return got


def test_worker_done(qapp):
    w = Worker(lambda token, progress: 42)
    assert _wait(w) == {"v": 42}


def test_worker_failed(qapp):
    def fn(token, progress):
        raise OSError("磁盘坏了")

    w = Worker(fn)
    assert _wait(w) == {"f": "磁盘坏了"}


def test_worker_cancel(qapp):
    def fn(token, progress):
        for _ in range(200):
            token.check()
            time.sleep(0.005)
        return "finished"

    w = Worker(fn)
    QTimer.singleShot(50, w.cancel)
    assert _wait(w).get("c") is True


def test_worker_progress(qapp):
    msgs = []

    def fn(token, progress):
        progress(1, 2, "一半")
        return None

    w = Worker(fn)
    w.progressed.connect(lambda d, t, m: msgs.append((d, t, m)))
    _wait(w)
    assert msgs == [(1, 2, "一半")]
```

- [ ] **Step 3: 运行确认失败**

Run: `python -m pytest tests/gui/test_worker.py -v`
Expected: FAIL(ModuleNotFoundError: twinscope.app.orchestrator)

- [ ] **Step 4: 实现**

```python
"""后台线程编排:QThread worker,进度/取消/结果经信号回 UI 线程(spec §6)。"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QThread, Signal

from ..core.types import CancellationToken, CancelledError

ProgressFn = Callable[[int, int, str], None]
TaskFn = Callable[[CancellationToken, ProgressFn], object]


class Worker(QThread):
    progressed = Signal(int, int, str)
    done = Signal(object)
    failed = Signal(str)
    was_cancelled = Signal()

    def __init__(self, fn: TaskFn, parent=None) -> None:
        super().__init__(parent)
        self._fn = fn
        self._token = CancellationToken()  # 启动前取消亦有效

    def run(self) -> None:
        try:
            result = self._fn(self._token, lambda d, t, m: self.progressed.emit(d, t, m))
            self.done.emit(result)
        except CancelledError:
            self.was_cancelled.emit()
        except Exception as e:  # noqa: BLE001 —— 跨线程只能传字符串
            self.failed.emit(str(e))

    def cancel(self) -> None:
        self._token.cancel()
```

- [ ] **Step 5: 运行确认通过**

Run: `python -m pytest tests/gui/test_worker.py -v`
Expected: 4 passed

- [ ] **Step 6: Commit**

```bash
git add src/twinscope/app/orchestrator.py tests/gui/conftest.py tests/gui/test_worker.py
git commit -m "feat(app): QThread Worker(进度/取消/结果信号)"
```

---

### Task 13: 明暗主题

**Files:**
- Create: `src/twinscope/gui/theme.py`
- Test: `tests/gui/test_theme.py`

**Interfaces:**
- Consumes: 无外部
- Produces:
  - `THEMES = ("system", "light", "dark")`
  - `apply_theme(app, name: str) -> None`(`system` 用 `standardPalette`)
  - `resolve(name: str) -> str`(`system` → 按 Window 亮度判 light/dark)
  - `view_colors(name: str) -> ViewColors` —— 自绘视图用色(spec §5.3/§5.4)
  - `ViewColors(bg, fg, lineno, sel, hunk_left, hunk_right, hunk_both, inline_left, inline_right, gutter_bg)` 全 str 十六进制色

- [ ] **Step 1: 写失败测试**

```python
from PySide6.QtGui import QPalette

from twinscope.gui.theme import apply_theme, resolve, view_colors


def test_apply_dark(qapp):
    apply_theme(qapp, "dark")
    assert qapp.palette().color(QPalette.ColorRole.Window).lightness() < 128
    assert resolve("dark") == "dark"
    assert view_colors("dark").bg == "#1e1e1e"


def test_apply_light_and_system(qapp):
    apply_theme(qapp, "light")
    assert resolve("system") == "light"
    assert view_colors("system").bg == "#ffffff"
    assert view_colors("light").lineno != view_colors("dark").lineno


def test_view_colors_fields():
    c = view_colors("dark")
    for f in ("bg", "fg", "lineno", "sel", "hunk_left", "hunk_right",
              "hunk_both", "inline_left", "inline_right", "gutter_bg"):
        assert getattr(c, f).startswith("#")
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/gui/test_theme.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现**

```python
"""明暗主题:QPalette + 自绘视图配色(spec §5.4,精简版)。"""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtGui import QColor, QPalette

THEMES = ("system", "light", "dark")


@dataclass(frozen=True)
class ViewColors:
    bg: str
    fg: str
    lineno: str
    sel: str
    hunk_left: str
    hunk_right: str
    hunk_both: str
    inline_left: str
    inline_right: str
    gutter_bg: str


_LIGHT = ViewColors(
    bg="#ffffff", fg="#1e1e1e", lineno="#9e9e9e", sel="#cfe3fb",
    hunk_left="#fdecec", hunk_right="#e9f7ec", hunk_both="#fff8e1",
    inline_left="#f6c8c4", inline_right="#bce3c3", gutter_bg="#f0f0f0",
)
_DARK = ViewColors(
    bg="#1e1e1e", fg="#d4d4d4", lineno="#6e6e6e", sel="#31465f",
    hunk_left="#40282a", hunk_right="#263d2c", hunk_both="#3d3a22",
    inline_left="#5d3336", inline_right="#33553c", gutter_bg="#262626",
)


def _palette(window: str, base: str, text: str, hl: str, hl_text: str) -> QPalette:
    p = QPalette()
    role = QPalette.ColorRole
    p.setColor(role.Window, QColor(window))
    p.setColor(role.WindowText, QColor(text))
    p.setColor(role.Base, QColor(base))
    p.setColor(role.Text, QColor(text))
    p.setColor(role.Button, QColor(window))
    p.setColor(role.ButtonText, QColor(text))
    p.setColor(role.Highlight, QColor(hl))
    p.setColor(role.HighlightedText, QColor(hl_text))
    p.setColor(role.ToolTipBase, QColor(base))
    p.setColor(role.ToolTipText, QColor(text))
    return p


_LIGHT_PAL = lambda: _palette("#f3f3f3", "#ffffff", "#1e1e1e", "#3574f0", "#ffffff")
_DARK_PAL = lambda: _palette("#2b2b2b", "#1e1e1e", "#d4d4d4", "#2f5fb0", "#ffffff")


def apply_theme(app, name: str) -> None:
    if name == "light":
        app.setPalette(_LIGHT_PAL())
    elif name == "dark":
        app.setPalette(_DARK_PAL())
    else:
        app.setPalette(app.style().standardPalette())


def resolve(name: str) -> str:
    if name in ("light", "dark"):
        return name
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        return "light"
    return "dark" if app.palette().color(QPalette.ColorRole.Window).lightness() < 128 else "light"


def view_colors(name: str) -> ViewColors:
    return _DARK if resolve(name) == "dark" else _LIGHT
```

- [ ] **Step 4: 运行确认通过**

Run: `python -m pytest tests/gui/test_theme.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add src/twinscope/gui/theme.py tests/gui/test_theme.py
git commit -m "feat(gui): 明暗主题与自绘视图配色"
```

---

### Task 14: 主窗口骨架(首页/路径页/导航/QSettings)

**Files:**
- Create: `src/twinscope/gui/main_window.py`
- Test: `tests/gui/test_main_window.py`

**Interfaces:**
- Consumes: Task 13 `apply_theme/THEMES`
- Produces(Task 17/18 依赖):
  - 模块常量 `ORG = "TwinScope"`、`APP = "TwinScopePy"`;`_settings() -> QSettings`
  - `load_recents(kind: str) -> list[str]`、`push_recent(kind: str, path: str) -> None`(去重置顶,上限 10;`kind` 用 `"folder"`/`"text"`)
  - `class MainWindow(QMainWindow)`:
    - `self._pages: dict[str, QWidget]`(键:`"home"` / `"folder_setup"` / `"text_setup"`;Task 17 增加 `"folder_view"` / `"text_view"`)
    - `goto(name: str)`;卡片按钮 `self.btn_folder_card`、`self.btn_text_card`;返回按钮 `self.btn_folder_back`、`self.btn_text_back`
    - 路径下拉 `self.folder_left`、`self.folder_right`、`self.text_left`、`self.text_right`(可编辑 QComboBox,预填最近路径)
    - `self._theme: str` 与 `_set_theme(name)`(应用 + 持久化 + 菜单勾选)
    - `closeEvent` 保存 geometry/theme,`__init__` 恢复
  - `main() -> int`:QApplication + 主题 + 主窗口(QTask 18 README 的启动入口)

- [ ] **Step 1: 写失败测试**

```python
from PySide6.QtCore import QSettings

from twinscope.gui import main_window as mw


def test_pages_and_navigation(qapp):
    w = mw.MainWindow()
    w.show()
    assert set(w._pages) == {"home", "folder_setup", "text_setup"}
    w.goto("folder_setup")
    assert w.stack.currentWidget() is w._pages["folder_setup"]
    w.btn_folder_back.click()
    assert w.stack.currentWidget() is w._pages["home"]
    w.btn_folder_card.click()
    assert w.stack.currentWidget() is w._pages["folder_setup"]
    w.btn_text_card.click()
    assert w.stack.currentWidget() is w._pages["text_setup"]
    w.btn_text_back.click()
    assert w.stack.currentWidget() is w._pages["home"]


def test_recents_roundtrip(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )
    mw.push_recent("folder", "C:/a")
    mw.push_recent("folder", "C:/b")
    assert mw.load_recents("folder") == ["C:/b", "C:/a"]
    mw.push_recent("folder", "C:/a")  # 去重置顶
    assert mw.load_recents("folder") == ["C:/a", "C:/b"]
    mw.push_recent("folder", "")
    assert mw.load_recents("folder") == ["C:/a", "C:/b"]


def test_theme_persist_and_actions(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )
    w = mw.MainWindow()
    w._set_theme("dark")
    assert w._theme == "dark"
    assert mw._settings().value("theme") == "dark"


def test_setup_pages_have_path_boxes(qapp):
    w = mw.MainWindow()
    for name in ("folder_left", "folder_right", "text_left", "text_right"):
        box = getattr(w, name)
        assert box.isEditable()
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/gui/test_main_window.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现 main_window.py**

```python
"""主窗口:大卡首页 + 路径页 + 视图区 + 菜单/工具栏 + QSettings(spec §5.1)。"""
from __future__ import annotations

import sys

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .theme import THEMES, apply_theme

ORG = "TwinScope"
APP = "TwinScopePy"


def _settings() -> QSettings:
    return QSettings(ORG, APP)


def load_recents(kind: str) -> list[str]:
    v = _settings().value(f"recents/{kind}", [])
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v else []
    return [str(x) for x in v]


def push_recent(kind: str, path: str) -> None:
    if not path:
        return
    items = [p for p in load_recents(kind) if p != path]
    items.insert(0, path)
    _settings().setValue(f"recents/{kind}", items[:10])


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("TwinScope 双镜比对(Python 版)")
        self.resize(1100, 720)
        self._theme = str(_settings().value("theme", "system") or "system")
        geo = _settings().value("geometry")
        if geo is not None:
            self.restoreGeometry(geo)

        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        self._pages: dict[str, QWidget] = {}

        self._build_home()
        self._build_folder_setup()
        self._build_text_setup()
        self._build_menus()
        self._build_toolbar()
        self.statusBar().showMessage("就绪")
        self._set_theme(self._theme, save=False)

    # ---- 页面构建 ----
    def _add_page(self, name: str, page: QWidget) -> None:
        self._pages[name] = page
        self.stack.addWidget(page)

    def goto(self, name: str) -> None:
        self.stack.setCurrentWidget(self._pages[name])

    def _card(self, title: str, desc: str) -> QPushButton:
        b = QPushButton(f"{title}\n\n{desc}")
        b.setMinimumSize(280, 140)
        b.setStyleSheet("text-align:center; font-size:12pt;")
        return b

    def _build_home(self) -> None:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title = QLabel("TwinScope 双镜比对")
        f = title.font()
        f.setPointSize(20)
        f.setBold(True)
        title.setFont(f)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sub = QLabel("选择一种比较方式开始")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        lay.addWidget(sub)
        lay.addSpacing(24)
        row = QHBoxLayout()
        row.addStretch()
        self.btn_folder_card = self._card("文件夹比较", "递归比较两个目录\n双击文件下钻文本比较")
        self.btn_text_card = self._card("文本比较", "并排对比两个文件的逐行差异")
        row.addWidget(self.btn_folder_card)
        row.addSpacing(16)
        row.addWidget(self.btn_text_card)
        row.addStretch()
        lay.addLayout(row)
        self.btn_folder_card.clicked.connect(lambda: self.goto("folder_setup"))
        self.btn_text_card.clicked.connect(lambda: self.goto("text_setup"))
        self._add_page("home", page)

    def _path_row(self, label: str, kind: str, is_dir: bool) -> tuple[QWidget, QComboBox]:
        box = QWidget()
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(QLabel(label))
        combo = QComboBox()
        combo.setEditable(True)
        for p in load_recents(kind):
            combo.addItem(p)
        browse = QPushButton("浏览…")

        def on_browse() -> None:
            if is_dir:
                path = QFileDialog.getExistingDirectory(box, "选择目录", combo.currentText())
            else:
                path, _ = QFileDialog.getOpenFileName(box, "选择文件", combo.currentText())
            if path:
                combo.setEditText(path)

        browse.clicked.connect(on_browse)
        h.addWidget(combo, 1)
        h.addWidget(browse)
        return box, combo

    def _build_folder_setup(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        title = QLabel("文件夹比较")
        f = title.font()
        f.setPointSize(14)
        f.setBold(True)
        title.setFont(f)
        v.addWidget(title)
        row_l, self.folder_left = self._path_row("左侧目录", "folder", True)
        row_r, self.folder_right = self._path_row("右侧目录", "folder", True)
        v.addWidget(row_l)
        v.addWidget(row_r)
        back = QPushButton("返回首页")
        back.clicked.connect(lambda: self.goto("home"))
        h = QHBoxLayout()
        h.addWidget(back)
        h.addStretch()
        v.addLayout(h)
        v.addStretch()
        self._add_page("folder_setup", page)
        self.btn_folder_back = back

    def _build_text_setup(self) -> None:
        page = QWidget()
        v = QVBoxLayout(page)
        title = QLabel("文本比较")
        f = title.font()
        f.setPointSize(14)
        f.setBold(True)
        title.setFont(f)
        v.addWidget(title)
        row_l, self.text_left = self._path_row("左侧文件", "text", False)
        row_r, self.text_right = self._path_row("右侧文件", "text", False)
        v.addWidget(row_l)
        v.addWidget(row_r)
        back = QPushButton("返回首页")
        back.clicked.connect(lambda: self.goto("home"))
        h = QHBoxLayout()
        h.addWidget(back)
        h.addStretch()
        v.addLayout(h)
        v.addStretch()
        self._add_page("text_setup", page)
        self.btn_text_back = back

    # ---- 菜单/工具栏/主题 ----
    def _build_menus(self) -> None:
        m_file = self.menuBar().addMenu("文件(&F)")
        act_new = QAction("新建会话", self)
        act_new.triggered.connect(lambda: self.goto("home"))
        m_file.addAction(act_new)
        act_quit = QAction("退出", self)
        act_quit.triggered.connect(self.close)
        m_file.addAction(act_quit)

        m_view = self.menuBar().addMenu("视图(&V)")
        m_theme = m_view.addMenu("主题")
        self._theme_actions: dict[str, QAction] = {}
        for name in THEMES:
            act = QAction({"system": "跟随系统", "light": "浅色", "dark": "深色"}[name], self)
            act.setCheckable(True)
            act.triggered.connect(lambda _=False, n=name: self._set_theme(n))
            self._theme_actions[name] = act
            m_theme.addAction(act)

    def _build_toolbar(self) -> None:
        tb = self.addToolBar("主工具栏")
        tb.setMovable(False)
        act_home = QAction("新建", self)
        act_home.triggered.connect(lambda: self.goto("home"))
        tb.addAction(act_home)

    def _set_theme(self, name: str, save: bool = True) -> None:
        self._theme = name
        app = QApplication.instance()
        if app is not None:
            apply_theme(app, name)
        for n, act in self._theme_actions.items():
            act.setChecked(n == name)
        if save:
            _settings().setValue("theme", name)

    def closeEvent(self, ev) -> None:  # noqa: N802
        _settings().setValue("geometry", self.saveGeometry())
        _settings().setValue("theme", self._theme)
        super().closeEvent(ev)


def main() -> int:
    app = QApplication(sys.argv)
    app.setOrganizationName(ORG)
    app.setApplicationName(APP)
    apply_theme(app, str(QSettings(ORG, APP).value("theme", "system") or "system"))
    w = MainWindow()
    w.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: 运行确认通过**

Run: `python -m pytest tests/gui/test_main_window.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add src/twinscope/gui/main_window.py tests/gui/test_main_window.py
git commit -m "feat(gui): 主窗口骨架(首页/路径页/主题/QSettings)"
```

---

### Task 15: 文件夹比较视图(树模型/过滤/下钻)

**Files:**
- Create: `src/twinscope/gui/folder_view.py`
- Test: `tests/gui/test_folder_view.py`

**Interfaces:**
- Consumes: Task 3 `FolderDiffResult/AlignedRow/EntryStatus/VfsEntry`;Task 11 `FolderScanner`
- Produces:
  - `format_size(n: int) -> str`(B/KB/MB/GB/TB)
  - `class FolderDiffModel(QAbstractItemModel)`:`set_result(FolderDiffResult)`、`set_filter(same: bool, different: bool, left_only: bool, right_only: bool)`(仅前端重筛,毫秒级)、`index_of_relpath(rel: str) -> QModelIndex`(不可见返回无效)、属性 `result`、列 `("名称","左侧","右侧","结果","大小","修改时间")`;目录行子树含差异显示「含差异」并着色(spec §5.2)
  - `class FolderView(QTreeView)`:`set_result`、`set_filter`、信号 `open_text_compare(str, str)`(双击双侧都在的文件行发射,左右绝对路径)

- [ ] **Step 1: 写失败测试**

```python
from twinscope.core import types as T
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.core.scan.scanner import FolderScanner
from twinscope.gui.folder_view import FolderView, format_size


def _mk(root, files: dict[str, str]):
    import os

    for rel, content in files.items():
        p = os.path.join(str(root), *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)


def _fixture(tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"same.txt": "1", "diff.txt": "x", "sub/inner.txt": "i"})
    _mk(r, {"same.txt": "1", "diff.txt": "y", "sub/inner.txt": "i"})
    res = FolderScanner().compare(
        str(l), str(r), T.CompareOptions(mode=T.CompareMode.CONTENT), BUILT_IN["default"]
    )
    view = FolderView()
    view.set_result(res)
    return res, view


def test_format_size():
    assert format_size(512) == "512 B"
    assert format_size(2048) == "2.0 KB"
    assert format_size(5 * 1024 * 1024) == "5.0 MB"


def test_tree_and_data(qapp, tmp_path):
    res, view = _fixture(tmp_path)
    m = view.model()
    assert m.rowCount() == 3  # same.txt / diff.txt / sub
    sub = m.index_of_relpath("sub")
    assert sub.isValid()
    assert m.rowCount(sub) == 1  # inner.txt
    assert m.data(m.index_of_relpath("diff.txt").siblingAtColumn(3)) == "不同"
    assert m.data(m.index_of_relpath("same.txt").siblingAtColumn(3)) == "相同"
    assert m.data(sub.siblingAtColumn(3)) == "含差异"  # 目录聚合染色


def test_filter(qapp, tmp_path):
    _, view = _fixture(tmp_path)
    m = view.model()
    view.set_filter(same=True, different=False, left_only=True, right_only=True)
    names = [m.data(m.index(r, 0)) for r in range(m.rowCount())]
    assert names == ["same.txt", "sub"]  # diff.txt 被隐藏;sub 因 same 子树保留
    view.set_filter(same=False, different=True, left_only=False, right_only=False)
    names = [m.data(m.index(r, 0)) for r in range(m.rowCount())]
    assert names == ["diff.txt"]  # inner.txt 相同被隐藏,子树无可见 → sub 隐藏


def test_double_click_emits(qapp, tmp_path):
    res, view = _fixture(tmp_path)
    got = []
    view.open_text_compare.connect(lambda l, r: got.append((l, r)))
    view._on_double(view.model().index_of_relpath("diff.txt"))
    assert len(got) == 1
    assert got[0][0].endswith("diff.txt") and str(res.left_root) in got[0][0]
    assert got[0][1].endswith("diff.txt") and str(res.right_root) in got[0][1]
    view._on_double(view.model().index_of_relpath("sub"))  # 目录不下钻
    assert len(got) == 1
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/gui/test_folder_view.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现**

```python
"""文件夹比较视图:树模型 + 过滤 + 双击下钻(spec §5.2)。"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

from PySide6.QtCore import QAbstractItemModel, QModelIndex, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTreeView

from ..core.types import AlignedRow, EntryStatus, FolderDiffResult

COLUMNS = ("名称", "左侧", "右侧", "结果", "大小", "修改时间")

STATUS_TEXT = {
    EntryStatus.SAME: "相同",
    EntryStatus.DIFFERENT: "不同",
    EntryStatus.LEFT_ONLY: "仅左侧",
    EntryStatus.RIGHT_ONLY: "仅右侧",
    EntryStatus.ERROR: "错误",
}
STATUS_COLOR = {
    EntryStatus.DIFFERENT: "#c62828",
    EntryStatus.LEFT_ONLY: "#1565c0",
    EntryStatus.RIGHT_ONLY: "#6a1b9a",
    EntryStatus.ERROR: "#ef6c00",
}
DIFF_BELOW_COLOR = "#b8860b"


def format_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    v = float(n)
    for unit in ("KB", "MB", "GB"):
        v /= 1024
        if v < 1024:
            return f"{v:.1f} {unit}"
    return f"{v:.1f} TB"


@dataclass
class _Node:
    row: AlignedRow | None  # 根哨兵为 None
    parent: "_Node | None"
    children: list["_Node"] = field(default_factory=list)
    vis: list["_Node"] = field(default_factory=list)

    def visible_children(self, show: dict[EntryStatus, bool]) -> list["_Node"]:
        out: list[_Node] = []
        for ch in self.children:
            if ch.row.is_dir:
                ch.vis = ch.visible_children(show)
                if ch.vis or show.get(ch.row.status, True):
                    out.append(ch)
            elif show.get(ch.row.status, True):
                out.append(ch)
        return out


class FolderDiffModel(QAbstractItemModel):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._root = _Node(None, None)
        self._result: FolderDiffResult | None = None
        self.nodes: dict[str, _Node] = {}
        self._show = {
            EntryStatus.SAME: True,
            EntryStatus.DIFFERENT: True,
            EntryStatus.LEFT_ONLY: True,
            EntryStatus.RIGHT_ONLY: True,
            EntryStatus.ERROR: True,
        }

    @property
    def result(self) -> FolderDiffResult | None:
        return self._result

    def set_result(self, result: FolderDiffResult) -> None:
        self.beginResetModel()
        self._result = result
        self._root = _Node(None, None)
        self.nodes = {}
        if result is not None:
            for row in result.rows:
                parent_rel = row.relpath.rsplit("/", 1)[0] if "/" in row.relpath else ""
                pnode = self.nodes.get(parent_rel, self._root)
                node = _Node(row, pnode)
                pnode.children.append(node)
                self.nodes[row.relpath] = node
        self._apply_filter()
        self.endResetModel()

    def set_filter(self, same: bool, different: bool, left_only: bool, right_only: bool) -> None:
        self._show = {
            EntryStatus.SAME: same,
            EntryStatus.DIFFERENT: different,
            EntryStatus.LEFT_ONLY: left_only,
            EntryStatus.RIGHT_ONLY: right_only,
            EntryStatus.ERROR: True,
        }
        self.beginResetModel()
        self._apply_filter()
        self.endResetModel()

    def _apply_filter(self) -> None:
        self._root.vis = self._root.visible_children(self._show)

    # ---- QAbstractItemModel ----
    def index(self, row: int, column: int, parent: QModelIndex = QModelIndex()) -> QModelIndex:
        if parent.isValid():
            node = parent.internalPointer()
        else:
            node = self._root
        if 0 <= row < len(node.vis):
            return self.createIndex(row, column, node.vis[row])
        return QModelIndex()

    def parent(self, index: QModelIndex) -> QModelIndex:
        if not index.isValid():
            return QModelIndex()
        node = index.internalPointer()
        p = node.parent
        if p is None or p is self._root:
            return QModelIndex()
        grand = p.parent or self._root
        row = grand.vis.index(p) if p in grand.vis else 0
        return self.createIndex(row, 0, p)

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.column() > 0:
            return 0
        node = parent.internalPointer() if parent.isValid() else self._root
        return len(node.vis)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(COLUMNS)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or self._result is None:
            return None
        row: AlignedRow = index.internalPointer().row
        if role == Qt.ItemDataRole.DisplayRole:
            col = index.column()
            if col == 0:
                return row.name
            if col == 1:
                return "●" if row.left is not None else ""
            if col == 2:
                return "●" if row.right is not None else ""
            if col == 3:
                if row.is_dir and row.has_diff_below:
                    return "含差异"
                return STATUS_TEXT.get(row.status, "")
            if col == 4:
                sizes = [
                    e.size for e in (row.left, row.right)
                    if e is not None and not e.is_dir and e.size >= 0
                ]
                return format_size(max(sizes)) if sizes else ""
            if col == 5:
                for e in (row.left, row.right):
                    if e is not None and e.mtime_ns:
                        return time.strftime("%Y-%m-%d %H:%M", time.localtime(e.mtime_ns / 1e9))
                return ""
        if role == Qt.ItemDataRole.ForegroundRole:
            if row.is_dir and row.has_diff_below:
                return QColor(DIFF_BELOW_COLOR)
            c = STATUS_COLOR.get(row.status)
            return QColor(c) if c else None
        return None

    def headerData(self, section: int, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return COLUMNS[section]
        return None

    def index_of_relpath(self, rel: str) -> QModelIndex:
        node = self.nodes.get(rel)
        if node is None or node.parent is None:
            return QModelIndex()
        p = node.parent
        if node not in p.vis:
            return QModelIndex()
        return self.createIndex(p.vis.index(node), 0, node)


class FolderView(QTreeView):
    open_text_compare = Signal(str, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._model = FolderDiffModel(self)
        self.setModel(self._model)
        self.setExpandsOnDoubleClick(False)
        self.setRootIsDecorated(True)
        self.doubleClicked.connect(self._on_double)

    def set_result(self, result: FolderDiffResult) -> None:
        self._model.set_result(result)
        self.expandAll()

    def set_filter(self, same: bool, different: bool, left_only: bool, right_only: bool) -> None:
        self._model.set_filter(same, different, left_only, right_only)
        self.expandAll()

    def _on_double(self, index: QModelIndex) -> None:
        if not index.isValid() or self._model.result is None:
            return
        row: AlignedRow = index.internalPointer().row
        if row.is_dir or row.status is EntryStatus.ERROR:
            return
        if row.left is not None and row.right is not None:
            lp = os.path.join(self._model.result.left_root, *row.relpath.split("/"))
            rp = os.path.join(self._model.result.right_root, *row.relpath.split("/"))
            self.open_text_compare.emit(lp, rp)
```

- [ ] **Step 4: 运行确认通过**

Run: `python -m pytest tests/gui/test_folder_view.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add src/twinscope/gui/folder_view.py tests/gui/test_folder_view.py
git commit -m "feat(gui): 文件夹树模型/过滤/双击下钻"
```

---

### Task 16: 自绘文本视图 + 中央连接带

**Files:**
- Create: `src/twinscope/gui/text_view.py`、`src/twinscope/gui/gutter.py`
- Test: `tests/gui/test_text_view.py`

**Interfaces:**
- Consumes: Task 3 `TextDiffResult/RowMapping/Granularity`;Task 8 `compare`(测试用);Task 9 `InlineSpanCache/strip_eol`;Task 13 `ViewColors`
- Produces:
  - `class DiffTextView(QAbstractScrollArea)`:`__init__(side: str, colors: ViewColors)`(`side ∈ {"left","right"}`);`set_result(TextDiffResult | None)`、`result` 属性、`set_colors`、`set_font(family, size)`、`line_height`、`first_row`、`visible_rows()`、`scroll_to_row(row)`;`next_diff_row(from_row) -> int | None`、`prev_diff_row(from_row) -> int | None`;`select_rows(a, b)`、`selection() -> tuple[int,int] | None`、`copy_selection() -> str`(写剪贴板并返回文本);信号 `jump_requested(int)`;键盘 ↑↓/PgUp/PgDn/Home/End、F7/Shift+F7、Alt+↓/↑、Ctrl+C
  - `class CenterGutter(QWidget)`:`WIDTH = 40`;`set_result`、`set_viewport(first, vis)`、`set_line_height(lh)`、`set_colors`;信号 `jump_to(int)`;`_hit_band(y: int) -> int | None`
  - `class TextCompareView(QWidget)`:`__init__(colors)`;子件 `self.left` / `self.right` / `self.gutter`;`set_result`、`set_colors`、`set_font`、`jump_diff(direction: int) -> int | None`、`copy_selection() -> str`;信号 `status_message(str)`;左右滚动 1:1 联动(填充行对齐保证 spec §5.3)

- [ ] **Step 1: 写失败测试** `tests/gui/test_text_view.py`

```python
from twinscope.core import types as T
from twinscope.core.diff.engine import compare
from twinscope.core.rules.ruleset import BUILT_IN
from twinscope.gui.gutter import CenterGutter
from twinscope.gui.theme import view_colors
from twinscope.gui.text_view import DiffTextView, TextCompareView


def _two_hunk_result():
    return compare("a\nX\nb\nY\nc\n", "a\n1\nb\n2\nc\n", BUILT_IN["default"])


def _view():
    v = TextCompareView(view_colors("light"))
    v.resize(800, 400)
    return v


def test_basic_render(qapp):
    v = _view()
    v.show()
    res = _two_hunk_result()
    v.set_result(res)
    assert v.left.result is res
    assert v.left.result.total_rows == 5
    pix = v.grab()
    assert not pix.isNull()


def test_scroll_sync(qapp):
    v = _view()
    v.show()
    v.set_result(_two_hunk_result())
    v.left.scroll_to_row(2)
    qapp.processEvents()
    assert v.right.verticalScrollBar().value() == 2


def test_jump_navigation(qapp):
    v = _view()
    v.show()
    res = _two_hunk_result()
    v.set_result(res)
    assert res.row_for_hunk(0) == 1 and res.row_for_hunk(1) == 3
    assert v.jump_diff(1) == 1
    assert v.left.first_row == 1
    assert v.jump_diff(1) == 3
    assert v.jump_diff(1) is None  # 到底
    assert v.jump_diff(-1) == 1
    assert v.jump_diff(-1) is None  # 到顶


def test_selection_copy(qapp):
    v = _view()
    v.show()
    v.set_result(_two_hunk_result())
    v.left.select_rows(0, 1)
    assert v.left.selection() == (0, 1)
    text = v.copy_selection()
    assert "a" in text  # 第 0 行原文


def test_diff_view_single_side(qapp):
    tv = DiffTextView("left", view_colors("light"))
    tv.resize(400, 300)
    tv.show()
    res = _two_hunk_result()
    tv.set_result(res)
    assert tv.next_diff_row(0) == 1
    assert tv.next_diff_row(1) == 3
    assert tv.prev_diff_row(3) == 1
    assert tv.prev_diff_row(0) is None
    assert tv.next_diff_row(3) is None


def test_gutter_hit_band(qapp):
    g = CenterGutter(view_colors("light"))
    res = _two_hunk_result()
    g.set_result(res)
    g.set_viewport(0, 40)
    g.set_line_height(14)
    row0 = res.row_for_hunk(0)
    assert g._hit_band(row0 * 14 + 2) == row0
    assert g._hit_band((res.total_rows - 1) * 14 + 2) is None
```

- [ ] **Step 2: 运行确认失败**

Run: `python -m pytest tests/gui/test_text_view.py -v`
Expected: FAIL(ModuleNotFoundError)

- [ ] **Step 3: 实现 gutter.py**

```python
"""中央连接带:hunk 色带 + 点击跳转(spec §5.3)。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from ..core.types import TextDiffResult
from .theme import ViewColors


class CenterGutter(QWidget):
    jump_to = Signal(int)
    WIDTH = 40

    def __init__(self, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors
        self._result: TextDiffResult | None = None
        self._first = 0
        self._vis = 1
        self._lh = 14
        self._bands: list[tuple[int, int, str]] = []  # (start_row, rows, kind)
        self.setFixedWidth(self.WIDTH)

    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        self.update()

    def set_line_height(self, lh: int) -> None:
        self._lh = max(1, lh)
        self.update()

    def set_viewport(self, first: int, vis: int) -> None:
        self._first = first
        self._vis = vis
        self.update()

    def set_result(self, result: TextDiffResult | None) -> None:
        self._result = result
        self._bands = []
        if result is not None:
            for i, h in enumerate(result.hunks):
                rr = result.row_for_hunk(i)
                if rr < 0:
                    continue
                rows = max(h.a_end - h.a_start, h.b_end - h.b_start)
                both = (h.a_end > h.a_start) and (h.b_end > h.b_start)
                kind = "both" if both else ("left" if h.a_end > h.a_start else "right")
                self._bands.append((rr, rows, kind))
        self.update()

    def _hit_band(self, y: int) -> int | None:
        row = self._first + y // self._lh
        for start, rows, _ in self._bands:
            if start <= row < start + rows:
                return start
        return None

    def mousePressEvent(self, ev) -> None:  # noqa: N802
        hit = self._hit_band(ev.position().toPoint().y())
        if hit is not None:
            self.jump_to.emit(hit)

    def paintEvent(self, ev) -> None:  # noqa: N802
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(self._colors.gutter_bg))
        for start, rows, kind in self._bands:
            y0 = (start - self._first) * self._lh
            y1 = (start + rows - self._first) * self._lh
            if y1 < 0 or y0 > self.height():
                continue
            color = (self._colors.hunk_both if kind == "both"
                     else self._colors.hunk_left if kind == "left"
                     else self._colors.hunk_right)
            p.setPen(QColor(color))
            p.setBrush(QColor(color))
            p.drawRoundedRect(QRectF(6, y0 + 1, self.WIDTH - 12, max(3, y1 - y0 - 2)), 3, 3)
        p.end()
```

- [ ] **Step 4: 实现 text_view.py**

```python
"""自绘只读文本比较视图:QAbstractScrollArea + QPainter 按视口绘制(spec §5.3)。"""
from __future__ import annotations

from PySide6.QtCore import QRect, Qt, QPoint, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QAbstractScrollArea, QApplication, QHBoxLayout, QWidget

from ..core.diff.inline import InlineSpanCache, strip_eol
from ..core.types import RowMapping, TextDiffResult
from .gutter import CenterGutter
from .theme import ViewColors


class DiffTextView(QAbstractScrollArea):
    jump_requested = Signal(int)  # +1 下一个差异 / -1 上一个
    GUTTER_W = 72

    def __init__(self, side: str, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        assert side in ("left", "right")
        self._side = side
        self._colors = colors
        self._result: TextDiffResult | None = None
        self._font = QFont("Consolas", 10)
        self._metrics = QFontMetricsF(self._font)
        self._lh = max(1, int(self._metrics.height()))
        self._sel: tuple[int, int] | None = None
        self._inline = InlineSpanCache()
        self._hunk_rows: list[int] = []
        self.verticalScrollBar().setSingleStep(1)
        self.verticalScrollBar().setPageStep(10)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    # ---- 数据与外观 ----
    @property
    def result(self) -> TextDiffResult | None:
        return self._result

    def set_result(self, result: TextDiffResult | None) -> None:
        self._result = result
        self._inline.clear()
        self._sel = None
        self._hunk_rows = []
        if result is not None:
            for i in range(len(result.hunks)):
                rr = result.row_for_hunk(i)
                if rr >= 0:
                    self._hunk_rows.append(rr)
        self.verticalScrollBar().setRange(0, max(0, (result.total_rows if result else 0) - 1))
        self.horizontalScrollBar().setRange(0, 0)
        self.viewport().update()

    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        self.viewport().update()

    def set_font(self, family: str, point_size: int) -> None:
        self._font = QFont(family, point_size)
        self._metrics = QFontMetricsF(self._font)
        self._lh = max(1, int(self._metrics.height()))
        self.viewport().update()

    @property
    def line_height(self) -> int:
        return self._lh

    @property
    def first_row(self) -> int:
        return self.verticalScrollBar().value()

    def visible_rows(self) -> int:
        return max(1, self.viewport().height() // self._lh)

    def scroll_to_row(self, row: int) -> None:
        sb = self.verticalScrollBar()
        sb.setValue(max(sb.minimum(), min(sb.maximum(), row)))

    def scroll_centered(self, row: int) -> None:
        self.scroll_to_row(max(0, row - self.visible_rows() // 3))

    # ---- 差异导航 ----
    def next_diff_row(self, from_row: int) -> int | None:
        for rr in self._hunk_rows:
            if rr > from_row:
                return rr
        return None

    def prev_diff_row(self, from_row: int) -> int | None:
        prev: int | None = None
        for rr in self._hunk_rows:
            if rr >= from_row:
                break
            prev = rr
        return prev

    # ---- 选择与复制(只读) ----
    def _row_at_y(self, y: int) -> int:
        sb = self.verticalScrollBar()
        total = self._result.total_rows if self._result else 1
        return max(0, min(sb.value() + y // self._lh, total - 1))

    def select_rows(self, a: int, b: int) -> None:
        self._sel = (a, b)
        self.viewport().update()

    def selection(self) -> tuple[int, int] | None:
        if self._sel is None:
            return None
        a, b = self._sel
        return (min(a, b), max(a, b))

    def copy_selection(self) -> str:
        if self._result is None or self._sel is None:
            return ""
        a, b = self.selection()
        r = self._result
        out: list[str] = []
        for row in range(a, b + 1):
            m = r.mapping[row]
            ln = m.left if self._side == "left" else m.right
            if ln is None:
                out.append("")
                continue
            source = r.left_lines if self._side == "left" else r.right_lines
            out.append(strip_eol(source[ln]))
        text = "\n".join(out)
        QApplication.clipboard().setText(text)
        return text

    # ---- 键盘 ----
    def keyPressEvent(self, ev) -> None:  # noqa: N802
        sb = self.verticalScrollBar()
        mod = ev.modifiers()
        k = ev.key()
        if k == Qt.Key.Key_F7:
            self.jump_requested.emit(-1 if mod & Qt.KeyboardModifier.ShiftModifier else 1)
            return
        if k == Qt.Key.Key_Down and mod & Qt.KeyboardModifier.AltModifier:
            self.jump_requested.emit(1)
            return
        if k == Qt.Key.Key_Up and mod & Qt.KeyboardModifier.AltModifier:
            self.jump_requested.emit(-1)
            return
        if k == Qt.Key.Key_Down:
            sb.setValue(sb.value() + 1)
            return
        if k == Qt.Key.Key_Up:
            sb.setValue(sb.value() - 1)
            return
        if k == Qt.Key.Key_PageDown:
            sb.setValue(sb.value() + self.visible_rows())
            return
        if k == Qt.Key.Key_PageUp:
            sb.setValue(sb.value() - self.visible_rows())
            return
        if k == Qt.Key.Key_Home:
            sb.setValue(sb.minimum())
            return
        if k == Qt.Key.Key_End:
            sb.setValue(sb.maximum())
            return
        if k == Qt.Key.Key_C and mod & Qt.KeyboardModifier.ControlModifier:
            self.copy_selection()
            return
        super().keyPressEvent(ev)

    # ---- 鼠标 ----
    def mousePressEvent(self, ev) -> None:  # noqa: N802
        if ev.button() == Qt.MouseButton.LeftButton:
            row = self._row_at_y(ev.position().toPoint().y())
            self._sel = (row, row)
            self.viewport().update()

    def mouseMoveEvent(self, ev) -> None:  # noqa: N802
        if self._sel is not None and ev.buttons() & Qt.MouseButton.LeftButton:
            row = self._row_at_y(ev.position().toPoint().y())
            self._sel = (self._sel[0], row)
            self.viewport().update()

    # ---- 绘制(只画视口,spec §5.3 大文件不卡的关键) ----
    def _hunk_kind(self, m: RowMapping) -> str:
        h = self._result.hunks[m.hunk]
        both = (h.a_end - h.a_start) > 0 and (h.b_end - h.b_start) > 0
        if both:
            return "both"
        return "left" if h.a_end > h.a_start else "right"

    def paintEvent(self, ev) -> None:  # noqa: N802
        r = self._result
        p = QPainter(self.viewport())
        p.fillRect(self.viewport().rect(), QColor(self._colors.bg))
        if r is None:
            return
        p.setFont(self._font)
        c = self._colors
        fm = self._metrics
        lh = self._lh
        first = self.first_row
        vis = self.visible_rows() + 1
        total = r.total_rows
        sel = self.selection()
        max_right = 0
        for row in range(first, min(first + vis, total)):
            y = (row - first) * lh
            m = r.mapping[row]
            ln = m.left if self._side == "left" else m.right
            row_bg: QColor | None = None
            if sel is not None and sel[0] <= row <= sel[1]:
                row_bg = QColor(c.sel)
            elif m.hunk >= 0:
                kind = self._hunk_kind(m)
                row_bg = QColor(c.hunk_both if kind == "both"
                                else c.hunk_left if kind == "left" else c.hunk_right)
            if row_bg is not None:
                p.fillRect(0, y, self.viewport().width(), lh, row_bg)
            p.fillRect(0, y, self.GUTTER_W, lh, QColor(c.gutter_bg))
            if ln is not None:
                p.setPen(QColor(c.lineno))
                p.drawText(4, y, self.GUTTER_W - 8, lh,
                           int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
                           str(ln + 1))
            p.setPen(QColor(c.gutter_bg))
            p.drawLine(self.GUTTER_W, y, self.GUTTER_W, y + lh)
            if ln is not None:
                source = r.left_lines if self._side == "left" else r.right_lines
                text = strip_eol(source[ln])
                x = self.GUTTER_W + 6 - self.horizontalScrollBar().value()
                if m.hunk >= 0:
                    ml = r.left_lines[m.left] if m.left is not None else ""
                    mr = r.right_lines[m.right] if m.right is not None else ""
                    spans = self._inline.spans_for(row, ml, mr)
                    side_spans = spans[0] if self._side == "left" else spans[1]
                    if side_spans and self._hunk_kind(m) == "both":
                        inline_c = QColor(c.inline_left if self._side == "left" else c.inline_right)
                        for s in side_spans:
                            sx = int(x + fm.horizontalAdvance(text[:s.start]))
                            w = int(fm.horizontalAdvance(text[s.start:s.end]))
                            p.fillRect(QRect(sx, y, w, lh), inline_c)
                p.setPen(QColor(c.fg))
                p.drawText(QPoint(int(x), y + int(fm.ascent())), text)
                max_right = max(max_right, int(x + fm.horizontalAdvance(text)))
        hsb = self.horizontalScrollBar()
        need = max(0, max_right + 24 - self.viewport().width())
        if need > hsb.maximum():
            hsb.setRange(0, need)
        p.end()


class TextCompareView(QWidget):
    status_message = Signal(str)

    def __init__(self, colors: ViewColors, parent=None) -> None:
        super().__init__(parent)
        self._colors = colors
        self.left = DiffTextView("left", colors, self)
        self.right = DiffTextView("right", colors, self)
        self.gutter = CenterGutter(colors, self)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.left, 1)
        lay.addWidget(self.gutter)
        lay.addWidget(self.right, 1)
        self._syncing = False
        self.left.verticalScrollBar().valueChanged.connect(self._sync_from_left)
        self.right.verticalScrollBar().valueChanged.connect(self._sync_from_right)
        self.left.jump_requested.connect(self.jump_diff)
        self.right.jump_requested.connect(self.jump_diff)
        self.gutter.jump_to.connect(self._scroll_both)

    def set_colors(self, colors: ViewColors) -> None:
        self._colors = colors
        self.left.set_colors(colors)
        self.right.set_colors(colors)
        self.gutter.set_colors(colors)

    def set_font(self, family: str, size: int) -> None:
        self.left.set_font(family, size)
        self.right.set_font(family, size)
        self.gutter.set_line_height(self.left.line_height)

    def set_result(self, result: TextDiffResult | None) -> None:
        self.left.set_result(result)
        self.right.set_result(result)
        self.gutter.set_result(result)
        self.gutter.set_line_height(self.left.line_height)
        self._update_gutter_viewport()

    def _sync_from_left(self, v: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        self.right.verticalScrollBar().setValue(v)
        self._update_gutter_viewport()
        self._syncing = False

    def _sync_from_right(self, v: int) -> None:
        if self._syncing:
            return
        self._syncing = True
        self.left.verticalScrollBar().setValue(v)
        self._update_gutter_viewport()
        self._syncing = False

    def _update_gutter_viewport(self) -> None:
        self.gutter.set_viewport(self.left.first_row, self.left.visible_rows())

    def _scroll_both(self, row: int) -> None:
        self.left.scroll_centered(row)
        self.right.scroll_centered(row)

    def jump_diff(self, direction: int) -> int | None:
        res = self.left.result
        if res is None:
            return None
        cur = self.left.first_row
        view = self.left
        target = view.next_diff_row(cur) if direction > 0 else view.prev_diff_row(cur)
        if target is None:
            self.status_message.emit("没有更多差异块")
            return None
        self._scroll_both(target)
        idx = self.left._hunk_rows.index(target) + 1
        self.status_message.emit(f"差异 {idx}/{len(res.hunks)}")
        return target

    def copy_selection(self) -> str:
        if self.left.selection() is not None:
            return self.left.copy_selection()
        return self.right.copy_selection()
```

- [ ] **Step 5: 运行确认通过**

Run: `python -m pytest tests/gui/test_text_view.py -v`
Expected: 6 passed

- [ ] **Step 6: 全量回归 + Commit**

Run: `python -m pytest`
Expected: 全部通过

```bash
git add src/twinscope/gui/text_view.py src/twinscope/gui/gutter.py tests/gui/test_text_view.py
git commit -m "feat(gui): 自绘只读文本视图+连接带+差异导航"
```

---

### Task 17: 文本装载 + 主窗口全流程集成

**Files:**
- Create: `src/twinscope/app/loader.py`
- Modify: `src/twinscope/gui/main_window.py`(Task 14 版之上)
- Test: `tests/core/test_loader.py`、`tests/gui/test_integration.py`

**Interfaces:**
- Consumes: Task 3 `DiffOptions/FileTooLargeError/BinaryFileError/CancellationToken`;Task 5 `decode_bytes/looks_binary`;Task 8 `compare`;Task 11 `FolderScanner`;Task 12 `Worker`;Task 15 `FolderView`;Task 16 `TextCompareView`
- Produces:
  - `load_text_side(path: str, opt: DiffOptions, token: CancellationToken | None = None) -> tuple[str, str]`:大小护栏(spec §7)→ 二进制探测 → 解码;返回 `(text, encoding)`
  - `MainWindow` 新增(键 `"folder_view"` / `"text_view"` 入 `_pages`):`start_folder_compare()`、`start_text_compare(l=None, r=None)`、`_worker_cleanup()`、`_folder_done(result)`、`_text_task(l, r, opt, token)`、`_text_done(result)`、`_text_failed(msg)`、`_show_error(title, msg)`、`_next_diff()`、`_prev_diff()`、`_run_current_compare()`、`_update_folder_filter()`、`_open_from_folder(l, r)`、`btn_folder_compare`、`btn_text_compare`;工具栏动作 `act_compare`、`act_prev_diff`、`act_next_diff`、过滤勾选 `act_f_same` / `act_f_diff` / `act_f_left` / `act_f_right`(spec §5.1/§5.2);大文件超限弹 `QMessageBox.question`(Yes → 放宽上限继续),二进制弹 `QMessageBox.information`(spec §7)

- [ ] **Step 1: 写失败测试** `tests/core/test_loader.py`

```python
import pytest

from twinscope.app.loader import load_text_side
from twinscope.core.types import BinaryFileError, DiffOptions, FileTooLargeError


def test_loader_too_large(tmp_path):
    f = tmp_path / "f.txt"
    f.write_text("x" * 300, encoding="utf-8")
    with pytest.raises(FileTooLargeError):
        load_text_side(str(f), DiffOptions(max_file_bytes=100))


def test_loader_binary(tmp_path):
    f = tmp_path / "b.bin"
    f.write_bytes(b"\x00\x01binary")
    with pytest.raises(BinaryFileError):
        load_text_side(str(f), DiffOptions())


def test_loader_ok_gbk(tmp_path):
    f = tmp_path / "ok.txt"
    f.write_bytes("中文".encode("gbk"))
    text, enc = load_text_side(str(f), DiffOptions())
    assert text == "中文"
    assert enc.lower().startswith("gb")
```

- [ ] **Step 2: 写失败测试** `tests/gui/test_integration.py`

```python
import time

from PySide6.QtWidgets import QMessageBox

from twinscope.core.types import DiffOptions
from twinscope.gui import main_window as mw


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


def _mk(root, files: dict[str, str]):
    import os

    for rel, content in files.items():
        p = os.path.join(str(root), *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)


def test_folder_compare_flow(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1", "b.txt": "x"})
    _mk(r, {"a.txt": "1", "b.txt": "y"})
    w = mw.MainWindow()
    w.show()
    w.folder_left.setEditText(str(l))
    w.folder_right.setEditText(str(r))
    w.start_folder_compare()
    _wait_until(lambda: w.stack.currentWidget() is w._pages["folder_view"], qapp)
    m = w.folder_view.model()
    assert m.rowCount() == 2


def test_filter_actions(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1", "b.txt": "x"})
    _mk(r, {"a.txt": "1", "b.txt": "y"})
    w = mw.MainWindow()
    w.show()
    w.folder_left.setEditText(str(l))
    w.folder_right.setEditText(str(r))
    w.start_folder_compare()
    _wait_until(lambda: w.stack.currentWidget() is w._pages["folder_view"], qapp)
    w.act_f_same.setChecked(False)  # toggled → _update_folder_filter
    qapp.processEvents()
    m = w.folder_view.model()
    names = [m.data(m.index(row, 0)) for row in range(m.rowCount())]
    assert names == ["b.txt"]


def test_text_compare_flow(qapp, tmp_path):
    l = tmp_path / "a.txt"
    r = tmp_path / "b.txt"
    l.write_text("one\ntwo\n", encoding="utf-8")
    r.write_text("one\n2\n", encoding="utf-8")
    w = mw.MainWindow()
    w.start_text_compare(str(l), str(r))
    _wait_until(lambda: w.stack.currentWidget() is w._pages["text_view"], qapp)
    res = w.text_view.left.result
    assert res is not None
    assert res.diff_lines == 2
    assert not res.identical


def test_drill_down_from_folder(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"d.txt": "hello world\n"})
    _mk(r, {"d.txt": "hello brave world\n"})
    w = mw.MainWindow()
    w.show()
    w.folder_left.setEditText(str(l))
    w.folder_right.setEditText(str(r))
    w.start_folder_compare()
    _wait_until(lambda: w.stack.currentWidget() is w._pages["folder_view"], qapp)
    idx = w.folder_view.model().index_of_relpath("d.txt")
    assert idx.isValid()
    w.folder_view._on_double(idx)
    _wait_until(lambda: w.stack.currentWidget() is w._pages["text_view"], qapp)
    assert w.text_view.left.result is not None


def test_binary_rejected(qapp, tmp_path, monkeypatch):
    shown = {}
    monkeypatch.setattr(
        QMessageBox, "information",
        staticmethod(lambda *a, **k: shown.setdefault("title", a[1])),
    )
    binf = tmp_path / "x.bin"
    binf.write_bytes(b"\x00\x01binary")
    txt = tmp_path / "y.txt"
    txt.write_text("t", encoding="utf-8")
    w = mw.MainWindow()
    w.start_text_compare(str(binf), str(txt))
    _wait_until(lambda: "title" in shown, qapp)
    assert w.stack.currentWidget() is not w._pages["text_view"]


def test_too_large_declined(qapp, tmp_path, monkeypatch):
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No),
    )
    monkeypatch.setattr(mw, "DiffOptions", lambda **kw: DiffOptions(max_file_bytes=100))
    big = tmp_path / "big.txt"
    big.write_text("x" * 300, encoding="utf-8")
    small = tmp_path / "s.txt"
    small.write_text("y", encoding="utf-8")
    w = mw.MainWindow()
    w.start_text_compare(str(big), str(small))
    for _ in range(50):
        qapp.processEvents()
        time.sleep(0.02)
    assert w.stack.currentWidget() is not w._pages["text_view"]
```

- [ ] **Step 3: 运行确认失败**

Run: `python -m pytest tests/core/test_loader.py tests/gui/test_integration.py -v`
Expected: FAIL(`ModuleNotFoundError: twinscope.app.loader` / `AttributeError: ... start_folder_compare`)

- [ ] **Step 4: 实现 loader.py**

```python
"""文本侧装载:大小护栏 → 二进制探测 → 解码(spec §6/§7)。"""
import os

from ..core.text.encoding import decode_bytes, looks_binary
from ..core.types import (
    BinaryFileError,
    CancellationToken,
    DiffOptions,
    FileTooLargeError,
)


def load_text_side(
    path: str,
    opt: DiffOptions,
    token: CancellationToken | None = None,
) -> tuple[str, str]:
    size = os.path.getsize(path)  # 不存在时 OSError 交上层
    if size > opt.max_file_bytes:
        mb = size / (1024 * 1024)
        cap = opt.max_file_bytes / (1024 * 1024)
        raise FileTooLargeError(f"文件 {mb:.1f} MB 超过 {cap:.0f} MB 上限:{path}")
    with open(path, "rb") as f:
        if looks_binary(f.read(8192)):
            raise BinaryFileError(f"疑似二进制文件:{path}")
        if token is not None:
            token.check()
        f.seek(0)
        data = f.read()
    if token is not None:
        token.check()
    dr = decode_bytes(data)
    return dr.text, dr.encoding
```

- [ ] **Step 5: 修改 main_window.py —— 导入区替换为**

```python
from __future__ import annotations

import os
import sys

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.rules.ruleset import BUILT_IN
from ..core.scan.scanner import FolderScanner
from ..core.types import CompareOptions, DiffOptions
from .folder_view import FolderView
from .theme import THEMES, apply_theme, view_colors
from ..app.loader import load_text_side
from ..app.orchestrator import Worker
from ..core.diff.engine import compare
```

- [ ] **Step 6: 修改 main_window.py —— `__init__` 在 `self._build_text_setup()` 之后、`self._build_menus()` 之前插入**

```python
        self._build_view_pages()
        self._wire_drill_down()
```

并新增方法(放在 `_build_text_setup` 之后):

```python
    def _build_view_pages(self) -> None:
        self._colors = view_colors(self._theme)
        folder_page = QWidget()
        fv = QVBoxLayout(folder_page)
        fv.setContentsMargins(0, 0, 0, 0)
        self.folder_view = FolderView(folder_page)
        fv.addWidget(self.folder_view)
        self._add_page("folder_view", folder_page)

        self.text_view = TextCompareView(self._colors)
        self._add_page("text_view", self.text_view)
        self.text_view.status_message.connect(
            lambda m: self.statusBar().showMessage(m)
        )

    def _wire_drill_down(self) -> None:
        self.folder_view.open_text_compare.connect(self._open_from_folder)

    def _open_from_folder(self, l: str, r: str) -> None:
        self.start_text_compare(l, r)
```

同时给 `text_view.py` 的 `TextCompareView` 补充 `status_message` 已在 Task 16 定义——无需改动。`__init__` 中 `self._theme` 初始化保留。

- [ ] **Step 7: 修改 main_window.py —— 两个 setup 页各加比较按钮**

`_build_folder_setup` 中在 `v.addWidget(row_r)` 之后、`back = ...` 之前插入:

```python
        self.btn_folder_compare = QPushButton("比较")
        self.btn_folder_compare.clicked.connect(self.start_folder_compare)
        v.addWidget(self.btn_folder_compare)
```

`_build_text_setup` 中同样位置插入:

```python
        self.btn_text_compare = QPushButton("比较")
        self.btn_text_compare.clicked.connect(self.start_text_compare)
        v.addWidget(self.btn_text_compare)
```

- [ ] **Step 8: 修改 main_window.py —— 工具栏加差异导航(`_build_toolbar` 整体替换)**

```python
    def _build_toolbar(self) -> None:
        tb = self.addToolBar("主工具栏")
        tb.setMovable(False)
        act_home = QAction("新建", self)
        act_home.triggered.connect(lambda: self.goto("home"))
        tb.addAction(act_home)
        self.act_compare = QAction("比较", self)
        self.act_compare.triggered.connect(self._run_current_compare)
        tb.addAction(self.act_compare)
        self.act_prev_diff = QAction("上一个差异", self)
        self.act_prev_diff.triggered.connect(self._prev_diff)
        self.act_next_diff = QAction("下一个差异", self)
        self.act_next_diff.triggered.connect(self._next_diff)
        tb.addAction(self.act_prev_diff)
        tb.addAction(self.act_next_diff)
        tb.addSeparator()
        self.act_f_same = QAction("相同", self)
        self.act_f_diff = QAction("差异", self)
        self.act_f_left = QAction("仅左侧", self)
        self.act_f_right = QAction("仅右侧", self)
        for act in (self.act_f_same, self.act_f_diff, self.act_f_left, self.act_f_right):
            act.setCheckable(True)
            act.setChecked(True)
            act.toggled.connect(lambda _=False: self._update_folder_filter())
            tb.addAction(act)

    def _run_current_compare(self) -> None:
        cur = self.stack.currentWidget()
        if cur is self._pages["folder_setup"]:
            self.start_folder_compare()
        elif cur is self._pages["text_setup"]:
            self.start_text_compare()

    def _update_folder_filter(self) -> None:
        self.folder_view.set_filter(
            self.act_f_same.isChecked(),
            self.act_f_diff.isChecked(),
            self.act_f_left.isChecked(),
            self.act_f_right.isChecked(),
        )

    def _next_diff(self) -> None:
        self.text_view.jump_diff(1)

    def _prev_diff(self) -> None:
        self.text_view.jump_diff(-1)
```

- [ ] **Step 9: 修改 main_window.py —— 追加编排方法(类尾部,`closeEvent` 之前)**

```python
    # ---- 比较编排(spec §6) ----
    def _worker_cleanup(self) -> None:
        w = getattr(self, "_worker", None)
        if w is not None and w.isRunning():
            w.cancel()
            w.wait(2000)
        self._worker = None

    def start_folder_compare(self) -> None:
        l = self.folder_left.currentText().strip()
        r = self.folder_right.currentText().strip()
        if not os.path.isdir(l):
            self.statusBar().showMessage(f"左侧目录不存在:{l}")
            return
        if not os.path.isdir(r):
            self.statusBar().showMessage(f"右侧目录不存在:{r}")
            return
        self._worker_cleanup()
        push_recent("folder", l)
        push_recent("folder", r)
        scanner = FolderScanner()
        opt = CompareOptions()
        rules = BUILT_IN["default"]
        worker = Worker(
            lambda token, progress: scanner.compare(l, r, opt, rules, token, progress)
        )
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(self._folder_done)
        worker.failed.connect(lambda m: self._show_error("文件夹比较失败", m))
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    def _folder_done(self, result) -> None:
        self.folder_view.set_result(result)
        s = result.stats
        self.statusBar().showMessage(
            f"完成:{len(result.rows)} 项(相同 {s.same} / 不同 {s.different}"
            f" / 仅左 {s.left_only} / 仅右 {s.right_only})"
        )
        self.goto("folder_view")

    def start_text_compare(self, l: str | None = None, r: str | None = None) -> None:
        l = l or self.text_left.currentText().strip()
        r = r or self.text_right.currentText().strip()
        if not os.path.isfile(l):
            self.statusBar().showMessage(f"左侧文件不存在:{l}")
            return
        if not os.path.isfile(r):
            self.statusBar().showMessage(f"右侧文件不存在:{r}")
            return
        opt = DiffOptions()
        over = [p for p in (l, r) if os.path.getsize(p) > opt.max_file_bytes]
        if over:
            cap = opt.max_file_bytes // (1024 * 1024)
            ans = QMessageBox.question(
                self, "大文件确认",
                f"{len(over)} 个文件超过 {cap} MB,继续比较吗?",
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
            opt = DiffOptions(max_file_bytes=1 << 62)
        self._worker_cleanup()
        push_recent("text", l)
        push_recent("text", r)
        worker = Worker(lambda token, progress: self._text_task(l, r, opt, token))
        worker.progressed.connect(lambda d, t, m: self.statusBar().showMessage(m))
        worker.done.connect(self._text_done)
        worker.failed.connect(self._text_failed)
        worker.was_cancelled.connect(lambda: self.statusBar().showMessage("已取消"))
        self._worker = worker
        self.statusBar().showMessage("正在比较…")
        worker.start()

    @staticmethod
    def _text_task(l: str, r: str, opt: DiffOptions, token) -> object:
        lt, _ = load_text_side(l, opt, token)
        rt, _ = load_text_side(r, opt, token)
        return compare(lt, rt, BUILT_IN["default"], opt, token)

    def _text_done(self, result) -> None:
        self.text_view.set_result(result)
        if result.identical:
            self.statusBar().showMessage("两个文件相同")
        else:
            self.statusBar().showMessage(
                f"完成:{len(result.hunks)} 个差异块,{result.diff_lines} 行差异"
            )
        self.goto("text_view")

    def _text_failed(self, msg: str) -> None:
        if msg.startswith("疑似二进制文件"):
            QMessageBox.information(
                self, "无法用文本视图比较", msg + "\n(MVP 暂无十六进制视图)"
            )
            self.statusBar().showMessage("二进制文件已跳过")
        else:
            self._show_error("文本比较失败", msg)

    def _show_error(self, title: str, msg: str) -> None:
        QMessageBox.critical(self, title, msg)
        self.statusBar().showMessage(title)
```

注:`_build_view_pages` 依赖的 `view_colors(self._theme)` 在 `__init__` 里 `_set_theme(self._theme, save=False)` 之前执行,`self._theme` 已就绪;`text_view` 的主题跟随用 `self._colors`,切主题时(Task 14 的 `_set_theme` 已调 `apply_theme`)额外补一行可选——MVP 中文本视图配色取启动时的解析值,切换主题后新比较生效。

- [ ] **Step 10: 运行确认通过**

Run: `python -m pytest tests/core/test_loader.py tests/gui/test_integration.py -v`
Expected: 9 passed

- [ ] **Step 11: 全量回归 + Commit**

Run: `python -m pytest`
Expected: 全部通过

```bash
git add src/twinscope/app/loader.py src/twinscope/gui/main_window.py tests/core/test_loader.py tests/gui/test_integration.py
git commit -m "feat(app/gui): 全流程集成(比较编排/大文件确认/二进制提示/下钻)"
```

---

### Task 18: 端到端冒烟 + README + 最终验收

**Files:**
- Test: `tests/gui/test_smoke_e2e.py`
- Create: `README.md`

**Interfaces:**
- Consumes: 前序全部任务的公开接口
- Produces: spec §8 验收路径——`pytest` 全绿;应用入口 `twinscope`(`python -m twinscope.gui.main_window` 亦可)

- [ ] **Step 1: 写端到端冒烟测试**

```python
"""端到端冒烟(offscreen):文件夹比较 → 下钻 → 文本比较 → 差异导航(spec §8)。"""
import os
import time

from twinscope.gui.main_window import MainWindow


def test_e2e_folder_then_text(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    os.makedirs(l)
    os.makedirs(r)
    (l / "same.txt").write_text("s\n", encoding="utf-8")
    (l / "d.txt").write_text("hello world\n", encoding="utf-8")
    (r / "same.txt").write_text("s\n", encoding="utf-8")
    (r / "d.txt").write_text("hello brave world\n", encoding="utf-8")

    w = MainWindow()
    w.show()
    w.folder_left.setEditText(str(l))
    w.folder_right.setEditText(str(r))
    w.start_folder_compare()
    deadline = time.time() + 10
    while time.time() < deadline:
        qapp.processEvents()
        if w.stack.currentWidget() is w._pages["folder_view"]:
            break
        time.sleep(0.02)
    assert w.stack.currentWidget() is w._pages["folder_view"]

    idx = w.folder_view.model().index_of_relpath("d.txt")
    assert idx.isValid()
    w.folder_view._on_double(idx)
    deadline = time.time() + 10
    while time.time() < deadline:
        qapp.processEvents()
        if w.stack.currentWidget() is w._pages["text_view"]:
            break
        time.sleep(0.02)
    assert w.stack.currentWidget() is w._pages["text_view"]

    res = w.text_view.left.result
    assert res is not None and res.diff_lines == 2
    assert w.text_view.jump_diff(1) == res.row_for_hunk(0)
    assert not w.grab().isNull()
```

- [ ] **Step 2: 运行确认通过**

Run: `python -m pytest tests/gui/test_smoke_e2e.py -v`
Expected: 1 passed(如失败,按失败信息回修对应任务代码,勿改测试预期)

- [ ] **Step 3: 写 README.md**

```markdown
# TwinScope 双镜比对(Python 版)

C++ 版 [twin-scope-compare-cpp](../twin-scope-compare-cpp) 的 **PySide6 + Python** 复刻(核心 MVP):
**文件夹比较**(只读浏览 + 双击下钻)与**自绘只读文本比较**(填充行对齐 + 中央连接带 + 行内差异 + 差异导航)。

## 功能一览

| 视图 | 主要能力 |
|---|---|
| **文件夹** | 递归扫描 + 同一/差异/仅左/仅右判定(timestamp/size/binary/content 四种模式);树形浏览与过滤(仅左/仅右/差异/相同);目录聚合染色;双击文件下钻文本比较 |
| **文本** | 自绘只读双视图:填充行对齐 + 中央连接带;整行差异染色 + 词/字符级行内染色;F7/Shift+F7(或 Alt+↓/↑)差异导航;行选择与 Ctrl+C 复制;视口虚拟化渲染,大文件不卡 |
| **工程** | 明/暗主题(跟随系统);内置规则集 default/text/source-code/binary;忽略空白/大小写/空行只影响判定不改原文;最近路径记忆 |

## 架构

```
src/twinscope/core   引擎层(纯 Python 标准库,禁 Qt——依赖 lint 测试强制)
                     扫描 · Myers diff · 填充行映射 · 规则 · 编码 · blake2b 哈希
src/twinscope/app    应用层(QThread worker 编排 / 文本装载护栏)
src/twinscope/gui    界面层(PySide6 Widgets + QAbstractScrollArea 自绘)
tests                单元测试(引擎零 Qt)+ GUI offscreen 冒烟
```

## 环境要求

- Python ≥ 3.11
- 运行时依赖仅:`PySide6 ≥ 6.6`、`charset-normalizer ≥ 3.3`

## 安装与运行

```sh
python -m pip install -e ".[dev]"
python -m twinscope.gui.main_window    # 或安装后直接运行 twinscope
```

## 测试

```sh
python -m pytest                       # 全部测试(引擎无需显示器)
# GUI 冒烟自动运行于 QT_QPA_PLATFORM=offscreen
```

## 注意事项

- **大文件**:文本文件超过 200 MB 会先弹窗确认;扫描与 diff 均在后台线程,可取消。
- **二进制文件**:下钻时文件头探测,提示暂无十六进制视图(扩展点)。
- **规则只影响判定**:切换"忽略空白"等选项不修改任何文件内容。
- **非目标(扩展点)**:同步写操作、Diff3 合并、表格/图片/十六进制视图、会话 `.tsc`、报告导出、英文界面、行内编辑、CLI。

## 与 C++ 版的对应

| Python | C++ |
|---|---|
| `core/diff/myers.py` + `engine.py` | `src/core/diff/DiffEngine.cpp` + `Myers.cpp` |
| `core/scan/scanner.py` | `src/core/scan/FolderScanner.cpp` |
| `core/rules/ruleset.py` | `src/core/rules/RuleSet.cpp` + `GlobMatcher.cpp` |
| `core/text/encoding.py` | `src/core/text/EncodingDetector.cpp`(uchardet → charset-normalizer) |
| `gui/text_view.py` + `gutter.py` | `src/gui/` 自绘文本视图 + `CenterGutter.h` |
| 依赖 lint 测试 | `cmake/DependencyLint.cmake` |

## 许可

仓库暂未附带许可文件;依赖 PySide6(LGPLv3,动态链接)与 charset-normalizer,分发前请补齐许可声明。
```

- [ ] **Step 4: 最终验收(spec §8)**

Run: `python -m pytest -v`
Expected: 全部通过(依赖 lint、引擎单元、GUI 冒烟、端到端)

Run: `python -c "import twinscope.gui.main_window as m; print('entrypoint ok')"`
Expected: `entrypoint ok`

- [ ] **Step 5: Commit**

```bash
git add README.md tests/gui/test_smoke_e2e.py
git commit -m "docs: README 与端到端冒烟(MVP 收尾)"
```

---

## 计划自审记录

- **规格覆盖核对**:spec §3 目录树 → Task 1/3–17 一一对应;§4.1 行压缩/Myers/熔断 → Task 7/8;§4.2 切行/编码 → Task 4/5;§4.3 规则/扫描/判定四模式 → Task 6/10/11;§5.1 主窗口 → Task 14/17;§5.2 文件夹视图 → Task 15;§5.3 自绘文本视图/连接带/滚动联动/键盘 → Task 16;§5.4 主题 → Task 13;§6 数据流/取消 → Task 12/17;§7 错误处理五场景 → Task 5(回退链)/11(单文件错误)/17(路径/大文件/二进制)/8(200 MB 护栏在 Task 17 弹窗确认);§8 测试四条 → 各任务 + Task 18;§9 里程碑 → 任务顺序即里程碑。
- **占位符扫描**:无 TBD/TODO;所有代码步骤含完整代码;"如失败,回修对应任务代码"是验证指引而非未实现项。
- **类型一致性**:`RowMapping(left, right, hunk)`、`compare(left_text, right_text, rules, opt, token)`、`Worker(fn)`、`load_text_side(path, opt, token)`、`FolderScanner.compare(l, r, opt, rules, token, progress)`、`DiffTextView(side, colors)`、`TextCompareView(colors)`、`CenterGutter(colors)` 在定义任务与消费任务间逐一核对一致;`index_of_relpath`/`jump_diff`/`_on_double` 等跨任务引用同名。

