import unittest
import numpy as np
from app.modules.passport_photo import photo as P


class DressFit(unittest.TestCase):
    def setUp(self):
        self.face = P.FaceInfo((116, 80, 180, 300))
        self.pic = np.full((531, 413, 3), (91, 123, 155), np.uint8)
        self.bg = np.full_like(self.pic, 255)
        yy, xx = np.indices(self.pic.shape[:2])
        self.mask = (((xx - 206) / 90)**2 + ((yy - 230) / 150)**2 < 1).astype(np.float32)

    def render(self, style, **kwargs):
        return P.put_dress(self.pic, self.face, style, self.mask, self.mask, self.mask, self.bg, **kwargs)

    def test_all_collars(self):
        for style in list(P.DRESSES)[1:]:
            with self.subTest(style=style):
                out = self.render(style)
                self.assertTrue(np.array_equal(out[self.mask == 1], self.pic[self.mask == 1]))
                self.assertFalse((out[375:402, 200:212].min(axis=2) == 255).any())

    def test_striped_tie(self):
        for size, side, down in [(1, 0, 0), (0.8, -0.05, 0.04), (1.2, 0.04, -0.03)]:
            out = self.render("Navy coat, striped tie", size=size, side=side, down=down)
            b, g, r = out.astype(float).transpose(2, 0, 1)
            tie = (r > g + 65) | (b > g + 65)
            y, x = np.where(tie)
            self.assertLess(abs(y.min() - (380 + (0.06 + down) * 300)), 8)
            self.assertLess(abs(x.mean() - (206 + side * 300)), 6)
