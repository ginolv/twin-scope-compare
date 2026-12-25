"""十六进制比较入口接线(phase3 task-3):五卡/菜单 7 项 → HexSetupDialog → HEX 会话 →
worker → 结果;F5 重读(旧结果 close 契约);动作矩阵;分组动作门控;recents 推进;
reader 生命周期(cleanup/替换 close);大文件 200MB 确认。"""
from __future__ import annotations

import os

import pytest
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import QDialog, QMessageBox

from twinscope.core.hexdiff import diff_hex
from twinscope.gui import hex_view as hv
from twinscope.gui import main_window as mw
from twinscope.gui.home import CARDS, HomeWidget
from twinscope.gui.session import HexSession, SessionKind, SideSource
from twinscope.gui.setup_dialogs import HexSetupDialog
from tests.gui.helpers import (
    FakeWorker,
    stub_dialog,
    stub_question,
    two_files,
    wait_until,
)

_DATA16 = bytes(range(16))


def _two_bins(tmp_path, a: bytes = _DATA16, b: bytes = _DATA16 + b"\xff") -> tuple[str, str]:
    pa = tmp_path / "a.bin"
    pa.write_bytes(a)
    pb = tmp_path / "b.bin"
    pb.write_bytes(b)
    return str(pa), str(pb)


def _stub_hex_dialog(monkeypatch, lp, rp, code=QDialog.DialogCode.Accepted):
    return stub_dialog(monkeypatch, "HexSetupDialog",
                       {"left_path": lp, "right_path": rp}, code=code)


def _make_session(qapp, tmp_path, monkeypatch):
    lp, rp = _two_bins(tmp_path)
    _stub_hex_dialog(monkeypatch, lp, rp)
    w = mw.MainWindow()
    w._on_card("hex")
    assert len(w._sessions) == 1
    return w, w._sessions[0]


def _group_menu(w):
    m_view = w.menuBar().actions()[2].menu()  # 视图(&V)(编辑菜单插入后为第三个)
    return next(a for a in m_view.actions() if a.text() == "分组").menu()


# ---- 入口:五卡 / 菜单 ----

def test_cards_include_hex_as_fifth(qapp):
    assert len(CARDS) == 7  # 用户报告:补三方/图片两卡(4+3 两行网格)
    assert ("hex", "十六进制比较", "字节级网格对比\n支持大文件分块读取") in CARDS
    assert CARDS[4][0] == "hex"
    home = HomeWidget()
    assert home._cards["hex"].toolTip() == "字节级网格对比\n支持大文件分块读取"


def test_menu_contains_hex_entry(qapp):
    w = mw.MainWindow()
    m_file = w.menuBar().actions()[0].menu()  # 文件(&F)
    m_new = m_file.actions()[0].menu()  # 新建会话
    labels = [act.text() for act in m_new.actions()]
    assert "十六进制比较" in labels
    assert labels.index("十六进制比较") == labels.index("表格比较") + 1  # 与卡序一致


def test_card_click_creates_hex_session_and_completes(qapp, tmp_path, monkeypatch):
    lp, rp = _two_bins(tmp_path)
    _stub_hex_dialog(monkeypatch, lp, rp)
    w = mw.MainWindow()
    w.home._cards["hex"].click()
    assert len(w._sessions) == 1
    s = w._sessions[0]
    assert isinstance(s, HexSession)
    assert s.kind is SessionKind.HEX
    assert s.title.startswith("十六进制比较")
    assert s.params["l"] == lp and s.params["r"] == rp
    wait_until(lambda: s.result is not None, qapp)
    r = s.result
    assert r.total_rows == 2 and not r.identical
    assert s.hex_view.result is r


def test_menu_entry_creates_hex_session(qapp, tmp_path, monkeypatch):
    lp, rp = _two_bins(tmp_path)
    _stub_hex_dialog(monkeypatch, lp, rp)
    w = mw.MainWindow()
    m_file = w.menuBar().actions()[0].menu()
    m_new = m_file.actions()[0].menu()
    next(x for x in m_new.actions() if x.text() == "十六进制比较").trigger()
    assert len(w._sessions) == 1
    assert w._sessions[0].kind is SessionKind.HEX
    wait_until(lambda: w._sessions[0].result is not None, qapp)


