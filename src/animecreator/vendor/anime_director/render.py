#!/usr/bin/env python3
"""Render shots from anime.yaml to video on an ordinary CPU.

    python render.py anime.yaml                     all shots -> build/shots/SHnn.mp4 (unchanged shots are reused)
    python render.py anime.yaml --shot SH03         one shot
    python render.py anime.yaml --still SH03@1.5    one frame as PNG: look before you render
    python render.py anime.yaml --draft             half size, for timing passes

Every frame is a pure function of (plan, shot, frame number), so a re-render is identical, a dissolve can read
past the end of the previous shot, and only edited shots are rendered again.
"""
from __future__ import annotations

import argparse
import copy
import math
import multiprocessing
import os
import random
import subprocess
import sys
import wave
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from xml.etree import ElementTree as ET

from ad_common import AUDIO_RATE, digest, die, ease, ffmpeg_exe, key, load_plan, need, shot_frames

np = need("numpy")
cv2 = need("cv2", "opencv-python-headless")
resvg_py = need("resvg_py")

SVG = "{http://www.w3.org/2000/svg}"
ET.register_namespace("", "http://www.w3.org/2000/svg")

# --- actions: joint curves in degrees, sampled on the character's cadence ---------------------------------
# Positive degrees rotate clockwise on screen. arm_l is the arm on screen left.


def _s(t, f, a=1.0, p=0.0):
    return a * math.sin(2 * math.pi * (f * t + p))


def _hit(t, wind=0.33, strike=0.12, hold=0.45):
    """anticipation (negative), strike (fast), hold, settle"""
    if t < wind:
        return -0.35 * ease(t / wind, "out")
    t -= wind
    if t < strike:
        return -0.35 + 1.35 * ease(t / strike, "in")
    t -= strike
    return 1.0 if t < hold else 1 - 0.8 * ease((t - hold) / 0.5)


def action_pose(name: str, t: float) -> dict:
    breathe = _s(t, 0.28)
    base = {"arm_l": 2 + breathe * 0.8, "arm_r": -2 - breathe * 0.8, "head": breathe * 0.5, "dy": breathe * 1.6}
    if name in ("idle", "none", None):
        return base
    if name == "still":
        return {}
    if name == "talk":
        return {**base, "head": _s(t, 0.55, 2.2) + _s(t, 1.3, 0.8), "fore_r": 26 + _s(t, 0.6, 9), "arm_r": -9 + _s(t, 0.45, 3)}
    if name in ("walk", "run"):
        f, a = (1.0, 13) if name == "walk" else (1.65, 26)
        s = _s(t, f)
        bend = 14 if name == "walk" else 34
        return {"leg_l": a * 0.3 * max(0, s), "leg_r": -a * 0.3 * max(0, -s), "shin_l": bend * max(0, s) * 0.5, "shin_r": -bend * max(0, -s) * 0.5,
                "lift_l": max(0, s) * (30 if name == "walk" else 74), "lift_r": max(0, -s) * (30 if name == "walk" else 74),
                "arm_l": 5 + a * 0.5 * max(0, -s), "arm_r": -5 - a * 0.5 * max(0, s), "fore_l": -(8 if name == "walk" else 58), "fore_r": (8 if name == "walk" else 58),
                "dy": -abs(_s(t, f)) * (7 if name == "walk" else 17), "body": _s(t, f, 0.9), "head": _s(t, f, -0.7)}
    if name == "wave":
        return {**base, "arm_r": -128 * ease(t / 0.4, "back"), "fore_r": -18 + _s(t, 1.7, 20) * min(1, t / 0.5), "head": 3}
    if name == "nod":
        return {**base, "head_dy": 7 * max(0, _s(min(t, 1.0), 1.0))}
    if name == "shake_head":
        return {**base, "turn": _s(t, 1.1, 0.75) * max(0, 1 - t / 1.8)}
    if name == "gasp":
        k = ease(t / 0.22, "snap")
        return {**base, "dy": -13 * k, "arm_l": 12 * k, "arm_r": -12 * k, "fore_l": -34 * k, "fore_r": 34 * k, "head": -2 * k}
    if name == "point":
        return {**base, "arm_r": -84 * ease(t / 0.45, "back"), "fore_r": -4, "body": 1.5}
    if name == "reach":
        return {**base, "arm_r": -62 * ease(t / 1.4), "fore_r": -16 * ease(t / 1.4), "body": 2 * ease(t / 1.4)}
    if name == "offer":
        k = ease(t / 0.9)
        return {**base, "arm_l": -10 * k, "arm_r": 10 * k, "fore_l": -58 * k, "fore_r": 58 * k, "body": 1.5 * k}
    if name == "bow":
        k = ease(t / 0.6) - ease((t - 1.5) / 0.7)
        return {**base, "head_dy": 26 * k, "dy": 16 * k, "head": 3 * k}
    if name == "punch":
        k = _hit(t)
        return {"arm_r": -88 * max(k, 0) + 34 * max(-k, 0), "fore_r": 60 * max(-k, 0) - 4 * max(k, 0), "arm_l": 14, "fore_l": -74, "body": 8 * k, "head": 3 * k, "dx": 40 * k}
    if name == "slash":
        k = _hit(t, 0.42, 0.1)
        return {"arm_r": -150 + 118 * max(k, 0) - 24 * max(-k, 0), "fore_r": -14, "arm_l": 18, "fore_l": -40, "body": 10 * k, "head": 4 * k, "dx": 46 * k}
    if name == "hands_up":
        k = ease(t / 0.4, "back")
        return {**base, "arm_l": 140 * k, "arm_r": -140 * k, "fore_l": 12 * k, "fore_r": -12 * k, "dy": -abs(_s(t, 1.4, 9)) * min(1, t / 0.5)}
    if name == "slump":
        k = ease(t / 1.6)
        return {**base, "dy": 14 * k, "head_dy": 17 * k, "head": 4 * k, "arm_l": 3, "arm_r": -3}
    die(f"unknown action '{name}'. Known: {', '.join(ACTIONS)}")


ACTIONS = ["idle", "still", "talk", "walk", "run", "wave", "nod", "shake_head", "gasp", "point", "reach", "offer", "bow", "punch", "slash", "hands_up", "slump"]

