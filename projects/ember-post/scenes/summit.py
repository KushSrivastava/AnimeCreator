"""Shots 9 to 14: the hill opens an eye, rises, takes the ember back, lights up, flies, and the sun returns to the valley."""
import math
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / "figures")]

import numpy as np
from mathutils import Vector

import people as p
from indoors import Room
from stage3d import STILL, blend, glowing, keys, mix, rush, rx, ry, rz, set_mood, soft
from world import COLD, DAWN, NIGHT, number, rolling

SIZE = 3.4                                              # the Hearthback beside a person


class Summit(Room):
    """The snowfield on the top, with the creature, the two people and the parcel."""

    def make(self):
        self.paints()
        self.ida, self.oskar = self.person("ida"), self.person("oskar")
        self.beast = self.animal("hearthback", "dragon.npz", SIZE)
        self.beast.line = 2.2
        self.embers = sorted((m for m in self.beast.materials if m.name.startswith("ember ")), key=lambda m: int(m.name.split()[1].split(".")[0]))
        self.land = rolling(9, 0.30)
        self.place("field", [self.ground("field", 70, self.land, 100)])
        self.place("mountains", [o for i, (x, y, w, h) in enumerate(((-210, 330, 180, 120), (30, 420, 190, 105), (230, 340, 180, 130))) for o in self.peak(f"peak {i}", (x, y, -60), w, h, 90 + i, 0.4)])
        r, drifts = np.random.default_rng(12), []
        for i in range(26):                                                     # the snow that lies on its back
            a = i * 2.4
            drifts.append(self.rock(f"drift {i}", (1.9, 1.7, 0.95), (math.cos(a) * 2.6 * float(r.random()) ** 0.5, 1.0 + math.sin(a) * 4.4 * float(r.random()) ** 0.5, 0.35), self.snow, 0.07, 3, 0.0, i, True))
        self.place("drifts", drifts)
        self.lying = [o.location.copy() for o in drifts]
        self.parcel("parcel", (0.26, 0.20, 0.15))
        self.stand = Vector((0, -7.4, 0))

    def scene(self, sky=NIGHT, high=42, side=50):
        self.light(high, side)
        self.sky("night" if sky is NIGHT else "dawn", sky)
        self.use("mountains", "field")

    def heat(self, share, light=COLD, rim=(0, 0, 0)):
        """`share` of the plates glows, from the neck to the tail."""
        self.beast.mood(light, rim, (0, 0.2, 0.9), 0.45)
        if share > 0:
            set_mood(self.embers)
        for i, m in enumerate(self.embers):
            beat = 0.92 + 0.08 * math.sin(self.held * 4 + i * 0.7)
            m.node_tree.nodes["heat"].inputs[0].default_value = max(0.0, min(1.0, share * (len(self.embers) + 3) - i)) * beat

    def holding(self, who, s, out=0.0):
        """Both hands around the parcel; `out` stretches the arms. Returns the pose."""
        pose = who.clip("listen", s, True)
        for side, x in (("L", 0.14), ("R", -0.14)):
            pose = who.reach(pose, side, (x, mix(-0.26, -0.50, out), mix(0.16, 0.34, out)))
        return pose

    def give(self, who, turn, power=1.0):
        at = (who.spot("L_Hand") + who.spot("R_Hand")) / 2 + turn @ Vector((0, -0.05, -0.05))
        self.carry("parcel", at, turn)
        self.warmth(at + Vector((0, 0, 0.12)), 0.6 * power, min(1.0, power))
        return at


