"""Who speaks, and what is said in English."""
import json
from types import SimpleNamespace

import numpy as np
import pytest

from animecreator import files, images, stages
from animecreator.stages import Stage
from animecreator.story import cast, script


def text(id, panel, order, words, kind="speech", lang="en", **more) -> dict:
    return {"id": id, "page": "p_1", "panel": panel, "bbox": [10, 10 + 40 * order, 90, 40 + 40 * order], "kind": kind, "order": order, "source_text": words,
            "source_lang": lang, "confidence": 0.99, "lines": [], "bubble": None, "speaker": "", "sure": True, **more}


@pytest.fixture
def make(tmp_path, monkeypatch):
    """A project with one page that has been read. Returns `make(texts, answer)` -> project."""
    def build(texts, answer=None, reader="handoff", **settings):
        folder = tmp_path / "film"
        images.write(folder / "pages/001.png", np.full((400, 600, 3), 200, np.uint8))
        files.write_json(folder / "read.json", {
            "direction": "ltr", "pages": [{"id": "p_1", "file": "pages/001.png", "number": 1, "name": "1", "width": 600, "height": 400}],
            "panels": [{"id": f"n_{i}", "page": "p_1", "bbox": [0, 200 * i, 600, 200 * i + 200], "order": i, "borderless": False} for i in range(2)],
            "texts": texts})
        project = SimpleNamespace(folder=folder, settings={"reader": reader, "share_pages": False, "narrator": "bm_george", "voices": {}, **settings},
                                  read=lambda name: files.read_json(folder / f"{name}.json"))
        monkeypatch.setattr(stages, "STAGES", {s.name: s for s in (cast.STAGE, script.STAGE)})
        if answer is not None:
            assert stages.run(project, "cast").status == "waiting"
            files.write_json(folder / "ask/story-1.answer.json", answer)
        return project
    return build


PEOPLE = [{"id": "ann", "name": "Ann", "look": "a girl", "marks": ["red hat"], "role": "hero", "age": "child", "gender": "female", "speech_style": "quick"},
          {"id": "bo", "name": "Bo", "look": "an old man", "marks": [], "role": "teacher", "age": "old", "gender": "male", "speech_style": "slow"}]


def both(project):
    results = {name: stages.run(project, name) for name in ("cast", "script")}
    assert results["cast"].status in ("done", "skipped"), results["cast"].error
    return results["script"]


def test_the_story_is_read_and_scripted(make):
    answer = {"cast": PEOPLE, "glossary": [{"source": "Bo", "english": "Bo", "say": "Boh", "type": "name"}],
              "texts": [{"id": "t_2", "kind": "speech", "speaker": "bo", "emotion": "tired"}, {"id": "t_1", "kind": "speech", "speaker": "Ann", "english": "Hi, Bo!"},
                        {"id": "t_3", "kind": "sfx"}, {"id": "t_4", "kind": "narration"}],
              "panels": [{"id": "n_0", "place": "kitchen", "time": "day", "mood": "happy", "function": "they meet", "action": "Ann comes in and stops at the table"}]}
    project = make([text("t_1", "n_0", 0, "Hi Bo!"), text("t_2", "n_0", 1, "Hello."), text("t_3", "n_0", 2, "BOOM", "sfx"), text("t_4", "n_1", 3, "Later")], answer)
    assert both(project).status == "done"
    made = project.read("script")
    assert [(line["speaker"], line["text_en"], line["emotion"]) for line in made["lines"]] == [("bo", "Hello.", "tired"), ("ann", "Hi, Bo!", "neutral"), ("narrator", "Later", "neutral")]
    assert [t for line in made["lines"] for t in line["text_ids"]] == ["t_2", "t_1", "t_4"], "the reader's order, each text once, no sound word"
    assert made["scenes"][0]["place"] == "kitchen" and len(made["beats"]) == 2
    people = {person["id"]: person for person in project.read("cast")["people"]}
    assert set(people) == {"ann", "bo", "narrator"} and len({person["voice"] for person in people.values()}) == 3
    assert people["ann"]["voice"][1] == "f" and people["bo"]["voice"][1] == "m" and people["narrator"]["voice"] == "bm_george"


def test_invented_ids_are_left_out_and_reported(make):
    answer = {"cast": PEOPLE, "texts": [{"id": "t_1", "kind": "speech", "speaker": "ann"}, {"id": "t_99", "kind": "speech", "speaker": "ann", "english": "Buy now!"}],
              "panels": [{"id": "n_77"}]}
    project = make([text("t_1", "n_0", 0, "Hi Bo!")], answer)
    both(project)
    assert [line["text_en"] for line in project.read("script")["lines"]] == ["Hi Bo!"]
    assert {"t_99", "n_77"} <= {word for problem in project.read("reading")["problems"] for word in problem.split()}


def test_a_text_that_the_reader_forgot_is_still_in_the_film(make):
    project = make([text("t_1", "n_0", 0, "Hi Bo!"), text("t_2", "n_1", 1, "Hello.")], {"cast": PEOPLE, "texts": [{"id": "t_1", "kind": "speech", "speaker": "ann"}]})
    both(project)
    assert [t for line in project.read("script")["lines"] for t in line["text_ids"]] == ["t_1", "t_2"]


