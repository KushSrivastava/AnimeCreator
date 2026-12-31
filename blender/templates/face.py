"""Mouths and eyes. The drawn lines are kept: a mouth closes and an eye blinks because the paper around them is squeezed.

    "mouth": {"x", "y", "w", "h", "drawn": "open" | "closed", "inside": "#5a1420", "ink": "#1c1418"}
    "eyes":  [{"x", "y", "w", "h"}, ...]

An open mouth with "skin", "lips", "line" (three pictures), their "box" and "middle" (the line of the closed mouth) closes on painted skin instead.
Only a mouth that was drawn closed gets a small new picture, for its inside, when it opens.
"""
import bpy
import numpy as np

from common import linear, load, soft

OPEN = {"open": 1.0, "half": 0.55, "closed": 0.0}
LINE, SLIT = 0.1, 0.02               # how much of the height is left of a closed mouth, and of the white of a closed eye
LIP, CHIN = -0.5, 0.72              # a mouth closes towards its upper lip, and the drawing below this line does not move
LASH = 0.16                         # the upper part of an eye that keeps its thickness: the line of the lid


def mouth_open(states: list, t: float) -> float:
    now = [state for at, state in states if at <= t + 1e-6]
    return OPEN[now[-1]] if now else OPEN[states[0][1]] if states else 1.0


def blink_times(seed: int, length: float) -> list[float]:
    rng = np.random.default_rng(seed)
    times = [rng.uniform(0.9, 2.2)]
    while times[-1] < length:
        times.append(times[-1] + (0.35 if rng.random() < 0.15 else rng.uniform(2.2, 4.6)))
    return times


def eye_open(times: list, t: float) -> float:
    for at in times:
        if -1e-6 <= t - at < 0.125 - 1e-6:
            return 0.0
        if 0.125 - 1e-6 <= t - at < 0.2:
            return 0.5
    return 1.0


def squeeze(points: np.ndarray, part: dict, opening: float, keep: float, left: float = LINE, lash: float = 0.0, below: float = 1.06) -> np.ndarray:
    """How far each point moves up or down when this part closes.

    `keep` is the height that stays put: -0.5 top, 0.5 bottom. `left` is what remains of it, `lash` the upper part that is not pressed.
    Between the edge of the part and `below` the paper is stretched to fill the place.
    """
    if opening >= 1:
        return np.zeros(len(points))
    k = left + (1 - left) * opening
    inner, outer, pivot, lid = part["h"] * 0.56, part["h"] * 1.06, part["h"] * keep, part["h"] * lash
    low = pivot + (inner - pivot) * k
    top = low - k * (2 * inner - lid)
    y, end = points[:, 1] - part["y"], part["h"] * below
    new = np.interp(y, [-outer, -inner, lid - inner, inner, end], [-outer, top - lid, top, low, end])
    side = 1 - soft(part["w"] * 0.55, part["w"] * 0.95, np.abs(points[:, 0] - part["x"]))
    return np.where((y > -outer) & (y < end), new - y, 0) * side


def rows(part: dict) -> list[float]:
    """Where the paper changes its stretch. The grid needs a line there."""
    return [part["y"] + part["h"] * at for at in (-1.06, -0.56, LASH - 0.56, 0.56, CHIN, 1.06)]


class PaintedMouth:
    """An open mouth on the skin that was painted under it. It closes column by column towards its own line, so its corners stay."""

    def __init__(self, common, name: str, part: dict, depth: float):
        self.common = common
        self.points, faces, uv = common.grid(part["box"], 24, 24)
        x0, _, x1, _ = part["box"]
        self.middle = np.interp(self.points[:, 0], np.linspace(x0, x1, len(part["middle"])), part["middle"])
        self.things = [common.mesh(f"{name} {key}", np.zeros((len(self.points), 3)), faces, common.material(f"{name} {key}", load(part[key])), uv, depth) for key in ("skin", "lips", "line")]

    def show(self, move, opening: float) -> None:
        for thing, seen in zip(self.things, (opening < 1, 0 < opening < 1, opening <= 0)):
            thing.hide_render = not seen
        if opening < 1:
            closing = self.points.copy()
            closing[:, 1] = self.middle + (closing[:, 1] - self.middle) * opening
            for thing, points in zip(self.things, (self.points, closing, self.points)):
                self.common.reshape(thing, move(points))


class DrawnMouth:
    """The inside of a mouth that the artist drew closed."""

    def __init__(self, common, name: str, part: dict, depth: float):
        self.part, self.common = part, common
        half_w, half_h = part["w"] / 2, part["h"] / 2
        self.box = (part["x"] - half_w, part["y"] - half_h * 0.5, part["x"] + half_w, part["y"] + half_h * 1.5)
        points, faces, uv = common.grid(self.box, 8, 6)
        self.points = points
        self.thing = common.mesh(f"{name} mouth", np.zeros((len(points), 3)), faces, common.material(f"{name} mouth", self._image(name)), uv, depth)

    def _image(self, name: str):
        size = 128
        u, v = np.meshgrid((np.arange(size) + 0.5) / size, (np.arange(size) + 0.5) / size)
        x, y = u * 2 - 1, v                                             # v goes up: the lip is at the top, the chin side is round
        lip, chin = 0.88 - 0.12 * (1 - x * x), 0.88 - 0.8 * np.sqrt(np.clip(1 - x * x, 0, 1))
        inside = np.minimum(np.minimum(lip - y, y - chin), 1 - np.abs(x))
        picture = np.zeros((size, size, 4), np.float32)
        srgb = lambda c: [int(c.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]  # noqa: E731
        picture[..., :3] = srgb(self.part.get("inside", "#5a1420"))
        tongue = soft(0.02, 0.06, 0.4 - np.hypot(x * 0.8, y - 0.05))[..., None]
        picture[..., :3] = picture[..., :3] * (1 - tongue) + np.array(srgb(self.part.get("tongue", "#b0505a"))) * tongue
        ink = 1 - soft(0.03, 0.09, inside)[..., None]
        picture[..., :3] = picture[..., :3] * (1 - ink) + np.array(srgb(self.part.get("ink", "#1c1418"))) * ink
        picture[..., 3] = soft(-0.03, 0.01, inside)
        image = bpy.data.images.new(f"{name} mouth", size, size, alpha=True)
        image.pixels.foreach_set(picture.ravel())
        image.pack()
        return image

    def show(self, move, opening: float) -> None:
        self.thing.hide_render = opening <= 0
        if opening > 0:
            points = self.points.copy()
            points[:, 1] = self.box[1] + (points[:, 1] - self.box[1]) * opening
            self.common.reshape(self.thing, move(points))


__all__ = ["CHIN", "LASH", "LIP", "SLIT", "DrawnMouth", "PaintedMouth", "blink_times", "eye_open", "linear", "mouth_open", "rows", "squeeze"]
