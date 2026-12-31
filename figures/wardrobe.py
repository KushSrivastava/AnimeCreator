"""Faces, hair and clothes for the people of `people.py`. General pieces only: a film's own cast file decides who wears what. Runs inside Blender."""
import math
import os
import sys
from pathlib import Path

FIGURES = Path(__file__).resolve().parent
sys.path.insert(0, str(FIGURES))

import addon_utils
import bmesh
import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

import people as p
from people import mix, step

INK = "#7a4636"


def person(name, woman=False):
    P = p.Person(str(FIGURES / "parts/Base_Male.vrm"), name)
    P.drop_material("Tops", "Tie")
    P.woman, P.eye = woman, 1.602
    if woman:                                                                # narrower shoulders, waist and neck
        c = p.coords(P.body)
        k = 1 - 0.16 * step(0.95, 1.10, c[:, 2]) * step(1.50, 1.40, c[:, 2]) * (np.abs(c[:, 0]) < 0.24) - 0.10 * np.exp(-((c[:, 2] - 1.12) / 0.09) ** 2) * (np.abs(c[:, 0]) < 0.24)
        k = np.where(c[:, 2] > 1.46, 1 - 0.14 * step(1.56, 1.50, c[:, 2]), k)
        inner = np.clip(np.abs(c[:, 0]) / 0.15, 0, 1)
        c[:, 0] *= np.where(np.abs(c[:, 0]) < 0.24, mix(k, 1, step(0.10, 0.24, np.abs(c[:, 0]))), 1)
        c[:, 1] *= np.where(c[:, 2] < 1.52, k, 1)
        p.put(P.body, c)
        if P.body.data.shape_keys:
            for b in P.body.data.shape_keys.key_blocks:
                b.data.foreach_set("co", c.astype(np.float32).ravel())
    return P


def face(P, skin, eyes, brow, marks=(), size=(1.0, 0.80), slant=0.002, chin=0.008, thick=1.3, nose=0.0055, frown=0.0, jaw=0.0):
    z = P.eye
    base = [((((0.0225, z - 0.0185), (0.0390, z - 0.0230), (0.0550, z - 0.0190)), 0.0006, "#8a5544", 0.35), {}),
            ((((0.0045, z - 0.036), (0.0010, z - 0.038)), 0.0009, INK, 0.55), {"both": False})]
    if frown:
        base.append((((0.0070, z + 0.0215), (0.0100, z + 0.031)), 0.0010, INK, frown))
        base[-1] = ((base[-1][0], *base[-1][1:]), {})
    p.paint_skin(P, skin, "#f6e0c9", [*base, *marks], {"eyes": eyes, "brow": brow})

    def shape(c):
        front = step(0.03, -0.05, c[:, 1]) * (c[:, 2] > z - 0.13)
        c = p.eye_warp(c, (0.039, z), size, 0.035)
        for s in (1, -1):
            c[:, 2] += slant * np.exp(-(((c[:, 0] - 0.056 * s) / 0.020) ** 2 + ((c[:, 2] - z) / 0.018) ** 2)) * (c[:, 1] < -0.02)
        c[:, 2] -= chin * step(z - 0.022, z - 0.102, c[:, 2]) * front
        c[:, 0] *= 1 + jaw * np.exp(-((c[:, 2] - (z - 0.085)) / 0.024) ** 2) * front
        if P.woman:                                                          # a small round face with large eyes
            c[:, 0] *= 1 - 0.13 * step(z - 0.030, z - 0.085, c[:, 2]) * step(z - 0.150, z - 0.105, c[:, 2])
            c[:, 2] += 0.011 * step(z - 0.045, z - 0.100, c[:, 2]) * front
            mouth = np.exp(-(((c[:, 0]) / 0.040) ** 2 + ((c[:, 2] - (z - 0.066)) / 0.016) ** 2) ** 2) * (c[:, 1] < -0.03)
            c[:, 0] *= 1 - 0.18 * mouth
        c = p.bump(c, (0, z - 0.032), (0.0075, 0.009), (0, -nose, -0.001))
        return p.bump(c, (0, z - 0.013), (0.005, 0.017), (0, -nose * 0.5, 0))
    P.warp(shape)
    if thick != 1:
        brows(P, thick, 0.10 if frown else 0.02)
    p.short_lashes(P, 0.0615, 0.5, 0.9)


