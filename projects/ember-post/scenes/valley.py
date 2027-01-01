"""Shot 1: the valley without sun. Shot 2: Ida runs down the lane. Shot 5: she climbs the pass, very small under the cliffs."""
import math
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / "figures")]

from mathutils import Vector

from stage3d import STILL, drop, keys, mix, rush, rx, ry, rz, soft, start
from world import COLD, DAY, NIGHT, World, number, rolling


class Village(World):
    def village(self):
        lane = rolling(3, 0.30)
        self.lane = lambda x, y: lane(x, y) + 0.05 * max(0.0, abs(x) - 2.0) ** 1.3
        things = [self.ground("lane", 60, self.lane, 90)]
        for i, (x, y, turn) in enumerate(((-6.0, 3, 82), (6.4, 1, -80), (-6.6, 12, 86), (6.2, 10, -92), (-6.0, 21, 80), (6.8, 20, -84), (-1.0, 32, 4))):
            things += self.house(f"house {i}", (x, y, self.lane(x, y) - 0.25), turn, lit=i != 3)
        for i, (x, y, tall) in enumerate(((-11, 6, 7), (11, 5, 8), (-12, 17, 8), (12, 15, 7), (-10, 27, 9), (10.5, 28, 8), (4.5, 34, 7))):
            things += self.pine(f"pine {i}", (x, y, self.lane(x, y) - 0.2), tall, i)
        self.place("village", things)

    def mountains(self):
        things = self.peak("summit", (20, 420, -30), 190, 250, 5, 0.38)
        for i, (x, y, wide, tall) in enumerate(((-190, 380, 170, 150), (210, 400, 180, 165), (-90, 520, 200, 190), (330, 520, 200, 180))):
            things += self.peak(f"peak {i}", (x, y, -30), wide, tall, 20 + i, 0.45)
        self.place("mountains", things)


class Valley(Village):
    """Down from the dark summit to the lit windows."""

    def make(self):
        self.paints()
        self.village()
        self.mountains()

    def cut_0(self, t, s):
        k = soft(t, 0.4, self.end - 0.4)
        self.view((mix(-3, -1, k), mix(-42, -24, k), mix(17, 7.5, k)), (mix(18, 1, k), mix(200, 30, k), mix(95, 4.0, k)), 52)
        self.light(38, 60)
        self.sky("night", NIGHT)
        self.use("mountains", "village")
        self.haze(150, share=0.60, low=-0.55, high=0.16)
        for i, x in enumerate((-6.0, 6.4, -6.0)):                               # smoke from the chimneys
            for n in range(5):
                q = (s * 0.25 + n / 5) % 1
                self.dot((x + 0.8 * q + 0.2 * math.sin(s + n + i), (3, 1, 21)[i], 5.6 + 5 * q), 0.6 + 1.8 * q, (0.72, 0.80, 0.86, 0.35 * (1 - q)), add=False)
        self.snowfall(self.eye + self.q @ Vector((0, 0, -9)), (12, 9, 7), 420, size=0.07)
        self.edges("#0d1c2c", 0.45)


