"""Stage 7: the shot plan. Speech sets the time, faces and the reader's notes set the view, and each panel's action happens once."""
import math
from dataclasses import dataclass, field

import yaml
from pydantic import ValidationError

from animecreator import files, screen, stages
from animecreator.animate import motions
from animecreator.art import canvas, layers
from animecreator.schema import PanelNote, Planned, Shot
from animecreator.sound import sfx
from animecreator.stages import Stage
from animecreator.story import tiers

FPS = 24
BEFORE, BETWEEN, AFTER = 0.20, 0.18, 0.30               # seconds around the lines
MOST, MOST_WITH_ACTION, SHORTEST = 7.0, 5.0, 1.5        # seconds of speech in one shot
WORDLESS = (1.6, 4.0)
NARROWEST = 900                                         # pixels of the art across the picture. Less gets blurred at 1920
CLOSER = 1.5                                            # small panels: so much closer than the whole. Two cuts of 1.22 always fit in, so every cut can show another view
FASTEST = 0.45                                          # of the view's width in a second, on the way from one place to the next
LONG = 1.2                                              # a picture that is so much longer than the view is seen from end to end
FAMILY = {"hit": ("explosion", "impact", "crash", "pop", "thunder", "glass", "splash"), "move": ("whoosh", "wind")}


@dataclass
class Item:
    """Something that takes time: a line, a part of a long line, or a drawn sound word."""
    id: str
    seconds: float
    speaker: str = ""
    emotion: str = "neutral"
    mouth: list = field(default_factory=list)
    word: str = ""                                      # the sound of a drawn word
    since: float = 0.0                                  # a later part of a long line begins here
    more: bool = False                                  # the line goes on in the next shot
    inner: bool = False                                 # thought or told, so nobody's lips move


@dataclass
class Draft:
    """A shot before its views are known."""
    items: list[Item]
    kind: str = "speech"                                # speech, action, impact, path, look
    look: tuple | None = None                           # who is seen while someone else speaks


def frames(seconds: float) -> float:
    return math.ceil(seconds * FPS - 1e-6) / FPS


# ---- what belongs to which shot

def _parts(item: Item) -> list[Item]:
    """A very long line is cut where the speaker makes a pause."""
    if item.word or item.seconds <= MOST:
        return [item]
    count = math.ceil(item.seconds / (MOST - 1.5))
    pauses = [at + 0.03 for (at, state), (after, _) in zip(item.mouth, [*item.mouth[1:], [item.seconds, ""]]) if state == "closed" and after - at > 0.07]
    cuts = [0.0]
    for number in range(1, count):
        wanted = item.seconds * number / count
        near = [at for at in pauses if abs(at - wanted) < 1.8 and at > cuts[-1] + 1.5]
        cuts.append(min(near, key=lambda at: abs(at - wanted)) if near else wanted)
    ends = [*cuts[1:], item.seconds]
    return [Item(item.id, end - start, item.speaker, item.emotion, item.mouth, since=start, more=end < item.seconds, inner=item.inner) for start, end in zip(cuts, ends)]


def _grouped(items: list[Item], lead: float, heads: dict, view: float) -> list[list[Item]]:
    """Lines that share a shot. A new one starts when it gets too long, or when the next speaker is somewhere else."""
    groups, long = [], lead
    for item in items:
        for part in _parts(item):
            last = groups[-1][-1] if groups else None
            limit = MOST_WITH_ACTION if lead > BEFORE and len(groups) == 1 else MOST
            apart = last and last.speaker != part.speaker and last.speaker in heads and part.speaker in heads and math.dist(heads[last.speaker], heads[part.speaker]) > 0.35 * view
            if not groups or last.more or part.since or apart or long + BETWEEN + part.seconds > limit:
                groups.append([])
                long = lead if len(groups) == 1 else BEFORE
            groups[-1].append(part)
            long += BETWEEN + part.seconds
    return groups


