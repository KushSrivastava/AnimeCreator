"""What all templates share. This runs inside Blender's own Python and knows nothing about the app.

Places are given in pixels of the art: x to the right, y down. Depth 0 is the main plane, 1 is twice as far away.
A picture at any depth is enlarged so that it looks exactly like the source while the camera is at rest: at its first key,
or at params["rest"] = {x, y, w}.

Nothing here uses keyframes. A template adds *channels*: a function that gives numbers for a time, and a function that
puts those numbers into the scene. Two frames with equal numbers are equal pictures, so they are drawn only once.
"""
import math

import bpy
import numpy as np

FOV = math.radians(38)
UNIT = 1000.0                       # pixels of art in one Blender unit
MARGIN = 0.12                       # plates go on, mirrored, this far beyond their edge
CUT = 0.06                          # and so do other layers where the panel cuts them off, by this part of the panel's width: a shake looks past the edge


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
        self.channels, self.layer_objects, self.shakes, self.ends = [], {}, [], []
        rest = {"roll": 0.0, **self.params["rest"]} if "rest" in self.params else None      # where the layers fit together
        first = self._inside(*(rest[f] for f in ("x", "y", "w", "roll")) if rest else between(self.keys, 0, ("x", "y", "w", "roll")))
        self.rest_x, self.rest_y, self.rest_w = first[:3]
        self.rest_d = self.distance(self.rest_w)
        bent = self.params["depth_map"] if job["template"] == "depth_plate" else {"layer": None}
        self.ends = [(min(layer["depth"], bent["near"]) if layer["id"] == bent["layer"] else layer["depth"], self._cut_sides(layer))
                     for layer in job["layers"]]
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
        """Keep the view on the art: first make it fit, then push it back from the edges."""
        wide, high = self._room(roll)
        w = min(w, self.art_w / wide, self.art_h / high)
        for depth, (left, top, right, bottom) in self.ends:         # going back, a near layer gets small faster than the rest
            if left and right:
                w = min(w, self.art_w * (1 + depth) / wide - depth * self.rest_w)
            if top and bottom:
                w = min(w, self.art_h * (1 + depth) / high - depth * self.rest_w)
        half_w, half_h = w * wide / 2, w * high / 2
        return min(max(x, half_w), self.art_w - half_w), min(max(y, half_h), self.art_h - half_h), w, roll

    def _room(self, roll: float) -> tuple[float, float]:
        """How wide and how high a view of width 1 is. A turned view needs more room."""
        turn = math.radians(abs(roll))
        return math.cos(turn) + math.sin(turn) / self.aspect, math.cos(turn) / self.aspect + math.sin(turn)

    def rim(self, layer: dict) -> tuple:
        """How far a picture goes on, mirrored, past its box: left, top, right, bottom, in pixels of the art."""
        x0, y0, x1, y1 = layer["box"]
        if layer["role"] == "plate":
            return MARGIN * (x1 - x0), MARGIN * (y1 - y0), MARGIN * (x1 - x0), MARGIN * (y1 - y0)
        return tuple(CUT * self.art_w * cut for cut in self._cut_sides(layer))

    def _cut_sides(self, layer: dict) -> tuple:
        """Where this layer ends with the art: left, top, right, bottom. The camera must not look past such an end."""
        x0, y0, x1, y1 = layer["box"]
        return x0 < 2, y0 < 2, x1 > self.art_w - 2, y1 > self.art_h - 2

    def view(self, t: float) -> tuple:
        x, y, w, roll = self._inside(*between(self.keys, t, ("x", "y", "w", "roll")))
        place, (wide, tall) = [x, y], self._room(roll)
        for depth, sides in self.ends:
            half = (w + depth * self.rest_w) / 2                    # what the camera sees at this depth
            for axis, (size, rest, span) in enumerate(((self.art_w, self.rest_x, half * wide), (self.art_h, self.rest_y, half * tall))):
                low = rest - rest * (1 + depth) + span if sides[axis] else -math.inf
                high = rest + (size - rest) * (1 + depth) - span if sides[axis + 2] else math.inf
                place[axis] = min(max(place[axis], low), high) if low <= high else (low + high) / 2
        return *place, w, roll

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

    def material(self, name: str, image=None, colour="#ffffff", alpha: float = 1.0, tinted: bool = False, add: bool = False):
        """Light of its own, never lit by the scene. `tinted` takes colour and alpha of each point as well.

        Nodes to change later: "alpha" (second input), and for pictures "look" and "edge": 0 is the picture, 1 is two flat colours.
        """
        material = bpy.data.materials.new(name)
        material.surface_render_method = "BLENDED"
        material.use_backface_culling = False
        tree = material.node_tree
        tree.nodes.clear()
        new, link = tree.nodes.new, tree.links.new

        def times(a, b, name=""):
            node = new("ShaderNodeMath")
            node.operation, node.name = "MULTIPLY", name or "times"
            for slot, value in zip(node.inputs, (a, b)):
                link(value, slot) if hasattr(value, "is_output") else setattr(slot, "default_value", value)
            return node.outputs[0]

        def mix(kind, factor, a, b, name):
            node = new("ShaderNodeMix")
            node.data_type, node.blend_type, node.name = "RGBA", kind, name
            for slot, value in zip((node.inputs[0], node.inputs[6], node.inputs[7]), (factor, a, b)):
                link(value, slot) if hasattr(value, "is_output") else setattr(slot, "default_value", value)
            return node.outputs[2]

        light, cover = (*linear(colour), 1.0), 1.0
        if image:
            picture = new("ShaderNodeTexImage")
            picture.image, picture.extension, picture.interpolation = image, "MIRROR", "Linear"
            light, cover = picture.outputs["Color"], picture.outputs["Alpha"]
            if not tinted:
                grey, flat = new("ShaderNodeRGBToBW"), new("ShaderNodeValToRGB")
                flat.name, flat.color_ramp.interpolation = "flat", "CONSTANT"
                link(light, grey.inputs[0])
                link(grey.outputs[0], flat.inputs[0])
                light = mix("MIX", 0.0, light, flat.outputs[0], "look")
                hard, edge = new("ShaderNodeMath"), new("ShaderNodeMix")            # two flat colours: a pixel is there or it is not
                hard.operation, hard.inputs[1].default_value = "GREATER_THAN", 0.9
                link(cover, hard.inputs[0])
                edge.name, edge.inputs[0].default_value = "edge", 0.0
                link(cover, edge.inputs[2])
                link(hard.outputs[0], edge.inputs[3])
                cover = edge.outputs[0]
        if tinted:
            tint = new("ShaderNodeAttribute")
            tint.attribute_name = "tint"
            light, cover = mix("MULTIPLY", 1.0, light, tint.outputs["Color"], "tint"), times(cover, tint.outputs["Alpha"])
        cover = times(cover, alpha, "alpha")

        glow, clear, out = new("ShaderNodeEmission"), new("ShaderNodeBsdfTransparent"), new("ShaderNodeOutputMaterial")
        link(light, glow.inputs["Color"]) if hasattr(light, "is_output") else setattr(glow.inputs["Color"], "default_value", light)
        joined = new("ShaderNodeAddShader" if add else "ShaderNodeMixShader")
        link(cover, glow.inputs["Strength"] if add else joined.inputs[0])
        first = 0 if add else 1
        link(clear.outputs[0], joined.inputs[first])
        link(glow.outputs[0], joined.inputs[first + 1])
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
        thing.location.z, thing.parent, thing["depth"] = z, parent, depth
        self.scene.collection.objects.link(thing)
        return thing

    def reshape(self, thing, places: np.ndarray) -> None:
        """Give the points of an object new places, in pixels of the art."""
        x, y, _ = self.place(places[:, 0], places[:, 1], thing["depth"])
        points = np.zeros((len(places), 3), np.float32)
        points[:, 0], points[:, 1] = x, y
        thing.data.vertices.foreach_set("co", points.ravel())
        thing.data.update()

    def grid(self, box, columns: int, rows: int, rim: tuple = (0, 0, 0, 0)) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Points in pixels of the art, faces and picture positions for a picture that fills the box and goes on for `rim`."""
        x0, y0, x1, y1 = box
        x, y = np.meshgrid(np.linspace(x0 - rim[0], x1 + rim[2], columns + 1), np.linspace(y0 - rim[1], y1 + rim[3], rows + 1))
        xy, u, v = np.stack([x.ravel(), y.ravel()], 1), (x - x0) / (x1 - x0), (y - y0) / (y1 - y0)
        corner = (np.arange(rows)[:, None] * (columns + 1) + np.arange(columns)).ravel()
        faces = np.stack([corner, corner + 1, corner + columns + 2, corner + columns + 1], 1)
        return xy, faces, np.stack([u.ravel(), 1 - v.ravel()], 1)

    def picture(self, layer: dict, depths: np.ndarray | None = None, columns: int = 1, rows: int = 1):
        """Put a layer into the scene. `depths` bends it: one depth for each grid point."""
        xy, faces, uv = self.grid(layer["box"], columns, rows, self.rim(layer))
        depth = layer["depth"] if depths is None else depths
        x, y, z = self.place(xy[:, 0], xy[:, 1], depth)
        points = np.stack([x, y, np.broadcast_to(z, x.shape)], 1)
        thing = self.mesh(layer["id"], points, faces, self.material(layer["id"], load(layer["png"])), uv, layer["depth"])
        self.layer_objects[layer["id"]] = thing
        return thing

    # ---- many small things in one mesh: rain, lines, sparks

    def sprites(self, name: str, image, count: int, depth: float = 0.0, on_screen: bool = False, add: bool = False):
        """`count` small pictures. Returns `put(places, sizes, angles, colours, depths)`.

        In the scene: places and half sizes in pixels of the art. On the screen: 0 to 1 across the picture, and sizes in its widths.
        """
        count = max(1, int(count))
        faces = np.arange(count * 4).reshape(-1, 4)
        uv = np.tile([(0, 0), (1, 0), (1, 1), (0, 1)], (count, 1))
        thing = self.mesh(name, np.zeros((count * 4, 3)), faces, self.material(name, image, tinted=True, add=add), uv, depth,
                          self.camera if on_screen else None)
        tint = thing.data.attributes.new("tint", "FLOAT_COLOR", "POINT")
        near = 0.02 * self.rest_d
        if on_screen:
            thing.location.z -= near
        thing.hide_render = True

        def put(places, sizes, angles=0.0, colours=(1, 1, 1, 1), depths=None):
            turn = np.broadcast_to(np.asarray(angles, float), (count,))[:, None]
            wanted = np.broadcast_to(np.asarray(sizes, float), (count, 2))
            colours = np.array(np.broadcast_to(colours, (count, 4)), float)
            # Thinner than a pixel would flicker. Such a stroke gets one pixel's width and is paler instead.
            half = np.maximum(wanted, 0.9 / self.job["width"] * (1.0 if on_screen else self.rest_w))
            colours[:, 3] *= (wanted / half).prod(axis=1)
            x, y = half[:, :1] * [-1, 1, 1, -1], half[:, 1:] * [1, 1, -1, -1]
            offset_x, offset_y = x * np.cos(turn) - y * np.sin(turn), x * np.sin(turn) + y * np.cos(turn)
            points = np.zeros((count, 4, 3))
            if on_screen:
                wide = 2 * near * math.tan(FOV / 2)
                points[..., 0] = (places[:, :1] - 0.5 + offset_x) * wide
                points[..., 1] = -((places[:, 1:] - 0.5) / self.aspect + offset_y) * wide
            else:
                deep = np.broadcast_to(depth if depths is None else depths, (count,))[:, None]
                middle_x, middle_y, z = self.place(places[:, :1], places[:, 1:], deep)
                points[..., 0], points[..., 1] = middle_x + offset_x / UNIT, middle_y - offset_y / UNIT
                points[..., 2] = z + depth * self.rest_d
            thing.data.vertices.foreach_set("co", points.astype(np.float32).ravel())
            tint.data.foreach_set("color", np.repeat(colours, 4, 0).astype(np.float32).ravel())
            thing.data.update()

        return thing, put

    def window(self, effect: dict):
        """For an effect with `at` and `dur`: how far it is at time t (0 to 1), or None while it is off."""
        start = round(effect["at"] * self.fps)
        length = max(1, round(effect["dur"] * self.fps))

        def part(t):
            frame = round(t * self.fps) - start
            return frame / length if 0 <= frame < length else None
        return part

    def on_twos(self, t: float, steps: int = 2) -> float:
        return round(t * self.fps) // steps * steps / self.fps


_loaded: dict = {}


def load(png: str):
    return bpy.data.images.load(png, check_existing=True)


def generated(name: str, make):
    """A small picture made by code: `make(u, v)` gives its alpha, with u and v from 0 to 1. Its colour is white."""
    if name not in _loaded:
        u, v = np.meshgrid((np.arange(128) + 0.5) / 128, (np.arange(128) + 0.5) / 128)
        data = np.ones((128, 128, 4), np.float32)
        data[..., 3] = np.clip(make(u, v), 0, 1)
        image = bpy.data.images.new(name, 128, 128, alpha=True)
        image.pixels.foreach_set(data.ravel())
        image.pack()
        _loaded[name] = image
    return _loaded[name]


def soft(low: float, high: float, x):
    t = np.clip((np.asarray(x, float) - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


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
