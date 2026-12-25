"""语法高亮语言检测:扩展名 → pygments 短名(零第三方依赖,映射可独立单测)。

Pygments 本体只在 gui 高亮链路使用;core 不得 import(依赖 lint 强制 core 禁 Qt,
本文件亦保持零三方 import 以便映射矩阵离线单测)。
"""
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
