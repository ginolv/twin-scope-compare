"""QSyntaxHighlighter:Pygments 词法 → 块级前景染色(编辑器视图接入点)。

pygments 只在本模块(及富视图的懒 span 路径)导入;core 保持零三方依赖。
"""
from __future__ import annotations

from pygments import lex
from pygments.lexers import get_lexer_by_name
from pygments.token import (
    Comment,
    Keyword,
    Name,
    Number,
    Operator,
    String,
    Token,
)
from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat

# pygments Token 类别 → 语义配色键(顺序即匹配优先级;列表见 brief Task 2)
_CATEGORY_OF: list[tuple[Token, str]] = [
    (Comment, "comment"), (Keyword, "keyword"), (String, "string"),
    (Number, "number"), (Operator, "operator"), (Name.Function, "definition"),
    (Name.Class, "definition"), (Name.Builtin, "builtin"),
    (Name.Decorator, "decorator"),
]


def lex_spans(text: str, lexer) -> list[tuple[int, int, str]]:
    """单行文本 → [(start, end, 类别)];跨行 token 按块内独立 lex(官方 recipe 惯例)。"""
    spans: list[tuple[int, int, str]] = []
    pos = 0
    for tok, value in lex(text, lexer):
        n = len(value)
        if n == 0:
            continue
        for types, key in _CATEGORY_OF:
            if tok in types:
                spans.append((pos, pos + n, key))
                break
        pos += n
    return spans


class EditorHighlighter(QSyntaxHighlighter):
    def __init__(self, doc, lang: str | None, palette: dict[str, str], enabled: bool = True) -> None:
        super().__init__(doc)
        self._palette = palette
        self._formats: dict[str, QTextCharFormat] = {
            k: self._fmt(c) for k, c in palette.items()
        }
        self._enabled = enabled
        self._lang: str | None = None
        self._lexer = None
        self.set_language(lang)

    @staticmethod
    def _fmt(color: str) -> QTextCharFormat:
        f = QTextCharFormat()
        f.setForeground(QColor(color))
        return f

    def set_language(self, lang: str | None) -> None:
        if lang == self._lang:
            return  # 语言未变不重复 rehighlight
        self._lang = lang
        self._lexer = get_lexer_by_name(lang) if lang else None
        self.rehighlight()

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        self.rehighlight()

    def set_palette(self, palette: dict[str, str]) -> None:
        """换配色(四期 T5 颜色广播):重建前景格式并 rehighlight(语言不变)。"""
        self._palette = palette
        self._formats = {k: self._fmt(c) for k, c in palette.items()}
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        if not self._enabled or self._lexer is None:
            return
        try:
            spans = lex_spans(text, self._lexer)
        except Exception:  # noqa: BLE001 — 词法失败该块不染色并继续
            return
        for s0, s1, key in spans:
            fmt = self._formats.get(key)
            if fmt is not None:
                self.setFormat(s0, s1 - s0, fmt)
