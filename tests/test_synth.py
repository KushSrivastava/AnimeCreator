"""The drawn test pages must be right themselves before they can test anything."""
import numpy as np
import pytest

import synth


@pytest.mark.parametrize("layout", synth.LAYOUTS)
def test_same_seed_same_page_and_other_seed_other_page(layout):
    (a, truth_a), (b, truth_b), (c, _) = (synth.page(layout, "en", seed) for seed in (1, 1, 2))
    assert np.array_equal(np.asarray(a), np.asarray(b)) and truth_a == truth_b
    assert not np.array_equal(np.asarray(a), np.asarray(c))


@pytest.mark.parametrize("lang", synth.LANGS)
@pytest.mark.parametrize("layout", synth.LAYOUTS)
def test_truth_fits_the_page(layout, lang):
    image, truth = synth.page(layout, lang, 3)
    assert image.size == (truth["width"], truth["height"])
    for x0, y0, x1, y1 in [p["bbox"] for p in truth["panels"]] + [t["bbox"] for t in truth["texts"]]:
        assert 0 <= x0 < x1 <= image.width and 0 <= y0 < y1 <= image.height
    for text in truth["texts"]:
        px0, py0, px1, py1 = truth["panels"][text["panel"]]["bbox"]
        x0, y0, x1, y1 = text["bbox"]
        assert px0 <= x0 and py0 <= y0 and x1 <= px1 and y1 <= py1, "text lies in the panel it belongs to"
    assert {t["kind"] for t in truth["texts"]} >= {"speech"}


@pytest.mark.parametrize("lang", synth.LANGS)
def test_every_letter_can_be_drawn(lang):
    for word in synth.WORDS[lang]["speech"] + synth.WORDS[lang]["narration"] + synth.WORDS[lang]["sfx"]:
        assert synth.missing_letters(word, lang) == []


def test_the_check_for_missing_letters_works():
    assert synth.missing_letters("한", "en") == ["한"]


@pytest.mark.parametrize("lang, first", [("en", "left"), ("ja", "right")])
def test_tall_beside_two_follows_the_reading_direction(lang, first):
    _, truth = synth.page("tall_beside_two", lang, 1)
    tall = truth["panels"][0]["bbox"]
    assert tall[3] - tall[1] > 0.8 * truth["height"] * 0.9
    assert (tall[0] < truth["width"] / 2) == (first == "left")
