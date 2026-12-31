"""Turns the free (CC0) movements of Mesh2Motion into plain numbers that every figure can use.

    blender --background --factory-startup --python moves.py -- <mesh2motion-app/static/assets> <parts folder>

People: for every bone, how far it is turned from the T-pose, in the space of the whole figure (looks towards -y, z up).
Dragon and lizard: the turn and the shift of every bone, as Blender keeps them. Both have 24 poses a second.
"""
import os
import sys

import bpy
import numpy as np

PEOPLE = {
    "crouch": "ninjajump-start", "tuck": "ninjajump-idle", "air": "jump-air", "spin": "sword-regular-c", "smash": "jump-attack", "air_slash": "sword-attack-air-vertical",
    "fall": "freefall", "land": "land-three-point", "stab": "dagger-stab", "combo": "one-hand-slash-combo", "ready": "idle-sword", "dash": "sword-dash-rm",
    "slash_a": "sword-regular-a", "slash_b": "sword-regular-b", "run": "sprint", "run_anime": "run-anime", "walk": "walk", "idle": "idle-subtle", "hit": "hit-knockback",
    "talk": "idle-talking", "listen": "idle-listening", "weak": "idle-hurt", "shiver": "shiver", "kneel": "kneel", "mend": "fixing-kneeling", "tired": "tired-kneeling", "ground": "sit-ground-idle", "sit": "sitting-idle",
    "wake": "laytoidle", "sleep": "sleeping", "cast_in": "spell-simple-enter", "cast": "spell-simple-shoot", "cast_idle": "spell-simple-idle", "blast": "two-hand-blast", "burst": "power-burst", "power": "power-up",
    "slam": "two-handed-overhead-slam", "sweep": "two-handed-horizontal-swing", "thrust": "spear-thrust", "guard": "sword-block", "defend": "defend", "hook": "melee-hook", "chop": "chop-wood", "slide": "slide-start",
    "scratch": "zombie-scratch", "shamble": "zombie-walk-2", "yell": "zombie-yell", "creep": "walk-cautious", "stomp": "walk-large", "formal": "walk-formal", "struck": "hit-chest", "die": "death-b", "float": "levitate-idle", "pole": "polearm-idle",
}
DRAGON = {"flap": "fly-flap", "glide": "fly-glide", "roar": "roar", "fire": "fire-breath", "bite": "attack", "hurt": "hurt", "idle": "idle", "walk": "walk", "take_off": "take-off", "land": "land", "death": "death"}

LIZARD = {"bite": "attack", "roar": "roar", "walk": "walk", "idle": "idle", "hit": "hit", "tail": "tail-attack", "death": "death"}

BONES = {"pelvis": "C_Hips", "spine_01": "C_Spine", "spine_02": "C_Chest", "spine_03": "C_UpperChest", "neck_01": "C_Neck", "head": "C_Head"}
for side in "LR":
    for theirs, ours in (("clavicle", "Shoulder"), ("upperarm", "UpperArm"), ("lowerarm", "LowerArm"), ("hand", "Hand"), ("thigh", "UpperLeg"), ("calf", "LowerLeg"), ("foot", "Foot"), ("ball", "ToeBase")):
        BONES[f"{theirs}_{side.lower()}"] = f"{side}_{ours}"
    for theirs, ours in (("index", "Index"), ("middle", "Middle"), ("ring", "Ring"), ("pinky", "Little"), ("thumb", "Thumb")):
        for joint in (1, 2, 3):
            BONES[f"{theirs}_0{joint}_{side.lower()}"] = f"{side}_{ours}{joint}"


def figure(folder: str, model: str = "model.glb"):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=os.path.join(folder, model))
    return next(thing for thing in bpy.data.objects if thing.type == "ARMATURE")


def play(arm, folder: str, clip: str):
    """Give the figure this movement, and go through its frames."""
    actions, things = set(bpy.data.actions), set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=os.path.join(folder, "animations", f"{clip}.glb"))
    action = next(found for found in bpy.data.actions if found not in actions)
    for thing in [thing for thing in bpy.data.objects if thing not in things]:
        bpy.data.objects.remove(thing)
    arm.animation_data_create()
    for track in arm.animation_data.nla_tracks:
        track.mute = True
    arm.animation_data.action, arm.animation_data.action_slot = action, action.slots[0]
    first, last = (int(round(edge)) for edge in action.frame_range)
    for frame in range(first, last + 1):
        bpy.context.scene.frame_set(frame)
        yield frame - first, last - first + 1


def people(folder: str) -> dict:
    arm = figure(folder)
    rest = {bone: arm.data.bones[bone].matrix_local.to_quaternion() for bone in BONES}
    middle = arm.data.bones["pelvis"].head_local
    data = {"names": np.array(list(BONES.values()))}
    for name, clip in PEOPLE.items():
        for frame, count in play(arm, folder, clip):
            if frame == 0:
                turns, hips = np.empty((count, len(rest), 4), np.float32), np.empty((count, 3), np.float32)
            for i, bone in enumerate(rest):
                turn = arm.pose.bones[bone].matrix.to_quaternion() @ rest[bone].inverted()
                turns[frame, i] = -turn if frame and np.dot(turns[frame - 1, i], turn) < 0 else turn
            hips[frame] = (arm.pose.bones["pelvis"].head - middle) / middle.z
        data[name], data[f"{name} hips"] = turns, hips
    return data


def beast(folder: str, clips: dict, model: str = "model.glb") -> dict:
    arm = figure(folder, model)
    names = [bone.name for bone in arm.pose.bones]
    data = {"names": np.array(names)}
    for name, clip in clips.items():
        for frame, count in play(arm, folder, clip):
            if frame == 0:
                turns, shifts = np.empty((count, len(names), 4), np.float32), np.empty((count, len(names), 3), np.float32)
            for i, bone in enumerate(names):
                shifts[frame, i], turn, _ = arm.pose.bones[bone].matrix_basis.decompose()
                turns[frame, i] = -turn if frame and np.dot(turns[frame - 1, i], turn) < 0 else turn
        data[name], data[f"{name} shifts"] = turns, shifts
    return data


if __name__ == "__main__":
    assets, parts = sys.argv[sys.argv.index("--") + 1:][:2]
    for file, data in (("people.npz", people(os.path.join(assets, "human"))), ("dragon.npz", beast(os.path.join(assets, "dragon"), DRAGON)), ("lizard.npz", beast(os.path.join(assets, "kaiju"), LIZARD, "variations/trex.glb"))):
        np.savez_compressed(os.path.join(parts, file), **data)
        print("RESULT", file, {name: len(value) for name, value in data.items() if name != "names" and " " not in name}, flush=True)
