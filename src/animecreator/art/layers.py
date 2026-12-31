"""The layers of a panel: `layers.json` and one PNG for each layer."""
import re
from pathlib import Path

import cv2
import numpy as np
from pydantic import ValidationError

from animecreator import files, images
from animecreator.art import canvas, clean, cutout, extend, mouth
from animecreator.errors import AppError
from animecreator.schema import Layer, PanelNote, ShotArt


def load(folder: Path) -> ShotArt:
    try:
        art = ShotArt(**files.read_json(folder / "layers.json"))
    except FileNotFoundError:
        raise AppError("art_missing", f"{folder.name} has no layers.json.", "Run the art step for this shot.") from None
    except ValidationError as error:
        first = error.errors()[0]
        raise AppError("art_broken", f"{folder.name}/layers.json: {'.'.join(map(str, first['loc']))}: {first['msg']}.",
                       "Run the art step for this shot again.") from error
    for layer in art.layers:
        layer.png = folder / layer.png
        if not layer.png.exists():
            raise AppError("art_missing", f"The picture {layer.png.name} of layer {layer.id} is missing in {folder.name}.",
                           "Run the art step for this shot again.")
    return art


# ---- making them

DEPTH = {"far": 0.22, "middle": 0.12, "near": 0.0, "front": -0.15}
BEHIND = 0.32                                           # the background, as soon as something comes loose from it
GOOD = 0.5                                              # a cut-out with a lower score is not used
STEP = 1 / 255
ROOM = 18                                               # so far around a loose figure the background is painted. Small strokes beside it go with the figure
IN_PLACE = {"still", "talk", "sit", "sleep", "think", "lean", "tremble", "hover", "laugh", "shout", "sway"}      # small movements


TAKEN = {"plate", "changed", "fire", "con", "nul", "aux", "prn"}         # other pictures of a panel, and names that Windows does not allow


def names(figures: list) -> list[tuple]:
    """(layer name, figure) from far to near. A second figure of the same kind gets a number."""
    found = {}
    for figure in sorted(figures, key=lambda figure: -DEPTH[figure.depth]):
        who = re.sub(r"[^\w-]+", "_", figure.who).strip("_") or "figure"          # it becomes the name of a file
        found[next(n for n in (who, *(f"{who}_{i}" for i in range(2, 999))) if n not in found and n.lower() not in TAKEN)] = figure
    return list(found.items())


