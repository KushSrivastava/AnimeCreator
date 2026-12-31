"""The animate stage: every shot gets a clip, a shot that fails drops to the simpler renderer, and nothing is made twice."""
import subprocess
import time
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
import yaml

from animecreator import files, images, jobs
from animecreator.animate import blender, clips, fallback, stage
from animecreator.errors import AppError
from animecreator.schema import Planned, RenderResult
from animecreator.sound import voice


def film(folder, count=2, **more):
    """A project with planned shots of one second each, all of one panel."""
    images.write(folder / "art/n_1/plate.png", np.zeros((90, 160, 3), np.uint8))
    files.write_json(folder / "art/n_1/layers.json", {"width": 1600, "height": 900, "layers": [{"id": "plate", "png": "plate.png", "depth": 0, "box": [0, 0, 1600, 900], "role": "plate"}]})
    shots = [Planned(**{"id": f"sh_1_{n}", "number": n, "panels": ["n_1"], "beats": ["b_1"], "function": "f", "start": "s", "action": "a", "end": "e", "size": "wide", "seconds": 1.0,
                        "camera": [{"x": 800, "y": 450, "w": 1600}], "art_size": (1600, 900), "seed": n, "params": {"cast": {"plate": {"flow": [{"amp": 1, "scale": 9, "speed": 1, "mask": "fire.png"}]}}}, **more})
             for n in range(1, count + 1)]
    files.write_text(folder / "shots.yaml", yaml.safe_dump({"shots": [shot.model_dump(mode="json") for shot in shots]}))
    return SimpleNamespace(folder=folder, settings={"draft": True})


@pytest.fixture
def renderers(monkeypatch, tmp_path_factory):
    """Both renderers, without their work. `broken` names the shots that Blender cannot make."""
    ready = tmp_path_factory.mktemp("clip") / "second.mp4"
    subprocess.run([str(clips.BIN / "ffmpeg.exe"), "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=1280x720:r=24:d=1", "-pix_fmt", "yuv420p", "-preset", "ultrafast", str(ready)], check=True)
    seen = SimpleNamespace(calls=[], broken=set(), jobs=[])
    result = RenderResult(frames=24, drawn=24, seconds=2.4, seconds_per_frame=0.1, peak_mb=100)

    def render(job, out, on_frame=None):
        seen.calls.append(("B", job.shot))
        seen.jobs.append(job)
        if job.shot in seen.broken:
            raise AppError("blender_failed", f"Shot {job.shot}: a wheel came off.", "Use tier C.")
        images.write(out / "00001.png", np.zeros((8, 8, 3), np.uint8))
        return result

    def simple(shot, art, out, draft=False, form=None):
        seen.calls.append(("C", shot.id))
        out.write_bytes(ready.read_bytes())
        return result
    monkeypatch.setattr(blender, "render", render)
    monkeypatch.setattr(blender, "clip", lambda frames, out, fps: out.write_bytes(ready.read_bytes()))
    monkeypatch.setattr(fallback, "render", simple)
    return seen


def test_every_shot_gets_a_clip_and_its_frames_go(tmp_path, renderers):
    project = film(tmp_path)
    stage.run(project)
    assert renderers.calls == [("B", "sh_1_1"), ("B", "sh_1_2")] and stage.check(project) == []
    assert all(clips.look(stage.clip(project, id, True)) == {"width": 1280, "height": 720, "fps": 24.0, "frames": 24} for id in ("sh_1_1", "sh_1_2"))
    assert not list(tmp_path.rglob("00001.png")), "a minute of frames takes 9 GB"
    assert renderers.jobs[0].params["cast"]["plate"]["flow"][0]["mask"] == str(tmp_path / "art/n_1/fire.png"), "Blender runs somewhere else"


