"""Stage 10: clips, sound, subtitles and the credit become one film. A new film takes the place of the old one only when it is complete."""
import math
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from animecreator import files, images, jobs, screen, stages, timeline
from animecreator.animate import clips
from animecreator.animate import stage as animate
from animecreator.art import canvas
from animecreator.errors import AppError
from animecreator.schema import PanelNote, Planned
from animecreator.sound import mix
from animecreator.stages import Stage

FPS = timeline.FPS
HOLD, LEAST = 0.3, 0.8                                  # seconds that a subtitle stays after its words, and at least
OUT, IN = 7, 8                                          # frames that a picture takes to become black, and to come back
WARNING = "This film was made from pages marked for personal use. Do not publish or share it: you have not said that you may."
FONTS = Path("C:/Windows/Fonts")
CLOCK = ("-video_track_timescale", "24000")             # FFmpeg joins clips only when they all count time in the same steps, and else drops pictures
LOOK = ("-c:v", "libx264", "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv")


@dataclass(frozen=True)
class Cue:
    line: str
    start: float
    end: float
    text: str                                           # one or two lines
    top: bool = False                                   # above, because a face is below
    told: bool = False                                  # the narrator speaks
    boxed: bool = False                                 # on a dark strip, because there is lettering behind it


def name(project) -> str:
    return project.folder.name + ("-draft" if animate.is_draft(project) else "")


# ---- subtitles

def wrap(text: str, wide: int = screen.WIDE.letters) -> list[str] | None:
    """One line, or two of about the same length. None: it is too long for one subtitle."""
    if len(text) <= wide:
        return [text]
    cuts = [m.start() for m in re.finditer(" ", text) if m.start() <= wide and len(text) - m.start() - 1 <= wide]
    if not cuts:
        return None
    best = min(cuts, key=lambda at: abs(at - (len(text) - at)) - 8 * (text[at - 1] in ",.!?;:…"))
    return [text[:best], text[best + 1:]]


