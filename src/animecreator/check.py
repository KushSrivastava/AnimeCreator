"""Stage 11: looks at the finished film and listens to it. A check that could not run says `unchecked`, never `ok`."""
import re
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np

from animecreator import contact, edit, files, images, listen, stages, timeline
from animecreator.animate import clips
from animecreator.animate import stage as animate
from animecreator.art import canvas, layers
from animecreator.art import stage as art
from animecreator.errors import AppError
from animecreator.read import stage as read
from animecreator.schema import PanelNote
from animecreator.sound import mix, voice
from animecreator.stages import Stage
from animecreator.story import script as lines_
from animecreator.story import shots as plan

FPS = timeline.FPS
STILL = 1.3                                             # seconds without any change are a frozen picture
LATE = 0.1                                              # seconds between a voice and its subtitle
SAME, RING = 2.0, 7.0                                   # steps of 255 by which the art may differ: everywhere, and at the edge of a cut-out


@dataclass
class Finding:
    name: str
    status: str                                         # ok, failed, unchecked
    problems: list[str] = field(default_factory=list)
    numbers: dict = field(default_factory=dict)
    shots: list[str] = field(default_factory=list)      # which shots to make again


@dataclass
class Report:
    film: str
    good: bool
    checks: list[Finding]
    notes: list[str]                                    # what a person should know, though nothing failed


# ---- the picture and the sound of the film

def _look(film: Path) -> dict:
    """Black and frozen parts and loudness, in one pass."""
    done = subprocess.run([str(clips.BIN / "ffmpeg.exe"), "-hide_banner", "-nostats", "-i", str(film), "-vf", f"blackdetect=d=0.08:pix_th=0.06:pic_th=0.94,freezedetect=n=0.0004:d={STILL}",
                           "-af", "ebur128=peak=true:framelog=quiet", "-f", "null", "-"], capture_output=True, encoding="utf-8", errors="replace")
    said = done.stderr
    if done.returncode or "Summary:" not in said:
        raise AppError("film_broken", f"{film.name} cannot be played: {said.strip()[-200:]}", "Run the edit step again.", retry=True)
    black = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", said)]
    starts, ends = re.findall(r"freeze_start: ([\d.]+)", said), re.findall(r"freeze_end: ([\d.]+)", said)
    summary = said.rsplit("Summary:", 1)[1]
    return {"black": black, "frozen": [(float(a), float(b)) for a, b in zip(starts, [*ends, "1e9"])], "lufs": float(re.search(r"I:\s+(-?[\d.]+|-inf)", summary)[1]), "peak": float(re.search(r"Peak:\s+(-?[\d.]+|-inf)", summary)[1])}


def _during(times: timeline.Times, start: float, end: float) -> list[str]:
    """The shots that are seen in this time."""
    return [shot.id for shot in times.shots if times.starts[shot.id] / FPS < end - 0.04 and times.starts[shot.id] / FPS + shot.seconds > start + 0.04]


def _format(project, seen) -> Finding:
    times, found = timeline.of(project), clips.look(seen["film"])
    size, problems = (1280, 720) if animate.is_draft(project) else (1920, 1080), []
    if (found.get("width"), found.get("height"), found.get("fps")) != (*size, float(FPS)):
        problems.append(f"the film is {found.get('width')}x{found.get('height')} at {found.get('fps')}, not {size[0]}x{size[1]} at {FPS}")
    off = abs(found.get("frames", 0) - times.frames) / times.frames
    if off:
        problems.append(f"the film has {found.get('frames', 0)} frames and the plan {times.frames}")
    return Finding("format", "failed" if problems else "ok", problems, {"frames": found.get("frames", 0), "seconds": round(times.seconds, 2), "length_off": round(off, 4)})


def _plan(project, seen) -> Finding:
    problems = plan.check(project)
    return Finding("plan", "failed" if problems else "ok", problems, {"shots": len(timeline.of(project).shots), "lines": len(timeline.of(project).lines())})


def _black(project, seen) -> Finding:
    times = timeline.of(project)
    dark = [0, times.seconds, *([(times.frames - times.card) / FPS] if times.card else []), *(times.starts[shot.id] / FPS for shot in times.shots if shot.transition == "fade")]
    bad = [(a, b) for a, b in seen["black"] if not any(at - 0.6 <= a and b <= at + 0.6 for at in dark)]
    return Finding("black", "failed" if bad else "ok", [f"the picture is black from {a:.1f} to {b:.1f} s" for a, b in bad], {"parts": len(bad)}, sorted({id for part in bad for id in _during(times, *part)}))


