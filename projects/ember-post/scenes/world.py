"""The places of "Ember Post": the valley village, the pass, and the snow in the air. Every scene of the film is made from `World`."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "figures"))

import numpy as np
from mathutils import Vector

import people as p
from stage3d import UP, Film, glowing, rgb, stone, value_noise

NIGHT = [(0, "#16324a"), (0.45, "#2f5f74"), (0.75, "#6f9aa3"), (1, "#a9c3c4")]
DAY = [(0, "#4f8792"), (0.5, "#8fb7ba"), (1, "#d5e2de")]
DAWN = [(0, "#3f6d8c"), (0.4, "#d98f6a"), (0.7, "#ffc36b"), (1, "#ffe9b0")]
COLD, WARM = "#c3d6ea", "#ffd9a8"
EMBER = "#ff9a32"


class World(Film):
    def paints(self):
        self.snow = p.toon("snow", "#e8eff4", shade=(0.60, 0.70, 0.86), edge=0.46, soft=0.02)
        self.cliff = stone("cliff", "#6d7f90", shade=(0.50, 0.56, 0.70), spots=0.14, cracks=0.8, scale=0.25)
        self.wood = p.toon("wood", "#6a4a38", shade=(0.52, 0.50, 0.64), edge=0.46, soft=0.015)
        self.plaster = p.toon("plaster", "#b9b3a6", shade=(0.55, 0.58, 0.72), edge=0.46, soft=0.015)
        self.window = glowing("window", "#ffcf7a", 1.0)
        self.needles = p.toon("needles", "#33564f", shade=(0.50, 0.56, 0.70), edge=0.46, soft=0.02)

    def ground(self, name, size, height, cells=70, material=None):
        """Snow whose height at x, y is `height(x, y)`."""
        xs, ys = np.linspace(-size, size, cells), np.linspace(-size, size, cells)
        points = [(x, y, float(height(x, y))) for y in ys for x in xs]
        faces = [(j * cells + i, j * cells + i + 1, (j + 1) * cells + i + 1, (j + 1) * cells + i) for j in range(cells - 1) for i in range(cells - 1)]
        return self.add(name, points, faces, material or self.snow, smooth=True)

    def peak(self, name, at, wide, tall, seed, capped=0.5):
        """A mountain of rock with snow above `capped` of its height. Returns both parts."""
        r, sides, rings = np.random.default_rng(seed), 26, 14
        ridge = r.uniform(0.78, 1.22, sides)
        points = []
        for i in range(rings + 1):
            s = i / rings
            for k in range(sides):
                a = 2 * math.pi * k / sides
                reach = wide * (1 - s) ** 1.15 * (1 + (ridge[k] - 1) * (1 - 0.4 * s)) * (1 + 0.07 * float(r.normal()))
                points.append((math.cos(a) * reach, math.sin(a) * reach, tall * s * (1 + 0.02 * float(r.normal()))))
        quads = [(i * sides + k, i * sides + (k + 1) % sides, (i + 1) * sides + (k + 1) % sides, (i + 1) * sides + k) for i in range(rings) for k in range(sides)]
        edge = capped * tall
        white = [f for f in quads if np.mean([points[n][2] for n in f]) > edge + 0.10 * tall * math.sin(f[0] * 1.7)]
        chosen = set(white)
        rock = self.add(f"{name} rock", points, [f for f in quads if f not in chosen], self.cliff, 0.0)
        snow = self.add(f"{name} snow", points, white, self.snow, 0.0)
        for o in (rock, snow):
            o.location = at
        return [rock, snow]

    def house(self, name, at, turn=0.0, size=(4.2, 5.0, 2.6), lit=True):
        """A low house under a heavy, snow-covered roof."""
        from acting import rz
        w, d, h = size
        q, at = rz(turn), Vector(at)
        parts = [self.box(f"{name} wall", size, at, self.plaster, 0.02, turn)]
        for x in (-w / 2, w / 2):
            parts.append(self.box(f"{name} post", (0.22, d + 0.1, h), at + q @ Vector((x, 0, 0)), self.wood, 0.015, turn))
        tall, over = w * 0.62, 0.55
        shape = [(-w / 2 - over, -over * 0.4), (0, tall), (w / 2 + over, -over * 0.4), (w / 2 + over, 0.28), (0, tall + 0.55), (-w / 2 - over, 0.28)]
        points = [q @ Vector((x, y, h + z)) + at for y in (-d / 2 - over, d / 2 + over) for x, z in shape]
        n = len(shape)
        faces = [(5, 4, 1, 0), (4, 3, 2, 1), (n, n + 1, n + 4, n + 5), (n + 1, n + 2, n + 3, n + 4)] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
        parts.append(self.add(f"{name} roof", points, faces, self.snow, 0.03))
        gable = [q @ Vector((x, y, h + z)) + at for y in (-d / 2, d / 2) for x, z in ((-w / 2, 0), (w / 2, 0), (0, tall))]
        parts.append(self.add(f"{name} gable", gable, [(0, 1, 2), (5, 4, 3)], self.wood, 0.02))
        if lit:
            for x in (-w * 0.24, w * 0.24):
                parts.append(self.box(f"{name} window", (0.75, 0.06, 0.85), at + q @ Vector((x, -d / 2 - 0.03, 1.0)), self.window, 0.03, turn))
        return parts

    def pine(self, name, at, tall=5.0, seed=0):
        r = np.random.default_rng(seed)
        parts = [self.lathe(f"{name} trunk", [(0.16, 0), (0.10, tall * 0.4)], at, self.wood, 8)]
        for i in range(4):
            z, wide = tall * (0.16 + 0.20 * i), tall * 0.26 * (1 - 0.20 * i) * float(r.uniform(0.92, 1.08))
            parts.append(self.lathe(f"{name} needles {i}", [(wide, z), (wide * 0.5, z + tall * 0.13), (0.02, z + tall * 0.30)], at, self.needles, 9, 0.02, False))
            parts.append(self.lathe(f"{name} snow {i}", [(wide * 0.62, z + tall * 0.115), (wide * 0.30, z + tall * 0.21), (0.02, z + tall * 0.32)], at, self.snow, 9, 0.0, False))
        return parts

    # ---- the air

    def snowfall(self, middle, box=(9, 9, 5), count=260, wind=(-0.6, 0, -1.1), size=0.05):
        self.specks(middle, box, count, size, (0.95, 0.98, 1.0, 0.9), wind, "ball", False, 0, 1, 0.12)

    def haze(self, far, colour="#c9dbe0", share=0.35, low=-0.30, high=0.05):
        """Mist that lies across the picture at one distance."""
        c = rgb(colour)
        middle = (low + high) / 2
        for foot, top, below, above in ((low, middle, 0.0, share), (middle, high, share, 0.0)):         # it thins out upwards and downwards
            corners = [self.screen(*q, far) for q in ((-1.2, foot), (1.2, foot), (1.2, top), (-1.2, top))]
            self.quad("plain", corners, [(*c, below), (*c, below), (*c, above), (*c, above)], False, 0)

    def warmth(self, at, size=1.0, power=1.0):
        """The glow of the parcel: the only warm light of the film until the end."""
        beat = 0.90 + 0.10 * math.sin(self.held * 5.0) + 0.04 * math.sin(self.held * 13.0)
        self.dot(at, 2.6 * size * beat, (1.0, 0.36, 0.07, 0.42 * power), layer=3)
        self.dot(at, 0.9 * size * beat, (1.0, 0.72, 0.30, 0.65 * power), layer=4)

    def puff(self, at, age, size=0.5):
        """Snow that a foot or a fall throws up."""
        self.smoke(at, age, size, "#f4f8fb", "#b9cbdc", 8, 0.8, 50, 0.5, 0.3)


def rolling(seed=3, tall=0.35, wide=0.10):
    """Soft waves in the snow, as a function of the place."""
    return lambda x, y: tall * (float(value_noise(np.array(x * wide / 8 + 0.5), np.array(y * wide / 8 + 0.5), seed, (6, 6), 3)) - 0.5)


def number(job) -> str:
    """Which shot of the story this is. The plan says it, because the ids of shots come from the pages."""
    return str(job["params"].get("scene") or job["shot"].split("_")[1])
