"""The stage cache: skip what is unchanged, mark what is stale, never lose a correction."""
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from animecreator import files, stages
from animecreator.errors import AppError
from animecreator.stages import Stage


@dataclass
class Project:
    folder: Path
    settings: dict = field(default_factory=dict)


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "my [манга] 日本 test"
    files.write_json(folder / "pages.json", ["hello", "world"])
    return Project(folder, {"case": "upper", "tone": "dark"})


@pytest.fixture
def ran(monkeypatch):
    """Two tiny stages: `read` makes texts from the pages, `script` joins them."""
    calls = []

    def read(project):
        calls.append("read")
        change = getattr(str, project.settings["case"])
        words = files.read_json(project.folder / "pages.json")
        files.write_json(project.folder / "read.json",
                         {"texts": [{"id": f"t_{word}", "text": change(word), "kind": "speech"} for word in words]})

    def script(project):
        calls.append("script")
        texts = stages.effective(project, "read")["texts"]
        files.write_json(project.folder / "script.json", {"line": " ".join(t["text"] for t in texts)})

    monkeypatch.setattr(stages, "STAGES", {s.name: s for s in (
        Stage("read", 1, inputs=("pages.json",), settings=("case",), outputs=("read.json",), run=read, check=lambda p: []),
        Stage("script", 1, inputs=("read.json",), outputs=("script.json",), run=script, check=lambda p: []))})
    return calls


def both(project, **options):
    return [stages.run(project, name, **options).status for name in ("read", "script")]


def test_unchanged_inputs_are_skipped(project, ran):
    assert both(project) == ["done", "done"]
    assert both(project) == ["skipped", "skipped"]
    assert ran == ["read", "script"]


def test_a_setting_that_no_stage_uses_changes_nothing(project, ran):
    both(project)
    project.settings["tone"] = "light"
    assert both(project) == ["skipped", "skipped"]


def test_changed_setting_makes_the_next_stages_stale(project, ran):
    both(project)
    project.settings["case"] = "lower"
    assert {name: s.status for name, s in stages.status(project).items()} == {"read": "stale", "script": "stale"}
    assert both(project) == ["done", "done"]
    assert files.read_json(project.folder / "script.json") == {"line": "hello world"}


def test_a_deleted_result_is_made_again(project, ran):
    both(project)
    (project.folder / "read.json").unlink()
    assert stages.run(project, "read").status == "done"


def test_an_edit_survives_a_forced_rerun_and_reaches_the_next_stage(project, ran):
    both(project)
    files.write_json(project.folder / "edits/read.json", {"texts": {"t_hello": {"text": "Bye"}}})
    assert stages.status(project)["script"].status == "stale"
    stages.run(project, "read", force=True)
    stages.run(project, "script")
    first = stages.effective(project, "read")["texts"][0]
    assert first == {"id": "t_hello", "text": "Bye", "kind": "speech"}
    assert files.read_json(project.folder / "read.json")["texts"][0]["text"] == "HELLO"
    assert files.read_json(project.folder / "script.json") == {"line": "Bye WORLD"}


def test_an_edit_for_a_missing_id_is_reported(project, ran):
    both(project)
    files.write_json(project.folder / "edits/read.json", {"texts": {"t_gone": {"text": "?"}, "t_world": {"kind": "sfx"}}})
    assert stages.orphans(project, "read") == ["texts/t_gone"]
    assert stages.effective(project, "read")["texts"][1]["kind"] == "sfx"


def with_run(monkeypatch, run, check=lambda p: []):
    monkeypatch.setattr(stages, "STAGES", {"x": Stage("x", 1, inputs=(), outputs=(), run=run, check=check)})


def test_a_failure_is_kept_with_its_next_step(project, monkeypatch):
    def fail(project):
        raise AppError("disk_full", "The disk is full.", "Free 2 GB and run again.", retry=True)

    with_run(monkeypatch, fail)
    result = stages.run(project, "x")
    assert result.status == "failed"
    assert result.error == {"code": "disk_full", "message": "The disk is full.", "next_step": "Free 2 GB and run again.", "retry": True}
    assert stages.status(project)["x"].error["code"] == "disk_full"


def test_an_unexpected_error_is_a_failure_with_a_log(project, monkeypatch):
    with_run(monkeypatch, lambda p: 1 / 0)
    result = stages.run(project, "x")
    assert result.status == "failed" and result.error["code"] == "unexpected"
    assert "ZeroDivisionError" in (project.folder / "state/x.log").read_text(encoding="utf-8")


def test_waiting_for_a_person_is_not_a_failure(project, monkeypatch):
    def ask(project):
        raise stages.Waiting("Two lines have no English yet.")

    with_run(monkeypatch, ask)
    result = stages.run(project, "x")
    assert (result.status, result.error["message"]) == ("waiting", "Two lines have no English yet.")


def test_a_check_that_could_not_run_is_unchecked_not_ok(project, monkeypatch):
    with_run(monkeypatch, lambda p: None, check=lambda p: None)
    assert stages.run(project, "x").status == "unchecked"


