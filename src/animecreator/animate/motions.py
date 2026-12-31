"""What a figure does, turned into keys for its layer. Every action winds up, travels fast, holds and settles in the drawn pose.

A figure that came loose from the background may travel. A soft patch is only bent a little in its place. What was left in the
picture does not move at all.
"""
import math
from dataclasses import dataclass, field

import numpy as np

from animecreator.art import layers
from animecreator.art.canvas import Canvas
from animecreator.schema import Figure, PanelNote

HIT = 0.96                                              # a strike winds up until then
DROP, PASSED = 1.0, 1.5                                 # something falls through the picture between these times
LEAD = {"strike": 1.5, "run": 0.95, "enter_left": 1.1, "enter_right": 1.1, "drop_in": 1.2, "drop_through": 1.9, "jump": 1.0, "rise": 1.3}    # seconds before the first word
IN_AIR = {"fly", "dive", "fall", "recoil", "run", "tumble"}
VIGNETTE = {"calm": 0.22, "happy": 0.15, "funny": 0.2, "tense": 0.4, "action": 0.35, "sad": 0.35, "eerie": 0.42}


@dataclass(frozen=True)
class Said:
    speaker: str
    at: float                                           # in this shot; before 0 for a line that goes on from the shot before
    seconds: float
    mouth: list
    emotion: str = "neutral"


@dataclass
class Moment:
    """What the planner knows about a shot."""
    seconds: float
    acts: bool                                          # the action of the panel happens in this shot
    said: list[Said]
    view: tuple[float, float, float]                    # where the camera ends: x, y, width
    words: list[tuple[str, float]] = field(default_factory=list)      # layers with a drawn sound word, and when it is heard
    seed: int = 1


@dataclass
class Acting:
    cast: dict = field(default_factory=dict)
    fx: list = field(default_factory=list)
    events: list = field(default_factory=list)          # ("hit" or "move", time): what a sound belongs to


def lead(note: PanelNote, loose: set) -> float:
    """How long the panel's action takes before anyone speaks."""
    return max([LEAD.get(figure.motion, 0.0) for name, figure in layers.names(note.figures) if name in loose], default=0.0)


def direct(note: PanelNote, place: Canvas, loose: set, soft: set, shot: Moment) -> Acting:
    acting, people = Acting(), layers.names(note.figures)
    struck = shot.acts and note.impact is not None and any(figure.motion == "strike" and name in loose for name, figure in people)
    passes = shot.acts and any(figure.motion == "drop_through" and name in loose for name, figure in people)
    for number, (name, figure) in enumerate(people):
        if name in loose | soft:
            actor = _Actor(name, figure, note, place, shot, name in loose, shot.seed * 100 + number, acting)
            acting.cast[name] = actor.wish(struck, passes)
    _surroundings(note, place, shot, acting, bool(loose))
    if struck:
        _blow(note, place, shot, acting)
    elif shot.acts and note.impact and shot.seconds > 1.0:
        x, y = place.point(*note.impact)
        acting.events.append(("hit", 0.7))
        acting.fx += [{"type": "speed_lines", "at": 0.7, "dur": 0.42, "x": x, "y": y, "count": 54, "gap": 0.32, "alpha": 0.5, "colour": "#fffbe8"},
                      {"type": "shake", "at": 0.7, "dur": 0.45, "power": 1.1}]
    for name, at in shot.words:
        acting.cast[name] = _word(at)
    acting.fx += [{"type": "shake", "at": round(line.at, 3), "dur": 0.35, "power": 0.5} for line in shot.said if line.emotion == "shout" and line.at > 0]
    return acting


def _key(t: float, x=0.0, y=0.0, rot=0.0, sx=1.0, sy=1.0, ease="in_out") -> dict:
    return {"t": round(t, 3), "x": round(x, 1), "y": round(y, 1), "rot": round(rot, 2), "sx": round(sx, 4), "sy": round(sy, 4), "ease": ease}


