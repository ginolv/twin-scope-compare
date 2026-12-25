"""同步 GUI 测试(phase5 T2,TDD 先红):视图菜单「同步」8 项/门控/SyncDialog
预演行数/警示条/策略切换/真执行/失败项/取消/mirror 明示文案/ValueError 提示。"""
from __future__ import annotations

import os
import time

from PySide6.QtWidgets import QDialog

from twinscope.core.sync import NEWER, SyncAction, SyncResult
from twinscope.core.types import (
    AlignedRow,
    CompareMode,
    CompareOptions,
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
        def __init__(self, sess, action, parent=None, rows=None):
            self.session, self.action, self.executed = sess, action, True
            self._invalid = False  # 主窗按 _invalid 门控 exec(契约属性)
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


def test_tolerance_zero_is_honored_not_falsy(qapp, tmp_path):
    """I1:容差 0.0 是合法值(选项 spin 允许 0,扫描按 0.0 生效)——sync 对话框的
    update/newer 判定须按 0.0,不得被 `if tol` falsy 回退成默认 2.0。

    钉死手法:行为面(双 mtime 相差 1s,<2.0 但 >0)+ 单元面(_tolerance 透传 0.0)。
    """
    s = _mk_session(tmp_path, _sample_rows(),
                    lfiles={"a.txt": "L", "c.txt": "Lc"}, rfiles={"c.txt": "Rc"})
    s.opt = CompareOptions(mode=CompareMode.CONTENT, tolerance_sec=0.0)
    now = time.time()
    os.utime(tmp_path / "l" / "c.txt", (now, now))          # 源侧新
    os.utime(tmp_path / "r" / "c.txt", (now - 1.0, now - 1.0))  # 目标侧旧 1s
    dlg = sd.SyncDialog(s, SyncAction("to_right", "update"))
    assert dlg._tolerance() == 0.0  # 单元面:0.0 原样透传
    # 行为面:0 容差下源新 1s 即判「较新」→ c.txt 复制;若回退 2.0 则无此 op
    newer = [op for op in dlg.plan.ops if op.reason == NEWER]
    assert [os.path.basename(op.dst) for op in newer] == ["c.txt"]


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


def test_invalid_dialog_skips_exec_and_cleans_up(qapp, monkeypatch, tmp_path):
    """I2:构造期 plan_sync ValueError 不阻止 exec(Qt 语义:exec 无论此前 reject
    都会 show)——主窗须查 _invalid 跳过模态并 deleteLater 清理;错误框不重复
    (critical 仅 _replan 内一次)。手法:类级探针 __init__/exec/deleteLater。"""
    rows = [AlignedRow("../escape.txt", "escape.txt", False, EntryStatus.LEFT_ONLY,
                       _vfs("../escape.txt"), None)]
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"x.txt": "1"})
    rp.mkdir(parents=True, exist_ok=True)  # write_tree 空树不建目录,主窗门控要求两侧均存在
    w = make_mw(qapp, monkeypatch)
    w._create_folder_session(str(lp), str(rp))
    session = w._sessions[0]
    session.folder_view.set_result(
        FolderDiffResult(list(rows), FolderStats(), str(lp), str(rp)))
    criticals: list = []

    class _Box:
        @staticmethod
        def critical(*a, **k):
            criticals.append(a)

    monkeypatch.setattr(sd, "QMessageBox", _Box)
    created: list = []
    execs: list = []
    deletes: list = []
    real_init = sd.SyncDialog.__init__

    def spy_init(self, *a, **k):
        real_init(self, *a, **k)
        created.append(self)

    monkeypatch.setattr(sd.SyncDialog, "__init__", spy_init)
    monkeypatch.setattr(sd.SyncDialog, "exec", lambda self: execs.append(self))
    monkeypatch.setattr(sd.SyncDialog, "deleteLater", lambda self: deletes.append(self))
    reloads: list[str] = []
    monkeypatch.setattr(session, "reload", lambda side="both": reloads.append(side))

    w._open_sync_dialog("copy_to_right")

    assert len(created) == 1
    assert execs == []              # 修复前:exec 仍被调(越界场景不该弹模态)
    assert created[0]._invalid is True
    assert deletes == [created[0]]  # 跳过 exec 即清理
    assert len(criticals) == 1      # 错误框仅 _replan 内一次
    assert reloads == []


def test_apply_worker_parented_to_dialog(qapp, monkeypatch, tmp_path):
    """I3:Worker 须挂 parent=对话框——apply 收尾槽丢弃 _worker 引用后,C++ 对象仍由
    对话框持有,运行中的 QThread 不会被析构(qFatal 面)。"""
    s = _mk_session(tmp_path, _sample_rows(),
                    lfiles={"a.txt": "L", "c.txt": "Lc"}, rfiles={"c.txt": "Rc"})
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    created: list = []
    real_init = sd.Worker.__init__

    def spy_init(self, fn, parent=None):
        real_init(self, fn, parent)
        created.append(self)

    monkeypatch.setattr(sd.Worker, "__init__", spy_init)
    dlg.run_btn.click()
    wait_until(lambda: "完成" in dlg.result_label.text(), qapp)
    assert created
    assert created[0].parent() is dlg  # 修复前:parent 为 None(无主,引用即生命)


