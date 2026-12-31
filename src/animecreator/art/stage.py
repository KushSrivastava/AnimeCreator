"""Stage 7: the art of every panel. Shots of the same panel share it. Panels that did not change are kept."""
import shutil
import time
from pathlib import Path

import cv2
import numpy as np

from animecreator import files, images, jobs, models, screen, stages
from animecreator.art import layers
from animecreator.stages import Stage

VERSION, LOOSE = 8, 2                                   # raise the first when all pictures change, the second when only loose figures do
LARGEST = 900                                           # pixels that the painting model sees at once
MOST_CHANGED = 0.35                                     # of a panel. With larger balloons a person should know that much of the picture is painted


class Painter:
    """Fills holes from what surrounds them, with LaMa."""

    def __init__(self):
        self.model = models.session("inpaint")

    def __call__(self, picture: np.ndarray, mask: np.ndarray) -> np.ndarray:
        done, todo = picture.copy(), mask.copy()
        count, labels, boxes, _ = cv2.connectedComponentsWithStats(cv2.dilate(mask, np.ones((61, 61), np.uint8)))
        for i, (x, y, w, h, _) in enumerate(boxes[1:count], 1):
            room = max(60, int(0.35 * max(w, h)))
            x0, y0, x1, y1 = max(0, x - room), max(0, y - room), min(picture.shape[1], x + w + room), min(picture.shape[0], y + h + room)
            part, unknown = done[y0:y1, x0:x1], todo[y0:y1, x0:x1]
            if not unknown.any():
                continue
            here = labels[y0:y1, x0:x1] == i            # a neighbour's hole is filled in its own turn
            painted = self._paint(part, unknown)
            done[y0:y1, x0:x1] = np.where((here & (cv2.dilate(unknown, images.disc(12)) > 0))[..., None], painted, part)
            todo[labels == i] = 0
        return done

    def _paint(self, part: np.ndarray, unknown: np.ndarray) -> np.ndarray:
        scale = min(1.0, LARGEST / max(part.shape[:2]))
        size = [max(8, round(v * scale / 8) * 8) for v in (part.shape[1], part.shape[0])]
        small = cv2.cvtColor(cv2.resize(part, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
        gap = (cv2.resize(unknown, size, interpolation=cv2.INTER_LINEAR) > 10).astype(np.float32)
        answer = self.model.run(None, {"image": (small * (1 - gap[..., None])).transpose(2, 0, 1)[None], "mask": gap[None, None]})[0][0]
        answer = answer / 255 if answer.max() > 2 else answer
        painted = cv2.cvtColor((answer.transpose(1, 2, 0).clip(0, 1) * 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
        return cv2.resize(painted, (part.shape[1], part.shape[0]), interpolation=cv2.INTER_CUBIC)


class Finder:
    """What the cut-out model takes for a character, 0 to 255."""

    def __init__(self):
        self.model = models.session("cutout")

    def __call__(self, picture: np.ndarray, box=None) -> np.ndarray:
        h, w = picture.shape[:2]
        scale = 1024 / max(h, w)
        small = cv2.resize(picture, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
        top, left = (1024 - small.shape[0]) // 2, (1024 - small.shape[1]) // 2
        square = np.zeros((1024, 1024, 3), np.float32)
        square[top:top + small.shape[0], left:left + small.shape[1]] = cv2.cvtColor(small, cv2.COLOR_BGR2RGB) / 255.0
        mask = self.model.run(None, {"img": square.transpose(2, 0, 1)[None]})[0][0, 0]
        return (cv2.resize(mask[top:top + small.shape[0], left:left + small.shape[1]], (w, h), interpolation=cv2.INTER_CUBIC).clip(0, 1) * 255).astype(np.uint8)


def work(job: dict) -> dict:
    """Runs in its own process, so that the memory of the models is free again afterwards."""
    import psutil
    paint, find, seconds = Painter(), Finder(), {}
    for panel in job["panels"]:
        start, out = time.monotonic(), Path(panel["out"])
        fresh = out.with_name(out.name + ".part")
        shutil.rmtree(fresh, ignore_errors=True)
        layers.build({**panel, "out": str(fresh)}, paint, find)
        shutil.rmtree(out, ignore_errors=True)
        fresh.rename(out)
        seconds[panel["id"]] = round(time.monotonic() - start, 1)
    return {"seconds": seconds, "peak_mb": round(psutil.Process().memory_info().peak_wset / 1024 ** 2)}


def panel_jobs(project) -> list[dict]:
    """One job for each panel, with a stamp of everything that its art depends on."""
    read, reading = stages.effective(project, "read"), stages.effective(project, "reading")
    pages, notes, kinds = {p["id"]: p for p in read["pages"]}, {n["id"]: n for n in reading["panels"]}, {t["id"]: "sign" if t.get("keep") else t["kind"] for t in reading["texts"]}
    boxes = {t["id"]: t["box"] for t in reading["texts"] if t.get("box")}
    result, marks = [], {id: files.digest(project.folder / page["file"]) for id, page in pages.items()}
    for panel in read["panels"]:
        areas = [{"id": t["id"], "text": t["bbox"], "lines": t["lines"], "bubble": t["bubble"], "kind": kinds.get(t["id"], t["kind"])}
                 for t in read["texts"] if t["panel"] == panel["id"] and kinds.get(t["id"], t["kind"]) != "sign"]
        x0, y0, x1, y1 = panel["bbox"]
        for area in areas:
            if box := boxes.get(area["id"]):
                area |= {"lines": [], "bubble": None, "text": [round(v) for v in (x0 + box[0] * (x1 - x0) / 1000, y0 + box[1] * (y1 - y0) / 1000,
                                                                                x0 + box[2] * (x1 - x0) / 1000, y0 + box[3] * (y1 - y0) / 1000)]}
        job = {"id": panel["id"], "page": str(project.folder / pages[panel["page"]]["file"]), "panel": panel, "areas": areas, "note": notes[panel["id"]],
               "out": str(project.folder / "art" / panel["id"])}
        drawn = {key: job["note"].get(key) for key in ("figures", "crop", "air", "erase", "behind") if key != "behind" or job["note"].get(key)}
        if any(figure.get("layer", "auto") != "soft" for figure in drawn["figures"] or []):
            drawn["loose"] = LOOSE
        if (form := screen.of(project)) is not screen.WIDE:
            job["aspect"] = drawn["aspect"] = form.aspect
        result.append({**job, "stamp": files.digest("art", VERSION, marks[panel["page"]], panel["bbox"], areas, drawn)})
    return result


def run(project) -> None:
    wanted = panel_jobs(project)
    keep = {job["id"] for job in wanted}
    for old in (project.folder / "art").glob("*"):
        if old.is_dir() and old.name not in keep:
            shutil.rmtree(old)
    todo = [job for job in wanted if not _is_ready(job)]
    for start in range(0, len(todo), 8):                # a long chapter gives its memory back now and then
        part = todo[start:start + 8]
        with jobs.turn("preparing the art"):
            jobs.run_worker("animecreator.art.stage", {"panels": part}, timeout=120 + 90 * len(part))


def _is_ready(job: dict) -> bool:
    about = Path(job["out"], "about.json")
    return about.exists() and files.read_json(about)["stamp"] == job["stamp"]


def check(project) -> list[str]:
    problems = []
    for job in panel_jobs(project):
        art = layers.load(Path(job["out"]))
        if art.layers[0].role != "plate":
            problems.append(f"panel {job['id']} has no background")
    return problems


def told(project) -> list[str]:
    """What is good to know about the art, though nothing is wrong."""
    found = {path.parent.name: files.read_json(path).get("lettering", 0) for path in sorted((project.folder / "art").glob("*/about.json"))}
    return [f"In panel {id} lettering covered {part:.0%} of the drawing, so that much of it is painted." for id, part in found.items() if part > MOST_CHANGED]


STAGE = Stage("art", 10 * VERSION + LOOSE, inputs=("read.json", "reading.json", "pages"), outputs=("art",), run=run, check=check, settings=("aspect",))
