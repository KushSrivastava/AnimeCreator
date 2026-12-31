"""Japanese, Korean and Chinese pages become English lines that fit their time."""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from animecreator import files, images
from animecreator.errors import AppError
from animecreator.readers import ollama
from animecreator.story import glossary
from test_read import letters_right, machine, matched, plain  # noqa: F401 - machine is a fixture
from test_script import PEOPLE, both, make, text  # noqa: F401 - make is a fixture

HERE = Path(__file__).parent


def test_the_time_of_a_line_follows_the_lettering():
    assert glossary.seconds("逃げろ!", "ja") < glossary.seconds("本当のことを言ってくれないか。", "ja")
    assert 0.6 < glossary.seconds("도망쳐! 뒤에 있어!", "ko") < 2.5
    assert glossary.seconds("你去哪儿了", "zh") == pytest.approx(5 / 4.5, abs=0.4)
    assert glossary.room("あ!", "ja") >= 1.2, "even a cry may take a moment"


@pytest.mark.parametrize("long, short", [
    ("Well, I do not really think that it is here.", "I don't think it's here."),
    ("I am going to find you, you know.", "I'm going to find you."),
    ("Actually, we will leave at dawn.", "We'll leave at dawn."),
    ("You are just a very small child.", "You're a small child."),
    ("Is it not here?", "Isn't it here?"),
    ("That is what it is.", "That's what it is.")])
def test_a_line_is_shortened_without_another_meaning(long, short):
    assert glossary.shorten(long) == short


@pytest.mark.parametrize("line", ["I will not go.", "Do not touch that!", "She is really dying!", "You well know why.", "Just one.", "I knew that is what he is."])
def test_no_and_what_matters_stay(line):
    said = glossary.shorten(line).lower()
    assert ("not" in line) <= ("not" in said or "n't" in said)
    assert not said.endswith(("'s.", "'re.", "'ll.")), said
    assert {"dying", "why", "one", "go", "touch"} & set(line.lower().strip(".!").split()) <= {w.strip(".!") for w in said.split()}


def test_a_line_that_is_too_long_is_shortened_and_marked(make):  # noqa: F811
    words = "Well, you know, I do not really think that we will ever find it."
    project = make([text("t_1", "n_0", 0, "見つからないよ。", lang="ja"), text("t_2", "n_1", 1, "うん。", lang="ja")],
                   {"cast": PEOPLE, "texts": [{"id": "t_1", "kind": "speech", "speaker": "ann", "english": words}, {"id": "t_2", "kind": "speech", "speaker": "bo", "english": "Yes."}]})
    assert both(project).status == "done"
    made = project.read("script")
    assert made["lines"][0]["text_en"] == "I don't think we'll ever find it." and made["lines"][1]["text_en"] == "Yes."
    assert len(made["problems"]) == 1 and "t_1" in made["problems"][0] and words in made["problems"][0]


def test_a_line_that_stays_too_long_is_told_and_kept(make):  # noqa: F811
    words = "The old king buried nine golden swords beneath the northern tower before winter."
    project = make([text("t_1", "n_0", 0, "剣だ!", lang="ja")], {"cast": PEOPLE, "texts": [{"id": "t_1", "kind": "speech", "speaker": "ann", "english": words}]})
    assert both(project).status == "done"
    made = project.read("script")
    assert made["lines"][0]["text_en"] == words and "t_1" in made["problems"][0] and "seconds" in made["problems"][0]


def test_what_a_person_wrote_is_not_shortened(make):  # noqa: F811
    words = "Well, I do not really think that it is here."
    project = make([text("t_1", "n_0", 0, "ない。", lang="ja")], {"cast": PEOPLE, "texts": [{"id": "t_1", "kind": "speech", "speaker": "ann", "english": "It is not here."}]})
    files.write_json(project.folder / "edits/reading.json", {"texts": {"t_1": {"english": words}}})
    assert both(project).status == "done"
    assert project.read("script")["lines"][0]["text_en"] == words


def test_the_glossary_holds_over_a_chapter(make):  # noqa: F811
    """Forty lines name the same person, and one of them spells the name in another way. It is found."""
    texts = [text(f"t_{i:02}", f"n_{i // 20}", i, "カレン、行くぞ!", lang="ja") for i in range(40)]
    notes = [{"id": t["id"], "kind": "speech", "speaker": "ann", "english": "Karen, come on!" if i == 33 else "Caren, come on!"} for i, t in enumerate(texts)]
    project = make(texts, {"cast": PEOPLE, "glossary": [{"source": "カレン", "english": "Caren", "type": "name"}], "texts": notes})
    result = both(project)
    assert result.status == "waiting" and "t_33" in result.error["message"] and "t_32" not in result.error["message"]


