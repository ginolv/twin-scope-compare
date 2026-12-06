"""同步 GUI 测试(phase5 T2,TDD 先红):视图菜单「同步」8 项/门控/SyncDialog
预演行数/警示条/策略切换/真执行/失败项/取消/mirror 明示文案/ValueError 提示。"""
from __future__ import annotations

import os
import time

from PySide6.QtWidgets import QDialog

from twinscope.core.sync import SyncAction, SyncResult
from twinscope.core.types import (
    AlignedRow,
    EntryStatus,
    FolderDiffResult,
    FolderStats,
    VfsEntry,
)
from twinscope.gui import main_window as mw
from twinscope.gui import sync_dialog as sd
from twinscope.gui.session import FolderSession, SessionKind, SideSource
from twinscope.gui.theme import view_colors
from tests.gui.helpers import make_mw, two_files, wait_until, write_tree


def _vfs(rel: str, is_dir: bool = False) -> VfsEntry:
    return VfsEntry(relpath=rel, name=os.path.basename(rel), is_dir=is_dir, size=1, mtime_ns=0)


def _sample_rows() -> list[AlignedRow]:
    """a.txt=仅左侧 / b.txt=仅右侧 / c.txt=不同(标准三行场景)。"""
    return [
        AlignedRow("a.txt", "a.txt", False, EntryStatus.LEFT_ONLY, _vfs("a.txt"), None),
        AlignedRow("b.txt", "b.txt", False, EntryStatus.RIGHT_ONLY, None, _vfs("b.txt")),
        AlignedRow("c.txt", "c.txt", False, EntryStatus.DIFFERENT, _vfs("c.txt"), _vfs("c.txt")),
    ]


def _mk_session(tmp_path, rows, lfiles=None, rfiles=None) -> FolderSession:
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, lfiles or {})
    write_tree(rp, rfiles or {})
    lp.mkdir(parents=True, exist_ok=True)
    rp.mkdir(parents=True, exist_ok=True)
    s = FolderSession(view_colors("light"))
    s.left_root, s.right_root = str(lp), str(rp)
    s.folder_view.set_result(FolderDiffResult(list(rows), FolderStats(), str(lp), str(rp)))
    return s


# ---- 视图菜单「同步」子菜单 ----

def test_view_menu_sync_submenu_8_items(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    expect = {
        "copy_to_right": ("to_right", "copy"),
        "copy_to_left": ("to_left", "copy"),
        "mirror_to_right": ("to_right", "mirror"),
        "mirror_to_left": ("to_left", "mirror"),
        "update_to_right": ("to_right", "update"),
        "update_to_left": ("to_left", "update"),
        "delete_orphans_right": ("to_right", "delete_orphans"),
        "delete_orphans_left": ("to_left", "delete_orphans"),
    }
    assert {k: (a.direction, a.mode) for k, _lb, a in mw.SYNC_MENU_ITEMS} == expect
    assert set(w._sync_actions) == set(expect)
    assert w._sync_menu.title() == "同步"
    for key, _lb, _a in mw.SYNC_MENU_ITEMS:
        assert w._sync_actions[key].text(), key


def test_sync_menu_gated_to_folder_session(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"a.txt": "1"})
    write_tree(rp, {"a.txt": "1"})
    w._create_folder_session(str(lp), str(rp))
    assert all(act.isEnabled() for act in w._sync_actions.values())
    a, b = two_files(tmp_path)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    assert not any(act.isEnabled() for act in w._sync_actions.values())
    w.stack.setCurrentWidget(w.home)
    assert not any(act.isEnabled() for act in w._sync_actions.values())
    w.stack.setCurrentWidget(w.tabs)
    w.tabs.setCurrentIndex(w.tabs.indexOf(w._sessions[0]))
    assert all(act.isEnabled() for act in w._sync_actions.values())


def test_sync_action_opens_dialog_and_rescans(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"a.txt": "1"})
    write_tree(rp, {"a.txt": "2"})
    w._create_folder_session(str(lp), str(rp))
    session = w._sessions[0]
    created = []

    class _StubDlg:
        def __init__(self, sess, action, parent=None):
            self.session, self.action, self.executed = sess, action, True
            created.append(self)

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(mw, "SyncDialog", _StubDlg)
    reloads: list[str] = []
    monkeypatch.setattr(session, "reload", lambda side="both": reloads.append(side))
    w._sync_actions["mirror_to_right"].trigger()
    assert len(created) == 1
    assert created[0].session is session
    assert (created[0].action.direction, created[0].action.mode) == ("to_right", "mirror")
    assert reloads == ["both"]  # 执行过 → 主窗自动重扫(FolderSession.reload)