class Panel:
    """One panel on its way to one or more shots."""

    def __init__(self, project, panel: dict, note: PanelNote, beat: dict, items: list[Item], number: int, direction: str = "ltr"):
        self.aspect = screen.of(project).aspect
        self.tall = self.aspect < 1
        self.note, self.beat, self.number, self.id = note, beat, number, panel["id"]
        self.place = canvas.of(panel, note, self.aspect)
        folder = project.folder / "art" / panel["id"]
        self.art, about = files.read_json(folder / "layers.json"), files.read_json(folder / "about.json")
        self.mouths = about.get("mouths", {})
        self.loose, self.soft, self.known = set(about["cut"]), set(about["soft"]), {layer["id"] for layer in self.art["layers"]}
        self.people, self.drawn = layers.names(note.figures), {layer["id"]: layer["box"] for layer in self.art["layers"] if layer["role"] == "front"}
        self.w, self.h = self.place.width, self.place.height
        self.widest = min(self.w, self.h * self.aspect)
        self.narrowest = min(NARROWEST * min(1, self.aspect), self.widest / CLOSER)
        self.looks = [self.place.point(*spot) for spot in note.look]
        self.heads = {}
        for name, figure in self.people:
            if figure.head:
                self.heads.setdefault(figure.who, self.place.point(*figure.head))
        self.faces = [(*self.place.point(*figure.head), 0.85 * self._head(figure)) for _, figure in self.people if figure.head]
        self.lead = motions.lead(note, self.loose)
        self.items = items
        self.axis, self.backwards = (1, False) if self.widest == self.w else (0, direction == "rtl")
        self.length = (self.w / self.widest, self.h / (self.widest / self.aspect))[self.axis]        # in views
        self.far = self.length > LONG and note.camera == "auto" and not (note.look or self.heads or self.lead or note.impact)
        self.strikes = bool(note.impact) and any(figure.motion == "strike" and name in self.loose for name, figure in self.people)

    # ---- views: (x, y, width)

    def fit(self, x: float, y: float, w: float) -> tuple[float, float, float]:
        w = min(self.widest, max(self.narrowest, w))
        return min(max(x, w / 2), self.w - w / 2), min(max(y, w / self.aspect / 2), self.h - w / self.aspect / 2), w

    def _head(self, figure) -> float:
        """From the middle of the head to the neck, in pixels."""
        box = self.place.box(figure.box)
        return math.dist(self.place.point(*figure.head), self.place.point(*figure.neck)) if figure.neck else 0.17 * (box[3] - box[1])

    def face(self, who: str, close: bool) -> tuple | None:
        """The head and shoulders of a person, or from the waist up."""
        for name, figure in self.people:
            if figure.who == who and figure.head:
                head = self.place.point(*figure.head)
                size = self._head(figure)
                if self.tall:                           # the face in the upper half, because the words are below
                    w = min(self.widest, max(self.narrowest, (4.4 if close else 6.2) * size))
                    return self.fit(head[0], head[1] + 0.2 * w, w)
                w = min(self.widest, max(self.narrowest, (7 if close else 11) * size))
                return self.fit(head[0], head[1] + (0.03 if close else 0.08) * w, w * (1 if close else 1.05))
        return None

    def whole(self, x: float | None = None, y: float | None = None, part: float = 1.0) -> tuple:
        return self.fit(self.w / 2 if x is None else x, self.h / 2 if y is None else y, part * self.widest)

    def spot(self, spot, part: float = 0.55) -> tuple:
        return self.fit(spot[0], spot[1], part * self.widest)

    # ---- shots

    def drafts(self) -> list[Draft]:
        note, free = self.note, self.note.camera == "auto"
        groups = _grouped(self.items, max(BEFORE, self.lead), self.heads, self.widest)
        result = [Draft(group) for group in groups]
        if not groups:
            if self.far:
                return [Draft([], "path") for _ in range(min(4, math.ceil((self.length - 1) / 2.2)))]
            if self.lead or note.impact:
                return [Draft([], "action")]
            if len(self.looks) >= 3 and note.camera != "hold":
                return [Draft([], "path"), Draft([], "look", self.looks[-1])]
            return [Draft([], "path")]
        if self.lead:
            result[0].kind = "action"
        elif note.impact:
            result.insert(0, Draft([], "impact"))
        if free and len(self.looks) >= 2:
            last, speaker = result[-1], self.heads.get(result[-1].items[-1].speaker)
            away = math.dist(self.looks[-1], speaker) if speaker else 0
            if away > 0.3 * self.widest:
                if len(last.items) > 1 and not last.items[-1].since and sum(item.seconds for item in last.items[:-1]) > 1.0:
                    result.append(Draft([last.items.pop()], "speech", self.looks[-1]))
                elif away > 0.45 * self.widest:
                    result.append(Draft([], "look", self.looks[-1]))
        return result

    def timed(self, draft: Draft, first: bool, last: bool) -> tuple[float, list[tuple[Item, float]]]:
        """The length of a shot, and when each of its items begins."""
        if draft.kind == "impact":
            return frames(1.9), []
        if not draft.items:
            busy = 0.4 if self.note.mood in ("tense", "action") else 0.0
            wanted = {"action": self.lead + 1.1, "look": 2.3 if len(self.items) == 0 else 1.9, "path": 2.8 - busy + 0.6 * max(0, len(self.looks) - 1) + 0.4 * self.note.key}[draft.kind]
            return frames(max(min(WORDLESS[1], max(WORDLESS[0], wanted)), self.way() if first else 0.0)), []
        carried = draft.items[0].since > 0
        t, starts = 0.0 if carried else max(BEFORE, self.lead) if draft.kind == "action" else BEFORE, []
        for item in draft.items:
            starts.append((item, t - item.since))
            t += item.seconds + BETWEEN
        t -= BETWEEN
        if draft.items[-1].more:
            return frames(t), starts
        way = self.way() if first else 0.0
        quiet = AFTER + (0.8 if draft.look is not None and last else 0.0)       # a look at who listens needs a moment
        return frames(max(SHORTEST, t + quiet, way)), starts

    def stops(self) -> list:
        """The places that a camera move goes through. The last look of a panel without words gets its own shot."""
        return self.looks[:-1] if len(self.looks) >= 3 and not self.items else self.looks

    def way(self) -> float:
        """The seconds that the camera needs for its way through the picture."""
        if self.note.camera not in ("left", "right", "up", "down") or self.far:
            return 0.0
        views = [self.spot(stop, 0.8) for stop in self.stops()]
        far = [math.dist(a[:2], b[:2]) / b[2] for a, b in zip(views, views[1:])]
        return min(MOST, 1.0 + len(far) * max(far) / FASTEST) if far else 0.0      # every part of the way takes as long as the longest

    def views(self, draft: Draft, number: int, count: int, seconds: float, before: tuple | None) -> list[dict]:
        """Camera keys. `before` is the last view of this panel's shot before."""
        note, looks = self.note, self.looks or ([next(iter(self.heads.values()))] if self.heads else [[self.w / 2, self.h / 2]])
        speakers = [item.speaker for item in draft.items if item.speaker in self.heads]
        if draft.kind == "action" and self.strikes:
            return self._strike(seconds, speakers)
        if draft.kind == "impact":
            x, y, w = self.spot(self.place.point(*note.impact), 0.42)
            return _keys((0, self.fit(x, y, 1.03 * w)), (0.62, self.fit(x, y, w)), (0.98, self.fit(x, y, 1.2 * w), "out"), (seconds, self.fit(x, y, 1.23 * w)))
        if self.far:
            return self._along(number, count, seconds)
        if draft.look is not None:
            start = self.spot(draft.look, 0.52)
            start = self._other(start, before)
            return _keys((0, start), (seconds, self._closer(start, 0.93), "linear"))
        directed = number == 0 or draft.kind == "path" or (number == 1 and note.impact)
        if directed and note.camera != "auto":
            return self._directed(looks, speakers, seconds, before)
        if number == 0:
            return self._opening(looks, speakers, seconds, count)
        if len(set(speakers)) > 1:                      # both of them
            places = [self.heads[who] for who in dict.fromkeys(speakers)]
            wide = max(p[0] for p in places) - min(p[0] for p in places)
            start = self.fit(sum(p[0] for p in places) / len(places), sum(p[1] for p in places) / len(places), max(1.9 * wide, 0.5 * self.widest))
        elif speakers:
            start = self.face(speakers[0], close=number % 2 == 0 or count == 2)
        else:
            start = self.spot(looks[min(number, len(looks) - 1)], 0.62)
        start = self._other(self.fit(start[0], start[1], 1.04 * start[2]), before)
        return _keys((0, start), (seconds, self._closer(start, 0.93), "linear"))

    def with_words(self, keys: list[dict], words: list[tuple], before: tuple | None, held: bool) -> list[dict]:
        """A drawn sound word is seen whole while it is heard. `held`: the view must not change before the word."""
        boxes = [(self.drawn[f"sfx_{item.id}"], t) for item, t in words if f"sfx_{item.id}" in self.drawn]
        if not boxes:
            return keys
        x0, y0, x1, y1 = (pick(box[i] for box, _ in boxes) for i, pick in enumerate((min, min, max, max)))
        start, stops = min(t for _, t in boxes), []
        for key in keys:
            x, y, w = view = key["x"], key["y"], key["w"]
            if not held or key["t"] >= start:
                w = min(self.widest, max(w, 1.08 * (x1 - x0), 1.08 * self.aspect * (y1 - y0)))
                x = min(max(x, x1 + 0.03 * w - w / 2), x0 - 0.03 * w + w / 2)
                y = min(max(y, y1 + 0.03 * w - w / self.aspect / 2), y0 - 0.03 * w + w / self.aspect / 2)
                view = self.fit(x, y, w)
            stops.append((key["t"], view, key["ease"]))
        return keys if before and not _differ(before, stops[0][1]) else _keys(*stops)

    def _cut(self, view: tuple, air: float = 1.0) -> bool:
        """True when a side of the view goes through a face."""
        x, y, w = view
        return any(y - w / self.aspect / 2 < b + r and b - r < y + w / self.aspect / 2 and min(abs(x - w / 2 - a), abs(x + w / 2 - a)) < air * r for a, b, r in self.faces)

    def with_faces(self, keys: list[dict], before: tuple | None, speakers: list[str]) -> list[dict]:
        """A tall view shows a narrow part of the drawing. It goes a little aside, or takes in more or less, until every face is whole or not there."""
        if not self.tall or not self.faces:
            return keys
        stops = []
        for number, key in enumerate(keys):
            view = (key["x"], key["y"], key["w"])
            if self._cut(view):
                main = [self.heads[who] for who in speakers if who in self.heads] or [min(self.faces, key=lambda face: abs(face[0] - view[0]))]
                others = [self.fit(view[0] + 0.015 * step * view[2], view[1], size * view[2]) for size in (1, 1.12, 1.25, 1.4, 1.6, 2, 0.9, 0.8, 0.7) for step in range(-50, 51)]
                fits = [v for v in others if all(abs(face[0] - v[0]) < v[2] / 2 for face in main) and (number or not before or _differ(before, v))]
                good = [v for v in fits if not self._cut(v)] or [v for v in fits if not self._cut(v, 0.89)]
                view = min(good, key=lambda v: abs(v[0] - view[0]) + 0.8 * abs(v[2] - view[2]), default=view)
            stops.append((key["t"], view, key["ease"]))
        return _keys(*stops)

    def _closer(self, view: tuple, part: float) -> tuple:
        """A slow move in, or out where the view cannot get any closer."""
        x, y, w = view
        return self.fit(x, y, part * w if part * w >= 0.94 * self.narrowest else w / part) if w / part <= self.widest or part * w >= 0.94 * self.narrowest else self.fit(x + 0.05 * w, y, w)

    def _other(self, view: tuple, before: tuple | None) -> tuple:
        """A cut inside a panel needs a view that clearly differs, or it looks like a mistake."""
        if before is None or _differ(before, view):
            return view
        x, y, w = view
        for width, dx in ((0.76 * before[2], 0), (1.3 * before[2], 0), (0.62 * self.widest, 0), (self.widest, 0), (self.narrowest, 0), (w, 0.3), (w, -0.3), (0.8 * w, 0.35), (0.8 * w, -0.35)):
            other = self.fit(x + dx * width, y, width)
            if _differ(before, other):
                return other
        return view

    def _along(self, number: int, count: int, seconds: float) -> list[dict]:
        """Nobody said what matters in a long picture, so its shots go from one end to the other."""
        w = self.widest if number % 2 == 0 else self.widest / 1.3

        def at(part: float) -> tuple:
            part = 1 - part if self.backwards else part
            half = (w / 2, w / self.aspect / 2)[self.axis]
            place = half + part * ((self.w, self.h)[self.axis] - 2 * half)
            return self.fit(*((self.w / 2, place) if self.axis else (place, self.h / 2)), w)
        return _keys((0, at(number / count)), (seconds, at((number + 1) / count)))

    def _opening(self, looks: list, speakers: list, seconds: float, count: int) -> list[dict]:
        """First the place, then the person."""
        who = self.heads.get(speakers[0]) if speakers else looks[-1]
        wide = self.whole(who[0], who[1])
        if speakers and self.looks and seconds >= 2.8 and math.dist(looks[0], who) > 0.28 * self.widest:
            start, end = self.spot(looks[0], 0.6), self.face(speakers[0], close=False)
            return _keys((0, start), (0.75, self.fit(*start[:2], 0.98 * start[2])), (1.75, end), (seconds, self._closer(end, 0.95), "linear"))
        if count == 1 and speakers and seconds > 2.2:
            end = self.face(speakers[0], close=False)
            if len(set(speakers)) == 1 and end[2] < 0.8 * wide[2]:
                end = self.fit(end[0], end[1], max(end[2], 0.66 * wide[2]))
                return _keys((0, wide), (seconds, end))
        if not speakers and len(looks) > 1 and math.dist(looks[0], looks[-1]) > 0.2 * self.widest:
            stops = looks[:-1] if len(looks) >= 3 else looks
            part = 0.62 if self.widest > 1500 else 0.8
            if len(stops) > 1:
                return _keys((0, self.spot(stops[0], part)), *((0.35 + (seconds - 0.8) * i / (len(stops) - 1), self.spot(stop, part)) for i, stop in enumerate(stops[1:], 1)), (seconds, self.fit(*self.spot(stops[-1], part)[:2], 0.96 * part * self.widest), "out"))
        return _keys((0, wide), (seconds, self.fit(who[0], who[1], 0.92 * wide[2]), "linear"))

    def _directed(self, looks: list, speakers: list, seconds: float, before: tuple | None) -> list[dict]:
        """The camera move that the reader asked for."""
        way, focus = self.note.camera, self.heads.get(speakers[0]) if speakers else looks[-1]
        wide, near = self.whole(focus[0], focus[1]), self.fit(focus[0], focus[1], max(0.62 * self.widest, self.narrowest))
        stops = self.stops() or looks
        if way == "hold":
            return _keys((0, wide), (seconds, self.fit(wide[0], wide[1], 0.965 * wide[2]), "linear"))
        if way == "push":
            return _keys((0, self._other(wide, before)), (seconds, near))
        if way == "pull":
            return _keys((0, self._other(near, before)), (seconds, wide))
        part = 0.56 if self.widest > 1500 else 0.8
        if way == "reveal":
            start = self._other(self.spot(looks[0], part), before)
            return _keys((0, start), (min(0.6, 0.2 * seconds), self.fit(*start[:2], 0.98 * start[2])), *((0.6 + (seconds - 1.2) * i / (len(looks) - 1), self.spot(stop, part + (0.86 - part) * i / (len(looks) - 1))) for i, stop in enumerate(looks[1:], 1)),
                         (seconds, self.spot(looks[-1], 0.9)))
        if len(stops) > 1:
            return _keys((0, self.spot(stops[0], 0.8)), (0.4, self.spot(stops[0], 0.79), "in"), *((0.4 + (seconds - 1.0) * i / (len(stops) - 1), self.spot(stop, 0.8)) for i, stop in enumerate(stops[1:], 1)), (seconds, self.spot(stops[-1], 0.77), "out"))
        dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[way]
        view = 0.72 * self.widest
        return _keys((0, self.fit(self.w / 2 - dx * self.w, self.h / 2 - dy * self.h, view) if dx else self.fit(focus[0], self.h / 2 - dy * self.h, view)),
                     (seconds, self.fit(self.w / 2 + dx * self.w, self.h / 2, view) if dx else self.fit(focus[0], self.h / 2 + dy * self.h, view)))

    def _strike(self, seconds: float, speakers: list) -> list[dict]:
        """Close and held while the blow is drawn back; everything opens up when it lands."""
        fighter = next(figure for name, figure in self.people if figure.motion == "strike" and name in self.loose)
        x0, y0, x1, y1 = self.place.box(fighter.box)
        x, y = self.place.point(*fighter.head) if fighter.head else ((x0 + x1) / 2, (y0 + y1) / 2)
        close, hit = self.fit(x, y + 40, max(self.narrowest, 0.4 * self.widest)), motions.HIT
        rest = self.heads.get(speakers[0]) if speakers else (self.w / 2, self.h / 2)
        return _keys((0, close), (hit - 0.08, self.fit(close[0], close[1], 0.92 * close[2]), "in"), (hit + 0.09, self.fit(close[0], close[1], 0.92 * close[2]), "linear"), (hit + 0.42, self.whole(), "out"),
                     (seconds, self.whole(rest[0], rest[1], 0.88)))


