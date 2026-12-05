"""表格比较入口接线:四卡/新建菜单 → setup → TABLE 会话 → worker → 结果;F5;动作矩阵。"""
import time

from PySide6.QtWidgets import QDialog

from twinscope.gui import main_window as mw
from twinscope.gui.home import CARDS, HomeWidget
from twinscope.gui.session import SessionKind, TableSession
from twinscope.gui.setup_dialogs import TableSetupDialog


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


def _two_csv(tmp_path, l_text="id,v\n1,a\n", r_text="id,v\n1,b\n"):
    l = tmp_path / "l.csv"
    l.write_text(l_text, encoding="utf-8")
    r = tmp_path / "r.csv"
    r.write_text(r_text, encoding="utf-8")
    return str(l), str(r)


def _stub_dialog(monkeypatch, l, r, code=QDialog.DialogCode.Accepted,
                 delimiter=",", mode="row", key_col=0):
    class _StubDlg:
        DialogCode = QDialog.DialogCode

        def __init__(self, parent=None) -> None:
            self.left_path = l
            self.right_path = r
            self.delimiter = delimiter
            self.mode = mode
            self.key_col = key_col

        def exec(self):
            return code

    monkeypatch.setattr(mw, "TableSetupDialog", _StubDlg)
    return _StubDlg


def _make_session(qapp, tmp_path, monkeypatch, **kw):
    l, r = _two_csv(tmp_path, **kw)
    _stub_dialog(monkeypatch, l, r)
    w = mw.MainWindow()
    w._on_card("table")
    assert len(w._sessions) == 1
    return w, w._sessions[0]


# ---- 入口:四卡 / 菜单 ----

def test_cards_include_table_as_fourth(qapp):
    assert len(CARDS) == 4
    assert ("table", "表格比较", "CSV/TSV 双表逐单元格对比") in CARDS
    assert CARDS[3][0] == "table"
    home = HomeWidget()
    assert home._cards["table"].toolTip() == "CSV/TSV 双表逐单元格对比"


def test_menu_contains_table_entry(qapp):
    w = mw.MainWindow()
    m_file = w.menuBar().actions()[0].menu()  # 文件(&F)
    m_new = m_file.actions()[0].menu()  # 新建会话
    labels = [act.text() for act in m_new.actions()]
    assert "表格比较" in labels


def test_card_click_creates_table_session_and_completes(qapp, tmp_path, monkeypatch):
    l, r = _two_csv(tmp_path)
    _stub_dialog(monkeypatch, l, r)
    w = mw.MainWindow()
    w.home._cards["table"].click()
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert isinstance(s, TableSession)
    assert s.kind is SessionKind.TABLE
    assert s.title.startswith("表格比较")
    assert s.params["l"] == l and s.params["r"] == r
    assert s.params["delimiter"] == "," and s.params["mode"] == "row"
    _wait_until(lambda: s.table_view.model_left.rowCount() == 2, qapp)
    assert s.table_view.stats_text == "相同 1 · 新增 0 · 删除 0 · 变更 1 行 / 1 单元格"


def test_menu_entry_creates_table_session(qapp, tmp_path, monkeypatch):
    l, r = _two_csv(tmp_path)
    _stub_dialog(monkeypatch, l, r)
    w = mw.MainWindow()
    m_file = w.menuBar().actions()[0].menu()
    m_new = m_file.actions()[0].menu()
    act = next(x for x in m_new.actions() if x.text() == "表格比较")
    act.trigger()
    assert len(w._sessions) == 1
    assert w._sessions[0].kind is SessionKind.TABLE
    _wait_until(lambda: w._sessions[0].table_view.model_left.rowCount() == 2, qapp)


def test_key_mode_params_reach_session(qapp, tmp_path, monkeypatch):
    l, r = _two_csv(tmp_path)
    _stub_dialog(monkeypatch, l, r, delimiter=";", mode="key", key_col=0)
    w = mw.MainWindow()
    w._on_card("table")
    s = w._sessions[0]
    assert s.params["delimiter"] == ";" and s.params["mode"] == "key"
    _wait_until(lambda: s.table_view.model_left.rowCount() > 0, qapp)


def test_card_cancel_creates_no_session(qapp, tmp_path, monkeypatch):
    l, r = _two_csv(tmp_path)
    _stub_dialog(monkeypatch, l, r, code=QDialog.DialogCode.Rejected)
    w = mw.MainWindow()
    w._on_card("table")
    assert w._sessions == []


def test_create_table_missing_file_status_no_session(qapp, tmp_path):
    l, _r = _two_csv(tmp_path)
    w = mw.MainWindow()
    w._create_table_session({"l": l, "r": str(tmp_path / "ghost.csv"),
                             "delimiter": ",", "mode": "row", "key_col": 0})
    assert w._sessions == []
    assert "文件不存在" in w.statusBar().currentMessage()