# Held props, drawn around the hand at (200, 684) in rig units for the left hand, mirrored for the right.
PROPS = {
    "letter": '<g transform="rotate(-8 200 700)"><path d="M156 690H244V748H156Z" fill="#fbf6e9" stroke="#2b1f2c" stroke-width="3"/><path d="M156 690L200 724L244 690" fill="none" stroke="#2b1f2c" stroke-width="3"/><circle cx="200" cy="724" r="8" fill="#c8413b"/></g>',
    "book": '<path d="M158 672H240V770H158Z" fill="#8c3b3b" stroke="#2b1f2c" stroke-width="3.4"/><path d="M170 690H228M170 704H214" stroke="#f1d9a0" stroke-width="4"/>',
    "phone": '<rect x="178" y="650" width="42" height="74" rx="7" fill="#23263a" stroke="#2b1f2c" stroke-width="3"/><rect x="183" y="657" width="32" height="58" rx="3" fill="#a9d8ff"/>',
    "sword": '<path d="M192 700L190 1050L200 1082L210 1050L208 700Z" fill="#dfe7f1" stroke="#2b1f2c" stroke-width="3"/><path d="M200 704V1070" stroke="#9fb0c6" stroke-width="3"/><path d="M168 692H232V706H168Z" fill="#c9a04a" stroke="#2b1f2c" stroke-width="3"/><path d="M192 640H208V694H192Z" fill="#4a2f35" stroke="#2b1f2c" stroke-width="3"/>',
    "umbrella": '<g transform="rotate(9 200 690)"><path d="M196 700H204V190H196Z" fill="#6b4a3a" stroke="#2b1f2c" stroke-width="2.4"/><path d="M-20 226C10 90 110 40 200 40C290 40 390 90 420 226C385 200 350 200 310 226C275 200 235 200 200 226C165 200 125 200 90 226C50 200 15 200 -20 226Z" fill="#c8413b" stroke="#2b1f2c" stroke-width="4"/><path d="M200 40C150 90 110 160 90 226M200 40C250 90 290 160 310 226" fill="none" stroke="#8e2a2b" stroke-width="3"/></g>',
    "lantern": '<path d="M200 690V726" stroke="#2b1f2c" stroke-width="4"/><circle cx="200" cy="778" r="110" fill="#ffd27a" opacity="0.22"/><path d="M168 728H232L238 820H162Z" fill="#ffdf94" stroke="#2b1f2c" stroke-width="4"/><path d="M160 724H240V734H160ZM156 816H244V828H156Z" fill="#4a2f35"/>',
}


class Rig:
    """An SVG rig: states, joints, sway, turn. Rasters are cached by exact pose."""

    def __init__(self, path: Path, props: dict | None = None):
        if not path.exists():
            die(f"rig not found: {path}")
        self.root = ET.fromstring(path.read_text(encoding="utf-8"))
        vb = [float(v) for v in self.root.get("viewBox", "0 0 600 1200").replace(",", " ").split()]
        self.w, self.h = vb[2], vb[3]
        # head room so raised arms, umbrellas and swords are not clipped
        self.pad = 420.0
        for el in self.root.iter():          # group opacity forces an off-screen buffer; for unstroked shapes fill-opacity is identical
            if el.get("opacity") and el.tag != f"{SVG}g" and not el.get("stroke"):
                el.set("fill-opacity", el.attrib.pop("opacity"))
        for a in ("width", "height"):
            self.root.attrib.pop(a, None)
        self.states: dict[str, dict[str, ET.Element]] = {}
        self.joints: dict[str, ET.Element] = {}
        self.sway, self.turn = [], []
        for el in self.root.iter(f"{SVG}g"):
            gid = el.get("id", "")
            if "__" in gid:
                slot, st = gid.split("__", 1)
                self.states.setdefault(slot, {})[st] = el
            elif gid and el.get("data-pivot"):
                self.joints[gid] = el
            if el.get("data-sway"):
                self.sway.append(el)
            if el.get("data-turn"):
                self.turn.append(el)
        for side, prop in (props or {}).items():
            holder = next((g for g in self.root.iter(f"{SVG}g") if g.get("id") == f"prop_{side}"), None)
            if holder is None:
                die(f"{path.name} has no prop_{side} group, so it cannot hold '{prop}'")
            frag = PROPS.get(prop) or (Path(prop).read_text(encoding="utf-8") if Path(prop).exists() else None)
            if frag is None:
                die(f"unknown prop '{prop}'. Built in: {', '.join(PROPS)}; or give a path to an SVG fragment")
            tf = "" if side == "l" else ' transform="translate(600 0) scale(-1 1)"'
            holder.append(ET.fromstring(f'<g xmlns="http://www.w3.org/2000/svg"{tf}>{frag}</g>'))
            if prop == "umbrella":      # an open umbrella is drawn behind the head that carries it
                body = next(g for g in self.root.iter(f"{SVG}g") if g.get("id") == "body")
                armg = next(g for g in body if g.get("id") == f"arm_{side}")
                body.remove(armg)
                body.insert(0, armg)
        self.steady = [side for side, prop in (props or {}).items() if prop in ("umbrella", "lantern", "letter", "book")]
        self.cache: OrderedDict = OrderedDict()

    def draw(self, px_h: int, pose: dict, slots: dict, sway_t: float, turn: float, wind: float, vis):
        """Return premultiplied BGR + alpha at px_h pixels per rig height, cut to the part of the rig inside vis (rig units)."""
        px_h = max(8, min(int(px_h), 3400))
        k = (px_h, tuple(sorted((a, round(b, 1)) for a, b in pose.items())), tuple(sorted(slots.items())), round(sway_t, 2), round(turn, 2), round(wind, 2), vis)
        if k in self.cache:
            self.cache.move_to_end(k)
            return self.cache[k]
        for slot, table in self.states.items():
            want = slots.get(slot)
            if want not in table:
                want = next((s for s in FALLBACK.get(want, []) if s in table), None) or next(iter(table))
            for name, el in table.items():
                el.attrib.pop("display", None) if name == want else el.set("display", "none")
        for name, el in self.joints.items():
            src = "head" if name == "head_back" else name
            a = pose.get(src, 0.0)
            px, py = el.get("data-pivot").split(",")
            tx, ty = 0.0, 0.0
            if src == "head":
                ty = pose.get("head_dy", 0.0)
            if name.startswith("leg_"):
                ty = -pose.get("lift_" + name[-1], 0.0)
            el.set("transform", f"translate({tx:g} {ty:g}) rotate({a:.2f} {px} {py})")
        for i, el in enumerate(self.sway):
            amp = float(el.get("data-sway"))
            px, py = el.get("data-pivot", "300,300").split(",")
            a = amp * (0.35 + wind) * math.sin(2 * math.pi * (0.42 * sway_t + i * 0.17)) + amp * wind * 1.6
            a += -0.35 * pose.get("body", 0.0) - 0.25 * pose.get("head", 0.0)
            dx = float(el.get("data-turn", 0)) * turn
            el.set("transform", f"translate({dx:g} 0) rotate({a:.2f} {px} {py})")
        for el in self.turn:
            if not el.get("data-sway"):
                el.set("transform", f"translate({float(el.get('data-turn')) * turn:g} 0)")
        scale, pad = px_h / self.h, self.pad
        self.root.set("viewBox", f"{-pad:g} {-pad:g} {self.w + 2 * pad:g} {self.h + 2 * pad:g}")
        small = rasterize(ET.tostring(self.root, encoding="unicode"), 160)[1]           # cheap pass: where is the drawing?
        u = (self.w + 2 * pad) / 160
        ys, xs = np.where(small > 0)
        res = None
        if len(xs):
            x0, x1 = max(vis[0], (xs.min() - 1) * u - pad), min(vis[2], (xs.max() + 2) * u - pad)
            y0, y1 = max(vis[1], (ys.min() - 1) * u - pad), min(vis[3], (ys.max() + 2) * u - pad)
            if x1 > x0 and y1 > y0:
                px, py = math.floor(x0 * scale), math.floor(y0 * scale)                  # snap to whole pixels so lines do not shimmer
                pw, ph = math.ceil(x1 * scale) - px, math.ceil(y1 * scale) - py
                self.root.set("viewBox", f"{px / scale:.6f} {py / scale:.6f} {pw / scale:.6f} {ph / scale:.6f}")
                bgr, al = rasterize(ET.tostring(self.root, encoding="unicode"), pw)
                res = (bgr, al, px, py, scale)
        self.cache[k] = res
        while len(self.cache) > 40:
            self.cache.popitem(last=False)
        return res


