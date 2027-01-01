"""Bubbles, captions and drawn sound words, and what is written in them."""
import json
import re
import subprocess
import sys
from difflib import SequenceMatcher
from pathlib import Path

import cv2
import numpy as np
import pytest

import synth
from animecreator import files, film, stages  # noqa: F401 - film names the stages
from animecreator.projects import create
from animecreator.read import detect, ocr, stage

HERE = Path(__file__).parent


def bgr(picture) -> np.ndarray:
    return cv2.cvtColor(np.asarray(picture.convert("RGB")), cv2.COLOR_RGB2BGR)


def plain(text: str) -> str:
    return re.sub(r"[\W_]", "", text).lower()


def letters_right(read: str, wanted: str) -> int:
    return sum(block.size for block in SequenceMatcher(None, read, wanted, autojunk=False).get_matching_blocks())


def matched(texts: list[dict], truth: list[dict]) -> list[tuple[dict, dict | None]]:
    """For each wanted text the found one whose middle lies in it, or the other way round."""
    inside = lambda box, other: box[0] <= (other[0] + other[2]) / 2 <= box[2] and box[1] <= (other[1] + other[3]) / 2 <= box[3]  # noqa: E731
    return [(wanted, next((t for t in texts if inside(wanted["bbox"], t["bbox"]) or inside(t["bbox"], wanted["bbox"])), None)) for wanted in truth]


# ---- without models

@pytest.mark.parametrize("ink, paper", [(0, 255), (255, 0)])
def test_heavy_strokes_get_thinner_on_light_and_on_dark_paper(ink, paper):
    strip = np.full((48, 200, 3), paper, np.uint8)
    strip[20:30, 20:180] = ink
    thin = ocr.thinner(strip)
    count = lambda picture: int((picture[:, :, 0] == ink).sum())  # noqa: E731
    assert thin.shape == strip.shape and 0.6 * count(strip) < count(thin) < count(strip)


def test_lines_become_one_text():
    assert ocr.join(["What a won-", "derful day!"], "en") == "What a wonderful day!"
    assert ocr.join(["It is a well-", "Known fact"], "en") == "It is a well-Known fact"
    assert ocr.join(["どこへ", "行ったの?"], "ja") == "どこへ行ったの?"
    assert ocr.join(["밤새", "기다렸어."], "ko") == "밤새 기다렸어."


def test_the_language_is_seen_in_the_letters():
    assert ocr.language("Where did you go? I waited.") == "en"
    assert ocr.language("一晩中待っていた。") == "ja"
    assert ocr.language("밤새 기다렸어. OK") == "ko"
    assert ocr.language("你好世界，你去哪了") == "zh"


@pytest.mark.parametrize("text, lang, kind", [("ドン", "ja", "impact"), ("ドドド", "ja", "rumble"), ("쾅", "ko", "impact"), ("BOOM", "en", "impact"),
                                              ("CRAAASH!!", "en", "crash"), ("Hello there", "en", None), ("Run", "en", None)])
def test_sound_words_are_known(text, lang, kind):
    from animecreator.sound import sfx
    assert sfx.for_word(text, lang) == kind


def test_the_reader_does_not_need_qt_or_pytorch():
    code = "import sys; import animecreator.read.stage; print([m for m in ('torch', 'PySide6', 'PyQt6', 'phonemizer') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "[]"


# ---- with models

@pytest.fixture(scope="module")
def machine():
    return detect.Detector(), ocr.Reader()


@pytest.mark.models
@pytest.mark.parametrize("lang, least", [("en", 0.95), ("ko", 0.9), ("ja", 0.9)])
def test_synthetic_pages_are_read(machine, lang, least):
    detector, reader = machine
    right = wanted_letters = kinds = count = 0
    for layout, seed in (("ltr_grid", 1), ("black_gutter", 2), ("strip", 1), ("tall_beside_two", 3)):
        page, truth = synth.page(layout, lang, seed)
        texts = stage.texts(bgr(page), [p["bbox"] for p in truth["panels"]], detector, reader, lang)
        for wanted, found in matched(texts, [t for t in truth["texts"] if t["kind"] != "sfx"]):
            goal = plain(wanted["text"])
            wanted_letters += len(goal)
            right += letters_right(plain(found["source_text"]), goal) if found else 0
            count, kinds = count + 1, kinds + bool(found and found["kind"] == wanted["kind"])
    assert right / wanted_letters >= least, f"{right} of {wanted_letters}"
    assert kinds / count >= 0.85, f"{kinds} of {count} kinds"


