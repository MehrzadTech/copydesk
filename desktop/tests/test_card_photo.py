"""Cards in ordinary phone photos: held in a hand, at any angle, with anything behind them."""
import cv2
import numpy as np
import pytest

from app.modules.cnic_copy import detect
from card_photos import busy_background, card_in_hand, made_up_card


def off_by(corners, true):
    return min(np.linalg.norm(np.roll(corners, k, axis=0) - true, axis=1).max() for k in range(4))


@pytest.mark.parametrize("seed", range(12))
def test_card_in_hand_is_cut_out(seed):
    img, true = card_in_hand(seed)
    c, _ = detect.find_card(img, "ID-1")
    assert c is not None and off_by(c, true) < 20  # photo is 1600 px wide


@pytest.mark.parametrize("angle", [0, 45, 90, 135, 180, 270])
def test_any_angle(angle):
    img, true = card_in_hand(3, angle)
    r = detect.process_card(img)
    assert r.found and off_by(r.corners, true) < 20
    assert r.image.shape[1] > r.image.shape[0]


def test_photo_without_a_card():
    wrong = [s for s in range(12) if detect.find_card(busy_background(np.random.default_rng(1000 + s)), "ID-1")[0] is not None]
    assert len(wrong) <= 2


def test_picture_cropped_before_is_kept_whole():
    r = detect.process_card(made_up_card(), "ID-1")
    assert r.found and r.corners[2] == pytest.approx([855, 539])


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_portrait_side_comes_out_upright_and_back_follows(angle):
    img, _ = card_in_hand(5, angle, portrait=True)
    r = detect.process_card(img, "ID-1")
    straight = cv2.resize(made_up_card(portrait=True), r.image.shape[1::-1])

    def diff(a):
        return np.abs(a.astype(int) - straight).mean()
    assert diff(r.image) < diff(cv2.rotate(r.image, cv2.ROTATE_180))
    back, _ = card_in_hand(6, angle)
    b = detect.process_card(back, "ID-1", turned=r.turned)
    straight = cv2.resize(made_up_card(), r.image.shape[1::-1])
    assert diff(b.image) < diff(cv2.rotate(b.image, cv2.ROTATE_180))


def test_corners_set_by_hand(qapp):
    from app.ui.corner_dialog import CornerDialog, usable
    img, true = card_in_hand(1, 0)
    d = CornerDialog(img, None)
    d.view.resize(800, 600)
    for i, c in enumerate(true):  # dots start as tl tr br bl
        d.view.drag = i
        d.view.corners[i] = d.view.to_photo(d.view.to_screen(c))
    d._ok()
    assert d.corners == pytest.approx(true, abs=2)
    r = detect.process_card(img, "ID-1", corners=d.corners)
    assert r.found and r.corners == pytest.approx(true, abs=2)
    assert not usable(np.array([[0, 0], [100, 0], [200, 0], [300, 0]], np.float32))


def tilted(size_mm, tilt, turn, f=0.75, seed=0):
    """Corners and photo of a flat card seen by a phone camera from `tilt` degrees off straight above."""
    w, h = 1600, 1200
    pts = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]]) * np.array(size_mm) / 2
    t, a = np.radians(tilt), np.radians(turn)
    pts = pts @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
    z = 2.0 * max(size_mm) + pts[:, 1] * np.sin(t)
    p = np.stack([pts[:, 0], pts[:, 1] * np.cos(t)], 1) / z[:, None] * f * w + (w / 2, h / 2)
    img = busy_background(np.random.default_rng(seed), w, h)
    m = cv2.getPerspectiveTransform(np.array([[0, 0], [856, 0], [856, 540], [0, 540]], np.float32), p.astype(np.float32))
    mask = cv2.warpPerspective(np.full((540, 856), 255, np.uint8), m, (w, h))
    img[mask > 0] = cv2.warpPerspective(made_up_card(), m, (w, h))[mask > 0]
    return img


@pytest.mark.parametrize("size, kind", [((85.6, 54.0), "ID-1"), ((125.0, 88.0), "ID-3"), ((90.0, 72.0), "custom")])
@pytest.mark.parametrize("tilt, turn", [(0, 0), (15, 90), (25, 0), (25, 90)])
def test_any_id_gets_its_own_size(size, kind, tilt, turn):
    if kind == "custom" and tilt > 15:
        pytest.skip("a nearly square card at a steep angle is left to Set corners by hand")
    r = detect.process_card(tilted(size, tilt, turn))
    assert r.found and r.kind == kind
    assert r.size_mm[0] / r.size_mm[1] == pytest.approx(size[0] / size[1], rel=0.05)
    assert r.image.shape[1] / r.image.shape[0] == pytest.approx(r.size_mm[0] / r.size_mm[1], rel=0.01)