FALLBACK = {"small": ["wide", "closed"], "wide": ["small"], "half": ["closed", "open"], "angry": ["open"], "sad": ["open"], "happy": ["closed"], "smile": ["closed"], "grin": ["smile", "closed"],
            "wide_eyes": ["wide"], "frown": ["closed"], "grit": ["closed"], "pain": ["closed"], None: []}


def rasterize(svg_text: str, width: int):
    raw = bytes(resvg_py.svg_to_bytes(svg_string=svg_text, width=int(max(1, width)), skip_system_fonts="<text" not in svg_text))
    im = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_UNCHANGED)
    return premultiply(im)


def premultiply(im):
    if im.ndim == 2:
        im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
    if im.shape[2] == 3:
        return im, np.full(im.shape[:2], 255, np.uint8)
    a = im[..., 3]
    return cv2.multiply(im[..., :3], cv2.merge([a, a, a]), scale=1 / 255.0), a


def over(frame, bgr, alpha, x: int, y: int, opacity: float = 1.0):
    """Composite a premultiplied layer in place."""
    H, W = frame.shape[:2]
    h, w = alpha.shape
    x0, y0, x1, y1 = max(0, x), max(0, y), min(W, x + w), min(H, y + h)
    if x0 >= x1 or y0 >= y1 or opacity <= 0:
        return
    b, a = bgr[y0 - y:y1 - y, x0 - x:x1 - x], alpha[y0 - y:y1 - y, x0 - x:x1 - x]
    if opacity < 1:
        b, a = cv2.convertScaleAbs(b, alpha=opacity), cv2.convertScaleAbs(a, alpha=opacity)
    roi = frame[y0:y1, x0:x1]
    inv = 255 - a
    roi[:] = cv2.add(cv2.multiply(roi, cv2.merge([inv, inv, inv]), scale=1 / 255.0), b)


def warp_over(frame, bgr, alpha, M, opacity=1.0, cover=False):
    """Affine-place a premultiplied layer, touching only the pixels it can reach."""
    H, W = frame.shape[:2]
    h, w = alpha.shape
    pts = (M[:, :2] @ np.array([[0, w, 0, w], [0, 0, h, h]], float)) + M[:, 2:3]
    x0, y0 = max(0, int(math.floor(pts[0].min())) - 1), max(0, int(math.floor(pts[1].min())) - 1)
    x1, y1 = min(W, int(math.ceil(pts[0].max())) + 1), min(H, int(math.ceil(pts[1].max())) + 1)
    if x0 >= x1 or y0 >= y1:
        return
    M2 = M.copy()
    M2[:, 2] -= (x0, y0)
    size = (x1 - x0, y1 - y0)
    border = cv2.BORDER_REPLICATE if cover else cv2.BORDER_CONSTANT
    over(frame, cv2.warpAffine(bgr, M2, size, flags=cv2.INTER_LINEAR, borderMode=border),
         cv2.warpAffine(alpha, M2, size, flags=cv2.INTER_LINEAR, borderMode=border), x0, y0, opacity)


# --- camera ---------------------------------------------------------------------------------------------

CAMERA_MOVES = {  # (x, y, zoom, roll) from -> to; x, y in frame widths/heights, positive = camera moves right/down
    "locked": ((0, 0, 1, 0), (0, 0, 1, 0)), "push_in": ((0, 0, 1, 0), (0, 0, 1.12, 0)), "pull_out": ((0, 0, 1.14, 0), (0, 0, 1, 0)),
    "pan_right": ((-0.06, 0, 1.06, 0), (0.06, 0, 1.06, 0)), "pan_left": ((0.06, 0, 1.06, 0), (-0.06, 0, 1.06, 0)),
    "tilt_up": ((0, 0.07, 1.08, 0), (0, -0.07, 1.08, 0)), "tilt_down": ((0, -0.07, 1.08, 0), (0, 0.07, 1.08, 0)),
    "truck_right": ((-0.16, 0, 1.08, 0), (0.16, 0, 1.08, 0)), "truck_left": ((0.16, 0, 1.08, 0), (-0.16, 0, 1.08, 0)),
    "crash_zoom": ((0, 0, 1, 0), (0, 0, 1.7, 0)), "dutch": ((0, 0, 1.12, 0), (0, 0, 1.16, 7)), "drift": ((-0.012, 0.006, 1.04, 0), (0.012, -0.006, 1.06, 0)),
}


def camera_at(cam, t: float, dur: float):
    if cam is None:
        cam = {}
    if isinstance(cam, str):
        cam = {"move": cam}
    mv = cam.get("move", "locked")
    if mv not in CAMERA_MOVES:
        die(f"unknown camera move '{mv}'. Known: {', '.join(CAMERA_MOVES)}")
    a, b = CAMERA_MOVES[mv]
    a = list(cam.get("from", a)) + [0, 0, 1, 0][len(cam.get("from", a)):]
    b = list(cam.get("to", b)) + [0, 0, 1, 0][len(cam.get("to", b)):]
    amt = float(cam.get("amount", 1.0))
    if "to" not in cam:
        b = [p + (q - p) * amt for p, q in zip(a, b)]
    t0, t1 = cam.get("start", 0.0), cam.get("end", dur if mv != "crash_zoom" else 0.35)
    u = ease((t - t0) / max(1e-6, t1 - t0), cam.get("ease", {"crash_zoom": "snap", "push_in": "inout"}.get(mv, "linear" if "pan" in mv or "truck" in mv else "inout")))
    return [p + (q - p) * u for p, q in zip(a, b)]


# --- effects --------------------------------------------------------------------------------------------

def _tint(color, default):
    c = (color or default).lstrip("#")
    return (int(c[4:6], 16), int(c[2:4], 16), int(c[0:2], 16))


