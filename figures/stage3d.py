"""A stage for 3D scenes: actors, camera, sky, light, and effects that are drawn anew for each frame. Runs inside Blender.

A scene is a class made from `Film`. It has CUTS (when each cut begins) and one method for each cut: `cut_0(t, s)`, `cut_1(t, s)`, ...
t is the time in the cut for camera and places, s the same time held on twos for the drawings of the figures.
Everything is hidden at the start of a frame; what the method poses, uses or draws is shown. So a cut lists only what is in it.
"""
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

import people as p
from acting import STILL, Beast, Body, Clips, blend, drop, facing, keys, mix, rush, rx, ry, rz, soft  # noqa: F401
from common import generated

UP = Vector((0, 0, 1))
LEGS = [f"{side}_{part}" for side in "LR" for part in ("UpperLeg", "LowerLeg", "Foot", "ToeBase")]
SOLES = [("L_Foot", (0, 0.02, -0.085)), ("R_Foot", (0, 0.02, -0.085)), ("L_ToeBase", (0, -0.05, -0.025)), ("R_ToeBase", (0, -0.05, -0.025)),
         ("L_LowerLeg", (0, -0.02, -0.05)), ("R_LowerLeg", (0, -0.02, -0.05)), ("C_Hips", (0, 0.05, -0.12))]


def rgb(colour) -> tuple:
    return tuple(p.lin(colour)[:3]) if isinstance(colour, str) else tuple(colour[:3])


def rgba(colour, alpha=1.0) -> tuple:
    return (*rgb(colour), alpha)


def paint(name: str, size: tuple, make):
    """A picture made by code: make(u, v) gives red, green, blue, alpha; u to the right, v upwards."""
    found = bpy.data.images.get(name)
    if found:
        return found
    u, v = np.meshgrid((np.arange(size[0]) + 0.5) / size[0], (np.arange(size[1]) + 0.5) / size[1])
    return p.picture(name, np.stack([np.broadcast_to(np.asarray(c, float), u.shape) for c in make(u, v)], -1))


def value_noise(u, v, seed=0, wrap=(8, 8), octaves=4):
    """Soft noise between 0 and 1 that repeats, so that it has no seam."""
    rng, total, share = np.random.default_rng(seed), 0, 0
    for o in range(octaves):
        nx, ny = wrap[0] * 2 ** o, wrap[1] * 2 ** o
        grid = rng.uniform(0, 1, (ny, nx))
        x, y = (u % 1) * nx, (v % 1) * ny
        i, j = x.astype(int) % nx, y.astype(int) % ny
        a, b = x - np.floor(x), y - np.floor(y)
        a, b = a * a * (3 - 2 * a), b * b * (3 - 2 * b)
        i2, j2 = (i + 1) % nx, (j + 1) % ny
        total = total + ((grid[j, i] * (1 - a) + grid[j, i2] * a) * (1 - b) + (grid[j2, i] * (1 - a) + grid[j2, i2] * a) * b) * 0.5 ** o
        share += 0.5 ** o
    return total / share


def mood_nodes(material):
    """Gives a cartoon material a colour of the light, and a rim of light from one side. They are changed with `Mood`."""
    tree = material.node_tree
    glow = next((n for n in tree.nodes if n.type == "EMISSION"), None)
    if not glow or "mood" in tree.nodes or not glow.inputs[0].links:
        return
    N, L = tree.nodes.new, tree.links.new
    last = glow.inputs[0].links[0].from_socket
    light = N("ShaderNodeMix")
    light.data_type, light.blend_type, light.name = "RGBA", "MULTIPLY", "mood"
    light.inputs[0].default_value, light.inputs[7].default_value = 1, (1, 1, 1, 1)
    L(last, light.inputs[6])
    last = light.outputs[2]
    if material.name.split(".")[0] != "ink":
        where, dot, edge, both, cut, rim = N("ShaderNodeNewGeometry"), N("ShaderNodeVectorMath"), N("ShaderNodeLayerWeight"), N("ShaderNodeMath"), N("ShaderNodeMapRange"), N("ShaderNodeMix")
        dot.operation, dot.name, both.operation, cut.name, rim.name = "DOT_PRODUCT", "rim side", "MULTIPLY", "rim cut", "rim"
        rim.data_type, rim.blend_type = "RGBA", "ADD"
        cut.inputs[1].default_value, cut.inputs[2].default_value = 0.42, 0.47
        rim.inputs[7].default_value = (0, 0, 0, 1)
        edge.inputs[0].default_value = 0.5
        L(where.outputs["Normal"], dot.inputs[0]); L(dot.outputs["Value"], both.inputs[0]); L(edge.outputs["Facing"], both.inputs[1])
        L(both.outputs[0], cut.inputs[0]); L(cut.outputs[0], rim.inputs[0]); L(last, rim.inputs[6])
        last = rim.outputs[2]
    L(last, glow.inputs[0])


def set_mood(materials, light=(1, 1, 1), rim=(0, 0, 0), side=(0, 1, 0.3), wide=0.5):
    side = Vector(side).normalized()
    for material in materials:
        nodes = material.node_tree.nodes
        if "mood" in nodes:
            nodes["mood"].inputs[7].default_value = rgba(light)
        if "rim" in nodes:
            nodes["rim"].inputs[7].default_value = rgba(rim)
            nodes["rim side"].inputs[1].default_value = side
            nodes["rim cut"].inputs[1].default_value, nodes["rim cut"].inputs[2].default_value = 1 - wide, 1.05 - wide


class Actor:
    """Someone or something from a .blend file: a person, or a beast with its own clips."""

    def __init__(self, film, name, objects, size=1.0):
        self.film, self.name, self.size = film, name, size
        self.arm = next(o for o in objects if o.type == "ARMATURE")
        self.meshes = [o for o in objects if o.type == "MESH"]
        self.inks = [(m, m.thickness) for o in self.meshes for m in o.modifiers if m.name == "ink"]
        self.windy = [(o.name.lower(), o.data.shape_keys.key_blocks) for o in self.meshes if o.data.shape_keys and "wind x" in o.data.shape_keys.key_blocks]
        self.materials = list({m.name: m for o in self.meshes for m in o.data.materials if m}.values())
        for m in self.materials:
            mood_nodes(m)
        self.near = [Vector()]
        self.on = False
        self.line = 1.9                                         # the thinnest line, in pixels of a film 1920 wide
        self.seed = sum(ord(c) for c in name)

    def show(self, on=True):
        if on != self.on or on is False:
            for o in self.meshes:
                o.hide_render = not on
        self.on = on

    def mood(self, light="#ffffff", rim=(0, 0, 0), side=(0, 1, 0.3), wide=0.5):
        set_mood(self.materials, light, rim, side, wide)

    def thicken(self, eye, pixel):
        far = min((q - eye).length for q in self.near)
        for ink, thick in self.inks:
            ink.thickness = min(max(thick, self.line * pixel * far / self.size * (thick / self.inks[0][1]) ** 0.5), thick * 7)


