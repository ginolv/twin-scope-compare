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