def particles(frame, fx, t, kind, S):
    H, W = frame.shape[:2]
    r = random.Random(f"{kind}{fx.get('seed', 1)}")
    dens = float(fx.get("density", 1.0))
    lay = np.zeros_like(frame)
    mask = np.zeros((H, W), np.uint8)
    n = int({"rain": 260, "snow": 170, "petals": 46, "dust": 60, "embers": 80, "leaves": 34}[kind] * dens)
    col = _tint(fx.get("color"), {"rain": "#cfe0f5", "snow": "#ffffff", "petals": "#ffc4d6", "dust": "#fff2c8", "embers": "#ffa04a", "leaves": "#d98a3a"}[kind])
    wind = float(fx.get("wind", 0.12))
    for i in range(n):
        x0, y0, z = r.random(), r.random(), r.uniform(0.45, 1.0)
        if kind == "rain":
            v = 1.9 * z
            y = (y0 + v * t) % 1.15 - 0.08
            x = (x0 + wind * v * t * 0.5) % 1.1 - 0.05
            ln = 46 * z * S
            p = (int(x * W), int(y * H))
            q = (int(p[0] - wind * ln * 0.9), int(p[1] - ln))
            c = int(170 * z)
            cv2.line(mask, p, q, c, max(1, round(1.5 * z * S)), cv2.LINE_AA)
            continue
        up = kind in ("embers", "dust")
        v = {"snow": 0.11, "petals": 0.13, "dust": 0.02, "embers": 0.22, "leaves": 0.16}[kind] * z
        y = (y0 + (-v if up else v) * t) % 1.1 - 0.05
        x = (x0 + wind * v * 4 * t + 0.02 * math.sin(t * 1.7 + i)) % 1.1 - 0.05
        c = (int(x * W), int(y * H))
        a = int(235 * z)
        if kind in ("petals", "leaves"):
            cv2.ellipse(mask, c, (max(2, int(9 * z * S)), max(1, int((2 + 3 * abs(math.sin(t * 3 + i))) * z * S))), (t * 90 + i * 37) % 360, 0, 360, a, -1, cv2.LINE_AA)
        else:
            tw = 0.55 + 0.45 * math.sin(t * 5 + i * 1.7) if up else 1
            cv2.circle(mask, c, max(1, round({"snow": 3.4, "dust": 2.0, "embers": 2.4}[kind] * z * S)), int(a * tw), -1, cv2.LINE_AA)
    lay[:] = col
    m3 = cv2.merge([mask, mask, mask])
    over(frame, cv2.multiply(lay, m3, scale=1 / 255.0), mask, 0, 0, float(fx.get("opacity", 0.85)))


def speed_lines(frame, fx, t, S):
    """Radial (focus) or lateral lines, redrawn on 2s so they flicker the way drawn ones do."""
    H, W = frame.shape[:2]
    step = int(t * 12)
    r = random.Random(step * 7919 + 3)
    mask = np.zeros((H, W), np.uint8)
    n = int(110 * float(fx.get("density", 1)))
    if fx.get("mode", "radial") == "lateral":
        for _ in range(n):
            y, x, ln = r.random() * H, r.random() * W * 1.2 - W * 0.1, r.uniform(0.15, 0.6) * W
            cv2.line(mask, (int(x), int(y)), (int(x + ln), int(y)), r.randint(90, 230), max(1, int(r.uniform(1, 5) * S)), cv2.LINE_AA)
    else:
        cx, cy = fx.get("center", [0.5, 0.45])
        cx, cy, R = cx * W, cy * H, math.hypot(W, H)
        inner = float(fx.get("inner", 0.34)) * W
        for _ in range(n):
            a = r.uniform(0, 2 * math.pi)
            d, w = inner * r.uniform(0.9, 1.5), r.uniform(0.003, 0.013)
            pts = np.array([[cx + math.cos(a) * d, cy + math.sin(a) * d * 0.75], [cx + math.cos(a - w) * R, cy + math.sin(a - w) * R], [cx + math.cos(a + w) * R, cy + math.sin(a + w) * R]], np.int32)
            cv2.fillPoly(mask, [pts], r.randint(150, 255), cv2.LINE_AA)
    lay = np.empty_like(frame)
    lay[:] = _tint(fx.get("color"), "#ffffff")
    over(frame, cv2.multiply(lay, cv2.merge([mask] * 3), scale=1 / 255.0), mask, 0, 0, float(fx.get("opacity", 0.8)))


def impact_frame(frame, invert: bool):
    g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    _, b = cv2.threshold(cv2.GaussianBlur(g, (5, 5), 0), int(np.median(g)), 255, cv2.THRESH_BINARY)
    e = cv2.dilate(cv2.Canny(g, 60, 150), np.ones((2, 2), np.uint8))
    b = cv2.bitwise_xor(b, e)
    frame[:] = cv2.cvtColor(255 - b if invert else b, cv2.COLOR_GRAY2BGR)


FX = ["rain", "snow", "petals", "dust", "embers", "leaves", "speed_lines", "impact", "flash", "shake", "vignette", "glow", "fog", "light_rays", "letterbox", "tint", "blur"]


