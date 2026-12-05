from twinscope.gui import main_window as mw
from tests.gui.helpers import wait_until, write_tree


def _mk(root, files):
    write_tree(root, files)


def test_filter_menu_applies_to_current_folder_session(qapp, tmp_path):
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    _mk(lp, {"same.txt": "1", "diff.txt": "x"})
    _mk(rp, {"same.txt": "1", "diff.txt": "y"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(lp), str(rp))
    session = w._sessions[0]
    wait_until(lambda: session.folder_view.model().rowCount() == 2, qapp)
    w.act_f_same.setChecked(False)  # 视图菜单动作 → toggled → _apply_filter_menu
    qapp.processEvents()
    m = session.folder_view.model()
    names = [m.data(m.index(row, 0)) for row in range(m.rowCount())]
    assert names == ["diff.txt"]
    assert session.filter_state == (False, True, True, True)


def test_filter_state_syncs_on_tab_change(qapp, tmp_path):
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    _mk(lp, {"a.txt": "1"})
    _mk(rp, {"a.txt": "2"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(lp), str(rp))
    session = w._sessions[0]
    wait_until(lambda: session.folder_view.model().rowCount() == 1, qapp)
    session.filter_state = (False, True, True, True)
    w.tabs.setCurrentIndex(w.tabs.indexOf(session))
    w._update_action_context()
    assert w.act_f_same.isChecked() is False
    # 切到非文件夹会话(空)→ 动作禁用且勾选复位
    w.stack.setCurrentWidget(w.home)
    w._update_action_context()
    assert not w.act_f_same.isEnabled()
    assert w.act_f_same.isChecked() is True


def test_filter_actions_disable_when_home_shown(qapp, tmp_path):
    # 真实 UI 路径:stack 切首页即同步,不手动调用 _update_action_context
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    _mk(lp, {"a.txt": "1"})
    _mk(rp, {"a.txt": "1"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(lp), str(rp))
    wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 1, qapp)
    w.act_f_same.setChecked(False)
    w.stack.setCurrentWidget(w.home)
    assert not w.act_f_same.isEnabled()
    assert w.act_f_same.isChecked() is True
    # 回到 tabs → 恢复该会话的过滤上下文
    w.stack.setCurrentWidget(w.tabs)
    assert w.act_f_same.isEnabled()
    assert w.act_f_same.isChecked() is False
    assert w._sessions[0].filter_state == (False, True, True, True)
