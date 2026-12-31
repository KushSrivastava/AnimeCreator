"""The shapes of the data that stages hand to each other."""
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

EFFECTS = ("speed_lines", "impact", "flash", "shake", "rain", "snow", "embers", "dust", "smoke", "glow", "light_rays", "tint",
           "vignette", "smear")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CameraKey(Strict):
    """Where the camera looks at time `t`: the middle of the view and its width, in pixels of the art."""
    t: float = 0.0
    x: float
    y: float
    w: float = Field(gt=0)
    roll: float = 0.0                                   # degrees
    ease: Literal["linear", "in", "out", "in_out", "hold"] = "in_out"    # how this key is reached


class Layer(Strict):
    """One picture of a shot. Depth 0 is the main plane, 1 lies twice as far away, -0.3 is nearer than the main plane."""
    id: str
    png: Path
    depth: float = Field(0.0, gt=-0.8, le=20)
    box: tuple[float, float, float, float]              # where the picture lies on the art: x0, y0, x1, y1
    role: Literal["plate", "cast", "front"] = "plate"

    @model_validator(mode="after")
    def _box_has_a_size(self):
        if self.box[2] <= self.box[0] or self.box[3] <= self.box[1]:
            raise ValueError(f"layer {self.id} has an empty box {self.box}")
        return self


class ShotArt(Strict):
    width: int
    height: int
    layers: list[Layer] = Field(min_length=1)


class Shot(Strict):
    """What happens in a shot. Tier B and tier C both render from this."""
    id: str
    seconds: float = Field(gt=0, le=60)
    template: str = "parallax"
    camera: list[CameraKey] = Field(min_length=1)
    cadence: Literal[1, 2, 3] = 2                       # characters get a new drawing on every nth frame
    params: dict[str, Any] = {}
    seed: int = 1

    @model_validator(mode="after")
    def _effects_are_known_and_safe(self):
        effects = self.params.get("fx", [])
        unknown = [fx.get("type") for fx in effects if fx.get("type") not in EFFECTS or not {"at", "dur"} <= fx.keys()]
        if unknown:
            raise ValueError(f"shot {self.id}: effect {unknown[0]} is not known or has no `at` and `dur`")
        # Fast flashing can harm people with epilepsy. An impact and the one flash right after it count as one. All in frames.
        bright = sorted((round(fx["at"] * 24), max(1, round(fx["dur"] * 24)), fx["type"]) for fx in effects if fx["type"] in ("flash", "impact"))
        start, impact_end = -8, None
        for at, long, kind in bright:
            if kind == "impact" and long > 2:
                raise ValueError(f"shot {self.id}: the impact at {at / 24:.2f} s lasts longer than two frames")
            if not (kind == "flash" and impact_end is not None and 0 <= at - impact_end <= 1):
                if at - start < 8:
                    raise ValueError(f"shot {self.id}: two flashes start within a third of a second, at {start / 24:.2f} and {at / 24:.2f} s")
                start = at
            impact_end = at + long if kind == "impact" else None
        return self


class BlenderJob(Strict):
    shot: str
    width: int = 1920
    height: int = 1080
    fps: int = 24
    frames: int = Field(gt=0)
    samples: int = 1                                    # effects bring their own soft edges
    cadence: int = 2
    template: str = "parallax"                          # a file in blender/templates, or a .py file of the project
    art: tuple[int, int]                                # size of the art that boxes and camera are measured on
    layers: list[Layer]
    camera: list[CameraKey]
    params: dict[str, Any] = {}
    seed: int = 1


class RenderResult(Strict):
    frames: int
    drawn: int                                          # frames that were calculated; the others were equal and copied
    seconds: float
    seconds_per_frame: float
    peak_mb: float
    restarts: int = 0

# ---- a project

RIGHTS = ("own", "licensed", "public-domain", "personal-use")
ENGLISH_VOICE = r"^(af|am|bf|bm)_[a-z]+$"
Id = Field(pattern=r"^[A-Za-z0-9_.-]+$")


class Settings(Strict):
    """`project.json`. The defaults live in config/default.toml."""
    title: str
    source: str
    source_digest: str
    rights: Literal["own", "licensed", "public-domain", "personal-use"]
    credit: str = ""
    direction: Literal["auto", "rtl", "ltr", "strip"]
    source_lang: Literal["auto", "ja", "ko", "zh", "en"]
    aspect: Literal["16:9", "9:16"]
    subtitles: Literal["burn", "soft"]
    share_pages: bool
    kaggle: bool = False                                # shots of tier A may come from a video model on Kaggle
    reader: Literal["handoff", "none", "gemini", "openrouter", "ollama"]
    narrator: str = Field(pattern=ENGLISH_VOICE)
    voices: dict[str, Annotated[str, Field(pattern=ENGLISH_VOICE)]] = {}        # speaker id -> a voice that a person chose
    music: bool
    end_card: float = Field(ge=0, le=15)
    skip_pages: list[int] = []
    draft: bool = False                                 # 1280 x 720, to look at

