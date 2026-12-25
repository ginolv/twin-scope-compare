"""选项对话框(五类/即时预览/持久化/回滚)与工具栏样式切换(FR-14-07 一期子集起)。"""

from PySide6.QtCore import QSettings, Qt

from twinscope.gui import main_window as mw
from twinscope.gui.home import HomeWidget
from twinscope.gui.options_dialog import OPTION_DEFAULTS, OptionsDialog
from twinscope.gui.session import SessionKind, SideSource
from tests.gui.helpers import wait_until

DEFAULTS = {
    "startup/restore_last": False,
    "appearance/mono_font": "Consolas",
    "appearance/font_size": 10,
    "appearance/toolbar_style": "icon",
    "appearance/home_card_opacity": 75,  # 首页卡片背景不透明度(%;100 = 不透)
    "appearance/syntax": True,
    "appearance/fold_threshold": 3,
    "appearance/show_whitespace": False,
    "appearance/show_lineno": True,  # 五期菜单细化:视图菜单专属开关(对话框不收录)
    "appearance/wrap": False,
    "appearance/tab_width": 4,
    "text/ignore_whitespace": False,
    "text/ignore_all_whitespace": False,
    "text/ignore_case": False,
    "text/ignore_blank_lines": False,
    "text/ignore_eol": False,
    "folder/default_mode": "binary",
    "folder/tolerance_sec": 2.0,
    # 四期(Task 3):比较策略/编辑器/文件夹/文件类型 9 新键
    "text/detect_moves": True,
    "text/similar_lines": False,
    "text/inline_granularity": "word",
    "text/show_inline": True,
    "text/tab_inserts_spaces": False,
    "folder/include_subdirs": True,
    "folder/ignore_codepage": False,
    # 五期任务:忽略黑名单(用户级 glob 空格分隔)+ 忽略项显隐开关
    "folder/exclude_globs": "",
    "folder/exclude_dir_globs": "",
    "folder/show_ignored": False,
    "filetypes/image_exts": "*.png *.jpg *.jpeg *.bmp *.gif *.webp *.tif *.tiff",
    "filetypes/binary_exts": "*.bin *.frx",
}


def _fresh_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(
        mw, "_settings",
        lambda: QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat),
    )


def test_option_defaults_match_settings_keys():
    assert OPTION_DEFAULTS == DEFAULTS  # 设置键与默认值冻结(四期 16→25 键,五期 29 键)


def test_dialog_lists_five_categories(qapp):
    dlg = OptionsDialog(DEFAULTS)
    names = [dlg.category_list.item(i).text() for i in range(dlg.category_list.count())]
    assert names == ["启动", "外观", "文本视图", "文件夹视图", "文件类型"]
    assert dlg.stack.count() == 5


def test_dialog_no_preview_at_construction(qapp):
    calls = []
    OptionsDialog(dict(DEFAULTS), on_preview=lambda o: calls.append(o))
    assert calls == []  # 初始化控件值不触发预览


def test_set_option_updates_result_options(qapp):
    dlg = OptionsDialog(dict(DEFAULTS))
    dlg.set_option("text/ignore_case", True)
    assert dlg.result_options()["text/ignore_case"] is True


# ---- Task 4:文本视图页「比较策略」组(三态空白 combo / eol / 空行 / 大小写) ----

def test_ws_mode_mapping_helpers():
    """三态 → 两 bool 纯函数映射:compare→双 False / collapse→ws=True / all→双 True。"""
    from twinscope.gui.options_dialog import bools_to_ws_mode, ws_mode_to_bools

    assert ws_mode_to_bools("compare") == (False, False)
    assert ws_mode_to_bools("collapse") == (True, False)
    assert ws_mode_to_bools("all") == (True, True)
    assert bools_to_ws_mode(False, False) == "compare"
    assert bools_to_ws_mode(True, False) == "collapse"
    assert bools_to_ws_mode(True, True) == "all"
    assert bools_to_ws_mode(False, True) == "all"  # 存量脏数据:all 优先


