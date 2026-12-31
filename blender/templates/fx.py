"""Impact: speed lines, impact frames, flashes and shake. Every stroke is a small mesh with a soft edge.

Each effect is {"type", "at", "dur", ...}. It is drawn from the frame at `at` for `dur` seconds and never outside that time.
"""
import numpy as np

from common import generated, linear, soft

DARK, LIGHT = "#0b0b12", "#ffffff"


def build(scene, job, common) -> None:
    makers = {"speed_lines": speed_lines, "impact": impact, "flash": flash, "shake": shake}
    for number, effect in enumerate(job["params"].get("fx", [])):
        if effect["type"] in makers:
            makers[effect["type"]](common, effect, effect.get("seed", common.seed * 1000 + number), f"{effect['type']} {number}")


def spike(u, v):
    """Broad on the left, a point on the right."""
    half = 0.5 * (1 - u) + 0.004
    return soft(0, 0.12, half - np.abs(v - 0.5)) * soft(0, 0.03, u)


def streak(u, v):
    return soft(0, 0.35, u) * soft(0, 0.35, 1 - u) * soft(0, 0.5, 0.5 - np.abs(v - 0.5))


def radial(common, name: str, seed: int, count: int, colour: str, alpha: float, gap: float, focus: tuple):
    """Lines that point at a place in the art. Returns `draw(drawing, x, y)` with the place on the screen."""
    thing, put = common.sprites(name, generated("spike", spike), count, on_screen=True)
    tone = np.array([*linear(colour), alpha])

    def draw(drawing: int, x: float, y: float):
        rng = np.random.default_rng((seed, drawing))
        angle = (np.arange(count) + rng.uniform(-0.45, 0.45, count)) / count * 2 * np.pi
        inner = gap * rng.uniform(0.8, 1.5, count)
        outer = 1.25
        middle, half = (inner + outer) / 2, (outer - inner) / 2
        way = np.stack([np.cos(angle), np.sin(angle)], 1)
        places = np.stack([x + way[:, 0] * middle, y + way[:, 1] * middle * common.aspect], 1)
        put(places, np.stack([half, rng.uniform(0.004, 0.02, count)], 1), angle + np.pi, tone)
    return thing, draw


def on_screen(common, effect: dict, t: float) -> tuple[float, float]:
    x, y, w, _ = common.view(t)
    return (effect.get("x", x) - x) / w + 0.5, (effect.get("y", y) - y) / w * common.aspect + 0.5


def speed_lines(common, effect: dict, seed: int, name: str) -> None:
    part, colour, alpha = common.window(effect), effect.get("colour", LIGHT), effect.get("alpha", 0.85)
    count = effect.get("count", 70)
    if "angle" in effect:
        thing, put = common.sprites(name, generated("streak", streak), count, on_screen=True)
        turn, tone = np.radians(effect["angle"]), np.array([*linear(colour), alpha])

        def draw(drawing, x, y):
            rng = np.random.default_rng((seed, drawing))
            put(rng.uniform(-0.1, 1.1, (count, 2)), np.stack([rng.uniform(0.12, 0.5, count), rng.uniform(0.0008, 0.0035, count)], 1), turn, tone)
    else:
        thing, draw = radial(common, name, seed, count, colour, alpha, effect.get("gap", 0.3), (0.5, 0.5))

    def values(t):
        if part(t) is None:
            return 0, 0, 0, 0
        return 1, round(common.on_twos(t) * common.fps), *on_screen(common, effect, common.on_twos(t))

    def apply(v):
        thing.hide_render = not v[0]
        if v[0]:
            draw(int(v[1]), v[2], v[3])
    common.channel(values, apply, "scene")


def impact(common, effect: dict, seed: int, name: str) -> None:
    """One or two frames in two flat colours: the figures light, all else dark, lines bursting from the hit."""
    part = common.window(effect)
    dark, light = effect.get("dark", DARK), effect.get("light", LIGHT)
    thing, draw = radial(common, name, seed, effect.get("count", 46), light, 1.0, effect.get("gap", 0.22), (0.5, 0.5))
    roles = {layer["id"]: layer["role"] for layer in common.job["layers"]}

    def values(t):
        on = part(t) is not None
        return (1, round(t * common.fps), *on_screen(common, effect, t)) if on else (0, 0, 0, 0)

    def apply(v):
        thing.hide_render = not v[0]
        if v[0]:
            draw(int(v[1]), v[2], v[3])
        for key, layer in common.layer_objects.items():
            nodes = layer.data.materials[0].node_tree.nodes
            nodes["look"].inputs[0].default_value = nodes["edge"].inputs[0].default_value = v[0]
            ramp = nodes["flat"].color_ramp.elements
            ramp[0].position, ramp[1].position = 0.0, effect.get("level", 0.09)
            ramp[0].color = (*linear(dark), 1)
            ramp[1].color = (*linear(light if roles[key] == "cast" else dark), 1)
    common.channel(values, apply, "scene")


def cover(common, name: str, colour: str, image=None):
    """A sheet over the whole picture. Returns `show(alpha)`."""
    thing, put = common.sprites(name, image or generated("full", lambda u, v: np.ones_like(u)), 1, on_screen=True)

    def show(alpha: float):
        thing.hide_render = alpha <= 0
        if alpha > 0:
            put(np.array([[0.5, 0.5]]), (0.52, 0.52 / common.aspect), 0.0, (*linear(colour), alpha))
    return show


def flash(common, effect: dict, seed: int, name: str) -> None:
    part, show = common.window(effect), cover(common, name, effect.get("colour", LIGHT))
    strength = effect.get("strength", 0.9)

    def values(t):
        p = part(t)
        return (0.0 if p is None else strength * (1 - p),)
    common.channel(values, lambda v: show(v[0]), "scene")


def shake(common, effect: dict, seed: int, name: str) -> None:
    part, power = common.window(effect), effect.get("power", 1.0)

    def move(t):
        p = part(t)
        if p is None:
            return 0.0, 0.0, 0.0
        frame = round(t * common.fps)
        rng = np.random.default_rng((seed, frame))
        size = power * (1 - p) * (-1) ** frame
        return size * 0.008 * rng.uniform(0.6, 1), size * 0.008 * rng.uniform(-1, 1), size * 0.35 * rng.uniform(-1, 1)
    common.shakes.append(move)