def test_a_shot_that_fails_twice_drops_to_the_simpler_renderer(tmp_path, renderers):
    renderers.broken = {"sh_1_2"}
    project = film(tmp_path)
    stage.run(project)
    assert renderers.calls == [("B", "sh_1_1"), ("B", "sh_1_2"), ("B", "sh_1_2"), ("C", "sh_1_2")]
    made = stage.made(project)
    assert (made["sh_1_2"]["planned"], made["sh_1_2"]["tier"]) == ("B", "C") and "a wheel came off" in made["sh_1_2"]["why"]
    assert (made["sh_1_1"]["tier"], made["sh_1_1"]["why"]) == ("B", "")
    assert stage.dropped(project) == ["sh_1_2"]


def test_a_new_start_repeats_no_finished_shot(tmp_path, renderers, monkeypatch):
    project, whole = film(tmp_path, 3), blender.render

    def stopped(job, out, on_frame=None):
        if job.shot == "sh_1_2":
            raise KeyboardInterrupt
        return whole(job, out, on_frame)
    monkeypatch.setattr(blender, "render", stopped)
    with pytest.raises(KeyboardInterrupt):
        stage.run(project)
    monkeypatch.setattr(blender, "render", whole)
    renderers.calls.clear()
    stage.run(project)
    assert renderers.calls == [("B", "sh_1_2"), ("B", "sh_1_3")]
    renderers.calls.clear()
    stage.clip(project, "sh_1_3", True).write_bytes(b"half a clip")
    stage.run(project)
    assert renderers.calls == [("B", "sh_1_3")], "a damaged clip is made again"
    renderers.calls.clear()
    film(tmp_path, 2, seconds=1.0, mood="sad", cadence=3)
    stage.run(project)
    assert renderers.calls == [("B", "sh_1_1"), ("B", "sh_1_2")], "changed shots are made again"
    assert not stage.clip(project, "sh_1_3", True).exists(), "a shot that is not in the plan any more has no clip"


def test_a_scene_of_its_own_is_found_and_its_changes_count(tmp_path, renderers, monkeypatch):
    monkeypatch.setattr(blender, "FIGURES", tmp_path / "figures")
    project = film(tmp_path, 1, template="scenes/leap.py")
    files.write_text(tmp_path / "scenes/leap.py", 'import places\nhero = "hero"')
    files.write_text(tmp_path / "scenes/places.py", "one = 1")
    files.write_text(tmp_path / "figures/people.py", "one = 1")
    stage.run(project)
    assert renderers.jobs[0].template == str(tmp_path / "scenes/leap.py"), "Blender runs somewhere else"
    stamp = blender._stamp(renderers.jobs[0])
    for changed in ("scenes/hero.blend", "scenes/places.py", "figures/people.py", "scenes/leap.py"):
        renderers.calls.clear()
        stage.run(project)
        assert renderers.calls == [], "nothing changed"
        files.write_text(tmp_path / changed, f"two = '{changed}'")
        stage.run(project)
        assert renderers.calls == [("B", "sh_1_1")], f"{changed} is part of the picture"
        assert blender._stamp(renderers.jobs[0]) != stamp, "frames of the old scene do not fit"
        stamp = blender._stamp(renderers.jobs[0])


def test_another_scene_does_not_make_a_scene_again(tmp_path, renderers, monkeypatch):
    monkeypatch.setattr(blender, "FIGURES", tmp_path / "figures")
    project = film(tmp_path, 1, template="scenes/leap.py")
    files.write_text(tmp_path / "scenes/leap.py", "import places")
    files.write_text(tmp_path / "scenes/places.py", 'stone = "wall"')
    files.write_text(tmp_path / "scenes/wall.png", "1")
    files.write_text(tmp_path / "scenes/city.py", "one = 1")
    stage.run(project)
    files.write_text(tmp_path / "scenes/city.py", "two = 2")
    stage.run(project)
    assert len(renderers.calls) == 1, "leap.py does not name city.py"
    files.write_text(tmp_path / "scenes/wall.png", "2")
    stage.run(project)
    assert len(renderers.calls) == 2, "places.py uses the wall, and leap.py uses places.py"