# ---- SyncDialog 预演 ----

def test_preview_rows_match_plan_and_delete_colored(qapp, tmp_path):
    s = _mk_session(tmp_path, _sample_rows())
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    assert dlg.plan is not None
    assert dlg.tree.topLevelItemCount() == len(dlg.plan.ops) == 2
    kinds = [dlg.tree.topLevelItem(i).text(0) for i in range(2)]
    assert kinds == ["复制", "复制"]

    dlg2 = sd.SyncDialog(s, SyncAction("to_right", "mirror"))
    assert dlg2.tree.topLevelItemCount() == len(dlg2.plan.ops) == 3
    del_rows = [dlg2.tree.topLevelItem(i) for i in range(3)
                if dlg2.tree.topLevelItem(i).text(0) == "删除"]
    assert len(del_rows) == 1 and "b.txt" in del_rows[0].text(1)
    assert del_rows[0].foreground(0).color().name() == sd.DELETE_COLOR


def test_incomplete_plan_warning_bar(qapp, tmp_path):
    # 磁盘上不存在单侧目录 d → walk onerror → plan.errors 非空 = 清单不完整
    rows = [AlignedRow("d", "d", True, EntryStatus.LEFT_ONLY, _vfs("d", is_dir=True), None)]
    s = _mk_session(tmp_path, rows)
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    assert dlg.plan is not None and dlg.plan.errors
    assert dlg.warn_label.isVisibleTo(dlg)
    assert "预演清单不完整" in dlg.warn_label.text()
    assert str(len(dlg.plan.errors)) in dlg.warn_label.text()

    ok = sd.SyncDialog(_mk_session(tmp_path / "ok", _sample_rows()), SyncAction("to_right", "copy"))
    assert not ok.plan.errors
    assert not ok.warn_label.isVisibleTo(ok)


def test_expand_scope_tooltip(qapp, tmp_path):
    s = _mk_session(tmp_path, _sample_rows())
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    tip = dlg.tree.toolTip()
    assert "过滤" in tip and "规则" in tip  # 目录展开口径明示:不含过滤/忽略规则


def test_strategy_switch_changes_plan(qapp, tmp_path):
    s = _mk_session(tmp_path, _sample_rows())
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    assert dlg.strategy == "overwrite"
    assert dlg.tree.topLevelItemCount() == 2
    dlg.strategy_combo.setCurrentIndex(dlg.strategy_combo.findData("skip"))
    assert dlg.strategy == "skip"
    assert dlg.tree.topLevelItemCount() == 1  # 仅 a.txt(单侧);c.txt 差异被跳过
    assert "a.txt" in dlg.tree.topLevelItem(0).text(1)
    dlg.strategy_combo.setCurrentIndex(dlg.strategy_combo.findData("backup"))
    assert dlg.tree.topLevelItemCount() == 3  # a + c.bak + c(前置 backup op)
    assert "备份" in "".join(dlg.tree.topLevelItem(i).text(2) for i in range(3))


def test_execute_disabled_when_no_ops(qapp, tmp_path):
    rows = [AlignedRow("s.txt", "s.txt", False, EntryStatus.SAME, _vfs("s.txt"), _vfs("s.txt"))]
    s = _mk_session(tmp_path, rows, lfiles={"s.txt": "1"}, rfiles={"s.txt": "1"})
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    assert dlg.tree.topLevelItemCount() == 0
    assert not dlg.run_btn.isEnabled()


def test_mirror_summary_warns_no_backup(qapp, tmp_path):
    s = _mk_session(tmp_path, _sample_rows())
    dlg = sd.SyncDialog(s, SyncAction("to_right", "mirror"))
    assert "孤儿文件将被删除(无备份)" in dlg.summary.text()
    dlg3 = sd.SyncDialog(s, SyncAction("to_left", "delete_orphans"))
    assert "孤儿文件将被删除(无备份)" in dlg3.summary.text()
    dlg2 = sd.SyncDialog(s, SyncAction("to_right", "copy"))  # 无删除动作不警示
    assert "孤儿文件将被删除" not in dlg2.summary.text()