class _Actor:
    def __init__(self, name: str, figure: Figure, note: PanelNote, place: Canvas, shot: Moment, loose: bool, seed: int, acting: Acting):
        self.name, self.figure, self.note, self.place, self.shot, self.loose, self.acting = name, figure, note, place, shot, loose, acting
        self.x0, self.y0, self.x1, self.y1 = place.box(figure.box)
        self.high, self.middle = self.y1 - self.y0, ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)
        self.rng = np.random.default_rng(seed)
        self.beat = float(self.rng.uniform(0, 2 * math.pi))
        self.said = [line for line in shot.said if line.speaker and line.speaker == figure.who and self.name == figure.who]
        self.gain = 1.0 if loose else 0.5

    def wish(self, struck: bool, passes: bool) -> dict:
        motion, wish = self.figure.motion, {}
        breath, sway = {"sleep": (0.012, 0), "tremble": (0.003, 0), "sway": (0.006, 0.014), "strike": (0.006, 0), "still": (0.005, 0.003)}.get(motion, (0.007, 0.005))
        if motion in IN_AIR:
            breath, sway = 0, 0
        wish |= {"breath": round(min(9, breath * self.high) * (1 if self.loose else 0.7), 2), "sway": round(min(10, sway * self.high) * self.gain, 2)}
        if points := self._points():
            wish["points"] = points
        if strands := self._strands():
            wish["strands"] = strands
        if motion == "tremble":
            wish["flow"] = [{"amp": round(min(2.0, 0.0035 * self.high), 2), "scale": round(0.55 * self.high), "speed": 5.1}]
            wish["blink"] = []                          # a stare
        if motion == "sleep":
            wish["cadence"] = 3
        if "head" in points and "neck" in points:
            wish["head"] = self._nods()
        if "mouth" in points and (mouth := self._mouth()):
            wish["mouth"] = mouth
        keys, extra = self._travel(struck, passes)
        if keys:
            wish["move"] = _clean(keys)
        return wish | extra

    # ---- small life

    def _points(self) -> dict:
        found, place = {}, self.place
        for name in ("head", "neck", "chest"):
            if spot := getattr(self.figure, name):
                found[name] = place.point(*spot)

        def part(eye):
            (x, y), (w, h) = place.point(eye.x, eye.y), place.size(eye.w, eye.h)
            return {"x": x, "y": y, "w": w, "h": h}
        if self.figure.mouth:
            found["mouth"] = {**part(self.figure.mouth), "drawn": self.figure.mouth.drawn}
        if self.figure.eyes:
            found["eyes"] = [part(eye) for eye in self.figure.eyes]
        return found

    def _strands(self) -> list[dict]:
        amp, speed = 0.05, 0.7
        if self.figure.motion in IN_AIR:
            amp, speed = 0.09, 1.7
        elif self.figure.motion == "sleep":
            amp, speed = 0.015, 0.3
        elif "wind" in self.note.air or self.note.bed == "wind":
            amp, speed = 0.075, 1.2
        result = []
        for loose in self.figure.loose:
            root, tip = self.place.point(*loose.root), self.place.point(*loose.tip)
            long = math.dist(root, tip)
            if long > 1:
                wide = self.place.size(loose.width, 0)[0] if loose.width else 0.35 * long
                result.append({"root": root, "tip": tip, "width": round(max(8, wide), 1), "amp": round(amp * self.gain, 4), "speed": round(speed * float(self.rng.uniform(0.85, 1.15)), 3)})
        return result

    def _nods(self) -> list[dict]:
        """Who speaks moves the head with the words. Who listens has one small change of attitude."""
        keys, size = [{"t": 0.0, "roll": 0, "turn": 0, "nod": 0}], self.gain * (1.2 if self.figure.motion in ("talk", "shout", "laugh") else 0.8)
        for line in self.said:
            t, side = max(0.05, line.at + 0.1), float(self.rng.choice([-1, 1]))
            while t < min(self.shot.seconds, line.at + line.seconds - 0.2):
                keys.append({"t": round(t, 3), "roll": round(size * side * float(self.rng.uniform(1.2, 3.4)), 2), "turn": round(size * float(self.rng.uniform(-1, 4)), 2), "nod": round(size * float(self.rng.uniform(-2.5, 3)), 2)})
                side, t = -side, t + float(self.rng.uniform(0.42, 0.72))
            keys.append({"t": round(max(t, line.at + line.seconds + 0.15), 3), "roll": 0, "turn": round(size, 2), "nod": 0})
        if not self.said and self.figure.motion not in ("sleep", "tremble", "still"):
            slow = -2.2 if self.figure.motion == "think" else 1.8
            keys += [{"t": round(0.35 * self.shot.seconds, 3), "roll": 0, "turn": 0, "nod": 0}, {"t": round(0.35 * self.shot.seconds + 0.8, 3), "roll": round(slow * size, 2), "turn": round(1.5 * size, 2), "nod": round(1.2 * size, 2)}]
        return _clean(keys)

    def _mouth(self) -> list:
        closed = self.figure.mouth.drawn == "closed"
        if not self.said:
            return [[0.0, "closed"]] if closed else []
        first = self.said[0].at
        states = [[0.0, "open" if not closed and self.figure.motion in ("recoil", "laugh") and first > 0.5 else "closed"]]
        for line in self.said:
            for at, state in line.mouth:
                t = round(line.at + at, 3)
                if t <= 0:
                    states[0][1] = state
                elif t < self.shot.seconds:
                    states.append([t, state])
        return states

    # ---- actions

    def _facing(self) -> float:
        """Which way a figure moves: hair and cloth trail behind it, and the head goes first."""
        trail = sum(loose.root[0] - loose.tip[0] for loose in self.figure.loose)
        ahead = (self.figure.head[0] - (self.figure.box[0] + self.figure.box[2]) / 2) if self.figure.head else 0
        return -1.0 if (trail or ahead) < 0 else 1.0

    def _travel(self, struck: bool, passes: bool) -> tuple[list, dict]:
        motion, high, t_end = self.figure.motion, self.high, self.shot.seconds
        if self.loose and self.shot.acts and motion in LEAD:
            return getattr(self, f"_{motion}")()
        if motion == "recoil":
            if struck and self.loose:
                return self._thrown()
            if self.shot.acts:
                return self._flinch(1.22 if passes else 0.45), {}
        if motion in ("fly", "dive", "hover", "recoil", "run", "rise", "fall") and self.loose:
            size, period, turn = {"fly": (0.022, 1.6, 1.8), "dive": (0.02, 1.2, 2.2), "fall": (0.02, 1.3, 2.5)}.get(motion, (0.011, 2.6, 0.9))
            size = min(24.0, size * high)
            keys = [_key(t, 0.7 * size * math.sin(2 * math.pi * t / period / 1.7 + self.beat), size * math.sin(2 * math.pi * t / period + self.beat), turn * math.sin(2 * math.pi * t / period - 0.8 + self.beat))
                    for t in np.arange(0, t_end + period / 4, period / 4)]
            if motion in ("fly", "dive"):
                angle = 0 if motion == "fly" else 58
                self.acting.fx.append({"type": "speed_lines", "at": 0, "dur": t_end, "angle": angle, "count": 20, "alpha": 0.3, "colour": "#ffffff"})
            return keys, {"drag": 0.05, "pivot": list(self.middle)}
        if motion == "tumble" and self.loose:
            back = -self._facing() * 0.03 * self.place.width
            return [_key(t, back * (2 * t / t_end - 1), 0.05 * high * math.sin(5 * t), 13 * math.sin(4.6 * t + self.beat)) for t in np.arange(0, t_end + 0.2, 0.2)], {"pivot": list(self.middle)}
        if motion == "laugh":
            size = min(6.0 if self.loose else 4.0, 0.008 * high)
            return [_key(i / 7, 0, -size * (i % 2), 0, 1, 1 + 0.006 * (i % 2)) for i in range(int(t_end * 7) + 2)], {}
        if motion == "shout":
            return self._burst(), {}
        if motion == "lean":
            turn = 1.0 * self.gain * self._facing()
            return [_key(0), _key(0.4 * t_end), _key(min(t_end, 0.4 * t_end + 0.7), 0, 0, turn)], {}
        return [], {}

    def _burst(self) -> list:
        """A breath in, then the whole body goes into the shout."""
        push, keys = 0.022 if self.loose else 0.012, [_key(0)]
        for at in [line.at for line in self.said if line.at > 0] or [0.45]:
            keys += [_key(max(0.02, at - 0.2)), _key(at - 0.02, 0, 0, 0, 1 + 0.5 * push, 1 - push), _key(at + 0.1, 0, 0, 0, 1 - 0.4 * push, 1 + push, "out"), _key(at + 0.6, 0, 0, 0, 1, 1 + 0.25 * push)]
        return keys

    def _flinch(self, at: float) -> list:
        size, way = min(0.03 * self.high, 24) if self.loose else min(0.011 * self.high, 12), -self._facing()
        turn = way * (3.5 if self.loose else 1.0)
        return [_key(0), _key(at), _key(at + 0.13, way * size, -0.3 * size, turn, 1, 0.985, "out"), _key(at + 0.6, 0.8 * way * size, -0.2 * size, 0.8 * turn), _key(at + 1.3, 0.4 * way * size, 0, 0.3 * turn)]

    def _strike(self) -> tuple[list, dict]:
        aim, start = self.place.point(*(self.note.impact or (500, 500))), self.place.point(*self.figure.head) if self.figure.head else self.middle
        way = np.array(aim, float) - start
        way = way / max(1.0, float(np.linalg.norm(way)))
        side, far = 1.0 if way[0] >= 0 else -1.0, min(60.0, 0.05 * self.high)
        back, on = -far * way, 0.85 * far * way
        keys = [_key(0), _key(HIT - 0.21, back[0], back[1], 5 * side, 1.02, 0.97), _key(HIT - 0.04, 1.1 * back[0], 1.1 * back[1], 6 * side, 1.02, 0.96), _key(HIT + 0.08, on[0], on[1], -5 * side, 0.99, 1.04, "out"),
                _key(HIT + 0.74), _key(HIT + 1.84, 0.12 * far, -0.1 * far, side), _key(HIT + 3.0, 0, 0.08 * far, -0.5 * side)]
        pivot = np.array(self.middle) - way * 0.35 * min(self.high, self.x1 - self.x0)
        return keys, {"pivot": [round(float(v), 1) for v in pivot]}

    def _thrown(self) -> tuple[list, dict]:
        aim = np.array(self.place.point(*self.note.impact), float) - self.middle
        side = 1.0 if aim[0] >= 0 else -1.0
        gone = {"sx": 0.001, "sy": 0.001}
        start = _key(HIT, 0.5 * aim[0], 0.5 * aim[1] + 0.22 * self.high, 48 * side, 0.7, 0.7, "hold")
        keys = [_key(0, **gone), _key(HIT - 0.02, **gone, ease="hold"), start, _key(HIT + 0.46, -0.03 * aim[0], -0.06 * self.high, -9 * side, 1.05, 1.05, "out"), _key(HIT + 0.94)]
        keys += [_key(t, 8 * math.sin(1.9 * t), -14 * math.sin(2.6 * (t - HIT - 0.94)), 2.4 * math.sin(2.1 * (t - HIT - 0.94))) for t in np.arange(HIT + 1.5, self.shot.seconds + 0.6, 0.6)]
        self.acting.fx.append({"type": "smear", "layer": self.name, "at": HIT + 0.04, "dur": 0.4, "lag": 0.07})
        self.acting.events.append(("move", HIT + 0.08))
        return keys, {"pivot": [round(v, 1) for v in self.middle], "drag": 0.06}

    def _off(self, way: float) -> float:
        """How far to the side the figure is out of the picture. It comes from behind its back."""
        return -self.x1 - 30 if way > 0 else self.place.width - self.x0 + 30

    def _run(self) -> tuple[list, dict]:
        way = self._facing()
        off = self._off(way)
        self.acting.events.append(("move", 0.34))
        self.acting.fx += [{"type": "smear", "layer": self.name, "at": 0.34, "dur": 0.36, "lag": 0.06}, {"type": "speed_lines", "at": 0.34, "dur": 0.42, "angle": 0, "count": 34, "alpha": 0.5, "colour": "#fffaf0"}]
        high = min(20.0, 0.02 * self.high)
        keys = [_key(0, off), _key(0.34, off, ease="hold"), _key(0.66, 0.045 * self.high * way, -high, 3 * way, 1.02, 0.99, "out"), _key(1.02)]
        keys += [_key(t, 0, -0.5 * high * math.sin(2.4 * (t - 1.02)), 0.8 * math.sin(2.4 * (t - 1.02))) for t in np.arange(1.5, self.shot.seconds + 0.5, 0.5)]
        return keys, {"pivot": [round(v, 1) for v in self.middle], "drag": 0.05}

    def _enter(self, way: float) -> tuple[list, dict]:
        off = self._off(way)
        self.acting.events.append(("move", 0.2))
        return [_key(0, off), _key(0.15, off, ease="hold"), _key(0.95, 0.012 * self.high * way, 0, 1.2 * way, ease="out"), _key(1.3)], {}

    def _enter_left(self) -> tuple[list, dict]:
        return self._enter(1.0)

    def _enter_right(self) -> tuple[list, dict]:
        return self._enter(-1.0)

    def _drop_in(self) -> tuple[list, dict]:
        off = -self.y1 - 30
        self.acting.events.append(("hit", 0.75))
        self.acting.fx += [{"type": "smear", "layer": self.name, "at": 0.45, "dur": 0.3, "lag": 0.05}, {"type": "shake", "at": 0.75, "dur": 0.4, "power": 1.2}]
        return [_key(0, 0, off), _key(0.42, 0, off, ease="hold"), _key(0.75, 0, 0, 0, 0.98, 1.05, "in"), _key(0.84, 0, 0, 0, 1.06, 0.9, "out"), _key(1.05, 0, 0, 0, 0.99, 1.02), _key(1.25)], {}

    def _drop_through(self) -> tuple[list, dict]:
        above, below = -self.y1 - 30, self.place.height - self.y0 + 30
        self.acting.events += [("move", DROP), ("hit", PASSED + 0.33)]
        self.acting.fx += [{"type": "smear", "layer": self.name, "at": DROP, "dur": PASSED - DROP, "lag": 0.045}, {"type": "shake", "at": PASSED + 0.33, "dur": 0.55, "power": 1.6}]
        return [_key(0, 0, above, -12), _key(DROP, 0, above, -12, ease="hold"), _key(PASSED, 0, below, 14, ease="linear"), _key(PASSED + 0.1, 0, 2 * below, 14)], {"pivot": list(self.middle), "cadence": 1}

    def _jump(self) -> tuple[list, dict]:
        up = -min(90.0, 0.12 * self.high)
        self.acting.events += [("move", 0.38), ("hit", 0.92)]
        return [_key(0), _key(0.35, 0, 0, 0, 1.03, 0.94), _key(0.6, 0, up, 0, 0.98, 1.04, "out"), _key(0.7, 0, 1.03 * up), _key(0.92, 0, 0, 0, 0.99, 1.03, "in"), _key(1.0, 0, 0, 0, 1.03, 0.95, "out"), _key(1.25)], {}

    def _rise(self) -> tuple[list, dict]:
        off = self.place.height - self.y0 + 30
        self.acting.events.append(("move", 0.2))
        return [_key(0, 0, off), _key(0.15, 0, off, ease="hold"), _key(1.05, 0, -0.02 * self.high, ease="out"), _key(1.4)], {}