def _keys(*stops) -> list[dict]:
    result = []
    for t, view, *ease in stops:
        if result and t <= result[-1]["t"] + 0.02:
            continue
        result.append({"t": round(t, 3), "x": round(view[0], 1), "y": round(view[1], 1), "w": round(view[2], 1), "ease": ease[0] if ease else "in_out"})
    if len(result) > 1 and all(abs(result[0][key] - result[-1][key]) < 1 for key in "xyw"):
        result[-1]["w"] = round(0.97 * result[-1]["w"], 1)          # there is always a little life in the camera
    return result


def _differ(a: tuple, b: tuple) -> bool:
    return max(a[2], b[2]) / min(a[2], b[2]) >= 1.22 or abs(a[0] - b[0]) >= 0.27 * b[2] or abs(a[1] - b[1]) >= 0.27 * b[2]


# ---- sound

def _sounds(note: PanelNote, made: list[tuple]) -> None:
    """The reader's sounds lie where they were wished, but a blow is heard in the frame in which it is seen. `made`: (shot, acting)."""
    left, total = list(note.sounds), sum(shot["seconds"] for shot, _ in made)
    for shot, acting in made:
        for family, at in acting.events:
            fitting = [sound for sound in left if sound.kind in FAMILY[family]]
            if fitting:
                left.remove(fitting[0])
            sound = fitting[0] if fitting else None
            shot["sounds"].append({"kind": sound.kind if sound else FAMILY[family][1 if family == "hit" else 0], "at": round(at * FPS) / FPS, "gain": sound.gain if sound else -3.0})
    for sound in left:
        t = sound.at * total
        for shot, _ in made:
            if t < shot["seconds"] - 0.05 or shot is made[-1][0]:
                shot["sounds"].append({"kind": sound.kind, "at": round(min(t, shot["seconds"] - 0.1) * FPS) / FPS, "gain": sound.gain})
                break
            t -= shot["seconds"]
    for shot, _ in made:
        shot["sounds"].sort(key=lambda sound: sound["at"])
        bright = [fx["at"] for fx in shot["params"]["fx"] if fx["type"] in ("flash", "impact")]
        for sound in shot["sounds"]:                    # lightning is seen as well
            if sound["kind"] == "thunder" and all(abs(sound["at"] - at) > 0.6 for at in bright) and sound["at"] + 0.3 < shot["seconds"]:
                shot["params"]["fx"].append({"type": "flash", "at": sound["at"], "dur": 0.25, "colour": "#e4ecff", "strength": 0.4})
                bright.append(sound["at"])


