"""Stage 2: panels, lettering and reading order of every page. Local models and rules only; nothing leaves the laptop."""
import re

import cv2
import numpy as np

from animecreator import files, images, jobs
from animecreator.read import order, panels
from animecreator.schema import Read
from animecreator.sound import sfx
from animecreator.stages import Stage

SURE = 0.85                                             # below this a person should look at a reading


def _box_shape(page: np.ndarray, text: tuple) -> float:
    """How much of its own rectangle the plain area around the letters fills. A caption box gives about 1, a round bubble 0.8."""
    high, wide = page.shape[:2]
    reach = round(0.6 * min(text[2] - text[0], text[3] - text[1])) + 30
    x0, y0, x1, y1 = max(0, text[0] - reach), max(0, text[1] - reach), min(wide, text[2] + reach), min(high, text[3] + reach)
    part = page[y0:y1, x0:x1].astype(int)
    inner = part[text[1] - y0:text[3] - y0, text[0] - x0:text[2] - x0].reshape(-1, 3)
    values, counts = np.unique(inner // 12, axis=0, return_counts=True)
    paper = values[counts.argmax()] * 12 + 6
    same = (np.abs(part - paper).max(axis=2) < 22).astype(np.uint8)
    if same[text[1] - y0:text[3] - y0, text[0] - x0:text[2] - x0].mean() < 0.35:
        return 0.0                                      # letters straight on the picture
    _, areas, stats, _ = cv2.connectedComponentsWithStats(same)
    middle = areas[text[1] - y0:text[3] - y0, text[0] - x0:text[2] - x0]
    label = np.bincount(middle[middle > 0]).argmax()
    x, y, w, h, _ = stats[label]
    if x == 0 or y == 0 or x + w == x1 - x0 or y + h == y1 - y0:
        return 0.0                                      # it goes on, so it is the picture and no box
    outline, _ = cv2.findContours((areas == label).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    return max(cv2.contourArea(c) for c in outline) / max(1, (w - 1) * (h - 1))


def _kind(page: np.ndarray, area, read, lang: str, usual: float) -> tuple[str, bool]:
    """What this lettering is, and whether that is certain. A reader or a person can correct it later."""
    known, shape = sfx.for_word(read.text, lang), _box_shape(page, area.bbox)
    if known and shape == 0 or area.kind == "free" and usual and read.height > 2.2 * usual:
        return "sfx", bool(known)
    if shape > 0.965:
        return "narration", True
    if area.kind == "bubble":
        return "speech", True
    if len(re.findall(r"\w+", read.text)) >= 3 or lang in ("ja", "zh") and len(read.text) > 6:
        return "narration", False
    return "sign", False


def texts(page: np.ndarray, boxes: list, detector, reader, lang: str, direction: str | None = None) -> list[dict]:
    """The lettering of one page (BGR) in reading order. `boxes` are the panels in reading order."""
    areas = detector.run(page)
    read = reader.read(page, areas, lang)
    heights = [r.height for r, area in zip(read, areas) if r.text and area.kind == "bubble"]
    usual, direction = float(np.median(heights)) if heights else 0.0, direction or ("rtl" if lang == "ja" else "ltr")
    inside = [[] for _ in boxes]
    for area, r in zip(areas, read):
        if not re.search(r"[^\W_]|[!?！？…]", r.text):
            if area.kind == "free" or r.text and not area.bubble:        # specks, drawn lines, dots for eyes. An empty bubble is kept, a person can fill it
                continue
        elif not area.bubble and r.confidence < 0.5 and len(re.findall(r"\w", r.text)) <= 2 and re.search(r"\w", r.text):
            continue                                    # eyes again, read as "4" or "oo"
        middle = (area.bbox[0] + area.bbox[2]) / 2, (area.bbox[1] + area.bbox[3]) / 2
        away = lambda b: max(b[0] - middle[0], 0, middle[0] - b[2]) + max(b[1] - middle[1], 0, middle[1] - b[3])  # noqa: E731
        inside[min(range(len(boxes)), key=lambda i: away(boxes[i]))].append((area, r))
    found = []
    for number, group in enumerate(inside):
        for i in order.sort([area.bbox for area, _ in group], direction):
            area, r = group[i]
            kind, certain = _kind(page, area, r, lang, usual)
            found.append({"panel": number, "bbox": area.bbox, "kind": kind, "source_text": r.text, "source_lang": lang, "confidence": r.confidence,
                          "lines": r.lines, "bubble": area.bubble, "sure": certain and r.confidence >= SURE})
    return found


def _language(pages: list[dict], folder, detector, reader) -> str:
    """Try a few bubbles of the first pages with the Korean and the Japanese model and look at the letters."""
    from animecreator.read import ocr
    seen = {"ko": [], "ja": []}
    for page in pages[:4]:
        picture = images.read(folder / page["file"])
        areas = [area for area in detector.run(picture) if area.kind == "bubble"][:5]
        for lang in seen:
            seen[lang] += [r for r in reader.read(picture, areas, lang) if r.text]
    sure = {lang: sum(r.confidence * len(r.text) for r in rs) / max(1, sum(len(r.text) for r in rs)) for lang, rs in seen.items()}
    text = {lang: "".join(r.text for r in rs) for lang, rs in seen.items()}
    if ocr.language(text["ko"]) == "ko" and sure["ko"] > min(0.8, sure["ja"]):
        return "ko"
    return ocr.language(text["ja"]) if text["ja"] else "en"


def _name(prefix: str, picture: np.ndarray, page: str, used: set) -> str:
    """An id from the page and the picture itself, so that it stays the same when other things are added."""
    name = f"{prefix}_{files.digest(page, cv2.resize(picture, (24, 24), interpolation=cv2.INTER_AREA).tolist())[:8]}"
    while name in used:
        name += "b"
    used.add(name)
    return name


def work(job: dict) -> dict:
    """Runs in its own process, so that the memory of the models is free again afterwards."""
    from pathlib import Path

    from animecreator.read import detect, ocr
    folder, pages = Path(job["folder"]), job["pages"]
    detector, reader, used = detect.Detector(), ocr.Reader(), set()
    lang = job["lang"] if job["lang"] != "auto" else _language(pages, folder, detector, reader)
    direction = job["direction"]
    if direction == "auto":
        direction = "strip" if job["layout"] == "strip" else "rtl" if lang == "ja" else "ltr"
    result = {"direction": direction, "pages": pages, "panels": [], "texts": []}
    for page in pages:
        picture = images.read(folder / page["file"])
        found = panels.find(picture, direction)
        names = []
        for panel in found:
            x0, y0, x1, y1 = panel.bbox
            names.append(_name("n", picture[y0:y1, x0:x1], page["id"], used))
            result["panels"].append({"id": names[-1], "page": page["id"], "bbox": panel.bbox, "order": len(result["panels"]), "borderless": panel.borderless})
        for text in texts(picture, [panel.bbox for panel in found], detector, reader, lang, "rtl" if direction == "rtl" else "ltr"):
            x0, y0, x1, y1 = text["bbox"]
            result["texts"].append({**text, "id": _name("t", picture[y0:y1, x0:x1], page["id"], used), "page": page["id"],
                                    "panel": names[text["panel"]], "order": len(result["texts"])})
    return result


def run(project) -> None:
    given = project.read("pages")
    job = {"folder": str(project.folder), "pages": given["pages"], "layout": given["layout"],
           "lang": project.settings["source_lang"], "direction": project.settings["direction"]}
    with jobs.turn("reading the pages"):
        found = jobs.run_worker("animecreator.read.stage", job, timeout=120 + 60 * len(given["pages"]))
    files.write_json(project.folder / "read.json", Read(**found).model_dump(mode="json"))


def told(project) -> list[str]:
    """The direction is only a guess from the language. English manga often keep their pages from right to left."""
    path = project.folder / "read.json"
    way = files.read_json(path)["direction"] if path.exists() and project.settings.get("direction") == "auto" else ""
    if way not in ("ltr", "rtl"):
        return []
    now, other = ("left to right", "rtl") if way == "ltr" else ("right to left", "ltr")
    return [f"The panels are read from {now}. If that is wrong: ac make \"{project.settings['source']}\" --direction {other}"]


STAGE = Stage("read", 2, inputs=("pages.json", "pages"), outputs=("read.json",), run=run, check=lambda project: [],
              settings=("source_lang", "direction"))
