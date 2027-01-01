"""Builds the Hearthback of "Ember Post": an old winged mountain creature, slate blue, with plates like coals along its back.

The body and its movements are the free (CC0) dragon of Mesh2Motion; colours, plates and moss are made here.
Every plate has a material of its own, "ember <number>", with a node "heat": 0 is cold coal, 1 glows.

    blender --background --factory-startup --gpu-backend vulkan --python-exit-code 1 --python hearthback.py -- <folder>
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIGURES = HERE.parents[2] / "figures"
sys.path.insert(0, str(FIGURES))
sys.dont_write_bytecode = True

import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

import people as p

SLATE, FROST, WING, MOUTH, COAL, EMBER = "#566f8a", "#a9bfce", "#7d93ab", "#8a5a6a", "#2e2c36", "#ff8a24"


def painting(image):
    """The free model's own painting in slate and frost."""
    a = p.pixels(image)
    rgb = a[..., :3]
    grey, red = rgb.mean(-1), np.clip((rgb[..., 0] - rgb[..., 1:].max(-1)) * 5, 0, 1)
    new = np.broadcast_to(p.srgb(SLATE), rgb.shape).copy()
    k = np.clip((grey - 0.16) * 2.0, 0, 1)[..., None]
    new = new * (1 - k) + p.srgb(FROST) * k
    k = red[..., None]
    new = new * (1 - k) + p.srgb(WING) * (0.80 + 0.45 * rgb[..., :1]) * k
    h, w = grey.shape
    y, x = np.mgrid[0:h, 0:w]
    y = h - 1 - y
    new[np.hypot(x - 199, y - 96) < 14] = p.srgb("#f3b64a")
    new[np.hypot(x - 199, (y - 96) * 2.0) < 9] = p.srgb("#1a1a24")             # a calm, level pupil
    return p.picture("hearthback paint", np.concatenate([new, np.ones((h, w, 1))], -1))


def ember(number):
    m = p.toon(f"ember {number}", COAL, shade=(0.55, 0.55, 0.70), edge=0.45, soft=0.015)
    t = m.node_tree
    glow = next(n for n in t.nodes if n.type == "EMISSION")
    old, heat = glow.inputs[0].links[0].from_socket, t.nodes.new("ShaderNodeMix")
    heat.data_type, heat.name = "RGBA", "heat"
    heat.inputs[0].default_value, heat.inputs[7].default_value = 0.0, p.lin(EMBER)
    t.links.new(old, heat.inputs[6])
    t.links.new(heat.outputs[2], glow.inputs[0])
    return m


def plate(number, body, arm, bone, at, normal, wide, tall):
    """A broad, blunt plate of coal that leans towards the tail."""
    up = (normal + Vector((0, 0.45, 0))).normalized()
    along = (Vector((0, 1, 0)) - up * up.y).normalized()
    side = along.cross(up).normalized()
    outline = [(-0.50, 0.0), (-0.56, 0.45), (-0.30, 0.88), (0.06, 1.0), (0.42, 0.78), (0.54, 0.30), (0.44, 0.0)]
    foot = at - up * 0.05
    v = [foot + along * a * wide + up * b * tall + side * s * wide * 0.16 * (1 - 0.6 * b) for s in (-1, 1) for a, b in outline]
    n = len(outline)
    f = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    me = bpy.data.meshes.new(f"plate {number}")
    me.from_pydata([tuple(q) for q in v], [], f)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(ember(number))
    o = bpy.data.objects.new(f"hearthback plate {number:02}", me)
    bpy.context.scene.collection.objects.link(o)
    o.vertex_groups.new(name=bone).add(range(len(v)), 1, "REPLACE")
    o.parent = arm
    o.modifiers.new("bones", "ARMATURE").object = arm
    p.ink_line(o, 0.006)


def build():
    bpy.ops.import_scene.gltf(filepath=str(FIGURES / "parts/dragon.glb"))
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    body = next(o for o in bpy.data.objects if o.type == "MESH" and o.parent == arm)
    for o in [o for o in bpy.data.objects if o not in (arm, body)]:
        bpy.data.objects.remove(o)
    arm.name, body.name = "hearthback bones", "hearthback body"
    skin = p.toon("hearthback skin", image=painting(next(i for i in bpy.data.images if i.size[0])), shade=(0.50, 0.54, 0.70), edge=0.44, soft=0.012)
    body.data.materials.clear()
    body.data.materials.append(skin)
    for q in body.data.polygons:
        q.use_smooth = True
    tree = BVHTree.FromPolygons([v.co for v in body.data.vertices], [tuple(q.vertices) for q in body.data.polygons])
    names, number = {g.index: g.name for g in body.vertex_groups}, 0
    for i, y in enumerate(np.linspace(-0.95, 2.7, 17)):
        big = float(np.interp(y, [-0.95, 0.1, 1.0, 2.7], [0.55, 1.0, 0.85, 0.35]))
        for x in ((-0.055, 0.055) if i % 2 else (0.0,)):
            hit = tree.ray_cast(Vector((x * big, y, 3)), Vector((0, 0, -1)))
            if hit[0] is None:
                continue
            near = min((body.data.vertices[n] for n in body.data.polygons[hit[2]].vertices), key=lambda v: (v.co - hit[0]).length)
            bone = names[max(near.groups, key=lambda g: g.weight).group]
            plate(number, body, arm, bone, hit[0], hit[1], 0.20 * big, 0.24 * big * (0.8 if x else 1.0))
            number += 1
    fine = body.modifiers.new("fine", "SUBSURF")
    fine.levels = fine.render_levels = 1
    body.modifiers.move(body.modifiers.find("fine"), 0)
    p.ink_line(body, 0.0075)
    return number


if __name__ == "__main__":
    out = sys.argv[sys.argv.index("--") + 1]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    count = build()
    bpy.ops.outliner.orphans_purge(do_recursive=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(os.path.abspath(out), "hearthback.blend"))
    print("RESULT hearthback plates", count, flush=True)