def test_ws_mode_combo_three_state_writes_two_bools(qapp):
    """combo 切换同步写 text/ignore_whitespace 与 text/ignore_all_whitespace 两键。"""
    dlg = OptionsDialog(dict(DEFAULTS))
    assert dlg.cmb_ws_mode.currentIndex() == 0  # 默认「不忽略」
    dlg.cmb_ws_mode.setCurrentIndex(1)  # 折叠空白
    assert dlg.result_options()["text/ignore_whitespace"] is True
    assert dlg.result_options()["text/ignore_all_whitespace"] is False
    dlg.cmb_ws_mode.setCurrentIndex(2)  # 删除全部空白
    assert dlg.result_options()["text/ignore_whitespace"] is True
    assert dlg.result_options()["text/ignore_all_whitespace"] is True
    dlg.cmb_ws_mode.setCurrentIndex(0)  # 不忽略
    assert dlg.result_options()["text/ignore_whitespace"] is False
    assert dlg.result_options()["text/ignore_all_whitespace"] is False


def test_ws_mode_combo_initial_state_from_snapshot(qapp):
    """构造注入的两 bool 还原 combo 三态(all 优先于 collapse)。"""
    opts_all = dict(DEFAULTS)
    opts_all["text/ignore_whitespace"] = True
    opts_all["text/ignore_all_whitespace"] = True
    assert OptionsDialog(opts_all).cmb_ws_mode.currentIndex() == 2
    opts_collapse = dict(DEFAULTS)
    opts_collapse["text/ignore_whitespace"] = True
    assert OptionsDialog(opts_collapse).cmb_ws_mode.currentIndex() == 1


def test_policy_group_checkboxes_wire_option_keys(qapp):
    """忽略换行符差异 / 忽略空行 checkbox 直接映射新选项键。"""
    dlg = OptionsDialog(dict(DEFAULTS))
    dlg.chk_eol.setChecked(True)
    dlg.chk_blank.setChecked(True)
    assert dlg.result_options()["text/ignore_eol"] is True
    assert dlg.result_options()["text/ignore_blank_lines"] is True
    dlg2 = OptionsDialog(dict(DEFAULTS))
    dlg2.chk_eol.setChecked(True)
    dlg2.chk_eol.setChecked(False)
    assert dlg2.result_options()["text/ignore_eol"] is False


# ---- 四期 Task 3:键面一次扩齐(比较策略追加/编辑器组/文件夹追加/文件类型页) ----

def test_strategy_group_moves_and_similar_defaults(qapp):
    """比较策略组追加两键:检测移动的区块(默认勾)/匹配相似行的行(默认不勾)。"""
    dlg = OptionsDialog(dict(DEFAULTS))
    assert dlg.chk_detect_moves.isChecked() is True
    assert dlg.chk_similar.isChecked() is False


def test_strategy_group_moves_and_similar_wire_keys(qapp):
    dlg = OptionsDialog(dict(DEFAULTS))
    dlg.chk_detect_moves.setChecked(False)
    dlg.chk_similar.setChecked(True)
    assert dlg.result_options()["text/detect_moves"] is False
    assert dlg.result_options()["text/similar_lines"] is True
    dlg.chk_similar.setChecked(False)
    assert dlg.result_options()["text/similar_lines"] is False


def test_strategy_group_new_keys_init_from_snapshot(qapp):
    opts = dict(DEFAULTS)
    opts["text/detect_moves"] = False
    opts["text/similar_lines"] = True
    dlg = OptionsDialog(opts)
    assert dlg.chk_detect_moves.isChecked() is False
    assert dlg.chk_similar.isChecked() is True


def test_editor_group_controls_and_defaults(qapp):
    """编辑器组:行内差异粒度 radio(词级默认)+ 显示行内差异(勾)+ Tab 空格(不勾)。"""
    dlg = OptionsDialog(dict(DEFAULTS))
    assert dlg.rb_word.isChecked() is True
    assert dlg.rb_char.isChecked() is False
    assert dlg.chk_show_inline.isChecked() is True
    assert dlg.chk_tab_spaces.isChecked() is False
    assert dlg.result_options()["text/inline_granularity"] == "word"


def test_granularity_radio_mutually_exclusive(qapp):
    """词级/字符级 radio 互斥:选中一方另一方自动弹起,且键值跟随。"""
    dlg = OptionsDialog(dict(DEFAULTS))
    dlg.rb_char.setChecked(True)
    assert dlg.rb_word.isChecked() is False
    assert dlg.result_options()["text/inline_granularity"] == "char"
    dlg.rb_word.setChecked(True)
    assert dlg.rb_char.isChecked() is False
    assert dlg.result_options()["text/inline_granularity"] == "word"


