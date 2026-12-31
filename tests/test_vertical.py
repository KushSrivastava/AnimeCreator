"""A film for the phone: 1080 x 1920, no face is cut at the side, and the lowest fifth stays free of subtitles."""
import subprocess

import cv2
import numpy as np
import pytest

from animecreator import cli, edit, files, images, projects, screen, stages
from animecreator.animate import blender, clips, fallback, stage
from animecreator.art import canvas
from animecreator.schema import CameraKey, Layer, PanelNote, Shot, ShotArt
from animecreator.story import shots
from test_edit import LONG, film  # noqa: F401 - film is a fixture
from test_shots import make, person, spoken  # noqa: F401 - make is a fixture

TALL = 9 / 16


@pytest.fixture
def tall(monkeypatch, make):  # noqa: F811
    """`make`, but for a vertical film."""
    monkeypatch.setattr(shots.screen, "of", lambda project: screen.TALL)
    whole = canvas.of
    monkeypatch.setattr(canvas, "of", lambda panel, note, aspect=TALL: whole(panel, note, TALL))
    return make


def test_the_size_of_the_film(tmp_path):
    from types import SimpleNamespace
    for aspect, draft, size in (("16:9", False, (1920, 1080)), ("16:9", True, (1280, 720)), ("9:16", False, (1080, 1920)), ("9:16", True, (720, 1280))):
        assert screen.size(SimpleNamespace(settings={"aspect": aspect, "draft": draft})) == size
    assert screen.of(SimpleNamespace(settings={})) is screen.WIDE, "a project from before stays as it was"


def test_every_view_is_inside_the_picture_and_tall(tall):
    project = tall([{"figures": [person("ann", 200), person("bo", 800)]}, {}, {"look": [[200, 500], [800, 500]]}, {"camera": "right"}], [(0, "ann", 2.0), (0, "bo", 2.0), (1, "narrator", 3.0)])
    assert spoken(project.plan) == ["l_0", "l_1", "l_2"]
    for shot in project.plan:
        for key in shot.camera:
            assert key.w / 2 - 1 <= key.x <= shot.art_size[0] - key.w / 2 + 1 and key.w / TALL / 2 - 1 <= key.y <= shot.art_size[1] - key.w / TALL / 2 + 1, shot.id


def faces_cut(shot, figures, size):
    """Faces that the left or right side of the picture goes through, at the beginning or the end of a shot."""
    found, place = [], canvas.of({"bbox": [0, 0, *size]}, PanelNote(id="n_0"))
    for key in (shot.camera[0], shot.camera[-1]):
        left, right = key.x - key.w / 2, key.x + key.w / 2
        for figure in figures:
            x, r = place.point(*figure["head"])[0], 0.75 * 0.13 * size[1]        # half as wide as the head is from its middle to the neck, and a half more
            found += [figure["who"] for side in (left, right) if abs(side - x) < r]
    return found


@pytest.mark.parametrize("size", [(2200, 1100), (1600, 1200), (1500, 900), (1200, 1500)])
@pytest.mark.parametrize("places", [(500,), (150, 850), (300, 560), (200, 480, 800)])
def test_no_face_is_cut_and_the_speaker_is_seen(tall, size, places):
    people = [person(who, x) for who, x in zip(("ann", "bo", "cy"), places)]
    plan = tall([{"figures": people}], [(0, person["who"], 2.0) for person in people], size=size).plan
    assert [faces_cut(shot, people, size) for shot in plan] == [[] for _ in plan]
    place, who = canvas.of({"bbox": [0, 0, *size]}, PanelNote(id="n_0")), {f"l_{i}": figure for i, figure in enumerate(people)}
    for shot in plan:
        for line in shot.lines:
            x, y = place.point(*who[line.id]["head"])
            end = shot.camera[-1]
            assert abs(x - end.x) < end.w / 2, f"{line.id} is spoken by somebody who is not in the picture"


def test_a_wide_panel_gets_room_above_and_below():
    note, flat = PanelNote(id="n_1"), {"bbox": [0, 0, 1800, 600]}
    assert canvas.of(flat, note).pad == (0, 71, 0, 71), "as before"
    place = canvas.of(flat, note, TALL)
    assert place.pad[0] == place.pad[2] == 0 and 140 <= place.pad[1] <= 150, "a quarter of its height on each side, and no more, because it is painted"
    assert canvas.of({"bbox": [0, 0, 900, 1800]}, note, TALL).pad == (0, 0, 0, 0)


