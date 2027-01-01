"""Builds the people of "Ember Post", an original film. Their designs are described in STORY.md. Each goes into a .blend of its own.

    blender --background --factory-startup --gpu-backend vulkan --python-exit-code 1 --python cast.py -- <folder> [name ...]
"""
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "figures"))
sys.dont_write_bytecode = True

import addon_utils
import bpy
import numpy as np
from mathutils import Vector

import people as p
import wardrobe as w

MUSTARD, PLUM, TEAL, COPPER = "#d9a233", "#6d3557", "#2f7f86", "#b9552b"
MOSS, OATMEAL, SNOW, OAK = "#5d6f45", "#cdbb9a", "#e9e6df", "#7a5638"


def cap(P, colour, band):
    """A round knitted cap with a turned-up edge."""
    wool = p.toon(f"{P.name} cap wool", colour, shade=(0.52, 0.50, 0.62), edge=0.45, soft=0.015)
    trim = p.toon(f"{P.name} cap edge", band, shade=(0.52, 0.50, 0.62), edge=0.45, soft=0.015)
    middle = Vector((0, 0.004, P.eye + 0.062))
    w.ball("cap", P, "J_Bip_C_Head", middle, (0.108, 0.122, 0.106), wool, low=middle.z - 0.004, seg=28)
    rings = [[middle + Vector((math.sin(a) * r, math.cos(a) * r * 1.12, z)) for a in np.linspace(0, 2 * math.pi, 32, endpoint=False)]
             for r, z in ((0.104, -0.012), (0.116, -0.010), (0.119, 0.012), (0.114, 0.032), (0.103, 0.030))]
    P.mesh("cap edge", *p.tube(rings), [trim], "J_Bip_C_Head", line=0.0016)


def scarf(P, colour):
    """Two thick turns of wool around the neck, and an end that hangs down in front."""
    wool = p.toon(f"{P.name} scarf", colour, shade=(0.52, 0.48, 0.60), edge=0.46, soft=0.015)
    neck = P.bones["C_Neck"]
    for number, (z, wide, thick) in enumerate(((0.004, 0.092, 0.030), (0.040, 0.080, 0.026))):
        rings = []
        for a in np.linspace(0, 2 * math.pi, 37):
            d = Vector((math.sin(a), math.cos(a), 0))
            middle = Vector((0, neck.y - 0.012, neck.z + z - 0.026 * (1 - math.cos(a)) / 2)) + Vector((d.x * wide, d.y * wide * 1.06, 0.006 * math.sin(3 * a + number)))
            rings.append([middle + d * math.cos(q) * thick * 0.75 + Vector((0, 0, math.sin(q) * thick)) for q in np.linspace(0, 2 * math.pi, 10, endpoint=False)])
        P.mesh(f"scarf {number}", *p.tube(rings), [wool], "J_Bip_C_UpperChest", line=0.0016)
    x, y, z = 0.045, neck.y - 0.128, neck.z - 0.020
    rings = [[Vector((x + sx * 0.034, y - 0.020 * k + sy * 0.009, z - 0.24 * k)) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))] for k in np.linspace(0, 1, 6)]
    P.mesh("scarf end", *p.tube(rings, True), [wool], "J_Bip_C_UpperChest", line=0.0016)


def coat(P, colour, length, ease, wide, trim):
    top = w.cloth(P, "coat", colour, 0.90, P.bones["L_Hand"].x - 0.012, ease, w.long_sleeve(P, 0.086, 0.072, 0.056))
    cloth = p.toon(f"{P.name} coat skirt", colour, shade=(0.52, 0.48, 0.58), edge=0.47, soft=0.015)
    w.skirt(P, "coat skirt", cloth, 0.985, length, 0.178, wide, gap=0.06, deep=0.06, squash=0.92)
    w.cuffs(P, trim, 0.056)
    return top