# ---- the plan

def _made(panel: Panel, scene: dict, fade: bool) -> list[dict]:
    note, drafts, before, result, after = panel.note, panel.drafts(), None, [], 0.0
    acting_shot = next((i for i, draft in enumerate(drafts) if draft.kind in ("action", "impact")), 0)
    for number, draft in enumerate(drafts):
        seconds, starts = panel.timed(draft, number == 0, number == len(drafts) - 1)
        if draft.items and draft.items[0].since:        # exactly where the shot before was cut
            starts[0] = (starts[0][0], -after)
        lines = [(item, round(t, 3)) for item, t in starts if not item.word]
        words = [(item, t) for item, t in starts if item.word]
        after = seconds - lines[-1][1] if lines else 0.0
        keys = panel.views(draft, number, len(drafts), seconds, before)
        views = [(key["x"], key["y"], key["w"]) for key in keys]
        if before and not _differ(before, views[0]):    # a move that was asked for begins where the shot before ended
            keys = _keys((0, panel._other(views[0], before)), *((key["t"], view, key["ease"]) for key, view in zip(keys[1:], views[1:])))
        keys = panel.with_words(panel.with_faces(keys, before, [item.speaker for item in draft.items]), words, before, draft.kind in ("action", "impact"))
        before = (keys[-1]["x"], keys[-1]["y"], keys[-1]["w"])
        said = [motions.Said("" if item.inner else item.speaker, t, item.seconds + item.since, item.mouth, item.emotion) for item, t in lines]
        shot_seed = 10 * panel.number + number + 1
        acting = motions.direct(note, panel.place, panel.loose, panel.soft, motions.Moment(
            seconds, number == acting_shot, said, before, [(f"sfx_{item.id}", t) for item, t in words if f"sfx_{item.id}" in panel.known], shot_seed))
        for name, wish in acting.cast.items():          # the skin and the lips that the art step made
            if "mouth" in wish.get("points", {}):
                wish["points"]["mouth"].update(panel.mouths.get(name, {}))
        rest = {name: round((keys[0][name] + keys[-1][name]) / 2, 1) for name in "xyw"}
        part, who = keys[-1]["w"] / panel.widest, next((item.speaker for item, _ in lines), "")
        action, last = note.action or "The picture is seen for a moment and stays as it was drawn.", number == len(drafts) - 1
        result.append(({
            "id": f"sh_{panel.id[2:]}_{number + 1}", "number": 0, "panels": [panel.id], "beats": [panel.beat["id"]], "function": note.function or "shows what happens next",
            "start": f"The view shows {'the place' if number == 0 else who or 'the picture'}.", "action": action,
            "end": action.split(";")[-1].strip() if last else f"{who or 'The action'} has finished and the view rests.", "size": "wide" if part >= 0.8 else "medium" if part >= 0.5 else "close",
            "seconds": round(seconds, 5), "lines": [{"id": item.id, "at": t} for item, t in lines], "sounds": [{"kind": item.word, "at": round(t, 3), "gain": 0.0} for item, t in words],
            "mood": note.mood, "bed": note.bed or "none", "transition": "fade" if fade and number == 0 else "cut", "camera": keys, "params": {"rest": rest, "cast": acting.cast, "fx": acting.fx},
            "seed": shot_seed, "art_size": [panel.w, panel.h], "key": note.key and number == acting_shot}, acting))
    _sounds(note, result)
    return [shot for shot, _ in result]