class Page(Strict):
    id: str = Id
    file: str
    number: int
    name: str
    width: int
    height: int


class Panel(Strict):
    id: str = Id
    page: str
    bbox: tuple[int, int, int, int]
    order: int                                          # in the whole comic
    borderless: bool = False


class TextItem(Strict):
    """One piece of lettering. `kind` and `speaker` come from rules first, then from a reader, and a person has the last word."""
    id: str = Id
    page: str
    panel: str
    bbox: tuple[int, int, int, int]
    kind: Literal["speech", "thought", "narration", "sfx", "sign"]
    order: float                                        # a person puts something between 3 and 4 with 3.5
    source_text: str
    source_lang: Literal["ja", "ko", "zh", "en"]
    confidence: float
    lines: list[tuple[int, int, int, int]] = []
    bubble: tuple[int, int, int, int] | None = None
    speaker: str = ""
    sure: bool = True                                   # false: a person should look at it


class Read(Strict):
    """`read.json`"""
    direction: Literal["rtl", "ltr", "strip"]
    pages: list[Page]
    panels: list[Panel]
    texts: list[TextItem]


# ---- the story

Emotion = Literal["neutral", "happy", "angry", "sad", "afraid", "surprised", "tired", "teasing", "whisper", "shout"]
Mood = Literal["calm", "happy", "funny", "tense", "action", "sad", "eerie"]
Motion = Literal["still", "talk", "sit", "sleep", "think", "lean", "tremble", "hover", "fly", "run", "fall", "strike", "recoil", "jump", "laugh", "shout",
                 "enter_left", "enter_right", "drop_in", "drop_through", "rise", "dive", "tumble", "sway"]
Air = Literal["snow", "rain", "embers", "dust", "smoke", "fire", "wind"]
Bed = Literal["none", "room", "wind", "rain", "fire", "forest", "night", "sea", "city", "crowd", "swamp", "cave", "snow"]
Per = Annotated[float, Field(ge=-50, le=1050)]          # thousandths of the panel's width or height
Spot = tuple[Per, Per]
Area = tuple[Per, Per, Per, Per]                        # x0, y0, x1, y1


class Eye(Strict):
    """The white of an eye or a drawn mouth: its middle and its size."""
    x: Per
    y: Per
    w: Per
    h: Per


class Mouth(Eye):
    drawn: Literal["open", "closed"] = "open"


class Loose(Strict):
    """Hair, cloth, a tail: it swings around `root`."""
    root: Spot
    tip: Spot
    width: Per = 0


class Figure(Strict):
    """Someone or something in a panel that can move by itself. Only `who` and `box` are needed."""
    who: str
    box: Area
    head: Spot | None = None                            # the middle of the face
    neck: Spot | None = None
    chest: Spot | None = None
    mouth: Mouth | None = None
    eyes: list[Eye] = []
    loose: list[Loose] = []
    motion: Motion = "still"
    layer: Literal["auto", "cut", "soft"] = "auto"          # cut: comes loose from the background; soft: is bent a little in its place
    depth: Literal["front", "near", "middle", "far"] = "middle"
    outline: list[list[Spot]] = []                      # drawn by hand where the automatic cut-out fails
    plus: list[list[Spot]] = []                         # parts that the automatic cut-out misses
    minus: list[list[Spot]] = []                        # what does not belong to it: the background that is seen between an arm and the body
    stays: list[list[Spot]] = []                        # things close beside it that stay where they are when it moves


class Light(Strict):
    x: Per
    y: Per
    r: Per
    colour: str = Field("#ffd890", pattern="^#[0-9a-fA-F]{6}$")
    strength: float = Field(0.4, ge=0, le=1)
    flicker: float = Field(0.0, ge=0, le=1)
    rays: float | None = None                           # beams go this way, in degrees: 0 right, 90 down


class Sound(Strict):
    kind: str
    at: float = Field(0.0, ge=0, le=1)                  # when in the panel's time: 0 at the start, 1 at the end
    gain: float = Field(0.0, ge=-30, le=12)


class Behind(Strict):
    """A thing that goes on behind a balloon. Its colours are taken from the part of it that can be seen, so the outline must hold some of that too."""
    outline: list[Spot] = Field(min_length=2)           # two points are only a line
    line: Per = 0                                       # how wide its drawn edge is. 0: a soft edge without a line
    ink: str = Field("#1c1418", pattern="^#[0-9a-fA-F]{6}$")