def satchel(P, leather, brass):
    """A mail bag on the right hip."""
    hide = p.toon(f"{P.name} satchel", leather, shade=(0.55, 0.50, 0.55), edge=0.47, soft=0.015)
    metal = p.toon(f"{P.name} clasp", brass, shine=0.12)

    def block(name, at, size, material, line):
        v = [Vector(at) + Vector((x * size[0], y * size[1], z * size[2])) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
        P.mesh(name, v, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], [material], "J_Bip_C_Hips", line=line)
    block("satchel", (-0.225, 0.0, 0.830), (0.040, 0.125, 0.095), hide, 0.0018)
    block("satchel flap", (-0.268, 0.0, 0.868), (0.006, 0.130, 0.060), hide, 0.0014)
    block("satchel clasp", (-0.277, 0.0, 0.815), (0.005, 0.016, 0.018), metal, 0.0010)


def beard(P, colour):
    """A full beard, made of locks that hang from the jaw."""
    S = p.Scalp(P, (0, -0.005, P.eye + 0.038))
    v, f, r = [], [], np.random.default_rng(4)
    for row, (z, long_) in enumerate(((-0.058, 0.060), (-0.074, 0.082), (-0.088, 0.100))):
        for a in np.linspace(-1.25, 1.25, 17):
            d = Vector((math.sin(a), -math.cos(a), (z - 0.038) / 0.09))
            start = S.at(d, 0.003)
            reach = long_ * float(r.uniform(0.85, 1.15)) * (1 - 0.35 * abs(a) / 1.25)
            pts = [start + Vector((-math.sin(a) * 0.012 * k, -0.016 * math.sin(k * 2.2), -reach * k)) for k in np.linspace(0, 1, 7)]
            p.lock(pts, S, 0.026, 0.012, v, f)
    P.mesh("beard", v, f, [p.toon(f"{P.name} beard", colour, shade=(0.62, 0.62, 0.74), edge=0.40)], "J_Bip_C_Head", line=0.0008)


def freckles(P):
    z = P.eye
    return [w.band([(x, z - h), (x + 0.0012, z - h)], 0.0011, "#a8623f", 0.75, both=True) for x, h in ((0.020, 0.027), (0.027, 0.031), (0.034, 0.027), (0.040, 0.032), (0.013, 0.031))]


def ida():
    P = w.person("ida", True)
    w.face(P, "#f3cfb0", "#4d8a5c", "#8c4524", freckles(P), size=(1.02, 0.96), thick=1.1, nose=0.0045)
    w.hair(P, COPPER, shade=(0.55, 0.42, 0.52), long_=(0.090, 0.110), wild=0.25, rise=0.012, hang=0.55, bangs=0.05, shine=0.06, seed=41, keep=lambda r: r.z < P.eye + 0.075)
    coat(P, MUSTARD, 0.52, 0.016, 0.300, PLUM)
    w.belt(P, "#5b3a26", "#c9a04a", 0.985, 0.172)
    w.legs(P, "#3b4560", shoe="#5b3a26")
    scarf(P, PLUM)
    cap(P, TEAL, "#e7d9b8")
    satchel(P, "#7b4b2c", "#d8b04c")
    return P


def oskar():
    P = w.person("oskar")
    w.face(P, "#dfb393", "#5a6d80", SNOW, size=(0.92, 0.68), thick=2.0, nose=0.0100, jaw=0.05)
    w.hair(P, SNOW, shade=(0.62, 0.62, 0.74), long_=(0.080, 0.095), wild=0.30, rise=0.010, hang=0.5, shine=0.0, seed=8)
    beard(P, SNOW)
    coat(P, MOSS, 0.30, 0.034, 0.360, OATMEAL)
    w.belt(P, "#4a3426", "#9a9488", 0.985, 0.196)
    w.legs(P, "#4a4440", shoe="#3a2c24")
    scarf(P, OATMEAL)
    return P


CAST = {"ida": ida, "oskar": oskar}

if __name__ == "__main__":
    out, *names = sys.argv[sys.argv.index("--") + 1:]
    for name in names or CAST:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        addon_utils.enable("bl_ext.user_default.vrm", default_set=True)
        P = CAST[name]()
        p.outline_skin(P)
        bpy.ops.outliner.orphans_purge(do_recursive=True)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(os.path.abspath(out), f"{name}.blend"))
        print("RESULT", name, len(bpy.data.objects), flush=True)