class Person(Actor):
    def __init__(self, film, name, objects):
        super().__init__(film, name, objects)
        self.body = Body(self.arm, next(o for o in self.meshes if o.name.startswith(f"{name} face")))
        self.at = Vector()
        self.eyes = [b for b in self.arm.pose.bones if b.name.endswith("FaceEye")]
        for b in self.eyes:
            b.rotation_mode = "QUATERNION"

    def clip(self, name, seconds, loop=False):
        return self.film.people.at(name, seconds, loop)[0]

    # ---- changing a pose before it is shown

    def low(self, pose, turn) -> float:
        """How high the hips are when the lowest part of the body touches the ground."""
        return -min(self.body.joint(pose, Vector(), turn, name, Vector(offset)).z for name, offset in SOLES)

    def bend(self, pose, turn, *names):
        self.body.bend(pose, turn, *names)
        return pose

    def head(self, pose, side=0.0, down=0.0, tilt=0.0):
        """Turn the head: side to their left, down, tilt. The neck takes a part of it."""
        self.bend(pose, rz(side * 0.4) @ rx(down * 0.4) @ ry(tilt * 0.4), "C_Neck")
        return self.bend(pose, rz(side) @ rx(down) @ ry(tilt), "C_Head")

    def back(self, pose, turn):
        """Turn everything above the hips, more towards the top."""
        parts = ["C_Spine", "C_Chest", "C_UpperChest"]
        above = [b for b in pose if b[2:] not in ("UpperLeg", "LowerLeg", "Foot", "ToeBase", "Hips") and b not in parts]
        for i, name in enumerate(parts):
            self.bend(pose, STILL.slerp(turn, (i + 1) / 3), name)
        return self.bend(pose, turn, *above)

    def arms(self, pose, turn, side="LR", also=()):
        for s in side:
            self.bend(pose, turn, *(b for b in pose if b.startswith(f"{s}_") and b not in LEGS))
        return pose

    def reach(self, pose, side, target, elbow=(0, 1, -0.6), hand=None):
        """Bring the hand to a point, measured from the hips in the space of the person (they look to -y, +x is their left)."""
        b, way = self.body, 1 if side == "L" else -1
        root = b.joint(pose, Vector(), STILL, f"{side}_UpperArm")
        return self._limb(pose, root, Vector(target), Vector(elbow), Vector((way, 0, 0)), f"{side}_UpperArm", f"{side}_LowerArm", f"{side}_Hand", hand)

    def step(self, pose, side, target, knee=(0, -1, 0.1), foot=None):
        """Bring the ankle to a point, measured like in `reach`."""
        b = self.body
        root = b.joint(pose, Vector(), STILL, f"{side}_UpperLeg")
        self._limb(pose, root, Vector(target), Vector(knee), Vector((0, 0, -1)), f"{side}_UpperLeg", f"{side}_LowerLeg", f"{side}_Foot", foot or STILL)
        pose[f"{side}_ToeBase"] = pose[f"{side}_Foot"]
        return pose

    def _limb(self, pose, root, target, pole, along, upper, lower, end, hand):
        heads = self.body.heads
        a, c = (heads[lower] - heads[upper]).length, (heads[end] - heads[lower]).length
        way = target - root
        d = max(abs(a - c) + 1e-3, min(way.length, (a + c) * 0.999))
        way = way.normalized()
        out = (pole - way * pole.dot(way)).normalized()
        k = (a * a + d * d - c * c) / (2 * d)
        joint = root + way * k + out * math.sqrt(max(0.0, a * a - k * k))
        old = pose.get(lower, STILL)
        for name, start, stop, bone, tip in ((upper, root, joint, upper, lower), (lower, joint, root + way * d, lower, end)):
            rest = (heads[tip] - heads[bone]).normalized()
            pose[name] = rest.rotation_difference((stop - start).normalized())
        change = pose[lower] @ old.inverted()
        side = end[0]
        if hand is not None or end.endswith("Hand"):
            now = pose.get(end, old)
            pose[end] = hand if hand is not None else pose[lower]
            for b in pose:                                      # the fingers go with the hand
                if b.startswith(f"{side}_") and any(b[2:].startswith(f) for f in ("Thumb", "Index", "Middle", "Ring", "Little")):
                    pose[b] = pose[end] @ now.inverted() @ pose[b] if end.endswith("Hand") else pose[b]
        return change and pose

    @staticmethod
    def hand(side, fingers, palm):
        """The turn of a hand whose fingers and palm point these ways (in the space of the person)."""
        a, b = Vector(fingers).normalized(), Vector(palm)
        b = (b - a * a.dot(b)).normalized()
        way = 1 if side == "L" else -1                          # in the T-pose the fingers point to the side and the palm down
        x, z = a * way, -b
        return Matrix((x, z.cross(x), z)).transposed().to_quaternion()

    @staticmethod
    def grip(side, blade, fingers):
        """The turn of a hand that holds something that points along `blade` (in the T-pose it points forward)."""
        y = -Vector(blade).normalized()
        a = Vector(fingers)
        x = (a - y * y.dot(a)).normalized() * (1 if side == "L" else -1)
        return Matrix((x, y, x.cross(y))).transposed().to_quaternion()

    def fist(self, pose, sides="LR", curl=62):
        for s in sides:
            self.body.fist(pose, s, curl)
        return pose

    # ---- showing it

    def put(self, pose, at, turn=STILL, ground=True, wind=(0, 0, 0), beat=0.35, **face):
        """Pose the person. With `ground`, `at` is the place on the ground, else that of the hips."""
        at = Vector(at)
        hips = at + UP * self.low(pose, turn) if ground else at
        self.body.pose(pose, hips, turn)
        self.base = at if ground else hips                      # a larger figure grows from the ground, or from the hips
        self.arm.scale, self.arm.location = (self.size,) * 3, self.base + (self.arm.location - self.base) * self.size
        self.at, self.turned, self.now = hips, turn, pose
        self.near = [self.spot("C_Hips"), self.spot("C_Head", (0, 0, 0.08))]
        self.look(**face)
        self.blow(Vector(wind), beat)
        self.show()
        return hips

    def spot(self, joint, offset=(0, 0, 0)):
        """Where a point of the body is in the world, in the pose that was put last."""
        return self.base + (self.body.joint(self.now, self.at, self.turned, joint, Vector(offset)) - self.base) * self.size

    def look(self, blink=True, gaze=None, **face):
        t = self.film.held
        if blink:                                               # nobody stares: a blink about every three seconds
            phase = (t + self.seed * 0.37) % 3.1
            shut = max(0.0, 1 - abs(phase - 0.09) / 0.09)
            face["EYE_Close"] = max(face.get("EYE_Close", 0.0), shut)
        self.body.look(**face)
        side, down = gaze or (0, 0)
        for b in self.eyes:
            rest = b.bone.matrix_local.to_quaternion()
            b.rotation_quaternion = rest.inverted() @ (rz(side) @ rx(down)) @ rest

    def talk(self, speaker=None, **face) -> dict:
        """The face with the lips of the voice."""
        open_, wide = self.film.lips(speaker or self.name)
        shape = {"MTH_A": min(1.0, open_ * 0.85), "MTH_I": max(0.0, wide) * open_ * 0.6, "MTH_O": max(0.0, -wide) * open_ * 0.6}
        return {**face, **{k: max(v, face.get(k, 0)) for k, v in shape.items()}}

    def blow(self, wind, beat):
        s = self.film.held
        for name, key in self.windy:
            bone = "C_Head" if "hair" in name else "C_UpperChest" if "cape" in name or "hood" in name else "C_Hips"
            local = (self.turned @ self.now[bone]).inverted() @ wind
            if "hair" in name:
                local.y = max(local.y, -0.10)                   # it must not cover the eyes
            elif "cape" not in name:
                local.x, local.y = local.x * 0.3, local.y * 0.3 if local.y > 0 else local.y
            for axis, value in zip("xyz", local):
                key[f"wind {axis}"].value = value
            power = min(1.6, wind.length * 0.9 + 0.04) * beat / 0.35
            one, two = math.sin(s * 21 + self.seed), math.cos(s * 17 + self.seed)
            if "hair" not in name:                              # cloth beats outwards only, or it would go through the body
                one, two = 0.6 + 0.4 * one, 0.6 + 0.4 * two
            if "flutter" in key:
                key["flutter"].value = power * one
            if "flutter 2" in key:
                key["flutter 2"].value = power * two