class Hill(Summit):
    """One of the hills looks at her."""
    CUTS = [0.0, 3.4]

    def cut_0(self, t, s):
        self.view((mix(1.0, 0.6, soft(t, 0, 3)), -12.8, 1.75), (mix(0.0, -0.2, soft(t, 0, 3)), 0, 1.45), 46)
        self.scene()
        self.use("drifts")
        self.beast.put([("idle", 0.4, True, 1.0)], (0, 0, -3.0))
        self.heat(0)
        turn = rz(180)
        pose = self.holding(self.ida, s)
        self.ida.head(pose, side=mix(-24, 10, soft(t, 1.0, 2.2)), down=2)
        self.ida.put(pose, (-0.75, -7.8, self.land(-0.75, -7.8)), turn, wind=(-0.7, 0, 0))
        self.ida.mood(COLD)
        self.give(self.ida, turn, 0.8)
        self.haze(30, share=0.35, low=-0.2, high=0.12)
        self.snowfall((0, -7, 2), (8, 4, 4), 320, (-2.2, 0, -1.1), 0.05)
        self.edges("#0d1c2c", 0.4)

    def cut_1(self, t, s):
        """The eye, and then she takes a step back."""
        self.beast.put([("idle", 0.4, True, 1.0)], (0, 0, -1.7))
        head = self.beast.spot("head")
        k = soft(t, 0, self.end)
        self.view(head + Vector((mix(3.0, 2.3, k), -2.5, 0.9)), head + Vector((0.1, -0.35, 0.15)), 40)
        self.scene()
        self.use("drifts")
        self.heat(0)
        lid = 1 - soft(t, 0.7, 1.3)
        for x in (-1, 1):                                                       # snow slides off the brow while it wakes
            self.smoke(head + Vector((0.4 * x, -0.2, 0.5)), t - 0.9, 0.35, "#f4f8fb", "#b9cbdc", 7, 1.0, 60, -0.2, 0.3)
        self.veil("#0d1c2c", 0.35 * lid)
        self.snowfall(head, (4, 4, 3), 220, (-1.6, 0, -0.9), 0.04)
        self.edges("#0d1c2c", 0.5)


class Rise(Summit):
    """It stands up out of the snow and roars; the two of them hold on to their hats."""

    def cut_0(self, t, s):
        up, roar = soft(t, 0.4, 2.4), soft(t, 2.8, 3.2) * (1 - soft(t, 5.6, 6.4))
        self.view((mix(3.6, 4.6, up), mix(-11.5, -13.8, up), mix(1.3, 1.1, up)), (0.2, -1.5, mix(1.2, 3.1, up)), 52, shake=0.5 * up * (1 - soft(t, 2.2, 2.8)) + 1.0 * roar)
        self.scene()
        self.use("drifts")
        parts = [("idle", s, True, 1.0)]
        if roar > 0:
            parts.append(("roar", max(0.0, s - 2.6), False, roar))
        self.beast.put(parts, (0, 0, mix(-1.7, 0.0, up)))
        self.heat(0)
        for i, (o, rest) in enumerate(zip(self.sets["drifts"], self.lying)):    # its blanket of snow slides to the sides
            way = 1 if rest.x > 0 else -1
            gone = soft(t, 0.6 + 0.03 * i, 2.2 + 0.03 * i)
            o.location = rest + Vector((way * 4.2 * gone, 0, 0.9 * math.sin(math.pi * gone) - 1.3 * gone))
        for i in range(6):
            self.puff((mix(-4, 4, i / 5), -2.2 + 0.6 * (i % 2), 0.2), t - 0.8 - 0.22 * i, 1.5)
        for who, x, y in ((self.ida, 0.9, -8.3), (self.oskar, -0.1, -8.0)):
            pose = who.clip("defend", 0.5) if who is self.ida and roar > 0.02 else who.clip("idle", s, True)
            pose = blend(who.clip("idle", s, True), pose, roar)
            who.bend(pose, rx(10 * roar), "C_Spine", "C_Chest")
            who.put(pose, (x, y, self.land(x, y)), rz(168), wind=(-0.4, -1.6 * roar, 0.2), beat=0.8, **who.talk())
            who.mood(COLD)
        if roar > 0:
            self.rush_lines((0, -7, 2), (0, -1, 0), 40, (2.0, 6.0), colour=(0.95, 0.98, 1.0, 0.55 * roar))
        self.snowfall((0, -7, 2.5), (9, 5, 5), 380, (-1.6, -5.0 * roar, -1.0), 0.05)
        self.edges("#0d1c2c", 0.4)


