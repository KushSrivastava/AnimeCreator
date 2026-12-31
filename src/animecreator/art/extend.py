"""Paints more room around a picture. The picture itself stays as it is, except for a narrow soft seam."""
from dataclasses import dataclass

import cv2
import numpy as np

STEP, BESIDE, INTO = 700, 150, 450                      # pixels: one piece of an edge, what is seen beside it, and how far into the picture


@dataclass(frozen=True)
class Extended:
    image: np.ndarray
    original_box: tuple[int, int, int, int]


def by(picture: np.ndarray, pad: tuple[int, int, int, int], paint) -> Extended:
    """`pad` is left, top, right, bottom."""
    left, top, right, bottom = pad
    high, wide = picture.shape[:2]
    box = (left, top, left + wide, top + high)
    if not any(pad):
        return Extended(picture.copy(), box)
    whole = cv2.copyMakeBorder(picture, top, bottom, left, right, cv2.BORDER_REFLECT_101)
    unknown = np.full(whole.shape[:2], 255, np.uint8)
    unknown[top:top + high, left:left + wide] = 0
    for turns, size in enumerate((top, right, bottom, left)):           # each edge is turned to the top
        if size:
            _top(np.rot90(whole, turns), np.rot90(unknown, turns), size, paint)
    seam = max(2, round(0.015 * min(high, wide)))
    away = cv2.distanceTransform(cv2.copyMakeBorder(np.full((high, wide), 255, np.uint8), 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=0), cv2.DIST_L2, 5)[1:-1, 1:-1]
    if not (left and right):                            # an edge that did not move has no seam
        rows = np.arange(high)[:, None]
        away = np.broadcast_to(np.minimum(rows + 1 if top else high, high - rows if bottom else high), (high, wide))
    part = np.clip((away - 1) / seam, 0, 1)[..., None]
    y0, x0 = top, left
    whole[y0:y0 + high, x0:x0 + wide] = (picture * part + whole[y0:y0 + high, x0:x0 + wide] * (1 - part)).round().astype(np.uint8)
    return Extended(whole, box)


def _top(whole: np.ndarray, unknown: np.ndarray, size: int, paint) -> None:
    """Paint the upper edge piece by piece. Both arrays are views and are changed in place."""
    wide = whole.shape[1]
    for start in range(0, wide, STEP):
        a, b, low = max(0, start - BESIDE), min(wide, start + STEP + BESIDE), min(whole.shape[0], size + INTO)
        part, gap = np.ascontiguousarray(whole[:low, a:b]), np.ascontiguousarray(unknown[:low, a:b])
        s, e = start - a, min(wide, start + STEP) - a
        painted = paint(part, gap)
        whole[:size + 4, start:min(wide, start + STEP)] = painted[:size + 4, s:e]
        unknown[:size, start:min(wide, start + STEP)] = 0


def to_ratio(picture: np.ndarray, ratio: float, paint) -> Extended:
    high, wide = picture.shape[:2]
    if wide / high > ratio:
        more = round(wide / ratio) - high
        return by(picture, (0, more // 2, 0, more - more // 2), paint)
    more = round(high * ratio) - wide
    return by(picture, (more // 2, 0, more - more // 2, 0), paint)