def _frozen(project, seen) -> Finding:
    times = timeline.of(project)
    end = (times.frames - times.card) / FPS
    bad = [(a, min(b, end)) for a, b in seen["frozen"] if min(b, end) - a >= STILL - 0.05]
    return Finding("frozen", "failed" if bad else "ok", [f"nothing moves from {a:.1f} to {b:.1f} s" for a, b in bad], {"parts": len(bad)}, sorted({id for part in bad for id in _during(times, *part)}))


def _loudness(project, seen) -> Finding:
    made, problems = project.read("mix"), []
    if abs(seen["lufs"] - mix.LOUD) > 1:
        problems.append(f"the film has {seen['lufs']:.1f} LUFS and should have {mix.LOUD:.0f}")
    if seen["peak"] >= -1:
        problems.append(f"the highest peak is {seen['peak']:.1f} dBTP and should be below -1")
    if made["duck_db"] < 8:
        problems.append(f"music and ambience go down only {made['duck_db']:.1f} dB under speech")
    return Finding("loudness", "failed" if problems else "ok", problems, {"lufs": seen["lufs"], "peak": seen["peak"], "duck_db": made["duck_db"], "speech_over_the_rest_db": made["clear_db"]})


# ---- the words

def spoken(project) -> list[dict]:
    voices = {line["id"]: line for line in project.read("voice")["lines"]}
    return [{"id": id, "start": at, "end": at + voices[id]["seconds"], "say": voices[id]["say"]} for id, at in timeline.of(project).lines()]


def _voices(project, seen) -> Finding:
    lines, script = spoken(project), stages.effective(project, "script")["lines"]
    heard = listen.run(project.folder / "audio/voices.wav", lines)
    problems = [f"line {line['id']} is not in the film" for line in script if not line["cut"] and line["id"] not in {spoken["id"] for spoken in lines}]
    problems += [f"line {line['id']} ('{line['written'][:40]}'): {line['why']}" + (f", '{line['heard'][:40]}'" if line["heard"] else "") for line in heard.bad]
    seen["listened"] = heard
    status = "failed" if problems else "ok"
    if not problems and heard.language != "en":         # not sure enough to blame a line, and not good either
        status, problems = "unchecked", [f"a part of the voices may not be English ({heard.language})"]
    return Finding("voices", status, problems, {"language": heard.language, "wer": heard.wer, "lines": len(lines), "lines_with_a_wrong_word": len(heard.failed_lines), "parts": heard.parts})


def subtitles(path: Path) -> list[tuple[float, float, str]]:
    found = re.findall(r"(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)\n(.+?)(?:\n\n|\Z)", path.read_text(encoding="utf-8").strip() + "\n", re.S)

    def seconds(h, m, s, ms) -> float:
        return int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
    return [(seconds(*cue[:4]), seconds(*cue[4:8]), cue[8].strip()) for cue in found]


def _subtitles(project, seen) -> Finding:
    """Measured in the sound: when does a voice begin, and when do its words come?"""
    found, texts = subtitles(seen["film"].with_suffix(".srt")), {line["id"]: line["text_en"] for line in stages.effective(project, "script")["lines"]}
    sound, rate = voice.read(project.folder / "audio/voices.wav")
    hop, problems, offs = rate // 100, [], []
    level = np.sqrt(np.add.reduceat(sound ** 2, np.arange(0, len(sound), hop)) / hop) > 0.006
    at = 0
    for line in spoken(project):
        wanted, first, words = " ".join(texts[line["id"]].split()), at, ""
        while at < len(found) and len(words) < len(wanted):
            words = f"{words} {found[at][2]}".strip().replace("\n", " ")
            at += 1
        if words.replace(" ", "") != wanted.replace(" ", ""):
            problems.append(f"line {line['id']}: the subtitles say '{words[:40]}' and the script '{wanted[:40]}'")
            continue
        near = max(0, round((line["start"] - 0.1) * 100))
        begins = np.flatnonzero(level[near:near + 70])
        if not len(begins):
            problems.append(f"line {line['id']}: no voice where its subtitle is")
            continue
        offs.append(abs(found[first][0] - (near + begins[0]) / 100))
        if offs[-1] > LATE:
            problems.append(f"line {line['id']}: its subtitle is {offs[-1] * 1000:.0f} ms away from the voice")
    problems += [f"the subtitle '{text[:30]}' has more than two lines of {edit.WIDE} letters" for _, _, text in found if len(text.split("\n")) > 2 or max(map(len, text.split("\n"))) > edit.WIDE]
    if at < len(found):
        problems.append(f"{len(found) - at} subtitles belong to no line")
    return Finding("subtitles", "failed" if problems else "ok", problems, {"subtitles": len(found), "largest_offset_ms": round(1000 * max(offs, default=0))})