def test_card_cancel_creates_no_session(qapp, tmp_path, monkeypatch):
    lp, rp = _two_bins(tmp_path)
    _stub_hex_dialog(monkeypatch, lp, rp, code=QDialog.DialogCode.Rejected)
    w = mw.MainWindow()
    w._on_card("hex")
    assert w._sessions == []


def test_create_hex_missing_file_status_no_session(qapp, tmp_path):
    lp, _rp = _two_bins(tmp_path)
    w = mw.MainWindow()
    w._create_hex_session({"l": lp, "r": str(tmp_path / "ghost.bin")})
    assert w._sessions == []
    assert "文件不存在" in w.statusBar().currentMessage()


# ---- worker 失败 ----

def test_worker_failure_surfaces_error(qapp, tmp_path, monkeypatch):
    w, s = _make_session(qapp, tmp_path, monkeypatch)
    wait_until(lambda: s.result is not None, qapp)
    shown = []
    monkeypatch.setattr(mw.QMessageBox, "critical", staticmethod(lambda *a: shown.append(a)))
    s.set_result(None)  # 先释放当前结果(结果持 reader 句柄,Windows 上打开的文件不可删)
    (tmp_path / "b.bin").unlink()  # 重载时文件已消失 → worker 失败
    w._reload_current("both")
    wait_until(lambda: shown, qapp)
    assert s in w._sessions  # 会话保留,未崩溃
    assert s.result is None  # 失败不产生新结果(旧结果已释放)


# ---- F5 重载:worker 重跑,新结果落地,旧结果 close(reader 生命周期契约) ----

def test_f5_reload_reruns_worker_and_closes_old_result(qapp, tmp_path, monkeypatch):
    lp, rp = _two_bins(tmp_path)
    _stub_hex_dialog(monkeypatch, lp, rp)
    w = mw.MainWindow()
    w._on_card("hex")
    s = w._sessions[0]
    wait_until(lambda: s.result is not None, qapp)
    r1 = s.result
    assert r1.total_rows == 2
    (tmp_path / "b.bin").write_bytes(_DATA16)  # 右侧改为与左侧相同
    w._reload_current("both")
    wait_until(lambda: s.result is not None and s.result is not r1, qapp)
    r2 = s.result
    assert r2.total_rows == 1 and r2.identical
    assert s.hex_view.result is r2
    with pytest.raises(ValueError):
        _ = r1.mapping[0].a  # 旧结果已 close:close 后 mapping 访问必抛


# ---- 会话能力与拖放 ----

def test_hex_session_capabilities_and_no_drag(qapp):
    s = HexSession(mw.view_colors("light"), {"l": "a.bin", "r": "b.bin"})
    assert s.kind is SessionKind.HEX
    assert s.can_reload and not s.can_diff_nav and not s.can_filter
    assert not s.acceptDrops()  # 十六进制会话不支持拖放(同表格会话)
    assert not hasattr(s, "set_display_options")  # 显示控制广播 hasattr 守卫天然跳过
    assert not hasattr(s, "set_highlight_enabled")  # 语法高亮广播同上
    s.reload()  # 未接线时 rerunRequested 发出不落地,不崩溃


def test_hex_reload_emits_rerun(qapp):
    s = HexSession(mw.view_colors("light"), {"l": "a", "r": "b"})
    got = []
    s.rerunRequested.connect(lambda: got.append(1))
    s.reload("both")
    assert got == [1]


def test_hex_session_skips_option_broadcasts(qapp, tmp_path, monkeypatch):
    w, s = _make_session(qapp, tmp_path, monkeypatch)
    wait_until(lambda: s.result is not None, qapp)
    # HexSession 不进显示控制/语法高亮广播(hasattr/isinstance 守卫跳过):广播不抛
    w._apply_options({
        "appearance/show_whitespace": True,
        "appearance/wrap": True,
        "appearance/tab_width": 8,
        "appearance/syntax": False,
    })
    assert s.result is not None  # 会话原样


# ---- 动作矩阵(与 TABLE 同型:act_compare/reload 启用,其余禁用) ----