def test_second_dialog_apply_after_first_completes(qapp, tmp_path):
    """I3 回归:第一轮 apply 正常完成后,再开第二个同步对话框执行成功
    (连续两轮 apply 不崩;析构时序难以直接断言,以回归钉死)。"""
    s = _mk_session(tmp_path, _sample_rows(),
                    lfiles={"a.txt": "L", "c.txt": "Lc"},
                    rfiles={"b.txt": "Rb", "c.txt": "Rc"})
    d1 = sd.SyncDialog(s, SyncAction("to_right", "copy"))
    d1.run_btn.click()
    wait_until(lambda: "完成 2 失败 0" in d1.result_label.text(), qapp)
    d2 = sd.SyncDialog(s, SyncAction("to_left", "copy"))  # 同会话再开一轮
    d2.run_btn.click()
    wait_until(lambda: "完成 2 失败 0" in d2.result_label.text(), qapp)
    assert not d2._running and d2.executed is True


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


# ---- 五期任务:右键行级复制(SyncDialog rows 注入子集) ----

def test_rows_injected_subset_preview(qapp, tmp_path):
    """rows 注入 → 预演仅含注入行;不传 rows 仍全量(菜单入口行为不变)。"""
    s = _mk_session(tmp_path, _sample_rows(), lfiles={"a.txt": "L"})
    sub = _sample_rows()[:1]  # 仅 a.txt(LEFT_ONLY)
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"), rows=sub)
    assert [os.path.basename(op.dst) for op in dlg.plan.ops] == ["a.txt"]
    assert dlg.tree.topLevelItemCount() == 1
    full = sd.SyncDialog(s, SyncAction("to_right", "copy"))  # 对照:全量含 a + c
    assert full.tree.topLevelItemCount() == 2


def test_rows_injected_subset_execute_with_backup(qapp, tmp_path):
    """注入单行 c.txt + backup 策略 → 仅该行执行:c 覆盖前备份 .bak 可回退,
    a.txt(未注入)不受影响。"""
    s = _mk_session(tmp_path, _sample_rows(),
                    lfiles={"a.txt": "L", "c.txt": "Lc"}, rfiles={"c.txt": "Rc"})
    sub = [r for r in _sample_rows() if r.relpath == "c.txt"]
    dlg = sd.SyncDialog(s, SyncAction("to_right", "copy"), rows=sub)
    dlg.strategy_combo.setCurrentIndex(dlg.strategy_combo.findData("backup"))
    assert dlg.tree.topLevelItemCount() == 2  # c.bak + c(a.txt 不进预演)
    dlg.run_btn.click()
    rp = tmp_path / "r"
    wait_until(lambda: "完成" in dlg.result_label.text(), qapp)
    assert (rp / "c.txt").read_text(encoding="utf-8") == "Lc"
    assert (rp / "c.txt.bak").read_text(encoding="utf-8") == "Rc"  # 覆盖前备份
    assert not (rp / "a.txt").exists()


# ---- 五期任务:主窗接线(右键复制 → _run_sync;右键忽略两级) ----

def _stub_dlg(monkeypatch, created):
    class _StubDlg:
        def __init__(self, sess, action, parent=None, rows=None):
            self.session, self.action, self.rows = sess, action, rows
            self.executed = True
            self._invalid = False
            created.append(self)

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(mw, "SyncDialog", _StubDlg)


def _stub_ignore_dlg(monkeypatch, files=None, dirs=None, cancel=False):
    """IgnorePatternDialog 替身:记录预填默认值,按参数返回编辑后样式。"""
    given = []

    class _Stub:
        def __init__(self, files0, dirs0, parent=None):
            given.append((list(files0), list(dirs0)))

        def exec(self):
            return QDialog.DialogCode.Rejected if cancel else QDialog.DialogCode.Accepted

        def file_patterns(self):
            return list(files if files is not None else given[0][0])

        def dir_patterns(self):
            return list(dirs if dirs is not None else given[0][1])

    monkeypatch.setattr(mw, "IgnorePatternDialog", _Stub)
    return given


def _mw_folder_session(qapp, monkeypatch, tmp_path):
    w = make_mw(qapp, monkeypatch)
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"keep.txt": "1"})
    write_tree(rp, {"keep.txt": "1"})
    w._create_folder_session(str(lp), str(rp))
    return w, w._sessions[0]


def test_context_copy_passes_rows_and_rescans(qapp, monkeypatch, tmp_path):
    """FolderSession.copyRowsRequested → _run_sync 注入行子集;executed → 重扫。"""
    w, session = _mw_folder_session(qapp, monkeypatch, tmp_path)
    created: list = []
    _stub_dlg(monkeypatch, created)
    reloads: list[str] = []
    monkeypatch.setattr(session, "reload", lambda side="both": reloads.append(side))
    rows = _sample_rows()[:2]
    session.copyRowsRequested.emit(rows, "to_right")
    assert len(created) == 1
    assert created[0].rows == rows  # 子集透传(非全量)
    assert (created[0].action.direction, created[0].action.mode) == ("to_right", "copy")
    assert reloads == ["both"]


