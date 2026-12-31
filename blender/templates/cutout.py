"""Characters that live: a cut-out on a fine grid that is bent for every drawing.

params["cast"][layer id] = {
  "points": {"head": [x, y], "neck": [x, y], "chest": [x, y], "mouth": {...}, "eyes": [...]},     all optional
  "breath": 3, "sway": 2,                       pixels of the art; left out, they fit the size of the figure
  "head":  [{"t", "roll", "turn", "nod"}],      degrees, 8 at most
  "move":  [{"t", "x", "y", "rot", "sx", "sy", "ease"}], "pivot": [x, y], "drag": 0.0
  "strands": [{"root": [x, y], "tip": [x, y], "width", "amp", "speed"}],     hair, cloth, tails
  "flow":  [{"amp", "scale", "speed", "dir": [x, y], "mask": png}],          flames, smoke, water; white in the mask moves
  "mouth": [[t, "closed" | "half" | "open"]], "blink": [t], "cadence": 2, "grid": 40 }

Missing points only switch off what needs them. Every bend fades out softly, so the drawing never tears.
A whole background can be bent in the same way. It then keeps its mirrored rim.
"""
import math

import numpy as np

from common import between, load, noise, pixels, soft
from templates import face

LIMIT = 8.0
MOVE = ("x", "y", "rot", "sx", "sy")
STILL = {"t": 0.0, "x": 0.0, "y": 0.0, "rot": 0.0, "sx": 1.0, "sy": 1.0}


def build(scene, job, common) -> None:
    for number, (name, wish) in enumerate(sorted(job["params"].get("cast", {}).items())):
        layer = next(layer for layer in job["layers"] if layer["id"] == name)
        Figure(common, layer, wish, common.seed * 100 + number)