def test_editor_group_checkbox_wire_keys(qapp):
    dlg = OptionsDialog(dict(DEFAULTS))
    dlg.chk_show_inline.setChecked(False)
    dlg.chk_tab_spaces.setChecked(True)
    assert dlg.result_options()["text/show_inline"] is False
    assert dlg.result_options()["text/tab_inserts_spaces"] is True


def test_folder_page_include_subdirs_and_codepage(qapp):
    """文件夹视图页追加:包含子目录(默认勾)/忽略代码页差异(默认不勾)。

    代码页容忍 tooltip 附注 T2 审查披露盲区文案(仅内容模式;UTF-16 与二进制不适用)。
    """
    dlg = OptionsDialog(dict(DEFAULTS))
    assert dlg.chk_subdirs.isChecked() is True
    assert dlg.chk_codepage.isChecked() is False
    assert "仅内容模式" in dlg.chk_codepage.toolTip()
    assert "UTF-16" in dlg.chk_codepage.toolTip()
    dlg.chk_subdirs.setChecked(False)
    dlg.chk_codepage.setChecked(True)
    assert dlg.result_options()["folder/include_subdirs"] is False
    assert dlg.result_options()["folder/ignore_codepage"] is True


# ---- 五期任务:忽略黑名单(用户级 glob 两键 + 显隐开关,均为即时广播面) ----
# 五期优化:两键 UI 由空格分隔文本框改为列表控件逐条管理(GlobListEdit CRUD)

def test_folder_page_exclude_globs_roundtrip(qapp):
    """忽略黑名单两列表:构造注入回填 + CRUD 写回往返 + 显隐开关默认不勾。"""
    opts = dict(DEFAULTS)
    opts["folder/exclude_globs"] = "*.log build"
    opts["folder/exclude_dir_globs"] = "vendor"
    dlg = OptionsDialog(opts)
    assert dlg.lst_exclude_globs.values() == ["*.log", "build"]
    assert dlg.lst_exclude_dir_globs.values() == ["vendor"]
    assert dlg.chk_show_ignored.isChecked() is False
    dlg.lst_exclude_globs.ed_new.setText("*.tmp")
    dlg.lst_exclude_globs._add()
    dlg.lst_exclude_dir_globs.ed_new.setText("target")
    dlg.lst_exclude_dir_globs._add()
    dlg.chk_show_ignored.setChecked(True)
    assert dlg.result_options()["folder/exclude_globs"] == "*.log build *.tmp"
    assert dlg.result_options()["folder/exclude_dir_globs"] == "vendor target"
    assert dlg.result_options()["folder/show_ignored"] is True


def test_folder_page_exclude_keys_emit_preview(qapp):
    """三新键属即时广播面(增/删/改任意变更即时更新会话规则;开关即时渲染)。"""
    calls = []
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=lambda o: calls.append(o))
    dlg.lst_exclude_globs.ed_new.setText("*.log")
    dlg.lst_exclude_globs._add()
    assert calls and calls[-1]["folder/exclude_globs"] == "*.log"
    dlg.lst_exclude_dir_globs.ed_new.setText("build")
    dlg.lst_exclude_dir_globs._add()
    assert calls[-1]["folder/exclude_dir_globs"] == "build"
    dlg.lst_exclude_globs.lst.item(0).setText("*.tmp")  # 双击内联改名同面
    assert calls[-1]["folder/exclude_globs"] == "*.tmp"
    dlg.lst_exclude_globs.lst.item(0).setSelected(True)
    dlg.lst_exclude_globs._remove_selected()
    assert calls[-1]["folder/exclude_globs"] == ""
    dlg.chk_show_ignored.setChecked(True)
    assert calls[-1]["folder/show_ignored"] is True


def test_folder_globs_list_crud_rules(qapp):
    """列表管理规则:空白/重复添加忽略且不误发预览;无选中删除零变更。"""
    calls = []
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=lambda o: calls.append(o))
    g = dlg.lst_exclude_globs
    g.ed_new.setText("  ")  # 空白
    g._add()
    assert g.values() == [] and calls == []
    g.ed_new.setText("*.log")
    g._add()
    g.ed_new.setText("*.log")  # 重复
    g._add()
    assert g.values() == ["*.log"]
    assert len([c for c in calls if "folder/exclude_globs" in c]) == 1
    g.lst.clearSelection()
    g._remove_selected()  # 无选中零变更
    assert g.values() == ["*.log"]
    assert g.ed_new.text() == ""  # 输入行添加后清空(含重复路径)