def test_ignore_rows_session_level(qapp, monkeypatch, tmp_path):
    """会话级:只改本会话 rules 快照 + 重扫;不落用户级 QSettings;预填默认 relpath。"""
    w, session = _mw_folder_session(qapp, monkeypatch, tmp_path)
    reruns: list = []
    session.rerunRequested.connect(lambda: reruns.append(1))
    rows = [
        AlignedRow("a.log", "a.log", False, EntryStatus.DIFFERENT,
                   _vfs("a.log"), _vfs("a.log")),
        AlignedRow("build", "build", True, EntryStatus.LEFT_ONLY, _vfs("build", True), None),
    ]
    given = _stub_ignore_dlg(monkeypatch)
    session.ignoreRowsRequested.emit(rows, "session")
    assert given == [(["a.log"], ["build"])]  # 对话框预填选中项 relpath
    assert session.rules.exclude_globs == ("a.log",)
    assert session.rules.exclude_dir_globs == ("build",)
    assert reruns == [1]
    opts = mw.load_options()
    assert opts["folder/exclude_globs"] == ""
    assert opts["folder/exclude_dir_globs"] == ""


def test_ignore_rows_user_level_persists_to_new_sessions(qapp, monkeypatch, tmp_path):
    """用户级:落 QSettings + 当前会话即时生效;之后新建会话快照仍有效。"""
    w, session = _mw_folder_session(qapp, monkeypatch, tmp_path)
    reruns: list = []
    session.rerunRequested.connect(lambda: reruns.append(1))
    rows = [
        AlignedRow("a.log", "a.log", False, EntryStatus.DIFFERENT,
                   _vfs("a.log"), _vfs("a.log")),
        AlignedRow("build", "build", True, EntryStatus.LEFT_ONLY, _vfs("build", True), None),
    ]
    _stub_ignore_dlg(monkeypatch)
    session.ignoreRowsRequested.emit(rows, "user")
    opts = mw.load_options()
    assert opts["folder/exclude_globs"] == "a.log"
    assert opts["folder/exclude_dir_globs"] == "build"
    assert session.rules.exclude_globs == ("a.log",)  # 当前会话即时生效
    assert reruns == [1]
    lp2 = tmp_path / "l2"
    rp2 = tmp_path / "r2"
    write_tree(lp2, {"x.txt": "1"})
    write_tree(rp2, {"x.txt": "1"})
    w._create_folder_session(str(lp2), str(rp2))
    s2 = w._sessions[1]
    assert s2.rules.exclude_globs == ("a.log",)  # 新会话快照读到用户级
    assert s2.rules.exclude_dir_globs == ("build",)


def test_ignore_rows_pattern_edited(qapp, monkeypatch, tmp_path):
    """样式确认对话框改写:build → **/build 按新样式生效(非原 relpath)。"""
    w, session = _mw_folder_session(qapp, monkeypatch, tmp_path)
    reruns: list = []
    session.rerunRequested.connect(lambda: reruns.append(1))
    row = AlignedRow("build", "build", True, EntryStatus.LEFT_ONLY,
                     _vfs("build", True), None)
    _stub_ignore_dlg(monkeypatch, dirs=["**/build"])
    session.ignoreRowsRequested.emit([row], "session")
    assert session.rules.exclude_dir_globs == ("**/build",)
    assert reruns == [1]


def test_ignore_rows_cancel_noop(qapp, monkeypatch, tmp_path):
    """对话框取消 → 零变更(不落规则、不重扫)。"""
    w, session = _mw_folder_session(qapp, monkeypatch, tmp_path)
    reruns: list = []
    session.rerunRequested.connect(lambda: reruns.append(1))
    row = AlignedRow("build", "build", True, EntryStatus.LEFT_ONLY,
                     _vfs("build", True), None)
    _stub_ignore_dlg(monkeypatch, cancel=True)
    session.ignoreRowsRequested.emit([row], "user")
    assert session.rules.exclude_dir_globs == ()
    assert mw.load_options()["folder/exclude_dir_globs"] == ""
    assert reruns == []


def test_ignore_rows_ignored_rows_noop(qapp, monkeypatch, tmp_path):
    """全 IGNORED 行组:不可再忽略 → 不弹对话框、不改 rules、不重扫。"""
    w, session = _mw_folder_session(qapp, monkeypatch, tmp_path)
    reruns: list = []
    session.rerunRequested.connect(lambda: reruns.append(1))
    ig = AlignedRow("a.log", "a.log", False, EntryStatus.IGNORED,
                    _vfs("a.log"), _vfs("a.log"))
    _stub_ignore_dlg(monkeypatch)
    session.ignoreRowsRequested.emit([ig], "session")
    assert reruns == []
    assert session.rules.exclude_globs == ()
