"""Shot 6: the ledge breaks under her. Shot 7: the door of the summit house opens."""
import math
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / "figures")]

from mathutils import Vector

from stage3d import STILL, blend, drop, glowing, keys, mix, rush, rx, ry, rz, soft
from world import COLD, NIGHT, World, number, rolling


class Ledge(World):
    """One step, a crack, a fall, one hand."""
    CUTS = [0.0, 2.6]

    def make(self):
        self.paints()
        self.ida = self.person("ida")
        wall = [self.rock(f"wall {i}", (3.4, 2.4, 9), (-14 + 4.4 * i, 3.6 + 0.5 * (i % 2), 0), self.cliff, 0.10, 3, 0.03, i) for i in range(8)]
        wall += [self.rock(f"deep {i}", (6, 3.5, 16), (-20 + 8 * i, 5.0, -22), self.cliff, 0.12, 3, 0.03, 30 + i) for i in range(6)]
        shelf = [self.box("shelf left", (12, 1.7, 0.9), (-6.9, 0.9, -0.9), self.cliff, 0.02, 0, 0.08), self.box("shelf left snow", (12, 1.7, 0.12), (-6.9, 0.9, -0.02), self.snow, 0.0, 0, 0.05),
                 self.box("shelf right", (9, 1.7, 0.9), (6.3, 0.9, -0.9), self.cliff, 0.02, 0, 0.08), self.box("shelf right snow", (9, 1.7, 0.12), (6.3, 0.9, -0.02), self.snow, 0.0, 0, 0.05)]
        self.place("cliff", wall + shelf)
        self.place("piece", [self.box("piece", (2.7, 1.7, 0.8), (0.45, 0.9, -0.8), self.cliff, 0.02, 0, 0.08), self.box("piece snow", (2.7, 1.7, 0.12), (0.45, 0.9, -0.02), self.snow, 0.0, 0, 0.05)])
        self.rests = [o.location.copy() for o in self.sets["piece"]]
        self.place("mountains", [o for i, (x, y, w, h) in enumerate(((-120, 260, 150, 120), (110, 300, 160, 150))) for o in self.peak(f"peak {i}", (x, y, -90), w, h, 60 + i, 0.4)])

    def broken(self, age):
        """The piece of the ledge falls and turns."""
        self.use("piece")
        for o, rest in zip(self.sets["piece"], self.rests):
            o.location = rest - Vector((0, 0.5 * age, 4.9 * age * age))
            o.rotation_quaternion = rx(-34 * age) @ ry(14 * age)

    def cut_0(self, t, s):
        crack, x = 1.55, mix(-2.4, 0.35, min(1.0, t / 1.55))
        age = max(0.0, t - crack)
        self.view((mix(0.6, 1.0, soft(t, 0, 2)), -5.4, mix(1.5, 0.7, soft(t, 1.5, 2.4))), (0.0, 0.8, mix(0.95, -0.4, soft(t, 1.6, 2.5))), 46, shake=0.9 * (0 < age < 0.5))
        self.light(44, 50)
        self.sky("night", NIGHT)
        self.use("mountains", "cliff")
        self.broken(age)
        fall = soft(t, crack, crack + 0.30)
        pose = blend(self.ida.clip("creep", s * 0.9, True), self.ida.clip("fall", s, True), fall)
        self.ida.put(pose, (x, 0.85, -4.9 * max(0.0, age - 0.12) ** 2), rz(90 - 60 * fall), wind=(-0.6, 0, 1.6 * fall), beat=0.8, **self.ida.talk(BRW_Surprised=fall, EYE_Surprised=fall, MTH_A=0.7 * fall))
        self.ida.mood(COLD)
        self.puff((1.5, 0.3, -0.2), age - 0.02 if age else -1, 0.40)
        self.puff((-0.9, 0.3, -0.3), age - 0.10 if age else -1, 0.34)
        self.warmth(self.ida.spot("C_Hips", (-0.23, 0, -0.05)), 0.5, 0.7)
        self.snowfall((0, -1, 1), (8, 4, 4), 320, (-4.0, 0, -1.3), 0.06)

    def cut_1(self, t, s):
        jerk = math.exp(-5 * t) * math.sin(t * 22)
        self.view((mix(1.5, 1.05, soft(t, 0, 4)), -2.7, mix(0.75, 0.55, soft(t, 0, 4))), (-0.70, 0.2, -0.32), 46, shake=1.2 * (t < 0.25))
        self.light(44, 50)
        self.sky("night", NIGHT)
        self.use("mountains", "cliff")
        edge = Vector((-0.86, 0.02, 0.10))
        pull = soft(t, 2.3, 3.8)
        hips = Vector((-0.70 + 0.10 * math.sin(s * 2.4) * (1 - pull), -0.16, mix(-0.86, -0.62, pull) + 0.05 * jerk))
        pose = self.ida.clip("air", 0.5)
        swing = 9 * math.sin(s * 2.4) * (1 - 0.6 * pull)
        self.ida.bend(pose, rx(swing), "L_UpperLeg", "L_LowerLeg", "L_Foot")
        self.ida.bend(pose, rx(-swing * 0.8), "R_UpperLeg", "R_LowerLeg", "R_Foot")
        turn = rz(180 - 28)                                                     # she faces the wall
        local = turn.inverted() @ (edge - hips)
        pose = self.ida.reach(pose, "R" if local.x < 0 else "L", local, (0, 1, -0.2))
        other = turn.inverted() @ (Vector((-0.42, 0.02, 0.10)) - hips)
        second = self.ida.reach(dict(pose), "L" if local.x < 0 else "R", other, (0, 1, -0.2))
        pose = blend(pose, second, soft(t, 2.0, 2.4))
        self.ida.fist(pose, "LR", 50)
        self.ida.head(pose, side=mix(42, 10, pull), down=mix(4, -22, pull))
        self.ida.put(pose, hips, turn, ground=False, wind=(-0.9, 0, 0.3), beat=0.8, **self.ida.talk(BRW_Angry=0.8, EYE_Angry=0.4))
        self.ida.mood(COLD, (0.55, 0.20, 0.04), (0.2, -0.8, -0.3), 0.5)
        self.warmth(self.ida.spot("C_Hips", (-0.23, 0, -0.05)), 0.55, 1.0)
        for i, u in enumerate(self.dice[:12]):                                  # crumbs of snow from the edge
            age = (s * 0.8 + u[0]) % 1.2
            self.dot((-1.2 + 1.1 * u[1], -0.05, 0.02 - 4.9 * age * age), 0.03 + 0.05 * u[2], (0.93, 0.97, 1.0, 0.9), kind="ball", add=False, layer=1)
        self.snowfall((0, -0.6, 0), (6, 2, 4), 260, (-4.0, 0, -1.3), 0.045)
        self.edges("#0d1c2c", 0.4)


