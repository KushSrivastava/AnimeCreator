"""Stage 8: one clip for every planned shot. Blender draws it; a shot that fails twice drops to the simpler renderer, and that is written down."""
import shutil
from pathlib import Path

from animecreator import files, screen, stages
from animecreator.animate import blender, clips, fallback, kaggle
from animecreator.art import layers
from animecreator.errors import AppError
from animecreator.schema import Planned, RenderResult, Shot, ShotArt
from animecreator.sound import voice
from animecreator.stages import Stage

FPS, TRIES = 24, 2
FRAME_MB, SECOND_MB, SPARE_MB = {True: 2.8, False: 6.3}, 4, 700        # uncompressed frames of the shot in work, finished clips, and air to breathe
NOT_ITS_FAULT = {"low_memory", "busy", "disk_full"}                   # the simpler renderer would not help


SIMPLER = [Path(fallback.__file__), fallback.VENDOR / "render.py"]


def as_planned(project) -> list[Planned]:
    return [Planned(**shot) for shot in stages.effective(project, "shots")["shots"]]


def retakes_file(project) -> Path:
    return project.folder / "state" / f"retakes{'-draft' if is_draft(project) else ''}.json"


def retakes(project) -> dict[str, dict]:
    """The repairs that `retakes.py` decided on: `of` which plan, `tries`, and what to `change`."""
    path = retakes_file(project)
    return files.read_json(path) if path.exists() else {}


def of(shot: Planned) -> str:
    return files.digest(shot.model_dump(mode="json"))


def planned(project) -> list[Planned]:
    """The plan together with the repairs that belong to it."""
    kept = retakes(project)
    return [Planned(**{**shot.model_dump(), **kept[shot.id]["change"]}) if shot.id in kept and kept[shot.id]["of"] == of(shot) else shot for shot in as_planned(project)]


def is_draft(project) -> bool:
    return bool(project.settings.get("draft"))


def clip(project, id: str, draft: bool) -> Path:
    return project.folder / "clips" / ("draft" if draft else "full") / f"{id}.mp4"


def _note(project, id: str, draft: bool) -> Path:
    return project.folder / "state" / ("clips-draft" if draft else "clips") / f"{id}.json"


def made(project) -> dict[str, dict]:
    """How the clip of each planned shot was made: `planned`, `tier`, `why` it dropped, and what it cost."""
    notes = {shot.id: _note(project, shot.id, is_draft(project)) for shot in planned(project)}
    return {id: files.read_json(path) for id, path in notes.items() if path.exists()}


def dropped(project) -> list[str]:
    return [id for id, note in made(project).items() if note["tier"] != note["planned"]]


def forget(project, ids: list[str]) -> None:
    """These shots will be made again."""
    for id in ids:
        _note(project, id, is_draft(project)).unlink(missing_ok=True)
        clip(project, id, is_draft(project)).unlink(missing_ok=True)


def _here(value, folder: Path):
    """Names of pictures in the plan become full paths, because Blender runs in a folder of its own."""
    if isinstance(value, dict):
        return {key: _here(part, folder) for key, part in value.items()}
    if isinstance(value, list):
        return [_here(part, folder) for part in value]
    return str(folder / value) if isinstance(value, str) and value.endswith(".png") else value


def ready(project, shot: Planned) -> tuple[Shot, ShotArt]:
    folder = project.folder / "art" / shot.panels[0]
    template, params = shot.template, _here(shot.params, folder)
    if template.endswith(".py"):                                        # a scene of the project's own
        template, params = str(project.folder / template), {**params, "talk": _talk(project, shot)}
    return Shot(id=shot.id, seconds=shot.seconds, template=template, camera=shot.camera, cadence=shot.cadence, params=params, seed=shot.seed), layers.load(folder)


def _talk(project, shot: Planned) -> list:
    """Who speaks, from which second, and how the lips move in each frame: [[speaker, at, [[open, wide], ...]], ...]"""
    if not shot.lines:
        return []
    voices, speakers = {line["id"]: line for line in project.read("voice")["lines"]}, {line["id"]: line["speaker"] for line in stages.effective(project, "script")["lines"]}
    return [[speakers[line.id], line.at, voice.lips(voice.read(project.folder / voices[line.id]["wav"])[0], FPS)] for line in shot.lines]


def _stamp(shot: Shot, art: ShotArt, tier: str, draft: bool) -> str:
    """Everything that the picture depends on. The code of the renderers counts too."""
    code = [blender.SCRIPTS, *blender.scene_files(shot.template)] if tier != "C" else SIMPLER
    return files.digest(shot.model_dump(mode="json"), art.model_dump(mode="json"), tier, draft, *code, *[layer.png for layer in art.layers], *blender._pictures(shot.params))


def _is_finished(project, shot: Planned, stamp: str, draft: bool) -> bool:
    note, target = _note(project, shot.id, draft), clip(project, shot.id, draft)
    return note.exists() and target.exists() and files.read_json(note)["stamp"] == stamp and clips.look(target).get("frames") == round(shot.seconds * FPS)


def _room(project, shots: list[Planned], draft: bool) -> None:
    need = max(shot.seconds for shot in shots) * FPS * FRAME_MB[draft] + sum(shot.seconds for shot in shots) * SECOND_MB + SPARE_MB
    free = shutil.disk_usage(project.folder).free / 1e6
    if free < need:
        raise AppError("disk_full", f"Animating {len(shots)} shots needs {need / 1000:.1f} GB of free disk space, and only {free / 1000:.1f} GB is free.",
                       f"Make room on drive {project.folder.anchor or project.folder} and run the step again. Finished shots are kept.")


