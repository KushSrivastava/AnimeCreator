"""Makes the layers for the three M0 test shots. Masks are corrected by hand here; Tasks 16 and 17 do this automatically.

    .venv\\Scripts\\python.exe scripts\\m0_art.py clean     panels without lettering, and what the cut-out model finds
    .venv\\Scripts\\python.exe scripts\\m0_art.py layers    the layers of each shot
"""
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort
import yaml

from animecreator import ROOT, files, jobs

PAGES, HERE, OUT = ROOT / "tests/pages/ep14/en", ROOT / "tests/m0", ROOT / "tests/m0/build"
MODELS = ROOT / "models/files"


def read(path: Path, flags=cv2.IMREAD_COLOR) -> np.ndarray:
    return cv2.imdecode(np.fromfile(path, np.uint8), flags)


def write(path: Path, image: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imencode(path.suffix, image)[1].tofile(path)


def session(name: str) -> ort.InferenceSession:
    options = ort.SessionOptions()
    options.intra_op_num_threads = 6
    options.enable_cpu_mem_arena = False
    return ort.InferenceSession(str(MODELS / name), options, providers=["CPUExecutionProvider"])


def lettering(image: np.ndarray, seeds: list) -> np.ndarray:
    """The speech bubbles around the given points: pure white areas, with their letters and a small rim."""
    white = (image.min(axis=2) > 246).astype(np.uint8)
    count, labels = cv2.connectedComponents(white, connectivity=4)
    mask = np.zeros(white.shape, np.uint8)
    for x, y in seeds:
        near = labels[max(0, y - 40):y + 40, max(0, x - 40):x + 40]
        part = np.bincount(near[near > 0]).argmax()
        shape = cv2.findContours((labels == part).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
        cv2.drawContours(mask, shape, -1, 255, -1)
    return cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)))


def level(painted: np.ndarray, part: np.ndarray, unknown: np.ndarray) -> np.ndarray:
    """The model paints a little darker along the edge of a hole, which draws a faint outline of it. Take that small step away."""
    inside, outside = (cv2.distanceTransform((area > 0).astype(np.uint8), cv2.DIST_L2, 5) for area in (unknown, unknown == 0))

    def mean(picture, ring):
        weight = ring.astype(np.float32)
        return cv2.GaussianBlur(picture * weight[..., None], (0, 0), 4) / np.maximum(cv2.GaussianBlur(weight, (0, 0), 4), 1e-3)[..., None]
    step = mean(part.astype(np.float32), (outside > 0) & (outside < 6)) - mean(painted.astype(np.float32), (inside > 0) & (inside < 6))
    return (painted + step.clip(-8, 8) * np.exp(-inside / 10)[..., None]).clip(0, 255)


