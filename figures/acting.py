"""Acting for 3D figures: ready-made movements, blended, bent and placed by code. Runs inside Blender.

A person's pose is a turn away from the T-pose for every bone, in the space of the person (looks towards -y, z up, +x is their left).
Based on the user's own project VVVV (life-paradox/blender/act.py). Nothing here uses keyframes: a pose is a function of time.
"""
import math

import numpy as np
from mathutils import Matrix, Quaternion, Vector

STILL = Quaternion()


def rx(angle): return Quaternion((1, 0, 0), math.radians(angle))        # plus leans forward
def ry(angle): return Quaternion((0, 1, 0), math.radians(angle))        # plus tilts towards the left shoulder
def rz(angle): return Quaternion((0, 0, 1), math.radians(angle))        # plus turns to their left
def mix(a, b, k): return a + (b - a) * k


def soft(t, a, b):
    k = max(0.0, min(1.0, (t - a) / (b - a)))
    return k * k * (3 - 2 * k)


def keys(t, points, ease=soft):
    """The value at time t from [(time, value), ...]. Values may be numbers or vectors."""
    if t <= points[0][0]:
        return points[0][1]
    for (a, before), (b, after) in zip(points, points[1:]):
        if t <= b:
            return mix(before, after, ease(t, a, b))
    return points[-1][1]


def rush(t, a, b):
    """Starts at full speed and slows down: a jump on its way up."""
    k = max(0.0, min(1.0, (t - a) / (b - a)))
    return 1 - (1 - k) ** 2.4


def drop(t, a, b):
    """Hangs, then falls faster and faster."""
    k = max(0.0, min(1.0, (t - a) / (b - a)))
    return k ** 2.6


def blend(a: dict, b: dict, k: float) -> dict:
    if k <= 0 or k >= 1:
        return dict(a if k <= 0 else b)
    return {bone: a[bone].slerp(b[bone] if a[bone].dot(b[bone]) >= 0 else -b[bone], k) for bone in a if bone in b}


class Clips:
    """The movements of one kind of figure, from `moves.py`."""

    def __init__(self, path):
        data = np.load(path)
        self.names = [str(name) for name in data["names"]]
        self.turns = {name: data[name] for name in data.files if " " not in name and name != "names"}
        self.moved = {name: data[f"{name} hips"] if f"{name} hips" in data.files else data[f"{name} shifts"] for name in self.turns}

    def at(self, name: str, seconds: float, loop: bool = False):
        """The pose at this second of the movement, and how the figure (or each bone) is shifted."""
        turns, moved = self.turns[name], self.moved[name]
        last = len(turns) - 1
        place = seconds * 24 % last if loop else min(max(seconds * 24, 0), last)
        a = int(place)
        b, k = min(a + 1, last), place - a
        pose = {bone: Quaternion(turns[a, i]).slerp(Quaternion(turns[b, i]), k) for i, bone in enumerate(self.names)}
        return pose, moved[a] * (1 - k) + moved[b] * k