def test_folder_exclude_keys_persist_and_roundtrip(qapp, tmp_path, monkeypatch):
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    for attr, pats in (("lst_exclude_globs", ("*.log", "*.tmp")),
                       ("lst_exclude_dir_globs", ("build", "vendor"))):
        for p in pats:
            wdg = getattr(dlg, attr)
            wdg.ed_new.setText(p)
            wdg._add()
    dlg.chk_show_ignored.setChecked(True)
    dlg.accept()
    opts = mw.load_options()
    assert opts["folder/exclude_globs"] == "*.log *.tmp"
    assert opts["folder/exclude_dir_globs"] == "build vendor"
    assert opts["folder/show_ignored"] is True
    dlg2 = OptionsDialog(mw.load_options(), on_preview=w._apply_options)
    assert dlg2.lst_exclude_globs.values() == ["*.log", "*.tmp"]
    assert dlg2.lst_exclude_dir_globs.values() == ["build", "vendor"]
    assert dlg2.chk_show_ignored.isChecked() is True


def test_folder_rules_merges_user_excludes(qapp, tmp_path, monkeypatch):
    """_folder_rules:BUILT_IN 默认 + 用户级 glob 合成;键为空时与默认完全一致。"""
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    base = w._folder_rules()
    assert base.exclude_globs == () and base.exclude_dir_globs == ()
    assert base.rule_id == "default"
    mw._settings().setValue("folder/exclude_globs", "*.log *.tmp")
    mw._settings().setValue("folder/exclude_dir_globs", "build")
    rules = w._folder_rules(mw.load_options())
    assert rules.exclude_globs == ("*.log", "*.tmp")
    assert rules.exclude_dir_globs == ("build",)


def test_new_folder_session_snapshots_user_rules(qapp, tmp_path, monkeypatch):
    """新文件夹会话创建时快照用户级黑名单;F5 重扫沿用会话 rules 快照。"""
    _fresh_settings(tmp_path, monkeypatch)
    mw._settings().setValue("folder/exclude_globs", "*.log")
    captured = []
    real_compare = mw.FolderScanner.compare

    def spy(self, lp, rp, opt, rules, token, progress, **kw):
        captured.append(rules)
        return real_compare(self, lp, rp, opt, rules, token, progress, **kw)

    monkeypatch.setattr(mw.FolderScanner, "compare", spy)
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    lp.mkdir()
    rp.mkdir()
    w = mw.MainWindow()
    w._create_folder_session(str(lp), str(rp))
    wait_until(lambda: len(captured) >= 1, qapp)
    assert captured[0].exclude_globs == ("*.log",)
    assert captured[0] is w._sessions[0].rules

    mw._settings().setValue("folder/exclude_globs", "")  # 改默认值不影响既有会话
    w._sessions[0].reload("both")
    wait_until(lambda: len(captured) >= 2, qapp)
    assert captured[1].exclude_globs == ("*.log",)  # F5 沿用


def test_apply_options_updates_folder_session_rules(qapp, tmp_path, monkeypatch):
    """选项预览即时更新活动会话 rules(不自动重扫);回滚恢复。"""
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    lp.mkdir()
    rp.mkdir()
    w._create_folder_session(str(lp), str(rp))
    session = w._sessions[0]
    assert session.rules.exclude_globs == ()
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg.lst_exclude_globs.ed_new.setText("*.log")
    dlg.lst_exclude_globs._add()
    assert session.rules.exclude_globs == ("*.log",)  # 预览即更新
    dlg.reject()
    assert session.rules.exclude_globs == ()  # 回滚恢复


def test_filetypes_page_roundtrip(qapp):
    """文件类型页:两个 QLineEdit(glob 空格分隔)构造注入 + 编辑写回往返。"""
    opts = dict(DEFAULTS)
    opts["filetypes/image_exts"] = "*.png *.svg"
    opts["filetypes/binary_exts"] = "*.bin"
    dlg = OptionsDialog(opts)
    assert dlg.ed_image_exts.text() == "*.png *.svg"
    assert dlg.ed_binary_exts.text() == "*.bin"
    dlg.ed_image_exts.setText("*.png *.gif")
    dlg.ed_binary_exts.setText("*.exe *.dll")
    assert dlg.result_options()["filetypes/image_exts"] == "*.png *.gif"
    assert dlg.result_options()["filetypes/binary_exts"] == "*.exe *.dll"