class Door(World):
    """The light of a lamp falls on the snow, and he looks her up and down."""

    def make(self):
        self.paints()
        self.ida, self.oskar = self.person("ida"), self.person("oskar")
        self.land = rolling(9, 0.22)
        things = [self.ground("top", 40, self.land, 80)]
        things += self.house("summit house", (0, 3.6, -0.15), 0, (5.4, 4.6, 2.7), lit=False)
        things += [self.box("frame", (1.30, 0.10, 2.30), (0, 1.27, 0.0), self.wood, 0.012), self.box("inside", (1.06, 0.04, 2.14), (0, 1.21, 0.0), glowing("lamp light", "#d99a55"), 0.0),
                   self.box("shutter", (0.9, 0.08, 0.9), (-1.75, 1.27, 1.0), self.wood, 0.012), self.box("shutter", (0.9, 0.08, 0.9), (1.75, 1.27, 1.0), self.wood, 0.012)]
        things += self.pine("pine", (-7, 7, -0.2), 5, 3)
        self.place("house", things)
        self.leaf = self.box("door", (1.06, 0.07, 2.12), (0, 0, 0), self.wood, 0.010)
        self.place("door", [self.leaf])
        self.place("mountains", [o for i, (x, y, w, h) in enumerate(((-150, 330, 170, 130), (140, 360, 170, 120))) for o in self.peak(f"peak {i}", (x, y, -50), w, h, 80 + i, 0.4)])

    def cut_0(self, t, s):
        k = soft(t, 0, self.end)
        self.view((mix(-2.5, -1.75, k), mix(-3.9, -2.7, k), mix(1.55, 1.50, k)), (mix(0.0, 0.1, k), 0.9, 1.22), 44)
        self.light(42, 60)
        self.sky("night", NIGHT)
        self.use("mountains", "house", "door")
        wide = soft(t, 1.4, 2.3)
        hinge, turn = Vector((-0.53, 1.16, 0.02)), rz(-104 * wide)
        self.leaf.location, self.leaf.rotation_quaternion = hinge + turn @ Vector((0.53, 0, 0)), turn
        pose = self.ida.clip("tired", 0.3) if False else self.ida.clip("weak", s, True)
        knock = soft(t, 0.2, 0.5) * (1 - soft(t, 1.1, 1.5))
        if knock > 0:
            beat = 0.05 * abs(math.sin(s * 12))
            pose = blend(pose, self.ida.fist(self.ida.reach(dict(pose), "R", (-0.12, -0.44 + beat, 0.48)), "R"), knock)
        self.ida.head(pose, down=mix(6, -10, wide))
        self.ida.put(pose, (0.18, 0.42, self.land(0.18, 0.42)), rz(180), wind=(-0.5, 0, 0), beat=0.6)
        self.ida.mood(COLD, tuple(v * wide for v in (0.80, 0.42, 0.14)), (0, 0.9, 0.1), 0.45)
        if wide > 0.05:
            old = self.oskar.clip("idle", s, True)
            lean = soft(t, 3.4, 4.2)
            self.oskar.bend(old, rx(9 * lean), "C_Spine", "C_Chest")
            self.oskar.head(old, side=8, down=mix(8, 16, lean), tilt=7 * lean)
            self.oskar.put(old, (0.05, 1.42 - 0.18 * wide, 0.02), STILL, **self.oskar.talk(BRW_Surprised=0.5 * (1 - lean), BRW_Fun=0.4 * lean))
            self.oskar.mood("#d8cfc4", (0.80, 0.42, 0.14), (0, 0.9, 0.2), 0.45)
            c = (1.0, 0.62, 0.26)
            self.quad("plain", [(-0.55, 1.1, 0.10), (0.55, 1.1, 0.10), (1.5, -2.6, 0.12), (-1.5, -2.6, 0.12)], [(*c, 0.34 * wide), (*c, 0.34 * wide), (*c, 0), (*c, 0)], True, 0)
            self.dot((0, 1.0, 1.35), 3.4, (1.0, 0.55, 0.2, 0.20 * wide), layer=1)
        self.warmth(self.ida.spot("C_Hips", (-0.23, 0, -0.05)), 0.45, 0.6)
        self.snowfall((0, -1.2, 1.6), (6, 2.6, 3), 280, (-2.6, 0, -1.2), 0.05)
        self.edges("#0d1c2c", 0.45)


def build(scene, job, common):
    {"6": Ledge, "7": Door}[number(job)](scene, job, common)