# ---- the art

def together(folder: Path) -> tuple[np.ndarray, np.ndarray]:
    """All layers of a panel as they lie before anything moves, and where the edges of the loose ones are."""
    art = layers.load(folder)
    whole, edge = images.read(art.layers[0].png).astype(np.float32), np.zeros((art.height, art.width), bool)
    for layer in art.layers[1:]:
        if layer.role == "cast":
            x0, y0, x1, y1 = (int(v) for v in layer.box)
            picture = images.read(layer.png, cv2.IMREAD_UNCHANGED).astype(np.float32)
            part = picture[..., 3:] / 255
            whole[y0:y1, x0:x1] = picture[..., :3] * part + whole[y0:y1, x0:x1] * (1 - part)
            solid = (part[..., 0] > 0.5).astype(np.uint8)
            edge[y0:y1, x0:x1] |= (cv2.dilate(solid, images.disc(3)) - cv2.erode(solid, images.disc(3), borderValue=1)) > 0
    return whole, edge


def _panels(project):
    """(panel, note, its place, the drawing on the page, the layers put together, edges, what may have changed)"""
    read, notes = stages.effective(project, "read"), {note["id"]: PanelNote(**note) for note in stages.effective(project, "reading")["panels"]}
    pages, used = {page["id"]: page for page in read["pages"]}, {panel for shot in timeline.of(project).shots for panel in shot.panels}
    for panel in read["panels"]:
        if panel["id"] in used:
            place, folder = canvas.of(panel, notes[panel["id"]]), project.folder / "art" / panel["id"]
            x0, y0, x1, y1 = place.crop
            source = images.read(project.folder / pages[panel["page"]]["file"])[y0:y1, x0:x1]
            left, top, right, bottom = place.pad
            if place.scale < 1:
                source = cv2.resize(source, (place.width - left - right, place.height - top - bottom), interpolation=cv2.INTER_AREA)
            whole, edge = together(folder)
            inside = (slice(top, top + source.shape[0]), slice(left, left + source.shape[1]))
            yield panel, notes[panel["id"]], place, source.astype(np.float32), whole[inside], edge[inside], images.read(folder / "changed.png", cv2.IMREAD_GRAYSCALE)[inside] > 0


def _art(project, seen) -> Finding:
    """Outside removed lettering the art must be the drawing on the page, also where a figure was cut out."""
    problems, bad, worst, ring = [], [], 0.0, 0.0
    for panel, _, place, source, whole, edge, changed in _panels(project):
        near = np.ones(changed.shape, bool)
        if any(place.pad):                              # the narrow seam beside what was painted on
            seam = round(0.015 * min(changed.shape)) + 2
            near[:] = False
            near[seam if place.pad[1] else 0:-seam if place.pad[3] else None, seam if place.pad[0] else 0:-seam if place.pad[2] else None] = True
        away = np.abs(whole - source).max(axis=2)
        free = near & ~changed
        everywhere, at_edges = float(np.percentile(away[free], 99)), float(np.percentile(away[free & edge], 95)) if (free & edge).any() else 0.0
        worst, ring = max(worst, everywhere), max(ring, at_edges)
        if everywhere > SAME:
            problems.append(f"panel {panel['id']}: the art differs from the page by {everywhere:.0f} of 255")
        if at_edges > RING:
            problems.append(f"panel {panel['id']}: a cut-out has a wrong edge ({at_edges:.0f} of 255)")
        if everywhere > SAME or at_edges > RING:
            bad.append(panel["id"])
    return Finding("art", "failed" if problems else "ok", problems, {"differs_by": round(worst, 1), "at_edges": round(ring, 1)}, [shot.id for shot in timeline.of(project).shots if shot.panels[0] in bad])


