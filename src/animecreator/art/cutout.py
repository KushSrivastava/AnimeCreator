"""Finds the exact shape of a figure, from a model or from an outline that a reader has drawn, and says how much it can be trusted."""
import cv2
import numpy as np

from animecreator import images


def shape(size: tuple, outlines: list) -> np.ndarray:
    mask = np.zeros(size, np.uint8)
    for outline in outlines:
        cv2.fillPoly(mask, [np.array(outline, np.float32).round().astype(np.int32)], 255)
    return mask


def trace(picture: np.ndarray, outline: list, band: int = 9) -> np.ndarray:
    """A rough outline, moved to where the colours really change. Only a narrow band around it may change."""
    x, y, w, h = cv2.boundingRect(np.array(outline, np.float32))
    x0, y0, x1, y1 = max(0, x - 40), max(0, y - 40), min(picture.shape[1], x + w + 40), min(picture.shape[0], y + h + 40)
    rough = shape(picture.shape[:2], [outline])[y0:y1, x0:x1]
    sure, maybe = cv2.erode(rough, images.disc(band), borderValue=255), cv2.dilate(rough, images.disc(band))
    marks = np.full(rough.shape, cv2.GC_BGD, np.uint8)
    marks[maybe > 0], marks[rough > 0], marks[sure > 0] = cv2.GC_PR_BGD, cv2.GC_PR_FGD, cv2.GC_FGD
    if min(w, h) > 60 and (sure > 0).any() and (maybe == 0).any():
        cv2.setRNGSeed(1)                               # the same picture always gives the same outline
        cv2.grabCut(np.ascontiguousarray(picture[y0:y1, x0:x1]), marks, None, np.zeros((1, 65)), np.zeros((1, 65)), 3, cv2.GC_INIT_WITH_MASK)
    result = np.zeros(picture.shape[:2], np.uint8)
    result[y0:y1, x0:x1] = cv2.medianBlur(np.isin(marks, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8) * 255, 5)
    return result


def alpha(picture: np.ndarray, box: list, find, outline=(), plus=(), minus=(), points=()) -> np.ndarray:
    """0 to 1 for each pixel. All places are pixels of the picture."""
    size = picture.shape[:2]
    result = np.zeros(size, np.float32)
    if not outline:
        x0, y0, x1, y1 = box
        sure = find(picture[y0:y1, x0:x1], box) / 255.0
        seen = _own_part(images.soft(0.2, 0.8, sure).astype(np.float32), [(x - x0, y - y0) for x, y in points])
        result[y0:y1, x0:x1] = _solid(seen, sure)
    for part in [*outline, *plus]:
        result = np.maximum(result, cv2.GaussianBlur(trace(picture, part), (0, 0), 1.1) / 255.0)
    if len(minus):                                      # a little of it stays under what lies in front
        front = cv2.erode(shape(size, minus), images.disc(4), borderValue=255)
        result = result * (1 - cv2.GaussianBlur(front, (0, 0), 1.5) / 255.0)
    return result


def _solid(seen: np.ndarray, sure: np.ndarray) -> np.ndarray:
    """Well inside a body a doubtful spot is body too. Only what is clearly background, as between arm and hip, stays open."""
    whole = np.zeros(seen.shape, np.uint8)
    cv2.drawContours(whole, cv2.findContours((seen > 0.5).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], -1, 255, -1)
    inside = cv2.GaussianBlur(cv2.erode(whole, images.disc(7), borderValue=255), (0, 0), 2) / 255.0
    return np.maximum(seen, images.soft(0.08, 0.35, sure) * inside).astype(np.float32)


def _own_part(seen: np.ndarray, points: list) -> np.ndarray:
    """Without the crumbs, and without a neighbour who reaches into the box: what holds the known points, or the largest piece."""
    near = cv2.dilate((seen > 0.3).astype(np.uint8), images.disc(max(4, round(0.02 * max(seen.shape)))))      # a collar or a belt can part a body
    count, labels, stats, _ = cv2.connectedComponentsWithStats(near)
    if count < 3:
        return seen
    held = {labels[int(y), int(x)] for x, y in points if 0 <= int(y) < seen.shape[0] and 0 <= int(x) < seen.shape[1]} - {0}
    largest = 1 + int(stats[1:, cv2.CC_STAT_AREA].argmax())
    keep = np.isin(labels, list(held or {largest})).astype(np.uint8)
    return seen * (keep > 0)


def score(alpha: np.ndarray, box: list, points: list = (), chest: tuple | None = None) -> float:
    """0 to 1. A good cut-out fills a fair part of its box, has a sharp edge, holds the face and the chest and does not end in a straight line with its box."""
    x0, y0, x1, y1 = box
    part = alpha[y0:y1, x0:x1]
    solid = (part > 0.5).astype(np.uint8)
    share = float(solid.mean())
    if share < 0.06 or share > 0.97:
        return 0.0
    edge = max(1.0, sum(cv2.arcLength(c, True) for c in cv2.findContours(solid, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]))
    width = float(((part > 0.1) & (part < 0.9)).sum()) / edge           # how many pixels wide the uncertain edge is
    sharp = float(np.clip(1 - (width - 6) / 18, 0, 1))
    near = cv2.dilate((alpha > 0.5).astype(np.uint8), images.disc(6))

    def held(x, y):
        return near[min(alpha.shape[0] - 1, max(0, int(y))), min(alpha.shape[1] - 1, max(0, int(x)))] > 0
    if chest and not held(*chest):                      # a head would move and its body stay behind
        return 0.0
    inside = [held(x, y) for x, y in points]
    sides = {0: solid[:, 1], 1: solid[1], 2: solid[:, -2], 3: solid[-2]}
    ends = (0, 0, alpha.shape[1], alpha.shape[0])                       # where the picture ends, a figure may end as well
    cut = max([float(line.mean()) for i, line in sides.items() if abs(box[i] - ends[i]) > 3], default=0.0)
    sharp *= float(np.clip(1 - (cut - 0.16) / 0.2, 0, 1))
    return round(sharp * (sum(inside) / len(inside) if inside else 0.9), 3)


def bleed(colour: np.ndarray, alpha: np.ndarray, least: float = 0.03) -> np.ndarray:
    """Carry the colours of the edge outwards, so that no black or white shows when the picture is resized."""
    solid = (alpha > least).astype(np.float32)
    spread, weight = colour * solid[..., None], solid.copy()
    for size in (2, 6, 18, 60):
        blurred, amount = cv2.GaussianBlur(spread, (0, 0), size), cv2.GaussianBlur(weight, (0, 0), size)
        empty = weight < 0.5
        spread[empty] = blurred[empty] / np.maximum(amount[empty], 1e-4)[:, None]
        weight[empty & (amount > 1e-3)] = 1
    return spread