def build(job: dict, paint, find) -> None:
    """Lettering out, more room, figures loose, and the background behind them painted. Then `layers.json`, and `about.json` with what was done."""
    note, panel, folder = PanelNote(**job["note"]), job["panel"], Path(job["out"])
    place = canvas.of(panel, note, job.get("aspect", canvas.ASPECT))
    x0, y0, x1, y1 = place.crop
    page = images.read(Path(job["page"]))
    source = page[y0:y1, x0:x1]
    if place.scale < 1:
        source = cv2.resize(source, (round((x1 - x0) * place.scale), round((y1 - y0) * place.scale)), interpolation=cv2.INTER_AREA)
    source = np.ascontiguousarray(source)
    areas = {area.get("id", str(number)): _area(area, place) for number, area in enumerate(job["areas"])}
    left, top = place.pad[:2]
    cleaned = clean.run(source, list(areas.values()), paint, [[(x - left, y - top) for x, y in (place.point(*p) for p in part)] for part in note.erase])
    cleaned = clean.go_on(cleaned, [([(x - left, y - top) for x, y in (place.point(*p) for p in thing.outline)], place.size(thing.line, 0)[0], thing.ink) for thing in note.behind])
    picture = extend.by(cleaned.image, place.pad, paint).image
    size, about = picture.shape[:2], {"cut": {}, "soft": {}, "left_out": [], "mouths": {}, "lettering": round(float((cleaned.mask > 0).mean()), 4), "pad": place.pad}

    cuts, softs = [], []
    for name, figure in names(note.figures):
        box = place.box(figure.box)
        points = [place.point(*p) for p in (figure.head, *((e.x, e.y) for e in figure.eyes)) if p]
        outlines = {key: [[place.point(*p) for p in part] for part in getattr(figure, key)] for key in ("outline", "plus", "minus")}
        alpha, how_good = None, 0.0
        if figure.layer != "soft":
            body = [place.point(*p) for p in (figure.neck, figure.chest) if p]
            alpha = cutout.alpha(picture, box, find, points=points + body, **outlines)
            how_good = 1.0 if figure.outline or figure.layer == "cut" else cutout.score(alpha, box, points, place.point(*figure.chest) if figure.chest else None)
        if alpha is not None and how_good >= GOOD and (alpha > 0.5).any():
            cuts.append((name, DEPTH[figure.depth], alpha))
            about["cut"][name] = how_good
        elif figure.motion in IN_PLACE or figure.layer == "soft":
            patch = _patch(size, box, alpha)
            if (patch > 0.5).any():
                softs.append((name, patch))
                about["soft"][name] = how_good
            else:
                about["left_out"].append(f"{name}: too small to move by itself")
        else:
            about["left_out"].append(f"{name}: the cut-out is not good enough to let it {figure.motion} ({how_good})")
    for number, (name, depth, alpha) in enumerate(cuts):                # what is nearer covers what is farther
        for _, _, nearer in cuts[number + 1:]:
            alpha = alpha * (1 - cv2.erode(nearer, images.disc(3)))
        cuts[number] = (name, depth, alpha)
    for name, _, alpha in cuts:
        if not (alpha > 0.5).any():
            del about["cut"][name]
            about["left_out"].append(f"{name}: hidden behind others")
    cuts = [cut for cut in cuts if cut[0] in about["cut"]]

    plate, back = picture, BEHIND if cuts else 0.0
    if cuts:
        hole = cv2.dilate((np.max([alpha for _, _, alpha in cuts], axis=0) > 0.02).astype(np.uint8) * 255, images.disc(ROOM))
        hole |= _islands(hole)
        stay = cutout.shape(size, [[place.point(*p) for p in part] for figure in note.figures for part in figure.stays])
        plate = _quiet(picture, clean.fill(picture, hole & ~stay, paint).image, stay)
    folder.mkdir(parents=True, exist_ok=True)
    images.write(folder / "plate.png", plate)
    images.write(folder / "changed.png", cv2.copyMakeBorder(cleaned.mask, place.pad[1], place.pad[3], left, place.pad[2], cv2.BORDER_CONSTANT, value=0))      # where lettering was
    entries = [Layer(id="plate", png="plate.png", depth=back, box=(0, 0, size[1], size[0]), role="plate")]
    for name, alpha in softs:
        entries.append(_save(folder, name, plate.astype(np.float32), alpha, back, "cast"))      # without the figures that came loose
    whole = plate.astype(np.float32)                    # what the picture is so far, layer over layer
    nearest = np.argmin([cv2.distanceTransform((alpha <= 0.02).astype(np.uint8), cv2.DIST_L2, 5) for _, _, alpha in cuts[::-1]], axis=0) if cuts else None
    for number, (name, depth, alpha) in enumerate(cuts):
        others = np.max([a for i, (_, _, a) in enumerate(cuts) if i != number] or [np.zeros(size, np.float32)], axis=0)
        colour, alpha = _loose(picture, plate, whole, alpha, others, nearest == len(cuts) - 1 - number)
        entries.append(_save(folder, name, colour, alpha, depth, "cast"))
        whole = whole * (1 - alpha[..., None]) + colour * alpha[..., None]
    whole, behind = _around(page, source, cleaned.image, place) if any(a.kind == "sfx" for a in areas.values()) else (None, None)
    for id, area in areas.items():                      # a drawn sound comes back when it is heard
        if area.kind == "sfx":
            limit = np.zeros(size, np.float32)
            a, b, c, d = clean._inside([v + p for v, p in zip(area.text, (left, top, left, top))], size, 10)
            limit[b:d, a:c] = 1
            different = cv2.absdiff(whole, behind).max(axis=2).astype(np.float32)
            alpha = images.soft(10, 70, cv2.GaussianBlur(different, (0, 0), 0.7)).astype(np.float32) * limit * _ink(whole, behind, different * limit)
            if (alpha > 0.5).any():
                entries.append(_save(folder, f"sfx_{id}", cutout.bleed(_unmix(whole, behind, alpha), alpha), alpha, -0.02, "front"))
    for name, figure in names(note.figures):
        if figure.mouth and figure.mouth.drawn == "open" and (name in about["cut"] or name in about["soft"]):
            found = mouth.take(picture, *place.point(figure.mouth.x, figure.mouth.y), *place.size(figure.mouth.w, figure.mouth.h))
            if found:
                for key in ("skin", "lips", "line"):
                    images.write(folder / f"{name}-{key}.png", found[key])
                    found[key] = f"{name}-{key}.png"
                about["mouths"][name] = found
    if "fire" in note.air:
        _fire(plate, folder / "fire.png")
    files.write_json(folder / "about.json", {**about, "stamp": job.get("stamp", "")})
    files.write_json(folder / "layers.json", ShotArt(width=size[1], height=size[0], layers=entries).model_dump(mode="json"))