class Offer(Summit):
    """She walks up to it, one step at a time, and holds the parcel out."""

    def cut_0(self, t, s):
        walk = soft(t, 0.2, 4.6)
        low = soft(t, 4.4, 6.6)
        self.beast.put([("idle", s * 0.7, True, 1.0)], (0, 0, 0), more={"neck_01": rx(10 * low), "head": rx(8 * low)} if False else None)
        head = self.beast.spot("head")
        y = mix(-9.6, head.y - 2.1, walk)
        at = Vector((head.x - 0.15, y, self.land(head.x, y)))
        k = soft(t, 0, self.end)
        middle = (at.y + head.y) / 2
        self.view((mix(6.4, 4.9, k), middle - 1.3, 1.45), (at.x, middle - 0.1, mix(1.75, 1.90, k)), 54)
        self.scene()
        turn, out = rz(180), soft(t, 4.8, 5.8)
        legs = blend(self.ida.clip("idle", s, True), self.ida.clip("creep", s * 0.9, True), 1 - soft(t, 4.2, 4.8))
        arms = self.holding(self.ida, s, out)
        pose = {b: (arms[b] if b[0] in "LR" and not any(part in b for part in ("Leg", "Foot", "Toe")) else q) for b, q in legs.items()}
        self.ida.head(pose, down=mix(-4, -20, low))
        self.ida.put(pose, at, turn, wind=(-0.5, 0, 0), **self.ida.talk(BRW_Sorrow=0.3, BRW_Surprised=0.3 * out))
        self.heat(0, COLD, tuple(v * out for v in (0.55, 0.20, 0.04)))
        self.ida.mood(COLD, (0.85, 0.32, 0.07), (0.3, 0.8, -0.2), 0.5)
        self.give(self.ida, turn, mix(0.8, 1.5, out))
        for n in range(3):                                                      # its breath in the cold air
            q = (s * 0.30 + n / 3) % 1
            self.dot(head + Vector((0.1, -0.9 - 1.0 * q, -0.1 + 0.4 * q)), 0.3 + 1.0 * q, (0.85, 0.91, 0.96, 0.22 * (1 - q)), add=False, layer=2)
        self.snowfall((1, y, 2), (7, 5, 4), 320, (-1.0, 0, -0.9), 0.05)
        self.edges("#0d1c2c", 0.4)


class Kindle(Summit):
    """The ember goes home, and the coals wake one after another."""
    CUTS = [0.0, 3.2]

    def cut_0(self, t, s):
        self.beast.put([("idle", s * 0.7, True, 1.0)], (0, 0, 0))
        head = self.beast.spot("head")
        k = soft(t, 0, self.end)
        self.view(head + Vector((mix(4.8, 4.1, k), -2.4, -0.3)), head + Vector((0, -1.15, -0.45)), 50)
        self.scene()
        turn, y = rz(180), head.y - 2.1
        self.ida.put(self.holding(self.ida, s, 1.0), (head.x - 0.15, y, self.land(head.x, y)), turn, wind=(0, 0.8 * soft(t, 1.0, 1.6), 0.1), **{"BRW_Surprised": 0.6, "MTH_A": 0.25})
        flow = soft(t, 0.8, 2.6)
        self.ida.mood(COLD, (0.95, 0.42, 0.10), (0.3, 0.8, 0.1), 0.5)
        self.heat(0, COLD, tuple(v * flow for v in (0.80, 0.32, 0.07)))
        at = self.give(self.ida, turn, 1.6 * (1 - 0.8 * flow))
        mouth = head + Vector((0, -0.55, -0.15))
        for i, u in enumerate(self.dice[:70]):                                  # sparks that fly from the parcel to its mouth
            q = (s * 0.9 + u[0]) % 1
            if t > 0.6 and q < 1:
                way = at.lerp(mouth, q) + Vector((0.35 * math.sin(q * 6 + u[1] * 6), 0, 0.30 * math.sin(math.pi * q) * (u[2] * 2 - 0.4)))
                self.dot(way, 0.05 + 0.07 * u[3], (1.0, 0.62, 0.20, 0.95 * math.sin(math.pi * q)), layer=5)
        self.dot(mouth, 2.2 * flow, (1.0, 0.45, 0.10, 0.6 * flow), layer=4)
        self.edges("#0d1c2c", 0.45)

    def cut_1(self, t, s):
        k, lit = soft(t, 0, self.end), soft(t, 0.4, 3.6)
        self.view((mix(6.5, 9.5, k), mix(-3.0, 3.5, k), mix(4.6, 5.2, k)), (0, mix(-1.4, 1.6, k), 2.0), 48)
        self.scene()
        self.beast.put([("idle", s, True, 1.0)], (0, 0, 0))
        self.heat(lit, COLD, tuple(v * lit for v in (0.85, 0.36, 0.08)))
        for i in range(int(lit * 7)):
            self.dot((0, mix(-2.6, 6.0, i / 7), 3.0), 3.4, (1.0, 0.40, 0.08, 0.20), layer=2)
        self.specks((0, 1, 3.6), (3, 6, 2), int(90 * lit), 0.06, (1.0, 0.6, 0.2, 0.9), (0, 0, 0.9), layer=4)
        self.snowfall((3, 0, 3), (8, 7, 5), 200 if lit < 0.6 else 60, (-0.8, 0, -0.7), 0.05)
        self.edges("#0d1c2c", 0.4 * (1 - 0.6 * lit))


