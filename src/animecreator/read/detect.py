"""Finds speech bubbles and lettering on a page."""
from dataclasses import dataclass

import cv2
import numpy as np

from animecreator import models

SURE = 0.3
BUBBLE, IN_BUBBLE, FREE = 0, 1, 2                       # what the model calls them


@dataclass(frozen=True)
class TextArea:
    bbox: tuple[int, int, int, int]                     # the letters
    kind: str                                           # bubble or free
    score: float
    bubble: tuple[int, int, int, int] | None = None     # the balloon around them


def share(inner, outer) -> float:
    """How much of `inner` lies in `outer`."""
    wide, high = min(inner[2], outer[2]) - max(inner[0], outer[0]), min(inner[3], outer[3]) - max(inner[1], outer[1])
    return max(0, wide) * max(0, high) / max(1, (inner[2] - inner[0]) * (inner[3] - inner[1]))


class Detector:
    def __init__(self):
        self.model = models.session("detector")

    def _look(self, part: np.ndarray) -> list[tuple]:
        high, wide = part.shape[:2]
        small = cv2.cvtColor(cv2.resize(part, (640, 640), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
        data = small.astype(np.float32).transpose(2, 0, 1)[None] / 255
        labels, boxes, scores = (out[0] for out in self.model.run(None, {"images": data, "orig_target_sizes": np.array([[wide, high]])})[:3])
        return [(int(label), tuple(int(v) for v in np.clip(box, 0, (wide, high, wide, high))), float(score))
                for label, box, score in zip(labels, boxes, scores) if score >= SURE]

    def run(self, page: np.ndarray) -> list[TextArea]:
        """Text areas of a page (BGR). A long strip is looked at in overlapping windows, because the model sees a square."""
        high, wide = page.shape[:2]
        window = high if high <= 2.4 * wide else round(1.5 * wide)
        found, pieces, top = [], [], 0
        while True:
            top = max(0, min(top, high - window))
            for label, (x0, y0, x1, y1), score in self._look(page[top:top + window]):
                cut = y0 < 4 and top > 0 or y1 > window - 4 and top + window < high      # the next window shows all of it
                if x1 - x0 > 3 and y1 - y0 > 3:
                    (pieces if cut else found).append((label, (x0, y0 + top, x1, y1 + top), score))
            if top + window >= high:
                break
            top += round(window * 0.7)
        found += _joined(found, pieces)
        bubbles = _best([f for f in found if f[0] == BUBBLE])
        areas = []
        for label, box, score in _best([f for f in found if f[0] != BUBBLE]):
            around = [b for _, b, _ in bubbles if share(box, b) > 0.7]
            bubble = min(around, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]), default=None)
            areas.append(TextArea(box, "bubble" if bubble or label == IN_BUBBLE else "free", score, bubble))
        taken = [area.bubble for area in areas]
        areas += [TextArea(box, "bubble", score, box) for _, box, score in bubbles       # a balloon whose letters were not seen
                  if box not in taken and not any(share(area.bbox, box) > 0.5 for area in areas)]
        return areas


def _best(found: list[tuple]) -> list[tuple]:
    """The same thing seen twice counts once."""
    kept = []
    for item in sorted(found, key=lambda f: -f[2]):
        if all(share(item[1], other[1]) < 0.6 and share(other[1], item[1]) < 0.6 for other in kept):
            kept.append(item)
    return kept


def _joined(whole: list[tuple], pieces: list[tuple]) -> list[tuple]:
    """Balloons that no window shows as a whole, because they are taller than what two windows share. Their pieces overlap."""
    made = []
    for label, box, score in sorted(pieces, key=lambda p: p[1][1]):
        if any(kind == label and share(box, other) > 0.6 for kind, other, _ in whole):
            continue
        for i, (kind, (x0, y0, x1, y1), sure) in enumerate(made):
            across = min(x1, box[2]) - max(x0, box[0])
            if kind == label and across > 0.6 * min(x1 - x0, box[2] - box[0]) and box[1] < y1 and box[3] > y0:
                made[i] = (label, (min(x0, box[0]), min(y0, box[1]), max(x1, box[2]), max(y1, box[3])), max(sure, score))
                break
        else:
            made.append((label, box, score))
    return made
