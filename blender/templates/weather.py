"""Rain, snow, embers, dust and smoke. Everything follows from the seed and the time, so a repeat is exactly the same.

    {"type": "snow", "at": 0, "dur": 4, "amount": 1.0, "wind": 0.1, "layer": "both" | "front" | "back", "fade": 0.0}
"""
import math

import numpy as np

from common import generated, linear, soft
from templates.fx import streak

# kind: how many, half size, speed in view widths a second (x, y), colour, alpha, adds light, on how many frames
KINDS = {
    "rain": dict(count=150, size=(0.030, 0.0009), speed=(0.12, 1.5), colour="#dfe9f5", alpha=0.42, add=False, steps=2),
    "snow": dict(count=120, size=(0.0032, 0.0032), speed=(0.02, 0.075), colour="#ffffff", alpha=0.9, add=False, steps=2),
    "embers": dict(count=70, size=(0.0028, 0.0028), speed=(0.03, -0.16), colour="#ff9a3c", alpha=1.0, add=True, steps=2),
    "dust": dict(count=60, size=(0.0022, 0.0022), speed=(0.008, -0.006), colour="#fff2cc", alpha=0.55, add=True, steps=2),
}


def dot(u, v):
    return soft(0, 0.5, 0.5 - np.hypot(u - 0.5, v - 0.5))


def puff(u, v):
    lumps = [(0.5, 0.5, 0.3), (0.34, 0.45, 0.19), (0.66, 0.42, 0.2), (0.45, 0.68, 0.2), (0.62, 0.64, 0.17), (0.4, 0.3, 0.15)]
    return np.max([soft(0, 0.12, r - np.hypot(u - x, v - y)) for x, y, r in lumps], axis=0)


def build(scene, job, common) -> None:
    for number, effect in enumerate(job["params"].get("fx", [])):
        seed, name = effect.get("seed", common.seed * 1000 + number), f"{effect['type']} {number}"
        if effect["type"] in KINDS:
            sides = {"both": (0.35, -0.3), "front": (-0.3,), "back": (0.35,)}[effect.get("layer", "both")]
            for depth in sides:
                fall(common, effect, seed, f"{name} {depth}", depth, len(sides))
        elif effect["type"] == "smoke":
            smoke(common, effect, seed, name)


def strength(common, effect: dict):
    """0 while off. With `fade`, it comes and goes over that many seconds."""
    part, fade = common.window(effect), effect.get("fade", 0.0)

    def now(t):
        p = part(t)
        if p is None:
            return 0.0
        if not fade:
            return 1.0
        gone = p * effect["dur"]
        return float(min(1, (gone + 1 / common.fps) / fade, (effect["dur"] - gone) / fade))
    return now


def fall(common, effect: dict, seed: int, name: str, depth: float, sides: int) -> None:
    kind = KINDS[effect["type"]]
    now, view = strength(common, effect), common.rest_w
    # the field covers all of the art with a rim, so the camera may go anywhere
    left, top = -0.15 * common.art_w, -0.15 * common.art_h
    wide, high = 1.3 * common.art_w, 1.3 * common.art_h
    count = int(min(1500, kind["count"] * effect.get("amount", 1.0) * wide * high / (view * view / common.aspect) / sides))
    thing, put = common.sprites(name, generated("streak", streak) if effect["type"] == "rain" else generated("dot", dot), count, depth, add=kind["add"])
    rng = np.random.default_rng((seed, round(depth * 100) + 100))
    start, scale, beat = rng.uniform(0, 1, (count, 2)), rng.uniform(0.55, 1.5, count), rng.uniform(0, 2 * math.pi, count)
    speed = np.array(kind["speed"]) * view * [1, effect.get("speed", 1.0)] + [effect.get("wind", 0.0) * view, 0]
    turn = math.atan2(speed[1], speed[0]) if effect["type"] == "rain" else 0.0
    colour = np.array(linear(effect.get("colour", kind["colour"])))
    size = np.array(kind["size"]) * view * effect.get("size", 1.0)

    def apply(v):
        alpha, t = v
        thing.hide_render = alpha <= 0
        if alpha <= 0:
            return
        x = left + (start[:, 0] * wide + speed[0] * scale * t) % wide
        y = top + (start[:, 1] * high + speed[1] * scale * t) % high
        light = np.full(count, kind["alpha"] * alpha)
        if effect["type"] != "rain":
            x += np.sin(t * 1.6 * scale + beat) * 0.012 * view
        if effect["type"] in ("embers", "dust"):
            light *= 0.55 + 0.45 * np.sin(t * 5 * scale + beat)
        put(np.stack([x, y], 1), size * scale[:, None], turn, np.column_stack([np.tile(colour, (count, 1)), light]))

    def values(t):
        held = common.on_twos(t, effect.get("steps", kind["steps"]))
        alpha = now(t)
        return (alpha, held - common.on_twos(effect["at"], 1)) if alpha else (0, 0)
    common.channel(values, apply, "scene")


def smoke(common, effect: dict, seed: int, name: str) -> None:
    """Puffs that rise from one place, grow and thin out."""
    now, count, depth = strength(common, {"fade": 0.2, **effect}), effect.get("count", 14), effect.get("depth", 0.02)
    thing, put = common.sprites(name, generated("puff", puff), count, depth)
    rng = np.random.default_rng(seed)
    start, turn, scale = rng.uniform(0, 1, count), rng.uniform(0, 6.3, count), rng.uniform(0.7, 1.3, count)
    size, life = effect.get("size", 0.05 * common.rest_w), effect.get("life", 2.4)
    way = np.array(effect.get("way", [0.25, -1.0])) * effect.get("rise", 0.16 * common.rest_w)
    colour = np.array(linear(effect.get("colour", "#e9e9ee")))

    def apply(v):
        alpha, t = v
        thing.hide_render = alpha <= 0
        if alpha <= 0:
            return
        age = (start + t / life) % 1
        drift = np.sin(turn + t * 1.3)[:, None] * [0.35 * size, 0] * age[:, None]
        places = np.array([effect["x"], effect["y"]]) + way * (age[:, None] ** 0.8) * scale[:, None] + drift
        grown = size * scale * (0.35 + 1.1 * age)
        light = effect.get("alpha", 0.5) * alpha * soft(0, 0.15, age) * (1 - soft(0.35, 1, age))
        put(places, np.stack([grown, grown], 1), turn + 0.5 * t, np.column_stack([np.tile(colour, (count, 1)), light]))

    def values(t):
        alpha = now(t)
        return (alpha, common.on_twos(t, effect.get("steps", 2)) - effect["at"]) if alpha else (0, 0)
    common.channel(values, apply, "scene")