class Late(Village):
    """She runs, slides, and catches herself on a post."""
    CUTS = [0.0, 2.7]

    def make(self):
        self.paints()
        self.village()
        self.mountains()
        self.ida = self.person("ida")
        self.place("post", [self.box("post", (0.20, 0.20, 1.7), (0.62, -5.2, -0.1), self.wood, 0.012), self.box("post cap", (0.34, 0.34, 0.14), (0.62, -5.2, 1.6), self.snow, 0.010)])

    def cut_0(self, t, s):
        y = mix(14.0, 0.5, t / self.end)
        at = Vector((0.25 * math.sin(s * 1.6), y, self.lane(0, y)))
        self.view((-1.7, y - 5.2, 1.15), at + Vector((0.1, 0, 1.0)), 44, shake=0.25)
        self.light(40, 40)
        self.sky("day", DAY)
        self.use("mountains", "village")
        pose = self.ida.clip("run", s * 1.05, True)
        self.ida.put(pose, at, STILL, wind=(0, 1.4, 0.2), beat=0.6, **self.ida.talk(BRW_Surprised=0.6, EYE_Surprised=0.2))
        self.ida.mood(COLD)
        for n in range(5):
            age = (s * 3.2) % 1 / 3.2 + n / 3.2
            self.puff((0.12 * (-1) ** n, y + age * 5.0, self.lane(0, y) + 0.02), age, 0.26)
        self.snowfall((0, y - 1, 2), (6, 6, 3.5), 260, (-0.4, 1.5, -1.0))

    def cut_1(self, t, s):
        slide = rush(t, 0.0, 1.5)
        y = mix(-1.0, -4.95, slide)
        self.view((-2.6, -8.2, 1.25), (0.1, mix(-3.4, -4.9, soft(t, 0, 1.4)), mix(0.92, 1.02, soft(t, 1.1, 1.8))), mix(40, 46, soft(t, 0.9, 1.8)))
        self.light(40, 40)
        self.sky("day", DAY)
        self.use("mountains", "village", "post")
        caught = soft(t, 1.15, 1.55)
        pose = self.ida.clip("slide", min(s, 0.75))
        stand = self.ida.clip("idle", s, True)
        from acting import blend
        pose = blend(pose, stand, caught)
        self.ida.bend(pose, rx(16 * (1 - soft(t, 1.7, 2.6)) * caught), "C_Spine", "C_Chest")
        if caught > 0:
            hold = self.ida.reach(dict(pose), "L", (0.50, -0.26, 0.30))
            pose = blend(pose, hold, caught)
        self.ida.head(pose, side=mix(0, -18, soft(t, 1.9, 2.4)), down=mix(0, -8, soft(t, 1.9, 2.4)))
        self.ida.put(pose, (0.08, y, self.lane(0, y)), rz(mix(0, 22, slide)), wind=(0, 1.0 * (1 - slide), 0), **self.ida.talk(BRW_Surprised=0.5 * (1 - caught), MTH_Fun=0.4 * caught))
        self.ida.mood(COLD)
        self.puff((0.75, y + 0.9, self.lane(0, y)), t - 0.25, 0.32)
        self.puff((-0.45, y + 1.3, self.lane(0, y)), t - 0.55, 0.28)
        self.puff((0.45, -4.6, self.lane(0, -5)), t - 1.2, 0.24)
        self.snowfall((0, -4, 2), (6, 6, 3.5), 240)


class Climb(World):
    """The pass: one yellow dot under the cliffs, and wind from the right."""

    def make(self):
        self.paints()
        self.ida = self.person("ida")
        self.slope = lambda x, y: 0.42 * x + 0.9 * math.sin(x * 0.09) - 0.02 * abs(y)
        things = [self.ground("pass", 90, lambda x, y: self.slope(x, y) + (0.16 * (y - 3) if y > 3 else -0.55 * max(0.0, -y - 2.5) ** 1.15), 110)]
        for i in range(16):
            x = -62 + 8.4 * i
            things.append(self.rock(f"cliff {i}", (6.5, 6 + i % 3, 15 + 5 * ((i * 7) % 4)), (x, 21 + 3 * (i % 2), self.slope(x, 0) + 5), self.cliff, 0.13, 3, 0.05, i))
        self.place("pass", things)
        self.place("mountains", [o for i, (x, y, wide, tall) in enumerate(((40, 330, 170, 230), (-170, 360, 180, 170), (220, 420, 190, 190))) for o in self.peak(f"peak {i}", (x, y, -40), wide, tall, 40 + i, 0.35)])

    def cut_0(self, t, s):
        x = mix(-3.5, 3.0, t / self.end)
        at = Vector((x, 0, self.slope(x, 0)))
        k = soft(t, 0, self.end)
        self.view(at + Vector((mix(-3, -9, k), mix(-9, -30, k), mix(1.2, 2.5, k))), at + Vector((mix(0, 3, k), 0, mix(1.0, 7.5, k))), mix(38, 48, k))
        self.light(42, 70)
        self.sky("night", NIGHT)
        self.use("mountains", "pass")
        self.haze(90, share=0.45)
        pose = self.ida.clip("creep", s * 0.9, True)
        self.ida.bend(pose, rx(14), "C_Spine", "C_Chest")
        self.ida.head(pose, down=6)
        self.ida.put(pose, at, rz(90), wind=(-1.5, 0, 0.1), beat=0.8)
        self.ida.mood(COLD)
        self.warmth(self.ida.spot("C_Hips", (-0.23, 0, -0.05)), 0.7, 0.8)
        self.snowfall(at + Vector((-1, -6, 3)), (14, 7, 7), 600, (-7.0, 0, -1.6), 0.07)
        for u in self.dice[:26]:                                                # streaks of blown snow
            q = at + Vector((((u[0] * 30 - s * 16) % 30) - 15, -7 + 6 * u[1], -1 + 9 * u[2]))
            if (q - self.eye).length < 7:                                       # one beside the lens would cross the whole picture
                continue
            self.strip(q, q + Vector((1.6 + 2 * u[3], 0, 0.1)), 0.03, (0.93, 0.97, 1.0, 0.5))
        self.edges("#0d1c2c", 0.4)


def build(scene, job, common):
    {"1": Valley, "2": Late, "5": Climb}[number(job)](scene, job, common)