class Flight(Summit):
    """It takes off, and a line of orange crosses the sky."""
    CUTS = [0.0, 4.2]

    def cut_0(self, t, s):
        rise = soft(t, 1.0, 4.4)
        fly = soft(t, 1.9, 2.7)
        parts = [("take_off", min(s * 0.9, 2.2), False, 1.0)] + ([("flap", s, True, fly)] if fly > 0 else [])
        self.beast.put(parts, (3.0 * rise, 5 * rise, 9.5 * rise ** 1.4))
        high = (self.beast.spot("head") + self.beast.at) / 2                    # the camera follows the creature itself
        self.view((-5.6, -17.5, 1.1), Vector((0, 0, 3.4)).lerp(high, soft(t, 0.8, 2.4)), 64, shake=0.5 * soft(t, 0.9, 1.3) * (1 - soft(t, 2.2, 3)))
        self.scene()
        self.heat(1, "#dfe3ea", (0.85, 0.36, 0.08))
        self.dot(high + Vector((0, 0.8, 0)), 9, (1.0, 0.42, 0.10, 0.25), layer=2)
        for who, x, y in ((self.ida, -1.9, -9.2), (self.oskar, -3.0, -9.0)):
            pose = who.clip("idle", s, True)
            who.head(pose, side=-6, down=mix(-6, -26, rise))
            who.put(pose, (x, y, self.land(x, y)), rz(172), wind=(-0.3, -1.4 * soft(t, 1.0, 1.4), 0.2), beat=0.8)
            who.mood(COLD, (0.80, 0.36, 0.10), (0.2, 0.7, 0.6), 0.5)
        for i in range(5):
            self.puff((mix(-4, 4, i / 4), -2, 0.1), t - 1.05 - 0.05 * i, 1.7)
        self.snowfall((0, -8, 3), (9, 5, 5), 240, (0, -1.0, -0.8), 0.05)

    def cut_1(self, t, s):
        k = t / self.end
        x, y, z = mix(-70, 62, k), 150, 34 + 16 * math.sin(math.pi * (0.15 + 0.6 * k))
        self.view((0, -12, 2.0), (mix(-10, 10, soft(t, 0, self.end)), 150, 34), 56)
        self.light(30, 70)
        self.sky("night", NIGHT)
        self.sky("dawn", DAWN, share=0.75 * soft(t, 0.5, 5.2))
        self.use("mountains", "field")
        self.beast.put([("flap", s, True, 1.0)], (x, y, z), rz(90) @ rx(-6))
        self.heat(1, "#dfe3ea", (0.95, 0.42, 0.10))
        path = [(mix(-70, 62, q), 151, 39 + 16 * math.sin(math.pi * (0.15 + 0.6 * q))) for q in np.linspace(max(0, k - 0.6), k, 24)]
        rows = [(Vector(q) + Vector((0, 0, 1.7 * i / 23)), Vector(q) - Vector((0, 0, 1.7 * i / 23))) for i, q in enumerate(path)]
        colours = [((1.0, 0.52, 0.16, 0.85 * i / 23), (1.0, 0.30, 0.06, 0.55 * i / 23)) for i in range(24)]
        self.ribbon(rows, colours, True, 1)
        self.dot((x, y - 2, z + 3), 26, (1.0, 0.50, 0.14, 0.35), layer=2)
        for u in self.dice[:170]:                                               # the snow has turned to rain
            q = Vector((u[0] * 26 - 13, -4 + 14 * u[1], (u[2] * 12 - s * 11 * (0.8 + 0.4 * u[3])) % 12 - 1))
            self.strip(q, q + Vector((0.02, 0, 0.42)), 0.012, (0.90, 0.95, 1.0, 0.5 * soft(t, 0.4, 1.6)))