def test_phase4_new_keys_no_preview_emit(qapp):
    """零广播不变量(T7 修订):四期新键中会话快照面六键控件变更不触发即时预览。

    T7 接线后粒度/行内显示开关/Tab 空格三键属即时广播面,移出本面
    (见 test_phase4_broadcast_keys_emit_preview);其余六键仅影响新建会话。
    """
    calls = []
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=lambda o: calls.append(o))
    dlg.chk_detect_moves.setChecked(False)
    dlg.chk_similar.setChecked(True)
    dlg.chk_subdirs.setChecked(False)
    dlg.chk_codepage.setChecked(True)
    dlg.ed_image_exts.setText("*.x")
    dlg.ed_binary_exts.setText("*.y")
    assert calls == []


def test_phase4_broadcast_keys_emit_preview(qapp):
    """T7 即时广播面:粒度 radio / 行内显示开关 / Tab 空格控件变更即时预览。"""
    calls = []
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=lambda o: calls.append(o))
    dlg.rb_char.setChecked(True)
    assert calls and calls[-1]["text/inline_granularity"] == "char"
    dlg.chk_show_inline.setChecked(False)
    assert calls[-1]["text/show_inline"] is False
    dlg.chk_tab_spaces.setChecked(True)
    assert calls[-1]["text/tab_inserts_spaces"] is True


def test_phase4_new_keys_persist_and_load_roundtrip(qapp, tmp_path, monkeypatch):
    """四期新键 OK 持久化 → load_options 读回类型还原(QSettings 存串,bool 需转换)。"""
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg.chk_detect_moves.setChecked(False)
    dlg.chk_similar.setChecked(True)
    dlg.rb_char.setChecked(True)
    dlg.chk_show_inline.setChecked(False)
    dlg.chk_tab_spaces.setChecked(True)
    dlg.chk_subdirs.setChecked(False)
    dlg.chk_codepage.setChecked(True)
    dlg.ed_image_exts.setText("*.png *.svg")
    dlg.ed_binary_exts.setText("*.bin *.frx *.pak")
    dlg.accept()
    opts = mw.load_options()
    assert opts["text/detect_moves"] is False
    assert opts["text/similar_lines"] is True
    assert opts["text/inline_granularity"] == "char"
    assert opts["text/show_inline"] is False
    assert opts["text/tab_inserts_spaces"] is True
    assert opts["folder/include_subdirs"] is False
    assert opts["folder/ignore_codepage"] is True
    assert opts["filetypes/image_exts"] == "*.png *.svg"
    assert opts["filetypes/binary_exts"] == "*.bin *.frx *.pak"
    dlg2 = OptionsDialog(mw.load_options(), on_preview=w._apply_options)
    assert dlg2.rb_char.isChecked() is True  # 重开对话框还原控件态


def test_session_rules_wires_all_five_policy_keys(qapp):
    """_session_rules 五键接线(monkeypatched options → RuleSet 字段)。"""
    s = mw._settings()
    for k in ("text/ignore_whitespace", "text/ignore_all_whitespace",
              "text/ignore_case", "text/ignore_blank_lines", "text/ignore_eol"):
        s.setValue(k, True)
    w = mw.MainWindow()
    rules = w._session_rules()
    assert rules.rule_id == "session-default"
    assert rules.ignore_whitespace is True
    assert rules.ignore_all_whitespace is True
    assert rules.ignore_case is True
    assert rules.ignore_blank_lines is True
    assert rules.ignore_eol is True


def test_new_text_session_ignore_eol_option(qapp, tmp_path):
    """端到端:ignore_eol=True 的选项默认值 → CRLF 文件 vs LF 文件判等。"""
    mw._settings().setValue("text/ignore_eol", True)
    w = mw.MainWindow()
    a = tmp_path / "a.txt"
    a.write_bytes(b"alpha\r\nbeta\r\n")
    b = tmp_path / "b.txt"
    b.write_bytes(b"alpha\nbeta\n")
    w._create_text_session(SideSource.file(str(a)), SideSource.file(str(b)),
                           kind=SessionKind.TEXT)
    wait_until(lambda: w._sessions[0].text_view.left.result is not None, qapp)
    assert w._sessions[0].text_view.left.result.identical


