"""Tier A: single shots from a video model on Kaggle's free graphics cards. Off until a person turns it on, always private, and never the last tenth of the week's hours.

The app only talks to Kaggle's own program (`kaggle`), which keeps the user's key. This file never reads it.
"""
import json
import re
import shutil
import subprocess
import tempfile
import time
import tomllib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import cv2
import numpy as np

from animecreator import ROOT, files, images, screen, stages
from animecreator.animate import clips
from animecreator.art import layers
from animecreator.errors import AppError
from animecreator.schema import Planned
from animecreator.story import tiers

NOTEBOOK, USED = ROOT / "kaggle/kernel.py", ROOT / "tools/kaggle-hours.json"
RESERVE, RUNS = 0.10, 2                                 # part of the week's hours that is never used; runs for one shot before Blender makes it
LOOK = "Hand-drawn animation with clean ink lines and flat colours, the same drawing style as the first picture. "
AVOID = "photo, 3d render, text, subtitles, watermark, extra limbs, changing face, changing clothes, camera shake"
OTHERS = ("ghibli", "miyazaki", "shinkai", "kyoto animation", "mappa", "ufotable", "madhouse", "toei", "gainax", "wit studio", "trigger studio", "studio trigger", "toriyama", "otomo", "satoshi kon", "hosoda",
          "disney", "pixar", "dreamworks", "marvel", "naruto", "one piece", "dragon ball", "demon slayer", "jujutsu", "solo leveling", "attack on titan", "pokemon")


@dataclass(frozen=True)
class Clip:
    id: str
    picture: Path
    prompt: str
    seconds: float
    seed: int
    tall: bool = False


@dataclass(frozen=True)
class RunState:
    status: str                                         # running, done, failed
    message: str = ""


def config() -> dict:
    return tomllib.loads((ROOT / "config/kaggle.toml").read_text(encoding="utf-8"))


# ---- what goes up

def prompt(shot: Planned, people: list[dict], title: str, terms: list[str]) -> str:
    """What moves, with people described and never named."""
    names, seen = {name.lower(): person for person in people for name in (person["id"], *person["name"].split(), person["name"]) if len(name) > 1}, set()

    def described(found) -> str:
        person = names[found[0].lower()]
        if person["id"] in seen:
            return "the same person"
        seen.add(person["id"])
        return person.get("look") or "the person"
    longest_first = "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
    text = re.sub(rf"\b(?:{longest_first})\b", described, shot.action, flags=re.IGNORECASE) if names else shot.action
    left = [name for name in (*OTHERS, title.lower(), *map(str.lower, terms)) if name and re.search(rf"\b{re.escape(name)}\b", text.lower())]
    if left:
        raise AppError("name_in_prompt", f"The action of shot {shot.id} names '{left[0]}'.", "Describe what is seen instead, in edits/reading.json or edits/shots.json.")
    return LOOK + text


def _about_run(user: str, name: str, settings: dict) -> dict:
    return {"id": f"{user}/{name}-run", "title": f"{name}-run", "code_file": "kernel.py", "language": "python", "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
            "machine_shape": settings["accelerator"], "dataset_sources": [f"{user}/{name}-data"], "competition_sources": [], "kernel_sources": [], "model_sources": []}


def _kaggle(*command: str) -> str:
    if "--public" in command or "-u" in command:
        raise AppError("not_private", "Something would have become public on Kaggle.", "This app only makes private notebooks and datasets.")
    program = config()["program"]
    try:
        done = subprocess.run([*program, *command], capture_output=True, encoding="utf-8", errors="replace", timeout=1800)
    except FileNotFoundError:
        raise AppError("kaggle_missing", f"The program '{program[0]}' was not found.", "Follow docs/M3-REPORT.md: install it and put your key where it wants it.") from None
    if done.returncode:
        raise AppError("kaggle_failed", f"Kaggle refused '{' '.join(command[:2])}': {(done.stderr or done.stdout).strip()[-300:]}", "Check the account and the key as docs/M3-REPORT.md says.", retry=True)
    return done.stdout


