"""The `ac` command: it says plainly what is wrong, stops where a person is needed, and repairs shots."""
from types import SimpleNamespace

import pytest

from animecreator import cli, doctor, files, film, jobs, projects, stages
from animecreator.errors import AppError
from animecreator.readers import base


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("AC_PROJECTS", str(tmp_path / "projects"))
    return tmp_path


def pages(folder):
    import synth
    folder.mkdir()
    synth.page("full_page", "en", 1)[0].save(folder / "1.png")
    return folder


def test_help_and_unknown_command(capsys):
    assert cli.main([]) == 0 and "ac make" in capsys.readouterr().out
    assert cli.main(["dance"]) == 2 and "no command 'dance'" in capsys.readouterr().err


def test_no_film_without_rights(home, capsys):
    assert cli.main(["make", str(pages(home / "comic"))]) == 1
    assert "--rights" in capsys.readouterr().err and not list(home.glob("projects/*"))


def test_a_corrupt_pdf_is_named(home, capsys):
    (home / "bad.pdf").write_bytes(b"%PDF-1.4 this is no book")
    assert cli.main(["make", str(home / "bad.pdf"), "--rights", "own", "--yes"]) == film.FAILED
    said = capsys.readouterr().out
    assert "bad.pdf, page 1" in said and "--skip-pages 1" in said


def test_unknown_project_and_no_film_yet(home, capsys):
    assert cli.main(["run", "nothing"]) == 1 and "no project 'nothing'" in capsys.readouterr().err
    project = projects.create(pages(home / "comic"), "own", title="Small")
    assert cli.main(["open", project.id]) == 1 and "no film yet" in capsys.readouterr().err
    assert cli.main(["status", project.id]) == 0 and "ingest" in capsys.readouterr().out


@pytest.fixture
def toy(home, monkeypatch):
    """The real order of stages, but each only notes that it ran."""
    project, ran = projects.create(pages(home / "comic"), "own", title="Toy"), []

    def run(project, name, force=False):
        ran.append(name)
        return project.answers.get(name, [stages.StageResult("done", 1.0)]).pop(0) if project.answers.get(name) else stages.StageResult("done", 1.0)
    project.answers = {}
    monkeypatch.setattr(stages, "run", run)
    monkeypatch.setattr(film.shots, "check", lambda project: project.plan_problems)
    project.plan_problems = []
    monkeypatch.setattr(film.timeline, "of", lambda project: SimpleNamespace(shots=[1, 2], lines=lambda: [1], seconds=65))
    return project, ran


def test_it_stops_at_the_plan(toy, capsys):
    project, ran = toy
    assert film.make(project) == film.WAITING and ran[-1] == "shots" and "animate" not in ran
    assert "2 shots" in capsys.readouterr().out
    files.write_json(project.folder / "edit.json", {"film": "out/toy.mp4"})
    files.write_json(project.folder / "out/report.json", {"checks": [{"name": "voices", "shots": [], "status": "unchecked", "problems": ["the listening model is missing"]}], "notes": ["shot 2 is simpler"]})
    assert film.make(project, yes=True) == film.OK and ran[-1] == "check"
    said = capsys.readouterr().out
    assert "toy.mp4" in said and "Not checked: voices (the listening model is missing)" in said and "shot 2 is simpler" in said


def test_it_stops_when_a_stage_waits_or_fails(toy, capsys):
    project, ran = toy
    project.answers["cast"] = [stages.StageResult("waiting", 0, {"message": "quota_used: today's 20 free questions are used.", "next_step": ""}), stages.StageResult("failed", 0, {"message": "It broke.", "next_step": "Mend it."})]
    assert film.make(project, yes=True) == film.WAITING and ran[-1] == "cast" and "quota_used" in capsys.readouterr().out
    assert film.make(project, yes=True) == film.FAILED and "Mend it." in capsys.readouterr().out


@pytest.mark.parametrize("retakes, tries", [([["L3"], ["L5"], []], 3), ([[]], 1)])
def test_a_shot_is_made_again_while_a_retake_can_help(toy, monkeypatch, capsys, retakes, tries):
    """Which shots, and at most how often, is decided in retakes.py and tested in test_retakes.py."""
    project, ran = toy
    monkeypatch.setattr(film.retakes, "plan", lambda project: [film.retakes.Retake("sh_2", "black", rung, "made again") for rung in retakes.pop(0)])
    monkeypatch.setattr(film.retakes, "told", lambda project: ["Give sh_2 another view."])
    project.answers["check"] = [stages.StageResult("failed", 0, {"message": "x", "next_step": ""})] * 5
    assert film.make(project, yes=True) == film.FAILED
    assert ran.count("animate") == tries
    said = capsys.readouterr().out
    assert said.count("sh_2 was black") == tries - 1 and said.count("another view") == 1


def test_a_project_is_used_by_one_command_only(home):
    project = projects.create(pages(home / "comic"), "own")
    with jobs.only_one(project.folder), pytest.raises(AppError) as error, jobs.only_one(project.folder):
        pass
    assert error.value.code == "busy"
    with jobs.only_one(project.folder):
        pass