def test_actions_matrix_for_hex_session(qapp, tmp_path, monkeypatch):
    w, s = _make_session(qapp, tmp_path, monkeypatch)
    wait_until(lambda: s.result is not None, qapp)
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


# ---- 分组切换动作(编排者增补 ①):仅 HEX 会话启用;trigger → set_group ----

def test_group_actions_gated_to_hex_and_applied(qapp, tmp_path, monkeypatch):
    w, s = _make_session(qapp, tmp_path, monkeypatch)
    wait_until(lambda: s.result is not None, qapp)
    acts = {a.text(): a for a in _group_menu(w).actions()}
    assert set(acts) == {"1 字节", "2 字节", "4 字节", "8 字节"}
    assert all(a.isEnabled() for a in acts.values())
    assert acts["1 字节"].isChecked()  # 默认分组 1
    acts["8 字节"].trigger()
    assert s.hex_view.grid.group == 8  # 效果落地:视图分组切换
    assert acts["8 字节"].isChecked() and not acts["1 字节"].isChecked()


def test_group_actions_disabled_without_hex_session(qapp, tmp_path):
    a, b = two_files(tmp_path)
    w = mw.MainWindow()
    assert all(not act.isEnabled() for act in _group_menu(w).actions())  # 无会话
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    assert w.tabs.currentWidget() is w._sessions[0]
    for act in _group_menu(w).actions():
        assert not act.isEnabled() and not act.isChecked()  # 文本会话禁用


# ---- recents:双真实路径均入 "hex" 键 ----

def test_hex_sessions_push_recents(qapp, tmp_path, monkeypatch):
    w, s = _make_session(qapp, tmp_path, monkeypatch)
    wait_until(lambda: s.result is not None, qapp)
    assert mw.load_recents("hex") == [s.params["r"], s.params["l"]]


# ---- reader 生命周期:替换 close 旧结果;cleanup close 当前结果 ----

def test_session_set_result_replacement_closes_old(qapp, tmp_path):
    from twinscope.core.hexdiff import diff_hex

    lp, rp = _two_bins(tmp_path)
    s = HexSession(mw.view_colors("light"), {"l": lp, "r": rp})
    r1 = diff_hex(lp, rp)
    s.set_result(r1)
    assert s.hex_view.result is r1
    r2 = diff_hex(lp, rp)
    s.set_result(r2)  # 替换:先 close 旧结果再换新
    with pytest.raises(ValueError):
        _ = r1.mapping[0].a
    assert s.hex_view.result is r2
    s.cleanup()  # tab 关闭钩子:close 当前结果
    with pytest.raises(ValueError):
        _ = r2.mapping[0].a
    assert s.result is None


def test_cleanup_closes_current_result(qapp, tmp_path, monkeypatch):
    w, s = _make_session(qapp, tmp_path, monkeypatch)
    wait_until(lambda: s.result is not None, qapp)
    r = s.result
    w._close_session(w.tabs.indexOf(s))
    with pytest.raises(ValueError):
        _ = r.mapping[0].a  # 关闭 tab → 会话 cleanup → reader 关闭
    assert s not in w._sessions


# ---- 迟到结果守卫拒绝路径必须 close(结果持两侧 reader,拒绝路径无人代关) ----

def test_late_hex_result_after_tab_close_is_closed(qapp, tmp_path, monkeypatch):
    """比较在飞时关闭 tab → 迟到 done 落地被成员资格守卫拒绝,结果必须 close。

    回归:_HexDiffResult._res ↔ mapping 引用环使引用计数无法回收,拒绝路径
    不 close 则两侧 reader 句柄泄漏(Windows 源文件锁到循环 GC)。
    """
    lp, rp = _two_bins(tmp_path)
    _stub_hex_dialog(monkeypatch, lp, rp)
    monkeypatch.setattr(mw, "Worker", FakeWorker)  # 不发真线程:done 由测试手动投递
    w = mw.MainWindow()
    w._on_card("hex")
    s = w._sessions[0]
    gen = w._generation  # _run_hex_session 启动时自增的代数(迟到结果携带)
    r = diff_hex(lp, rp)  # 真实结果(持两侧 reader)
    w._close_session(w.tabs.indexOf(s))  # 比较在飞:会话先出 _sessions
    assert s not in w._sessions
    w._hex_done(r, gen, s)  # 迟到 done:成员资格守卫拒绝
    assert s.result is None  # 拒绝路径不落地会话
    with pytest.raises(ValueError):
        _ = r.mapping[0].a  # 拒绝路径已 close:reader 释放(泄漏回归锁定)