class ShotRenderer:
    def __init__(self, plan, base: Path, shot, prev=None, scale=1.0):
        self.plan, self.base, self.shot, self.prev = plan, base, shot, prev
        self.fps = plan["project"]["fps"]
        W, H = plan["project"]["size"]
        self.W, self.H = int(W * scale) // 2 * 2, int(H * scale) // 2 * 2
        self.S = self.H / 720.0
        self.dur = float(shot.get("dur", 3))
        self.cad = int(shot.get("cadence", plan["project"]["cadence"]))
        self.probe = False
        self.plates, self.rigs, self.caps, self.env = {}, {}, {}, {}
        for d in shot.get("dialogue") or []:
            f = base / "build" / "voice" / f"{d.get('_id', '')}.wav"
            if d.get("_id") and f.exists():
                self.env[d["_id"]] = envelope(f)
        self.maxzoom = max(camera_at(shot.get("camera"), k * self.dur / 12, self.dur)[2] for k in range(13))

    # layers -------------------------------------------------------------------------------------------
    def plate(self, src):
        if src not in self.plates:
            p = self.base / src
            if not p.exists():
                die(f"{self.shot['id']}: layer image not found: {src}")
            if p.suffix.lower() == ".svg":
                im = rasterize(p.read_text(encoding="utf-8"), min(3840, int(self.W * 1.12 * min(1.8, max(1, self.maxzoom)))))
            else:
                raw = cv2.imdecode(np.frombuffer(p.read_bytes(), np.uint8), cv2.IMREAD_UNCHANGED)
                if raw is None:
                    die(f"{src} is not a readable image")
                limit = self.W * 1.12 * max(1, self.maxzoom)
                if raw.shape[1] > limit * 1.25:
                    raw = cv2.resize(raw, None, fx=limit / raw.shape[1], fy=limit / raw.shape[1], interpolation=cv2.INTER_AREA)
                im = premultiply(raw)
            self.plates[src] = im
        return self.plates[src]

    def rig(self, who, props):
        k = (who, str(props))
        if k not in self.rigs:
            c = self.plan["cast"].get(who)
            if not c:
                die(f"{self.shot['id']}: '{who}' is not in cast")
            self.rigs[k] = Rig(self.base / c["rig"], props if props is not None else c.get("props"))
        return self.rigs[k]

    def mouth_for(self, who, t):
        """Lip flap from the voice envelope: closed / small / wide, the way limited animation does it."""
        for d in self.shot.get("dialogue") or []:
            if d.get("who") != who or d.get("offscreen"):
                continue
            env, t0 = self.env.get(d.get("_id")), float(d.get("at", 0))
            if env is None:
                n = len(d.get("text", "")) / 14
                if t0 <= t < t0 + n:
                    return ["small", "wide", "small", "closed"][int(t * 8) % 4]
                continue
            i = int((t - t0) * 50)
            if 0 <= i < len(env):
                v = env[i]
                if v > 0.5:
                    return "wide" if int(t * 12) % 5 else "small"
                return "small" if v > 0.14 else "closed"
        return None

    def matrix(self, cam, depth, x, y, scale, rot, ax, ay):
        """Local pixels -> frame pixels. depth 0 = infinitely far (never moves), 1 = subject plane, >1 = foreground."""
        cx, cy, z, roll = cam
        zl = 1 + (z - 1) * min(depth, 2.0) if depth < 1 else 1 + (z - 1) * (1 + (depth - 1) * 0.6)
        zl = max(zl, 1 + (z - 1) * 0.25) if z > 1 else zl
        px = (x - 0.5 - cx * depth) * zl + 0.5
        py = (y - 0.5 - cy * depth) * zl + 0.5
        a = math.radians(rot)
        s = scale * zl
        M = np.array([[s * math.cos(a), -s * math.sin(a), 0], [s * math.sin(a), s * math.cos(a), 0]], float)
        M[:, 2] = (px * self.W, py * self.H) - M[:, :2] @ np.array([ax, ay], float)
        if roll:
            R = cv2.getRotationMatrix2D((self.W / 2, self.H / 2), -roll, 1)
            M = np.vstack([R, [0, 0, 1]]) @ np.vstack([M, [0, 0, 1]])
            M = M[:2]
        return M

    def draw_layer(self, frame, L, t, cam):
        cad = int(L.get("cadence", self.cad))
        tt = math.floor(t * self.fps / cad + 1e-6) * cad / self.fps        # hold drawings on 2s/3s; the camera stays on 1s
        an = L.get("anim") or {}
        pos = L.get("pos", [0.5, 0.5])
        x, y = key(an.get("x"), tt, pos[0]), key(an.get("y"), tt, pos[1])
        op, rot = key(an.get("opacity"), tt, L.get("opacity", 1.0)), key(an.get("rot"), tt, L.get("rot", 0.0))
        sc = key(an.get("scale"), tt, L.get("scale", 1.0))
        depth = float(L.get("depth", 1.0))
        if t < L.get("start", 0) or t >= L.get("end", 1e9) or op <= 0:
            return
        if "rig" in L:
            who = L["rig"]
            rig = self.rig(who, L.get("props"))
            act = L.get("action", "idle")
            t0, name = 0.0, act
            if isinstance(act, list):
                for k in act:
                    if tt >= k[0]:
                        t0, name = k[0], k[1]
            pose = action_pose(name, tt - t0)
            if isinstance(act, list) and t0 > 0 and tt - t0 < 0.25:     # ease out of the previous action
                i = [k[0] for k in act].index(t0)
                if i:
                    before = action_pose(act[i - 1][1], tt - act[i - 1][0])
                    u = ease((tt - t0) / 0.25)
                    pose = {k: before.get(k, 0) * (1 - u) + pose.get(k, 0) * u for k in set(before) | set(pose)}
            for side in rig.steady:                # a hand that carries something does not swing with the walk
                pose[f"arm_{side}"], pose[f"fore_{side}"] = pose.get(f"arm_{side}", 0) * 0.15, pose.get(f"fore_{side}", 0) * 0.1
            for j, tr in (L.get("joints") or {}).items():
                pose[j] = pose.get(j, 0) + key(tr, tt)
            slots = {s: key(v, tt) for s, v in (L.get("expr") or {}).items()}
            slots.setdefault("eyes", "open")
            slots.setdefault("mouth", "closed")
            slots.setdefault("brow", "neutral")
            m = self.mouth_for(who, tt) if L.get("mouth", "auto") == "auto" else None
            if m == "closed" and slots["mouth"] in ("smile", "frown", "grin"):
                m = slots["mouth"]
            slots["mouth"] = m or slots["mouth"]
            if L.get("blink", True) and slots["eyes"] in ("open", "wide", "half", "angry", "sad"):
                r, at = random.Random(f"{who}{self.shot['id']}"), 0.0
                while at < tt + 1:
                    at += r.uniform(1.9, 4.4)
                    if 0 <= tt - at < 0.25:
                        slots["eyes"] = "closed" if 0.04 < tt - at < 0.17 else "half"
            height = float(L.get("height", 0.8)) * sc
            zl = 1 + (cam[2] - 1) * depth
            want = self.H * height * max(1.0, min(2.2, math.ceil(max(self.maxzoom, zl) * 4) / 4))
            turn = key(L.get("turn"), tt, 0.0) + pose.get("turn", 0.0)
            wind = float(self.shot.get("wind", 0.0))
            flip = -1 if L.get("flip") else 1
            unit = self.H * height / rig.h                                 # rig units -> frame pixels
            anchor = L.get("anchor", [0.5, 0.985])
            U = np.vstack([self.matrix(cam, depth, x, y, unit, rot, anchor[0] * rig.w, anchor[1] * rig.h), [0, 0, 1]])
            if flip < 0:
                U = U @ np.array([[-1, 0, rig.w], [0, 1, 0], [0, 0, 1]], float)
            U = U @ np.array([[1, 0, pose.get("dx", 0)], [0, 1, pose.get("dy", 0)], [0, 0, 1]], float)
            mx, my = self.W * 0.08, self.H * 0.08
            c = np.linalg.inv(U) @ np.array([[-mx, self.W + mx, -mx, self.W + mx], [-my, -my, self.H + my, self.H + my], [1, 1, 1, 1]], float)
            q = 50.0
            vis = (math.floor(c[0].min() / q) * q, math.floor(c[1].min() / q) * q, math.ceil(c[0].max() / q) * q, math.ceil(c[1].max() / q) * q)
            pad = rig.pad
            vis = (max(vis[0], -pad), max(vis[1], -pad), min(vis[2], rig.w + pad), min(vis[3], rig.h + pad))
            res = rig.draw(want, {k: v for k, v in pose.items() if k not in ("dx", "dy", "turn")}, slots, tt, turn, wind, vis)
            if res is None:
                return
            bgr, al, ox, oy, s0 = res
            M = (U @ np.array([[1 / s0, 0, ox / s0], [0, 1 / s0, oy / s0], [0, 0, 1]], float))[:2]
            if L.get("shadow", True) and depth <= 1.2 and y < 0.99 and height < 1.3:
                self.contact_shadow(frame, cam, depth, x, y, height)
            smear = float(key(an.get("smear"), tt, L.get("smear", 0)))
            if smear:
                kx = max(3, int(smear * 60 * self.S) | 1)
                pad = kx
                bgr, al = (cv2.copyMakeBorder(q, 0, 0, pad, pad, cv2.BORDER_CONSTANT) for q in (bgr, al))
                bgr, al = cv2.blur(bgr, (kx, 1)), cv2.blur(al, (kx, 1))
                M = (np.vstack([M, [0, 0, 1]]) @ np.array([[1, 0, -pad], [0, 1, 0], [0, 0, 1]], float))[:2]
            warp_over(frame, bgr, al, M, op)
        elif "text" in L:
            bgr, al = text_plate(str(L["text"]), int(float(L.get("size", 0.08)) * self.H), L.get("color", "#ffffff"), L.get("font"), L.get("outline", "#1a1420"), self.base)
            warp_over(frame, bgr, al, self.matrix(cam if L.get("world") else (0, 0, 1, 0), depth, x, y, sc, rot, al.shape[1] / 2, al.shape[0] / 2), op)
        elif "fill" in L:
            lay = np.empty_like(frame)
            lay[:] = _tint(L["fill"], "#000000")
            over(frame, cv2.convertScaleAbs(lay, alpha=op) if op < 1 else lay, np.full(frame.shape[:2], int(255 * op), np.uint8), 0, 0)
        else:
            if "clip" in L:
                bgr, al = self.clip_frame(L["clip"], tt * float(L.get("speed", 1)) + float(L.get("in", 0)))
            elif "sprites" in L:
                slot = key(L.get("state"), tt, None) or self.sprite_state(L, tt)
                bgr, al = self.plate(L["sprites"].get(slot) or next(iter(L["sprites"].values())))
            else:
                bgr, al = self.plate(L["src"])
            h, w = al.shape
            if "height" in L:                                              # a placed cut-out
                k = self.H * float(L["height"]) * sc / h
                a = L.get("anchor", [0.5, 1.0])
                M = self.matrix(cam, depth, x, y, k, rot, a[0] * w, a[1] * h)
                warp_over(frame, bgr, al, M, op)
            else:                                                          # a full-frame plate, overscanned so moves never show an edge
                k = max(self.W / w, self.H / h) * float(L.get("bleed", 1.12)) * sc
                M = self.matrix(cam, depth, x, y, k, rot, w / 2, h / 2)
                warp_over(frame, bgr, al, M, op, cover=al.min() == 255)
        if L.get("glow"):
            glow(frame, float(L["glow"]))

    def sprite_state(self, L, tt):
        m = self.mouth_for(L.get("who"), tt)
        if m in ("small", "wide") and "open" in L["sprites"]:
            return "open"
        r, at = random.Random(self.shot["id"]), 0.0
        while at < tt + 1 and "blink" in L["sprites"]:
            at += r.uniform(1.9, 4.4)
            if 0 <= tt - at < 0.17:
                return "blink"
        return next(iter(L["sprites"]))

    def contact_shadow(self, frame, cam, depth, x, y, height):
        M = self.matrix(cam, depth, x, y, 1, 0, 0, 0)
        px, py = int(M[0, 2]), int(M[1, 2])
        rx, ry = int(self.H * height * 0.17), max(2, int(self.H * height * 0.022))
        x0, y0, x1, y1 = max(0, px - rx * 2), max(0, py - ry * 3), min(self.W, px + rx * 2), min(self.H, py + ry * 3)
        if x1 <= x0 or y1 <= y0:
            return
        m = np.zeros((y1 - y0, x1 - x0), np.uint8)
        cv2.ellipse(m, (px - x0, py - y0), (rx, ry), 0, 0, 360, 105, -1, cv2.LINE_AA)
        m = cv2.GaussianBlur(m, (0, 0), max(1, ry * 0.5))
        over(frame, np.zeros((*m.shape, 3), np.uint8), m, x0, y0)

    def clip_frame(self, src, t):
        if src not in self.caps:
            cap = cv2.VideoCapture(str(self.base / src))
            if not cap.isOpened():
                die(f"{self.shot['id']}: cannot open clip {src}")
            self.caps[src] = [cap, cap.get(cv2.CAP_PROP_FPS) or 24, -1, None, int(cap.get(cv2.CAP_PROP_FRAME_COUNT))]
        c = self.caps[src]
        want = min(int(t * c[1]), max(0, c[4] - 1))
        if want < c[2]:
            c[0].set(cv2.CAP_PROP_POS_FRAMES, want)
            c[2] = want - 1
        while c[2] < want:
            ok, f = c[0].read()
            if not ok:
                break
            c[2] += 1
            c[3] = f
        return premultiply(c[3])

    # frame ----------------------------------------------------------------------------------------------
    def picture(self, i: int):
        t = i / self.fps
        cam = camera_at(self.shot.get("camera"), t, self.dur)
        for fx in self.shot.get("fx") or []:
            if fx.get("type") == "shake" and fx.get("at", 0) <= t < fx.get("at", 0) + fx.get("dur", 0.4):
                u = 1 - (t - fx.get("at", 0)) / fx.get("dur", 0.4)
                r = random.Random(i)
                cam[0] += r.uniform(-1, 1) * 0.013 * u * fx.get("amount", 1)
                cam[1] += r.uniform(-1, 1) * 0.018 * u * fx.get("amount", 1)
                cam[2] *= 1.02
        frame = np.zeros((self.H, self.W, 3), np.uint8)
        bg = self.shot.get("background")
        if self.probe:
            frame[:] = (255, 0, 255)
        elif bg:
            frame[:] = _tint(bg, "#000000")
        late = []
        for L in self.shot.get("layers") or []:
            if "text" in L and not L.get("world"):
                late.append(L)
                continue
            self.draw_layer(frame, L, t, cam)
            for fx in self.shot.get("fx") or []:
                if not self.probe and fx.get("behind") and fx["behind"] == L.get("name"):
                    self.apply(frame, fx, t, i)
        if self.probe:
            return frame
        for fx in self.shot.get("fx") or []:
            if not fx.get("behind"):
                self.apply(frame, fx, t, i)
        for L in late:
            self.draw_layer(frame, L, t, cam)
        return frame

    def apply(self, frame, fx, t, i):
        k, at = fx.get("type"), float(fx.get("at", 0))
        if k not in FX:
            die(f"{self.shot['id']}: unknown fx '{k}'. Known: {', '.join(FX)}")
        if t < at - 1e-6 or t >= at + float(fx.get("dur", {"flash": 0.35, "impact": 2 / self.fps, "shake": 0.4}.get(k, 1e9))) - 1e-6:
            return
        H, W = frame.shape[:2]
        if k in ("rain", "snow", "petals", "dust", "embers", "leaves"):
            particles(frame, fx, t, k, self.S)
        elif k == "speed_lines":
            speed_lines(frame, fx, t, self.S)
        elif k == "impact":
            impact_frame(frame, int(round((t - at) * self.fps)) % 2 == 1)
        elif k == "flash":
            u = 1 - (t - at) / float(fx.get("dur", 0.35))
            lay = np.empty_like(frame)
            lay[:] = _tint(fx.get("color"), "#ffffff")
            cv2.addWeighted(lay, u * float(fx.get("opacity", 1)), frame, 1 - u * float(fx.get("opacity", 1)), 0, frame)
        elif k == "vignette":
            if "vig" not in self.plates:
                yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
                d = np.sqrt(((xx / W - 0.5) * 1.25) ** 2 + ((yy / H - 0.5) * 1.25) ** 2)
                v = (255 * np.clip(1 - np.clip(d - 0.36, 0, 1) * 1.9 * float(fx.get("amount", 0.7)), 0, 1)).astype(np.uint8)
                self.plates["vig"] = cv2.merge([v, v, v])
            frame[:] = cv2.multiply(frame, self.plates["vig"], scale=1 / 255.0)
        elif k == "glow":
            glow(frame, float(fx.get("amount", 0.5)))
        elif k == "fog":
            y0 = int(H * float(fx.get("top", 0.55)))
            g = (np.linspace(0, 1, H - y0) ** 1.2 * 200 * float(fx.get("amount", 0.6))).astype(np.uint8)
            a = np.repeat(g[:, None], W, 1)
            lay = np.empty((H - y0, W, 3), np.uint8)
            lay[:] = _tint(fx.get("color"), "#dfe8f2")
            over(frame, cv2.multiply(lay, cv2.merge([a] * 3), scale=1 / 255.0), a, 0, y0)
        elif k == "light_rays":
            m = np.zeros((H // 4, W // 4), np.uint8)
            ox = float(fx.get("x", 0.75)) * W / 4
            for j in range(6):
                sway = math.sin(t * 0.5 + j) * 6 * self.S
                a0 = -0.1 + j * 0.16
                x1 = ox - math.tan(a0) * H / 2 + sway
                cv2.fillPoly(m, [np.array([[ox + j * 9 * self.S, -10], [ox + (j * 9 + 7) * self.S, -10], [x1 + 34 * self.S - j * 26 * self.S, H // 4], [x1 - j * 26 * self.S - 10 * self.S, H // 4]], np.int32)], 90 + 20 * (j % 3))
            m = cv2.resize(cv2.GaussianBlur(m, (0, 0), 3 * self.S), (W, H))
            lay = np.empty_like(frame)
            lay[:] = _tint(fx.get("color"), "#fff1c9")
            q = cv2.multiply(lay, cv2.merge([m] * 3), scale=float(fx.get("amount", 0.7)) / 255.0)
            frame[:] = 255 - cv2.multiply(255 - frame, 255 - q, scale=1 / 255.0)
        elif k == "letterbox":
            bar = int((H - W / float(fx.get("ratio", 2.39))) / 2)
            if bar > 0:
                frame[:bar] = 0
                frame[H - bar:] = 0
        elif k == "tint":
            lay = np.empty_like(frame)
            lay[:] = _tint(fx.get("color"), "#223366")
            a = float(fx.get("amount", 0.25))
            frame[:] = cv2.addWeighted(frame, 1 - a, cv2.multiply(frame, lay, scale=1 / 128.0), a, 0)
        elif k == "blur":
            q = cv2.resize(frame, (W // 4, H // 4), interpolation=cv2.INTER_AREA)
            frame[:] = cv2.resize(cv2.GaussianBlur(q, (0, 0), max(0.6, float(fx.get("amount", 1.5)) * self.S)), (W, H))

    def frame(self, i: int):
        f = self.picture(i)
        tr = str(self.shot.get("transition") or "cut").split()
        n = int(tr[1].rstrip("f")) if len(tr) > 1 else {"dissolve": 12, "fade_black": 12, "fade_white": 10, "whip": 6}.get(tr[0], 0)
        if tr[0] not in ("cut", "dissolve", "fade_black", "fade_white", "whip"):
            die(f"{self.shot['id']}: unknown transition '{tr[0]}'. Known: cut, dissolve, fade_black, fade_white, whip")
        if i < n:
            u = (i + 1) / (n + 1)
            if tr[0] == "dissolve" and self.prev:
                g = self.prev.picture(self.prev_len + i)
                f = cv2.addWeighted(f, u, g, 1 - u, 0)
            elif tr[0] == "whip":
                kx = max(3, int((1 - u) * self.W * 0.28) | 1)
                f = cv2.blur(f, (kx, 1))
            elif tr[0].startswith("fade"):
                f = cv2.addWeighted(f, u, np.full_like(f, 255 if tr[0] == "fade_white" else 0), 1 - u, 0)
        end = int(self.shot.get("fade_out", 0))
        left = shot_frames(self.shot, self.fps) - i
        if end and left <= end:
            f = cv2.convertScaleAbs(f, alpha=(left - 1) / end)
        return f

    @property
    def prev_len(self):
        return shot_frames(self.prev.shot, self.fps)


def glow(frame, amount):
    h, w = frame.shape[:2]
    q = cv2.resize(frame, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    q = cv2.GaussianBlur(cv2.subtract(q, np.full_like(q, 140)), (0, 0), max(2, h / 90))
    q = cv2.convertScaleAbs(cv2.resize(q, (w, h)), alpha=amount * 1.5)
    frame[:] = 255 - cv2.multiply(255 - frame, 255 - q, scale=1 / 255.0)          # screen, so skin never clips to white


def envelope(path: Path):
    with wave.open(str(path)) as w:
        a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)
        hop = w.getframerate() * w.getnchannels() // 50
    a = np.abs(a[: len(a) // hop * hop]).reshape(-1, hop).mean(1)
    return a / (np.percentile(a, 92) + 1e-6)


FONT_HINTS = ["NotoSans-Bold", "NotoSansDevanagari-Bold", "DejaVuSans-Bold", "arialbd", "Arial Bold", "seguisb", "Nirmala", "LiberationSans-Bold"]


def find_font(size: int, text: str, explicit=None, base: Path | None = None):
    from PIL import ImageFont
    if explicit:
        for p in (Path(explicit), (base or Path(".")) / explicit):
            if p.exists():
                return ImageFont.truetype(str(p), size)
        die(f"font not found: {explicit}")
    if all(ord(c) < 0x250 or c in "\u2018\u2019\u201c\u201d\u2014\u2013\u2026\n" for c in text):
        for root in ("/usr/share/fonts", "/System/Library/Fonts", "/Library/Fonts", "C:/Windows/Fonts"):
            for hint in ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf", "LiberationSans-Bold.ttf"):
                hit = next(Path(root).rglob(hint), None) if Path(root).exists() else None
                if hit:
                    return ImageFont.truetype(str(hit), size)
        return ImageFont.load_default(size)
    return None


def text_plate(text, size, color, font, outline, base):
    from PIL import Image, ImageDraw
    f = find_font(size, text, font, base)
    if f is None:
        die(f"'{text[:24]}' uses a non-Latin script: set 'font:' to a .ttf that covers it (Noto fonts are free)")
    st = max(2, size // 9)
    box = ImageDraw.Draw(Image.new("L", (4, 4))).multiline_textbbox((0, 0), text, font=f, stroke_width=st, align="center")
    im = Image.new("RGBA", (int(box[2] - box[0] + 8), int(box[3] - box[1] + 8)), (0, 0, 0, 0))
    ImageDraw.Draw(im).multiline_text((4 - box[0], 4 - box[1]), text, font=f, fill=color, stroke_width=st, stroke_fill=outline, align="center")
    return premultiply(cv2.cvtColor(np.array(im), cv2.COLOR_RGBA2BGRA))


# --- driver -----------------------------------------------------------------------------------------------

def make(plan, base, idx, scale):
    prev = ShotRenderer(plan, base, plan["shots"][idx - 1], None, scale) if idx else None
    return ShotRenderer(plan, base, plan["shots"][idx], prev, scale)


def holes(plan, base: Path) -> list[str]:
    """Find frame area no layer covers: a missing sky, a plate that runs out mid-pan, a cut-out over nothing."""
    out = []
    for idx, s in enumerate(plan["shots"]):
        if s.get("background"):
            continue
        r = make(plan, base, idx, 0.25)
        r.probe, n, worst = True, shot_frames(s, r.fps), (0.0, 0)
        for i in {0, n // 2, n - 1}:
            f = r.picture(i).astype(np.int16)
            miss = float(((f[..., 0] > 250) & (f[..., 1] < 5) & (f[..., 2] > 250)).mean())
            worst = max(worst, (miss, i))
        if worst[0] > 0.002:
            out.append(f"{s['id']}: {worst[0]:.0%} of the frame is empty at {worst[1] / r.fps:.1f}s. Add a sky or wall plate behind, raise that layer's 'bleed', or set 'background: \"#rrggbb\"'")
    return out


def shot_key(plan, base: Path, idx: int, scale: float) -> str:
    """Hash of everything that can change this shot's pixels."""
    use = [plan["shots"][idx]] + ([plan["shots"][idx - 1]] if idx and str(plan["shots"][idx].get("transition", "")).startswith("dissolve") else [])
    parts = [use, plan["project"]["size"], plan["project"]["fps"], plan["project"]["cadence"], scale, Path(__file__).stat().st_mtime_ns]
    for s in use:
        for L in s.get("layers") or []:
            files = [L.get("src"), L.get("clip"), *(L.get("sprites") or {}).values()]
            if "rig" in L:
                parts.append(plan["cast"].get(L["rig"]))
                files.append((plan["cast"].get(L["rig"]) or {}).get("rig"))
            for f in filter(None, files):
                p = base / f
                parts.append([f, p.stat().st_mtime_ns if p.exists() else 0])
        for d in s.get("dialogue") or []:
            p = base / "build" / "voice" / f"{d.get('_id', '')}.wav"
            parts.append(p.stat().st_size if p.exists() else 0)
    return digest(*parts)


def render_shot(args):
    plan, base, idx, scale, out = args
    cv2.setNumThreads(1)
    r = make(plan, base, idx, scale)
    n = shot_frames(r.shot, r.fps)
    tmp = out.with_suffix(".tmp.mp4")
    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{r.W}x{r.H}", "-r", str(r.fps), "-i", "-",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-tune", "animation", "-g", str(r.fps * 2), "-video_track_timescale", "24000", str(tmp)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for i in range(n):
            p.stdin.write(cv2.cvtColor(r.frame(i), cv2.COLOR_BGR2RGB).tobytes())
        p.stdin.close()
    except BrokenPipeError:
        pass
    if p.wait() != 0:
        die(f"{r.shot['id']}: ffmpeg failed while encoding")
    os.replace(tmp, out)
    return r.shot["id"], n


def render_all(plan, base: Path, only=None, scale=1.0, jobs=0, force=False) -> list[Path]:
    out = base / "build" / ("draft" if scale != 1 else "shots")
    out.mkdir(parents=True, exist_ok=True)
    todo, files = [], []
    for i, s in enumerate(plan["shots"]):
        f, k = out / f"{s['id']}.mp4", out / f"{s['id']}.key"
        files.append(f)
        if only and s["id"] not in only:
            continue
        h = shot_key(plan, base, i, scale)
        if not force and f.exists() and k.exists() and k.read_text() == h:
            print(f"  {s['id']} unchanged, reused")
            continue
        todo.append(((plan, base, i, scale, f), k, h))
    jobs = min(jobs or max(1, min(3, (os.cpu_count() or 2) // 2 + (os.cpu_count() == 2))), max(1, len(todo)))
    if jobs == 1:
        results = map(render_shot, [t[0] for t in todo])
    else:
        # spawn, never fork: the voice model and OpenCV both leave threads behind, and a forked copy of them deadlocks
        pool = ProcessPoolExecutor(jobs, mp_context=multiprocessing.get_context("spawn"))
        results = pool.map(render_shot, [t[0] for t in todo])
    for (sid, n), (_, k, h) in zip(results, todo):
        k.write_text(h)
        print(f"  {sid} rendered ({n} frames)", flush=True)
    return files


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("plan")
    p.add_argument("--shot", action="append")
    p.add_argument("--still", action="append", metavar="SHnn@sec")
    p.add_argument("--out", default="")
    p.add_argument("--draft", action="store_true")
    p.add_argument("--jobs", type=int, default=0)
    p.add_argument("--force", action="store_true")
    a = p.parse_args()
    plan, base = load_plan(a.plan)
    from build import burn, fit
    from tts import stamp_ids
    stamp_ids(plan)
    fit(plan, base)          # the same timing the full build uses, so stills and shots match it
    burn(plan, base)
    ids = [s["id"] for s in plan["shots"]]
    if a.still:
        d = base / "build" / "stills"
        d.mkdir(parents=True, exist_ok=True)
        for spec in a.still:
            sid, _, sec = spec.partition("@")
            if sid not in ids:
                die(f"no shot {sid}; have {', '.join(ids)}")
            r = make(plan, base, ids.index(sid), 1.0)
            f = Path(a.out) if a.out and len(a.still) == 1 else d / f"{sid}_{float(sec or 0):05.2f}.png"
            ok, buf = cv2.imencode(".png", r.frame(int(float(sec or 0) * r.fps)))
            f.write_bytes(buf.tobytes())
            print(f"wrote {f}")
        return
    for s in a.shot or []:
        if s not in ids:
            die(f"no shot {s}; have {', '.join(ids)}")
    render_all(plan, base, a.shot, 0.5 if a.draft else 1.0, a.jobs, a.force)


if __name__ == "__main__":
    main()
