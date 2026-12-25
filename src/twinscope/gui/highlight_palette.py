"""语法高亮配色:pygments Token 类别名 → 前景色(明/暗 + 具名主题,并入 ViewColors 体系)。"""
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

# 具名主题(参照 VSCode 内置主题 tokenColors 移植;键集与 theme.THEMES 对齐,测试钉死)
_NAMED: dict[str, dict[str, str]] = {
    "solarized-light": {
        "keyword": "#859900", "string": "#2AA198", "comment": "#93A1A1",
        "number": "#D33682", "name": "#657B83", "operator": "#657B83",
        "builtin": "#268BD2", "decorator": "#CB4B16", "definition": "#268BD2",
    },
    "solarized-dark": {
        "keyword": "#859900", "string": "#2AA198", "comment": "#586E75",
        "number": "#D33682", "name": "#839496", "operator": "#839496",
        "builtin": "#268BD2", "decorator": "#CB4B16", "definition": "#268BD2",
    },
    "tomorrow-night-blue": {
        "keyword": "#EBBBFF", "string": "#D1F1A9", "comment": "#7285B7",
        "number": "#FFC58F", "name": "#FFFFFF", "operator": "#99FFFF",
        "builtin": "#BBDAFF", "decorator": "#FFEEAD", "definition": "#BBDAFF",
    },
    "monokai": {
        "keyword": "#F92672", "string": "#E6DB74", "comment": "#88846f",
        "number": "#AE81FF", "name": "#F8F8F2", "operator": "#F8F8F2",
        "builtin": "#66D9EF", "decorator": "#FD971F", "definition": "#A6E22E",
    },
    "kimbie-dark": {
        "keyword": "#98676a", "string": "#889b4a", "comment": "#a57a4c",
        "number": "#f79a32", "name": "#d3af86", "operator": "#d3af86",
        "builtin": "#8ab1b0", "decorator": "#f06431", "definition": "#8ab1b0",
    },
    "quietlight": {
        "keyword": "#4B69C6", "string": "#448C27", "comment": "#AAAAAA",
        "number": "#9C5D27", "name": "#333333", "operator": "#777777",
        "builtin": "#AA3731", "decorator": "#7A3E9D", "definition": "#AA3731",
    },
    "abyss": {
        "keyword": "#225588", "string": "#22aa44", "comment": "#384887",
        "number": "#f280d0", "name": "#6688cc", "operator": "#6688cc",
        "builtin": "#9966b8", "decorator": "#ddbb88", "definition": "#ddbb88",
    },
    "monokai-dimmed": {
        "keyword": "#9872A2", "string": "#9AA83A", "comment": "#9A9B99",
        "number": "#6089B4", "name": "#C5C8C6", "operator": "#C5C8C6",
        "builtin": "#9872A2", "decorator": "#C7444A", "definition": "#CE6700",
    },
    "red": {
        "keyword": "#f12727", "string": "#cd8d8d", "comment": "#e7c0c0",
        "number": "#994646", "name": "#F8F8F8", "operator": "#F8F8F8",
        "builtin": "#ffb454", "decorator": "#fec758", "definition": "#fec758",
    },
}


def highlight_palette(resolved: str) -> dict[str, str]:
    named = _NAMED.get(resolved)
    if named is not None:
        return dict(named)
    return dict(_DARK if resolved == "dark" else _LIGHT)