def split(text: str, wide: int = screen.WIDE.letters) -> list[list[str]]:
    """The subtitles for a line. They end where a sentence or a part of it ends, if they can."""
    words = [word[i:i + wide] for word in text.split() for i in range(0, len(word), wide)]
    result = []
    while words:
        rest = " ".join(words)
        if wrap(rest, wide):
            return [*result, wrap(rest, wide)]
        most = max(n for n in range(1, len(words)) if wrap(" ".join(words[:n]), wide))

        def worth(n: int) -> float:
            end = words[n - 1][-1]
            left = len(" ".join(words[n:]))
            return n / most + (0.6 if end in ".!?…" else 0.35 if end in ",;:" else 0) - (0.5 if left < 14 else 0)
        best = max(range(max(1, most // 3), most + 1), key=worth)
        result.append(wrap(" ".join(words[:best]), wide))
        words = words[best:]
    return result


def cues(project) -> list[Cue]:
    times, voices = timeline.of(project), {line["id"]: line for line in project.read("voice")["lines"]}
    lines = {line["id"]: line for line in stages.effective(project, "script")["lines"]}
    heads, signs, result, form = _heads(project), _signs(project), [], screen.of(project)
    for id, at in times.lines():
        long, parts = voices[id]["seconds"], split(lines[id]["text_en"], form.letters)
        sizes = np.cumsum([0] + [sum(map(len, part)) for part in parts]) / sum(sum(map(len, part)) for part in parts) * long
        mouth = voices[id]["mouth"]
        pauses = [a for (a, state), (b, _) in zip(mouth, mouth[1:]) if state == "closed" and b - a > 0.07]
        starts = [0.0, *(min([p for p in pauses if abs(p - t) < 0.6] or [t], key=lambda p: abs(p - t)) for t in sizes[1:-1])]      # a new subtitle comes in a pause
        for number, part in enumerate(parts):
            end = starts[number + 1] if number + 1 < len(parts) else max(long + HOLD, LEAST)
            top = _covers(times, heads, at + (starts[number] + end) / 2, form)
            boxed = any(_on_words(times, signs, at + t, part, top, form) for t in np.linspace(starts[number], end, 5))
            result.append(Cue(id, at + starts[number], at + end, "\n".join(part), top, lines[id]["speaker"] == "narrator", boxed))
    scenes = [*(times.starts[shot.id] / FPS for shot in times.shots if shot.transition == "fade"), times.seconds - times.card / FPS]
    return [Cue(**{**asdict(cue), "end": min([cue.end, *([after.start] if after else []), *(at for at in scenes if at > cue.start + LEAST / 2)])}) for cue, after in zip(result, [*result[1:], None])]


def _heads(project) -> dict[str, list[tuple]]:
    """Where faces are on the art of each panel: middle and half height."""
    panels, found = {panel["id"]: panel for panel in stages.effective(project, "read")["panels"]}, {}
    for raw in stages.effective(project, "reading")["panels"]:
        if raw["id"] in panels:
            note = PanelNote(**raw)
            place = canvas.of(panels[raw["id"]], note, screen.of(project).aspect)
            for figure in note.figures:
                if figure.head:
                    head, box = place.point(*figure.head), place.box(figure.box)
                    size = math.dist(head, place.point(*figure.neck)) if figure.neck else 0.17 * (box[3] - box[1])
                    found.setdefault(raw["id"], []).append((*head, size))
    return found


def _signs(project) -> dict[str, list[list]]:
    """Where lettering stays in the art of each panel."""
    read, reading, found = stages.effective(project, "read"), stages.effective(project, "reading"), {}
    panels, notes = {panel["id"]: panel for panel in read["panels"]}, {note["id"]: note for note in reading["panels"]}
    stay = {text["id"] for text in reading.get("texts", []) if text.get("keep") or text["kind"] == "sign"}
    for text in read.get("texts", []):
        if text["id"] in stay and text["panel"] in panels and text["panel"] in notes:
            place, box = canvas.of(panels[text["panel"]], PanelNote(**notes[text["panel"]]), screen.of(project).aspect), text["bbox"]
            found.setdefault(text["panel"], []).append([*place.from_page(*box[:2]), *place.from_page(*box[2:])])
    return found


def _on_words(times: timeline.Times, signs: dict, t: float, rows: list[str], top: bool, form: screen.Screen) -> bool:
    """True when a subtitle would lie on lettering of the picture."""
    shot = next((shot for shot in reversed(times.shots) if times.starts[shot.id] / FPS <= t), times.shots[0])
    x, y, w = view(shot, t - times.starts[shot.id] / FPS)
    wide, high, off = 0.48 * form.font * max(map(len, rows)) / form.width, 1.32 * form.font * len(rows) / form.height, (form.above if top else form.below) / form.height        # about the size of its letters
    upper = off if top else 1 - off - high
    left, right = x - wide / 2 * w, x + wide / 2 * w
    above, below = (y + (v - 0.5) * w / form.aspect for v in (upper, upper + high))
    return any(a < right and c > left and b < below and d > above for a, b, c, d in signs.get(shot.panels[0], []))


def view(shot: Planned, t: float) -> tuple[float, float, float]:
    """About where the camera looks."""
    keys = shot.camera
    return tuple(float(np.interp(t, [key.t for key in keys], [getattr(key, name) for key in keys])) for name in "xyw")


def _covers(times: timeline.Times, heads: dict, t: float, form: screen.Screen) -> bool:
    """True when a subtitle at the bottom would lie on a face, and one at the top would not."""
    shot = next((shot for shot in reversed(times.shots) if times.starts[shot.id] / FPS <= t), times.shots[0])
    x, y, w = view(shot, t - times.starts[shot.id] / FPS)
    seen = [((a - x) / w + 0.5, (b - y) / (w / form.aspect) + 0.5, size / (w / form.aspect)) for a, b, size in heads.get(shot.panels[0], [])]
    seen = [head for head in seen if 0.12 < head[0] < 0.88 and head[1] < 1.1]
    if form is screen.TALL:                             # here the words stand well above the lower edge
        rows = 2 * 1.32 * form.font / form.height

        def on(low: float) -> bool:
            return any(b + size > low and b - 1.3 * size < low + rows for _, b, size in seen)
        return on(1 - form.below / form.height - rows) and not on(form.above / form.height)
    return any(b + size > 0.84 for _, b, size in seen) and not any(-0.1 < b - 1.3 * size < 0.2 for _, b, size in seen)


def _clock(t: float, mark: str) -> str:
    ms = round(t * 1000)
    whole = f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}"
    return f"{whole},{ms % 1000:03}" if mark == "," else f"{whole[1:]}.{ms % 1000 // 10:02}"


def _srt(found: list[Cue]) -> str:
    return "\n".join(f"{number}\n{_clock(cue.start, ',')} --> {_clock(cue.end, ',')}\n{cue.text}\n" for number, cue in enumerate(found, 1))


def _ass(found: list[Cue], form: screen.Screen = screen.WIDE) -> str:
    def line(cue: Cue) -> str:
        text = cue.text.replace("\\", "/").replace("{", "(").replace("}", ")").replace("\n", r"\N")
        return f"Dialogue: 0,{_clock(cue.start, '.')},{_clock(cue.end, '.')},{'Told' if cue.told else 'Said'}{'Box' if cue.boxed else ''},,0,0,{form.above if cue.top and form.above != form.below else 0},,{{\\an{8 if cue.top else 2}}}{text}"
    style = f"Segoe UI Semibold,{form.font},&H00FFFFFF,&H00FFFFFF,&H00181010,&H90000000,0,{{}},0,0,100,100,0.4,0,1,3.4,1.2,2,{form.side},{form.side},{form.below},1"
    strip = style.replace("&H90000000", "&H38181010").replace(",1,3.4,1.2,", ",4,2,14,")         # style 4 of libass: one dark field behind all rows
    return "\n".join([
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {form.width}", f"PlayResY: {form.height}", "WrapStyle: 2", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding", f"Style: Said,{style.format(0)}", f"Style: Told,{style.format(-1)}", f"Style: SaidBox,{strip.format(0)}", f"Style: ToldBox,{strip.format(-1)}", "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text", *map(line, found), ""])


# ---- pictures

def _ffmpeg(work: Path, *command, what: str) -> None:
    """FFmpeg works inside the folder of the film, because its filters cannot take every path."""
    process = jobs.start([str(clips.BIN / "ffmpeg.exe"), "-y", "-v", "error", *map(str, command)], cwd=work, stderr=subprocess.PIPE, encoding="utf-8", errors="replace")
    said = process.communicate()[1].strip()[-400:]
    if process.returncode:
        raise AppError("edit_failed", f"{what} could not be made: {said}", "Run the edit step again. The film from before is still there.", retry=True)


def _still(work: Path, project, shot: Planned, part: float) -> np.ndarray:
    """One picture out of a finished clip."""
    clip = animate.clip(project, shot.id, animate.is_draft(project))
    _ffmpeg(work, "-ss", f"{part * shot.seconds:.3f}", "-i", clip, "-vf", "scale=in_color_matrix=bt709:in_range=tv", "-frames:v", "1", "still.png", what="The thumbnail")
    return images.read(work / "still.png")


def _card(back: np.ndarray, project) -> np.ndarray:
    """The end card: the title and whose comic it is, over a dark and blurred picture of the film."""
    high, wide = back.shape[:2]
    unit = min(high, wide) / 1080
    dark = cv2.GaussianBlur(back, (0, 0), 28 * unit).astype(np.float32) * 0.30
    card = Image.fromarray(cv2.cvtColor(dark.astype(np.uint8), cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(card)
    blocks = [(project.settings["title"], "seguisb.ttf", 84, "#ffffff", 40), (project.settings.get("credit", ""), "segoeui.ttf", 34, "#e6e6e6", 60),
              ("Voices, music and effects are made by a computer. Animated with AnimeCreator.", "segoeui.ttf", 26, "#b9b9b9", 0)]
    laid = []
    for text, font, size, colour, below in blocks:
        face = ImageFont.truetype(str(FONTS / font), round(size * unit))
        lines, line = [], ""
        for word in text.split():
            longer = f"{line} {word}".strip()
            if line and draw.textlength(longer, font=face) > 0.72 * wide:
                lines.append(line)
                line = word
            else:
                line = longer
        laid += [(row, face, colour, 1.38 * size * unit) for row in [*lines, line] if row]
        if laid:
            row, face, colour, step = laid[-1]
            laid[-1] = (row, face, colour, step + below * unit)
    y = (high - sum(step for *_, step in laid)) / 2
    for row, face, colour, step in laid:
        draw.text((wide / 2, y), row, font=face, fill=colour, anchor="ma")
        y += step
    return cv2.cvtColor(np.array(card), cv2.COLOR_RGB2BGR)


def _fades(times: timeline.Times) -> list[str]:
    """Black between two scenes, at the start and around the end card. A fade changes no length. Each works only in its own frames."""
    cuts = [times.starts[shot.id] for shot in times.shots if shot.transition == "fade" and times.starts[shot.id]]
    if times.card:
        cuts.append(times.frames - times.card)

    def one(way: str, start: int, count: int) -> str:
        return f"fade=t={way}:s={start}:n={count}:enable='between(n,{start},{start + count - 1})'"
    return [one("in", 0, IN), *(part for at in cuts for part in (one("out", at - OUT, OUT), one("in", at, IN))), one("out", times.frames - 12, 12)]


def _quoted(path: Path) -> str:
    return "'" + path.as_posix().replace("'", r"'\''") + "'"


# ---- the film

def run(project, draft: bool | None = None) -> Path:
    if draft is not None:
        project.settings = {**project.settings, "draft": draft}
    draft, times, found = animate.is_draft(project), timeline.of(project), cues(project)
    target, work = project.folder / "out" / f"{name(project)}.mp4", project.folder / "work" / "edit"
    warning = WARNING if project.settings["rights"] == "personal-use" else ""
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    with jobs.turn("the edit"):
        best = next((shot for shot in times.shots if shot.key), max(times.shots, key=lambda shot: shot.seconds))
        still, parts = _still(work, project, best, 0.6), [animate.clip(project, shot.id, draft) for shot in times.shots]
        speed = ("-crf", "23", "-preset", "veryfast") if draft else ("-crf", "17", "-preset", "medium")
        if times.card:
            images.write(work / "card.png", _card(still, project))
            _ffmpeg(work, "-loop", "1", "-framerate", FPS, "-i", "card.png", "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-frames:v", times.card, *LOOK, "-crf", "15", "card.mp4", what="The end card")
            parts.append(work / "card.mp4")
        for number, part in enumerate(parts):           # the two renderers count differently; the pictures are only copied
            _ffmpeg(work, "-i", part.resolve(), "-map", "0:v", "-c", "copy", *CLOCK, f"part{number}.mp4", what=f"The clip {part.name}")
        parts = [work / f"part{number}.mp4" for number in range(len(parts))]
        files.write_text(work / "clips.txt", "".join(f"file {_quoted(path.resolve())}\n" for path in parts))
        files.write_text(work / "film.srt", _srt(found))
        burn = project.settings.get("subtitles", "burn") == "burn" and bool(found)
        if burn:
            files.write_text(work / "film.ass", _ass(found, screen.of(project)))
        files.write_text(work / "filter.txt", ",".join([*_fades(times), *(["ass=film.ass"] if burn else []), "format=yuv420p"]))
        soft = () if burn or not found else ("-i", "film.srt", "-map", "2:s", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng")
        inputs = ("-f", "concat", "-safe", "0", "-i", "clips.txt", "-i", project.folder / "audio/mix.wav")
        _ffmpeg(work, *inputs, *soft[:2], "-map", "0:v", "-map", "1:a", *soft[2:], "-/filter:v", "filter.txt", "-frames:v", times.frames, "-t", f"{times.seconds:.5f}", *LOOK, *speed,
                *mix.COMPRESSED, "-ar", "48000", "-metadata", f"title={project.settings['title']}", "-metadata:s:a:0", "language=eng", "-movflags", "+faststart", "film.mp4", what="The film")
    made = clips.look(work / "film.mp4").get("frames", 0)
    if made != times.frames:
        raise AppError("edit_failed", f"The film has {made} frames and should have {times.frames}.", "Run the animate step again, then the edit step.", retry=True)
    images.write(work / "film.jpg", cv2.resize(still, screen.of(project).sized(draft=True), interpolation=cv2.INTER_AREA))
    files.write_text(work / "film.txt", "\n\n".join(filter(None, [project.settings["title"], project.settings.get("credit", ""),
                                                                  "The voices are synthetic (Kokoro). Music and effects are generated. Animated with AnimeCreator.", warning])) + "\n")
    target.parent.mkdir(parents=True, exist_ok=True)
    for kind in ("srt", "jpg", "txt", "mp4"):
        files.replace(work / f"film.{kind}", target.with_suffix(f".{kind}"))
    shutil.rmtree(work, ignore_errors=True)
    files.write_json(project.folder / "edit.json", {"film": target.relative_to(project.folder).as_posix(), "frames": times.frames, "warning": warning, "cues": [asdict(cue) for cue in found]})
    if warning:
        print(f"  {WARNING}", flush=True)
    return target


def check(project) -> list[str]:
    made, times, problems = project.read("edit"), timeline.of(project), []
    found = clips.look(project.folder / made["film"])
    if found.get("frames") != times.frames:
        problems.append(f"the film has {found.get('frames', 0)} frames and should have {times.frames}")
    problems += [f"the subtitle '{cue['text'][:30]}' has no time to be read" for cue in made["cues"] if cue["end"] - cue["start"] < 0.3]
    return problems


STAGE = Stage("edit", 3, inputs=("shots.yaml", "clips", "audio/mix.wav", "script.json", "voice.json", "read.json", "reading.json"), outputs=("edit.json", "out/<film>.mp4", "out/<film>.srt"), run=run, check=check,
              settings=("draft", "aspect", "end_card", "title", "credit", "rights", "subtitles"))