def test_instant_preview_applies_toolbar_style(qapp):
    w = mw.MainWindow()
    w.show()
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg.set_option("appearance/toolbar_style", "text")
    assert w.toolBarArea(w._toolbar) is not None  # 工具栏仍存在
    btn = w._toolbar.actions()[0]
    assert btn is not None
    assert w._toolbar.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextOnly


def test_instant_preview_applies_theme_and_font(qapp):
    w = mw.MainWindow()
    opts = dict(DEFAULTS)
    opts["appearance/theme"] = "light"
    dlg = OptionsDialog(opts, on_preview=w._apply_options)
    dlg.set_option("appearance/theme", "dark")
    assert w._theme == "dark"  # 主题即时预览
    dlg.set_option("appearance/font_size", 18)
    assert w.home.btn_folder_card.font().pointSize() == 18  # 字体即时广播


def test_ok_persists_and_cancel_rolls_back(qapp, tmp_path, monkeypatch):
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    dlg = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg.set_option("appearance/font_size", 14)
    dlg.accept()
    assert mw.load_options()["appearance/font_size"] == 14
    dlg2 = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg2.set_option("appearance/font_size", 20)
    dlg2.reject()
    assert mw.load_options()["appearance/font_size"] == 14  # 取消不落盘


def test_ok_persists_theme_key(qapp, tmp_path, monkeypatch):
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    opts = dict(DEFAULTS)
    opts["appearance/theme"] = "light"
    dlg = OptionsDialog(opts, on_preview=w._apply_options)
    dlg.set_option("appearance/theme", "dark")
    dlg.accept()
    assert mw._settings().value("theme") == "dark"  # 主题沿用既有 "theme" 键


def test_new_text_session_uses_option_defaults(qapp, tmp_path, monkeypatch):
    _fresh_settings(tmp_path, monkeypatch)
    for k, v in DEFAULTS.items():
        mw._settings().setValue(k, v)
    mw._settings().setValue("text/ignore_case", True)
    w = mw.MainWindow()
    f = tmp_path / "a.txt"
    f.write_text("Hello\n", encoding="utf-8")
    g = tmp_path / "b.txt"
    g.write_text("hello\n", encoding="utf-8")
    w._create_text_session(SideSource.file(str(f)), SideSource.file(str(g)), kind=SessionKind.TEXT)
    wait_until(lambda: w._sessions[0].text_view.left.result is not None, qapp)
    assert w._sessions[0].text_view.left.result.identical  # ignore_case=True 生效


def test_new_folder_session_uses_option_defaults(qapp, tmp_path, monkeypatch):
    from twinscope.core.types import CompareMode

    _fresh_settings(tmp_path, monkeypatch)
    mw._settings().setValue("folder/default_mode", "content")
    mw._settings().setValue("folder/tolerance_sec", 5.0)
    captured = {}
    real_compare = mw.FolderScanner.compare

    def spy(self, lp, rp, opt, rules, token, progress, **kw):
        captured["opt"] = opt
        return real_compare(self, lp, rp, opt, rules, token, progress, **kw)

    monkeypatch.setattr(mw.FolderScanner, "compare", spy)
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    lp.mkdir()
    rp.mkdir()
    w = mw.MainWindow()
    w._create_folder_session(str(lp), str(rp))
    wait_until(lambda: "opt" in captured, qapp)
    assert captured["opt"].mode is CompareMode.CONTENT
    assert captured["opt"].tolerance_sec == 5.0


