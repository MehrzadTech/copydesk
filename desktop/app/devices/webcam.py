"""USB webcam on a document stand, or the PC's camera for passport photos (OpenCV)."""
from __future__ import annotations

import sys

import cv2
import numpy as np


def _backend() -> int:
    return cv2.CAP_DSHOW if sys.platform.startswith("win") else cv2.CAP_ANY


def list_cameras(max_index: int = 4) -> list[int]:
    found = []
    for i in range(max_index):
        cap = cv2.VideoCapture(i, _backend())
        ok = cap.isOpened() and cap.read()[0]
        cap.release()
        if ok:
            found.append(i)
    return found


class Camera:
    def __init__(self, index: int = 0, width: int = 1920, height: int = 1080):
        self.index = index
        self.cap = cv2.VideoCapture(index, _backend())
        if self.cap.isOpened():
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)

    @property
    def ok(self) -> bool:
        return bool(self.cap and self.cap.isOpened())

    def read(self) -> np.ndarray | None:
        if not self.ok:
            return None
        ok, frame = self.cap.read()
        return frame if ok else None

    def close(self) -> None:
        if self.cap:
            self.cap.release()
            self.cap = None
