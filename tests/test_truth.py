"""The answers for the real test comic were read by eye. They must at least agree with each other and with the pages."""
import json
from pathlib import Path

import pytest

TRUTH = Path(__file__).parent / "truth"
LANGS = ("en", "ja", "ko")


def read(lang: str) -> dict:
    return json.loads((TRUTH / f"ep14-{lang}.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("lang", LANGS)
def test_boxes_lie_on_the_page_and_panels_go_down_it(lang):
    for page in read(lang)["pages"]:
        for x0, y0, x1, y1 in [item["bbox"] for item in page["panels"] + page["texts"]]:
            assert 0 <= x0 < x1 <= page["width"] and 0 <= y0 < y1 <= page["height"]
        tops = [panel["bbox"][1] for panel in page["panels"]]
        assert tops == sorted(tops)
        for text in page["texts"]:
            x0, y0, x1, y1 = page["panels"][text["panel"]]["bbox"]
            left, top, right, bottom = text["bbox"]
            assert x0 <= (left + right) / 2 <= x1 and y0 <= (top + bottom) / 2 <= y1, text["text"]


@pytest.mark.parametrize("lang", ("ja", "ko"))
def test_the_translations_tell_the_same_story(lang):
    def story(truth):
        return [(page["file"], text["panel"], text["kind"], text["speaker"]) for page in truth["pages"] for text in page["texts"]]
    assert story(read(lang)) == story(read("en"))
    assert [len(page["panels"]) for page in read(lang)["pages"]] == [len(page["panels"]) for page in read("en")["pages"]] == [3, 3, 2, 2, 4, 2]


def test_there_is_enough_to_measure_and_the_artist_is_named():
    for lang in LANGS:
        truth = read(lang)
        texts = [text for page in truth["pages"] for text in page["texts"]]
        assert "David Revoy" in truth["credit"] and "CC BY 4.0" in truth["credit"]
        assert sum(text["kind"] == "speech" for text in texts) >= 10
        assert {text["kind"] for text in texts} == {"speech", "narration", "sfx", "sign"}
        assert all(bool(text["speaker"]) == (text["kind"] == "speech") for text in texts)
