"""A whole film from two drawn pages, with the real models, voices and Blender. Blender is killed once in the middle of a shot."""
import threading
import time

import psutil
import pytest

from animecreator import cli, files, film, projects, stages, timeline
from animecreator.animate import clips
from animecreator.animate import stage as animate

pytestmark = pytest.mark.e2e


def test_two_pages_become_a_film_with_every_line(tmp_path, monkeypatch, capsys):
    import synth
    monkeypatch.setenv("AC_PROJECTS", str(tmp_path / "projects"))
    source, killed, ready = tmp_path / "my comic", [], threading.Event()
    source.mkdir()
    truths = []
    for number, layout in enumerate(("full_page", "tall_beside_two"), 1):
        picture, truth = synth.page(layout, "en", number)
        picture.save(source / f"{number}.png")
        truths.append(truth)

    def kill_blender_once():
        while not ready.is_set():
            for child in psutil.Process().children(recursive=True):
                try:
                    if child.name().lower() == "blender.exe" and time.time() - child.create_time() > 6:
                        child.kill()
                        killed.append(child.pid)
                        return
                except psutil.NoSuchProcess:
                    pass
            time.sleep(0.2)
    threading.Thread(target=kill_blender_once, daemon=True).start()
    command = ["make", str(source), "--rights", "own", "--title", "Two Pages", "--reader", "none", "--draft", "--yes"]
    try:
        code = cli.main(command)
    finally:
        ready.set()
    said = capsys.readouterr().out
    project = projects.load("two-pages")
    report = files.read_json(project.folder / "out/report.json")
    assert code == film.OK, said + str([(c["name"], c["problems"]) for c in report["checks"]])
    assert report["good"] and killed

    script, times = stages.effective(project, "script")["lines"], timeline.of(project)
    assert sorted(id for id, _ in times.lines()) == sorted(line["id"] for line in script)
    voiced = [t["text"] for truth in truths for t in truth["texts"] if t["kind"] != "sfx"]
    assert len(script) == len(voiced), "every balloon and caption is spoken"
    found = clips.look(project.folder / "out/two-pages-draft.mp4")
    assert (found["width"], found["height"], found["frames"]) == (1280, 720, times.frames)
    assert not animate.dropped(project), "the killed shot went on in Blender"

    start = time.monotonic()
    assert cli.main(command) == film.OK and time.monotonic() - start < 60
    again = capsys.readouterr().out
    assert again.count("skipped") == len(film.ORDER), "nothing is made twice"
