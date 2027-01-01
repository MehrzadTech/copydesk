"""Home is the menu: every screen has a tile, and Back and Home always lead out of a screen."""
import json
from pathlib import Path


def here(win):
    return win._current()


def test_home_has_a_tile_with_an_icon_for_every_screen(window):
    from app.ui import icons
    from app.ui.main_window import NAV
    assert here(window) == "home"
    assert set(window.home.tiles) == {k for k, *_ in NAV} <= set(icons.SHAPES)
    for key, tile in window.home.tiles.items():
        window.go("home")
        assert tile.isVisible() and tile.isEnabled()
        tile.click()
        assert here(window) == key


def test_icons_are_drawn():
    from PySide6.QtGui import QColor
    from app.ui import icons
    for name in icons.SHAPES:
        img = icons.pixmap(name, 24, "#2447A8").toImage()
        assert any(QColor(img.pixelColor(x, y)).alpha() > 100 for x in range(img.width()) for y in range(img.height())), name


def test_top_bar_shows_the_shop_on_home_and_back_inside(window):
    assert window.brand.isVisible() and not window.back_btn.isVisible() and not window.home_btn.isVisible()
    assert "Test Photostate" in window.brand_sub.text()
    window.go("ledger")
    assert window.back_btn.isVisible() and window.home_btn.isVisible() and not window.brand.isVisible()
    assert window.title_lbl.text() == "Ledger"
    window.home_btn.click()
    assert here(window) == "home" and window.brand.isVisible()


def test_back_retraces_the_screens(window):
    for key in ("counter", "passport", "portal"):
        window.go(key)
    seen = []
    for _ in range(4):
        window.back_btn.click()
        seen.append(here(window))
    assert seen == ["passport", "counter", "home", "home"]


def test_back_never_sticks_on_a_screen_that_cannot_open(window, monkeypatch):
    window.go("passport")
    window.go("ledger")
    monkeypatch.setattr(window, "_allowed", lambda key: key != "passport")
    window.back()
    assert here(window) == "home"


def test_next_person_starts_on_home(window):
    window.go("ledger")
    window.lock()
    window.signin._check("1234")
    assert here(window) == "home" and not window.trail


def test_menu_is_translated_and_shipped():
    from app.ui.home import SECTIONS
    from app.ui.main_window import NAV
    root = Path(__file__).resolve().parents[1]
    for lang in ("ru", "ur", "sd"):
        d = json.loads((root / "app" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        missing = [t for t in [n for _, n, *_ in NAV] + [s[0] for s in SECTIONS] + ["Home", "Back"] if t not in d]
        assert not missing, (lang, missing)
    assert '"i18n"' in (root / "installer" / "copydesk.spec").read_text(encoding="utf-8")
