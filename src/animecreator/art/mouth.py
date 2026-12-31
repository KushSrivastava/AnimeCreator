"""An open mouth that can close: the skin that would be under it, the mouth alone, and the line of the closed mouth."""
import cv2
import numpy as np

from animecreator import images
from animecreator.art import clean, cutout

DIFFERENT, NEAR = 26, 45                                # steps of 255: a line in a face is this far from the skin, and skin at most this far from its middle colour
REACH = 1.45                                            # half boxes from the middle. A mouth that goes on beyond has grown together with something else
STOPS = 9                                               # points of the line of the closed mouth
UPPER = 0.35                                            # where it lies between upper lip and lower lip


def take(picture: np.ndarray, x: float, y: float, w: float, h: float) -> dict | None:
    """`skin`, `lips` and `line` (BGRA), their `box`, and `middle`: the height of the line at even steps across the box.

    None if no mouth is found, or if it cannot be told from what is beside it: then painted skin would spill over the edge of the face.
    """
    more_w, more_h = max(8.0, 0.45 * w), max(8.0, 0.45 * h)
    x0, y0 = max(0, round(x - w / 2 - more_w)), max(0, round(y - h / 2 - more_h))
    x1, y1 = min(picture.shape[1], round(x + w / 2 + more_w)), min(picture.shape[0], round(y + h / 2 + more_h))
    part = picture[y0:y1, x0:x1, :3].astype(np.float32)
    if min(part.shape[:2]) < 8:
        return None
    ys, xs = np.mgrid[y0:y1, x0:x1]
    away_x, away_y = np.abs(xs - x) / (w / 2), np.abs(ys - y) / (h / 2)
    box = (away_x < 1.05) & (away_y < 1.05)
    skin = _skin(part, box)
    if skin is None:
        return None
    different, inner = cv2.GaussianBlur(np.abs(part - skin).max(axis=2), (0, 0), 0.7), (away_x < 0.6) & (away_y < 0.6)
    for limit in (DIFFERENT, 1.6 * DIFFERENT, 2.4 * DIFFERENT):
        shape = _shape(different > limit, inner)
        if shape is None:
            return None
        if not (shape & ((away_x > REACH) | (away_y > REACH))).any():
            break
    else:
        return None
    hole = cv2.dilate(shape.astype(np.uint8), images.disc(3)) > 0
    skin = _skin(part, hole)
    if skin is None:
        return None
    soft = cv2.GaussianBlur(cv2.dilate(hole.astype(np.uint8), images.disc(1)).astype(np.float32), (0, 0), 1.2) * cv2.dilate(hole.astype(np.uint8), images.disc(3))
    soft[hole] = 1
    alpha = images.soft(6, 40, np.abs(part - skin).max(axis=2)).astype(np.float32) * hole
    a = alpha[..., None]
    lips = np.where(a > 0.02, (part - (1 - a) * skin) / np.maximum(a, 0.02), part).clip(0, 255).astype(np.float32)
    columns = np.flatnonzero(shape.any(axis=0))
    top = np.array([np.flatnonzero(shape[:, c])[0] for c in columns])
    low = np.array([np.flatnonzero(shape[:, c])[-1] for c in columns])
    middle = np.polyval(np.polyfit(columns, top + UPPER * (low - top), min(2, len(columns) - 1)), np.clip(np.linspace(0, x1 - x0, STOPS), columns[0], columns[-1]))
    middle = middle.mean() + (middle - middle.mean()) * np.clip((len(columns) / max(1, np.ptp(np.flatnonzero(shape.any(axis=1)))) - 0.7) / 0.6, 0, 1)      # a round mouth closes level
    ink = part[shape][np.argsort(part[shape].sum(axis=1))[:max(1, shape.sum() // 5)]].mean(axis=0)
    line = _stroke(shape.shape, np.linspace(columns[0], columns[-1], 60), lambda x: np.interp(x, np.linspace(0, x1 - x0, STOPS), middle), max(0.8, 0.02 * len(columns)))
    return {"skin": _png(skin, soft), "lips": _png(cutout.bleed(lips, alpha), alpha), "line": _png(np.broadcast_to(ink, part.shape), line), "box": [x0, y0, x1, y1],
            "middle": [round(float(v) + y0, 1) for v in middle]}


def _stroke(size: tuple, along: np.ndarray, height, radius: float) -> np.ndarray:
    """A line like that of a pen: full in the middle, thin at its ends."""
    big = np.zeros((size[0] * 8, size[1] * 8), np.uint8)
    for x, press in zip(along, np.linspace(-1, 1, len(along))):
        cv2.circle(big, (round((x + 0.5) * 8), round((height(x) + 0.5) * 8)), max(2, round(8 * radius * (1 - 0.65 * press ** 2))), 255, -1)
    big = cv2.morphologyEx(big, cv2.MORPH_CLOSE, images.disc(6))
    return cv2.resize(big, size[::-1], interpolation=cv2.INTER_AREA) / 255.0


def _shape(different: np.ndarray, inner: np.ndarray) -> np.ndarray | None:
    """The piece that fills most of the middle of the box, with the teeth and the tongue inside its outline."""
    _, labels = cv2.connectedComponents(different.astype(np.uint8), connectivity=4)
    held = np.bincount(labels[inner], minlength=labels.max() + 1)
    held[0] = 0
    if held.max() < 0.1 * inner.sum():
        return None
    outline = cv2.findContours((labels == held.argmax()).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
    return cv2.drawContours(np.zeros(inner.shape, np.uint8), outline, -1, 1, -1) > 0


def _skin(part: np.ndarray, hole: np.ndarray) -> np.ndarray | None:
    """The colours around the hole, stretched across it. Lines and hair beside it do not count."""
    around = (cv2.dilate(hole.astype(np.uint8), images.disc(9)) > 0) & ~hole
    if around.sum() < 20:
        return None
    middle = np.median(part[around], axis=0)
    known = around & (np.abs(part - middle).max(axis=2) < NEAR)
    known = known & (cv2.erode(known.astype(np.uint8), images.disc(1), borderValue=1) > 0)          # not the soft edge of a line
    if known.sum() < 0.25 * around.sum():
        return None
    return clean._across(part, known, ~known)


def _png(colour: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    return np.dstack([colour, alpha * 255]).round().clip(0, 255).astype(np.uint8)
