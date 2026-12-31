"""Tier C: the renderer of the anime-director skill. It needs neither Blender nor a graphics card.

It moves, turns and scales flat pictures. It cannot bend them, so heads, hair, flames and smears stay as they are drawn, and
smoke is left out. The view is worked out here for each frame and layer, so both tiers show the same picture from one shot.
"""
import math
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

import cv2
import numpy as np
import psutil

from animecreator import ROOT, files, jobs, screen
from animecreator.animate import clips
from animecreator.errors import AppError
from animecreator.schema import Layer, RenderResult, Shot, ShotArt

VENDOR = ROOT / "src/animecreator/vendor/anime_director"
FPS = 24
MARGIN = 0.12                                           # plates go on, mirrored, this far beyond their edge
CUT = 0.06                                              # and other layers where the panel cuts them off, by this part of its width
PLATE = 1.12                                            # the renderer keeps pictures as wide as the film, times its zoom, times this
OPEN = {"open": 1.0, "half": 0.55, "closed": 0.0}
LIP, CHIN = -0.5, 0.72                                  # a mouth closes towards its upper lip, and the drawing below this line does not move
LINE, SLIT = 0.1, 0.02                                  # what is left of the height of a closed mouth, and of the white of a closed eye
LASH = 0.16                                             # the upper part of an eye that keeps its thickness: the line of the lid


def render(shot: Shot, art: ShotArt, out: Path, draft: bool = False, form: screen.Screen = screen.WIDE) -> RenderResult:
    """Make the clip `out` (an MP4 without sound). A draft is 1280 x 720, or 720 x 1280."""
    out, frames = Path(out).resolve(), round(shot.seconds * FPS)
    out.parent.mkdir(parents=True, exist_ok=True)
    with (jobs.turn(f"tier C, shot {shot.id}"),
          tempfile.TemporaryDirectory(prefix="tier-c-", dir=out.parent, ignore_cleanup_errors=True) as work):
        for old in out.parent.glob("tier-c-*"):             # left behind by a run that was killed; only one runs at a time
            if old != Path(work):
                shutil.rmtree(old, ignore_errors=True)
        layers, zoom = _layers(shot, art, Path(work), frames, form)
        plan = {"project": {"id": shot.id, "fps": FPS, "size": [form.width, form.height], "seed": shot.seed, "cadence": 1}, "cast": {}, "audio": {},
                "shots": [{"id": shot.id, "dur": frames / FPS, "camera": {"from": [0, 0, zoom, 0], "to": [0, 0, zoom, 0]}, "layers": layers,
                           "fx": _effects(shot, art, zoom, form.aspect)}]}
        start = time.monotonic()
        answer = jobs.run_worker(__name__, {"plan": plan, "base": work, "scale": 2 / 3 if draft else 1.0}, 120 + 5 * frames)
        seconds, found = time.monotonic() - start, clips.about(Path(answer["clip"]))[0]
        if found != frames:
            raise AppError("tier_c_failed", f"The clip of shot {shot.id} holds {found} of {frames} frames.", "Try again.", retry=True)
        files.replace(Path(answer["clip"]), out)
    return RenderResult(frames=frames, drawn=frames, seconds=round(seconds, 2), seconds_per_frame=round(seconds / frames, 3), peak_mb=answer["peak_mb"])


def work(job: dict) -> dict:
    """Runs in its own process, because the renderer changes settings of OpenCV and ends the program on an error."""
    os.environ["PATH"] = f"{ROOT / 'tools/ffmpeg/bin'}{os.pathsep}{os.environ['PATH']}"
    sys.path.insert(0, str(VENDOR))
    import render as skill                              # noqa: PLC0415

    me, peak, done = psutil.Process(), {}, threading.Event()

    def look():
        for process in [me, *me.children()]:            # this program and FFmpeg
            try:
                peak[process.pid] = process.memory_info().peak_wset
            except psutil.NoSuchProcess:
                pass

    def watch():
        while not done.wait(0.1):
            look()
    threading.Thread(target=watch, daemon=True).start()
    try:
        clip = skill.render_all(job["plan"], Path(job["base"]), None, job["scale"], 1, True)[0]
    except SystemExit as error:
        raise AppError("tier_c_failed", str(error).removeprefix("ERROR: "), "Run the art step for this shot again.") from None
    done.set()
    look()
    return {"clip": str(clip), "peak_mb": round(sum(peak.values()) / 1024 ** 2)}


