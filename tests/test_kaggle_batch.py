"""Many shots over Kaggle: what is finished stays, the rest goes on, the quota keeps a reserve, and Blender steps in."""
import json

import numpy as np
import pytest

from animecreator import files, images
from animecreator.animate import clips, kaggle, stage
from test_animate import film, renderers  # noqa: F401 - renderers is a fixture
from test_kaggle import account  # noqa: F401 - a fixture


@pytest.fixture
def project(tmp_path):
    """Twelve shots; two of them are wished from the video model."""
    made = film(tmp_path / "film", 12)
    images.write(made.folder / "art/n_1/plate.png", np.full((90, 160, 3), 120, np.uint8))
    files.write_json(made.folder / "edits/shots.json", {"shots": {id: {"tier": "A", "key": True} for id in ("sh_1_2", "sh_1_5")}})
    files.write_json(made.folder / "cast.json", {"people": []})
    files.write_json(made.folder / "glossary.json", {"terms": []})
    made.settings |= {"kaggle": True, "share_pages": True, "title": "Some Film"}
    made.read = lambda name: files.read_json(made.folder / f"{name}.json")
    return made


def tiers(project):
    return {id: note["tier"] for id, note in stage.made(project).items() if id in ("sh_1_2", "sh_1_5")}


def pushed(account):  # noqa: F811
    return [[clip["name"] for clip in json.loads((account.folder / f"data-{n}/batch.json").read_text())["clips"]] for n in range(sum(call.startswith("kernels push") for call in account.calls()))]


def test_the_wished_shots_come_from_kaggle_in_the_size_and_length_of_the_plan(account, project, renderers):  # noqa: F811
    stage.run(project)
    assert tiers(project) == {"sh_1_2": "A", "sh_1_5": "A"} and len(pushed(account)) == 1
    assert ("B", "sh_1_2") not in renderers.calls and len(renderers.calls) == 10
    assert clips.look(stage.clip(project, "sh_1_2", True)) == {"width": 1280, "height": 720, "fps": 24.0, "frames": 24} and stage.check(project) == []


def test_a_run_that_stops_halfway_keeps_its_clips_and_the_rest_goes_on(account, project, renderers):  # noqa: F811
    account.plan(ends=["ERROR", "COMPLETE"], makes=[1, 1])
    stage.run(project)
    assert tiers(project) == {"sh_1_2": "A", "sh_1_5": "A"}
    assert pushed(account) == [["clip-01", "clip-02"], ["clip-01"]], "the second run makes only what is missing"


def test_no_finished_shot_is_made_twice(account, project, renderers):  # noqa: F811
    stage.run(project)
    before = len(account.calls())
    stage.run(project)
    assert len(account.calls()) == before
    files.write_json(project.folder / "edits/shots.json", {"shots": {"sh_1_2": {"tier": "A", "key": True}, "sh_1_5": {"tier": "A", "key": True, "seed": 99}}})
    stage.run(project)
    assert pushed(account)[-1] == ["clip-01"] and len(pushed(account)) == 2, "only the changed one"


def test_a_run_that_was_left_alone_is_picked_up(account, project, renderers, monkeypatch):  # noqa: F811
    """The laptop was closed while Kaggle was working."""
    with monkeypatch.context() as gone:
        gone.setattr(kaggle, "wait", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            stage.run(project)
    stage.run(project)
    assert len(pushed(account)) == 1 and tiers(project) == {"sh_1_2": "A", "sh_1_5": "A"}


def test_after_two_bad_runs_blender_makes_the_shot(account, project, renderers):  # noqa: F811
    account.plan(ends=["ERROR"] * 5, makes=[0] * 5)
    stage.run(project)
    assert tiers(project) == {"sh_1_2": "B", "sh_1_5": "B"} and len(pushed(account)) == 2
    assert "Kaggle" in stage.made(project)["sh_1_2"]["why"] and set(stage.dropped(project)) == {"sh_1_2", "sh_1_5"}
    stage.run(project)
    assert len(pushed(account)) == 2, "it does not begin again by itself"


@pytest.mark.parametrize("used, runs", [(25.0, 1), (26.5, 0), (30.0, 0)])
def test_a_tenth_of_the_quota_is_never_touched(account, project, renderers, used, runs):  # noqa: F811
    """Two clips are expected to take 55 minutes, and 27 of 30 hours may be used."""
    kaggle.book(used)
    stage.run(project)
    assert len(pushed(account)) == runs
    assert set(tiers(project).values()) == ({"A"} if runs else {"B"})
    if not runs:
        assert "hours" in stage.made(project)["sh_1_2"]["why"]


def test_a_new_week_brings_new_hours(account, monkeypatch):  # noqa: F811
    from datetime import datetime, timezone
    monkeypatch.setattr(kaggle, "_now", lambda: datetime(2027, 1, 1, 23, 0, tzinfo=timezone.utc))            # a Friday
    kaggle.book(12.0)
    assert kaggle.used() == 12.0
    monkeypatch.setattr(kaggle, "_now", lambda: datetime(2027, 1, 2, 0, 5, tzinfo=timezone.utc))
    assert kaggle.used() == 0.0


@pytest.mark.parametrize("settings, why", [({"kaggle": False}, "not turned on"), ({"share_pages": False}, "share_pages")])
def test_pages_stay_here_unless_both_switches_are_on(account, project, renderers, settings, why):  # noqa: F811
    project.settings |= settings
    stage.run(project)
    assert account.calls() == [] and tiers(project) == {"sh_1_2": "B", "sh_1_5": "B"} and why in stage.made(project)["sh_1_2"]["why"]


def test_long_shots_and_too_many_shots_stay_in_blender(account, project, renderers):  # noqa: F811
    files.write_json(project.folder / "edits/shots.json", {"shots": {id: {"tier": "A", "key": True} for id in ("sh_1_2", "sh_1_5", "sh_1_7")}})
    stage.run(project)
    assert pushed(account) == [["clip-01", "clip-02"]] and "one shot in six" in stage.made(project)["sh_1_7"]["why"]