def _clean(keys: list[dict]) -> list[dict]:
    """In order, and one key for each moment."""
    found = {}
    for key in sorted(keys, key=lambda key: key["t"]):
        found[key["t"]] = key
    return list(found.values())


def _word(at: float) -> dict:
    """A drawn sound word jumps out when it is heard, trembles, and stays."""
    gone, at = {"sx": 0.001, "sy": 0.001}, max(0.05, at)
    return {"breath": 0, "sway": 0, "move": _clean([_key(0, **gone), _key(at, **gone, ease="hold"), _key(at + 0.1, 0, 0, -2, 1.14, 1.14, "out"), _key(at + 0.26)]), "flow": [{"amp": 1.6, "scale": 160, "speed": 4.6}]}


def _blow(note: PanelNote, place: Canvas, shot: Moment, acting: Acting) -> None:
    x, y = place.point(*note.impact)
    acting.events.append(("hit", HIT))
    acting.fx += [{"type": "tint", "at": 0, "dur": HIT, "colour": "#140a16", "alpha": 0.34}, {"type": "impact", "at": HIT, "dur": 0.084, "x": x, "y": y}, {"type": "flash", "at": HIT + 0.09, "dur": 0.21, "colour": "#fff8e6", "strength": 0.75},
                  {"type": "shake", "at": HIT + 0.09, "dur": 0.9, "power": 2.2}, {"type": "speed_lines", "at": HIT + 0.17, "dur": 0.5, "x": x, "y": y, "count": 60, "gap": 0.3, "alpha": 0.45, "colour": "#fff6d8"}]