def leftover(source: np.ndarray, whole: np.ndarray, box) -> float:
    """How much the fine lines in a place are still those of the page: 0 not at all, 1 the letters are still there."""
    x0, y0, x1, y1 = (max(0, round(v)) for v in box)
    if min(*source[y0:y1, x0:x1].shape[:2], x1 - x0, y1 - y0) < 6:      # also lettering that lies outside its picture
        return 0.0
    a, b = (cv2.cvtColor(np.ascontiguousarray(p[y0:y1, x0:x1]).astype(np.float32), cv2.COLOR_BGR2GRAY) for p in (source, whole))
    a, b = a - cv2.GaussianBlur(a, (0, 0), 6), b - cv2.GaussianBlur(b, (0, 0), 6)
    size, most = max(24, min(a.shape)), 0.0
    for y in range(0, max(1, a.shape[0] - size // 2), size):            # piece by piece, so that one letter is enough
        for x in range(0, max(1, a.shape[1] - size // 2), size):
            p, q = a[y:y + size, x:x + size], b[y:y + size, x:x + size]
            if p.std() > 8 and q.std() > 5:
                most = max(most, float((p * q).mean() / (p.std() * q.std())))
    return most


def _lettering(project, seen) -> Finding:
    read, kinds = stages.effective(project, "read")["texts"], {t["id"]: "sign" if t.get("keep") else t["kind"] for t in stages.effective(project, "reading")["texts"]}
    problems, bad, most = [], [], 0.0
    for panel, _, place, source, whole, _, _ in _panels(project):
        for text in read:
            if text["panel"] == panel["id"] and kinds.get(text["id"], text["kind"]) != "sign":
                box = [v - place.pad[i % 2] for corner in (text["bbox"][:2], text["bbox"][2:]) for i, v in enumerate(place.from_page(*corner))]
                left = leftover(source, whole, box)
                most = max(most, left)
                if left > 0.6:
                    problems.append(f"panel {panel['id']}: the lettering '{text['source_text'][:30]}' can still be seen")
                    bad.append(panel["id"])
    return Finding("lettering", "failed" if problems else "ok", problems, {"most_left": round(most, 2)}, [shot.id for shot in timeline.of(project).shots if shot.panels[0] in bad])


def _sheet(project, seen) -> Finding:
    contact.sheet(project, seen["film"], project.folder / "out/contact.jpg")
    return Finding("contact sheet", "ok")


CHECKS = {"format": _format, "plan": _plan, "black": _black, "frozen": _frozen, "loudness": _loudness, "voices": _voices, "subtitles": _subtitles, "art": _art, "lettering": _lettering, "contact sheet": _sheet}
PICTURE = {"black", "frozen", "loudness"}               # they need the film to be played


def run(project) -> Report:
    seen, found, broken = {"film": project.folder / project.read("edit")["film"]}, [], None
    try:
        seen |= _look(seen["film"])
    except Exception as error:  # noqa: BLE001
        broken = error
    for name, look in CHECKS.items():
        try:
            if broken and name in PICTURE:
                raise broken
            found.append(look(project, seen))
        except Exception as error:  # noqa: BLE001 - a check that breaks must not hide the others, and must not look like a good one
            found.append(Finding(name, "unchecked", [getattr(error, "message", f"{type(error).__name__}: {error}")]))
    report = Report(seen["film"].relative_to(project.folder).as_posix(), all(finding.status == "ok" for finding in found), found, _notes(project, seen))
    files.write_json(project.folder / "out/report.json", asdict(report))
    return report


def _notes(project, seen) -> list[str]:
    made = animate.made(project)
    notes = [*read.told(project), *project.read("reading").get("problems", []), *lines_.told(project), *art.told(project)]
    notes += [f"shot {id} was planned for tier {made[id]['planned']} and made in tier {made[id]['tier']}: {made[id]['why']}" for id in animate.dropped(project)]
    notes += [f"shot {shot.number} ({shot.id}) is a scene of its own, {shot.template}. It does not show the comic's drawing, and the art check says nothing about it."
              for shot in animate.planned(project) if shot.template.endswith(".py")]
    if "listened" in seen:
        notes += [f"line{line['id']}: written '{line['written']}', heard '{line['heard']}'" for line in seen["listened"].failed_lines if line not in seen["listened"].bad]
    notes += project.read("mix").get("left_out", []) if (project.folder / "mix.json").exists() else []
    if warning := project.read("edit").get("warning"):
        notes.append(warning)
    return notes


def check(project) -> list[str] | None:
    report = files.read_json(project.folder / "out/report.json")
    problems = [problem for finding in report["checks"] if finding["status"] == "failed" for problem in finding["problems"]]
    return problems or (None if any(finding["status"] == "unchecked" for finding in report["checks"]) else [])


STAGE = Stage("check", 3, inputs=("edit.json", "out/<film>.mp4", "audio/voices.wav", "mix.json", "shots.yaml", "art", "script.json", "voice.json", "read.json", "reading.json"), outputs=("out/report.json", "out/contact.jpg"),
              run=run, check=check, settings=("draft",))
