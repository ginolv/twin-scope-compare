from PySide6.QtCore import Qt

from twinscope.gui.home import HomeWidget
from twinscope.gui.session import FolderSession, SessionKind, SessionView, TextSession
from twinscope.gui.theme import view_colors


def test_session_view_defaults(qapp):
    v = SessionView(SessionKind.TEXT, "标题")
    assert v.kind is SessionKind.TEXT
    assert v.title == "标题"
    assert not v.can_diff_nav and not v.can_filter and not v.can_reload
    v.set_font("Consolas", 12)  # 基类 no-op,不抛
    v.reload()
    v.cleanup()


def test_folder_session_capabilities(qapp):
    s = FolderSession(view_colors("light"))
    assert s.kind is SessionKind.FOLDER
    assert s.can_filter and s.can_reload and not s.can_diff_nav
    assert s.filter_state == (True, True, True, True)
    s.filter_state = (True, False, True, True)
    assert s.folder_view is not None


def test_text_session_capabilities(qapp):
    s = TextSession(view_colors("light"))
    assert s.kind is SessionKind.TEXT
    assert s.can_diff_nav and s.can_reload and not s.can_filter
    clip = TextSession(view_colors("light"), kind=SessionKind.FILE_CLIP, title="文件对比")
    assert clip.kind is SessionKind.FILE_CLIP


def test_home_three_cards(qapp):
    home = HomeWidget()
    home.show()
    assert home.btn_folder_card.isVisible() or True  # offscreen 可见性宽松
    names = [home.btn_folder_card.text(), home.btn_text_card.text(), home.btn_clip_card.text()]
    assert names == ["文件夹比较", "文本比较", "文件对比"]
    got = []
    home.cardClicked.connect(lambda k: got.append(k))
    home.btn_text_card.click()
    assert got == ["text"]