class Animal(Actor):
    def __init__(self, film, name, objects, clips, size):
        super().__init__(film, name, objects, size)
        self.body = Beast(self.arm, Clips(HERE / "parts" / clips))

    def put(self, parts, at, turn=STILL, more=None, keep=None, near=("head",)):
        """Pose it. `keep` = (bone, place): this bone comes to this place, whatever the clip does."""
        at = Vector(at)
        self.body.pose(parts, more or {}, at, turn, self.size)
        if keep:
            bpy.context.view_layer.update()
            at = at + Vector(keep[1]) - self.arm.matrix_world @ self.arm.pose.bones[keep[0]].head
            self.arm.location = at
        bpy.context.view_layer.update()
        self.at = at
        self.near = [self.spot(b) for b in near]
        self.show()

    def spot(self, bone, tail=False):
        b = self.arm.pose.bones[bone]
        return self.arm.matrix_world @ (b.tail if tail else b.head)


class Film:
    CUTS = [0.0]

    def __init__(self, scene, job, common):
        self.s, self.job, self.common = scene, job, common
        scene.render.filter_size, scene.eevee.taa_render_samples = 1.2, 10
        self.home = Path(job["template"]).resolve().parent
        self.length = job["frames"] / job["fps"]
        self.cam = common.camera
        self.cam.data.clip_start, self.cam.data.clip_end, self.cam.rotation_mode = 0.05, 4000, "QUATERNION"
        self.people = Clips(HERE / "parts/people.npz")
        self.sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
        self.sun.data.energy, self.sun.rotation_mode = 3.2, "QUATERNION"
        scene.collection.objects.link(self.sun)
        self.rng = np.random.default_rng(job["seed"])
        self.dice = np.random.default_rng(job["seed"] + 1).uniform(0, 1, (900, 6))
        self.actors, self.sets, self.current, self.pools, self.skies, self.cards = [], {}, None, {}, {}, {}
        self.voices = (job["params"] or {}).get("talk") or []
        self.cuts = [getattr(self, f"cut_{i}") for i in range(len(self.CUTS))]
        self.now = self.held = 0.0
        self.make()
        common.channels.clear()
        common.channel(lambda t: (t, common.on_twos(t, common.cadence)), self.show, "scene")

    def make(self):
        """Fetch actors and build places here."""

    # ---- actors

    def fetch(self, name):
        with bpy.data.libraries.load(str(self.home / f"{name}.blend")) as (there, here):
            here.objects = there.objects
        for o in here.objects:
            self.s.collection.objects.link(o)
        return list(here.objects)

    def person(self, name) -> Person:
        actor = Person(self, name, self.fetch(name))
        self.actors.append(actor)
        actor.show(False)
        return actor

    def animal(self, name, clips, size=1.0) -> Animal:
        actor = Animal(self, name, self.fetch(name), clips, size)
        self.actors.append(actor)
        actor.show(False)
        return actor

    def frozen(self, actor, line=2.2, far=8.0, mood=None):
        """A copy of the actor as they stand now, that can be shown many times: for a crowd. `line` is in pixels at the distance `far`."""
        bpy.context.view_layer.update()
        for ink, thick in actor.inks:
            ink.thickness = max(thick, line * far / 1920 * (thick / actor.inks[0][1]) ** 0.5)
        actor.show(True)
        graph = bpy.context.evaluated_depsgraph_get()
        group = bpy.data.collections.new(f"frozen {actor.name}")
        turned = {}
        for o in actor.meshes:
            made = bpy.data.meshes.new_from_object(o.evaluated_get(graph), depsgraph=graph)
            made.transform(o.matrix_world)
            for i, m in enumerate(made.materials):
                if m and mood:
                    if m.name not in turned:
                        turned[m.name] = m.copy()
                        mood_nodes(turned[m.name])
                        set_mood([turned[m.name]], **mood)
                    made.materials[i] = turned[m.name]
            group.objects.link(bpy.data.objects.new(f"frozen {o.name}", made))
        actor.show(False)
        return group

    def copies(self, group, places, name="crowd"):
        """Show a frozen figure at [(place, turn in degrees, size), ...]."""
        made = []
        for i, (at, turn, size) in enumerate(places):
            o = bpy.data.objects.new(f"{name} {i}", None)
            o.instance_type, o.instance_collection = "COLLECTION", group
            o.location, o.rotation_euler, o.scale = at, (0, 0, math.radians(turn)), (size,) * 3
            self.s.collection.objects.link(o)
            made.append(o)
        return made

    # ---- voices

    def lips(self, speaker):
        """How far the mouth of a speaker is open now, and whether it is wide (plus) or round (minus)."""
        for who, at, shapes in self.voices:
            frame = int((self.held - at) * 24 + 1e-6)
            if who == speaker and 0 <= frame < len(shapes):
                open_, *rest = shapes[frame]
                wide, round_ = (list(rest) + [0, 0])[:2]
                return open_, (wide - round_ if len(rest) > 1 else (wide - 0.5) * 1.6)
        return 0.0, 0.0

    # ---- camera and light

    def view(self, eye, to, wide=40, roll=0.0, shake=0.0):
        """Camera at `eye`, looking to `to`, `wide` degrees from left to right. `shake` is in degrees."""
        eye, to, t = Vector(eye), Vector(to), self.now
        if shake:
            far = (to - eye).length * math.radians(shake)
            to = to + Vector((math.sin(t * 61), math.sin(t * 47 + 1), math.sin(t * 53 + 2))) * far
            roll += shake * 0.35 * math.sin(t * 43)
        self.eye, self.to, self.wide = eye, to, wide
        self.cam.matrix_world = facing(eye, to, roll)
        self.cam.data.angle = math.radians(wide)
        self.q = self.cam.matrix_world.to_quaternion()
        self.pixel = 2 * math.tan(self.cam.data.angle / 2) / 1920

    def light(self, high=45, side=30):
        """The sun: how high it stands, and from where it comes, in degrees (0 = from the front of someone who looks to -y, 90 = from their left)."""
        self.sun.rotation_quaternion = rz(side) @ rx(90 - high)

    def screen(self, x, y, far):
        """The place in the world that lies at x, y on the screen (-1 to 1 across; y in the same units) at this distance."""
        half = math.tan(math.radians(self.wide) / 2) * far
        return self.eye + self.q @ Vector((x * half, y * half, -far))

    # ---- sky and places

    def sky(self, name, stops=None, image=None, share=1.0):
        """A coloured background, from top to bottom: [(0 to 1, colour), ...]."""
        if name not in self.skies:
            if image is None:
                places, colours = [a for a, _ in stops], np.array([p.srgb(c) for _, c in stops])
                rows = np.stack([np.interp(np.linspace(0, 1, 256), places, colours[:, c]) for c in range(3)], 1)
                image = p.picture(f"sky {name}", np.concatenate([np.repeat(rows[::-1, None], 4, 1), np.ones((256, 4, 1))], -1))
            me = bpy.data.meshes.new(f"sky {name}")
            me.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
            me.uv_layers.new(name="uv").uv.foreach_set("vector", np.array([(0, 0), (1, 0), (1, 1), (0, 1)], np.float32).ravel())
            me.materials.append(self.common.material(f"sky {name}", image))
            o = bpy.data.objects.new(f"sky {name}", me)
            o.rotation_mode = "QUATERNION"
            self.s.collection.objects.link(o)
            self.skies[name] = o
        o = self.skies[name]
        far = 3000 - 20 * len(self.shown_skies)
        half = math.tan(math.radians(self.wide) / 2) * far
        o.location, o.rotation_quaternion, o.scale = self.eye + self.q @ Vector((0, 0, -far)), self.q, (half * 1.08, half * 0.64, 1)
        o.active_material.node_tree.nodes["alpha"].inputs[1].default_value = share
        o.hide_render = share <= 0
        self.shown_skies.append(o)

    def place(self, name, objects):
        self.sets[name] = list(objects)
        for o in objects:
            o.hide_render = True

    def use(self, *names):
        for name in names:
            for o in self.sets[name]:
                o.hide_render = False
            self.used.append(name)

    def add(self, name, points, faces, material, line=0.0, smooth=False):
        """A thing made of points."""
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(map(float, q)) for q in points], [], [tuple(map(int, f)) for f in faces])
        me.materials.append(material)
        if smooth:
            me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), bool))
        mood_nodes(material)
        o = bpy.data.objects.new(name, me)
        o.rotation_mode = "QUATERNION"
        self.s.collection.objects.link(o)
        if line:
            p.ink_line(o, line)
        return o

    def box(self, name, size, at, material, line=0.01, turn=0.0, bevel=0.0):
        """A block that stands on its place: `at` is the middle of its foot."""
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1)
        for v in bm.verts:
            v.co = Vector((v.co.x * size[0], v.co.y * size[1], (v.co.z + 0.5) * size[2]))
        if bevel:
            bmesh.ops.bevel(bm, geom=list(bm.edges), offset=bevel, segments=1, affect="EDGES")
        o = self._made(name, bm, material, line)
        o.location, o.rotation_quaternion = at, rz(turn)
        return o

    def lathe(self, name, profile, at, material, sides=20, line=0.012, smooth=True, wobble=0.0):
        """A round thing from [(radius, height), ...]."""
        points, faces, n = [], [], len(profile)
        for i in range(sides):
            a = 2 * math.pi * i / sides
            points += [(r * math.cos(a) * (1 + wobble * float(self.rng.normal())), r * math.sin(a), z) for r, z in profile]
        for i in range(sides):
            j = (i + 1) % sides
            faces += [(i * n + k, j * n + k, j * n + k + 1, i * n + k + 1) for k in range(n - 1)]
        o = self.add(name, points, faces, material, line, False)
        if smooth:
            o.data.polygons.foreach_set("use_smooth", np.ones(len(o.data.polygons), bool))
            o.data.set_sharp_from_angle(angle=math.radians(40))
        o.location = at
        return o

    def rock(self, name, size, at, material, rough=0.16, detail=2, line=0.012, seed=0, smooth=False):
        r, bm = np.random.default_rng(seed + 11), bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=detail, radius=1)
        for v in bm.verts:
            v.co *= 1 + rough * float(r.normal())
            v.co = Vector(a * b for a, b in zip(v.co, size))
        o = self._made(name, bm, material, line, smooth)
        o.location = at
        return o

    def _made(self, name, bm, material, line, smooth=False):
        me = bpy.data.meshes.new(name)
        bm.to_mesh(me)
        bm.free()
        me.materials.append(material)
        mood_nodes(material)
        if smooth:
            me.polygons.foreach_set("use_smooth", np.ones(len(me.polygons), bool))
        o = bpy.data.objects.new(name, me)
        o.rotation_mode = "QUATERNION"
        self.s.collection.objects.link(o)
        if line:
            p.ink_line(o, line)
        return o

    def twin(self, o, at, turn=0.0, size=(1, 1, 1)):
        """The same thing once more in another place."""
        c = o.copy()
        c.location, c.rotation_quaternion, c.scale = at, rz(turn), size
        self.s.collection.objects.link(c)
        return c

    def picture(self, name, image, corners, share=1.0, tint=None):
        """A picture on four corners in the world: lower left, lower right, upper right, upper left."""
        if name not in self.cards:
            me = bpy.data.meshes.new(name)
            me.from_pydata([(0, 0, 0)] * 4, [], [(0, 1, 2, 3)])
            me.uv_layers.new(name="uv").uv.foreach_set("vector", np.array([(0, 0), (1, 0), (1, 1), (0, 1)], np.float32).ravel())
            me.materials.append(self.common.material(name, image))
            o = bpy.data.objects.new(name, me)
            self.s.collection.objects.link(o)
            self.cards[name] = o
        o = self.cards[name]
        middle = sum((Vector(c) for c in corners), Vector()) / 4
        o.location = middle
        o.data.vertices.foreach_set("co", np.array([Vector(c) - middle for c in corners], np.float32).ravel())
        o.data.update()
        o.active_material.node_tree.nodes["alpha"].inputs[1].default_value = share
        o.hide_render = share <= 0
        return o

    # ---- effects: small pictures with a colour, drawn anew for each frame

    def quad(self, kind, corners, colour, add=True, layer=0):
        """Four corners in the world with one colour (red, green, blue, alpha; linear), or one colour for each corner."""
        c = np.asarray(colour, np.float32)
        self.drawn.setdefault((kind, add, layer), []).append((np.array([tuple(q) for q in corners], np.float32), np.tile(c, (4, 1)) if c.ndim == 1 else c))

    def dot(self, at, size, colour, turn=0.0, tall=1.0, kind="dot", add=True, layer=0):
        q = self.q @ Quaternion((0, 0, 1), turn)
        x, y, at = q @ Vector((size / 2, 0, 0)), q @ Vector((0, size * tall / 2, 0)), Vector(at)
        self.quad(kind, [at - x - y, at + x - y, at + x + y, at - x + y], colour, add, layer)

    def strip(self, a, b, wide, colour, kind="line", add=False, layer=0):
        """A strip from a to b that always shows its flat side."""
        a, b = Vector(a), Vector(b)
        side = (b - a).cross((a + b) / 2 - self.eye).normalized() * wide / 2
        self.quad(kind, [a - side, b - side, b + side, a + side], colour, add, layer)

    def ribbon(self, rows, colours, add=False, layer=0):
        """A band through [(edge, other edge), ...] with one pair of colours for each row."""
        for (a, b), (c, d), (ca, cb), (cc, cd) in zip(rows, rows[1:], colours, colours[1:]):
            self.quad("plain", [a, c, d, b], [ca, cc, cd, cb], add, layer)

    def _image(self, kind):
        if kind == "plain":
            return None
        shapes = {
            "dot": lambda u, v: np.clip(1 - np.hypot(u - 0.5, v - 0.5) * 2, 0, 1) ** 2.2,
            "ball": lambda u, v: np.clip((0.5 - np.hypot(u - 0.5, v - 0.5)) * 40, 0, 1),
            "ring": lambda u, v: np.clip(1 - np.abs(np.hypot(u - 0.5, v - 0.5) - 0.42) / 0.06, 0, 1) ** 1.5,
            "line": lambda u, v: np.clip(1 - np.abs(v - 0.5) * 2, 0, 1) ** 0.7 * np.sin(np.pi * np.clip(u, 0, 1)) ** 0.8,
            "pill": lambda u, v: np.clip(1 - np.hypot(np.maximum(np.abs(u - 0.5) - 0.30, 0) / 0.20, (v - 0.5) * 2), 0, 1) ** 1.9,
            "star": lambda u, v: np.clip(0.020 / (np.abs(u - 0.5) + 0.012) * np.clip(1 - np.abs(v - 0.5) * 2, 0, 1) ** 2.5 + 0.020 / (np.abs(v - 0.5) + 0.012) * np.clip(1 - np.abs(u - 0.5) * 2, 0, 1) ** 2.5 - 0.25, 0, 1),
            "flame": lambda u, v: np.clip((0.30 * np.sin(np.pi * np.clip(v * 1.05, 0, 1) ** 0.62) * (1 - 0.35 * v) - np.abs(u - 0.5 - 0.10 * np.sin(v * 5.2) * v)) * 26, 0, 1),
            "cross": lambda u, v: ((np.abs(u - 0.5) < 0.13) & (np.abs(v - 0.5) < 0.40) | (np.abs(v - 0.5) < 0.13) & (np.abs(u - 0.5) < 0.40)).astype(float),
            "shaft": lambda u, v: np.clip(1 - np.abs(u - 0.5) * 2, 0, 1) ** 1.2 * np.clip(v, 0, 1) ** 1.2,
            "fog": lambda u, v: np.clip(1 - np.hypot(u - 0.5, v - 0.5) * 2, 0, 1) * (0.35 + 0.9 * value_noise(u, v, 5, (3, 3), 4)),
            "spike": lambda u, v: np.clip((0.5 * (1 - u) ** 0.8 - np.abs(v - 0.5)) * 24, 0, 1) * np.clip(u * 12, 0, 1),
        }
        return generated(f"stage {kind}", shapes[kind])

    def _flush(self):
        for (kind, add, layer), items in self.drawn.items():
            pool = self.pools.get((kind, add, layer))
            n = len(items)
            if not pool or len(pool.data.vertices) < n * 4:
                if pool:
                    bpy.data.objects.remove(pool)
                room = max(32, int(n * 1.6))
                me = bpy.data.meshes.new(f"fx {kind}")
                me.from_pydata([(0, 0, 0)] * (room * 4), [], [tuple(range(i, i + 4)) for i in range(0, room * 4, 4)])
                me.uv_layers.new(name="uv").uv.foreach_set("vector", np.tile([(0, 0), (1, 0), (1, 1), (0, 1)], (room, 1)).astype(np.float32).ravel())
                me.attributes.new("tint", "FLOAT_COLOR", "POINT")
                material = bpy.data.materials.get(f"fx {kind} {add}") or self.common.material(f"fx {kind} {add}", self._image(kind), tinted=True, add=add)
                me.materials.append(material)
                pool = bpy.data.objects.new(f"fx {kind} {add} {layer}", me)
                self.s.collection.objects.link(pool)
                self.pools[kind, add, layer] = pool
            size = len(pool.data.vertices)
            corners, colours = np.concatenate([a for a, _ in items]), np.concatenate([c for _, c in items])
            middle = corners.mean(0)
            middle = middle + (np.array(self.eye) - middle) * min(0.9, 0.03 * layer)            # Blender sorts by this point: a higher layer is drawn later
            full, tint = np.zeros((size, 3), np.float32), np.zeros((size, 4), np.float32)
            full[:len(corners)], tint[:len(colours)] = corners - middle, colours
            pool.location = middle
            pool.data.vertices.foreach_set("co", full.ravel())
            pool.data.attributes["tint"].data.foreach_set("color", tint.ravel())
            pool.data.update()
            pool.hide_render = False

    # ---- effects that many scenes need

    def specks(self, middle, box, count, size, colour, drift=(0, 0, 0.1), kind="dot", add=True, start=0, layer=0, sway=0.1):
        """Dust or sparks that float in a box and never end."""
        for u in self.dice[start:start + count]:
            at = Vector([(((a * 2 - 1) * b + d * (0.5 + u[3]) * self.now + b) % (2 * b)) - b if b else 0 for a, b, d in zip(u, box, drift)])
            at += Vector((math.sin(self.now * (1 + u[4]) + u[5] * 9), math.cos(self.now * (1.2 + u[3]) + u[4] * 9), 0)) * sway
            fade = 0.55 + 0.45 * math.sin(self.now * (2 + 3 * u[5]) + u[0] * 20)
            if (Vector(middle) + at - self.eye).length < size * 16:                             # a speck right before the lens would be a blot
                continue
            self.dot(Vector(middle) + at, size * (0.4 + u[4]), (*rgb(colour), (colour[3] if len(colour) == 4 and not isinstance(colour, str) else 0.8) * fade), kind=kind, add=add, layer=layer)

    def rush_lines(self, middle, way, count=60, spread=(1.2, 4), length=(1.2, 3), speed=26, wide=(0.010, 0.03), colour=(1, 1, 1, 0.8), room=12, start=0):
        """Lines of speed that fly along `way`."""
        way = Vector(way).normalized()
        x = way.orthogonal().normalized()
        y = way.cross(x)
        for u in self.dice[start:start + count]:
            a, d = u[0] * 2 * math.pi, mix(*spread, u[1])
            at = Vector(middle) + (x * math.cos(a) + y * math.sin(a)) * d + way * ((u[2] * room + self.now * speed * (0.7 + 0.6 * u[3])) % room - room / 2)
            if (at - self.eye).length > 0.8:
                self.strip(at, at - way * mix(*length, u[4]), mix(*wide, u[5]), colour)

    def focus_lines(self, share=1.0, colour=(1, 1, 1, 0.9), centre=(0, 0), inner=0.55, count=70, add=False, seed=0):
        """Lines that point at the middle of the picture, drawn anew every second frame."""
        frame = int(round(self.held * 12)) + seed
        r = np.random.default_rng(frame)
        for a, d, w in r.uniform(0, 1, (count, 3)):
            a *= 2 * math.pi
            way = Vector((math.cos(a), math.sin(a)))
            far = inner + 0.35 * d
            tip, end = Vector(centre) + way * far, Vector(centre) + way * 1.6
            side = Vector((-way.y, way.x)) * (0.004 + 0.022 * w * w)
            q = [self.screen(*tip, 1.0), self.screen(*tip, 1.0), self.screen(*(end + side), 1.0), self.screen(*(end - side), 1.0)]
            c = np.array(colour) * [1, 1, 1, share]
            self.quad("plain", q, c, add, 5)

    def veil(self, colour, alpha, far=0.5, add=False):
        """One colour over the whole picture."""
        if alpha > 0:
            self.quad("plain", [self.screen(x, y, far) for x, y in ((-1.1, -0.7), (1.1, -0.7), (1.1, 0.7), (-1.1, 0.7))], rgba(colour, alpha), add, 9)

    def edges(self, colour="#000000", alpha=0.6, far=0.52, inner=0.35):
        """The picture gets darker towards its edges."""
        c, n = rgb(colour), 24
        for i in range(n):
            a, b = 2 * math.pi * i / n, 2 * math.pi * (i + 1) / n
            at = lambda k, ang: self.screen(math.cos(ang) * k, math.sin(ang) * k * 0.72, far)
            for k0, k1, a0, a1 in ((inner, 0.85, 0, 0.35), (0.85, 1.6, 0.35, 1.0)):
                self.quad("plain", [at(k0, a), at(k1, a), at(k1, b), at(k0, b)], [(*c, alpha * a0), (*c, alpha * a1), (*c, alpha * a1), (*c, alpha * a0)], False, 8)

    def slash(self, centre, normal, start, sweep, radius, wide, share, colour=(1, 1, 1), edge=(0.5, 0.8, 1), fade=0.0, tail=1.0, spread=26):
        """The bright arc of a blade: from `start` degrees over `sweep` degrees, `share` of it is drawn."""
        n, c = Vector(normal).normalized(), Vector(centre)
        x = n.cross(UP).normalized() if abs(n.z) < 0.95 else Vector((1, 0, 0))
        y = n.cross(x)
        rows, colours, glow = [], [], []
        head = min(1.0, share)
        for i in range(spread + 1):
            k = max(0.0, head - tail) + (head - max(0.0, head - tail)) * i / spread
            a, body = math.radians(start + sweep * k), math.sin(math.pi * min(1, i / spread * 0.5 + 0.02) ) ** 1.4
            thin = min(1.0, (spread - i) / 3 + 0.05) if share >= 1 else 1.0
            way = x * math.cos(a) + y * math.sin(a)
            rows.append((c + way * radius, c + way * (radius - wide * body * thin)))
            q = (1 - fade) * (i / spread) ** 0.8
            colours.append(((*rgb(colour), q), (*rgb(edge), q * 0.55)))
            glow.append(((*rgb(edge), q * 0.7), (*rgb(edge), 0)))
        self.ribbon(rows, colours, False, 1)
        self.ribbon([(a + (a - c).normalized() * wide * 0.12, b) for a, b in rows], glow, True, 2)

    def burst(self, at, age, size=1.0, colour="#fff2c8", second="#ffb040", dust="#cdbba8", chips=0, seed=0):
        """A hit: a star, a ring, lines and a little dust. `age` in seconds since the hit."""
        if not 0 <= age < 0.7:
            return
        at = Vector(at)
        if age < 0.17:
            k = age / 0.17
            self.dot(at, 3.2 * size * (0.5 + 0.7 * k), (*rgb(colour), 1 - k), 0.5 + k * 0.4, kind="star", layer=3)
            self.dot(at, 2.4 * size, (*rgb(second), 0.7 * (1 - k)), layer=3)
        k = min(1, age / 0.42)
        grown = 1 - (1 - k) ** 3
        if k < 1:
            self.dot(at, 0.4 * size + 3.4 * size * grown, (*rgb(second), 0.6 * (1 - k)), tall=0.8, kind="ring", layer=3)
        for i, u in enumerate(self.dice[seed:seed + 26]):
            a, b = u[0] * 2 * math.pi, u[1] * 2 - 1
            way = Vector((math.cos(a) * math.sqrt(1 - b * b), math.sin(a) * math.sqrt(1 - b * b), b))
            near, far = 0.25 * size + 2.2 * size * grown * (0.4 + u[2]), 0.25 * size + 2.9 * size * grown * (0.4 + u[2])
            if k < 1 and i < 18:
                self.strip(at + way * near, at + way * far, 0.05 * size * (1 - k), (*rgb(colour), 1 - k), add=True, layer=3)
        for u in self.dice[seed + 30:seed + 30 + chips]:
            way = Vector((u[0] * 2 - 1, u[1] * 2 - 1, u[2] * 1.4 + 0.1)) * (2.5 + 3 * u[3]) * size
            q = at + way * age - UP * 5 * age * age
            self.dot(q, (0.05 + 0.09 * u[4]) * size, (*rgb(dust), 1 if age < 0.5 else max(0, 1 - (age - 0.5) / 0.2)), u[5] * 9 + age * 12, kind="spike", add=False, layer=2)

    def smoke(self, at, age, size=1.0, colour="#cdbba8", shade="#a8958a", count=9, life=0.9, seed=50, rise=0.5, flat=0.35):
        """Round drawn clouds of dust that open and thin out."""
        if not 0 <= age < life:
            return
        k = age / life
        grown = 1 - (1 - k) ** 3
        puffs = []
        for i, u in enumerate(self.dice[seed:seed + count]):
            a = (i / count + 0.05 * u[0]) * 2 * math.pi
            q = Vector(at) + Vector((math.cos(a), math.sin(a), 0)) * size * (0.2 + 1.1 * grown * (0.5 + 0.7 * u[1])) + UP * size * (0.12 + rise * grown * u[2])
            puffs.append(((q - self.eye).length, q, size * (0.35 + 0.75 * grown) * (0.55 + 0.6 * u[3])))
        for _, q, d in sorted(puffs, key=lambda x: -x[0]):
            alpha = min(1, (1 - k) * 2.2)
            self.dot(q - UP * d * 0.05, d * 1.06, (*rgb(shade), alpha), kind="ball", add=False, layer=1)
            self.dot(q + UP * d * 0.04 + self.q @ Vector((-0.03 * d, 0.03 * d, 0)), d * 0.92, (*rgb(colour), alpha), kind="ball", add=False, layer=1)

    def flames(self, at, size=1.0, power=1.0, count=16, spread=0.5, seed=100, colours=("#d8300a", "#ff8a12", "#ffe27a"), way=(0, 0, 1), layer=0, speed=1.0):
        """Drawn fire: tongues in three colours, the hot ones in front."""
        way, t = Vector(way).normalized(), self.held * speed
        x = way.cross(self.eye - Vector(at)).normalized()
        for band, colour in enumerate(colours):
            for u in self.dice[seed:seed + count]:
                life = (u[0] + t * (1.3 + 0.8 * u[1])) % 1.0
                high = size * power * (1 - 0.27 * band) * (0.5 + 0.7 * u[2]) * math.sin(math.pi * min(1, life * 0.85 + 0.12))
                foot = Vector(at) + x * (u[3] * 2 - 1) * spread * size * (1 - 0.25 * band) + way * size * (0.75 * life - 0.1) * power
                a = foot
                b = foot + way * high * 1.5 + x * 0.12 * size * math.sin(t * 9 + u[4] * 9)
                side = (b - a).cross((a + b) / 2 - self.eye).normalized() * high * 0.42
                fade = min(1, (1 - life) * 3)
                self.quad("flame", [a - side, a + side, b + side, b - side], (*rgb(colour), fade), False, layer * 4 + band)
        self.dot(Vector(at) + way * size * 0.5, size * 3.6 * power, (1.0, 0.35, 0.06, 0.35), layer=layer)

    def drops(self, at, way, age, count=14, size=0.05, colour="#8c1016", seed=200, spread=0.8, fall=6.0):
        """Drops that fly from a hit."""
        if not 0 <= age < 1.1:
            return
        for u in self.dice[seed:seed + count]:
            v = Vector(way) * (0.5 + u[0]) + Vector((u[1] * 2 - 1, u[2] * 2 - 1, u[3] * 2 - 1)) * spread
            q, before = Vector(at) + v * age - UP * fall / 2 * age * age, Vector(at) + v * max(0, age - 0.05) - UP * fall / 2 * max(0, age - 0.05) ** 2
            d = size * (0.4 + u[4])
            self.strip(before, q + (q - before).normalized() * d, d, (*rgb(colour), min(1, (1.1 - age) * 4)), kind="pill" if u[5] > 0.5 else "ball", layer=2)

    # ---- one frame

    def show(self, values):
        self.now, self.held = values
        cut = max(i for i, start in enumerate(self.CUTS) if self.now >= start - 1e-6)
        self.t0, self.shown_skies, self.used, self.drawn, self.cut = self.CUTS[cut], [], [], {}, cut
        self.end = (self.CUTS + [self.length])[cut + 1] - self.CUTS[cut]
        for actor in self.actors:
            actor.show(False)
        for things in (self.pools.values(), self.skies.values(), self.cards.values(), *self.sets.values()):
            for o in things:
                o.hide_render = True
        self.view((0, -5, 1.5), (0, 0, 1.2))
        self.light()
        self.cuts[cut](self.now - self.t0, max(0.0, self.held - self.t0))
        for actor in self.actors:
            if actor.on:
                actor.thicken(self.eye, self.pixel)
        self._flush()


