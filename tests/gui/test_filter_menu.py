import time

from twinscope.gui import main_window as mw


def _wait_until(pred, qapp, timeout_s: float = 10.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        qapp.processEvents()
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("等待超时")


def _mk(root, files):
    import os

    for rel, content in files.items():
        p = os.path.join(str(root), *rel.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)


def test_filter_menu_applies_to_current_folder_session(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"same.txt": "1", "diff.txt": "x"})
    _mk(r, {"same.txt": "1", "diff.txt": "y"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    session = w._sessions[0]
    _wait_until(lambda: session.folder_view.model().rowCount() == 2, qapp)
    w.act_f_same.setChecked(False)  # 视图菜单动作 → toggled → _apply_filter_menu
    qapp.processEvents()
    m = session.folder_view.model()
    names = [m.data(m.index(row, 0)) for row in range(m.rowCount())]
    assert names == ["diff.txt"]
    assert session.filter_state == (False, True, True, True)


def test_filter_state_syncs_on_tab_change(qapp, tmp_path):
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1"})
    _mk(r, {"a.txt": "2"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    session = w._sessions[0]
    _wait_until(lambda: session.folder_view.model().rowCount() == 1, qapp)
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
    l = tmp_path / "l"
    r = tmp_path / "r"
    _mk(l, {"a.txt": "1"})
    _mk(r, {"a.txt": "1"})
    w = mw.MainWindow()
    w.show()
    w._create_folder_session(str(l), str(r))
    _wait_until(lambda: w._sessions[0].folder_view.model().rowCount() == 1, qapp)
    w.act_f_same.setChecked(False)
    w.stack.setCurrentWidget(w.home)
    assert not w.act_f_same.isEnabled()
    assert w.act_f_same.isChecked() is True
    # 回到 tabs → 恢复该会话的过滤上下文
    w.stack.setCurrentWidget(w.tabs)
    assert w.act_f_same.isEnabled()
    assert w.act_f_same.isChecked() is False
    assert w._sessions[0].filter_state == (False, True, True, True)
