"""Which shots are made again after a failed check, and how. Each fault gets the cheapest repair that can change something, twice at most.

L2 changes a setting, L3 makes the same again, L5 makes the shot in another way. Everything else (L1, L4, L6, L7) is a person's decision and is told.
The repairs are kept in state/retakes.json, together with the plan that they belong to. A changed plan starts anew.
"""
from dataclasses import dataclass

import cv2

from animecreator import files, images, stages
from animecreator.animate import stage as animate
from animecreator.schema import Planned

MOST = 2                                                # retakes of one shot
CLOSER = 0.84                                           # a frozen shot ends this much closer
DARK = 14                                               # of 255: darker than this the drawing itself is black
LADDER = {"black": (("L3", "made again"), ("L5", "made by the simpler renderer")), "frozen": (("L2", "with a slow camera move"), ("L5", "made by the simpler renderer"))}
BY_HAND = {"art": "Run the art step for its panel again after correcting the figure in edits/reading.json (L4).",
           "lettering": "Correct the box of the lettering in edits/read.json or with ac review, then the art is made again (L4).",
           "voices": "Give the line other words, or write how it sounds as `say` in edits/script.json (L1).",
           "plan": "Correct the shot in edits/shots.json (L1).",
           "subtitles": "Run the edit step again (L6).", "loudness": "Run the sound step again (L6).", "format": "Run the animate step again, then edit (L3)."}


@dataclass(frozen=True)
class Retake:
    shot: str
    fault: str
    rung: str
    what: str


def _faults(project) -> list[dict]:
    path = project.folder / "out/report.json"
    return [finding for finding in files.read_json(path)["checks"] if finding["status"] == "failed"] if path.exists() else []


def _black_drawing(project, shot: Planned) -> bool:
    if shot.template.endswith(".py"):
        return False
    _, art = animate.ready(project, shot)
    plate = images.read(art.layers[0].png, cv2.IMREAD_GRAYSCALE)
    unit = plate.shape[1] / art.width
    for key in shot.camera:
        w, h = key.w * unit, key.w * unit * 9 / 16
        view = plate[max(0, round(key.y * unit - h / 2)):round(key.y * unit + h / 2), max(0, round(key.x * unit - w / 2)):round(key.x * unit + w / 2)]
        if view.size and view.mean() > DARK:
            return False
    return True


def _next(project, shot: Planned, fault: str, tries: list[str]) -> tuple[str, str] | None:
    """The cheapest repair that was not tried yet."""
    if len(tries) >= MOST or fault == "black" and _black_drawing(project, shot):
        return None
    own = shot.template.endswith(".py")                 # a scene has its own camera, and only Blender can draw it
    return next((step for step in LADDER[fault] if step[0] not in tries and not (own and step[0] != "L3") and not (step[0] == "L5" and shot.tier == "C")), None)


def plan(project) -> list[Retake]:
    """Decide on the next retakes, write them down and take the old clips away. Empty: nothing is left that a machine can do."""
    faults = [(finding["name"], id) for finding in _faults(project) if finding["name"] in LADDER for id in finding["shots"]]
    if not faults:
        return []
    kept, shots, result = animate.retakes(project), {shot.id: shot for shot in animate.as_planned(project)}, []
    for fault, id in faults:
        if id not in shots or id in [retake.shot for retake in result]:
            continue
        shot, now = shots[id], kept.get(id, {})
        if now.get("of") != animate.of(shot):
            now = {"of": animate.of(shot), "tries": [], "change": {}}
        if not (step := _next(project, shot, fault, now["tries"])):
            continue
        change = dict(now["change"])
        if step[0] == "L2":
            last = shot.camera[-1].model_dump()
            change["camera"] = [*(key.model_dump() for key in shot.camera if key.t < shot.seconds - 0.05), {**last, "t": shot.seconds, "w": round(min(last["w"], shot.camera[0].w) * CLOSER, 1), "ease": "linear"}]
        if step[0] == "L5":
            change["tier"] = "C"
        kept[id] = {**now, "tries": [*now["tries"], step[0]], "change": change}
        result.append(Retake(id, fault, *step))
    if result:
        files.write_json(animate.retakes_file(project), kept)
        animate.forget(project, [retake.shot for retake in result])
    return result


def told(project) -> list[str]:
    """What is still wrong, and the cheapest way out for a person."""
    if not (faults := _faults(project)):
        return []
    kept, shots, result = animate.retakes(project), {shot.id: shot for shot in animate.as_planned(project)}, []
    for finding in faults:
        if finding["name"] not in LADDER:
            result.append(f"{finding['name']}: {BY_HAND.get(finding['name'], 'Look at the named parts and run the step again.')}")
            continue
        for shot in (shots[id] for id in finding["shots"] if id in shots):
            tries = kept.get(shot.id, {}).get("tries", []) if kept.get(shot.id, {}).get("of") == animate.of(shot) else []
            if finding["name"] == "black" and _black_drawing(project, shot):
                result.append(f"Shot {shot.id}: the drawing itself is black here. Leave the shot out or choose another view in edits/shots.json (L7).")
            elif shot.template.endswith(".py"):
                result.append(f"Shot {shot.id} is still {finding['name']}. It is a scene of its own, so correct {shot.template} (L5).")
            else:
                result.append(f"Shot {shot.id} is still {finding['name']} after {'being made again twice' if len(tries) >= MOST else f'{len(tries)} retakes'}. Give it another view or more time in edits/shots.json (L1), or leave it out (L7).")
    return result