def brows(P, thick, slope):
    i = P.slot(P.face, "FaceBrow")
    points = list({v for q in P.face.data.polygons if q.material_index == i for v in q.vertices})
    for block in P.face.data.shape_keys.key_blocks:
        for s in (1, -1):
            w = [v for v in points if block.data[v].co.x * s > 0]
            middle = sum(block.data[v].co.z for v in w) / len(w)
            for v in w:
                co = block.data[v].co
                co.z = middle + (co.z - middle) * thick - 0.0025 + (abs(co.x) - 0.036) * slope
    P.face.data.vertices.foreach_set("co", np.array([d.co for d in P.face.data.shape_keys.key_blocks[0].data], np.float32).ravel())


def band(points, wide, colour, alpha=1.0, both=False):
    """A painted band on the face: a plaster, or blood."""
    return ((tuple(points), wide, colour, alpha), {"both": both, "taper": False, "soft": 0.12})


def hair(P, colour, shade=(0.45, 0.42, 0.55), long_=(0.072, 0.112), wild=0.35, rise=0.024, fall=0.0, count=430, wide=1.0, seed=23, shine=0.05, part=None, spike=0.012, keep=None, cap=None, low=0.0, down=0.6, hang=0.0, bangs=0.12):
    """Locks from every part of the head. `fall`: how far the hair hangs down freely below the head, in metres. All can be blown by the wind."""
    p.hair_cap(P, cap or colour)
    P.eye = getattr(P, "eye", 1.602)
    dz = P.eye - 1.602
    S = p.Scalp(P, (0, -0.005, 1.640 + dz))
    R0, rnd = p.roots(P, count, seed)
    crown = Vector(part or (0.10, 0.40, 0.91)).normalized()
    V, F, free, beat = [], [], [], []
    neck = P.bones["C_Neck"].z
    for r in R0:
        d0 = (r - S.c).normalized()
        if r.z < 1.546 + dz + low or (abs(r.x) > 0.068 and r.z < 1.600 + dz and r.y < 0.030) or (keep and not keep(r)):
            continue
        top, back = float(step(0.35, 0.75, d0.z)), float(step(0.1, 0.7, d0.y))
        fringe = float(step(-0.030, -0.075, r.y) * step(0.1, 0.4, d0.z))
        w = Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(-1, 1)))
        flow = (d0 - crown).normalized() + Vector((0, -0.40, 0)) * top + Vector((0, 0, -down)) * (1 - top) + w * wild
        reach = mix(long_[0], long_[1], top) * rnd.uniform(0.78, 1.22) * (1 - bangs * fringe)
        near = float(step(0.985, 0.90, d0.dot(crown)))                      # flat around the crown
        up, n, q, pts, sharp = near * rise * mix(0.7, 1.1, top) * rnd.uniform(0.7, 1.4), 9, d0, [], rnd.uniform(0.2, 1.0)
        for i in range(n):
            s = i / (n - 1)
            here, tang = S.at(q), (flow - q * flow.dot(q)).normalized()
            lift = 0.002 + up * math.sin(math.pi * min(1, 0.03 + s * mix(0.60, 0.74, fringe))) ** 0.8 + near * spike * sharp * s ** 2.2 * (1 - 0.65 * fringe)
            pts.append(S.at(q, lift))
            q = (here + tang * reach / (n - 1) - S.c).normalized()
        if hang and not fall:                                               # the free ends obey gravity
            for i in range(3, n):
                k = hang * (i - 2) / (n - 3) * (1 - 0.75 * top) * (1 - 0.6 * fringe)
                way = (pts[i] - pts[i - 1]) if i == 3 else (pts[i] - keep_)
                keep_ = pts[i].copy()
                pts[i] = pts[i - 1] + (way.normalized() * (1 - k) + Vector((d0.x * 0.10, d0.y * 0.10, -1)) * k).normalized() * way.length
        if fall and fringe < 0.45:                                          # long hair: over the head to the side, then straight down
            side = Vector((d0.x, max(d0.y, -0.25) + 0.25, 0)).normalized()
            pts = pts[:6]
            way = fall * rnd.uniform(0.80, 1.08)
            bottom, at = neck - 0.02, pts[-1]
            out_ = Vector((side.x * 0.088, 0.012 + side.y * 0.085, 0))
            for i in range(1, 11):
                s = i / 10
                z = at.z - (at.z - bottom + way) * s
                k = min(1, s * 2.4)
                sway = 0.010 * math.sin(s * 7 + r.x * 60)
                pts.append(Vector((mix(at.x, out_.x * (1.02 + 0.10 * math.sin(s * 3)) + w.x * 0.012, k) + sway, mix(at.y, out_.y + 0.02 * s + w.y * 0.010, k), z)))
        start = len(V)
        p.lock(pts, S, mix(0.0190, 0.0280, top) * rnd.uniform(0.7, 1.3) * wide, mix(0.0060, 0.0090, top), V, F)
        phase, m = rnd.uniform(0, 6.28), len(pts)
        for i in range(len(V) - start):
            free.append((i // 6 / (m - 1)) ** 1.6 * (1.8 if fall and fringe < 0.45 else 1))
            beat.append(phase)
    o = P.mesh("hair", V, F, [p.toon(f"{P.name} hair", colour, shade=shade, edge=0.40, shine=shine)], "J_Bip_C_Head", None, 0.0006)
    p.comb(o, S, 0.36)
    waves(o, np.array(free), np.array(beat), 0.060)


def waves(o, free, beat, far):
    """The shape keys that the wind uses."""
    place, no = p.coords(o), 0 * free
    o.shape_key_add(name="Basis")
    for name, move in {"wind x": np.stack([free * (0.8 + 0.2 * np.sin(beat)), no, no], 1), "wind y": np.stack([no, free * (0.8 + 0.2 * np.cos(beat)), no], 1), "wind z": np.stack([no, no, free * (0.8 + 0.2 * np.sin(beat * 2))], 1),
                       "flutter": np.stack([free * np.sin(beat), free * np.sin(beat * 1.7 + 1), free * np.cos(beat * 1.3)], 1) * 0.30,
                       "flutter 2": np.stack([free * np.cos(beat * 1.1), free * np.cos(beat * 2.3), free * np.sin(beat * 0.7)], 1) * 0.30}.items():
        key = o.shape_key_add(name=name)
        key.slider_min, key.slider_max, key.value = -10, 10, 0.0
        key.data.foreach_set("co", (place + move * far).astype(np.float32).ravel())


def cloth(P, name, colour, low, reach, ease, sleeve, neck=0.068, shade=(0.52, 0.48, 0.58), fall=0.06, wave=0.0045, flare=0.012, line=0.0017, folds=1.0, image=None):
    """A top with sleeves. `reach`: how far out the sleeves go. `sleeve`: [(x, radius), ...]"""
    dz = 0.0
    T = p.Torso(P.body, 0.86, 1.46, lambda z: 0.17 if z < 1.33 else 0.125)
    o = P.skin_piece(name, lambda c: low < c.z < 1.50 + dz and abs(c.x) < reach and not (c.z > 1.468 + dz and abs(c.x) < neck), 2)
    c, n = p.coords(o), p.normals(o)
    ang, z = T.angle(c), c[:, 2] - dz
    r = T.look(T.hang(ease, 1.34, fall if not P.woman else 0.16), ang, c[:, 2]) + p.ripple(c, wave, 0.055, 4.1)
    r += wave * 0.8 * folds * np.sin((z + 0.35 * np.abs(c[:, 0])) * 2 * math.pi / 0.085 + 3 * np.sin(ang * 2 + 0.4)) * step(1.36, 1.18, z) * (0.35 + 0.65 * np.abs(np.sin(ang)))
    r += flare * step(1.12, low - dz, z) * (1 + 0.55 * np.sin(ang * 5 + 0.8))
    arms = p.sleeves(P, c, n, sleeve, ease * 0.75, 0.165)
    k = (step(1.375, 1.325, z) * (np.abs(c[:, 0]) < 0.19))[:, None]
    p.put(o, arms * (1 - k) + np.stack([np.sin(ang) * r, T.cy - np.cos(ang) * r, c[:, 2]], 1) * k)
    p.calm(o)
    o.data.materials.append(p.toon(f"{P.name} {name}", colour, image=image, shade=shade, edge=0.47, soft=0.015))
    p.ink_line(o, line)
    return o


def wrist(P, by=0.015): return P.bones["L_Hand"].x - by


def long_sleeve(P, top=0.080, elbow=0.066, end=0.050):
    e, w = P.bones["L_LowerArm"].x, P.bones["L_Hand"].x
    return [(0.16, top), (e, elbow), (w - 0.07, end * 1.12), (w, end)]


def cuffs(P, colour, r=0.044, wide=0.045, mat=None):
    e, w = P.bones["L_LowerArm"], P.bones["L_Hand"]
    mat = mat or p.toon(f"{P.name} cuff", colour, shade=(0.55, 0.52, 0.62), edge=0.47, soft=0.015)
    for s in (1, -1):
        at = lambda x: (float(np.interp(x, [e.x, w.x], [e.y, w.y])), float(np.interp(x, [e.x, w.x], [e.z, w.z])))
        a, rings = w.x - wide, []
        for x, rr in ((a, r * 0.8), (a + 0.002, r * 1.10), (a + wide * 0.5, r * 1.14), (a + wide - 0.002, r * 1.0), (a + wide, r * 0.75), (a + wide * 0.8, r * 0.72)):
            rings.append([Vector((s * x, at(x)[0] + rr * math.sin(q), at(x)[1] + rr * math.cos(q))) for q in np.linspace(0, 2 * math.pi, 24, endpoint=False)])
        v, f = p.tube(rings if s > 0 else [list(reversed(q)) for q in rings])
        P.mesh(f"cuff {'L' if s > 0 else 'R'}", v, f, [mat], f"J_Bip_{'L' if s > 0 else 'R'}_LowerArm", line=0.0013)


def neckband(P, mat, r=0.070, back=1.478, front=1.435, thick=0.006):
    """A clean edge around the neck of a shirt."""
    y0, rows = P.bones["C_Neck"].y - 0.002, []
    for a in np.linspace(0, 2 * math.pi, 40, endpoint=False):
        d = Vector((math.sin(a), math.cos(a), 0))
        z = mix(front, back, (1 + math.cos(a)) / 2)
        at = Vector((0, y0, z)) + Vector((d.x * r * 1.08, d.y * r, 0))
        rows.append([at + d * thick * math.cos(q) + Vector((0, 0, 0.012 * math.sin(q))) for q in np.linspace(0, 2 * math.pi, 8, endpoint=False)])
    v = [q for row in rows for q in row]
    f = [(i * 8 + k, i * 8 + (k + 1) % 8, (i + 1) % 40 * 8 + (k + 1) % 8, (i + 1) % 40 * 8 + k) for i in range(40) for k in range(8)]
    return P.mesh("neckband", v, f, [mat], "J_Bip_C_UpperChest", line=0.0012)


def hood(P, mat, size=1.0, tall=1.0):
    """A hood that lies on the back and comes round the neck to the front."""
    neck, rows, m = P.bones["C_Neck"], [], 14
    for i in range(41):
        t = -1 + 2 * i / 40
        a, back = t * math.radians(150), math.cos(t * math.pi / 2) ** 1.4
        d = Vector((math.sin(a), math.cos(a), 0))
        centre = Vector((0, neck.y - 0.010, neck.z - 0.022)) + d * mix(0.088, 0.102, back) * size + Vector((0, 0, mix(-0.052, 0.012, back)))
        high, thick, hang = mix(0.018, 0.050, back) * tall, mix(0.012, 0.034, back), 0.052 * back * tall
        ring = []
        for k in range(m):
            q = 2 * math.pi * k / m
            down = max(0.0, -math.cos(q))
            ring.append(centre + d * (math.sin(q) * thick + hang * 0.45 * down) + Vector((0, 0, math.cos(q) * high - hang * down * 1.5)))
        rows.append(ring)
    v, f = p.tube(rows, True)
    return P.mesh("hood", v, f, [mat], "J_Bip_C_UpperChest", line=0.0018)


def collar(P, mat, r=0.075, high=0.055, open_=0.5, thick=0.007, lean=0.012):
    """A standing collar, open in front."""
    neck, rows = P.bones["C_Neck"], []
    for i in range(33):
        a = mix(-math.pi + open_, math.pi - open_, i / 32)
        d = Vector((math.sin(a), math.cos(a), 0))
        front = step(0.2, -1.0, math.cos(a))
        base = Vector((0, neck.y - 0.006, neck.z - 0.022 - 0.028 * front)) + d * r
        rows.append([base, base + d * thick, base + d * (thick + lean) + Vector((0, 0, high)), base + d * lean + Vector((0, 0, high))])
    v, f = p.tube(rows, True)
    return P.mesh("collar", v, f, [mat], "J_Bip_C_UpperChest", line=0.0016)


def skirt(P, name, mat, top, bottom, r0, r1, gap=0.0, waves_=6, deep=0.10, line=0.0018, squash=0.78, wind=True):
    """Cloth that hangs from the hips: the lower part of a coat. `gap`: how far it is open in front, in radians."""
    n, m, v, w, f = 49, 16, [], [], []
    y0 = P.bones["C_Hips"].y
    for i in range(m):
        s = i / (m - 1)
        z, r = mix(top, bottom, s), mix(r0, r1, s ** 0.85)
        for k in range(n):
            a = mix(-math.pi + gap * (0.4 + s), math.pi - gap * (0.4 + s), k / (n - 1))
            rr = r * (1 + deep * s * math.sin(a * waves_ + 0.7) + 0.02 * math.sin(a * 13))
            x, y = math.sin(a) * rr, math.cos(a) * rr * squash
            v.append(Vector((x, y0 + y, z)))
            leg = float(step(0.10, 0.75, s)) * 0.75
            left = float(step(-0.05, 0.05, x))
            w.append({"J_Bip_C_Hips": 1 - leg, "J_Bip_L_UpperLeg": leg * left, "J_Bip_R_UpperLeg": leg * (1 - left)})
    for i in range(m - 1):
        for k in range(n - 1):
            f.append((i * n + k, i * n + k + 1, (i + 1) * n + k + 1, (i + 1) * n + k))
    v += [q - Vector((q.x, q.y - y0, 0)).normalized() * 0.007 for q in v]                  # the inside
    w += w
    f += [tuple(q + n * m for q in reversed(face_)) for face_ in f]
    edge = [k for k in range(n)] if False else []
    o = P.mesh(name, v, f, [mat], w, line=line, out="none")
    if wind:
        c = p.coords(o)
        free = step(top, bottom, c[:, 2]) ** 1.3
        waves(o, free * 1.6, np.arctan2(c[:, 0], -c[:, 1]) * 3, 0.10)
    return o


def cape(P, name, mat, top, bottom, r0, r1, front=0.5, bone="J_Bip_C_UpperChest", deep=0.09, squash=0.62, over=None, lift=0.012, span=None):
    """Cloth from the neck over the shoulders."""
    n, m, v, f, neck = 57, 20, [], [], P.bones["C_Neck"]
    span = span or P.bones["L_UpperArm"].x + 0.075
    for i in range(m):
        s = i / (m - 1)
        z = mix(top, bottom, s)
        r = mix(r0, span, float(step(0, 0.26, s))) if s < 0.26 else mix(span, r1, (s - 0.26) / 0.74)
        for k in range(n):
            a = mix(-math.pi + front, math.pi - front, k / (n - 1))
            rr = r * (1 + deep * max(0, s - 0.2) * math.sin(a * 9 + 0.7))
            v.append(Vector((math.sin(a) * rr, neck.y + 0.012 + math.cos(a) * mix(rr, rr * squash, float(step(0, 0.3, s))), z - 0.012 * abs(math.sin(a)) * (s > 0.1))))
    for i in range(m - 1):
        for k in range(n - 1):
            f.append((i * n + k, i * n + k + 1, (i + 1) * n + k + 1, (i + 1) * n + k))
    v += [q - Vector((q.x, q.y - neck.y, 0)).normalized() * 0.008 for q in v]
    f += [tuple(q + n * m for q in reversed(face_)) for face_ in f]
    if over:                                                                # it lies on the coat and moves with it
        tree = BVHTree.FromPolygons([q.co for q in over.data.vertices], [tuple(q.vertices) for q in over.data.polygons])
        for i, q in enumerate(v):
            near, normal, _, far = tree.find_nearest(q)
            out_ = lift + (0.008 if i < n * m else 0.0)
            v[i] = near + normal * out_ if far < 0.09 or (q - near).dot(normal) < out_ else q
    o = P.mesh(name, v, f, [mat], bone, line=0.0019, out="none")
    c = p.coords(o)
    waves(o, step(mix(top, bottom, 0.2), bottom, c[:, 2]) ** 1.2 * 1.7, np.arctan2(c[:, 0], -c[:, 1]) * 3, 0.10)
    return o


def dyed(P, part, colour, low, high):
    a = p.pixels(P.img(part))
    g = a[..., :3].mean(-1, keepdims=True)
    return np.concatenate([np.clip(p.srgb(colour) * (low + high * g), 0, 1), np.ones_like(g)], -1)


def legs(P, colour, low=0.70, high=1.5, shoe="#2a2830", shade=(0.50, 0.52, 0.66)):
    P.body.data.materials[P.slot(P.body, "Bottoms")] = p.toon(f"{P.name} trousers", image=p.picture(f"{P.name} trousers", dyed(P, "Bottoms", colour, low, high)), shade=shade, edge=0.47, soft=0.015)
    p.shoes(P, shoe)


def flag(P, name, src, x0, x1, z0, z1, colour, lift=0.004):
    return p.patch(P, name, src, (x0, x1, z0, z1), p.toon(f"{P.name} {name}", colour, flat=True), lift, (6, 8), 0.0009)


def prop(P, name, side, turn=(0, 0, 0), size=1.0, shift=(0, 0, 0), recolour=None):
    """A free weapon of Mesh2Motion in the hand. Its grip lies in the fist and it points forward (-y) in the T-pose."""
    old = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(FIGURES / f"parts/{name}.glb"))
    new = [o for o in bpy.data.objects if o not in old]
    o = next(o for o in new if o.type == "MESH")
    M = o.matrix_world.copy()
    o.parent = None
    o.data.transform(M)
    o.matrix_world.identity()
    for x in new:
        if x is not o:
            bpy.data.objects.remove(x)
    from mathutils import Euler, Matrix
    hand = P.bones[f"{side}_Hand"] + Vector((0.078 * (1 if side == "L" else -1), 0, -0.026)) + Vector(shift)
    o.data.transform(Matrix.Translation(hand) @ Euler([math.radians(a) for a in turn]).to_matrix().to_4x4() @ Euler((math.radians(90), 0, 0)).to_matrix().to_4x4() @ Matrix.Scale(size, 4))
    image = next(n.image for m in o.data.materials for n in m.node_tree.nodes if n.type == "TEX_IMAGE")
    o.data.materials.clear()
    o.data.materials.append(p.toon(f"{P.name} {name}", image=recolour(image) if recolour else image, shade=(0.5, 0.5, 0.62), edge=0.45, soft=0.015, shine=0.10))
    o.name = f"{P.name} {name}"
    for g in list(o.vertex_groups):
        o.vertex_groups.remove(g)
    o.vertex_groups.new(name=f"J_Bip_{side}_Hand").add(range(len(o.data.vertices)), 1, "REPLACE")
    P.bind(o)
    p.ink_line(o, 0.0022)
    P.parts.append(o)
    return o


def belt(P, leather, metal, z=0.955, r=0.158):
    y0 = P.bones["C_Hips"].y - 0.004
    at = lambda a, rr, zz: Vector((math.sin(a) * rr * 1.02, y0 + math.cos(a) * rr * 0.82, zz))
    rings = [[at(a, rr, zz) for a in np.linspace(0, 2 * math.pi, 40, endpoint=False)] for zz, rr in ((z - 0.018, r - 0.012), (z - 0.018, r), (z + 0.018, r), (z + 0.018, r - 0.012))]
    v, f = p.tube([list(reversed(q)) for q in rings])
    P.mesh("belt", v, f, [p.toon(f"{P.name} belt", leather, shade=(0.55, 0.5, 0.55), edge=0.47, soft=0.015)], "J_Bip_C_Hips", line=0.0014)
    y = y0 - r * 0.82
    v = [Vector((x, y - d, z + h)) for d in (-0.002, 0.010) for x, h in ((-0.024, -0.022), (0.024, -0.022), (0.024, 0.022), (-0.024, 0.022))]
    P.mesh("buckle", v, [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)], [p.toon(f"{P.name} buckle", metal, shine=0.1)], "J_Bip_C_Hips", line=0.0012)


