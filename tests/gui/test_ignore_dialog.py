"""忽略样式确认对话框测试(五期):预填回显 + 解析规则(去空白/空行/重复)。"""
from twinscope.gui.ignore_dialog import IgnorePatternDialog


def test_pattern_dialog_prefill_and_parse(qapp):
    dlg = IgnorePatternDialog(["a.log", "b.log"], ["build"])
    assert dlg.ed_files.toPlainText() == "a.log\nb.log"
    assert dlg.ed_dirs.toPlainText() == "build"
    assert dlg.file_patterns() == ["a.log", "b.log"]
    assert dlg.dir_patterns() == ["build"]


def test_pattern_dialog_parse_strips_dedupes_drops_blank(qapp):
    dlg = IgnorePatternDialog(["a.log"], [])
    dlg.ed_files.setPlainText("  x.log \n\na.log\nx.log")
    assert dlg.file_patterns() == ["x.log", "a.log"]  # 去首尾空白、空行、重复
    assert dlg.dir_patterns() == []                   # 空区 → 空样式组
    assert dlg.g_files.title() == "文件样式"
    assert dlg.g_dirs.title() == "目录样式"