def _draw(project, tier: str, shot: Shot, art: ShotArt, draft: bool):
    target = clip(project, shot.id, draft)
    target.parent.mkdir(parents=True, exist_ok=True)
    if tier == "C":
        return fallback.render(shot, art, target, draft, screen.of(project))
    frames = project.folder / "work" / f"{shot.id}{'-draft' if draft else ''}"
    result = blender.render(blender.plan(shot, art, draft, screen.of(project)), frames)
    blender.clip(frames, target, FPS)
    shutil.rmtree(frames, ignore_errors=True)
    return result


def _make(project, plan: Planned, draft: bool, why: str = "") -> None:
    shot, art = ready(project, plan)
    wanted, failures = "B" if plan.tier == "A" else plan.tier, [why] if why else []
    stamp = _stamp(shot, art, wanted, draft)
    if _is_finished(project, plan, stamp, draft):
        return
    for tier in dict.fromkeys([wanted, "C"]):
        for _ in range(TRIES):
            try:
                result = _draw(project, tier, shot, art, draft)
            except AppError as error:
                if error.code in NOT_ITS_FAULT:
                    raise
                failures.append(f"tier {tier}: {error.message}")
                continue
            files.write_json(_note(project, plan.id, draft), {"id": plan.id, "stamp": stamp, "planned": plan.tier, "tier": tier, "why": " ".join(dict.fromkeys(failures)), **result.model_dump()})
            print(f"  shot {plan.number} ({plan.id}): {plan.seconds:.1f} s, tier {tier}, {result.seconds_per_frame:.2f} s a frame", flush=True)
            return
    raise AppError("shot_failed", f"Shot {plan.id} could not be made. {' '.join(dict.fromkeys(failures))}", "Run the art step for its panel again.", retry=True)


def _from_kaggle(project, shots: list[Planned], count: int, draft: bool) -> dict[str, str]:
    """Shots that a person wished from the video model. Returns why Blender has to make a shot after all."""
    reasons = kaggle.make(project, shots, count)
    for shot in shots:
        if reasons[shot.id]:
            continue
        stamp = files.digest(kaggle.raw(project, shot.id), shot.seconds, screen.of(project).sized(draft))
        if _is_finished(project, shot, stamp, draft):
            continue
        try:
            kaggle.fit(project, shot, clip(project, shot.id, draft), draft)
        except AppError as error:
            reasons[shot.id] = error.message
            continue
        frames = round(shot.seconds * FPS)
        files.write_json(_note(project, shot.id, draft), {"id": shot.id, "stamp": stamp, "planned": "A", "tier": "A", "why": "", **RenderResult(frames=frames, drawn=frames, seconds=0, seconds_per_frame=0, peak_mb=0).model_dump()})
        print(f"  shot {shot.number} ({shot.id}): {shot.seconds:.1f} s, tier A, from Kaggle", flush=True)
    return {id: why for id, why in reasons.items() if why}


def run(project, only: list[str] | None = None, draft: bool | None = None) -> None:
    draft, shots = is_draft(project) if draft is None else draft, planned(project)
    if only is None:
        known = {shot.id for shot in shots}
        for old in [path for folder in ("clips", "state") for path in (project.folder / folder).glob("*/*") if path.suffix in (".mp4", ".json")]:
            if old.stem not in known:
                old.unlink()
    todo = [shot for shot in shots if only is None or shot.id in only]
    wished = [shot for shot in todo if shot.tier == "A"]
    stay = _from_kaggle(project, wished, len(shots), draft) if wished else {}
    todo = [shot for shot in todo if shot.tier != "A" or shot.id in stay]
    waiting = [shot for shot in todo if not _is_finished(project, shot, _stamp(*ready(project, shot), "B" if shot.tier == "A" else shot.tier, draft), draft)]
    if waiting:
        _room(project, waiting, draft)
    failed = []
    for shot in waiting:
        try:
            _make(project, shot, draft, stay.get(shot.id, ""))
        except AppError as error:
            if error.code != "shot_failed":
                raise
            failed.append(error)                        # the others are still worth making
    if failed:
        raise AppError("shot_failed", " ".join(error.message for error in failed), failed[0].next_step, retry=True)


def check(project) -> list[str]:
    draft, problems = is_draft(project), []
    size = screen.size(project)
    for shot in planned(project):
        path = clip(project, shot.id, draft)
        found = clips.look(path) if path.exists() else {}
        if not found:
            problems.append(f"shot {shot.id} has no clip")
        elif (found["width"], found["height"], found["fps"], found["frames"]) != (*size, float(FPS), round(shot.seconds * FPS)):
            problems.append(f"the clip of shot {shot.id} is {found['width']}x{found['height']}, {found['frames']} frames at {found['fps']:g}, not {size[0]}x{size[1]}, {round(shot.seconds * FPS)} at {FPS}")
    return problems


STAGE = Stage("animate", 1, inputs=("shots.yaml", "art", "scenes", "voice.json", "audio/voice"), outputs=("clips",), run=run, check=check, settings=("draft", "aspect"), code=(blender.SCRIPTS, blender.FIGURES, *SIMPLER))