def test_a_scene_of_its_own_hears_who_speaks(tmp_path, renderers, monkeypatch):
    """The lips in 3D follow the sound itself: one place in the list for each frame of the film."""
    monkeypatch.setattr(blender, "FIGURES", tmp_path / "figures")
    project = film(tmp_path, 1, template="scenes/leap.py", lines=[{"id": "l_1", "at": 0.25}])
    files.write_text(tmp_path / "scenes/leap.py", "one = 1")
    t = np.arange(24000) / 48000
    voice.write(tmp_path / "audio/voice/a.wav", (0.3 * np.sin(2 * np.pi * 220 * t) * (t > 0.25)).astype(np.float32))
    files.write_json(tmp_path / "script.json", {"lines": [{"id": "l_1", "speaker": "hero"}]})
    project.read = lambda name: {"lines": [{"id": "l_1", "wav": "audio/voice/a.wav", "seconds": 0.5}]}
    stage.run(project)
    (who, at, lips), = renderers.jobs[0].params["talk"]
    assert (who, at, len(lips)) == ("hero", 0.25, 12)
    assert max(open_ for open_, _ in lips[:5]) < 0.1 and min(open_ for open_, _ in lips[7:11]) > 0.6
    voice.write(tmp_path / "audio/voice/a.wav", (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32))
    stage.run(project)
    assert len(renderers.calls) == 2, "another voice needs other lips"


def test_figures_do_not_matter_to_a_flat_shot(tmp_path, renderers, monkeypatch):
    monkeypatch.setattr(blender, "FIGURES", tmp_path / "figures")
    project = film(tmp_path, 1)
    stage.run(project)
    files.write_text(tmp_path / "figures/people.py", "two = 2")
    stage.run(project)
    assert len(renderers.calls) == 1


def test_only_the_named_shots(tmp_path, renderers):
    stage.run(film(tmp_path, 3), only=["sh_1_2"])
    assert renderers.calls == [("B", "sh_1_2")]


def test_a_full_disk_stops_before_the_render(tmp_path, renderers, monkeypatch):
    monkeypatch.setattr(stage.shutil, "disk_usage", lambda path: SimpleNamespace(free=500e6))
    with pytest.raises(AppError) as error:
        stage.run(film(tmp_path))
    assert error.value.code == "disk_full" and "GB" in error.value.message and renderers.calls == []


def test_a_busy_laptop_is_no_reason_for_a_simpler_picture(tmp_path, renderers, monkeypatch):
    def busy(*_):
        raise AppError("low_memory", "Too little memory.", "Close a program.", retry=True)
    monkeypatch.setattr(blender, "render", busy)
    with pytest.raises(AppError) as error:
        stage.run(film(tmp_path))
    assert error.value.code == "low_memory" and renderers.calls == []


def test_an_hour_of_sleep_does_not_use_up_the_waiting_time(monkeypatch, tmp_path):
    """While the laptop sleeps the clock goes on. Who waits for the heavy slot must not give up because of that."""
    monkeypatch.setattr(jobs, "LOCK", tmp_path / "heavy.lock")
    real, tries = time.monotonic, []
    monkeypatch.setattr(jobs.time, "monotonic", lambda: real() + (3700 if len(tries) >= 2 else 0))

    def lock(file):
        tries.append(1)
        return len(tries) > 4 and original(file)
    original = jobs._try_lock
    monkeypatch.setattr(jobs, "_try_lock", lock)
    with jobs.turn("test", warn_gb=0, stop_gb=0, wait=60):
        assert len(tries) == 5


@pytest.mark.blender
def test_blender_makes_a_planned_shot(tmp_path):
    project = film(tmp_path, 1, seconds=0.5)
    rng = np.random.default_rng(1)
    images.write(tmp_path / "art/n_1/plate.png", cv2.resize(rng.integers(40, 220, (9, 16, 3)).astype(np.uint8), (1600, 900)))
    images.write(tmp_path / "art/n_1/fire.png", np.zeros((900, 1600), np.uint8))
    stage.run(project)
    assert stage.made(project)["sh_1_1"]["tier"] == "B" and stage.check(project) == []