class Body:
    """A person of `people.py`. `pose` puts them into the scene, `hand` tells where a hand would be, without touching the scene."""

    def __init__(self, arm, face):
        self.arm, self.face, self.bones = arm, face, []

        def walk(bone):
            self.bones.append(bone)
            for child in bone.children:
                walk(child)
        for bone in arm.data.bones:
            if not bone.parent:
                walk(bone)
        self.rest = {bone.name: bone.matrix_local.to_quaternion() for bone in self.bones}
        self.heads = {self.short(bone): bone.head_local.copy() for bone in self.bones}
        for bone in arm.pose.bones:
            bone.rotation_mode = "QUATERNION"
        arm.rotation_mode = "QUATERNION"

    @staticmethod
    def short(bone) -> str:
        return bone.name.removeprefix("J_Bip_")

    def pose(self, pose: dict, hips: Vector, turn: Quaternion) -> None:
        """`hips` is where the hips are in the world, `turn` how the whole person is turned."""
        world = {}
        for bone in self.bones:
            name, above = self.short(bone), world[self.short(bone.parent)] if bone.parent else STILL
            world[name] = pose.get(name, above)
            if name in pose:
                rest = self.rest[bone.name]
                self.arm.pose.bones[bone.name].rotation_quaternion = rest.inverted() @ above.inverted() @ world[name] @ rest
        self.arm.rotation_quaternion = turn
        self.arm.location = hips - turn @ self.heads["C_Hips"]

    def joint(self, pose: dict, hips: Vector, turn: Quaternion, name: str, offset=Vector()) -> Vector:
        """Where a point is that belongs to a joint. `offset` is measured in the T-pose."""
        chain, bone = [], next(bone for bone in self.bones if self.short(bone) == name)
        while bone:
            chain.append(bone)
            bone = bone.parent
        chain.reverse()
        place, above = Vector(), STILL
        for i, bone in enumerate(chain):
            if self.short(bone) == "C_Hips":
                place = Vector()
            elif i and self.short(bone) != "C_Hips":
                place = place + above @ (bone.head_local - bone.parent.head_local)
            above = pose.get(self.short(bone), above)
        return hips + turn @ (place + above @ offset)

    def fist(self, pose: dict, side: str, curl: float = 62) -> None:
        """Close a hand around a grip."""
        way = 1 if side == "L" else -1
        for i, finger in enumerate(("Index", "Middle", "Ring", "Little")):
            for joint, share in ((1, 1.0), (2, 2.35), (3, 3.1)):
                pose[f"{side}_{finger}{joint}"] = pose[f"{side}_Hand"] @ ry(way * curl * (1 + 0.04 * i) * share)
        for joint, (inward, down) in enumerate(((14, 26), (38, 44), (58, 58)), 1):
            pose[f"{side}_Thumb{joint}"] = pose[f"{side}_Hand"] @ rz(-way * inward) @ ry(way * down)

    def bend(self, pose: dict, turn: Quaternion, *names) -> None:
        """Turn some bones a little more, in the space of the person."""
        for name in names:
            pose[name] = turn @ pose[name]

    def look(self, **wanted) -> None:
        """Expressions, by the short names of the model, for example BRW_Angry. Those that are not named are taken back."""
        for key in self.face.data.shape_keys.key_blocks[1:]:
            key.value = max(0.0, min(1.0, wanted.get(key.name.split("Fcl_")[-1], 0.0)))


class Beast:
    """A figure whose movements are kept bone by bone, such as the dragon."""

    def __init__(self, arm, clips: Clips):
        self.arm, self.clips = arm, clips
        for bone in arm.pose.bones:
            bone.rotation_mode = "QUATERNION"
        arm.rotation_mode = "QUATERNION"

    def pose(self, parts: list, more: dict, place: Vector, turn: Quaternion, size: float) -> None:
        """`parts` is [(movement, seconds, loop, share[, only these bones]), ...], blended in this order. `more` adds a turn to single bones."""
        pose, shift = None, None
        for name, seconds, loop, share, *only in parts:
            turns, moved = self.clips.at(name, seconds, loop)
            if pose is None:
                pose, shift = turns, moved
                continue
            shares = np.array([share if not only or bone in only[0] else 0.0 for bone in self.clips.names])
            mixed = blend(pose, turns, share)
            pose = {bone: mixed[bone] if part else pose[bone] for bone, part in zip(self.clips.names, shares)}
            shift = mix(shift, moved, shares[:, None])
        for i, name in enumerate(self.clips.names):
            bone = self.arm.pose.bones[name]
            bone.rotation_quaternion = pose[name] @ more[name] if name in more else pose[name]
            bone.location = shift[i]
        self.arm.rotation_quaternion, self.arm.location, self.arm.scale = turn, place, (size,) * 3


def facing(at: Vector, to: Vector, roll: float = 0.0) -> Matrix:
    """The matrix of a camera at `at` that looks to `to`."""
    turn = (to - at).to_track_quat("-Z", "Y") @ Quaternion((0, 0, 1), math.radians(roll))
    return Matrix.Translation(at) @ turn.to_matrix().to_4x4()