def test_a_letter_of_the_source_never_gets_into_a_line(make):  # noqa: F811
    for words in ("Karen 行くぞ!", "가자, Karen!", "Ок, let's go"):
        project = make([text("t_1", "n_0", 0, "カレン、行くぞ!", lang="ja")], {"cast": PEOPLE, "texts": [{"id": "t_1", "kind": "speech", "speaker": "ann", "english": words}]})
        assert both(project).status == "waiting", words
        import shutil
        shutil.rmtree(project.folder)


def test_the_reader_is_told_how_long_a_line_may_take(make):  # noqa: F811
    project = make([text("t_1", "n_0", 0, "カレン、行くぞ!", lang="ja"), text("t_2", "n_1", 1, "Hello.")], {"cast": [], "texts": []})
    asked = json.loads((project.folder / "ask/story-1.json").read_text(encoding="utf-8"))
    assert asked["context"]["texts"][0]["seconds"] > 1 and "seconds" not in asked["context"]["texts"][1] and "seconds" in asked["instructions"]


@pytest.mark.parametrize("address, fine", [("http://127.0.0.1:11434", True), ("http://localhost:11434", True), ("http://[::1]:11434", True), ("http://192.168.0.7:11434", False), ("https://ollama.example", False), ("http://127.0.0.1.evil.example", False)])
def test_ollama_on_another_computer_gets_no_pages(monkeypatch, address, fine):
    monkeypatch.setattr(ollama.base, "config", lambda: {"ollama": {"model": "x", "url": address}})
    if fine:
        assert ollama.Ollama().check_price() is None
    else:
        with pytest.raises(AppError) as error:
            ollama.Ollama().check_price()
        assert error.value.code == "not_this_laptop"


# ---- with models

def column(draw, x, y, letters, font, step):
    for number, letter in enumerate(letters):
        draw.text((x, y + number * step), letter, font=font, fill="black", anchor="mt")


@pytest.mark.models
def test_upright_columns_with_small_reading_aids(machine):  # noqa: F811
    """Two columns from right to left. The small letters beside the first one only say how it is pronounced."""
    page = Image.new("RGB", (500, 620), "white")
    draw = ImageDraw.Draw(page)
    draw.ellipse((60, 40, 440, 580), fill="white", outline="black", width=4)
    font, small = (ImageFont.truetype("C:/Windows/Fonts/YuGothB.ttc", size) for size in (46, 17))
    column(draw, 300, 150, "夜明けに", font, 56)
    column(draw, 338, 154, "よあ", small, 20)
    column(draw, 200, 150, "出発する", font, 56)
    column(draw, 238, 154, "しゅっぱつ", small, 20)
    detector, reader = machine
    picture = cv2.cvtColor(np.asarray(page), cv2.COLOR_RGB2BGR)
    areas = detector.run(picture)
    said = "".join(r.text for r in reader.read(picture, areas, "ja"))
    assert said == "夜明けに出発する"


@pytest.mark.models
@pytest.mark.skipif(not (HERE / "pages/ep14/ja").exists(), reason="run tests/fetch_pages.py first")
@pytest.mark.parametrize("lang, least", [("ja", 0.90), ("ko", 0.90)])
def test_real_pages_in_other_languages(machine, lang, least):  # noqa: F811
    from animecreator.read import stage
    truth = json.loads((HERE / f"truth/ep14-{lang}.json").read_text(encoding="utf-8"))
    right = letters = missed = 0
    for page in truth["pages"]:
        picture = images.read(HERE / "pages/ep14" / lang / page["file"])
        texts = stage.texts(picture, [panel["bbox"] for panel in page["panels"]], *machine, lang, "ltr")
        for wanted, found in matched(texts, [t for t in page["texts"] if t["kind"] == "speech"]):
            goal = plain(wanted["text"])
            letters, missed = letters + len(goal), missed + (found is None)
            right += letters_right(plain(found["source_text"]), goal) if found else 0
    print(f"{lang}: letters {right}/{letters} = {right / letters:.1%}, missed {missed}")
    assert missed == 0 and right / letters >= least