def test_folder_rescan_keeps_creation_options(qapp, tmp_path, monkeypatch):
    """既有会话 F5 重扫沿用创建时的比较选项;改选项默认值只影响之后新建的会话。

    回归场景:CONTENT 模式扫描大目录 → 用户把「默认比较模式」改为 binary →
    F5 重扫不得静默按 binary(大小+64KiB 哈希)重判而误报「相同」。
    """
    from twinscope.core.types import CompareMode

    _fresh_settings(tmp_path, monkeypatch)
    mw._settings().setValue("folder/default_mode", "content")
    mw._settings().setValue("folder/tolerance_sec", 5.0)
    captured = []
    real_compare = mw.FolderScanner.compare

    def spy(self, lp, rp, opt, rules, token, progress, **kw):
        captured.append(opt)
        return real_compare(self, lp, rp, opt, rules, token, progress, **kw)

    monkeypatch.setattr(mw.FolderScanner, "compare", spy)
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    lp.mkdir()
    rp.mkdir()
    w = mw.MainWindow()
    w._create_folder_session(str(lp), str(rp))
    wait_until(lambda: len(captured) >= 1, qapp)
    assert captured[0].mode is CompareMode.CONTENT  # 首扫取当时的默认值

    # 用户改选项默认值(content → binary)→ 既有会话 F5 重扫不得静默漂移
    mw._settings().setValue("folder/default_mode", "binary")
    mw._settings().setValue("folder/tolerance_sec", 9.0)
    w._sessions[0].reload("both")  # F5 路径:reload → rerunRequested → _start_folder_scan
    wait_until(lambda: len(captured) >= 2, qapp)
    assert captured[1].mode is CompareMode.CONTENT  # 沿用创建时钉住的选项
    assert captured[1].tolerance_sec == 5.0
    assert captured[1] is w._sessions[0].opt  # 会话持有创建时的选项对象

    # 新会话按改后的默认值创建(预期语义:默认值只影响新会话)
    w._create_folder_session(str(lp), str(rp))
    wait_until(lambda: len(captured) >= 3, qapp)
    assert captured[2].mode is CompareMode.BINARY
    assert captured[2].tolerance_sec == 9.0


def test_broadcast_font_updates_home_and_sessions(qapp, tmp_path):
    w = mw.MainWindow()
    f = tmp_path / "a.txt"
    f.write_text("x\n", encoding="utf-8")
    g = tmp_path / "b.txt"
    g.write_text("y\n", encoding="utf-8")
    w._create_text_session(SideSource.file(str(f)), SideSource.file(str(g)), kind=SessionKind.TEXT)
    wait_until(lambda: w._sessions[0].text_view.left.result is not None, qapp)
    w._broadcast_font("Consolas", 16)
    assert w.home.btn_folder_card.font().pointSize() == 16
    assert w._sessions[0].text_view.left._font.pointSize() == 16  # 会话视图同步


def test_view_menu_toolbar_style_switcher(qapp, tmp_path, monkeypatch):
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    w._toolbar_style_actions["text"].trigger()
    assert w._toolbar.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextOnly
    assert w._toolbar_style_actions["text"].isChecked()
    assert not w._toolbar_style_actions["icon"].isChecked()
    assert mw.load_options()["appearance/toolbar_style"] == "text"  # 快捷切换也持久化


def test_fold_threshold_spin_and_persist(qapp, tmp_path, monkeypatch):
    """Task 5:外观页折叠阈值 spin(2–20),构造注入/控件变更/OK 持久化/取消回滚。"""
    _fresh_settings(tmp_path, monkeypatch)
    w = mw.MainWindow()
    opts = dict(DEFAULTS)
    opts["appearance/fold_threshold"] = 5
    dlg = OptionsDialog(opts, on_preview=w._apply_options)
    assert dlg.spin_fold_threshold.minimum() == 2
    assert dlg.spin_fold_threshold.maximum() == 20
    assert dlg.spin_fold_threshold.value() == 5
    dlg.spin_fold_threshold.setValue(9)  # 控件变更 → 即时预览
    assert dlg.result_options()["appearance/fold_threshold"] == 9
    dlg.accept()
    assert mw.load_options()["appearance/fold_threshold"] == 9  # OK 持久化
    dlg2 = OptionsDialog(dict(DEFAULTS), on_preview=w._apply_options)
    dlg2.spin_fold_threshold.setValue(4)
    dlg2.reject()
    assert mw.load_options()["appearance/fold_threshold"] == 9  # 取消不落盘


def test_home_card_font_not_frozen_by_stylesheet(qapp):
    """Ledger(Task 1 评审遗留):卡片样式表 font-size 不得覆盖广播字体。"""
    home = HomeWidget()
    card = home.btn_folder_card
    assert "font-size" not in card.styleSheet().lower()
    home.set_font("Consolas", 20)
    assert card.font().family() == "Consolas"
    assert card.font().pointSize() == 20  # 随选项字号缩放
