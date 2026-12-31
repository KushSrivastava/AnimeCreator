"""What all templates share. This runs inside Blender's own Python and knows nothing about the app.

Places are given in pixels of the art: x to the right, y down. Depth 0 is the main plane, 1 is twice as far away.
A picture at any depth is enlarged so that it looks exactly like the source while the camera stands at its first key.

Nothing here uses keyframes. A template adds *channels*: a function that gives numbers for a time, and a function that
puts those numbers into the scene. Two frames with equal numbers are equal pictures, so they are drawn only once.
"""
import math

import bpy
import numpy as np

FOV = math.radians(38)
UNIT = 1000.0                       # pixels of art in one Blender unit
MARGIN = 0.12                       # plates go on, mirrored, this far beyond their edge


def ease(kind: str, t: float) -> float:
    t = min(1.0, max(0.0, t))
    if kind == "linear":
        return t
    if kind == "hold":
        return 1.0 if t >= 1 else 0.0
    if kind == "in":
        return t ** 3
    if kind == "out":
        return 1 - (1 - t) ** 3
    return t * t * (3 - 2 * t)


def between(keys: list, t: float, fields: tuple) -> tuple:
    """Values of `fields` at time t. Each key says how it is reached (`ease`)."""
    after = next((i for i, key in enumerate(keys) if key["t"] > t), len(keys))
    if after == 0:
        return tuple(float(keys[0][f]) for f in fields)
    a, b = keys[after - 1], keys[min(after, len(keys) - 1)]
    part = ease(b.get("ease", "in_out"), (t - a["t"]) / (b["t"] - a["t"])) if b is not a else 0.0
    return tuple(a[f] + (b[f] - a[f]) * part for f in fields)


def noise(seed: int, t: float, size: int = 1) -> np.ndarray:
    """Smooth, repeatable wandering between -1 and 1."""
    rng = np.random.default_rng(seed)
    speed, phase = rng.uniform(0.6, 1.7, (3, size)), rng.uniform(0, 2 * math.pi, (3, size))
    return np.sin(speed * t * 2 * math.pi + phase).mean(axis=0)