def test_subtitles_stay_out_of_the_lowest_fifth(film, tmp_path):  # noqa: F811
    from types import SimpleNamespace
    folder = tmp_path / "phone"
    import shutil
    shutil.copytree(film.folder, folder)
    for clip in (folder / "clips/draft").glob("*.mp4"):
        subprocess.run([str(clips.BIN / "ffmpeg.exe"), "-y", "-v", "error", "-i", str(film.folder / "clips/draft" / clip.name), "-vf", "scale=720:1280", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip)], check=True)
    project = SimpleNamespace(folder=folder, settings={**film.settings, "aspect": "9:16"}, read=lambda name: files.read_json(folder / f"{name}.json"))
    made = edit.run(project)
    assert {key: clips.look(made)[key] for key in ("width", "height")} == {"width": 720, "height": 1280}
    assert images.read(made.with_suffix(".jpg")).shape[:2] == (1280, 720)
    seen = subprocess.run([str(clips.BIN / "ffmpeg.exe"), "-v", "error", "-ss", "2.4", "-i", str(made), "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True, check=True).stdout
    white = (cv2.imdecode(np.frombuffer(seen, np.uint8), cv2.IMREAD_COLOR).min(axis=2) > 200)
    rows, columns = np.flatnonzero(white.any(axis=1)), np.flatnonzero(white.any(axis=0))
    assert len(rows) and rows.max() < 0.8 * 1280 and rows.min() > 0.1 * 1280, "the letters"
    assert columns.min() > 0.04 * 720 and columns.max() < 0.96 * 720, "nothing runs out at the side"
    assert " ".join(cue.text.replace("\n", " ") for cue in edit.cues(project) if cue.line == "l_2") == LONG


def test_both_renderers_get_the_size(tmp_path):
    images.write(tmp_path / "plate.png", np.full((1600, 900, 3), 120, np.uint8))
    art = ShotArt(width=900, height=1600, layers=[Layer(id="plate", png=tmp_path / "plate.png", depth=0, box=(0, 0, 900, 1600))])
    shot = Shot(id="SH01", seconds=0.5, camera=[CameraKey(t=0, x=450, y=800, w=900)])
    job = blender.plan(shot, art, True, screen.TALL)
    assert (job.width, job.height) == (720, 1280)
    view = fallback.View(shot, art, TALL)
    assert view.on_screen(view.at(0), 450, 1600, 0)[:2] == pytest.approx((0.5, 1.0)), "the lower edge of the art is the lower edge of the film"


def test_a_vertical_film_is_a_project_of_its_own_and_keeps_what_was_corrected(tmp_path, monkeypatch):
    monkeypatch.setenv("AC_PROJECTS", str(tmp_path / "projects"))
    (tmp_path / "comic").mkdir()
    images.write(tmp_path / "comic/1.png", np.full((90, 60, 3), 200, np.uint8))
    wide = projects.create(tmp_path / "comic", "own", title="My film")
    files.write_json(wide.folder / "edits/script.json", {"lines": {"l_1": {"text_en": "Better."}}})
    files.write_json(wide.folder / "edits/shots.json", {"shots": {}})
    for name in ("read.json", "state/read.json", "state/art.json", "state/clips/sh_1.json", "art/n_1/about.json", "clips/full/x.json", "out/report.json"):
        files.write_json(wide.folder / name, {"status": "done"})
    files.write_text(wide.folder / "shots.yaml", "shots: []")
    phone = projects.create(tmp_path / "comic", "own", aspect="9:16")
    assert phone.folder != wide.folder and phone.id == f"{wide.id}-vertical" and phone.settings["aspect"] == "9:16"
    assert phone.settings["title"] == "My film" and projects.load(wide.id).settings["aspect"] == "16:9"
    there = {path.relative_to(phone.folder).as_posix() for path in phone.folder.rglob("*") if path.is_file()}
    assert there == {"project.json", "edits/script.json", "read.json", "state/read.json"}, "what depends on the form is made anew"
    assert projects.create(tmp_path / "comic", "own", aspect="9:16").folder == phone.folder
    assert projects.create(tmp_path / "comic", "own").folder == wide.folder


def test_an_older_project_is_not_made_again_because_of_the_new_setting(tmp_path):
    from types import SimpleNamespace
    step = stages.Stage("x", 1, (), (), None, None, settings=("draft", "aspect"))
    old, now, phone = (stages._fingerprint(SimpleNamespace(folder=tmp_path, settings=s), step) for s in ({"draft": True}, {"draft": True, "aspect": "16:9"}, {"draft": True, "aspect": "9:16"}))
    before = stages._fingerprint(SimpleNamespace(folder=tmp_path, settings={"draft": True}), stages.Stage("x", 1, (), (), None, None, settings=("draft",)))
    assert old == now == before != phone


def test_the_command(tmp_path, monkeypatch):
    seen = {}
    monkeypatch.setattr(projects, "create", lambda source, rights, **options: seen.update(options) or (_ for _ in ()).throw(KeyboardInterrupt))
    cli.main(["make", "x", "--rights", "own", "--vertical"])
    assert seen["aspect"] == "9:16"
    cli.main(["make", "x", "--rights", "own"])
    assert seen["aspect"] == "16:9"


def test_the_clips_are_checked_against_the_form(tmp_path, monkeypatch):
    from test_animate import film as planned
    project = planned(tmp_path, 1)
    project.settings["aspect"] = "9:16"
    monkeypatch.setattr(clips, "look", lambda path: {"width": 1280, "height": 720, "fps": 24.0, "frames": 24})
    path = stage.clip(project, "sh_1_1", True)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"x")
    assert "not 720x1280" in stage.check(project)[0]
