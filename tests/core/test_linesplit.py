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
