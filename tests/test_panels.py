"""Where the panels are and in which order they are read."""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

import synth
from animecreator.read import order, panels

HERE = Path(__file__).parent


def overlap(a, b) -> float:
    wide, high = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    if wide <= 0 or high <= 0:
        return 0.0
    area = lambda r: (r[2] - r[0]) * (r[3] - r[1])  # noqa: E731
    return wide * high / (area(a) + area(b) - wide * high)


def bgr(picture) -> np.ndarray:
    return cv2.cvtColor(np.asarray(picture.convert("RGB")), cv2.COLOR_RGB2BGR)


def agree(found, truth, least=0.9):
    assert len(found) == len(truth), [panel.bbox for panel in found]
    for panel, wanted in zip(found, truth):
        assert overlap(panel.bbox, wanted["bbox"]) >= least, (panel.bbox, wanted["bbox"])


@pytest.mark.parametrize("layout", synth.LAYOUTS)
@pytest.mark.parametrize("lang", ("en", "ja"))
def test_each_layout_has_its_panels_in_reading_order(layout, lang):
    for seed in (1, 2):
        page, truth = synth.page(layout, lang, seed)
        found = panels.find(bgr(page), truth["direction"])
        agree(found, truth["panels"])


def test_a_full_picture_is_one_panel_without_a_frame():
    page, _ = synth.page("full_page", "en", 3)
    found = panels.find(bgr(page), "ltr")
    assert [(panel.bbox, panel.borderless) for panel in found] == [((0, 0, *page.size), True)]


def test_an_empty_page_is_one_panel():
    assert len(panels.find(np.full((900, 600, 3), 255, np.uint8), "ltr")) == 1


def test_slanted_gutters_are_found():
    page = np.full((1400, 1000, 3), 255, np.uint8)
    cv2.fillPoly(page, [np.array([(50, 50), (950, 50), (950, 560), (50, 700)])], (90, 120, 160))
    cv2.fillPoly(page, [np.array([(50, 740), (950, 600), (950, 1350), (50, 1350)])], (150, 90, 60))
    found = panels.find(page, "ltr")
    agree(found, [{"bbox": (50, 50, 950, 700)}, {"bbox": (50, 600, 950, 1350)}], 0.95)


def test_order_goes_by_rows_and_then_in_the_direction_of_reading():
    boxes = [(0, 0, 40, 40), (50, 0, 100, 42), (0, 50, 100, 90)]
    assert order.sort(boxes, "ltr") == [0, 1, 2]
    assert order.sort(boxes, "rtl") == [1, 0, 2]
    tall = [(0, 0, 40, 100), (50, 0, 100, 45), (50, 52, 100, 100)]
    assert order.sort(tall, "ltr") == [0, 1, 2]
    assert order.sort(tall, "rtl") == [1, 2, 0]
    assert order.sort([], "ltr") == []


@pytest.mark.skipif(not (HERE / "pages/ep14/en").exists(), reason="run tests/fetch_pages.py first")
def test_the_test_comic_has_its_16_panels():
    truth = json.loads((HERE / "truth/ep14-en.json").read_text(encoding="utf-8"))
    for page in truth["pages"]:
        picture = cv2.imdecode(np.fromfile(HERE / "pages/ep14/en" / page["file"], np.uint8), cv2.IMREAD_REDUCED_COLOR_2)
        half = [{"bbox": [v / 2 for v in panel["bbox"]]} for panel in page["panels"]]
        agree(panels.find(picture, "ltr"), half)


def grid(x, y, gap=20, w=300, h=400):
    """The four panels of one page."""
    return [(x + (w + gap) * i, y + (h + gap) * j, x + (w + gap) * i + w, y + (h + gap) * j + h) for j in range(2) for i in range(2)]


def test_two_pages_side_by_side_are_read_one_after_the_other():
    left, right = grid(60, 60), grid(800, 60)                   # 120 pixels between the pages, 20 between panels
    assert order.sort(left + right, "ltr", (1480, 940)) == [0, 1, 2, 3, 4, 5, 6, 7]
    assert order.sort(left + right, "rtl", (1480, 940)) == [5, 4, 7, 6, 1, 0, 3, 2]


def test_a_wide_page_with_even_gutters_is_one_page():
    assert order.sort(grid(20, 20, w=600), "ltr", (1260, 860)) == [0, 1, 2, 3]
