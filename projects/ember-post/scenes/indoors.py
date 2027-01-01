"""Shot 3: the last parcel on the post-house table. Shot 4: its label, and her face in its light. Shot 8: Oskar's cold hearth."""
import math
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[3] / "figures")]

import bpy
import numpy as np
from mathutils import Vector

import people as p
from stage3d import STILL, blend, glowing, keys, mix, rx, ry, rz, soft
from world import World, number

GLOOM = [(0, "#141a26"), (1, "#26303f")]


class Room(World):
    def paints(self):
        super().paints()
        self.plank = p.toon("plank", "#5a4236", shade=(0.50, 0.50, 0.66), edge=0.46, soft=0.015)
        self.dark = p.toon("dark wood", "#3f3230", shade=(0.50, 0.50, 0.66), edge=0.46, soft=0.015)
        self.paper = p.toon("paper", "#b98a55", shade=(0.60, 0.52, 0.58), edge=0.46, soft=0.015)
        self.string = p.toon("string", "#ece0c0", shade=(0.60, 0.55, 0.62), edge=0.46, soft=0.015)
        self.label = p.toon("label", "#f1e8d2", flat=True)

    def parcel(self, name, size=(0.30, 0.22, 0.17)):
        """Brown paper and string, with its foot at the origin, so that it can be moved as one thing."""
        w, d, h = size
        parts = [self.box(f"{name} paper", size, (0, 0, 0), self.paper, 0.004, 0, 0.012),
                 self.box(f"{name} string a", (0.012, d + 0.008, h + 0.008), (w * 0.17, 0, -0.004), self.string, 0.0015),
                 self.box(f"{name} string b", (w + 0.008, 0.012, h + 0.008), (0, d * 0.10, -0.004), self.string, 0.0015)]
        self.place(name, parts)
        return parts

    def carry(self, name, at, turn=STILL):
        """Show the parcel here. `at` is the middle of its foot."""
        self.use(name)
        for o in self.sets[name]:
            if not hasattr(self, "rest"):
                self.rest = {}
            rest = self.rest.setdefault(o.name, o.location.copy())
            o.location, o.rotation_quaternion = Vector(at) + turn @ rest, turn

    def walls(self, name, wide, deep, tall):
        things = [self.box(f"{name} floor", (wide, deep, 0.1), (0, 0, -0.1), self.dark, 0.0)]
        for i in range(int(wide / 0.42)):
            things.append(self.box(f"{name} plank {i}", (0.40, 0.08, tall), (-wide / 2 + 0.21 + 0.42 * i, deep / 2, 0), self.plank, 0.006))
        for x in (-wide / 2, wide / 2):
            things.append(self.box(f"{name} side", (0.08, deep, tall), (x, 0, 0), self.plank, 0.006))
        for i in range(3):
            things.append(self.box(f"{name} beam {i}", (wide, 0.20, 0.20), (0, -deep / 2 + (i + 0.5) * deep / 3, tall - 0.1), self.dark, 0.008))
        return things


class PostHouse(Room):
    def make(self):
        self.paints()
        self.ida = self.person("ida")
        things = self.walls("room", 7, 5, 2.7)
        r = np.random.default_rng(6)
        for i in range(8):                                                      # pigeonholes with letters
            for k in range(4):
                x, z = -1.68 + 0.48 * i, 0.95 + 0.36 * k
                things.append(self.box("hole", (0.46, 0.22, 0.34), (x, 2.32, z), self.dark, 0.008))
                if r.random() < 0.45:
                    things.append(self.box("letter", (0.26, 0.02, 0.17), (x + 0.03, 2.19, z + 0.04), self.label, 0.004, float(r.uniform(-6, 6))))
        things += [self.box("table", (2.3, 0.95, 0.07), (0, 0, 0.85), self.plank, 0.008, 0, 0.01)]
        things += [self.box("table leg", (0.10, 0.10, 0.85), (x, y, 0), self.dark, 0.006) for x in (-1.0, 1.0) for y in (-0.36, 0.36)]
        for i in range(30):                                                     # snow that blew in, but none near the parcel
            a, d = i * 2.4, 0.42 + 0.62 * float(r.random())
            x, y = math.cos(a) * d * 1.25, max(-0.42, min(0.42, math.sin(a) * d * 0.62))
            things.append(self.rock(f"drift {i}", (0.13, 0.08, 0.030), (x, y, 0.925), self.snow, 0.10, 2, 0.0, i, True))
        self.place("room", things)
        self.box_parts = self.parcel("parcel")

    def leaning(self, s, close=0.0):
        """Behind the table, both hands towards the parcel."""
        pose = self.ida.clip("idle", s, True)
        self.ida.bend(pose, rx(mix(4, 17, close)), "C_Spine", "C_Chest", "C_UpperChest", "C_Neck", "C_Head")
        for side, x in (("L", 0.19), ("R", -0.19)):
            free = self.ida.reach(dict(pose), side, (x, mix(-0.20, -0.42, close), mix(0.05, 0.12, close)))
            pose = free
        return pose