# ---- 执行 ----

def test_execute_changes_real_files_and_summary(qapp, tmp_path):
    s = _mk_session(tmp_path, _sample_rows(),
                    lfiles={"a.txt": "L", "c.txt": "Lc"}, rfiles={"c.txt": "Rc"})
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    dlg.run_btn.click()
    rp = tmp_path / "r"
    wait_until(lambda: (rp / "a.txt").exists(), qapp)
    wait_until(lambda: "完成" in dlg.result_label.text(), qapp)
    assert (rp / "c.txt").read_text(encoding="utf-8") == "Lc"
    assert "完成 2 失败 0" in dlg.result_label.text()
    assert dlg.executed is True and not dlg._running


def test_failed_items_listed(qapp, tmp_path):
    rows = [
        AlignedRow("a.txt", "a.txt", False, EntryStatus.LEFT_ONLY, _vfs("a.txt"), None),
        AlignedRow("c.txt", "c.txt", False, EntryStatus.DIFFERENT, _vfs("c.txt"), _vfs("c.txt")),
    ]
    s = _mk_session(tmp_path, rows, lfiles={"a.txt": "L", "c.txt": "Lc"})
    (tmp_path / "r" / "c.txt").mkdir()  # 目标同名目录 → 引擎拒绝复制,该 op 记失败
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    dlg.run_btn.click()
    wait_until(lambda: "失败" in dlg.result_label.text(), qapp)
    assert "完成 1 失败 1" in dlg.result_label.text()
    assert dlg.failed_list.isVisibleTo(dlg)
    assert dlg.failed_list.count() == 1
    assert "c.txt" in dlg.failed_list.item(0).text()


def test_value_error_shows_user_message(qapp, monkeypatch, tmp_path):
    rows = [AlignedRow("../escape.txt", "escape.txt", False, EntryStatus.LEFT_ONLY,
                       _vfs("../escape.txt"), None)]
    s = _mk_session(tmp_path, rows, lfiles={"x.txt": "1"})
    calls: list = []

    class _Box:
        @staticmethod
        def critical(*a, **k):
            calls.append(a)

    monkeypatch.setattr(sd, "QMessageBox", _Box)
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    assert len(calls) == 1
    assert "越出会话根" in str(calls[0])
    assert dlg.plan is None  # 不进预演
    assert dlg.tree.topLevelItemCount() == 0
    assert not dlg.run_btn.isEnabled()


def _slow_apply_factory():
    def slow_apply(plan, token, on_progress=None):
        for i, op in enumerate(plan.ops):
            token.check()
            time.sleep(0.01)
            if on_progress:
                on_progress(i + 1, len(plan.ops), op)
        return SyncResult(done=list(plan.ops), failed=[])

    return slow_apply


def _many_rows(n=60) -> list[AlignedRow]:
    return [AlignedRow(f"f{i}.txt", f"f{i}.txt", False, EntryStatus.LEFT_ONLY,
                       _vfs(f"f{i}.txt"), None) for i in range(n)]


def test_cancel_button_reports_cancelled(qapp, monkeypatch, tmp_path):
    s = _mk_session(tmp_path, _many_rows())
    monkeypatch.setattr(sd, "apply_sync", _slow_apply_factory())
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    dlg.run_btn.click()
    wait_until(lambda: dlg.progress.value() > 0, qapp)
    dlg.cancel_btn.click()
    wait_until(lambda: "已取消" in dlg.result_label.text(), qapp)
    assert not dlg._running and dlg.executed is True


def test_close_during_run_requests_cancel_only(qapp, monkeypatch, tmp_path):
    s = _mk_session(tmp_path, _many_rows())
    monkeypatch.setattr(sd, "apply_sync", _slow_apply_factory())
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    rejected: list[bool] = []
    dlg.rejected.connect(lambda: rejected.append(True))
    dlg.run_btn.click()
    wait_until(lambda: dlg.progress.value() > 0, qapp)
    dlg.reject()  # 执行中关闭 = 取消请求,不关闭
    assert rejected == []
    wait_until(lambda: "已取消" in dlg.result_label.text(), qapp)
    dlg.reject()  # 结束后关闭放行
    assert rejected == [True]