def test_stale_generation_hex_result_is_closed(qapp, tmp_path, monkeypatch):
    """gen 失配拒绝路径(僵尸 worker 等待超时后的迟到 done)同样必须 close。"""
    lp, rp = _two_bins(tmp_path)
    _stub_hex_dialog(monkeypatch, lp, rp)
    w = mw.MainWindow()
    w._on_card("hex")
    s = w._sessions[0]
    wait_until(lambda: s.result is not None, qapp)
    r = diff_hex(lp, rp)
    w._hex_done(r, w._generation - 1, s)  # 旧代数结果迟到:gen 失配守卫拒绝
    assert s.result is not r  # 陈旧结果未落地会话
    with pytest.raises(ValueError):
        _ = r.mapping[0].a  # 拒绝路径已 close


# ---- 大文件确认(200MB,复用 _big_file_confirm 阈值) ----

def test_hex_big_file_confirm_200mb(qapp, tmp_path, monkeypatch):
    calls = stub_question(monkeypatch, QMessageBox.StandardButton.Yes)
    w = mw.MainWindow()
    lp, rp = _two_bins(tmp_path)
    real_getsize = os.path.getsize

    def fake_getsize(p):
        return 201 * 1024 * 1024 if os.fspath(p) == rp else real_getsize(p)

    monkeypatch.setattr(os.path, "getsize", fake_getsize)
    assert w._hex_big_file_confirm(lp, rp) is True  # 超限 + 接受 → True
    assert calls and "200 MB" in calls[0][2]  # 询问文案含 200 MB 阈值
    monkeypatch.setattr(
        QMessageBox, "question",
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No),
    )
    assert w._hex_big_file_confirm(lp, rp) is False  # 超限 + 拒绝 → False


def test_under_cap_no_confirm_dialog(qapp, tmp_path, monkeypatch):
    calls = stub_question(monkeypatch, QMessageBox.StandardButton.Yes)
    w = mw.MainWindow()
    lp, rp = _two_bins(tmp_path)
    assert w._hex_big_file_confirm(lp, rp) is True
    assert calls == []  # 未超阈值不询问


def test_big_file_confirm_blocks_or_allows_creation(qapp, tmp_path, monkeypatch):
    lp, rp = _two_bins(tmp_path)
    real_getsize = os.path.getsize

    def fake_getsize(p):
        return 201 * 1024 * 1024 if os.fspath(p) == rp else real_getsize(p)

    monkeypatch.setattr(os.path, "getsize", fake_getsize)
    stub_question(monkeypatch, QMessageBox.StandardButton.No)
    w = mw.MainWindow()
    w._create_hex_session({"l": lp, "r": rp})
    assert w._sessions == []  # 拒绝 → 不建会话
    stub_question(monkeypatch, QMessageBox.StandardButton.Yes)
    w._create_hex_session({"l": lp, "r": rp})
    assert len(w._sessions) == 1  # 接受 → 建会话并比较
    wait_until(lambda: w._sessions[0].result is not None, qapp)


# ---- HexSetupDialog 即时校验 ----

def test_hex_setup_dialog_instant_validation(qapp, tmp_path):
    from PySide6.QtWidgets import QDialogButtonBox

    good = tmp_path / "a.bin"
    good.write_bytes(b"x")
    dlg = HexSetupDialog()
    dlg.combo_left.setEditText(str(good))
    dlg.combo_right.setEditText(str(tmp_path / "ghost.bin"))
    assert not dlg.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    assert "#d32f2f" in dlg._hints["right"].styleSheet()
    dlg.combo_right.setEditText(str(good))
    assert dlg.buttons.button(QDialogButtonBox.StandardButton.Ok).isEnabled()
    assert dlg.left_path == str(good) and dlg.right_path == str(good)