class Warm(PostHouse):
    """She reaches for it, and pulls her hand back."""

    def cut_0(self, t, s):
        k = soft(t, 0, self.end)
        self.view((mix(0.95, 0.55, k), mix(-2.7, -1.75, k), mix(1.62, 1.45, k)), (0.02, 0.25, mix(1.16, 1.26, k)), mix(40, 43, k))
        self.light(50, 35)
        self.sky("gloom", GLOOM)
        self.use("room")
        near = keys(t, [(0.8, 0.0), (1.9, 1.0), (2.2, 1.0), (2.45, 0.35), (3.6, 0.35), (4.5, 1.0)])
        pose = self.leaning(s, near)
        self.ida.head(pose, down=mix(6, 14, near), tilt=8 * soft(t, 3.0, 3.5))
        self.ida.put(pose, (0, 0.72, 0), STILL, **self.ida.talk(BRW_Surprised=0.8 * soft(t, 2.15, 2.4), EYE_Surprised=0.4 * soft(t, 2.15, 2.4)))
        self.ida.mood("#b7c3d6", (0.55, 0.20, 0.04), (0, -0.4, -0.8), 0.55)
        self.carry("parcel", (0, 0, 0.92))
        self.warmth((0, -0.02, 1.00), 0.42, 0.75)
        for n in range(4):                                                      # steam from the melted ring
            q = (s * 0.35 + n / 4) % 1
            self.dot((0.24 * math.sin(n * 2.1), 0.06, 0.98 + 0.45 * q), 0.10 + 0.22 * q, (0.85, 0.90, 0.95, 0.30 * (1 - q)), add=False, layer=2)
        self.edges("#0a0f18", 0.55)


class Label(PostHouse):
    """The label, then the reader."""
    CUTS = [0.0, 2.8]

    def make(self):
        super().make()
        ink = glowing("ink text", "#3a2a24")
        card = self.box("label card", (0.200, 0.004, 0.105), (0, 0, 0), self.label, 0.002)
        things = [card]
        for i, words in enumerate(("To whoever keeps", "the mountain")):
            curve = bpy.data.curves.new(f"words {i}", "FONT")
            curve.body, curve.size, curve.align_x, curve.extrude = words, 0.021, "CENTER", 0.0002
            curve.font = bpy.data.fonts.load(r"C:\Windows\Fonts\segoesc.ttf", check_existing=True)
            made = bpy.data.meshes.new_from_object(bpy.data.objects.new("words", curve))
            made.materials.clear()
            made.materials.append(ink)
            o = bpy.data.objects.new(f"words {i}", made)
            o.rotation_mode, o.location = "QUATERNION", (0, -0.0035, 0.066 - 0.034 * i)
            o.data.transform(rx(90).to_matrix().to_4x4())
            self.s.collection.objects.link(o)
            things.append(o)
        self.place("label", things)

    def cut_0(self, t, s):
        k = soft(t, 0, self.end)
        self.view((mix(0.10, 0.02, k), mix(-0.62, -0.50, k), 1.13), (0, -0.05, 1.005), 34)
        self.light(50, 35)
        self.sky("gloom", GLOOM)
        self.use("room")
        self.carry("parcel", (0, 0.02, 0.92))
        self.carry("label", (-0.01, -0.098, 0.945))
        thumb = soft(t, 0.5, 1.3)
        pose = self.leaning(s, 1.0)
        self.ida.put(pose, (mix(0.10, 0.0, thumb), 0.72, 0), STILL)
        self.warmth((0, 0.10, 1.09), 0.24, 0.8)
        self.edges("#0a0f18", 0.45)

    def cut_1(self, t, s):
        k = soft(t, 0, self.end)
        self.view((0.34, mix(-0.62, -0.50, k), 1.38), (0.0, 0.40, mix(1.455, 1.465, k)), 36)
        self.light(50, 35)
        self.sky("gloom", GLOOM)
        self.use("room")
        pose = self.leaning(s, 0.75)
        up = soft(t, 1.5, 2.1)
        self.ida.head(pose, side=-10 * up, down=mix(4, -16, up), tilt=7 * up)
        self.ida.put(pose, (0, 0.72, 0), STILL, gaze=(0, mix(8, 0, up)), **self.ida.talk(BRW_Surprised=0.5 * (1 - up), BRW_Angry=0.35 * up))
        self.ida.mood("#c9bfc0", (0.95, 0.38, 0.08), (0, -0.5, -0.8), 0.62)
        self.warmth((0.0, 0.10, 1.10), 0.40, 0.8)
        self.specks((0, 0.2, 1.4), (0.8, 0.5, 0.4), 26, 0.012, (1.0, 0.6, 0.2, 0.8), (0, 0, 0.10))
        self.edges("#0a0f18", 0.5)


