"""Glow, light rays, tint and vignette.

    {"type": "glow", "at", "dur", "x", "y", "r", "colour", "strength", "flicker", "depth", "fade"}
    {"type": "light_rays", "at", "dur", "x", "y", "angle", "spread", "length", "colour", "strength", "depth"}     angle 90 points down
    {"type": "tint", "at", "dur", "colour", "alpha", "fade"}       {"type": "vignette", "at", "dur", "alpha"}
"""
import numpy as np

from common import generated, linear, noise, soft
from templates.fx import cover
from templates.weather import strength


def build(scene, job, common) -> None:
    makers = {"glow": glow, "light_rays": light_rays, "tint": tint, "vignette": vignette}
    for number, effect in enumerate(job["params"].get("fx", [])):
        if effect["type"] in makers:
            makers[effect["type"]](common, effect, effect.get("seed", common.seed * 1000 + number), f"{effect['type']} {number}")


def halo(u, v):
    return np.clip(1 - 2 * np.hypot(u - 0.5, v - 0.5), 0, 1) ** 2.2


def beam(u, v):
    """Light that starts narrow on the left and gets wide and weak on the right."""
    half = 0.08 + 0.42 * u
    return soft(0, 0.9, 1 - np.abs(v - 0.5) / half) * (1 - u) ** 1.2 * soft(0, 0.06, u)


def glow(common, effect: dict, seed: int, name: str) -> None:
    now, r = strength(common, {"fade": 0.0, **effect}), effect.get("r", 0.2 * common.rest_w)
    thing, put = common.sprites(name, generated("halo", halo), 1, effect.get("depth", 0.01), add=True)
    colour, power, flicker = linear(effect.get("colour", "#ffd9a0")), effect.get("strength", 0.8), effect.get("flicker", 0.12)

    def values(t):
        held = common.on_twos(t)
        return (now(t) * power * (1 + flicker * noise(seed, held * 2.2)[0]), 1 + 0.06 * flicker * noise(seed + 1, held * 2)[0]) if now(t) else (0, 0)

    def apply(v):
        thing.hide_render = v[0] <= 0
        if v[0] > 0:
            put(np.array([[effect["x"], effect["y"]]], float), (r * v[1], r * v[1]), 0.0, (*colour, v[0]))
    common.channel(values, apply, "scene")


def light_rays(common, effect: dict, seed: int, name: str) -> None:
    now, count = strength(common, {"fade": 0.0, **effect}), effect.get("count", 5)
    thing, put = common.sprites(name, generated("beam", beam), count, effect.get("depth", -0.02), add=True)
    rng = np.random.default_rng(seed)
    length, spread = effect.get("length", 0.9 * common.rest_w), np.radians(effect.get("spread", 24))
    angle = np.radians(effect.get("angle", 90)) + np.linspace(-0.5, 0.5, count) * spread + rng.uniform(-0.05, 0.05, count)
    broad, colour, power = length * rng.uniform(0.08, 0.2, count), linear(effect.get("colour", "#fff1c8")), effect.get("strength", 0.28)

    def values(t):
        return (now(t), common.on_twos(t, 3)) if now(t) else (0, 0)

    def apply(v):
        thing.hide_render = v[0] <= 0
        if v[0] > 0:
            light = v[0] * power * (0.75 + 0.35 * noise(seed, v[1] * 0.22, count))
            places = np.array([effect["x"], effect["y"]]) + np.stack([np.cos(angle), np.sin(angle)], 1) * length / 2
            put(places, np.stack([np.full(count, length / 2), broad], 1), angle, np.column_stack([np.tile(colour, (count, 1)), light]))
    common.channel(values, apply, "scene")


def tint(common, effect: dict, seed: int, name: str) -> None:
    now, show, alpha = strength(common, effect), cover(common, name, effect.get("colour", "#203060")), effect.get("alpha", 0.3)
    common.channel(lambda t: (now(t) * alpha,), lambda v: show(v[0]), "scene")


def vignette(common, effect: dict, seed: int, name: str) -> None:
    dark = generated("vignette", lambda u, v: soft(0.42, 0.95, np.hypot(u - 0.5, v - 0.5) * 1.35))
    now, show, alpha = strength(common, effect), cover(common, name, effect.get("colour", "#000000"), dark), effect.get("alpha", 0.45)
    common.channel(lambda t: (now(t) * alpha,), lambda v: show(v[0]), "scene")