def submit(batch: list[Clip]) -> str:
    """Send the pictures and start the notebook. Returns the name of the run."""
    settings = config()
    if not settings["enabled"] or not settings["user"]:
        raise AppError("kaggle_is_off", "Kaggle is not turned on.", "Set enabled and user in config/kaggle.toml if you want pictures of your pages to go there.")
    name = f"ac-{files.digest([clip.prompt for clip in batch], str(time.time_ns()))[:10]}"             # nothing about the film
    about = _about_run(settings["user"], name, settings)
    if about.get("is_private") is not True:
        raise AppError("not_private", "The notebook for Kaggle is not marked as private.", "Nothing was sent. This is a fault in the app.")
    with tempfile.TemporaryDirectory(prefix="ac-kaggle-") as work:
        data, code = Path(work, "data"), Path(work, "code")
        data.mkdir()
        code.mkdir()
        entries = []
        for number, clip in enumerate(batch, 1):
            shutil.copyfile(clip.picture, data / f"clip-{number:02}.png")
            entries.append({"name": f"clip-{number:02}", "picture": f"clip-{number:02}.png", "prompt": clip.prompt, "seconds": clip.seconds, "seed": clip.seed, "tall": clip.tall})
        (data / "batch.json").write_text(json.dumps({"model": settings["model"], "steps": settings["steps"], "avoid": AVOID, "clips": entries}, indent=1), encoding="utf-8")
        (data / "dataset-metadata.json").write_text(json.dumps({"title": f"{name}-data", "id": f"{settings['user']}/{name}-data", "licenses": [{"name": "other"}]}), encoding="utf-8")
        shutil.copyfile(NOTEBOOK, code / "kernel.py")
        (code / "kernel-metadata.json").write_text(json.dumps(about, indent=1), encoding="utf-8")
        _kaggle("datasets", "create", "-p", str(data))                  # private, because --public is missing
        _until(lambda: "ready" in _kaggle("datasets", "status", f"{settings['user']}/{name}-data").lower(), 1800)
        _kaggle("kernels", "push", "-p", str(code))
    return about["id"]