class PanelNote(Strict):
    """What a panel shows and does. Everything but the id may be left out."""
    id: str
    place: str = ""
    time: str = ""
    mood: Mood = "calm"
    function: str = ""                                  # why the story needs it
    action: str = ""                                    # what is seen to happen, with the state in which it ends
    figures: list[Figure] = []
    air: list[Air] = []
    lights: list[Light] = []
    smoke: list[Spot] = []                              # where smoke or steam rises
    crop: Area | None = None                            # the picture itself, where the panel's box holds more than that
    erase: list[list[Spot]] = []                        # outlines of what goes together with the lettering, such as the ribbon of a caption
    behind: list[Behind] = []                           # what was hidden by balloons, from far to near, where the painting model only smears
    bed: Bed | None = None                              # what is heard all the time in this place
    sounds: list[Sound] = []
    impact: Spot | None = None                          # where a blow lands
    look: list[Spot] = []                               # where the eye goes, in this order
    camera: Literal["auto", "push", "pull", "left", "right", "up", "down", "hold", "reveal"] = "auto"
    key: bool = False                                   # one of the most important pictures of the film


class TextNote(Strict):
    id: str
    kind: Literal["speech", "thought", "narration", "sfx", "sign"]
    speaker: str = ""
    english: str = ""                                   # needed for other languages. Empty: the lettering is right as it was read
    emotion: Emotion = "neutral"
    box: Area | None = None                             # where the lettering is, if the box in the list does not hold all of it
    keep: bool = False                                  # spoken, and it stays in the picture: a screen, a letter, a sign that is read aloud


class Person(Strict):
    id: str = Id
    name: str
    look: str = ""
    marks: list[str] = []
    role: str = ""
    age: Literal["child", "young", "adult", "old"] = "adult"
    gender: Literal["female", "male", "other"] = "other"
    speech_style: str = ""


class Term(Strict):
    source: str
    english: str
    say: str = ""                                       # how it is spoken, in English letters
    type: Literal["name", "place", "technique", "term"] = "term"


class Story(Strict):
    """What a reader answers about some pages."""
    cast: list[Person] = []
    glossary: list[Term] = []
    texts: list[TextNote] = []                          # in the order in which they are read
    panels: list[PanelNote] = []
    so_far: str = ""                                    # the story up to here, in a few sentences


class Card(Person):
    """A person of `cast.json`: with a voice."""
    voice: str = Field(pattern=ENGLISH_VOICE)
    speed: float = Field(1.0, ge=0.6, le=1.5)
    pitch: float = Field(1.0, ge=0.7, le=1.4)
    crops: list[dict] = []                              # {panel, box}: where to see this person


class Line(Strict):
    id: str = Id
    text_ids: list[str] = Field(min_length=1)
    beat: str
    speaker: str
    source_text: str
    source_lang: str
    text_en: str
    say: str = ""                                       # a person's correction for the voice only, the subtitle keeps text_en
    emotion: Emotion = "neutral"
    cut: bool = False                                   # a person left this line out


class Scene(Strict):
    id: str = Id
    place: str
    time: str
    mood: Mood


class Beat(Strict):
    id: str = Id
    scene: str
    panels: list[str]
    function: str
    action: str


class Script(Strict):
    """`script.json`"""
    scenes: list[Scene]
    beats: list[Beat]
    lines: list[Line]
    silent: list[str] = []                              # balloons without letters, such as "!!"
    problems: list[str] = []                            # lettering that is not spoken or was hard to read, for a person to look at


# ---- the plan

class LineAt(Strict):
    id: str
    at: float                                           # seconds from the start of the shot; before 0: it began in the shot before


class SoundAt(Strict):
    kind: str
    at: float
    gain: float = 0.0


class Planned(Strict):
    """A shot of `shots.yaml`. Places are pixels of the panel's prepared art, times are seconds."""
    id: str = Id
    number: int
    panels: list[str] = Field(min_length=1)
    beats: list[str]
    function: str                                       # why the film needs it
    start: str
    action: str
    end: str                                            # an action without an end is not a shot
    size: Literal["wide", "medium", "close"]
    seconds: float = Field(gt=0, le=60)
    lines: list[LineAt] = []
    sounds: list[SoundAt] = []
    mood: Mood = "calm"
    bed: Bed = "none"
    transition: Literal["cut", "fade"] = "cut"          # how it begins. fade: time has passed
    template: str = "parallax"
    camera: list[CameraKey] = Field(min_length=1)
    cadence: Literal[1, 2, 3] = 2
    params: dict[str, Any] = {}
    seed: int = 1
    art_size: tuple[int, int]
    key: bool = False
    risk: int = 0
    tier: Literal["A", "B", "C"] = "B"