# ---- materials for places

def stone(name, colour, shade=(0.55, 0.52, 0.62), bricks=None, axis="xy", joint="#2a2530", spots=0.16, cracks=0.0, scale=1.0, soft_=0.012, edge=0.44):
    """Cartoon stone with spots, and with joints or cracks if wanted. bricks = (length, height) in metres on the plane `axis`."""
    m = p.toon(name, colour, shade=shade, edge=edge, soft=soft_)
    t = m.node_tree
    N, L = t.nodes.new, t.links.new
    base = next(n for n in t.nodes if n.type == "RGB")
    users = [l.to_socket for l in base.outputs[0].links]
    where = N("ShaderNodeTexCoord")
    noise, step_, tone = N("ShaderNodeTexNoise"), N("ShaderNodeValToRGB"), N("ShaderNodeMix")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 1.6 * scale, 3
    step_.color_ramp.interpolation = "CONSTANT"
    step_.color_ramp.elements[0].color, step_.color_ramp.elements[1].color = (1 - spots,) * 3 + (1,), (1, 1, 1, 1)
    step_.color_ramp.elements[1].position = 0.47
    tone.data_type, tone.blend_type = "RGBA", "MULTIPLY"
    tone.inputs[0].default_value = 1
    L(where.outputs["Object"], noise.inputs["Vector"]); L(noise.outputs[0], step_.inputs[0]); L(base.outputs[0], tone.inputs[6]); L(step_.outputs[0], tone.inputs[7])
    last = tone.outputs[2]
    if bricks:
        turn, brick, over = N("ShaderNodeMapping"), N("ShaderNodeTexBrick"), N("ShaderNodeMix")
        turn.inputs["Rotation"].default_value = {"xy": (0, 0, 0), "xz": (math.radians(-90), 0, 0), "yz": (math.radians(-90), 0, math.radians(-90))}[axis]
        if axis == "yz":                                        # y to the right, z up
            turn.vector_type = "TEXTURE"
            turn.inputs["Rotation"].default_value = (math.radians(90), 0, math.radians(90))
        elif axis == "xz":
            turn.vector_type = "TEXTURE"
            turn.inputs["Rotation"].default_value = (math.radians(90), 0, 0)
        brick.inputs["Scale"].default_value, brick.inputs["Brick Width"].default_value, brick.inputs["Row Height"].default_value = 1.0, *bricks
        brick.inputs["Mortar Size"].default_value, brick.inputs["Mortar Smooth"].default_value = 0.010 * max(bricks) ** 0.5, 0.0
        brick.inputs["Color1"].default_value, brick.inputs["Color2"].default_value, brick.inputs["Mortar"].default_value = (1, 1, 1, 1), (0.74, 0.74, 0.78, 1), rgba(joint)
        over.data_type, over.blend_type = "RGBA", "MULTIPLY"
        over.inputs[0].default_value = 1
        L(where.outputs["Object"], turn.inputs[0]); L(turn.outputs[0], brick.inputs["Vector"]); L(last, over.inputs[6]); L(brick.outputs[0], over.inputs[7])
        last = over.outputs[2]
    if cracks:
        cell, thin, over = N("ShaderNodeTexVoronoi"), N("ShaderNodeValToRGB"), N("ShaderNodeMix")
        cell.feature = "DISTANCE_TO_EDGE"
        cell.inputs["Scale"].default_value = 0.55 * scale
        bend, add = N("ShaderNodeTexNoise"), N("ShaderNodeVectorMath")
        bend.inputs["Scale"].default_value = 2.2 * scale
        add.operation = "MULTIPLY_ADD"
        add.inputs[1].default_value = (0.5, 0.5, 0.5)
        L(where.outputs["Object"], bend.inputs["Vector"]); L(bend.outputs[1], add.inputs[0]); L(where.outputs["Object"], add.inputs[2]); L(add.outputs[0], cell.inputs["Vector"])
        thin.color_ramp.interpolation = "CONSTANT"
        thin.color_ramp.elements[0].color, thin.color_ramp.elements[1].color = rgba(joint), (1, 1, 1, 1)
        thin.color_ramp.elements[1].position = 0.012 * cracks
        over.data_type, over.blend_type = "RGBA", "MULTIPLY"
        over.inputs[0].default_value = 1
        L(cell.outputs[0], thin.inputs[0]); L(last, over.inputs[6]); L(thin.outputs[0], over.inputs[7])
        last = over.outputs[2]
    for socket in users:
        L(last, socket)
    return m


def glowing(name, colour, strength=1.0):
    """A flat colour that light does not change."""
    m = p.toon(name, "#ffffff", flat=True)
    c = rgb(colour)
    next(n for n in m.node_tree.nodes if n.type == "RGB").outputs[0].default_value = (*(v * strength for v in c), 1)
    return m


def start(film):
    """The `build` that render_shot.py asks for."""
    def build(scene, job, common):
        film(scene, job, common)
    return build