class Figure:
    def __init__(self, common, layer: dict, wish: dict, seed: int):
        self.common, self.layer, self.wish, self.seed = common, layer, wish, seed
        self.x0, self.y0, self.x1, self.y1 = layer["box"]
        self.height, self.middle = self.y1 - self.y0, (self.x0 + self.x1) / 2
        self.points = wish.get("points", {})
        self.breath = wish.get("breath", 0.007 * self.height)
        self.sway = wish.get("sway", 0.006 * self.height)
        self.chest = self.points.get("chest", [self.middle, self.y0 + 0.45 * self.height])
        self.pivot = wish.get("pivot", [self.middle, self.y1])
        self.moves = [{**STILL, **key} for key in wish.get("move", [STILL])]
        self.nods = [{"roll": 0, "turn": 0, "nod": 0, **key} for key in wish.get("head", [{"t": 0}])]
        self.smears = [(common.window(fx), fx.get("lag", 0.05)) for fx in common.params.get("fx", [])
                       if fx["type"] == "smear" and fx["layer"] == layer["id"]]
        self.mouth, self.eyes = self.points.get("mouth"), self.points.get("eyes", [])
        self.blinks = wish.get("blink", face.blink_times(seed, common.frames / common.fps) if self.eyes else [])

        grid, faces, uv = self._grid()
        self.rest = grid
        self.flows = [(flow, self._mask(flow, uv)) for flow in wish.get("flow", [])]
        self.thing = common.mesh(layer["id"], np.zeros((len(grid), 3)), faces, common.material(layer["id"], load(layer["png"])), uv,
                                 layer["depth"])
        common.layer_objects[layer["id"]] = self.thing
        kind = None if not self.mouth else face.PaintedMouth if "skin" in self.mouth else face.DrawnMouth if self.mouth.get("drawn") == "closed" else None
        self.drawn = kind and kind(common, layer["id"], self.mouth, layer["depth"])
        steps = wish.get("cadence", common.cadence)
        common.channel(lambda t: self.pose(common.on_twos(t, steps)), self.show, "scene")

    def _grid(self):
        """A grid that is finer around the mouth and the eyes, without the empty parts of the picture."""
        def lines(low, high, count, parts, more=()):
            found = [*np.linspace(low, high, count), *more]
            for at, size in parts:
                found += list(np.linspace(at - size, at + size, 25))
            found = np.unique(np.round([v for v in found if low <= v <= high], 2))
            return found[np.append(True, np.diff(found) > (high - low) / 2000)]

        features = [part for part in [self.mouth, *self.eyes] if part]
        wide, count = self.x1 - self.x0, self.wish.get("grid", 40)
        rim = self.common.rim(self.layer)
        columns = lines(self.x0 - rim[0], self.x1 + rim[2], count, [(p["x"], p["w"]) for p in features])
        rows = lines(self.y0 - rim[1], self.y1 + rim[3], min(150, max(24, round(count * self.height / wide))),
                     [(p["y"], p["h"] * 1.1) for p in features], [row for p in features for row in face.rows(p)])
        x, y = np.meshgrid(columns, rows)
        points = np.stack([x.ravel(), y.ravel()], 1)
        uv = np.stack([(points[:, 0] - self.x0) / wide, 1 - (points[:, 1] - self.y0) / self.height], 1)

        picture = pixels(self.layer["png"])
        alpha = picture[..., 3] if picture.shape[2] == 4 else np.ones(picture.shape[:2])
        size = alpha.shape[1] / wide
        left, top, right, bottom = (math.ceil(part * size) for part in rim)
        alpha = np.pad(alpha, ((top, bottom), (left, right)), "symmetric")          # the rim is a mirror, so it is empty where the picture is
        px = left + np.round((columns - self.x0) * size).astype(int)
        py = top + np.round((rows - self.y0) * size).astype(int)
        faces, across = [], len(columns)
        for r in range(len(rows) - 1):
            strip = alpha[max(0, py[r] - 1):max(0, py[r + 1]) + 1]
            for c in range(across - 1):
                if strip[:, max(0, px[c] - 1):px[c + 1] + 1].max(initial=0) > 0:
                    a = r * across + c
                    faces.append((a, a + 1, a + across + 1, a + across))
        return points, np.array(faces), uv

    # ---- the pose is a handful of numbers, so equal poses are recognised before anything is drawn

    def pose(self, t: float) -> tuple:
        calm = 0.6 if self.sway else 0.0
        idle = noise(self.seed, t * 0.18, 3)
        roll, turn, nod = np.clip(np.add(between(self.nods, t, ("roll", "turn", "nod")), idle * calm), -LIMIT, LIMIT)
        lag = max((lag for part, lag in self.smears if part(t) is not None), default=0.0)
        alive = bool(self.wish.get("strands") or self.wish.get("flow") or lag or self.wish.get("drag"))
        lungs = 0.5 - 0.5 * math.cos(2 * math.pi * (t / 3.4 + (self.seed % 7) / 7)) if self.breath else 0.0
        return (lungs, float(noise(self.seed + 50, t * 0.2)[0]) if self.sway else 0.0, roll, turn, nod,
                face.mouth_open(self.wish.get("mouth", []), t) if self.mouth else 1.0,
                face.eye_open(self.blinks, t), lag, t if alive else -1.0, *between(self.moves, t, MOVE))

    def show(self, pose: tuple) -> None:
        self.common.reshape(self.thing, self.bend(self.rest, pose))
        if self.drawn:
            self.drawn.show(lambda points: self.bend(points, pose), pose[5])

    def bend(self, rest: np.ndarray, pose: tuple) -> np.ndarray:
        lungs, lean, roll, turn, nod, mouth, eyes, lag, t, *now = pose
        p = rest.astype(float).copy()
        if self.mouth and "skin" not in self.mouth:
            if self.mouth.get("drawn") != "closed":
                p[:, 1] += face.squeeze(rest, self.mouth, mouth, face.LIP, below=face.CHIN)
            elif mouth > 0:                                     # the chin gives way to the opening mouth
                below = soft(0, self.mouth["h"], rest[:, 1] - self.mouth["y"]) * (1 - soft(1, 3, (rest[:, 1] - self.mouth["y"]) / self.mouth["h"]))
                beside = 1 - soft(0.4, 1.2, np.abs(rest[:, 0] - self.mouth["x"]) / self.mouth["w"])
                p[:, 1] += 0.35 * self.mouth["h"] * mouth * below * beside
        for eye in self.eyes:
            p[:, 1] += face.squeeze(rest, eye, eyes, 0.2, face.SLIT, face.LASH)
        if "head" in self.points and "neck" in self.points:
            p = self._head(rest, p, roll, turn, nod)
        above = np.clip((self.y1 - rest[:, 1]) / self.height, 0, None)
        lift = soft(0, 1, (self.y1 - rest[:, 1]) / max(1.0, self.y1 - self.chest[1]))
        p[:, 0] += (rest[:, 0] - self.chest[0]) * 0.012 * lungs * np.exp(-((rest[:, 1] - self.chest[1]) / (0.18 * self.height)) ** 2)
        p[:, 1] -= self.breath * lungs * lift
        p[:, 0] += self.sway * lean * above ** 1.5
        late = np.zeros(len(rest))
        for number, strand in enumerate(self.wish.get("strands", [])):
            late = np.maximum(late, self._strand(rest, p, strand, number, t))
        if len(rest) == len(self.rest):                         # not for the small picture of a drawn mouth
            for flow, mask in self.flows:
                self._flow(rest, p, t, flow, mask)
        return self._move(p, now, t, lag, late * self.wish.get("drag", 0.0))

    def _head(self, rest, p, roll, turn, nod):
        head, neck = np.array(self.points["head"], float), np.array(self.points["neck"], float)
        size = np.linalg.norm(head - neck)
        up = (head - neck) / size
        along = (rest - neck) @ up / size
        beside = np.abs((rest - neck) @ [-up[1], up[0]]) / size
        weight = soft(-0.1, 0.7, along) * (1 - soft(2.2, 3.2, beside))
        angle = np.radians(roll) * weight
        cos, sin, d = np.cos(angle), np.sin(angle), p - neck
        p = neck + np.stack([d[:, 0] * cos - d[:, 1] * sin, d[:, 0] * sin + d[:, 1] * cos], 1)
        round_ = np.exp(-(((rest - head) ** 2).sum(1)) / (0.8 * size) ** 2) * weight    # the middle of the face comes round the most
        p[:, 0] += turn / LIMIT * 0.13 * size * round_
        p[:, 1] += nod / LIMIT * 0.13 * size * round_
        return p

    def _strand(self, rest, p, strand, number, t) -> np.ndarray:
        root, tip = np.array(strand["root"], float), np.array(strand["tip"], float)
        length = np.linalg.norm(tip - root)
        along_way = (tip - root) / length
        side = np.array([-along_way[1], along_way[0]])
        along = np.clip((rest - root) @ along_way / length, 0, 1.3)
        weight = along ** 1.6 * np.exp(-((rest - root) @ side / strand.get("width", 0.35 * length)) ** 2)
        wave = np.sin(2 * math.pi * strand.get("speed", 0.55) * t - 2.4 * along + number * 1.7 + self.seed)
        p += side * (strand.get("amp", 0.05) * length * weight * wave)[:, None]
        return weight.clip(0, 1)

    def _mask(self, flow, uv):
        """How much each grid point may move. Without a mask, more towards the end that the flow points to."""
        if "mask" not in flow:
            return None
        mask = pixels(flow["mask"])[..., 0]
        x = np.clip(uv[:, 0] * mask.shape[1], 0, mask.shape[1] - 1).astype(int)
        y = np.clip((1 - uv[:, 1]) * mask.shape[0], 0, mask.shape[0] - 1).astype(int)
        return mask[y, x]

    def _flow(self, rest, p, t, flow, mask) -> None:
        way = np.array(flow.get("dir", [0, -1]), float)
        way /= np.linalg.norm(way)
        side, scale, speed = np.array([-way[1], way[0]]), flow.get("scale", 0.2 * self.height), flow.get("speed", 1.2)
        along, across = rest @ way, rest @ side
        grow = soft(0, 0.6, (along - along.min()) / max(1.0, np.ptp(along))) if mask is None else mask
        first = np.sin(2 * math.pi * (along / scale - speed * t) + across / scale * 3.1)
        second = np.sin(2 * math.pi * (along / scale * 1.7 - speed * 1.6 * t) - across / scale * 4.7 + 1.3)
        p += (side * (first * 0.65 + second * 0.35)[:, None] + way * (second * 0.35)[:, None]) * (flow["amp"] * grow)[:, None]

    def _move(self, p, now, t, lag, late) -> np.ndarray:
        """The whole figure moves, turns and stretches. Parts that are `late` are still where the figure was a moment ago."""
        if lag:
            before = between(self.moves, t - lag, MOVE)
            way = np.array([now[0] - before[0], now[1] - before[1]])
            if np.linalg.norm(way) > 1:
                behind = -(p @ way)
                late = np.maximum(late, lag * ((behind - behind.min()) / max(1e-6, np.ptp(behind))) ** 1.5)
        result = self._placed(p, now)
        if late.max(initial=0) > 0:
            steps = np.linspace(0, late.max(), 7)
            path = np.stack([self._placed(p, between(self.moves, t - step, MOVE)) for step in steps])
            at = np.interp(late, steps, np.arange(7))
            low = np.minimum(at.astype(int), 5)
            part, every = (at - low)[:, None], np.arange(len(p))
            result = path[low, every] * (1 - part) + path[low + 1, every] * part
        return result

    def _placed(self, p, key) -> np.ndarray:
        x, y, rot, sx, sy = key
        d = (p - self.pivot) * [sx, sy]
        cos, sin = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        return np.stack([self.pivot[0] + x + d[:, 0] * cos - d[:, 1] * sin, self.pivot[1] + y + d[:, 0] * sin + d[:, 1] * cos], 1)
