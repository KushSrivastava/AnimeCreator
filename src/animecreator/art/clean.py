"""Takes the lettering out of a panel. Balloons go completely, with their tails, and what was behind them is painted. All other pixels stay."""
from dataclasses import dataclass

import cv2
import numpy as np

from animecreator import images

NEAR, SEAM = 16, 6                                      # colour steps that still are the balloon's own colour; pixels of soft edge
SMOOTH, ROUGH = 1.6, 3.6                                # how strong the texture beside a hole is: below, only tones are drawn on; above, the model's painting is used


@dataclass(frozen=True)
class Area:
    """Lettering in pixels of the picture: its box, its lines, and the balloon around it."""
    text: list
    lines: list
    bubble: list | None
    kind: str


@dataclass(frozen=True)
class CleanResult:
    image: np.ndarray
    mask: np.ndarray                                    # 255 where something may have changed


def _inside(box, shape, more: int = 0) -> tuple[int, int, int, int]:
    x0, y0, x1, y1 = (round(v) for v in box)
    return max(0, x0 - more), max(0, y0 - more), min(shape[1], x1 + more), min(shape[0], y1 + more)


def fill(picture: np.ndarray, mask: np.ndarray, paint) -> CleanResult:
    """Paint the masked parts and join them softly. `paint(picture, mask)` gives a picture that is right in and just around the mask."""
    if not mask.any():
        return CleanResult(picture.copy(), mask)
    soft = cv2.GaussianBlur(cv2.dilate(mask, images.disc(SEAM // 2)), (0, 0), SEAM / 3)
    soft[mask > 0] = 255
    part = soft[..., None] / 255.0
    painted = _in_tone(paint(picture, mask), picture, mask)
    return CleanResult(np.where(soft[..., None] > 0, picture * (1 - part) + painted * part, picture).round().astype(np.uint8), (soft > 0).astype(np.uint8) * 255)


def _in_tone(painted: np.ndarray, picture: np.ndarray, mask: np.ndarray) -> np.ndarray:
    """Take away the step between painting and picture. A model is always a little too dark or too grey, and in a smooth sky that shows
    the shape of what was removed. Where all is smooth around a hole, the tones of its edge simply go on across it."""
    result = painted.astype(np.float32)
    count, labels, boxes, _ = cv2.connectedComponentsWithStats(cv2.dilate(mask, images.disc(20)))
    for i, (x, y, w, h, _) in enumerate(boxes[1:count], 1):
        x0, y0, x1, y1 = _inside((x, y, x + w, y + h), mask.shape, 24)
        here = labels[y0:y1, x0:x1] == i
        hole, part, own = (mask[y0:y1, x0:x1] > 0) & here, picture[y0:y1, x0:x1].astype(np.float32), result[y0:y1, x0:x1]
        unknown = mask[y0:y1, x0:x1] > 0
        beside = (cv2.dilate(hole.astype(np.uint8), images.disc(10)) > 0) & (cv2.dilate(unknown.astype(np.uint8), images.disc(1)) == 0)
        if not beside.any():
            continue
        rim = hole & (cv2.erode(hole.astype(np.uint8), images.disc(6), borderValue=1) == 0)
        outer = _mean(part, beside, 4)
        rough = np.abs(part - _mean(part, ~unknown, 3)).max(axis=2, keepdims=True)
        spread = _across(np.dstack([outer - _mean(own, rim, 4), outer, _mean(rough, beside, 10)]), beside, hole)
        texture = spread[..., 6:]
        grain = np.random.default_rng(1).normal(0, 1, hole.shape).astype(np.float32)[..., None] * np.minimum(texture, SMOOTH)
        share = images.soft(SMOOTH, ROUGH, texture)
        own[hole] = ((own + spread[..., :3].clip(-40, 40)) * share + (spread[..., 3:6] + grain) * (1 - share))[hole]
    return result.clip(0, 255)


def _mean(picture: np.ndarray, where: np.ndarray, size: float) -> np.ndarray:
    """The local mean of the chosen pixels only."""
    weight = where.astype(np.float32)
    total = cv2.GaussianBlur(picture * weight[..., None], (0, 0), size)
    return (total if total.ndim == 3 else total[..., None]) / np.maximum(cv2.GaussianBlur(weight, (0, 0), size), 1e-4)[..., None]


def _across(values: np.ndarray, known: np.ndarray, hole: np.ndarray) -> np.ndarray:
    """Values from the edge of a hole, stretched across it like a skin."""
    high, wide = hole.shape
    scale = min(1.0, 360 / max(high, wide))
    size = (max(2, round(wide * scale)), max(2, round(high * scale)))
    weight = cv2.resize(known.astype(np.float32), size, interpolation=cv2.INTER_AREA)
    small = cv2.merge([cv2.resize(channel * known, size, interpolation=cv2.INTER_AREA) for channel in cv2.split(values.astype(np.float32))])
    held = weight > 0.05
    small = np.where(held[..., None], small / np.maximum(weight, 1e-4)[..., None], 0)

    def coarse(v, w):
        if min(w.shape) <= 2 or (w > 0.05).all():
            return v / np.maximum(w, 1e-4)[..., None]
        below = coarse(cv2.merge([cv2.pyrDown(c) for c in cv2.split(v)]), cv2.pyrDown(w))
        above = cv2.merge([cv2.pyrUp(c, dstsize=(w.shape[1], w.shape[0])) for c in cv2.split(below)])
        return np.where((w > 0.05)[..., None], v / np.maximum(w, 1e-4)[..., None], above)
    skin = coarse(small * held[..., None], held.astype(np.float32)).astype(np.float32)
    ring = np.array([[0, 0.25, 0], [0.25, 0, 0.25], [0, 0.25, 0]], np.float32)
    for _ in range(200):
        skin = np.where(held[..., None], small, cv2.filter2D(skin, -1, ring, borderType=cv2.BORDER_REPLICATE)).astype(np.float32)
    return cv2.merge([cv2.resize(channel, (wide, high), interpolation=cv2.INTER_LINEAR) for channel in cv2.split(skin)])


def go_on(result: CleanResult, things: list[tuple]) -> CleanResult:
    """Draw things on behind what was removed: (outline, width of its line, colour of the line), from far to near. Only removed parts change."""
    picture, removed = result.image.astype(np.float32), (result.mask > 0).astype(np.uint8)
    if not removed.any():
        return result
    inner = (cv2.distanceTransform(removed, cv2.DIST_L2, 5) / 5).clip(0, 1)
    for outline, line, ink in things:
        points = [np.round(np.array(outline, np.float32) * 16).astype(np.int32)]
        body, edge = np.zeros(removed.shape, np.uint8), np.zeros(removed.shape, np.uint8)
        if len(outline) > 2:
            cv2.fillPoly(body, points, 255, cv2.LINE_AA, 4)
        if line:
            cv2.polylines(edge, points, True, 255, max(1, round(line)), cv2.LINE_AA, 4)
        hidden = (body > 127) & (removed > 0)
        if hidden.any():
            x, y, w, h = cv2.boundingRect(hidden.astype(np.uint8))
            x0, y0, x1, y1 = _inside((x, y, x + w, y + h), removed.shape, 30)
            here = (slice(y0, y1), slice(x0, x1))
            part, hole = result.image[here].astype(np.float32), hidden[here]
            seen = (cv2.erode(body, images.disc(3))[here] > 250) & (removed[here] == 0) & (cv2.dilate(hole.astype(np.uint8), images.disc(24)) > 0)
            light = part.max(axis=2)
            if seen.any():
                seen &= light > 0.6 * np.median(light[seen])                # without drawn lines and letters
                tones = _across(_mean(part, seen, 3), seen, hole)
                share = (cv2.GaussianBlur(body, (0, 0), 7) if not line else body)[here].astype(np.float32) / 255 * inner[here]
                picture[here] += (tones - picture[here]) * share[..., None]
        if line:
            colour = np.array([int(ink[i:i + 2], 16) for i in (5, 3, 1)], np.float32)
            picture += (colour - picture) * (edge / 255 * inner)[..., None]
    return CleanResult(np.where(removed[..., None] > 0, picture.round().clip(0, 255), result.image).astype(np.uint8), result.mask)


def _seen(box, shape) -> bool:
    x0, y0, x1, y1 = _inside(box, shape)
    return x1 > x0 and y1 > y0


def lettering(picture: np.ndarray, area: Area, areas: list = ()) -> np.ndarray:
    """255 where this lettering and its balloon are. `areas`: all lettering of the panel, because balloons can hang together."""
    if not _seen(area.bubble or area.text, picture.shape):              # a caption on the paper of a strip, far from its picture
        return np.zeros(picture.shape[:2], np.uint8)
    if area.bubble:
        found = _balloon(picture, area, areas)
        if found is not None:
            return found
    return _letters(picture, area)


def _is_tail(piece: np.ndarray, balloon: np.ndarray) -> bool:
    """A tail begins at its balloon and gets narrower away from it. `piece` and `balloon` are masks of 0 and 1."""
    if piece.sum() > 0.15 * balloon.sum():
        return False
    away = cv2.distanceTransform(1 - balloon, cv2.DIST_L2, 5)[piece > 0]
    near, far = away.min(), away.max()
    return near < 14 and far - near > 6 and (away > near + 0.6 * (far - near)).sum() < 0.6 * (away < near + 0.4 * (far - near)).sum()


def _balloon(picture: np.ndarray, area: Area, areas: list) -> np.ndarray | None:
    """The area of one colour around the letters, with everything it encloses and with its outline."""
    shape = picture.shape[:2]
    x0, y0, x1, y1 = _inside(area.bubble, shape)
    wide, high = x1 - x0, y1 - y0
    reach = 0.6 * max(shape)                            # tails can be long
    a, b, c, d = _inside([x0 - max(wide, reach), y0 - max(1.2 * high, reach), x1 + max(wide, reach), y1 + max(1.2 * high, reach)], shape)
    part = picture[b:d, a:c]
    ring, words = np.zeros(part.shape[:2], np.uint8), _seen(area.text, shape)
    if words:
        for grow, value in ((9, 1), (3, 0)):
            s, t, u, v = _inside(area.text, shape, grow)
            ring[max(0, t - b):v - b, max(0, s - a):u - a] = value
    else:                                               # only an edge of the balloon reaches into the picture
        ring[y0 - b:max(y0 + 1, y1 - high // 3) - b, x0 + wide // 3 - a:max(x0 + wide // 3 + 1, x1 - wide // 3) - a] = 1
    colour = np.median(part[ring > 0], axis=0)
    same = (np.abs(part.astype(np.int16) - colour.astype(np.int16)).max(axis=2) < NEAR).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(same, connectivity=4)
    here = np.bincount(labels[(ring > 0) & (same > 0)], minlength=count)
    here[0] = 0
    region = np.zeros(part.shape[:2], np.uint8)
    outside = np.ones(part.shape[:2], bool)
    for box in [area.bubble, *(other.bubble for other in areas if other.bubble)]:
        s, t, u, v = _inside(box, shape)
        outside[max(0, t - b):max(0, v - b), max(0, s - a):max(0, u - a)] = False
    names = [i for i in np.flatnonzero(here > 0.04 * ring.sum()) if (outside & (labels == i)).sum() < 0.7 * wide * high]
    if names:
        shapes = cv2.findContours(np.isin(labels, names).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
        cv2.drawContours(region, shapes, -1, 255, -1)
        balloon = (region > 0).astype(np.uint8)
        beside = np.unique(labels[(cv2.dilate(region, images.disc(14)) > 0) & (region == 0)])
        for i in beside[(beside > 0) & (stats[beside, cv2.CC_STAT_AREA] > 30)]:
            if _is_tail(piece := (labels == i).astype(np.uint8), balloon):       # the outline of the balloon lies between them
                region[piece > 0] = 255
    s, t, u, v = _inside(area.text, shape) if words else (x0 + wide // 3, y0, x1 - wide // 3, max(y0 + 1, y1 - high // 3))
    held = region[max(0, t - b):v - b, max(0, s - a):u - a]
    if not names or not held.size or held.mean() < 0.8 * 255:           # the colour runs into the picture, as with a white balloon before a white sky
        region[:] = 0
        s, t, u, v = area.bubble                        # all of it, also where it lies outside the picture
        cv2.ellipse(region, (round((s + u) / 2 - a), round((t + v) / 2 - b)), (round((u - s) / 2), round((v - t) / 2)), 0, 0, 360, 255, -1)
        for line in [line for line in (area.text, *area.lines) if _seen(line, shape)]:
            s, t, u, v = _inside(line, shape, 6)
            region[max(0, t - b):v - b, max(0, s - a):u - a] = 255
    tight = cv2.dilate(region, images.disc(7))
    dark = (part.max(axis=2) < 0.42 * colour.max()).astype(np.uint8)    # the drawn outline of the balloon
    count, labels = cv2.connectedComponents(dark & (cv2.dilate(region, images.disc(18)) > 0), connectivity=8)
    touching = np.unique(labels[cv2.dilate(region, images.disc(4)) > 0])
    outline = np.isin(labels, touching[touching > 0]).astype(np.uint8) * 255
    mask = np.zeros(shape, np.uint8)
    mask[b:d, a:c] = tight | cv2.dilate(outline, images.disc(3))
    return mask


def _letters(picture: np.ndarray, area: Area) -> np.ndarray:
    """Strokes that differ from the picture behind them."""
    mask = np.zeros(picture.shape[:2], np.uint8)
    for line in [line for line in area.lines or [area.text] if _seen(line, picture.shape)]:
        x0, y0, x1, y1 = _inside(line, picture.shape, max(8, round(0.12 * (line[3] - line[1]))))
        a, b, c, d = _inside((x0, y0, x1, y1), picture.shape, 24)
        around, gap = picture[b:d, a:c], np.zeros((d - b, c - a), np.uint8)
        gap[y0 - b:y1 - b, x0 - a:x1 - a] = 255
        size = [max(8, round(v * min(1.0, 160 / max(gap.shape)))) for v in (c - a, d - b)]         # what the edge of the box lets expect inside it
        behind = cv2.inpaint(cv2.resize(around, size, interpolation=cv2.INTER_AREA), cv2.resize(gap, size, interpolation=cv2.INTER_NEAREST), 3, cv2.INPAINT_TELEA)
        behind = cv2.resize(behind, (c - a, d - b))[y0 - b:y1 - b, x0 - a:x1 - a]
        part = picture[y0:y1, x0:x1]
        strokes = (cv2.absdiff(part, behind).max(axis=2) > 30).astype(np.uint8) * 255
        if strokes.mean() > 0.6 * 255:
            strokes[:] = 255
        mask[y0:y1, x0:x1] |= cv2.dilate(strokes, images.disc(6))
    return mask


def run(picture: np.ndarray, areas: list[Area], paint, outlines: list = ()) -> CleanResult:
    """`outlines`: more that has to go, as lists of points."""
    mask = np.zeros(picture.shape[:2], np.uint8)
    for outline in outlines:
        cv2.fillPoly(mask, [np.array(outline, np.float32).round().astype(np.int32)], 255)
    for area in areas:
        mask |= lettering(picture, area, areas)
    return fill(picture, mask, paint)