def fill(model, image: np.ndarray, mask: np.ndarray, limit: int = 900) -> np.ndarray:
    """Paint over the masked parts, one after another, from what surrounds them. All other pixels stay as they are."""
    done = image.copy()
    joined = cv2.dilate(mask, np.ones((61, 61), np.uint8))
    count, labels, boxes, _ = cv2.connectedComponentsWithStats(joined)
    todo = mask.copy()
    for i, (x, y, w, h, _) in enumerate(boxes[1:count], 1):
        room = max(60, int(0.35 * max(w, h)))
        x0, y0, x1, y1 = max(0, x - room), max(0, y - room), min(image.shape[1], x + w + room), min(image.shape[0], y + h + room)
        part, unknown = done[y0:y1, x0:x1], todo[y0:y1, x0:x1]
        hole = np.where(labels[y0:y1, x0:x1] == i, unknown, 0).astype(np.uint8)      # a neighbour's hole is filled in its own turn
        scale = min(1.0, limit / max(part.shape[:2]))
        size = [max(8, round(v * scale / 8) * 8) for v in (part.shape[1], part.shape[0])]
        small = cv2.cvtColor(cv2.resize(part, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB).astype(np.float32) / 255
        gap = (cv2.resize(unknown, size, interpolation=cv2.INTER_LINEAR) > 10).astype(np.float32)
        answer = model.run(None, {"image": (small * (1 - gap[..., None])).transpose(2, 0, 1)[None], "mask": gap[None, None]})[0][0]
        if answer.max() > 2:
            answer = answer / 255
        painted = cv2.cvtColor((answer.transpose(1, 2, 0).clip(0, 1) * 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
        painted = level(cv2.resize(painted, (part.shape[1], part.shape[0]), interpolation=cv2.INTER_CUBIC), part, unknown)
        soft = cv2.GaussianBlur(cv2.dilate(hole, np.ones((5, 5), np.uint8)), (0, 0), 2)[..., None] / 255.0
        done[y0:y1, x0:x1] = np.where(hole[..., None] > 0, painted, part * (1 - soft) + painted * soft).astype(np.uint8)
        todo[labels == i] = 0
    return done


def figures(model, image: np.ndarray) -> np.ndarray:
    """What the cut-out model takes for characters, 0 to 255."""
    h, w = image.shape[:2]
    scale = 1024 / max(h, w)
    small = cv2.resize(image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    top, left = (1024 - small.shape[0]) // 2, (1024 - small.shape[1]) // 2
    square = np.zeros((1024, 1024, 3), np.float32)
    square[top:top + small.shape[0], left:left + small.shape[1]] = cv2.cvtColor(small, cv2.COLOR_BGR2RGB) / 255.0
    mask = model.run(None, {"img": square.transpose(2, 0, 1)[None]})[0][0, 0]
    mask = mask[top:top + small.shape[0], left:left + small.shape[1]]
    return (cv2.resize(mask, (w, h), interpolation=cv2.INTER_CUBIC).clip(0, 1) * 255).astype(np.uint8)


def clean(shots: dict) -> None:
    for name, shot in shots.items():
        x0, y0, x1, y1 = shot["crop"]
        write(OUT / name / "source.png", read(PAGES / shot["page"])[y0:y1, x0:x1])
    with jobs.turn("LaMa"):
        model = session("lama-manga-dynamic.onnx")
        for name, shot in shots.items():
            start, image = time.time(), read(OUT / name / "source.png")
            mask = lettering(image, shot["bubbles"]) if shot["bubbles"] else np.zeros(image.shape[:2], np.uint8)
            write(OUT / name / "clean.png", fill(model, image, mask) if mask.any() else image)
            write(OUT / name / "bubbles.png", mask)
            print(name, image.shape, f"cleaned in {time.time() - start:.1f} s", flush=True)
        del model
        model = session("isnetis.onnx")
        for name in shots:
            write(OUT / name / "found.png", figures(model, read(OUT / name / "clean.png")))


def smooth(low: float, high: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def shape(size: tuple, outlines: list) -> np.ndarray:
    mask = np.zeros(size, np.uint8)
    for outline in outlines:
        cv2.fillPoly(mask, [np.array(outline, np.int32)], 255)
    return mask


def trace(image: np.ndarray, outline: list, band: int = 9) -> np.ndarray:
    """A rough outline, moved to where the colours really change. Only a narrow band around it may change."""
    x, y, w, h = cv2.boundingRect(np.array(outline, np.int32))
    x0, y0, x1, y1 = max(0, x - 40), max(0, y - 40), min(image.shape[1], x + w + 40), min(image.shape[0], y + h + 40)
    rough = shape(image.shape[:2], [outline])[y0:y1, x0:x1]
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * band + 1, 2 * band + 1))
    sure, maybe = cv2.erode(rough, disc, borderValue=255), cv2.dilate(rough, disc)
    marks = np.full(rough.shape, cv2.GC_BGD, np.uint8)
    marks[maybe > 0], marks[rough > 0], marks[sure > 0] = cv2.GC_PR_BGD, cv2.GC_PR_FGD, cv2.GC_FGD
    if min(w, h) > 60:
        cv2.grabCut(image[y0:y1, x0:x1], marks, None, np.zeros((1, 65)), np.zeros((1, 65)), 3, cv2.GC_INIT_WITH_MASK)
    solid = np.isin(marks, (cv2.GC_FGD, cv2.GC_PR_FGD)).astype(np.uint8) * 255
    solid = cv2.medianBlur(solid, 5)
    result = np.zeros(image.shape[:2], np.uint8)
    result[y0:y1, x0:x1] = solid
    return result


def bleed(colour: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Carry the colours of the edge outwards, so that no black or white shows when the picture is resized."""
    solid = (alpha > 0.03).astype(np.float32)
    spread, weight = colour * solid[..., None], solid.copy()
    for size in (2, 6, 18, 60):
        blurred, amount = cv2.GaussianBlur(spread, (0, 0), size), cv2.GaussianBlur(weight, (0, 0), size)
        empty = weight < 0.5
        spread[empty] = blurred[empty] / np.maximum(amount[empty], 1e-4)[:, None]
        weight[empty & (amount > 1e-3)] = 1
    return spread


def layers(shots: dict) -> None:
    with jobs.turn("ISNet"):
        model = session("isnetis.onnx")
        for name, shot in shots.items():
            for layer in shot["layers"]:
                if "found" in layer:
                    x0, y0, x1, y1 = layer["found"]
                    write(OUT / name / f"found_{layer['id']}.png", figures(model, read(OUT / name / "clean.png")[y0:y1, x0:x1]))
        del model
    with jobs.turn("LaMa"):
        model = session("lama-manga-dynamic.onnx")
        for name, shot in shots.items():
            cut(model, OUT / name, shot)


def cut(model, folder: Path, shot: dict) -> None:
    start, image = time.time(), read(folder / "clean.png")
    size, masks, hole = image.shape[:2], {}, np.zeros(image.shape[:2], np.uint8)
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))
    for layer in shot["layers"]:
        alpha = np.zeros(size, np.float32)
        if "found" in layer:
            x0, y0, x1, y1 = layer["found"]
            seen = read(folder / f"found_{layer['id']}.png", cv2.IMREAD_GRAYSCALE) / 255.0
            alpha[y0:y1, x0:x1] = smooth(0.2, 0.8, seen)
        for outline in layer.get("trace", []):
            alpha = np.maximum(alpha, cv2.GaussianBlur(trace(image, outline), (0, 0), 1.1) / 255.0)
        alpha = np.maximum(alpha, cv2.GaussianBlur(shape(size, layer.get("add", [])), (0, 0), 1.5) / 255.0)
        rim = 2 * layer.get("rim", 8) + 1                   # so much stays under the layer in front
        front = cv2.erode(shape(size, layer.get("minus", [])), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (rim, rim)), borderValue=255)
        masks[layer["id"]] = alpha * (1 - cv2.GaussianBlur(front, (0, 0), 1.5) / 255.0)
        hole |= (masks[layer["id"]] > 0.02).astype(np.uint8) * 255 | shape(size, layer.get("matte", []))
    hole = cv2.dilate(hole | shape(size, shot.get("hole", [])), disc)
    plate = fill(model, image, hole)
    # Loosely outlined parts also hold plain background. There the picture itself is better than what the model made of it.
    loose = shape(size, [part for layer in shot["layers"] for part in layer.get("matte", [])])
    solid = cv2.dilate((np.max(list(masks.values()), axis=0) > 0.02).astype(np.uint8) * 255, disc)
    other = cv2.dilate(cv2.GaussianBlur(cv2.absdiff(image, plate).max(axis=2).astype(np.float32), (0, 0), 2), disc)
    same = cv2.GaussianBlur(((loose > 0) & (solid == 0) & (other < 14)).astype(np.float32), (0, 0), 4)[..., None]
    plate = (plate * (1 - same) + image * same).round().astype(np.uint8)
    write(folder / "plate.png", plate)
    entries = [{"id": "plate", "png": "plate.png", "depth": shot.get("plate_depth", 0.0), "box": [0, 0, size[1], size[0]], "role": "plate"}]
    for layer in shot["layers"]:
        alpha = masks[layer["id"]]
        # What differs from the filled background close to a cut-out is its own outline, so it goes along with it.
        area = np.maximum(cv2.GaussianBlur(shape(size, layer.get("matte", [])), (0, 0), 5), cv2.GaussianBlur(cv2.dilate((alpha > 0.4) * np.uint8(255), disc), (0, 0), 1.5)) / 255.0
        other = cv2.absdiff(image, plate).max(axis=2).astype(np.float32)
        taken = np.max([m for key, m in masks.items() if key != layer["id"]] + [shape(size, layer.get("minus", [])) / 255.0], axis=0)
        alpha = np.maximum(alpha, smooth(3, 45, cv2.GaussianBlur(other, (0, 0), 0.7)) * area * (1 - taken))
        a = alpha[..., None]
        colour = np.where(a > 0.03, (image - (1 - a) * plate) / np.maximum(a, 0.03), image).clip(0, 255).astype(np.float32)
        colour = bleed(colour, alpha)
        ys, xs = np.nonzero(alpha > 0.01)
        x0, y0, x1, y1 = max(0, xs.min() - 4), max(0, ys.min() - 4), min(size[1], xs.max() + 5), min(size[0], ys.max() + 5)
        cut_out = np.dstack([colour, alpha * 255])[y0:y1, x0:x1].round().clip(0, 255).astype(np.uint8)
        write(folder / f"{layer['id']}.png", cut_out)
        entries.append({"id": layer["id"], "png": f"{layer['id']}.png", "depth": layer["depth"], "role": layer.get("role", "cast"),
                        "box": [int(x0), int(y0), int(x1), int(y1)]})
    if "fire" in shot:
        b, _, r = (plate[..., i].astype(np.float32) for i in range(3))
        hot = smooth(120, 200, r) * smooth(20, 90, np.maximum(r - b, (b > 200) * 90.0))
        rows = smooth(shot["fire"]["below"], shot["fire"]["below"] + 160, np.arange(size[0], dtype=np.float32))[:, None]
        write(folder / shot["fire"]["file"], (cv2.GaussianBlur(hot * rows, (0, 0), 14) * 255).astype(np.uint8))
    if "ground" in shot:                                    # how far away each row of the ground lies, seen from above it
        g = shot["ground"]
        depth = np.minimum(shot["plate_depth"], (1 + g["near"]) * (size[0] - g["horizon"]) / np.maximum(1.0, np.arange(size[0]) - g["horizon"]) - 1)
        near = np.repeat(((shot["plate_depth"] - depth) / (shot["plate_depth"] - g["near"]))[:, None], 64, 1)
        write(folder / g["file"], (near * 65535).round().astype(np.uint16))
    files.write_json(folder / "layers.json", {"width": size[1], "height": size[0], "layers": entries})
    print(folder.name, len(entries), f"layers in {time.time() - start:.1f} s", flush=True)


if __name__ == "__main__":
    plan = yaml.safe_load((HERE / "art.yaml").read_text(encoding="utf-8"))
    chosen = {name: plan[name] for name in sys.argv[2:] or plan}
    {"clean": clean, "layers": layers}[sys.argv[1]](chosen)