def _items(project) -> dict[str, list[Item]]:
    """What takes time in each panel, in the order in which it is read."""
    script, voices = stages.effective(project, "script"), {voice["id"]: voice for voice in project.read("voice")["lines"]}
    read, reading = {text["id"]: text for text in stages.effective(project, "read")["texts"]}, stages.effective(project, "reading")["texts"]
    order, found = {note["id"]: number for number, note in enumerate(reading)}, {}
    inner = {note["id"] for note in reading if note["kind"] in ("thought", "narration")}
    for line in script["lines"]:
        if not line["cut"]:
            voice = voices[line["id"]]
            found.setdefault(line["beat"], []).append((order.get(line["text_ids"][0], -1), Item(line["id"], voice["seconds"], line["speaker"], line["emotion"], voice["mouth"], inner=line["text_ids"][0] in inner)))
    for note in reading:
        if note["kind"] == "sfx" and note["id"] in read:
            text = read[note["id"]]
            kind = sfx.for_word(text["source_text"], text["source_lang"]) or sfx.for_word(note["english"] or "", "en")
            if kind:
                found.setdefault(f"b_{text['panel']}", []).append((order[note["id"]], Item(note["id"], 1.9 if kind == "rooster" else 0.6, word=kind)))
    return {beat: [item for _, item in sorted(items, key=lambda pair: pair[0])] for beat, items in found.items()}