class Hearth(Room):
    """He looks at the parcel, sits down slowly, and points outside."""

    def make(self):
        self.paints()
        self.ida, self.oskar = self.person("ida"), self.person("oskar")
        grey = p.toon("hearth stone", "#7c7f8a", shade=(0.50, 0.54, 0.70), edge=0.46, soft=0.015)
        things = self.walls("house", 7.5, 5.5, 2.9)
        for z in range(6):
            for x in (-1, 1):
                things.append(self.box("hearth side", (0.46, 0.75, 0.24), (x * 0.92, 2.30, 0.25 * z), grey, 0.010, 0, 0.03))
        things += [self.box("mantel", (2.6, 0.90, 0.20), (0, 2.28, 1.50), grey, 0.012, 0, 0.03), self.box("chimney", (1.9, 0.7, 1.3), (0, 2.35, 1.70), grey, 0.012),
                   self.box("fireback", (1.5, 0.06, 1.5), (0, 2.62, 0), self.dark, 0.0)]
        things += [self.box(f"dead log {i}", (0.80, 0.13, 0.13), (0.05 * i, 2.15 + 0.12 * (i % 2), 0.02 + 0.12 * (i // 2)), self.dark, 0.008, 12 * (-1) ** i) for i in range(4)]
        things += [self.box("bench", (1.5, 0.50, 0.08), (1.35, 0.85, 0.42), self.plank, 0.008, 0, 0.01)] + [self.box("bench leg", (0.10, 0.42, 0.42), (1.35 + x, 0.85, 0), self.dark, 0.006) for x in (-0.6, 0.6)]
        self.place("house", things)
        self.place("night", [self.box("window", (1.1, 0.05, 1.0), (2.55, 2.68, 1.15), glowing("night window", "#5d8798"), 0.02), self.box("bar", (0.06, 0.08, 1.0), (2.55, 2.66, 1.15), self.dark, 0.0)])
        self.parcel("parcel")

    def cut_0(self, t, s):
        k = soft(t, 0, self.end)
        self.view((mix(-1.9, -1.1, k), mix(-3.3, -2.35, k), 1.45), (mix(0.35, 0.65, k), 0.8, mix(1.10, 1.00, k)), 44)
        self.light(48, 60)
        self.sky("gloom", GLOOM)
        self.use("house", "night")
        down = soft(t, 1.3, 3.0)
        pose = blend(self.oskar.clip("idle", s, True), self.oskar.clip("sit", s, True), down)
        point = soft(t, 5.4, 6.1)
        self.oskar.head(pose, side=mix(-30, 34, point), down=mix(12, 0, point))
        if point > 0:
            pose = blend(pose, self.oskar.reach(dict(pose), "L", (0.52, -0.10, 0.52)), point)
        low = Vector((1.35, 0.92, 0.62))
        stand = Vector((1.35, 0.62, 0.0)) + Vector((0, 0, self.oskar.low(self.oskar.clip("idle", s, True), rz(-38))))
        self.oskar.put(pose, stand.lerp(low, down), rz(-38), ground=False, **self.oskar.talk(BRW_Sorrow=0.5, EYE_Sorrow=0.2))
        self.oskar.mood("#a9b8cf", (0.50, 0.18, 0.04), (-0.8, -0.2, 0), 0.5)
        hold = self.ida.clip("listen", s, True)
        for side, x in (("L", 0.15), ("R", -0.15)):
            hold = self.ida.reach(hold, side, (x, -0.30, 0.20))
        self.ida.head(hold, side=mix(8, 26, point), down=mix(8, 0, point))
        self.ida.put(hold, (-0.45, 0.45, 0), rz(62), **self.ida.talk(BRW_Surprised=0.4 * point))
        self.ida.mood("#a9b8cf", (0.75, 0.28, 0.06), (0.7, -0.4, -0.3), 0.55)
        at = (self.ida.spot("L_Hand") + self.ida.spot("R_Hand")) / 2 + Vector((0.03, 0, -0.06))
        self.carry("parcel", at, rz(62))
        self.warmth(at + Vector((0, -0.05, 0.10)), 0.50, 0.8)
        self.edges("#0a0f18", 0.55)


def build(scene, job, common):
    {"3": Warm, "4": Label, "8": Hearth}[number(job)](scene, job, common)