def _ink(whole: np.ndarray, behind: np.ndarray, different: np.ndarray) -> np.ndarray:
    """How much of each pixel is the colour of the letters. Painted background is never quite the old one, and that is no letter."""
    strong = different > 0.7 * np.percentile(different[different > 20], 95) if (different > 20).any() else different > 255
    if not strong.any():
        return np.ones(different.shape, np.float32)
    ink = np.median(whole[strong], axis=0).astype(np.float32)
    if (np.abs(whole[strong] - ink).max(axis=1) < 45).mean() < 0.6:      # letters of several colours
        return np.ones(different.shape, np.float32)
    way = ink - behind.astype(np.float32)
    share = ((whole.astype(np.float32) - behind) * way).sum(axis=2) / np.maximum((way ** 2).sum(axis=2), 1)
    away = np.linalg.norm(whole.astype(np.float32) - behind - share[..., None] * way, axis=2)       # a colour that lies beside the way from background to ink
    return (images.soft(0.35, 0.85, share) * (1 - images.soft(35, 70, away))).astype(np.float32)


def _around(page: np.ndarray, source: np.ndarray, cleaned: np.ndarray, place) -> tuple[np.ndarray, np.ndarray]:
    """The canvas as it is on the page, and the same without lettering. Drawn sounds often reach over the edge of their panel."""
    left, top, right, bottom = place.pad
    more = [round(p / place.scale) for p in place.pad]
    x0, y0, x1, y1 = place.crop
    a, b, c, d = max(0, x0 - more[0]), max(0, y0 - more[1]), min(page.shape[1], x1 + more[2]), min(page.shape[0], y1 + more[3])
    part = cv2.copyMakeBorder(page[b:d, a:c], b - (y0 - more[1]), y1 + more[3] - d, a - (x0 - more[0]), x1 + more[2] - c, cv2.BORDER_REPLICATE)
    whole = cv2.resize(part, (place.width, place.height), interpolation=cv2.INTER_AREA)
    inside = (slice(top, top + source.shape[0]), slice(left, left + source.shape[1]))
    whole[inside] = source
    beside = np.ones(whole.shape[:2], bool)
    beside[inside] = False
    grown = cv2.copyMakeBorder(cleaned, top, bottom, left, right, cv2.BORDER_REPLICATE)
    if beside.any():                                    # paper, or the last rows of the picture that lie outside the crop
        paper = np.median(whole[beside], axis=0)
        nearer = np.abs(whole - paper).max(axis=2) < cv2.absdiff(whole, grown).max(axis=2)
        grown[beside & nearer] = paper
    return whole, grown


def _area(area: dict, place) -> clean.Area:
    def move(box):
        (a, b), (c, d) = ([v - p for v, p in zip(place.from_page(*corner), place.pad)] for corner in (box[:2], box[2:]))
        return [a, b, c, d]
    return clean.Area(move(area["text"]), [move(line) for line in area["lines"]], move(area["bubble"]) if area["bubble"] else None, area["kind"])


def _patch(size: tuple, box: list, seen: np.ndarray | None) -> np.ndarray:
    """A soft piece of the picture around a figure. It moves a little over the unchanged picture, so there is no hole and no edge."""
    x0, y0, x1, y1 = box
    feather = max(10, round(0.09 * min(x1 - x0, y1 - y0)))
    solid = np.zeros(size, np.uint8)
    if seen is not None and (seen[y0:y1, x0:x1] > 0.3).mean() > 0.12:
        solid = cv2.dilate((seen > 0.3).astype(np.uint8) * 255, images.disc(feather))
    else:
        cv2.rectangle(solid, (x0 + feather, y0 + feather), (x1 - feather, y1 - feather), 255, -1)
        solid = cv2.dilate(cv2.erode(solid, images.disc(2 * feather)), images.disc(2 * feather))
    limit = np.zeros(size, np.uint8)                    # it ends inside its box, but not where the picture itself ends
    limit[0 if y0 < 3 else y0 + feather:size[0] if y1 > size[0] - 3 else y1 - feather, 0 if x0 < 3 else x0 + feather:size[1] if x1 > size[1] - 3 else x1 - feather] = 255
    away = cv2.distanceTransform(255 - (solid & limit), cv2.DIST_L2, 5)
    return (1 - images.soft(0, feather, away)).astype(np.float32)


