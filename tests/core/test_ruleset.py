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


# ---- Task 4:ignore_eol(去行尾 EOL)矩阵 ----

def test_normalize_eol_strips_trailing_cr():
    """ignore_eol=True:去行尾 \\r/\\r\\n/\\n,使 CRLF 与 LF 文件行内容可判等。"""
    rs = RuleSet(rule_id="eol", ignore_eol=True)
    assert rs.normalize_line("abc\r") == "abc"
    assert rs.normalize_line("abc\r\n") == "abc"
    assert rs.normalize_line("abc\n") == "abc"
    assert rs.normalize_line("abc") == "abc"


def test_normalize_eol_off_keeps_line_endings():
    """ignore_eol=False:行尾差异保留(CRLF 行 ≠ LF 行)。"""
    rs = RuleSet(rule_id="eol-off")
    assert rs.normalize_line("abc\r") == "abc\r"
    assert rs.normalize_line("abc\r\n") == "abc\r\n"
    assert rs.normalize_line("abc\n") == "abc\n"


def test_normalize_eol_combined_with_whitespace_and_case():
    """顺序:eol → whitespace(折叠/删全部)→ case。"""
    rs = RuleSet(rule_id="mix", ignore_eol=True, ignore_whitespace=True, ignore_case=True)
    assert rs.normalize_line(" A \t B \r\n") == "a b"
    rs_all = RuleSet(
        rule_id="mix2", ignore_eol=True, ignore_all_whitespace=True, ignore_case=True
    )
    assert rs_all.normalize_line("A B\r\n") == "ab"


def test_normalize_noop_when_all_off_including_eol():
    """一期不变量:任何归一化开关(含 ignore_eol)未启用 → 完全 no-op。"""
    rs = RuleSet(rule_id="off")
    assert rs.normalize_line("  a  b \r\n") == "  a  b \r\n"
    assert rs.normalize_line("abc\r") == "abc\r"


def test_ignore_eol_field_defaults_false():
    assert RuleSet().ignore_eol is False
    assert BUILT_IN["default"].ignore_eol is False
    assert BUILT_IN["text"].ignore_eol is False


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


def test_default_rule_matches_nested():
    assert BUILT_IN["default"].matches("sub/deep/file.txt")
    assert BUILT_IN["binary"].matches("a/b/data.bin")


def test_source_code_excludes_nested_artifacts():
    rs = BUILT_IN["source-code"]
    assert not rs.matches("build/cache/x.pyc")
    assert not rs.matches("x.pyc")
    assert rs.matches("src/x.py")
    assert rs.matches("deep/nested/x.py")


def test_bare_ruleset_default_crosses_dirs():
    assert RuleSet().matches("sub/x.txt")
