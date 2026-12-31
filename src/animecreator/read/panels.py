"""Finds the panels of a page: cut along the gutters again and again, and where no straight cut fits, take the separate areas."""
from dataclasses import dataclass

import cv2
import numpy as np

from animecreator import images
from animecreator.read import order

SIZE = 900                                              # pixels of the short side while looking
CLEAR = 0.985                                           # a gutter may have this much of its colour missing: dust, a corner of a bubble
SMALLEST = 0.012                                        # of the page. Anything smaller is a page number or a loose word


@dataclass(frozen=True)
class Panel:
    bbox: tuple[int, int, int, int]
    borderless: bool = False


def _gutter(page: np.ndarray) -> np.ndarray | None:
    """Where the paper between the panels is, as 0 and 1. None when the picture goes up to the edge of the page."""
    high, wide = page.shape[:2]
    rim = max(3, round(min(high, wide) * 0.008))
    sides = [page[:rim], page[-rim:], page[:, :rim], page[:, -rim:]]
    best, share, least = None, 0.0, 0.0
    for side in sides:                                  # a strip often has paper on one side only
        colour = np.median(side.reshape(-1, 3), axis=0)
        parts = [np.mean(np.abs(other.astype(int) - colour).max(axis=2) < 12) for other in sides]
        if np.mean(parts) > share:
            best, share, least = colour, np.mean(parts), min(parts)
    clean = best is not None and (best.min() > 242 or best.max() < 25)
    paper = clean or best is not None and least > 0.1 and np.ptp(best) < 45 and (best.min() > 195 or best.max() < 45)
    if share < (0.3 if paper else 0.85):                # a flat sky at the edge of a full picture is no gutter
        return None
    near = (np.abs(page.astype(int) - best).max(axis=2) < 14).astype(np.uint8)
    _, areas = cv2.connectedComponents(near, connectivity=4)
    outside = np.unique(np.concatenate([areas[0], areas[-1], areas[:, 0], areas[:, -1]]))
    return (np.isin(areas, outside[outside > 0])).astype(np.uint8)


def _runs(clear: np.ndarray) -> list[tuple[int, int]]:
    """The parts between the clear rows or columns."""
    edge = np.flatnonzero(np.diff(np.concatenate([[0], (~clear).astype(int), [0]])))
    return list(zip(edge[::2].tolist(), edge[1::2].tolist()))


def _cut(gutter: np.ndarray, box: tuple, least: int) -> list[tuple]:
    x0, y0, x1, y1 = box
    part = gutter[y0:y1, x0:x1]
    if min(part.shape) < least:
        return [box]
    for axis in (1, 0):
        runs = [run for run in _runs(part.mean(axis=axis) >= CLEAR) if run[1] - run[0] >= least]
        if len(runs) > 1 or runs and runs[0] != (0, part.shape[1 - axis]):
            boxes = [(x0, y0 + a, x1, y0 + b) if axis == 1 else (x0 + a, y0, x0 + b, y1) for a, b in runs]
            return [leaf for box in boxes for leaf in _cut(gutter, box, least)]
    return [box]


def _separate(gutter: np.ndarray, box: tuple, area: float) -> list[tuple]:
    """Areas that touch each other nowhere, for slanted gutters."""
    x0, y0, x1, y1 = box
    ink = cv2.morphologyEx(1 - gutter[y0:y1, x0:x1], cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=4)
    big = [(x0 + x, y0 + y, x0 + x + w, y0 + y + h) for x, y, w, h, size in stats[1:].tolist() if size > area]
    return big if len(big) > 1 else [box]


def find(page: np.ndarray, direction: str) -> list[Panel]:
    """The panels of a page (BGR) in reading order. A page without gutters is one panel."""
    high, wide = page.shape[:2]
    scale = min(1.0, SIZE / min(high, wide))
    small = images.fit(page, round(max(high, wide) * scale))
    gutter = _gutter(small)
    whole = [Panel((0, 0, wide, high), borderless=True)]
    if gutter is None:
        return whole
    rows, columns = small.shape[:2]
    least = max(6, round(min(rows, columns) * 0.03))
    area = SMALLEST * min(rows, columns) ** 2
    boxes = [leaf for box in _cut(gutter, (0, 0, columns, rows), least) for leaf in _separate(gutter, box, area)]
    boxes = [b for b in boxes if (b[2] - b[0]) * (b[3] - b[1]) > area and gutter[b[1]:b[3], b[0]:b[2]].mean() < 0.9]
    if not boxes:
        return whole
    found = []
    for i in order.sort(boxes, direction, (columns, rows)):
        x0, y0, x1, y1 = boxes[i]
        found.append(Panel((round(x0 / columns * wide), round(y0 / rows * high), round(x1 / columns * wide), round(y1 / rows * high)),
                           _open_edge(gutter, boxes[i])))
    return found


def _open_edge(gutter: np.ndarray, box: tuple) -> bool:
    """Whether the picture fades into the paper, so that its edge is no straight line."""
    x0, y0, x1, y1 = box
    edge = max(2, round(min(x1 - x0, y1 - y0) * 0.01))
    part = gutter[y0:y1, x0:x1]
    rim = np.concatenate([part[:edge].ravel(), part[-edge:].ravel(), part[:, :edge].ravel(), part[:, -edge:].ravel()])
    return bool(rim.mean() > 0.25)