class Delivered(Summit):
    """Dawn. She ticks the book, looks up, and smiles."""

    def make(self):
        super().make()
        cover = p.toon("book", "#7b3b3b", shade=(0.55, 0.50, 0.60), edge=0.46, soft=0.015)
        self.place("book", [self.box("cover", (0.15, 0.20, 0.012), (0, 0, 0), cover, 0.002), self.box("pages", (0.14, 0.19, 0.012), (0, 0, 0.012), self.label, 0.001)])
        self.place("sun", [self.rock("sun", (26, 2, 26), (-38, 520, 66), glowing("sun disc", "#fff0c0"), 0.0, 4, 0.0, 1, True)])

    def cut_0(self, t, s):
        k, up = soft(t, 0, self.end), soft(t, 3.6, 4.6)
        self.view((mix(0.9, 1.9, k), mix(-2.0, -4.4, k), mix(1.55, 1.7, k)), (mix(0.05, 0.6, k), 0, mix(1.40, 1.45, k)), mix(38, 48, k))
        self.light(36, 60)
        self.sky("dawn", DAWN)
        self.use("mountains", "field", "sun")
        self.dot((-38, 500, 66), 260, (1.0, 0.75, 0.35, 0.55), layer=0)
        turn, pose = rz(14), self.ida.clip("idle", s, True)
        pose = self.ida.reach(pose, "L", (0.10, -0.30, 0.26))
        write = (1 - soft(t, 2.6, 3.2)) * soft(t, 0.4, 0.8)
        pose = self.ida.reach(pose, "R", (-0.02 + 0.03 * write * math.sin(s * 11), -0.33, mix(0.20, 0.34, 1 - up)))
        self.ida.fist(pose, "R", 40)
        self.ida.head(pose, side=mix(0, -12, up), down=mix(20, -6, up))
        smile = soft(t, 4.4, 5.2)
        self.ida.put(pose, (0, 0, self.land(0, 0)), turn, wind=(-0.35, 0, 0.1), **self.ida.talk(MTH_Fun=0.8 * smile, EYE_Fun=0.5 * smile, BRW_Fun=0.5 * smile))
        self.ida.mood("#fff1dc", (0.95, 0.62, 0.25), (0.4, 0.9, 0.2), 0.5)
        self.carry("book", self.ida.spot("L_Hand") + turn @ Vector((-0.07, -0.05, 0.02)), turn @ rx(24))
        self.specks((0.5, 1, 1.6), (4, 3, 2), 50, 0.025, (1.0, 0.82, 0.5, 0.7), (0.1, 0, 0.12))


def build(scene, job, common):
    {"9": Hill, "10": Rise, "11": Offer, "12": Kindle, "13": Flight, "14": Delivered}[number(job)](scene, job, common)