def test_worker_failure_surfaces_error(qapp, tmp_path, monkeypatch):
    l, r = _two_csv(tmp_path)
    _stub_dialog(monkeypatch, l, r)
    w = mw.MainWindow()
    w._on_card("table")
    s = w._sessions[0]
    _wait_until(lambda: s.table_view.model_left.rowCount() == 2, qapp)
    shown = []
    monkeypatch.setattr(mw.QMessageBox, "critical", staticmethod(lambda *a: shown.append(a)))
    (tmp_path / "r.csv").unlink()  # 重载时文件已消失 → worker 失败
    w._reload_current("both")
    _wait_until(lambda: shown, qapp)
    assert s in w._sessions  # 会话保留,未崩溃


# ---- F5 重载 ----

def test_f5_reload_rereads_both_sides(qapp, tmp_path, monkeypatch):
    l, r = _two_csv(tmp_path)
    _stub_dialog(monkeypatch, l, r)
    w = mw.MainWindow()
    w._on_card("table")
    s = w._sessions[0]
    _wait_until(lambda: s.table_view.model_left.rowCount() == 2, qapp)
    assert "变更 1" in s.table_view.stats_text
    (tmp_path / "r.csv").write_text("id,v\n1,a\n", encoding="utf-8")  # 右侧改为与左侧相同
    w._reload_current("both")
    _wait_until(lambda: "相同 2" in s.table_view.stats_text, qapp)


# ---- 会话能力与拖放 ----

def test_table_session_capabilities_and_no_drag(qapp):
    s = TableSession(mw.view_colors("light"), {"l": "a.csv", "r": "b.csv",
                                               "delimiter": ",", "mode": "row", "key_col": 0})
    assert s.kind is SessionKind.TABLE
    assert s.can_reload and not s.can_diff_nav and not s.can_filter
    assert not s.acceptDrops()  # 表格会话不支持拖放(申报:入口仅首页/菜单)
    s.reload()  # 未接线时 rerunRequested 发出不落地,不崩溃


def test_table_reload_emits_rerun(qapp, monkeypatch):
    s = TableSession(mw.view_colors("light"), {"l": "a", "r": "b",
                                               "delimiter": ",", "mode": "row", "key_col": 0})
    got = []
    s.rerunRequested.connect(lambda: got.append(1))
    s.reload("both")
    assert got == [1]


# ---- 动作矩阵 ----

def test_actions_matrix_for_table_session(qapp, tmp_path, monkeypatch):
    w, s = _make_session(qapp, tmp_path, monkeypatch)
    _wait_until(lambda: s.table_view.model_left.rowCount() == 2, qapp)
    assert w.tabs.currentWidget() is s
    assert w.act_compare.isEnabled()  # 可重比
    assert w.act_reload.isEnabled()  # F5 重载
    assert not w.act_prev_diff.isEnabled()
    assert not w.act_next_diff.isEnabled()
    assert not w.act_edit.isEnabled()
    assert not w.act_save.isEnabled()
    assert not w.act_copy_lr.isEnabled() and not w.act_copy_rl.isEnabled()
    assert not w.act_expand_all.isEnabled() and not w.act_collapse_all.isEnabled()
    assert all(not act.isEnabled() for act in w._filter_actions)


# ---- recents ----

def test_table_sessions_do_not_push_recents(qapp, tmp_path, monkeypatch):
    l, r = _two_csv(tmp_path)
    _stub_dialog(monkeypatch, l, r)
    w = mw.MainWindow()
    w._on_card("table")
    s = w._sessions[0]
    _wait_until(lambda: s.table_view.model_left.rowCount() == 2, qapp)
    assert mw.load_recents("table") == []  # 申报:表格会话无 recents 键


# ---- setup 对话框 ----

def test_setup_dialog_instant_validation(qapp, tmp_path):
    good = tmp_path / "a.csv"
    good.write_text("x\n", encoding="utf-8")
    dlg = TableSetupDialog()
    dlg.combo_left.setEditText(str(good))
    dlg.combo_right.setEditText(str(tmp_path / "ghost.csv"))
    from PySide6.QtWidgets import QDialogButtonBox

    assert not dlg.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    assert "#d32f2f" in dlg._hints["right"].styleSheet()
    dlg.combo_right.setEditText(str(good))
    assert dlg.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    assert dlg.left_path == str(good) and dlg.right_path == str(good)


def test_setup_dialog_delimiter_mode_key_col(qapp, tmp_path):
    dlg = TableSetupDialog()
    assert dlg.delimiter == ","
    dlg._delim_combo.setCurrentIndex(1)
    assert dlg.delimiter == ";"
    dlg._delim_combo.setCurrentIndex(2)
    assert dlg.delimiter == "\t"
    assert dlg.mode == "row"
    assert not dlg.key_spin.isEnabled()  # 行序模式主键列禁用
    dlg._mode_combo.setCurrentIndex(1)
    assert dlg.mode == "key"
    assert dlg.key_spin.isEnabled()
    dlg.key_spin.setValue(3)
    assert dlg.key_col == 3