def test_a_sound_word_on_the_picture_is_a_sound_and_in_a_balloon_it_is_spoken():
    page, area = np.zeros((400, 600, 3), np.uint8), (200, 150, 400, 220)
    page[:] = np.random.default_rng(1).integers(0, 255, page.shape)
    drawn = detect.TextArea(area, "bubble", 0.5)
    read = ocr.OcrText("BOOM", 0.99, [area], 60.0)
    assert stage._kind(page, drawn, read, "en", 60.0)[0] == "sfx"
    cv2.ellipse(page, (300, 185), (170, 90), 0, 0, 360, (255, 255, 255), -1)
    assert stage._kind(page, drawn, read, "en", 60.0)[0] == "speech"


@pytest.mark.parametrize("text, confidence, balloon, kept", [
    ("• •", 0.76, False, False), ("4", 0.26, False, False), ("oo", 0.4, False, False),              # two dots for eyes
    ("• •", 0.76, True, True), ("4", 0.26, True, True), ("4", 0.95, False, True), ("!!", 0.4, False, True), ("NO", 0.9, False, True), ("", 0.0, False, True)])
def test_the_eyes_of_a_face_are_no_lettering(text, confidence, balloon, kept):
    """The painting model would take them away. Only a drawn balloon proves that there must be words."""
    box = (100, 100, 200, 140)
    area = detect.TextArea(box, "bubble", 0.5, (80, 80, 220, 160) if balloon else None)
    detector = type("Detector", (), {"run": lambda self, page: [area]})()
    reader = type("Reader", (), {"read": lambda self, page, areas, lang: [ocr.OcrText(text, confidence, [box], 40.0)]})()
    found = stage.texts(np.full((400, 600, 3), 200, np.uint8), [(0, 0, 600, 400)], detector, reader, "en")
    assert len(found) == kept


@pytest.mark.models
def test_an_unsure_reading_is_kept_and_marked(machine):
    page, truth = synth.page("ltr_grid", "en", 1)
    blurred = cv2.GaussianBlur(bgr(page), (0, 0), 5)
    texts = stage.texts(blurred, [p["bbox"] for p in truth["panels"]], *machine, "en")
    assert texts and any(not text["sure"] for text in texts)


@pytest.mark.models
@pytest.mark.skipif(not (HERE / "pages/ep14/en").exists(), reason="run tests/fetch_pages.py first")
def test_the_test_comic_is_read(tmp_path, monkeypatch):
    """The whole stage on the real English pages, compared with what was read by eye."""
    monkeypatch.setenv("AC_PROJECTS", str(tmp_path))
    project = create(HERE / "pages/ep14/en", "licensed")
    assert stages.run(project, "ingest").status == "done"
    result = stages.run(project, "read")
    assert result.status == "done", result.error
    found = files.read_json(project.folder / "read.json")
    truth = json.loads((HERE / "truth/ep14-en.json").read_text(encoding="utf-8"))
    assert found["direction"] == "ltr" and len(found["panels"]) == 16
    assert len({item["id"] for item in found["panels"] + found["texts"]}) == len(found["panels"]) + len(found["texts"])
    right = letters = missed = speech = 0
    for page, answer in zip(found["pages"], truth["pages"]):
        mine = [t for t in found["texts"] if t["page"] == page["id"]]
        for wanted, text in matched(mine, [t for t in answer["texts"] if t["kind"] == "speech"]):
            goal = plain(wanted["text"])
            letters, missed = letters + len(goal), missed + (text is None)
            right += letters_right(plain(text["source_text"]), goal) if text else 0
            speech += bool(text and text["kind"] == "speech")
    count = sum(t["kind"] == "speech" for page in truth["pages"] for t in page["texts"])
    print(f"letters {right}/{letters}, missed {missed}, speech as speech {speech}/{count}, {result.seconds:.0f} s")
    assert right / letters >= 0.95 and missed == 0 and speech == count
