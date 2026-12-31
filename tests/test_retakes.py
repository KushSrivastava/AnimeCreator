"""A shot that failed the check gets the cheapest repair that can work, twice at most, and good shots are left alone."""
import numpy as np
import pytest

from animecreator import files, images, retakes
from animecreator.animate import stage
from test_animate import film, renderers  # noqa: F401 - renderers is a fixture


def report(project, **faults):
    """`black=["sh_1_1"]`: this check failed because of these shots."""
    files.write_json(project.folder / "out/report.json", {"checks": [{"name": name, "status": "failed", "problems": [f"{name} is wrong"], "shots": shots} for name, shots in faults.items()]})


@pytest.fixture
def project(tmp_path):
    made = film(tmp_path, 3)
    images.write(tmp_path / "art/n_1/plate.png", np.full((90, 160, 3), 120, np.uint8))
    return made


def test_a_frozen_shot_gets_a_camera_move_and_nothing_else_is_touched(project, renderers):  # noqa: F811
    stage.run(project)
    before = {id: stage.clip(project, id, True).stat().st_mtime_ns for id in ("sh_1_1", "sh_1_3")}
    renderers.calls.clear()
    report(project, frozen=["sh_1_2"])
    assert [(r.shot, r.rung) for r in retakes.plan(project)] == [("sh_1_2", "L2")]
    stage.run(project)
    assert renderers.calls == [("B", "sh_1_2")]
    camera = next(shot for shot in stage.planned(project) if shot.id == "sh_1_2").camera
    assert camera[-1].t == pytest.approx(1.0) and camera[-1].w < 0.9 * camera[0].w
    assert before == {id: stage.clip(project, id, True).stat().st_mtime_ns for id in before}


def test_a_black_shot_is_drawn_again_and_then_by_the_other_renderer(project, renderers):  # noqa: F811
    stage.run(project)
    renderers.calls.clear()
    report(project, black=["sh_1_2"])
    assert [r.rung for r in retakes.plan(project)] == ["L3"]
    stage.run(project)
    assert [r.rung for r in retakes.plan(project)] == ["L5"]
    stage.run(project)
    assert renderers.calls == [("B", "sh_1_2"), ("C", "sh_1_2")]
    assert retakes.plan(project) == [], "two retakes at most, also when the command is given again"
    assert "sh_1_2" in retakes.told(project)[0] and "twice" in retakes.told(project)[0]


def test_a_drawing_that_is_black_is_not_made_again_for_nothing(project):
    images.write(project.folder / "art/n_1/plate.png", np.zeros((90, 160, 3), np.uint8))
    report(project, black=["sh_1_2"])
    assert retakes.plan(project) == []
    assert "drawing itself is black" in retakes.told(project)[0]


def test_a_scene_of_its_own_is_never_given_to_the_other_renderer(tmp_path):
    project = film(tmp_path, 1, template="scenes/a.py")
    report(project, black=["sh_1_1"])
    assert [r.rung for r in retakes.plan(project)] == ["L3"]
    assert retakes.plan(project) == [] and "scenes/a.py" in retakes.told(project)[0]
    report(project, frozen=["sh_1_1"])
    assert retakes.plan(project) == []


@pytest.mark.parametrize("fault, words", [("art", "art step"), ("lettering", "read.json"), ("voices", "say"), ("plan", "shots.json"), ("subtitles", "edit step"), ("loudness", "sound step"), ("format", "animate step")])
def test_what_a_machine_can_not_repair_is_told_with_its_cheapest_way(project, fault, words):
    report(project, **{fault: ["sh_1_1"]})
    assert retakes.plan(project) == [], "the same drawing and the same words give the same film"
    assert len(retakes.told(project)) == 1 and words in retakes.told(project)[0]


def test_a_changed_plan_starts_with_new_retakes(project):
    report(project, black=["sh_1_2"])
    retakes.plan(project), retakes.plan(project)
    assert retakes.plan(project) == []
    files.write_json(project.folder / "edits/shots.json", {"shots": {"sh_1_2": {"seconds": 1.5}}})
    assert next(shot for shot in stage.planned(project) if shot.id == "sh_1_2").tier == "B", "an old repair does not lie on a new plan"
    assert [r.rung for r in retakes.plan(project)] == ["L3"]


def test_without_a_report_there_is_nothing_to_do(project):
    assert retakes.plan(project) == [] and retakes.told(project) == []
