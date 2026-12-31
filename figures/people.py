"""3D people for scenes of their own: made from the free (CC0) VRoid base models, with cartoon paint, drawn lines, cloth and hair.

Taken from the user's own project VVVV (life-paradox/blender/people.py), without its characters. Runs inside Blender.
Measures are metres. A person looks towards -y, stands on z = 0, and has the arms out to the sides (x).
"""
import math, os, random, sys
import addon_utils, bmesh, bpy
import numpy as np
from mathutils import Matrix, Vector, noise
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

INK = "#2a1a18"


def srgb(h): return np.array([int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)])
def lin(h): return [*(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in srgb(h)), 1]
def step(a, b, x): t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)
def mix(a, b, k): return a + (b - a) * k


# ---------- materials ----------
def toon(name, colour=None, image=None, shade=(0.66, 0.58, 0.66), edge=0.42, soft=0.035, alpha=False, shine=0.0, flat=False):
    """Cartoon paint: one light tone, one shade tone, a clean edge between them."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    t = m.node_tree
    t.nodes.clear()
    N, L = t.nodes.new, t.links.new
    out, em = N("ShaderNodeOutputMaterial"), N("ShaderNodeEmission")
    if image:
        tex = N("ShaderNodeTexImage")
        tex.image = image
        base = tex.outputs[0]
    else:
        c = N("ShaderNodeRGB")
        c.outputs[0].default_value = lin(colour)
        base = c.outputs[0]
    if flat: L(base, em.inputs[0])
    else:
        d, s2r, ramp = N("ShaderNodeBsdfDiffuse"), N("ShaderNodeShaderToRGB"), N("ShaderNodeValToRGB")
        d.inputs[0].default_value = (1, 1, 1, 1)
        e = ramp.color_ramp.elements
        e[0].position, e[1].position = edge - soft, edge + soft
        e[0].color, e[1].color = (0, 0, 0, 1), (1, 1, 1, 1)
        dark, mx = N("ShaderNodeMix"), N("ShaderNodeMix")
        for n in (dark, mx): n.data_type = "RGBA"
        dark.blend_type = "MULTIPLY"
        dark.inputs[0].default_value, dark.inputs[7].default_value = 1, (*shade, 1)
        for a, b in ((d.outputs[0], s2r.inputs[0]), (s2r.outputs[0], ramp.inputs[0]), (base, dark.inputs[6]), (ramp.outputs[0], mx.inputs[0]), (dark.outputs[2], mx.inputs[6]), (base, mx.inputs[7])): L(a, b)
        last = mx.outputs[2]
        if shine:
            g, s3, r3, add = N("ShaderNodeBsdfAnisotropic"), N("ShaderNodeShaderToRGB"), N("ShaderNodeValToRGB"), N("ShaderNodeMix")
            g.inputs["Roughness"].default_value = 0.42
            r3.color_ramp.elements[0].position, r3.color_ramp.elements[1].position = 0.30, 0.40
            r3.color_ramp.elements[1].color = (shine, shine, shine, 1)
            add.data_type, add.blend_type = "RGBA", "ADD"
            add.inputs[0].default_value = 1
            L(g.outputs[0], s3.inputs[0]); L(s3.outputs[0], r3.inputs[0]); L(last, add.inputs[6]); L(r3.outputs[0], add.inputs[7])
            last = add.outputs[2]
        L(last, em.inputs[0])
    if alpha and image:
        see, mh = N("ShaderNodeBsdfTransparent"), N("ShaderNodeMixShader")
        L(tex.outputs[1], mh.inputs[0]); L(see.outputs[0], mh.inputs[1]); L(em.outputs[0], mh.inputs[2]); L(mh.outputs[0], out.inputs[0])
        m.surface_render_method = "DITHERED"
    else: L(em.outputs[0], out.inputs[0])
    return m


def ink_line(o, thick=0.0014, group=None):
    """The drawn line around things: a slightly larger dark copy, seen only from inside."""
    m = bpy.data.materials.get("ink") or toon("ink", INK, flat=True)
    m.use_backface_culling = True
    o.data.materials.append(m)
    s = o.modifiers.new("ink", "SOLIDIFY")
    s.thickness, s.offset, s.use_flip_normals, s.use_rim, s.material_offset = thick, 1, True, False, 99
    if group: s.vertex_group = group


# ---------- pictures ----------
def pixels(img):
    a = np.empty(img.size[0] * img.size[1] * 4, np.float32)
    img.pixels.foreach_get(a)
    return a.reshape(img.size[1], img.size[0], 4)


def picture(name, a):
    i = bpy.data.images.new(name, a.shape[1], a.shape[0], alpha=True)
    i.pixels.foreach_set(np.clip(a, 0, 1).astype(np.float32).ravel())
    i.pack()
    return i


def tint(a, base, target, power=1.0):
    b = a.copy()
    b[..., :3] = srgb(target) * (np.clip(a[..., :3], 0.01, 1) / srgb(base)) ** power
    return np.clip(b, 0, 1)


def places(o, mat, size):
    """For every dot of the face painting: where it is on the head."""
    me, uv = o.data, o.data.uv_layers.active.data
    pos, hit = np.zeros((size, size, 3)), np.zeros((size, size), bool)
    for p in me.polygons:
        if p.material_index != mat: continue
        li = list(p.loop_indices)
        for k in range(1, len(li) - 1):
            q = [li[0], li[k], li[k + 1]]
            t = np.array([[uv[i].uv.x * size, uv[i].uv.y * size] for i in q])
            v = np.array([me.vertices[me.loops[i].vertex_index].co for i in q])
            x0, y0 = np.maximum(np.floor(t.min(0)).astype(int) - 1, 0)
            x1, y1 = np.minimum(np.ceil(t.max(0)).astype(int) + 2, size)
            gx, gy = np.meshgrid(np.arange(x0, x1) + 0.5, np.arange(y0, y1) + 0.5)
            d = (t[1, 1] - t[2, 1]) * (t[0, 0] - t[2, 0]) + (t[2, 0] - t[1, 0]) * (t[0, 1] - t[2, 1])
            if abs(d) < 1e-9: continue
            a = ((t[1, 1] - t[2, 1]) * (gx - t[2, 0]) + (t[2, 0] - t[1, 0]) * (gy - t[2, 1])) / d
            b = ((t[2, 1] - t[0, 1]) * (gx - t[2, 0]) + (t[0, 0] - t[2, 0]) * (gy - t[2, 1])) / d
            c = 1 - a - b
            m = (a > -0.06) & (b > -0.06) & (c > -0.06)
            pos[y0:y1, x0:x1][m] = (a[..., None] * v[0] + b[..., None] * v[1] + c[..., None] * v[2])[m]
            hit[y0:y1, x0:x1] |= m
    return pos, hit


def stroke(a, pos, hit, pts, width, colour, alpha, both=True, soft=0.5, taper=True):
    """A painted line on the face; pts are (x, z) as seen from the front."""
    if len(pts) == 3:
        (ax, az), (bx, bz), (cx, cz) = pts
        bx, bz = 2 * bx - (ax + cx) / 2, 2 * bz - (az + cz) / 2
        pts = [((1 - k) ** 2 * ax + 2 * k * (1 - k) * bx + k * k * cx, (1 - k) ** 2 * az + 2 * k * (1 - k) * bz + k * k * cz) for k in np.linspace(0, 1, 11)]
    for side in ((1, -1) if both else (1,)):
        P = np.array([(x * side, z) for x, z in pts])
        best, along = np.full(hit.shape, 9.0), np.zeros(hit.shape)
        seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
        tot, run = seg.sum(), 0
        X, Z = pos[..., 0], pos[..., 2]
        for i in range(len(P) - 1):
            d = P[i + 1] - P[i]
            k = np.clip(((X - P[i, 0]) * d[0] + (Z - P[i, 1]) * d[1]) / max(1e-12, d @ d), 0, 1)
            r = np.hypot(X - P[i, 0] - k * d[0], Z - P[i, 1] - k * d[1])
            m = r < best
            best[m], along[m] = r[m], ((run + k * seg[i]) / tot)[m]
            run += seg[i]
        w = width * (np.sin(np.pi * np.clip(along, 0.02, 0.98)) ** 0.6 if taper else 1)
        k = (1 - step(w * (1 - soft), w * (1 + soft), best)) * alpha * (hit & (pos[..., 1] < 0.0))
        a[..., :3] = a[..., :3] * (1 - k[..., None]) + srgb(colour) * k[..., None]


# ---------- the base person ----------
class Person:
    def __init__(self, path, name):
        old, imgs = set(bpy.data.objects), set(bpy.data.images)
        bpy.ops.import_scene.vrm(filepath=path)
        new = [o for o in bpy.data.objects if o not in old]
        self.name, self.imgs = name, {i.name: i for i in bpy.data.images if i not in imgs}
        self.arm = next(o for o in new if o.type == "ARMATURE")
        self.body = next(o for o in new if o.type == "MESH" and o.name.startswith("Body"))
        self.face = next(o for o in new if o.type == "MESH" and o.name.startswith("Face"))
        for o in new:
            if o not in (self.arm, self.body, self.face): bpy.data.objects.remove(o, do_unlink=True)
        for o in (self.body, self.face):
            for m in [m for m in o.modifiers if m.type != "ARMATURE"]: o.modifiers.remove(m)
        # Inside the file the person looks the other way: turn the data itself, so that x, y, z mean the same everywhere.
        for o in (self.body, self.face, self.arm):
            M = o.matrix_world.copy()
            if o.type == "MESH": o.data.transform(M, shape_keys=True)
            else: o.data.transform(M)
        for o in (self.arm, self.body, self.face):
            o.matrix_parent_inverse, o.matrix_basis = Matrix.Identity(4), Matrix.Identity(4)
        bpy.context.view_layer.update()
        addon_utils.disable("bl_ext.user_default.vrm")  # it was needed for opening the file only
        self.arm.name, self.body.name, self.face.name = f"{name} bones", f"{name} body", f"{name} face"
        self.bones = {b.name.replace("J_Bip_", ""): b.head_local.copy() for b in self.arm.data.bones}
        self.parts, self.kinds = [self.body, self.face], {o: [m.name for m in o.data.materials] for o in (self.body, self.face)}  # what each paint slot was at first

    def img(self, part): return next(i for n, i in self.imgs.items() if part in n and not any(k in n for k in ("_nml", "_out", "_spe")))
    def slot(self, o, part): return next(n for n, m in enumerate(self.kinds[o]) if part in m)

    def warp(self, fn):
        """Bend the head to another shape; every expression of the face bends with it."""
        for o in (self.face, self.body):
            blocks = o.data.shape_keys.key_blocks if o.data.shape_keys else [None]
            for b in blocks:
                src = b.data if b else o.data.vertices
                c = np.empty(len(src) * 3, np.float32)
                src.foreach_get("co", c)
                src.foreach_set("co", fn(c.reshape(-1, 3).astype(float)).astype(np.float32).ravel())
            o.data.vertices.foreach_set("co", np.array([v.co for v in blocks[0].data], np.float32).ravel()) if blocks[0] else None
            o.data.update()

    def skin_piece(self, name, keep, detail=1):
        """A copy of part of the skin: the start of a piece of clothing."""
        o = self.body.copy()
        o.data = self.body.data.copy()
        o.name = f"{self.name} {name}"
        bpy.context.scene.collection.objects.link(o)
        bm = bmesh.new()
        bm.from_mesh(o.data)
        skin = self.slot(self.body, "SKIN")
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index != skin or not keep(f.calc_center_median())], context="FACES")
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=2e-4)
        bmesh.ops.join_triangles(bm, faces=bm.faces, angle_face_threshold=0.9, angle_shape_threshold=0.9)
        for f in bm.faces: f.smooth, f.material_index = True, 0
        bm.to_mesh(o.data)
        bm.free()
        o.data.materials.clear()
        if detail:
            for m in list(o.modifiers): o.modifiers.remove(m)
            s = o.modifiers.new("fine", "SUBSURF")
            s.levels = detail
            bpy.context.view_layer.objects.active = o
            bpy.ops.object.modifier_apply(modifier="fine")
            self.bind(o)
        self.parts.append(o)
        return o

    def bind(self, o):
        o.parent = self.arm
        m = o.modifiers.new("bones", "ARMATURE")
        m.object = self.arm

    def mesh(self, name, verts, faces, mats, weights=None, slots=None, line=0.0014, from_=None, out="closed"):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(v) for v in verts], [], faces)
        for m in mats: me.materials.append(m)
        for i, p in enumerate(me.polygons): p.use_smooth, p.material_index = True, (slots[i] if slots else 0)
        me.update()
        # the outside of every piece must really be its outside, or it gets no drawn line
        bm = bmesh.new()
        bm.from_mesh(me)
        if out == "closed": bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        elif out == "front": bmesh.ops.reverse_faces(bm, faces=[p for p in bm.faces if p.normal.y > 0])
        elif sum(p.normal.x * p.calc_center_median().x + p.normal.y * p.calc_center_median().y for p in bm.faces) < 0: bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
        o = bpy.data.objects.new(f"{self.name} {name}", me)
        bpy.context.scene.collection.objects.link(o)
        if from_: self.follow(o, from_)
        elif isinstance(weights, str): o.vertex_groups.new(name=weights).add(range(len(verts)), 1, "REPLACE")
        else:
            for i, w in enumerate(weights):
                for b, k in w.items(): (o.vertex_groups.get(b) or o.vertex_groups.new(name=b)).add([i], k, "REPLACE")
        self.bind(o)
        if line: ink_line(o, line)
        self.parts.append(o)
        return o

    def follow(self, o, src):
        """Move with the nearest part of another piece."""
        kd = KDTree(len(src.data.vertices))
        for v in src.data.vertices: kd.insert(v.co, v.index)
        kd.balance()
        names = {g.index: g.name for g in src.vertex_groups}
        for v in o.data.vertices:
            near = kd.find_n(v.co, 3)
            tot = sum(1 / (d + 1e-4) for *_, d in near)
            for _, i, d in near:
                for g in src.data.vertices[i].groups:
                    if g.weight > 0: (o.vertex_groups.get(names[g.group]) or o.vertex_groups.new(name=names[g.group])).add([v.index], g.weight / (d + 1e-4) / tot, "ADD")

    def drop_skin(self, hidden):
        """Take away the skin that is covered, so that it can never show through the clothes."""
        bm = bmesh.new()
        bm.from_mesh(self.body.data)
        skin = self.slot(self.body, "SKIN")
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index == skin and hidden(f.calc_center_median())], context="FACES")
        bm.to_mesh(self.body.data)
        bm.free()

    def drop_material(self, *names):
        bm = bmesh.new()
        bm.from_mesh(self.body.data)
        ids = [n for n, m in enumerate(self.kinds[self.body]) if any(k in m for k in names)]
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.material_index in ids], context="FACES")
        bm.to_mesh(self.body.data)
        bm.free()


# ---------- cloth ----------
def coords(o):
    a = np.empty(len(o.data.vertices) * 3, np.float32)
    o.data.vertices.foreach_get("co", a)
    return a.reshape(-1, 3).astype(float)


def put(o, a): o.data.vertices.foreach_set("co", a.astype(np.float32).ravel()); o.data.update()
def normals(o): return np.array([v.normal for v in o.data.vertices])


class Torso:
    """How far the body reaches in every direction, at every height; from that, how cloth hangs on it."""
    A = 72

    def __init__(self, body, low, high, wide, cy=0.0):
        keep = [tuple(p.vertices) for p in body.data.polygons if abs(p.center.x) < wide(p.center.z) and low - 0.05 < p.center.z < high + 0.05]
        tree = BVHTree.FromPolygons([v.co for v in body.data.vertices], keep)
        self.z, self.cy = np.arange(low, high, 0.01), cy
        self.r = np.full((len(self.z), self.A), np.nan)
        for i, z in enumerate(self.z):
            for j in range(self.A):
                a = 2 * math.pi * j / self.A
                far, at, d = 0, Vector((0, cy, z)), Vector((math.sin(a), -math.cos(a), 0))
                for _ in range(6):
                    h = tree.ray_cast(at, d)
                    if h[0] is None: break
                    far, at = (h[0] - Vector((0, cy, z))).length, h[0] + d * 1e-4
                if far: self.r[i, j] = far
            bad = np.isnan(self.r[i])
            if bad.any() and not bad.all(): self.r[i, bad] = np.interp(np.flatnonzero(bad), np.flatnonzero(~bad), self.r[i, ~bad], period=self.A)
        for i in range(1, len(self.z)):
            if np.isnan(self.r[i]).any(): self.r[i] = self.r[i - 1]

    def hang(self, ease, start, inward, blur=3):
        """Cloth falls straight from the widest place above it, and comes in only slowly."""
        R = self.r + ease
        for i in range(len(self.z) - 2, -1, -1):
            if self.z[i] < start: R[i] = np.maximum(R[i], R[i + 1] - inward * 0.01)
        for _ in range(blur): R = (np.roll(R, 1, 1) + R * 2 + np.roll(R, -1, 1)) / 4
        for _ in range(blur): R[1:-1] = (R[:-2] + R[1:-1] * 2 + R[2:]) / 4
        return R

    def look(self, R, ang, z):
        i = np.clip((z - self.z[0]) / 0.01, 0, len(self.z) - 1.001)
        j = (ang / (2 * math.pi) * self.A) % self.A
        i0, j0 = np.floor(i).astype(int), np.floor(j).astype(int)
        fi, fj, j1 = i - i0, j - j0, (j0 + 1) % self.A
        j0 = j0 % self.A
        return (R[i0, j0] * (1 - fj) + R[i0, j1] * fj) * (1 - fi) + (R[i0 + 1, j0] * (1 - fj) + R[i0 + 1, j1] * fj) * fi

    def angle(self, c): return np.arctan2(c[:, 0], -(c[:, 1] - self.cy))


def ripple(c, amount, size, seed):
    return amount * np.array([noise.noise(Vector((p[0] / size + seed, p[1] / size, p[2] / size * 0.6))) for p in c])


def sleeves(P, c, nor, radius, ease, start):
    """Shape sleeves around the line shoulder, elbow, wrist. radius: list of (x, radius)."""
    s, e, w = P.bones["L_UpperArm"], P.bones["L_LowerArm"], P.bones["L_Hand"]
    x = np.abs(c[:, 0])
    ay, az = np.interp(x, [s.x, e.x, w.x], [s.y, e.y, w.y]), np.interp(x, [s.x, e.x, w.x], [s.z, e.z, w.z])
    dy, dz = c[:, 1] - ay, c[:, 2] - az
    r = np.hypot(dy, dz) + 1e-6
    ang = np.arctan2(dy, dz)
    want = np.maximum(r + ease, np.interp(x, *zip(*radius)))
    # folds: rings that press together in the elbow, long soft ones elsewhere
    want = want + 0.0030 * np.exp(-((x - e.x) / 0.045) ** 2) * np.sin(x * 2 * math.pi / 0.021 + 1.6 * np.sin(ang + 0.6)) * (0.6 + 0.4 * np.cos(ang - 2.6))
    want = want + 0.0009 * np.sin(x * 2 * math.pi / 0.071 + 2.2 * np.sin(ang * 1.0 + 1.1) + 2 * np.sign(c[:, 0])) * step(start, start + 0.08, x) + ripple(c, 0.0055, 0.040, 9.4) * step(start, start + 0.08, x)
    k = step(start, start + 0.05, x)[:, None]
    round_ = np.stack([c[:, 0], ay + dy / r * want, az + dz / r * want], 1)
    return (c + nor * ease) * (1 - k) + round_ * k


def tube(rings, close=False):
    """Skin over a list of rings of points."""
    n = len(rings[0])
    v = [p for r in rings for p in r]
    f = [(i * n + j, i * n + (j + 1) % n, (i + 1) * n + (j + 1) % n, (i + 1) * n + j) for i in range(len(rings) - 1) for j in range(n)]
    if close: f += [tuple(range(n - 1, -1, -1)), tuple(range((len(rings) - 1) * n, len(rings) * n))]
    return v, f


def on_front(tree, pts, lift, back=False):
    """Lay points (x, z) on the front of a piece of clothing."""
    o = []
    for x, z in pts:
        d = 1 if not back else -1
        h = tree.ray_cast(Vector((x, -d, z)), Vector((0, d, 0)))
        o.append(h[0] + h[1] * lift if h[0] else Vector((x, -0.1 * d, z)))
    return o


def patch(P, name, src, corners, mat, lift=0.002, n=(6, 8), line=0.0009):
    """A thin flat piece on the front: pocket, button strip, badge. corners: (x0, x1, z0, z1)."""
    x0, x1, z0, z1 = corners
    tree = BVHTree.FromPolygons([v.co for v in src.data.vertices], [tuple(p.vertices) for p in src.data.polygons])
    pts = [(mix(x0, x1, i / n[0]), mix(z0, z1, j / n[1])) for j in range(n[1] + 1) for i in range(n[0] + 1)]
    w = n[0] + 1
    f = [(j * w + i, j * w + i + 1, (j + 1) * w + i + 1, (j + 1) * w + i) for j in range(n[1]) for i in range(n[0])]
    if line:
        big = [(x + (line if i % w == n[0] else -line if i % w == 0 else 0), z + (line if i >= len(pts) - w else -line if i < w else 0)) for i, (x, z) in enumerate(pts)]
        P.mesh(name + " edge", on_front(tree, big, lift - 0.0011), f, [bpy.data.materials.get("ink") or toon("ink", INK, flat=True)], from_=src, line=0, out="front")
    return P.mesh(name, on_front(tree, pts, lift), f, [mat], from_=src, line=0, out="front")


def dots(P, name, src, spots, r, mat, lift=0.003, line=0.0007):
    tree = BVHTree.FromPolygons([v.co for v in src.data.vertices], [tuple(p.vertices) for p in src.data.polygons])
    v, f = [], []
    for x, z in spots:
        c = on_front(tree, [(x, z)], lift)[0]
        b = len(v)
        v += [c + Vector((r * math.cos(a), 0, r * math.sin(a))) for a in np.linspace(0, 2 * math.pi, 12, endpoint=False)] + [c + Vector((0, -0.0012, 0))]
        f += [(b + i, b + (i + 1) % 12, b + 12) for i in range(12)]
    return P.mesh(name, v, f, [mat], from_=src, line=line, out="front")


def open_front(o, points):
    """Cut an opening in the front with clean edges. points: (z, half width), from low to high."""
    bm = bmesh.new()
    bm.from_mesh(o.data)
    for (za, a), (zb, b) in zip(points, points[1:]):
        for s in (1, -1):
            near = [q for q in bm.faces if q.calc_center_median().y < 0 and za - 0.03 < q.calc_center_median().z < zb + 0.03 and abs(q.calc_center_median().x) < max(a, b) + 0.04]
            geom = list({e for q in near for e in q.edges} | {v for q in near for v in q.verts}) + near
            bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-5, plane_co=(s * a, 0, za), plane_no=(s * (zb - za), 0, -(b - a)))
    zs, ws = zip(*points)
    gone = [q for q in bm.faces if q.calc_center_median().y < 0 and zs[0] - (0.0 if ws[0] < 0.004 else 9) < q.calc_center_median().z and abs(q.calc_center_median().x) < float(np.interp(q.calc_center_median().z, zs, ws)) - 1e-5]
    bmesh.ops.delete(bm, geom=gone, context="FACES")
    bm.to_mesh(o.data)
    bm.free()


def calm(o, times=2, k=0.4):
    """Take the sharp little errors out of cloth, keep the folds."""
    bm = bmesh.new()
    bm.from_mesh(o.data)
    for _ in range(times): bmesh.ops.smooth_vert(bm, verts=[v for v in bm.verts if not v.is_boundary], factor=k, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.to_mesh(o.data)
    bm.free()


# ---------- hair ----------
class Scalp:
    def __init__(self, P, centre):
        self.c, self.least, self.most = Vector(centre), 0.080, 0.125
        v, f = [], []
        for o in (P.body, P.face):
            b = len(v)
            v += [x.co.copy() for x in o.data.vertices]
            ok = [n for n, m in enumerate(P.kinds[o]) if "SKIN" in m or "HairBack" in m]
            f += [tuple(i + b for i in p.vertices) for p in o.data.polygons if p.material_index in ok and abs(p.center.x) < 0.0925]
        self.tree = BVHTree.FromPolygons(v, f)

    def at(self, d, lift=0.0):
        d = d.normalized()
        far, p = 0, self.c.copy()
        for _ in range(5):
            h = self.tree.ray_cast(p, d)
            if h[0] is None: break
            far, p = (h[0] - self.c).length, h[0] + d * 1e-4
        return self.c + d * (min(max(far, self.least), self.most) + lift)


def lock(pts, scalp, width, thick, v, f):
    """One lock of hair: flat, wide in the middle, pointed at the end."""
    b, n, K = len(v), len(pts), 6
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)]).normalized()
        out = (p - scalp.c).normalized()
        side = t.cross(out).normalized()
        out = side.cross(t).normalized()
        s = i / (n - 1)
        k = (0.22 + 0.78 * min(1, s / 0.38) ** 0.8) * (1 - max(0, (s - 0.45) / 0.55) ** 1.8) + 0.02
        for a in range(K):
            q = 2 * math.pi * a / K
            v.append(p + side * math.cos(q) * width * k / 2 + out * math.sin(q) * thick * k / 2)
    for i in range(n - 1):
        for a in range(K): f.append((b + i * K + a, b + i * K + (a + 1) % K, b + (i + 1) * K + (a + 1) % K, b + (i + 1) * K + a))
    f += [tuple(b + a for a in range(K - 1, -1, -1)), tuple(b + (n - 1) * K + a for a in range(K))]


def comb(o, S, own=0.28):
    """Shade the hair as one mass: every lock takes most of its light direction from the head."""
    o.data.normals_split_custom_set_from_vertices([((v.co - S.c).normalized() * (1 - own) + v.normal * own).normalized() for v in o.data.vertices])


def roots(P, count, seed):
    """Spread hair roots evenly over the painted hair cap."""
    rnd, me = random.Random(seed), P.body.data
    cap = [p for p in me.polygons if p.material_index == P.slot(P.body, "HairBack")]
    area = [p.area for p in cap]
    out = []
    while len(out) < count:
        best = None
        for _ in range(8):
            p = rnd.choices(cap, area)[0]
            a, b = sorted((rnd.random(), rnd.random()))
            q = [me.vertices[i].co for i in p.vertices[:3]]
            c = q[0] * a + q[1] * (b - a) + q[2] * (1 - b)
            d = min(((c - o).length for o in out), default=1)
            if best is None or d > best[0]: best = (d, c)
        out.append(best[1])
    return out, rnd


# ---------- the two of them ----------
def paint_skin(P, skin, base, marks, parts):
    f, i = P.face, P.slot(P.face, "Face_00_SKIN")
    a = tint(pixels(P.img("Face_00")), base, skin, 1.15)
    pos, hit = places(f, i, a.shape[0])
    for m in marks: stroke(a, pos, hit, *m[0], **m[1])
    if "beard" in parts:
        X, Y, Z = pos[..., 0], pos[..., 1], pos[..., 2]
        z0, zl, much = (*parts["beard"], 0.20)[:3]
        k = step(z0 + 0.012, z0 - 0.012, Z + 0.10 * np.abs(X) ** 1.2 * -1 + 0.0) * hit * (Y < 0.0)
        lips = np.exp(-(((X) / 0.020) ** 2 + ((Z - zl) / 0.006) ** 2) ** 1.5)
        k = k * (1 - lips) * much
        a[..., :3] = a[..., :3] * (1 - k[..., None]) + srgb("#5b4238") * k[..., None]
    P.face.data.materials[i] = toon(f"{P.name} face", image=picture(f"{P.name} face", a), shade=(0.78, 0.66, 0.64), edge=0.20, soft=0.05)
    b = tint(pixels(P.img("Body_00")), base, skin, 1.0)
    P.body.data.materials[P.slot(P.body, "SKIN")] = toon(f"{P.name} skin", image=picture(f"{P.name} skin", b), shade=(0.72, 0.58, 0.58), edge=0.34, soft=0.10)
    # brown eyes, dark brows and lashes
    e = pixels(P.img("EyeIris"))
    g = e[..., :3].mean(-1, keepdims=True)
    e = np.concatenate([np.clip(srgb(parts["eyes"]) * (0.25 + 1.9 * g), 0, 1), e[..., 3:]], -1)
    F = P.face.data.materials
    F[P.slot(P.face, "EyeIris")] = toon(f"{P.name} iris", image=picture(f"{P.name} iris", e), alpha=True, flat=True)
    w = pixels(P.img("EyeWhite")).copy()
    w[..., :3] = w[..., :3] * 0.94
    F[P.slot(P.face, "EyeWhite")] = toon(f"{P.name} eye white", image=picture(f"{P.name} eye white", w), alpha=True, flat=True)
    F[P.slot(P.face, "EyeHighlight")] = toon(f"{P.name} glint", image=P.img("EyeHighlight"), alpha=True, flat=True)
    F[P.slot(P.face, "EyeExtra")] = toon(f"{P.name} eye extra", image=P.img("EyeExtra"), alpha=True, flat=True)
    F[P.slot(P.face, "FaceMouth")] = toon(f"{P.name} mouth", image=P.img("FaceMouth"), alpha=True, flat=True)
    for part, colour in (("FaceBrow", parts["brow"]), ("FaceEyelash", "#1d1413"), ("FaceEyeline", "#241614")):
        x = pixels(P.img(part)).copy()
        x[..., :3] = srgb(colour)
        if part == "FaceBrow": x[..., 3] = np.clip(x[..., 3] * 1.6, 0, 1)
        F[P.slot(P.face, part)] = toon(f"{P.name} {part}", image=picture(f"{P.name} {part}", x), alpha=True, flat=True)


def hair_cap(P, colour, grey=None):
    a = pixels(P.img("HairBack"))
    g = a[..., :3].mean(-1, keepdims=True)
    b = np.concatenate([np.clip(srgb(colour) * (0.55 + 1.3 * g), 0, 1), a[..., 3:]], -1)
    P.body.data.materials[P.slot(P.body, "HairBack")] = toon(f"{P.name} hair cap", image=picture(f"{P.name} hair cap", b), alpha=True, edge=0.3)


def shoes(P, colour):
    a = pixels(P.img("Shoes"))
    g = a[..., :3].mean(-1, keepdims=True)
    b = np.concatenate([np.clip(srgb(colour) * (0.6 + 2.2 * g), 0, 1), np.ones_like(g)], -1)
    P.body.data.materials[P.slot(P.body, "Shoes")] = toon(f"{P.name} shoes", image=picture(f"{P.name} shoes", b))


def short_lashes(P, out, keep=0.25, thin=0.6):
    """Pull the outer tips of the lashes in, for every expression."""
    for part in ("FaceEyelash", "FaceEyeline"):
        i = P.slot(P.face, part)
        vs = list({v for p in P.face.data.polygons if p.material_index == i for v in p.vertices})
        for b in P.face.data.shape_keys.key_blocks:
            for s in (1, -1):
                w = [v for v in vs if b.data[v].co.x * s > 0]
                if not w: continue
                edge = [b.data[v].co.z for v in w if abs(b.data[v].co.x) > out - 0.006]
                zm = sum(edge) / len(edge) if edge else 0
                for v in w:
                    co = b.data[v].co
                    over = abs(co.x) - out
                    if over > 0: co.x, co.z = s * (out + over * keep), zm + (co.z - zm) * thin
    P.face.data.vertices.foreach_set("co", np.array([d.co for d in P.face.data.shape_keys.key_blocks[0].data], np.float32).ravel())


def outline_skin(P):
    """No line inside the eyes and the mouth, a finer one on the face."""
    for o, thick in ((P.body, 0.0013), (P.face, 0.0011)):
        g = o.vertex_groups.new(name="line")
        ok = {n for n, m in enumerate(o.data.materials) if m and not any(k in m.name for k in ("iris", "eye", "glint", "mouth", "FaceBrow", "FaceEye", "cap"))}
        g.add(list({v for p in o.data.polygons if p.material_index in ok for v in p.vertices}), 1, "REPLACE")
        ink_line(o, thick, "line")


def eye_warp(c, centre, size, reach):
    """Make the eyes smaller (older faces have smaller eyes): size = how much of the width and the height stays."""
    for s in (1, -1):
        d = np.stack([c[:, 0] - centre[0] * s, c[:, 2] - centre[1]], 1)
        k = np.exp(-((d[:, 0] / reach) ** 2 + (d[:, 1] / (reach * 0.85)) ** 2) ** 1.6) * (c[:, 1] < -0.02)
        c[:, 0] -= d[:, 0] * (1 - size[0]) * k
        c[:, 2] -= d[:, 1] * (1 - size[1]) * k
    return c


def bump(c, at, reach, push):
    d2 = ((c[:, 0] - at[0]) / reach[0]) ** 2 + ((c[:, 2] - at[1]) / reach[1]) ** 2
    c += np.outer(np.exp(-d2) * (c[:, 1] < -0.04), push)
    return c


def trousers(P, o):
    c, n = coords(o), normals(o)
    h, kn, ft = P.bones["L_UpperLeg"], P.bones["L_LowerLeg"], P.bones["L_Foot"]
    s = np.where(c[:, 0] >= 0, 1, -1)
    Z = [ft.z, kn.z, h.z]
    ax, ay = np.interp(c[:, 2], Z, [ft.x + 0.004, kn.x, h.x]) * s, np.interp(c[:, 2], Z, [ft.y, kn.y, h.y])
    dx, dy = c[:, 0] - ax, c[:, 1] - ay
    r = np.hypot(dx, dy) + 1e-6
    a = np.arctan2(dx * s, -dy)
    want = np.maximum(r + 0.007, np.interp(c[:, 2], [0.05, 0.12, 0.30, 0.52, 0.72], [0.053, 0.050, 0.055, 0.061, 0.072]))
    want *= 1 - 0.17 * np.clip(-dx * s / r, 0, 1)  # slimmer on the inner side, so the legs part naturally
    want += (1 - np.clip(-1.6 * dx * s / r, 0, 1)) * (0.0025 * np.exp(-((c[:, 2] - kn.z) / 0.05) ** 2) * np.sin(c[:, 2] * 2 * math.pi / 0.024 + 1.5 * np.sin(a)) + 0.003 * np.exp(-((c[:, 2] - 0.10) / 0.035) ** 2) * np.sin(c[:, 2] * 2 * math.pi / 0.026 + 1.5 * np.sin(a + 1)))
    k = step(0.80, 0.68, c[:, 2])[:, None]
    leg = np.stack([ax + dx / r * want, ay + dy / r * want, c[:, 2]], 1)
    leg[:, 0] = np.where(leg[:, 0] * s < 0.0025, 0.0025 * s, leg[:, 0])
    put(o, (c + n * 0.007) * (1 - k) + leg * k)
