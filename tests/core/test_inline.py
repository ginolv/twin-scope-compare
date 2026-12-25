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
