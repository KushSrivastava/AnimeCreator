"""Long strips and hard page layouts: nothing lost, nothing twice, and the right order."""
import json
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image

import synth
from animecreator.read import detect, panels
from test_panels import bgr, overlap

HERE = Path(__file__).parent
SEEDS = range(1, 13)


def in_order(found: list, truth: list) -> float:
    """The share of panels that were found and come right after the panel before them."""
    boxes = [next((i for i, panel in enumerate(found) if overlap(panel.bbox, wanted["bbox"]) > 0.8), None) for wanted in truth]
    right = [place is not None and (number == 0 or boxes[number - 1] is not None and place == boxes[number - 1] + 1) for number, place in enumerate(boxes)]
    return sum(right) / len(right)


@pytest.mark.parametrize("layout", synth.LAYOUTS)
def test_the_order_is_right_on_95_of_100_panels_of_each_layout(layout):
    shares = []
    for seed in SEEDS:
        page, truth = synth.page(layout, "ja" if seed % 2 else "en", seed)
        shares.append(in_order(panels.find(bgr(page), truth["direction"]), truth["panels"]))
    assert np.mean(shares) >= 0.95, [round(share, 2) for share in shares]


def long_strip(lang: str = "ko", least: int = 20_000) -> tuple[Image.Image, dict]:
    """Strips on top of each other until they are long enough. No text is written in two places."""
    parts, high = [], 0
    while high < least:
        parts.append(synth.page("strip", lang, 40 + len(parts)))
        high += parts[-1][0].height
    whole, y, found = Image.new("RGB", (parts[0][0].width, high), "white"), 0, {"panels": [], "texts": []}
    for picture, truth in parts:
        whole.paste(picture, (0, y))
        down = lambda box: [box[0], box[1] + y, box[2], box[3] + y]  # noqa: B023, E731
        found["texts"] += [{**text, "panel": text["panel"] + len(found["panels"]), "bbox": down(text["bbox"])} for text in truth["texts"]]
        found["panels"] += [{**panel, "bbox": down(panel["bbox"])} for panel in truth["panels"]]
        y += picture.height
    return whole, found


def test_a_strip_of_20000_pixels_has_all_its_panels():
    strip, truth = long_strip()
    assert strip.height >= 20_000
    found = panels.find(bgr(strip), "strip")
    assert len(found) == len(truth["panels"]) and in_order(found, truth["panels"]) == 1


class Everything:
    """A model that sees every whole or cut text of the window it is given, like the real one does."""

    def __init__(self, boxes):
        self.boxes, self.top, self.windows = boxes, None, []

    def look(self, page):
        def see(part):
            top = (part.__array_interface__["data"][0] - page.__array_interface__["data"][0]) // page.strides[0]
            high = part.shape[0]
            self.windows.append((top, top + high))
            return [(kind, (x0, max(0, y0 - top), x1, min(high, y1 - top)), 0.9) for kind, (x0, y0, x1, y1) in self.boxes if y1 > top and y0 < top + high]
        return see


def test_every_text_of_a_long_strip_is_seen_once_wherever_the_windows_meet():
    """Texts of every height at every place: one of them always lies across a join."""
    page = np.zeros((20_000, 800, 3), np.uint8)
    boxes = [(detect.IN_BUBBLE, (100, y, 400, y + tall)) for y, tall in zip(range(20, 19_500, 97), [30, 60, 75] * 100)]
    model, detector = Everything(boxes), object.__new__(detect.Detector)
    detector._look = model.look(page)
    found = detector.run(page)
    assert sorted(area.bbox for area in found) == sorted(box for _, box in boxes)
    assert all(b[0] < a[1] for a, b in zip(model.windows, model.windows[1:])), "the windows overlap"


def test_a_very_tall_balloon_is_not_lost_between_windows():
    """A balloon that is taller than the shared part of two windows is cut in both of them."""
    page = np.zeros((6_000, 800, 3), np.uint8)
    for y in range(100, 4_800, 150):
        detector = object.__new__(detect.Detector)
        detector._look = Everything([(detect.IN_BUBBLE, (100, y, 500, y + 700))]).look(page)
        assert [area.bbox for area in detector.run(page)] == [(100, y, 500, y + 700)], y


CODE = """
import json, sys
import psutil
from animecreator.read import stage
found = stage.work(json.load(open(sys.argv[1], encoding='utf-8')))
print(json.dumps({'found': found, 'peak': psutil.Process().memory_info().peak_wset / 1e9}))
"""


@pytest.mark.models
def test_a_long_strip_is_read_in_little_memory_with_no_text_lost_or_doubled(tmp_path):
    from test_read import letters_right, matched, plain
    strip, truth = long_strip()
    strip.save(tmp_path / "strip.png")
    job = {"folder": str(tmp_path), "layout": "strip", "lang": "ko", "direction": "auto",
           "pages": [{"id": "p_1", "file": "strip.png", "number": 1, "name": "strip.png", "width": strip.width, "height": strip.height}]}
    (tmp_path / "job.json").write_text(json.dumps(job), encoding="utf-8")
    done = subprocess.run([sys.executable, "-c", CODE, str(tmp_path / "job.json")], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr[-800:]
    said = json.loads(done.stdout.splitlines()[-1])
    texts, wanted = said["found"]["texts"], [text for text in truth["texts"] if text["kind"] != "sfx"]
    pairs = matched(texts, wanted)
    lost = [w["text"] for w, f in pairs if f is None]
    ids = [f["id"] for _, f in pairs if f]
    letters = sum(len(plain(w["text"])) for w, _ in pairs)
    right = sum(letters_right(plain(f["source_text"]), plain(w["text"])) for w, f in pairs if f)
    print(f"strip of {strip.height} px: {len(wanted)} texts, {len(lost)} lost, letters {right}/{letters}, peak {said['peak']:.2f} GB")
    assert not lost and len(set(ids)) == len(ids)
    boxes = [text["bbox"] for text in texts]
    assert not [1 for i, a in enumerate(boxes) for b in boxes[i + 1:] if detect.share(a, b) > 0.5 or detect.share(b, a) > 0.5], "nothing is there twice"
    assert said["found"]["direction"] == "strip" and right / letters >= 0.9
    assert said["peak"] < 2.5
