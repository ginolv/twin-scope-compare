"""最近对比会话测试(五期):记录/去重/重开分派/文件菜单子菜单/首页面板。"""
from twinscope.gui.session import SessionKind, SideSource
from twinscope.gui import main_window as mw
from tests.gui.helpers import make_mw, two_files, write_tree


def test_push_load_roundtrip_and_dedupe():
    mw.push_recent_session({"kind": "folder", "l": "/a", "r": "/b"})
    mw.push_recent_session({"kind": "text", "l": "/c", "r": "/d"})
    mw.push_recent_session({"kind": "folder", "l": "/a", "r": "/b"})  # 重复 → 置顶去重
    recs = mw.load_recent_sessions()
    assert [r["kind"] for r in recs] == ["folder", "text"]
    assert recs[0] == {"kind": "folder", "l": "/a", "r": "/b"}


def test_load_skips_corrupted_entries(monkeypatch):
    mw._settings().setValue("recents/sessions", ["{bad json", '{"kind": "hex", "l": "x", "r": "y"}'])
    recs = mw.load_recent_sessions()
    assert len(recs) == 1 and recs[0]["kind"] == "hex"


def test_session_label():
    assert mw.session_label({"kind": "folder", "l": "/x/proj", "r": "/y/proj"}) == "文件夹:proj ⇄ proj"
    assert mw.session_label({"kind": "triple", "a": "/a", "b": "/b", "c": "/c"}) == "三方:a / b / c"
    assert mw.session_label({"kind": "text_compare", "l": "/p/1.py", "r": "/p/2.py"}) == "文本:1.py ⇄ 2.py"
    assert mw.session_label({}).startswith("?:")  # 脏记录不崩


def test_folder_session_recorded_and_reopened(qapp, monkeypatch, tmp_path):
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"a.txt": "1"})
    write_tree(rp, {"a.txt": "1"})
    w = make_mw(qapp, monkeypatch)
    w._create_folder_session(str(lp), str(rp))
    assert mw.load_recent_sessions() == [{"kind": "folder", "l": str(lp), "r": str(rp)}]
    # 重开 → 新标签
    n = len(w._sessions)
    w._reopen_session({"kind": "folder", "l": str(lp), "r": str(rp)})
    assert len(w._sessions) == n + 1
    assert w._sessions[-1].left_root == str(lp)


def test_text_session_recorded_only_for_file_sources(qapp, monkeypatch, tmp_path):
    a, b = two_files(tmp_path)
    w = make_mw(qapp, monkeypatch)
    w._create_text_session(SideSource.file(a), SideSource.file(b), kind=SessionKind.TEXT)
    assert mw.load_recent_sessions() == [{"kind": "text", "l": a, "r": b}]
    # clipboard 来源不可重开 → 不入列
    w._create_text_session(SideSource.clipboard("x"), SideSource.clipboard("y"))
    assert len(mw.load_recent_sessions()) == 1
    # 重开文件会话
    w._reopen_session({"kind": "text", "l": a, "r": b})
    assert w._sessions[-1].kind is SessionKind.TEXT


def test_reopen_invalid_paths_no_session(qapp, monkeypatch):
    w = make_mw(qapp, monkeypatch)
    w._reopen_session({"kind": "folder", "l": "/no/such", "r": "/no/such2"})
    assert w._sessions == []


def test_recent_menu_rebuild_and_clear(qapp, monkeypatch, tmp_path):
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"a.txt": "1"})
    write_tree(rp, {"a.txt": "1"})
    w = make_mw(qapp, monkeypatch)
    w._create_folder_session(str(lp), str(rp))
    a2, b2 = two_files(tmp_path)
    w._create_text_session(SideSource.file(a2), SideSource.file(b2), kind=SessionKind.TEXT)
    w._refresh_recent_menu()
    acts = w.m_recent.actions()
    assert acts[0].text() == "文件:a.txt ⇄ b.txt"  # 最新在前
    assert acts[1].text() == "文件夹:l ⇄ r"  # 目录条目显示目录名
    assert any(a.isSeparator() for a in acts)
    assert acts[-1].text() == "清除最近会话"
    # 空/清除态
    acts[-1].trigger()
    assert mw.load_recent_sessions() == []
    w._refresh_recent_menu()
    acts2 = w.m_recent.actions()
    assert len(acts2) == 1 and not acts2[0].isEnabled()
    assert "暂无" in acts2[0].text()


def test_recent_menu_action_triggers_reopen(qapp, monkeypatch, tmp_path):
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"a.txt": "1"})
    write_tree(rp, {"a.txt": "1"})
    mw.push_recent_session({"kind": "folder", "l": str(lp), "r": str(rp)})
    w = make_mw(qapp, monkeypatch)
    w._refresh_recent_menu()
    w.m_recent.actions()[0].trigger()  # 点击菜单项 → 重开会话
    assert len(w._sessions) == 1
    assert w._sessions[0].left_root == str(lp)


def test_home_recent_panel(qapp, monkeypatch, tmp_path):
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"a.txt": "1"})
    write_tree(rp, {"a.txt": "1"})
    w = make_mw(qapp, monkeypatch)
    recs = [{"kind": "folder", "l": str(lp), "r": str(rp)}]
    w.home.set_recent_sessions(recs)
    assert w.home.recent_header.isVisibleTo(w.home)
    assert len(w.home._recent_btns) == 1
    got = []
    w.home.recentClicked.connect(lambda r: got.append(r))
    w.home._recent_btns[0].click()
    assert got == recs  # 整条记录上抛
    w.home.set_recent_sessions([])
    assert not w.home.recent_header.isVisibleTo(w.home)
    assert w.home._recent_btns == []


def test_home_panel_refreshed_when_back_to_home(qapp, monkeypatch, tmp_path):
    """关光标签回首页时面板按当前持久化记录刷新(新建会话先于关窗)。"""
    lp = tmp_path / "l"
    rp = tmp_path / "r"
    write_tree(lp, {"a.txt": "1"})
    write_tree(rp, {"a.txt": "1"})
    w = make_mw(qapp, monkeypatch)
    w._create_folder_session(str(lp), str(rp))  # 构造后初始面板为空(无历史)
    assert w.home._recent_btns == []
    while w._sessions:
        w._close_session(w.tabs.indexOf(w._sessions[0]))
    assert w.stack.currentWidget() is w.home
    assert len(w.home._recent_btns) == 1  # 回首页刷新
    assert w.home._recent_btns[0].toolTip() == f"{lp}\n{rp}"