def test_a_check_with_problems_fails_the_stage(project, monkeypatch):
    with_run(monkeypatch, lambda p: None, check=lambda p: ["SH03 is black"])
    result = stages.run(project, "x")
    assert result.status == "failed" and "SH03 is black" in result.error["message"]
    assert stages.run(project, "x").status == "failed", "a failed stage must run again, not be skipped"


def clips_stage(monkeypatch, stop_after=None):
    """A stage that fills a folder, as the shots will. `stop_after`: the app is killed after so many files."""
    def run(project):
        for number in range(4):
            if number == stop_after:
                raise KeyboardInterrupt
            files.write_text(project.folder / f"clips/{number}.txt", f"{project.settings['case']} {number}")
    monkeypatch.setattr(stages, "STAGES", {"clips": Stage("clips", 1, inputs=("pages.json",), outputs=("clips",), run=run, check=lambda p: [])})


def test_a_rerun_that_was_killed_halfway_is_not_finished(project, monkeypatch):
    clips_stage(monkeypatch)
    assert stages.run(project, "clips").status == "done"
    clips_stage(monkeypatch, stop_after=2)
    with pytest.raises(KeyboardInterrupt):
        stages.run(project, "clips", force=True)
    assert stages.status(project)["clips"].status == "stopped"
    clips_stage(monkeypatch)
    assert stages.run(project, "clips").status == "done"


def test_a_file_missing_from_a_result_folder_is_made_again(project, monkeypatch):
    clips_stage(monkeypatch)
    stages.run(project, "clips")
    assert stages.run(project, "clips").status == "skipped"
    (project.folder / "clips/2.txt").unlink()
    assert stages.status(project)["clips"].status == "stale"
    assert stages.run(project, "clips").status == "done" and (project.folder / "clips/2.txt").exists()


def test_a_result_that_was_changed_by_hand_is_kept_beside_the_new_one(project, ran):
    both(project)
    files.write_json(project.folder / "script.json", {"line": "my own words"})
    result = stages.run(project, "script")
    assert result.status == "done" and "script.changed" in result.note and "edits" in result.note
    kept = list(project.folder.glob("script.changed*.json"))
    assert len(kept) == 1 and files.read_json(kept[0]) == {"line": "my own words"}
    files.write_json(project.folder / "script.json", {"line": "again"})
    stages.run(project, "script")
    assert len(list(project.folder.glob("script.changed*.json"))) == 2, "an older copy is never overwritten"
    assert both(project) == ["skipped", "skipped"]


def test_new_code_of_a_stage_makes_it_run_again(project, monkeypatch, tmp_path):
    code, ran = tmp_path / "template.py", []
    code.write_text("one")
    monkeypatch.setattr(stages, "STAGES", {"draw": Stage("draw", 1, inputs=("pages.json",), outputs=("out.json",), code=(code,),
                                                         run=lambda p: (ran.append(1), files.write_json(p.folder / "out.json", 1)), check=lambda p: [])})
    assert [stages.run(project, "draw").status for _ in range(2)] == ["done", "skipped"]
    code.write_text("two")
    assert stages.status(project)["draw"].status == "stale" and stages.run(project, "draw").status == "done"


def test_a_correction_can_take_something_out(project, ran):
    both(project)
    files.write_json(project.folder / "edits/read.json", {"texts": {"t_hello": None, "t_world": {"text": "Moon"}}})
    assert [text["text"] for text in stages.effective(project, "read")["texts"]] == ["Moon"]

def test_a_person_can_add_something_that_the_machine_did_not_find(project, ran):
    both(project)
    files.write_json(project.folder / "edits/read.json", {"texts": {"t_mine": {"new": True, "text": "between"}, "t_gone": {"text": "?"}}})
    assert [t["id"] for t in stages.effective(project, "read")["texts"]] == ["t_hello", "t_world", "t_mine"]
    assert "new" not in stages.effective(project, "read")["texts"][2]
    assert stages.orphans(project, "read") == ["texts/t_gone"]


def test_a_corrected_order_sorts_the_table(project):
    files.write_json(project.folder / "read.json", {"texts": [{"id": "a", "order": 0}, {"id": "b", "order": 1}, {"id": "c", "order": 2}]})
    files.write_json(project.folder / "edits/read.json", {"texts": {"a": {"order": 1.5}}})
    assert [t["id"] for t in stages.effective(project, "read")["texts"]] == ["b", "a", "c"]


def test_the_full_film_after_the_draft_is_no_change_by_hand(project, monkeypatch):
    def put_together(project):
        name = f"{project.folder.name}{'-draft' if project.settings.get('draft') else ''}"
        files.write_text(project.folder / f"out/{name}.mp4", name)
        files.write_json(project.folder / "edit.json", {"film": name})
    monkeypatch.setattr(stages, "STAGES", {"edit": Stage("edit", 1, inputs=("pages.json",), settings=("draft",), outputs=("edit.json", "out/<film>.mp4"), run=put_together, check=lambda p: [])})
    project.settings["draft"] = True
    assert stages.run(project, "edit").status == "done"
    project.settings["draft"] = False
    result = stages.run(project, "edit")
    assert result.status == "done" and not result.note and not list(project.folder.glob("*.changed*"))