def _surroundings(note: PanelNote, place: Canvas, shot: Moment, acting: Acting, loose: bool) -> None:
    """Air, light, fire and smoke. They go on for the whole shot."""
    all_, wide = {"at": 0, "dur": shot.seconds}, shot.view[2]
    behind = 0.9 * layers.BEHIND if loose else 0.01
    for light in note.lights:
        x, y = place.point(light.x, light.y)
        r = place.size(light.r, 0)[0]
        acting.fx.append({"type": "glow", **all_, "x": x, "y": y, "r": max(30.0, r), "colour": light.colour, "strength": round(0.75 * light.strength, 3), "flicker": light.flicker, "depth": behind})
        if light.rays is not None:
            acting.fx.append({"type": "light_rays", **all_, "x": x, "y": y, "angle": light.rays, "spread": 30, "length": round(0.65 * place.width), "strength": round(0.6 * light.strength, 3), "depth": behind})
    amounts = {"snow": {"amount": 1.0, "wind": -0.05}, "rain": {"amount": 1.0, "wind": -0.08}, "embers": {"amount": 1.2, "speed": 1.5}, "dust": {"amount": 0.7}}
    acting.fx += [{"type": kind, **all_, **amounts[kind]} for kind in dict.fromkeys(note.air) if kind in amounts]
    for spot in note.smoke:
        x, y = place.point(*spot)
        acting.fx.append({"type": "smoke", **all_, "x": x, "y": y, "size": round(0.019 * wide, 1), "rise": round(0.12 * wide, 1), "way": [-0.2, -1], "alpha": 0.38, "depth": behind - 0.005, "count": 10, "life": 3})
    if "fire" in note.air:
        acting.cast["plate"] = {"breath": 0, "sway": 0, "grid": 110, "flow": [{"amp": 12, "scale": 210, "speed": 1.5, "dir": [0.25, -1], "mask": "fire.png"}, {"amp": 5, "scale": 80, "speed": 2.2, "dir": [-0.2, -1], "mask": "fire.png"}]}
    acting.fx.append({"type": "vignette", **all_, "alpha": VIGNETTE[note.mood]})