def _until(good, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while not good():
        if time.monotonic() > end:
            return False
        time.sleep(config()["look_every"])
    return True


def wait(run_id: str, seconds: float) -> RunState:
    """Look until the run has ended, or until this time is over."""
    found = {}

    def ended() -> bool:
        said = _kaggle("kernels", "status", run_id)
        found["said"] = said.strip()
        word = re.sub(r"[^a-z]", " ", said.lower().split("status", 1)[-1])
        found["status"] = "done" if "complete" in word else "failed" if any(bad in word for bad in ("error", "fail", "cancel")) else "running"
        return found["status"] != "running"
    _until(ended, seconds)
    return RunState(found["status"], found["said"])


def fetch(run_id: str, out: Path) -> list[Path]:
    """The clips that this run made, without their sound."""
    out.mkdir(parents=True, exist_ok=True)
    result = []
    with tempfile.TemporaryDirectory(prefix="ac-kaggle-") as work:
        _kaggle("kernels", "output", run_id, "-p", work)
        for raw in sorted(Path(work).rglob("clip-*.mp4")):
            silent = Path(work, f"silent-{raw.name}")
            done = subprocess.run([str(clips.BIN / "ffmpeg.exe"), "-y", "-v", "error", "-i", str(raw), "-map", "0:v:0", "-c", "copy", "-an", str(silent)], capture_output=True)
            if done.returncode == 0 and clips.look(silent).get("frames"):               # a damaged one counts as missing
                files.replace(silent, out / raw.name)
                result.append(out / raw.name)
    return result


# ---- the hours of a week

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _week() -> str:
    """Kaggle's week begins on Saturday, 0:00 UTC."""
    now = _now()
    return str((now - timedelta(days=(now.weekday() - 5) % 7)).date())


def used() -> float:
    """Hours that this app has used since Saturday. What was used in the browser is not known here."""
    saved = files.read_json(USED) if USED.exists() else {}
    return saved.get("hours", 0.0) if saved.get("week") == _week() else 0.0


def book(hours: float) -> None:
    files.write_json(USED, {"week": _week(), "hours": round(used() + hours, 3)})


def _no_room(count: int) -> str:
    settings = config()
    needs, most = (settings["minutes_to_start"] + count * settings["minutes_a_clip"]) / 60, (1 - RESERVE) * settings["hours_a_week"]
    return f"Kaggle: {used():.1f} of {settings['hours_a_week']:.0f} hours of this week are used, and {needs:.1f} more would touch the reserve." if used() + needs > most else ""


# ---- the shots of a film

def _state(project) -> Path:
    return project.folder / "state/kaggle.json"


def raw(project, id: str) -> Path:
    return project.folder / "clips/ai" / f"{id}.mp4"


def _clip(project, shot: Planned, folder: Path) -> Clip:
    """The first view of the shot, as it lies before anything moves."""
    whole, _ = layers.together(project.folder / "art" / shot.panels[0])
    form, key = screen.of(project), shot.camera[0]
    unit, high = whole.shape[1] / shot.art_size[0], key.w / form.aspect
    x0, y0, x1, y1 = (round(v * unit) for v in (key.x - key.w / 2, key.y - high / 2, key.x + key.w / 2, key.y + high / 2))
    view = whole[max(0, y0):y1, max(0, x0):x1].clip(0, 255).astype(np.uint8)
    size = (704, 1280) if form is screen.TALL else (1280, 704)
    picture = images.write(folder / f"{shot.id}.png", cv2.resize(view, size, interpolation=cv2.INTER_AREA if view.shape[1] > size[0] else cv2.INTER_CUBIC))
    people, terms = stages.effective(project, "cast")["people"], project.read("glossary").get("terms", [])
    return Clip(shot.id, picture, prompt(shot, people, project.settings["title"], [term["english"] for term in terms if term.get("type") in ("name", "place")]), shot.seconds, shot.seed, form is screen.TALL)


def _mark(clip: Clip) -> str:
    return files.digest(clip.picture, clip.prompt, clip.seconds, clip.seed, config()["model"], config()["steps"])


def make(project, shots: list[Planned], count: int) -> dict[str, str]:
    """Get the clips of these shots into clips/ai. Returns why a shot has none; "" is a good one. A run that was left alone is picked up again."""
    settings, reasons, wanted = config(), {}, {}
    if not (settings["enabled"] and settings["user"] and project.settings.get("kaggle")):
        return {shot.id: "Kaggle is not turned on for this project." for shot in shots}
    if not project.settings.get("share_pages"):
        return {shot.id: "Kaggle would get pictures of your pages, and share_pages is false in this project." for shot in shots}
    state = files.read_json(_state(project)) if _state(project).exists() else {"run": None, "clips": {}, "bad": {}}
    with tempfile.TemporaryDirectory(prefix="ac-keys-") as folder:
        for shot in shots:
            if shot.template.endswith(".py"):
                reasons[shot.id] = "It is a scene of its own, so Blender makes it."
            elif shot.seconds > tiers.LONGEST or tiers.score(shot) > tiers.HARDEST:
                reasons[shot.id] = f"It is too long or too hard for a video model ({shot.seconds:.1f} s, {tiers.score(shot)} of 18 points)."
            elif (len(wanted) + 1) * tiers.ONE_IN > count:
                reasons[shot.id] = "At most one shot in six comes from a video model."
            else:
                try:
                    clip = _clip(project, shot, Path(folder))
                    wanted[shot.id] = (clip, _mark(clip))
                except AppError as error:
                    reasons[shot.id] = error.message

        def missing() -> list[str]:
            return [id for id, (_, mark) in wanted.items() if not (state["clips"].get(id) == mark and raw(project, id).exists()) and state["bad"].get(mark, 0) < RUNS]
        while state["run"] or missing():
            if not state["run"]:
                todo = missing()
                if why := _no_room(len(todo)):
                    reasons |= dict.fromkeys(todo, why)
                    break
                run = submit([wanted[id][0] for id in todo])
                state["run"] = {"id": run, "started": time.time(), "shots": [[id, wanted[id][1]] for id in todo]}
                files.write_json(_state(project), state)
            _collect(project, state, settings)
        for id, (_, mark) in wanted.items():
            if id not in reasons:
                reasons[id] = "" if state["clips"].get(id) == mark and raw(project, id).exists() else f"Kaggle made no clip in {RUNS} runs."
    return reasons


def _collect(project, state: dict, settings: dict) -> None:
    run = state["run"]
    print(f"  waiting for Kaggle ({run['id'].split('/')[-1]}, {len(run['shots'])} clips)", flush=True)
    ended = wait(run["id"], settings["longest_wait_hours"] * 3600)
    if ended.status == "running":
        raise stages.Waiting(f"Kaggle is still working on {run['id']}. Give the same command later.")
    with tempfile.TemporaryDirectory(prefix="ac-clips-") as folder:
        came = {path.stem: path for path in fetch(run["id"], Path(folder))}
        for number, (id, mark) in enumerate(run["shots"], 1):
            if path := came.get(f"clip-{number:02}"):
                raw(project, id).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(path, raw(project, id))
                state["clips"][id] = mark
            else:
                state["bad"][mark] = state["bad"].get(mark, 0) + 1
    book(min((time.time() - run["started"]) / 3600, settings["longest_wait_hours"]))
    state["run"] = None
    files.write_json(_state(project), state)


def fit(project, shot: Planned, target: Path, draft: bool) -> None:
    """The raw clip in the size, rate and exact length of the film."""
    (wide, high), count = screen.of(project).sized(draft), round(shot.seconds * 24)
    target.parent.mkdir(parents=True, exist_ok=True)
    fresh = target.with_name(f"{target.stem}.part.mp4")
    done = subprocess.run([str(clips.BIN / "ffmpeg.exe"), "-y", "-v", "error", "-i", str(raw(project, shot.id)), "-vf",
                           f"fps=24,scale={wide}:{high}:force_original_aspect_ratio=increase:flags=lanczos:out_color_matrix=bt709:out_range=tv,crop={wide}:{high},setsar=1,tpad=stop_mode=clone:stop_duration=1,format=yuv420p", "-frames:v", str(count),
                           "-an", "-c:v", "libx264", "-crf", "15", "-preset", "medium", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(fresh)], capture_output=True, encoding="utf-8", errors="replace")
    if done.returncode or clips.look(fresh).get("frames") != count:
        raise AppError("kaggle_failed", f"The clip of shot {shot.id} from Kaggle cannot be used: {done.stderr.strip()[-200:]}", "Blender makes the shot instead.")
    files.replace(fresh, target)