# ---- 查找…入口(五期菜单细化:迁入编辑菜单,hex 与文本会话统一查找入口) ----

def _edit_menu(w):
    return w.menuBar().actions()[1].menu()  # 编辑(&E)


def _find_menu_action(w):
    return next(x for x in _edit_menu(w).actions() if x.text() == "查找…")


def _find_session(qapp, tmp_path, monkeypatch):
    """带查找目标(DE AD,行 2 列 8 / 行 5 列 10)的 HEX 会话。"""
    blob = bytearray(2048)
    blob[40:42] = b"\xde\xad"
    blob[90:92] = b"\xde\xad"
    for name in ("a.bin", "b.bin"):
        (tmp_path / name).write_bytes(bytes(blob))
    _stub_hex_dialog(monkeypatch, str(tmp_path / "a.bin"), str(tmp_path / "b.bin"))
    w = mw.MainWindow()
    w._on_card("hex")
    assert len(w._sessions) == 1
    return w, w._sessions[0]


def test_menu_contains_find_entry_in_edit_menu(qapp):
    w = mw.MainWindow()
    labels = [act.text() for act in _edit_menu(w).actions()]
    assert "查找…" in labels and "替换…" in labels
    assert _find_menu_action(w).shortcut().toString() == "Ctrl+F"
    m_view = w.menuBar().actions()[2].menu()  # 视图(&V):不再有查找入口
    assert "查找…" not in [act.text() for act in m_view.actions()]


def test_find_action_gated_to_hex_and_text_sessions(qapp, tmp_path, monkeypatch):
    a, b = two_files(tmp_path)
    w = mw.MainWindow()
    act = _find_menu_action(w)
    assert not act.isEnabled()  # 无会话禁用
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    assert act.isEnabled()  # 文本会话启用(统一查找入口)
    lp, rp = _two_bins(tmp_path)
    w._create_hex_session({"l": lp, "r": rp})
    assert act.isEnabled()  # HEX 会话启用
    w.tabs.setCurrentIndex(0)  # 切回文本 tab → 仍启用
    assert act.isEnabled()


def test_menu_hex_find_opens_dialog_and_drives_find_next(qapp, tmp_path, monkeypatch):
    w, s = _find_session(qapp, tmp_path, monkeypatch)
    wait_until(lambda: s.result is not None, qapp)
    created: list = []
    stub_dialog(monkeypatch, "HexFindDialog", {"query": "DE AD", "is_hex": True},
                created=created, module=hv)
    _find_menu_action(w).trigger()
    assert len(created) == 1  # 对话框被弹出(菜单入口)
    assert s.hex_view.grid.first_row == 2  # 命中跳转
    assert "找到于偏移" in w.statusBar().currentMessage()


def test_menu_hex_find_cancel_no_jump(qapp, tmp_path, monkeypatch):
    w, s = _find_session(qapp, tmp_path, monkeypatch)
    wait_until(lambda: s.result is not None, qapp)
    created: list = []
    stub_dialog(monkeypatch, "HexFindDialog", created=created,
                code=QDialog.DialogCode.Rejected, module=hv)
    _find_menu_action(w).trigger()  # 取消:无异常、无跳转
    assert len(created) == 1  # 对话框确有弹出,取消路径干净返回
    assert s.hex_view.grid.first_row == 0
    assert "找到于" not in w.statusBar().currentMessage()
    assert s.result is not None


def test_hex_view_ctrl_f_shortcut_opens_same_dialog(qapp, tmp_path, monkeypatch):
    w, s = _find_session(qapp, tmp_path, monkeypatch)
    wait_until(lambda: s.result is not None, qapp)
    stub_dialog(monkeypatch, "HexFindDialog", {"query": "DE AD", "is_hex": True},
                module=hv)
    sc = next(c for c in s.hex_view.findChildren(QShortcut)
              if c.key().toString() == "Ctrl+F")
    sc.activated.emit()  # Ctrl+F 激活 → 同一对话框 → find_next
    assert s.hex_view.grid.first_row == 2
    assert "找到于偏移" in w.statusBar().currentMessage()