def _unmix(picture: np.ndarray, behind: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    a = alpha[..., None]
    return np.where(a > 0, (picture - (1 - a) * behind) / np.maximum(a, STEP / 2), picture).clip(0, 255).astype(np.float32)


def _quiet(picture: np.ndarray, plate: np.ndarray, stay: np.ndarray) -> np.ndarray:
    """The painted background, but still the drawing where both are almost the same. Else the figure would carry the small differences along as specks."""
    different = cv2.GaussianBlur(cv2.absdiff(picture, plate).max(axis=2).astype(np.float32), (0, 0), 1.5)
    share = np.where(stay > 0, 0, images.soft(5, 12, different))[..., None]
    return (picture + (plate.astype(np.float32) - picture) * share).round().astype(np.uint8)


def _islands(hole: np.ndarray) -> np.ndarray:
    """Small pieces of the old picture inside a hole, such as the sky between an arm and a body. They would stay as a spot in the painted background."""
    _, labels, boxes, _ = cv2.connectedComponentsWithStats((hole == 0).astype(np.uint8), connectivity=4)
    x, y, w, h, area = boxes.T
    small = (x > 0) & (y > 0) & (x + w < hole.shape[1]) & (y + h < hole.shape[0]) & (area < 0.02 * hole.size)
    small[0] = False                                    # the hole itself
    return small[labels].astype(np.uint8) * 255


def _least(picture: np.ndarray, behind: np.ndarray) -> np.ndarray:
    """How solid a layer must be to turn one picture into the other, with some room so that its colours do not become extreme."""
    away = picture.astype(np.float32) - behind
    part = np.where(away > 0, away / np.maximum(255 - behind, 1), -away / np.maximum(behind, 1)).max(axis=2)
    return np.where(np.abs(away).max(axis=2) > 0.5, 1.6 * part, 0).clip(0, 1)


def _loose(picture: np.ndarray, plate: np.ndarray, behind: np.ndarray, alpha: np.ndarray, others: np.ndarray, own: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Colours without the background in them. What differs from the background close to a figure is its own outline and goes along.

    In its place the layer gives the drawing exactly: where it is the nearest one (`own`), it also carries what the painting changed around it.
    """
    around = cv2.GaussianBlur(cv2.dilate((alpha > 0.4) * np.uint8(255), images.disc(8)), (0, 0), 1.5) / 255.0
    different = cv2.GaussianBlur(cv2.absdiff(picture, plate).max(axis=2).astype(np.float32), (0, 0), 0.7)
    alpha = np.maximum(alpha, images.soft(3, 45, different) * around * (1 - others))
    alpha = np.maximum(np.where(alpha > 0.02, alpha, 0), _least(picture, behind) * own)
    alpha = (np.ceil(alpha / STEP - 1e-3) * STEP).clip(0, 1).astype(np.float32)          # as it is saved
    return cutout.bleed(_unmix(picture, behind, alpha), alpha, 0).round().clip(0, 255), alpha


def _save(folder: Path, name: str, colour: np.ndarray, alpha: np.ndarray, depth: float, role: str) -> Layer:
    ys, xs = np.nonzero(alpha > STEP / 2)
    x0, y0, x1, y1 = max(0, xs.min() - 4), max(0, ys.min() - 4), min(alpha.shape[1], xs.max() + 5), min(alpha.shape[0], ys.max() + 5)
    images.write(folder / f"{name}.png", np.dstack([colour, alpha * 255])[y0:y1, x0:x1].round().clip(0, 255).astype(np.uint8))
    return Layer(id=name, png=f"{name}.png", depth=depth, box=(int(x0), int(y0), int(x1), int(y1)), role=role)


def _fire(plate: np.ndarray, out: Path) -> None:
    """White where flames can move: hot and bright colours."""
    b, _, r = (plate[..., i].astype(np.float32) for i in range(3))
    hot = images.soft(120, 200, r) * images.soft(20, 90, np.maximum(r - b, (b > 200) * (r > 235) * 90.0))
    images.write(out, (cv2.GaussianBlur(hot, (0, 0), 14) * 255).astype(np.uint8))


def together(folder: Path) -> tuple[np.ndarray, np.ndarray]:
    """All layers of a panel as they lie before anything moves, and where the edges of the loose ones are."""
    art = load(folder)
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
