"""Tone presets: full size kept, shadows removed, suggestions sensible, picker drives the copy."""
import cv2
import numpy as np
import pytest

from app.modules import tone


def page_with_shadow():
    img = np.full((1400, 1000, 3), 215, np.uint8)
    img[:, :500] = (150, 150, 150)  # half the page in shadow
    cv2.putText(img, "FORM 42101", (80, 400), cv2.FONT_HERSHEY_SIMPLEX, 3, (30, 30, 30), 8)
    cv2.putText(img, "FORM 42101", (80, 900), cv2.FONT_HERSHEY_SIMPLEX, 3, (30, 30, 30), 8)
    return img


def faded_card():
    rng = np.random.default_rng(3)
    img = np.full((638, 1011, 3), (170, 180, 175), np.uint8)
    cv2.rectangle(img, (40, 160), (300, 520), (140, 150, 145), -1)  # photo area
    cv2.putText(img, "Name Ali", (360, 250), cv2.FONT_HERSHEY_SIMPLEX, 1.6, (120, 125, 120), 3)
    return np.clip(img + rng.normal(0, 3, img.shape), 0, 255).astype(np.uint8)


@pytest.mark.parametrize("pid", [p.id for p in tone.PRESETS])
def test_every_preset_keeps_size_and_type(pid):
    img = page_with_shadow()
    out = tone.apply(img, pid)
    assert out.shape == img.shape and out.dtype == np.uint8


def test_original_and_zero_strength_are_unchanged():
    img = faded_card()
    assert np.array_equal(tone.apply(img, "original"), img)
    assert np.array_equal(tone.apply(img, "vivid", 0.0), img)
    assert np.array_equal(tone.apply(img, "not-a-preset"), img)


def test_whiten_paper_removes_the_shadow_and_keeps_text():
    img = page_with_shadow()
    out = tone.apply(img, "remove_shadow")
    shadow, lit = out[200, 250].mean(), out[200, 750].mean()
    assert abs(shadow - lit) < 12 and shadow > 235
    g = cv2.cvtColor(out, cv2.COLOR_BGR2GRAY)
    assert g.min() < 90  # text still dark


def test_bw_photocopy_is_pure_black_and_white():
    out = tone.apply(page_with_shadow(), "bw_text")
    vals = set(np.unique(out).tolist())
    assert vals <= {0, 255} and 0 in vals and 255 in vals


def test_faded_card_gets_more_contrast():
    img = faded_card()
    out = tone.apply(img, "faded_card")
    spread = lambda x: np.percentile(x, 95) - np.percentile(x, 5)  # noqa: E731
    assert spread(cv2.cvtColor(out, cv2.COLOR_BGR2GRAY)) > spread(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)) * 1.5


def test_strength_blends():
    img = faded_card()
    full, half = tone.apply(img, "vivid", 1.0), tone.apply(img, "vivid", 0.5)
    d_full = np.abs(full.astype(int) - img).mean()
    d_half = np.abs(half.astype(int) - img).mean()
    assert 0.3 * d_full < d_half < 0.7 * d_full


def test_suggestions():
    assert tone.suggest(faded_card(), "card") == "faded_card"
    dark = (faded_card() * 0.35).astype(np.uint8)
    assert tone.suggest(dark, "card") == "dark_photo"
    assert tone.suggest(page_with_shadow(), "page") in ("remove_shadow", "darken_text")


def test_lists_for_cards_and_pages():
    cards = {p.id for p in tone.presets_for("card")}
    pages = {p.id for p in tone.presets_for("page")}
    assert "standard" in cards and "bw_text" not in cards
    assert "bw_text" in pages and "standard" not in pages


def test_picker_applies_choice(qapp):
    from app.ui.tone_picker import TonePicker
    p = TonePicker(None, "card")
    img = faded_card()
    p.set_source(img)
    assert p.preset == "faded_card"  # suggestion used for a new picture
    p._pick("grey_clean", by_hand=True)
    out = p.apply(img)
    assert out.shape == img.shape and np.allclose(out[..., 0], out[..., 1])
    p.set_source(faded_card())  # a hand pick stays for the next picture
    assert p.preset == "grey_clean"
    assert not p.is_colour()
