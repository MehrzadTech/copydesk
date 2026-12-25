import cv2
import numpy as np
import pytest

from app.modules.portal_resize import resize as R
from app.modules.scan_pdf import pages as PG


def noisy(h=1200, w=900):
    rng = np.random.default_rng(1)
    img = rng.integers(0, 255, (h, w, 3), dtype=np.uint8)
    return cv2.GaussianBlur(img, (3, 3), 0)


@pytest.mark.parametrize("max_kb", [20, 50, 100])
def test_jpeg_under_max_kb(max_kb):
    p = R.Preset("X", "photo", 350, 450, 5, max_kb)
    r = R.resize_to_preset(noisy(), p)
    assert (r.width, r.height) == (350, 450)
    assert r.kb <= max_kb


def test_free_size_downscales_to_fit():
    p = R.Preset("X", "document", None, None, 0, 30)
    r = R.resize_to_preset(noisy(2000, 1500), p)
    assert r.kb <= 30 and r.ok


def test_min_kb_reported():
    flat = np.full((450, 350, 3), 255, np.uint8)
    p = R.Preset("X", "photo", 350, 450, 40, 100)
    r = R.resize_to_preset(flat, p)
    assert not r.ok and "at least" in r.message


def test_signature_padded_on_white():
    sig = np.full((100, 600, 3), 200, np.uint8)
    cv2.line(sig, (20, 50), (580, 60), (10, 10, 10), 4)
    out = R.fit_pixels(sig, 400, 200, "pad")
    assert out.shape == (200, 400, 3) and out[0, 0].tolist() == [255, 255, 255]


def test_pdf_kb_target(tmp_path):
    pages = [noisy(1400, 1000) for _ in range(3)]
    out, kb = PG.build_pdf(pages, tmp_path / "s.pdf", max_kb=300)
    assert kb <= 300 and out.exists()


def test_clean_page_modes():
    img = noisy(800, 600)
    for m in PG.MODES:
        assert PG.clean_page(img, m).ndim == 3