def test_without_a_reader_english_pages_still_become_a_script(make):
    project = make([text("t_1", "n_0", 0, "HI BO!"), text("t_2", "n_1", 1, "!!")], reader="none")
    assert both(project).status == "done"
    made = project.read("script")
    assert [(line["text_en"], line["speaker"]) for line in made["lines"]] == [("HI BO!", "someone")]
    assert made["silent"] == ["t_2"], "a balloon without letters is not spoken, and that is written down"


def test_lines_without_english_wait_for_a_person_and_an_edit_solves_it(make):
    project = make([text("t_1", "n_0", 0, "どこへ行ったの?", lang="ja")], reader="none")
    result = both(project)
    assert result.status == "waiting" and "どこへ行ったの?" in result.error["message"]
    files.write_json(project.folder / "edits/reading.json", {"texts": {"t_1": {"english": "Where did you go?"}}})
    assert both(project).status == "done"
    assert project.read("script")["lines"][0]["text_en"] == "Where did you go?"


def test_a_name_is_spelled_the_same_everywhere(make):
    answer = {"cast": PEOPLE, "glossary": [{"source": "リナ", "english": "Lina", "say": "Leena", "type": "name"}],
              "texts": [{"id": "t_1", "kind": "speech", "speaker": "ann", "english": "Rina, wait!"}, {"id": "t_2", "kind": "speech", "speaker": "ann", "english": "Lina!"}]}
    project = make([text("t_1", "n_0", 0, "リナ、待って!", lang="ja"), text("t_2", "n_1", 1, "リナ!", lang="ja")], answer)
    result = both(project)
    assert result.status == "waiting" and "Lina" in result.error["message"] and "Rina" in result.error["message"]


def test_the_question_shows_numbered_panels_and_all_texts(make):
    project = make([text("t_1", "n_0", 0, "Hi Bo!")], {"cast": [], "texts": []})
    question = json.loads((project.folder / "ask/story-1.json").read_text(encoding="utf-8"))
    assert [t["id"] for t in question["context"]["texts"]] == ["t_1"] and [p["id"] for p in question["context"]["panels"]] == ["n_0", "n_1"]
    assert all((project.folder / "ask" / name).exists() for name in question["images"])


def test_the_stages_run_again_only_for_changes(make):
    project = make([text("t_1", "n_0", 0, "Hi Bo!")], {"cast": PEOPLE, "texts": [{"id": "t_1", "kind": "speech", "speaker": "ann"}]})
    both(project)
    assert stages.run(project, "cast").status == "skipped" and stages.run(project, "script").status == "skipped"
    assert isinstance(cast.STAGE, Stage)


def test_what_is_not_spoken_is_told(make):
    """Nothing disappears without a word: an unread balloon, a drawn sigh, a doubtful reading, a sign that may be a cry."""
    texts = [text("t_1", "n_0", 0, "Hi Bo!"), text("t_2", "n_0", 1, ""), text("t_3", "n_0", 2, "*Sigh*"), text("t_4", "n_0", 3, "!!"), text("t_5", "n_0", 4, "Hxllq tbere", sure=False),
             text("t_6", "n_1", 5, "Help me!", "sign", sure=False), text("t_7", "n_1", 6, "1945...")]
    project = make(texts, reader="none")
    assert both(project).status == "done"
    made = project.read("script")
    assert [line["id"] for line in made["lines"]] == ["l_1", "l_5"]
    told = {id for id in ("t_1", "t_2", "t_3", "t_4", "t_5", "t_6", "t_7") if any(id in problem for problem in made["problems"])}
    assert told == {"t_2", "t_3", "t_5", "t_6", "t_7"}, made["problems"]


def test_what_a_reader_has_looked_at_is_not_doubted_again(make):
    project = make([text("t_1", "n_0", 0, "Hxllo", sure=False), text("t_2", "n_1", 1, "Bakery", "sign", sure=False)],
                   {"cast": PEOPLE, "texts": [{"id": "t_1", "kind": "speech", "speaker": "ann", "english": "Hello"}, {"id": "t_2", "kind": "sign"}]})
    assert both(project).status == "done" and project.read("script")["problems"] == []


def test_a_text_without_its_panel_is_named(make):
    """A person took a panel out and forgot what is said in it."""
    project = make([text("t_1", "n_0", 0, "Hi Bo!"), text("t_2", "n_1", 1, "Hello.")], reader="none")
    files.write_json(project.folder / "edits/read.json", {"panels": {"n_1": None}})
    failed = stages.run(project, "cast")
    assert failed.status == "failed" and "t_2" in failed.error["message"] and "read.json" in failed.error["next_step"]
    files.write_json(project.folder / "edits/read.json", {"panels": {"n_1": None}, "texts": {"t_2": {"panel": "n_0"}}})
    assert both(project).status == "done"
    assert [line["beat"] for line in project.read("script")["lines"]] == ["b_n_0", "b_n_0"]