# ---- the view: the same numbers as in blender/common.py, which cannot be shared with Blender's own Python

def _ease(kind: str, t: float) -> float:
    t = min(1.0, max(0.0, t))
    return {"linear": t, "hold": float(t >= 1), "in": t ** 3, "out": 1 - (1 - t) ** 3}.get(kind, t * t * (3 - 2 * t))


def _between(keys: list[dict], t: float, fields: tuple) -> list[float]:
    after = next((i for i, key in enumerate(keys) if key["t"] > t), len(keys))
    if after == 0:
        return [keys[0][f] for f in fields]
    a, b = keys[after - 1], keys[min(after, len(keys) - 1)]
    part = _ease(b.get("ease", "in_out"), (t - a["t"]) / (b["t"] - a["t"])) if b is not a else 0.0
    return [a[f] + (b[f] - a[f]) * part for f in fields]


def _soft(low: float, high: float, x):
    t = np.clip((np.asarray(x, float) - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def _noise(seed: int, t: float) -> float:
    rng = np.random.default_rng(seed)
    speed, phase = rng.uniform(0.6, 1.7, (3, 1)), rng.uniform(0, 2 * math.pi, (3, 1))
    return float(np.sin(speed * t * 2 * math.pi + phase).mean())


def _room(roll: float, aspect: float) -> tuple[float, float]:
    """How wide and how high a view of width 1 is. A turned view needs more room."""
    turn = math.radians(abs(roll))
    return math.cos(turn) + math.sin(turn) / aspect, math.cos(turn) / aspect + math.sin(turn)


def _cut_sides(layer: Layer, art: ShotArt) -> tuple:
    """Where a layer ends with the art: left, top, right, bottom."""
    return layer.box[0] < 2, layer.box[1] < 2, layer.box[2] > art.width - 2, layer.box[3] > art.height - 2


class View:
    def __init__(self, shot: Shot, art: ShotArt, aspect: float = screen.WIDE.aspect):
        self.aspect = aspect
        self.size, self.keys = (art.width, art.height), sorted((key.model_dump() for key in shot.camera), key=lambda key: key["t"])
        rest, self.ends = shot.params.get("rest"), []
        self.rest = self._inside(*((rest["x"], rest["y"], rest["w"], rest.get("roll", 0.0)) if rest else self._key(0.0)))
        bent = shot.params["depth_map"] if shot.template == "depth_plate" else {"layer": None}
        self.ends = [(min(layer.depth, bent["near"]) if layer.id == bent["layer"] else layer.depth, _cut_sides(layer, art)) for layer in art.layers]

    def _key(self, t: float) -> list[float]:
        return _between(self.keys, t, ("x", "y", "w", "roll"))

    def _inside(self, x, y, w, roll) -> tuple:
        wide, high = _room(roll, self.aspect)
        w = min(w, self.size[0] / wide, self.size[1] / high)
        for depth, (left, top, right, bottom) in self.ends:     # going back, a near layer gets small faster than the rest
            if left and right:
                w = min(w, self.size[0] * (1 + depth) / wide - depth * self.rest[2])
            if top and bottom:
                w = min(w, self.size[1] * (1 + depth) / high - depth * self.rest[2])
        half_w, half_h = w * wide / 2, w * high / 2
        return min(max(x, half_w), self.size[0] - half_w), min(max(y, half_h), self.size[1] - half_h), w, roll

    def at(self, t: float) -> tuple:
        x, y, w, roll = self._inside(*self._key(t))
        place, (wide, tall) = [x, y], _room(roll, self.aspect)
        for depth, sides in self.ends:
            half = (w + depth * self.rest[2]) / 2
            for axis, span in enumerate((half * wide, half * tall)):
                low = self.rest[axis] * -depth + span if sides[axis] else -math.inf
                high = self.rest[axis] + (self.size[axis] - self.rest[axis]) * (1 + depth) - span if sides[axis + 2] else math.inf
                place[axis] = min(max(place[axis], low), high) if low <= high else (low + high) / 2
        return *place, w, roll

    def on_screen(self, view: tuple, x: float, y: float, depth: float) -> tuple[float, float, float]:
        """Where a point of the art is on the screen (0 to 1), and how many view widths one pixel of the art takes there."""
        cx, cy, w, roll = view
        far, wide = 1 + depth, w + depth * self.rest[2]
        u, v = (self.rest[0] + (x - self.rest[0]) * far - cx) / wide, (self.rest[1] + (y - self.rest[1]) * far - cy) / wide
        cos, sin = math.cos(math.radians(roll)), math.sin(math.radians(roll))
        return 0.5 + u * cos - v * sin, 0.5 + (u * sin + v * cos) * self.aspect, far / wide


# ---- layers

def _read(png: Path) -> np.ndarray:
    picture = cv2.imdecode(np.fromfile(png, np.uint8), cv2.IMREAD_UNCHANGED)
    if picture is None:
        raise AppError("tier_c_failed", f"{png.name} is not a readable picture.", "Run the art step for this shot again.")
    return picture


def _write(path: Path, picture: np.ndarray) -> str:
    cv2.imencode(".png", picture, [cv2.IMWRITE_PNG_COMPRESSION, 1])[1].tofile(path)
    return path.name


def _with_rim(picture: np.ndarray, layer: Layer, art: ShotArt) -> tuple[np.ndarray, int, int]:
    """The picture goes on, mirrored, where the camera may look past its end. Also returns what was added on the left and at the top."""
    high, wide = picture.shape[:2]
    if layer.role == "plate":
        left = right = round(MARGIN * wide)
        top = bottom = round(MARGIN * high)
    else:
        size = wide / (layer.box[2] - layer.box[0])
        left, top, right, bottom = (round(CUT * art.width * size) * cut for cut in _cut_sides(layer, art))
    return cv2.copyMakeBorder(picture, top, bottom, left, right, cv2.BORDER_REFLECT), left, top


def _layers(shot: Shot, art: ShotArt, work: Path, frames: int, form: screen.Screen) -> tuple[list[dict], float]:
    """The layers for the renderer, and the zoom that makes it keep their full sharpness. Places and sizes are divided by that zoom."""
    view, result = View(shot, art, form.aspect), []
    views, widest = [view.at(i / FPS) for i in range(frames)], []
    cast = {name: (wish, shot.seed * 100 + number) for number, (name, wish) in enumerate(sorted(shot.params.get("cast", {}).items()))}
    for layer in sorted(art.layers, key=lambda layer: -layer.depth):
        source = _read(layer.png)
        wish, seed = cast.get(layer.id, ({"breath": 0, "sway": 0}, 0))
        picture, left, top = _with_rim(source, layer, art)
        size = (layer.box[2] - layer.box[0]) / source.shape[1]                      # pixels of the art for one pixel of the picture
        high, middle = picture.shape[0] * size, (left + source.shape[1] / 2, top + source.shape[0] / 2)
        made = _faces(layer, source, wish, seed, work, frames, shot.cadence, lambda face, layer=layer: _with_rim(face, layer, art)[0])
        tracks = {"x": [], "y": [], "scale": [], "rot": []}
        for i, seen in enumerate(views):
            steps = wish.get("cadence", shot.cadence)
            x, y, scale, turn = _pose(layer, wish, seed, i // steps * steps / FPS)
            sx, sy, unit = view.on_screen(seen, x, y, layer.depth)
            # The renderer counts from the middle of a pixel, the art from its corner.
            values = (sx - 0.5 / form.width, sy - 0.5 / form.height, scale * unit * form.aspect * high, turn + seen[3])
            for track, value in zip(tracks.values(), values):
                track.append([(i - 0.5) / FPS, round(value, 7), "hold"])
        result.append({"name": layer.id, "depth": 1.0, "cadence": 1, "pos": [0.5, 0.5], "height": 1.0,
                       "anchor": [(middle[0] - 0.5) / picture.shape[1], (middle[1] - 0.5) / picture.shape[0]], "anim": tracks, **made})
        widest.append(max(key[1] for key in tracks["scale"]) * picture.shape[1] / picture.shape[0] / form.aspect)     # in widths of the film
    zoom = max(1.0, *(wide / PLATE for wide in widest))
    for tracks in (layer["anim"] for layer in result):
        for name, middle in (("x", 0.5), ("y", 0.5), ("scale", 0.0)):
            tracks[name] = [[t, round(middle + (value - middle) / zoom, 7), hold] for t, value, hold in tracks[name]]
    return result, zoom


def _pose(layer: Layer, wish: dict, seed: int, t: float) -> tuple[float, float, float, float]:
    """The middle of a figure in pixels of the art, its size and its turn. Breathing is a small growth from the lower edge."""
    x0, y0, x1, y1 = layer.box
    x, y, high = (x0 + x1) / 2, (y0 + y1) / 2, y1 - y0
    breath, sway = wish.get("breath", 0.007 * high), wish.get("sway", 0.006 * high)
    lungs = 0.5 - 0.5 * math.cos(2 * math.pi * (t / 3.4 + (seed % 7) / 7)) if breath else 0.0
    scale = 1 + 0.5 * breath * lungs / high
    turn = math.degrees(sway * _noise(seed + 50, t * 0.2) / high) if sway else 0.0
    y = y1 - (y1 - y) * scale
    x += (y1 - y) * math.sin(math.radians(turn))
    keys = [{"t": 0.0, "x": 0.0, "y": 0.0, "rot": 0.0, "sx": 1.0, "sy": 1.0, **key} for key in wish.get("move", [])]
    if keys:
        dx, dy, rot, sx, sy = _between(keys, t, ("x", "y", "rot", "sx", "sy"))
        px, py = wish.get("pivot", [(x0 + x1) / 2, y1])
        size, cos, sin = math.sqrt(abs(sx * sy)), math.cos(math.radians(rot)), math.sin(math.radians(rot))
        u, v = (x - px) * size, (y - py) * size
        x, y, scale, turn = px + dx + u * cos - v * sin, py + dy + u * sin + v * cos, scale * size, turn + rot
    return x, y, scale, turn


# ---- mouths and eyes: one picture for each state that the shot needs

def _faces(layer: Layer, picture: np.ndarray, wish: dict, seed: int, work: Path, frames: int, cadence: int, finish) -> dict:
    points, mouth_keys = wish.get("points", {}), wish.get("mouth", [])
    mouth, eyes = points.get("mouth"), points.get("eyes", [])
    if not mouth and not eyes:
        return {"src": _write(work / f"{layer.id}.png", finish(picture))}
    blinks, steps = wish.get("blink", _blink_times(seed, frames / FPS) if eyes else []), wish.get("cadence", cadence)
    sprites, states = {}, []
    for i in range(frames):
        t = i // steps * steps / FPS
        said = [state for at, state in mouth_keys if at <= t + 1e-6] or [state for _, state in mouth_keys[:1]] or ["open"]
        state = f"{said[-1] if mouth else 'open'}-{_eye(blinks, t)}"
        if state not in sprites:
            sprites[state] = _write(work / f"{layer.id}-{state}.png", finish(_face(layer, picture, mouth, eyes, *state.split("-"))))
        states.append([(i - 0.5) / FPS, state])
    return {"sprites": sprites, "state": states}


def _blink_times(seed: int, length: float) -> list[float]:
    rng = np.random.default_rng(seed)
    times = [rng.uniform(0.9, 2.2)]
    while times[-1] < length:
        times.append(times[-1] + (0.35 if rng.random() < 0.15 else rng.uniform(2.2, 4.6)))
    return times


def _eye(blinks: list[float], t: float) -> str:
    for at in blinks:
        if -1e-6 <= t - at < 0.2:
            return "closed" if t - at < 0.125 - 1e-6 else "half"
    return "open"


def _face(layer: Layer, picture: np.ndarray, mouth: dict | None, eyes: list[dict], said: str, seen: str) -> np.ndarray:
    size = picture.shape[1] / (layer.box[2] - layer.box[0])

    def here(part):                                     # from pixels of the art to pixels of this picture
        return {**part, "x": (part["x"] - layer.box[0]) * size, "y": (part["y"] - layer.box[1]) * size, "w": part["w"] * size, "h": part["h"] * size}
    result = picture.copy()
    if mouth and "skin" in mouth:
        _close(result, mouth, layer.box, size, OPEN[said])
    elif mouth and mouth.get("drawn") != "closed":
        _squeeze(result, here(mouth), OPEN[said], LIP, below=CHIN)
    elif mouth and OPEN[said]:
        _open_mouth(result, here(mouth), OPEN[said])
    for eye in eyes:
        _squeeze(result, here(eye), {**OPEN, "half": 0.5}[seen], 0.2, SLIT, LASH)
    return result


def _squeeze(picture: np.ndarray, part: dict, opening: float, keep: float, left: float = LINE, lash: float = 0.0, below: float = 1.06) -> None:
    """Close a mouth or an eye by pressing the paper together around it. `keep` is the height that stays: -0.5 top, 0.5 bottom."""
    if opening >= 1:
        return
    k, lid = left + (1 - left) * opening, part["h"] * lash
    inner, outer, end, pivot = part["h"] * 0.56, part["h"] * 1.06, part["h"] * below, part["h"] * keep
    low = pivot + (inner - pivot) * k
    top = low - k * (2 * inner - lid)
    x0, x1 = max(0, int(part["x"] - 0.95 * part["w"])), min(picture.shape[1], math.ceil(part["x"] + 0.95 * part["w"]) + 1)
    y0, y1 = max(0, int(part["y"] - outer)), min(picture.shape[0], math.ceil(part["y"] + end) + 1)
    side = 1 - _soft(part["w"] * 0.55, part["w"] * 0.95, np.abs(np.arange(x0, x1) - part["x"]))
    fine = np.linspace(-outer, end, 400)
    moved = np.interp(fine, [-outer, -inner, lid - inner, inner, end], [-outer, top - lid, top, low, end]) - fine
    rows = np.arange(y0, y1) - part["y"]
    # A point moves by side * moved. That never changes the order of the points, so it can be turned around: where does each pixel come from?
    source = np.stack([np.interp(rows, fine + moved * s, fine, rows[0], rows[-1]) for s in side], 1) + part["y"]
    source = np.where(((rows > -outer) & (rows < end))[:, None], source, np.arange(y0, y1)[:, None]).astype(np.float32)
    columns = np.repeat(np.arange(x0, x1, dtype=np.float32)[None], y1 - y0, 0)
    picture[y0:y1, x0:x1] = cv2.remap(picture, columns, source, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


def _close(picture: np.ndarray, part: dict, corner: tuple, size: float, opening: float) -> None:
    """An open mouth on the skin that was painted under it. It closes column by column towards its own line, so its corners stay."""
    if opening >= 1:
        return
    x0, y0, x1, y1 = (round((v - corner[i % 2]) * size) for i, v in enumerate(part["box"]))
    wide, high = x1 - x0, y1 - y0
    skin, lips = (cv2.resize(_read(Path(part[key])), (wide, high), interpolation=cv2.INTER_AREA if size < 1 else cv2.INTER_LINEAR) for key in ("skin", "lips" if opening > 0 else "line"))
    if opening > 0:
        middle = (np.interp(np.arange(wide), np.linspace(0, wide - 1, len(part["middle"])), part["middle"]) - part["box"][1]) * size
        columns, rows = np.meshgrid(np.arange(wide, dtype=np.float32), np.arange(high, dtype=np.float32))
        lips = cv2.remap(lips, columns, (middle + (rows - middle) / opening).astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    a, b, c, d = max(0, x0), max(0, y0), min(picture.shape[1], x1), min(picture.shape[0], y1)
    place = picture[b:d, a:c, :3].astype(np.float32)
    for patch in (skin, lips):
        patch = patch[b - y0:d - y0, a - x0:c - x0].astype(np.float32)
        place += (patch[..., :3] - place) * patch[..., 3:] / 255
    picture[b:d, a:c, :3] = place.round().clip(0, 255).astype(np.uint8)


def _open_mouth(picture: np.ndarray, part: dict, opening: float) -> None:
    """The inside of a mouth that the artist drew closed: straight at the lip, round at the chin."""
    turn = np.linspace(0, math.pi, 40)
    x = part["x"] + part["w"] / 2 * np.cos(turn)
    y = part["y"] - 0.06 * part["h"] + 0.8 * part["h"] * opening * np.sin(turn)
    outline = np.round(np.stack([x, y], 1) * 16).astype(np.int32)
    for key, default, line in (("inside", "#5a1420", 0), ("ink", "#1c1418", max(2, round(0.05 * part["w"])))):
        r, g, b = (int(part.get(key, default).lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
        colour = (b, g, r, 255)[:picture.shape[2]]
        if line:
            cv2.polylines(picture, [outline], True, colour, line, cv2.LINE_AA, 4)
        else:
            cv2.fillPoly(picture, [outline], colour, cv2.LINE_AA, 4)


# ---- effects

GAMMA = 2.2                                             # Blender mixes light, this renderer mixes finished colours


def _tinted(colour: str, alpha: float) -> str:
    """What Blender makes of middle grey under this colour. The renderer multiplies the picture by twice its tint colour."""
    parts = (int(colour.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4))
    return "#" + "".join(f"{round(255 * ((1 - alpha) * 0.5 ** GAMMA + alpha * part ** GAMMA) ** (1 / GAMMA)):02x}" for part in parts)


def _effects(shot: Shot, art: ShotArt, zoom: float, aspect: float) -> list[dict]:
    view, result = View(shot, art, aspect), []
    behind_first = sorted(art.layers, key=lambda layer: -layer.depth)
    for number, wish in enumerate(shot.params.get("fx", [])):
        kind, at = wish["type"], round(wish["at"] * FPS) / FPS
        made = {"type": kind, "at": at, "dur": max(1, round(wish["dur"] * FPS)) / FPS, "seed": wish.get("seed", shot.seed * 1000 + number)}
        if "colour" in wish:
            made["color"] = wish["colour"]
        x, y = view.on_screen(view.at(at), wish.get("x", view.at(at)[0]), wish.get("y", view.at(at)[1]), 0.0)[:2]
        if kind in ("rain", "snow", "embers", "dust"):
            made |= {"density": wish.get("amount", 1.0), "wind": wish.get("wind", 0.0)}
        elif kind == "speed_lines":
            made |= {"mode": "lateral" if "angle" in wish else "radial", "center": [x, y], "inner": wish.get("gap", 0.3),
                     "density": wish.get("count", 70) / 110, "opacity": wish.get("alpha", 0.85)}
        elif kind == "flash":
            made["opacity"] = wish.get("strength", 0.9)
        elif kind == "shake":
            made["amount"] = wish.get("power", 1.0) / zoom
        elif kind == "glow":
            # There is only a bloom over the whole frame here, so a lamp counts by the part of the frame that it lights.
            made["amount"] = 0.5 * wish.get("strength", 0.8) * min(1.0, 2 * wish.get("r", 200) / view.at(at)[2])
        elif kind == "light_rays":
            made |= {"x": x, "amount": 1.5 * wish.get("strength", 0.28)}
        elif kind == "tint":
            made |= {"amount": 1.0, "color": _tinted(wish.get("colour", "#203060"), wish.get("alpha", 0.3))}
        elif kind == "vignette":
            made["amount"] = 0.9 * (1 - (1 - wish.get("alpha", 0.45)) ** (1 / GAMMA))       # 0.9 fits the two shapes to each other
        elif kind != "impact":
            continue                                    # smoke and smear are not known to this renderer
        further = [layer.id for layer in behind_first if layer.depth > wish.get("depth", -1)]
        if wish.get("layer") == "back" or ("depth" in wish and 0 < len(further) < len(behind_first)):
            made["behind"] = further[-1] if "depth" in wish else behind_first[0].id
        result.append(made)
    return result