class Common:
    def __init__(self, scene, job: dict):
        self.scene, self.job = scene, job
        self.fps, self.frames, self.cadence = job["fps"], job["frames"], job["cadence"]
        self.aspect = job["width"] / job["height"]
        self.art_w, self.art_h = job["art"]
        self.params, self.seed = job["params"], job["seed"]
        self.keys = sorted(job["camera"], key=lambda key: key["t"])
        self.channels, self.layer_objects, self.shakes = [], {}, []
        first = self._inside(*between(self.keys, 0, ("x", "y", "w", "roll")))
        self.rest_x, self.rest_y, self.rest_w = first[:3]
        self.rest_d = self.distance(self.rest_w)
        self._order = 0
        self.camera = self._camera()

    # ---- time

    def channel(self, values, apply, clock: str = "cast") -> None:
        """`values(t)` returns numbers, `apply(numbers)` changes the scene. The clock "cast" holds each drawing."""
        self.channels.append((values, apply, clock))

    def numbers(self, frame: int) -> list[tuple]:
        held = frame // self.cadence * self.cadence
        return [tuple(round(float(v), 6) for v in np.ravel(values((held if clock == "cast" else frame) / self.fps)))
                for values, _, clock in self.channels]

    def show(self, numbers: list[tuple]) -> None:
        for (_, apply, _), values in zip(self.channels, numbers):
            apply(values)

    # ---- space

    def distance(self, w: float) -> float:
        return w / UNIT / 2 / math.tan(FOV / 2)

    def place(self, x, y, depth=0.0):
        """World position of a point of the art at a depth. Works for numbers and for numpy arrays."""
        far = 1 + depth
        return ((self.rest_x + (x - self.rest_x) * far) / UNIT, -(self.rest_y + (y - self.rest_y) * far) / UNIT, -depth * self.rest_d)

    def _inside(self, x, y, w, roll):
        """Keep the view on the art: first make it fit, then push it back from the edges. Checked for every plate."""
        turn = math.radians(abs(roll))
        wide = math.cos(turn) + math.sin(turn) / self.aspect        # a turned view needs more room
        high = math.cos(turn) / self.aspect + math.sin(turn)
        w = min(w, self.art_w / wide, self.art_h / high)
        half_w, half_h = w * wide / 2, w * high / 2
        return min(max(x, half_w), self.art_w - half_w), min(max(y, half_h), self.art_h - half_h), w, roll

    def view(self, t: float) -> tuple:
        x, y, w, roll = self._inside(*between(self.keys, t, ("x", "y", "w", "roll")))
        for depth in {round(layer["depth"], 4) for layer in self.job["layers"] if layer["role"] == "plate"}:
            far = 1 + depth                                         # what the camera sees of a plate that lies further back
            half = (w + depth * self.rest_w) / 2
            for size, rest, at, span in ((self.art_w, self.rest_x, "x", half), (self.art_h, self.rest_y, "y", half / self.aspect)):
                low, high = rest - rest * far + span, rest + (size - rest) * far - span
                if at == "x":
                    x = min(max(x, low), high) if low <= high else (low + high) / 2
                else:
                    y = min(max(y, low), high) if low <= high else (low + high) / 2
        return x, y, w, roll

    def _camera(self):
        data = bpy.data.cameras.new("camera")
        data.sensor_fit, data.angle, data.clip_start, data.clip_end = "HORIZONTAL", FOV, 0.001, 1000
        camera = bpy.data.objects.new("camera", data)
        self.scene.collection.objects.link(camera)
        self.scene.camera = camera

        def values(t):
            x, y, w, roll = self.view(t)
            for shake in self.shakes:
                dx, dy, turn = shake(t)
                x, y, roll = x + dx * w, y + dy * w, roll + turn
            return x, y, w, roll

        def apply(v):
            camera.location = (v[0] / UNIT, -v[1] / UNIT, self.distance(v[2]))
            camera.rotation_euler = (0, 0, math.radians(v[3]))

        self.channel(values, apply, "scene")
        return camera

    # ---- pictures and shapes

    def material(self, name: str, colour=None, png: str | None = None, alpha: float = 1.0, add: bool = False):
        """Light of its own, never lit by the scene. Returns the material; its nodes are named colour, alpha, picture."""
        material = bpy.data.materials.new(name)
        material.surface_render_method = "BLENDED"
        material.use_backface_culling = False
        tree = material.node_tree
        tree.nodes.clear()
        new, link = tree.nodes.new, tree.links.new
        out, glow, clear, strength = (new(kind) for kind in ("ShaderNodeOutputMaterial", "ShaderNodeEmission",
                                                             "ShaderNodeBsdfTransparent", "ShaderNodeMath"))
        glow.name, strength.name, strength.operation = "colour", "alpha", "MULTIPLY"
        strength.inputs[0].default_value, strength.inputs[1].default_value = 1.0, alpha
        if png:
            picture = new("ShaderNodeTexImage")
            picture.name, picture.extension, picture.interpolation = "picture", "MIRROR", "Linear"
            picture.image = bpy.data.images.load(png, check_existing=True)
            link(picture.outputs["Color"], glow.inputs["Color"])
            link(picture.outputs["Alpha"], strength.inputs[0])
        else:
            glow.inputs["Color"].default_value = (*linear(colour), 1)
        if add:                                                     # light is added to what lies behind
            joined = new("ShaderNodeAddShader")
            link(strength.outputs[0], glow.inputs["Strength"])
            link(clear.outputs[0], joined.inputs[0])
            link(glow.outputs[0], joined.inputs[1])
        else:
            joined = new("ShaderNodeMixShader")
            link(strength.outputs[0], joined.inputs[0])
            link(clear.outputs[0], joined.inputs[1])
            link(glow.outputs[0], joined.inputs[2])
        link(joined.outputs[0], out.inputs["Surface"])
        return material

    def mesh(self, name: str, points: np.ndarray, faces: np.ndarray, material, uv: np.ndarray | None = None, depth: float = 0.0,
             parent=None):
        """An object whose points are already in world units. Its origin sits at its depth, because Blender sorts by origin."""
        data = bpy.data.meshes.new(name)
        self._order += 1
        z = (-depth * self.rest_d if parent is None else 0.0) + self._order * 1e-5 * self.rest_d
        points = np.asarray(points, np.float32).copy()
        points[:, 2] -= -depth * self.rest_d if parent is None else 0.0
        data.from_pydata(points.tolist(), [], np.asarray(faces).tolist())
        if uv is not None:
            layer, index = data.uv_layers.new(name="uv"), np.empty(len(data.loops), np.int32)
            data.loops.foreach_get("vertex_index", index)
            layer.uv.foreach_set("vector", np.asarray(uv, np.float32)[index].ravel())
        data.materials.append(material)
        thing = bpy.data.objects.new(name, data)
        thing.location.z, thing.parent = z, parent
        self.scene.collection.objects.link(thing)
        return thing

    def grid(self, box, columns: int, rows: int, margin: float = 0.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Points in pixels of the art, faces and picture positions for a picture that fills the box."""
        x0, y0, x1, y1 = box
        u, v = np.meshgrid(np.linspace(-margin, 1 + margin, columns + 1), np.linspace(-margin, 1 + margin, rows + 1))
        xy = np.stack([x0 + u.ravel() * (x1 - x0), y0 + v.ravel() * (y1 - y0)], 1)
        corner = (np.arange(rows)[:, None] * (columns + 1) + np.arange(columns)).ravel()
        faces = np.stack([corner, corner + 1, corner + columns + 2, corner + columns + 1], 1)
        return xy, faces, np.stack([u.ravel(), 1 - v.ravel()], 1)

    def picture(self, layer: dict, depths: np.ndarray | None = None, columns: int = 1, rows: int = 1):
        """Put a layer into the scene. `depths` bends it: one depth for each grid point."""
        margin = MARGIN if layer["role"] == "plate" else 0.0
        xy, faces, uv = self.grid(layer["box"], columns, rows, margin)
        depth = layer["depth"] if depths is None else depths
        x, y, z = self.place(xy[:, 0], xy[:, 1], depth)
        points = np.stack([x, y, np.broadcast_to(z, x.shape)], 1)
        thing = self.mesh(layer["id"], points, faces, self.material(layer["id"], png=layer["png"]), uv, layer["depth"])
        self.layer_objects[layer["id"]] = thing
        return thing


def linear(colour) -> tuple:
    """A #rrggbb colour, or three numbers from 0 to 255, as the linear light that Blender wants."""
    if isinstance(colour, str):
        colour = [int(colour.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (v / 255 for v in colour))


def pixels(png: str) -> np.ndarray:
    """A picture as rows from top to bottom, values 0 to 1, without any colour conversion."""
    image = bpy.data.images.load(png)
    image.colorspace_settings.name = "Non-Color"
    data = np.empty(image.size[0] * image.size[1] * image.channels, np.float32)
    image.pixels.foreach_get(data)
    data = data.reshape(image.size[1], image.size[0], image.channels)[::-1]
    bpy.data.images.remove(image)
    return data
