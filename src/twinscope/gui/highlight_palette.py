"""语法高亮配色:pygments Token 类别名 → 前景色(明/暗两套,并入 ViewColors 体系)。"""
from __future__ import annotations

# 键为语义类别(EditorHighlighter 负责 pygments Token→类别映射)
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