def run(project) -> None:
    reading, script, items = stages.effective(project, "reading"), stages.effective(project, "script"), _items(project)
    notes, beats = {note["id"]: note for note in reading["panels"]}, {panel: beat for beat in script["beats"] for panel in beat["panels"]}
    scenes, plan, before, read = {scene["id"]: scene for scene in script["scenes"]}, [], None, stages.effective(project, "read")
    for number, panel in enumerate(sorted(read["panels"], key=lambda panel: panel["order"]), 1):
        beat = beats[panel["id"]]
        scene = scenes[beat["scene"]]
        fade = before is not None and before["id"] != scene["id"] and before["time"] != scene["time"]
        plan += _made(Panel(project, panel, PanelNote(**notes[panel["id"]]), beat, items.get(beat["id"], []), number, read["direction"]), scene, fade)
        before = scene
    shots = [Planned(**{**shot, "number": number}) for number, shot in enumerate(plan, 1)]
    for shot in shots:
        shot.risk, shot.tier = tiers.score(shot), tiers.choose(shot, {})
    text = yaml.safe_dump({"title": project.settings["title"], "fps": FPS, "shots": [shot.model_dump(mode="json") for shot in shots]}, sort_keys=False, allow_unicode=True, width=180)
    files.write_text(project.folder / "shots.yaml", text)


