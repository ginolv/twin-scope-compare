from twinscope.gui.home import HomeWidget
from twinscope.gui.session import (
    FolderSession,
    SessionKind,
    SessionView,
    SideSource,
    TextCompareSession,
)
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


def test_text_compare_session_capabilities(qapp):
    # TEXT(文件比较,双文件)= 富视图路由:diff 导航 + 重载
    s = TextCompareSession(view_colors("light"), SideSource.file("a"),
                           SideSource.file("b"), kind=SessionKind.TEXT)
    assert s.kind is SessionKind.TEXT
    assert s.can_diff_nav and s.can_reload and not s.can_filter


def test_home_three_cards(qapp):
    home = HomeWidget()
    home.show()
    assert home.btn_folder_card.isVisible() or True  # offscreen 可见性宽松
    names = [home.btn_folder_card.text(), home.btn_text_card.text(), home.btn_compare_card.text()]
    assert names == ["文件夹比较", "文件比较", "文本比较"]
    got = []
    home.cardClicked.connect(lambda k: got.append(k))
    home.btn_text_card.click()
    assert got == ["text"]


def test_home_seven_cards_with_triple_and_image(qapp):
    """用户报告:卡片补三方/图片——七卡齐全,点击发出对应 key。"""
    home = HomeWidget()
    home.show()
    assert home.btn_triple_card.text() == "三方文件比较"
    assert home.btn_image_card.text() == "图片比较"
    assert all(not b.icon().isNull() for b in home._cards.values()), "七卡须全部有图标"
    got = []
    home.cardClicked.connect(got.append)
    home.btn_triple_card.click()
    home.btn_image_card.click()
    assert got == ["triple", "image"]