def test_without_internet_the_pages_are_read_by_rules_and_it_says_so(home, monkeypatch, capsys):
    monkeypatch.setattr(base, "secret", lambda name: "key")
    monkeypatch.setattr(base, "QUOTA", home / "quota.json")
    monkeypatch.setattr(base, "config", lambda: {"gemini": {"url": "http://127.0.0.1:9", "model": "flash", "free_models": ["flash"], "per_day": 3}})
    project = projects.create(pages(home / "comic"), "own", reader="gemini", share_pages=True)
    from PIL import Image
    (project.folder / "pages").mkdir()
    Image.new("RGB", (400, 600), "white").save(project.folder / "pages/001.png")
    text = {"id": "t_1", "page": "p", "panel": "n_1", "kind": "speech", "speaker": "", "source_text": "Hello.", "source_lang": "en", "bbox": [50, 50, 150, 100]}
    files.write_json(project.folder / "read.json", {"pages": [{"id": "p", "file": "pages/001.png", "number": 1}],
                                                    "panels": [{"id": "n_1", "page": "p", "order": 0, "bbox": [0, 0, 400, 600]}], "texts": [text]})
    assert film.one(project, "cast", force=True) == film.OK
    assert "could not be reached" in capsys.readouterr().out
    reading = files.read_json(project.folder / "reading.json")
    assert reading["reader"] == "none" and [note["id"] for note in reading["texts"]] == ["t_1"]


def test_a_missing_key_is_told_plainly(home, monkeypatch, capsys):
    """A hosted reader without a key stops with a clear word before anything is sent."""
    monkeypatch.setattr(base, "secret", lambda name: "")
    monkeypatch.setattr(film, "ORDER", (*film.ORDER[:0], film.cast.STAGE, film.animate.STAGE))
    project = projects.create(pages(home / "comic"), "own", reader="gemini", share_pages=True)
    files.write_json(project.folder / "read.json", {"pages": [{"id": "p", "file": "pages/001.png", "number": 1}], "panels": [], "texts": []})
    from PIL import Image
    (project.folder / "pages").mkdir()
    Image.new("RGB", (40, 60), "white").save(project.folder / "pages/001.png")
    assert film.make(project, yes=True) == film.FAILED and "GEMINI_API_KEY" in capsys.readouterr().out


def test_doctor_says_what_is_missing_and_shows_no_key(monkeypatch, capsys):
    monkeypatch.setattr(base, "secret", lambda name: "very-secret-key")
    monkeypatch.setenv("AC_BLENDER", "C:/nowhere/blender.exe")
    assert cli.main(["doctor"]) == 1
    said = capsys.readouterr().out
    assert "very-secret" not in said and "gemini yes" in said
    assert doctor.run()["Blender"][0] == "missing" and doctor.run()["FFmpeg"][0] == "ok"


def test_the_plan_stop_says_where_corrections_go(toy, capsys):
    project, _ = toy
    film.make(project)
    said = capsys.readouterr().out
    assert str(project.folder / "edits") in said and "script.json" in said and "shots.json" in said


@pytest.mark.parametrize("asked, read, said", [("auto", "ltr", "left to right"), ("auto", "rtl", "right to left"), ("rtl", "rtl", ""), ("auto", "strip", "")])
def test_an_assumed_reading_direction_is_told(toy, capsys, asked, read, said):
    project, _ = toy
    project.settings["direction"] = asked
    files.write_json(project.folder / "read.json", {"direction": read, "panels": [], "texts": []})
    film.make(project)
    out = capsys.readouterr().out
    assert (said in out and "--direction" in out) if said else "--direction" not in out


def test_a_correction_that_spoils_the_plan_is_found_before_anything_is_drawn(toy, capsys):
    project, ran = toy
    project.plan_problems = ["sh_1: seconds is 1.00, but line l_1 ends at 3.20"]
    assert film.make(project, yes=True) == film.FAILED and "animate" not in ran
    said = capsys.readouterr().out
    assert "sh_1" in said and "edits" in said


def test_a_page_that_was_replaced_is_noticed_when_the_project_is_opened(home):
    source = pages(home / "comic")
    project = projects.create(source, "own")
    before = projects.load(project.id).settings["source_digest"]
    assert before == project.settings["source_digest"]
    from PIL import Image
    Image.new("RGB", (300, 300), "red").save(sorted(source.glob("*"))[0])
    assert projects.load(project.id).settings["source_digest"] != before
    source.rename(home / "moved")
    assert projects.load(project.id).settings["source_digest"] == before, "the pages were taken in already, so the project still works"


def test_review_opens_the_page_and_serves_it(home, monkeypatch, capsys):
    from animecreator.review import server
    project, opened, served = projects.create(pages(home / "comic"), "own", title="Small"), [], []
    assert cli.main(["review", project.id]) == 1 and "have not been read yet" in capsys.readouterr().err

    class Fake:
        def __init__(self, project, port):
            self.server_address = ("127.0.0.1", port)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def serve_forever(self):
            served.append(self.server_address[1])
    monkeypatch.setattr(server, "Server", Fake)
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    assert cli.main(["review", project.id, "--port", "9001"]) == 0
    assert opened == ["http://127.0.0.1:9001/"] and served == [9001] and "Ctrl+C" in capsys.readouterr().out
    assert cli.main(["review", project.id, "--no-browser"]) == 0 and len(opened) == 1


def test_an_approved_plan_goes_on_without_yes(toy, monkeypatch, capsys):
    project, ran = toy
    files.write_json(project.folder / "edit.json", {"film": "out/toy.mp4"})
    files.write_json(project.folder / "out/report.json", {"checks": [], "notes": []})
    monkeypatch.setattr(film.review, "is_approved", lambda project: True)
    assert film.make(project) == film.OK and ran[-1] == "check"


def test_the_plan_names_the_review_page(toy, capsys):
    project, _ = toy
    assert film.make(project) == film.WAITING and f"ac review {project.id}" in capsys.readouterr().out