def ball(name, P, bone, at, radii, mat, line=0.0025, low=None, seg=20):
    v, f = [], []
    for i in range(11):
        th = math.pi * i / 10
        for k in range(seg):
            a = 2 * math.pi * k / seg
            v.append(Vector(at) + Vector((math.sin(th) * math.sin(a) * radii[0], math.sin(th) * math.cos(a) * radii[1], math.cos(th) * radii[2])))
    for i in range(10):
        for k in range(seg):
            q = (i * seg + k, i * seg + (k + 1) % seg, (i + 1) * seg + (k + 1) % seg, (i + 1) * seg + k)
            if low is None or np.mean([v[n].z for n in q]) > low:
                f.append(q)
    return P.mesh(name, v, f, [mat], bone, line=line)


def spike(name, P, bone, base, tip, r, mat, line=0.0014, n=8):
    base, tip = Vector(base), Vector(tip)
    t = (tip - base).normalized()
    u = t.orthogonal().normalized()
    w = t.cross(u)
    rings = [[mix(base, tip, s) + (u * math.cos(a) + w * math.sin(a)) * r * k for a in np.linspace(0, 2 * math.pi, n, endpoint=False)] for s, k in ((0, 1), (0.5, 0.62), (0.98, 0.06))]
    v, f = p.tube(rings, True)
    return P.mesh(name, v, f, [mat], bone, line=line)