def validate(plan: list[Planned], project) -> list[str]:
    """What is wrong with a plan, with the shot and the field. An empty list is a good plan."""
    problems, voices, aspect = [], {voice["id"]: voice["seconds"] for voice in project.read("voice")["lines"]}, screen.of(project).aspect
    script = stages.effective(project, "script")
    started = [line.id for shot in plan for line in shot.lines if line.at >= 0]
    problems += [f"line {line['id']} is in {started.count(line['id'])} shots" for line in script["lines"] if not line["cut"] and started.count(line["id"]) != 1]
    problems += [f"beat {beat['id']} is in no shot" for beat in script["beats"] if not any(beat["id"] in shot.beats for shot in plan)]
    for shot, after in zip(plan, [*plan[1:], None]):
        problems += [f"{shot.id}: {name} is empty" for name in ("function", "start", "action", "end") if not getattr(shot, name).strip()]
        goes_on = {line.id for line in after.lines if line.at < 0} if after else set()
        lines = sorted(((line.at, line.at + voices.get(line.id, 0), line.id) for line in shot.lines))
        problems += [f"{shot.id}: seconds is {shot.seconds:.2f}, but line {id} ends at {end:.2f}" for _, end, id in lines if end > shot.seconds + 0.02 and id not in goes_on]
        problems += [f"{shot.id}: lines {a[2]} and {b[2]} are spoken at the same time" for a, b in zip(lines, lines[1:]) if b[0] < a[1] - 0.02]
        for key in shot.camera:
            if not (key.w / 2 - 2 <= key.x <= shot.art_size[0] - key.w / 2 + 2 and key.w / aspect / 2 - 2 <= key.y <= shot.art_size[1] - key.w / aspect / 2 + 2):
                problems.append(f"{shot.id}: camera looks past the picture at {key.t} s")
        if after and shot.panels == after.panels and not _differ(*((key.x, key.y, key.w) for key in (shot.camera[-1], after.camera[0]))):
            problems.append(f"{after.id}: camera shows almost the same as the shot before")
        try:
            Shot(id=shot.id, seconds=shot.seconds, camera=shot.camera, cadence=shot.cadence, params=shot.params, seed=shot.seed)
        except ValidationError as error:
            problems.append(f"{shot.id}: params: {error.errors()[0]['msg']}")
    return problems


def check(project) -> list[str]:
    return validate([Planned(**shot) for shot in stages.effective(project, "shots")["shots"]], project)


STAGE = Stage("shots", 6, inputs=("read.json", "reading.json", "script.json", "voice.json", "art"), outputs=("shots.yaml",), run=run, check=check, settings=("aspect",))
