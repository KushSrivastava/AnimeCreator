"""The launcher: right colours, and nothing is lost when Blender dies."""
import subprocess
import threading
import time
from pathlib import Path

import numpy as np
import psutil
import pytest

from animecreator import ROOT, files
from animecreator.animate import blender
from animecreator.errors import AppError
from animecreator.schema import CameraKey
from pictures import H, W, frame, job, landscape, plate, save

COLOURS = [(255, 0, 0), (0, 200, 60), (20, 40, 230), (250, 210, 180), (128, 128, 128), (12, 12, 14)]
PAN = [CameraKey(t=0, x=130, y=90, w=240), CameraKey(t=1, x=190, y=90, w=240)]
blender_test = pytest.mark.blender


@pytest.fixture
def folder(tmp_path):
    return tmp_path / "my [манга] 日本 100% #1 {a} test"


def times(folder: Path) -> dict[str, int]:
    return {p.name: p.stat().st_mtime_ns for p in folder.glob("0*.png")}


def template(folder: Path, body: str) -> str:
    path = folder / "broken_template.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"import os\ndef build(scene, job, common):\n    {body}\n", encoding="utf-8")
    return str(path)


@blender_test
def test_colours_come_back(folder):
    picture = np.zeros((H, W, 3), np.uint8)
    for i, colour in enumerate(COLOURS):
        picture[:, i * W // 6:(i + 1) * W // 6] = colour
    blender.render(job([plate(folder, picture)]), folder / "out")
    seen = frame(folder / "out", 1)
    for i, colour in enumerate(COLOURS):
        assert np.abs(seen[90, (2 * i + 1) * W // 12] - colour).max() <= 2, colour


@blender_test
def test_a_killed_blender_goes_on_at_the_missing_frame(folder):
    work, out, seen = job([plate(folder, landscape())], PAN, frames=8), folder / "out", {}

    def kill_once(number):
        if number == 3 and not seen:
            seen.update(times(out))
            for child in psutil.Process().children(recursive=True):
                if child.name().lower() == "blender.exe":
                    child.kill()

    result = blender.render(work, out, kill_once)
    after = times(out)
    assert (result.restarts, result.frames, len(after)) == (1, 8, 8)
    assert len(seen) >= 3 and all(after[name] == time for name, time in seen.items())


@blender_test
def test_a_damaged_frame_is_made_again_and_the_others_are_kept(folder):
    work, out = job([plate(folder, landscape())], PAN, frames=4), folder / "out"
    blender.render(work, out)
    good, before = frame(out, 2), times(out)
    (out / "00002.png").write_bytes((out / "00002.png").read_bytes()[:5000])
    result = blender.render(work, out)
    after = times(out)
    assert result.drawn == 1 and np.abs(frame(out, 2) - good).max() <= 1
    assert [name for name in after if after[name] != before[name]] == ["00002.png"]
    assert blender.render(work, out).drawn == 0, "a finished shot must not start Blender again"


@blender_test
def test_equal_drawings_are_calculated_once(folder):
    result = blender.render(job([plate(folder, landscape())], frames=6), folder / "out")
    assert (result.frames, result.drawn) == (6, 1)
    assert np.array_equal(frame(folder / "out", 1), frame(folder / "out", 6))


@blender_test
def test_a_changed_job_does_not_keep_old_frames(folder):
    out = folder / "out"
    blender.render(job([plate(folder, landscape(seed=1))], frames=2), out)
    old = frame(out, 1)
    blender.render(job([plate(folder, landscape(seed=2))], frames=1), out)
    assert len(times(out)) == 1 and np.abs(frame(out, 1) - old).max() > 20


@blender_test
def test_a_changed_mask_is_drawn_again(folder):
    """Pictures that only the params name count as well, not just the layers."""
    mask = save(folder / "mask.png", np.zeros((H, W, 3), np.uint8))
    cast = {"plate": {"breath": 0, "sway": 0, "flow": [{"amp": 9, "scale": 50, "speed": 1, "mask": str(mask)}]}}
    work = job([plate(folder, landscape())], frames=1, params={"cast": cast})
    blender.render(work, folder / "out")
    save(mask, np.full((H, W, 3), 255, np.uint8))
    assert blender.render(work, folder / "out").drawn == 1


@blender_test
def test_an_error_in_a_template_is_told_at_once(folder):
    work = job([plate(folder, landscape())], template=template(folder, "raise ValueError('no point called neck')"))
    with pytest.raises(AppError) as error:
        blender.render(work, folder / "out")
    assert error.value.code == "blender_failed" and "no point called neck" in error.value.message


HELD = """real, mark = os.replace, {mark!r}
    calls = []
    def held(source, target):
        calls.append(1)
        if {when}:
            raise PermissionError(13, 'The process cannot access the file')
        real(source, target)
    os.replace = held
    open(mark, 'a').write('x')
    __import__('templates.parallax').parallax.build(scene, job, common)"""


@blender_test
@pytest.mark.parametrize("when, restarts", [("len(calls) <= 3", 0), ("os.path.getsize(mark) == 1", 1)], ids=["a moment", "too long"])
def test_a_file_that_another_program_holds_does_not_end_the_shot(folder, when, restarts):
    """A virus scanner or a backup looks at a fresh frame."""
    body = HELD.format(mark=str(folder / "starts"), when=when)
    result = blender.render(job([plate(folder, landscape())], PAN, frames=3, template=template(folder, body)), folder / "out")
    assert (len(times(folder / "out")), result.restarts) == (3, restarts)


@blender_test
def test_two_renders_of_one_shot_never_mix_their_frames(folder):
    """The same shot is started again with another picture while the first render still runs."""
    red, blue = (job([plate(folder / name, np.full((H, W, 3), colour, np.uint8))], PAN, frames=20)
                 for name, colour in (("red", (200, 40, 40)), ("blue", (40, 40, 200))))
    begun, first = threading.Event(), []
    thread = threading.Thread(target=lambda: first.append(blender.render(red, folder / "out", lambda number: begun.set() if number == 3 else None)))
    thread.start()
    assert begun.wait(60)
    blender.render(blue, folder / "out")
    thread.join()
    assert first and first[0].restarts == 0
    assert all(frame(folder / "out", number)[90, 160][2] > 150 for number in range(1, 21))


@blender_test
def test_a_sleeping_laptop_is_not_a_stuck_blender(folder, monkeypatch):
    real, start = time.monotonic, time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: real() + (3600 if real() - start > 0.8 else 0))
    assert blender.render(job([plate(folder, landscape())], PAN, frames=3), folder / "out").restarts == 0


@blender_test
def test_blender_is_started_three_times_at_most(folder):
    body = f"open({str(folder / 'starts')!r}, 'a').write('x'); os._exit(11)"
    with pytest.raises(AppError) as error:
        blender.render(job([plate(folder, landscape())], template=template(folder, body)), folder / "out")
    assert error.value.code == "blender_failed" and error.value.retry
    assert (folder / "starts").read_text() == "xxx"


def test_a_missing_blender_names_the_fix(folder, monkeypatch):
    monkeypatch.setenv("AC_BLENDER", str(folder / "nowhere" / "blender.exe"))
    with pytest.raises(AppError) as error:
        blender.render(job([plate(folder, landscape())]), folder / "out")
    assert error.value.code == "blender_missing" and "blender.org" in error.value.next_step


@pytest.mark.parametrize("damage, whole", [(lambda d: d, True), (lambda d: d[:-20], False), (lambda d: b"", False), (lambda d: d[:40], False),
                                           (lambda d: d[:len(d) // 2] + bytes(60) + d[len(d) // 2 + 60:], False)])
def test_damaged_pictures_are_recognised(tmp_path, damage, whole):
    path = save(tmp_path / "a.png", landscape())
    path.write_bytes(damage(path.read_bytes()))
    assert blender.is_whole(path, W, H) == whole


def test_clip_has_every_frame_and_true_colours(folder):
    for i in range(1, 8):
        picture = np.full((H, W, 3), (40 + 20 * i, 90, 160), np.uint8)
        save(folder / "frames" / f"{i:05}.png", picture)
    clip = blender.clip(folder / "frames", folder / "clip.mp4", 24)
    probe = [str(ROOT / "tools/ffmpeg/bin/ffprobe.exe"), "-v", "error", "-count_frames", "-select_streams", "v", "-of", "csv=p=0",
             "-show_entries", "stream=width,height,pix_fmt,color_space,r_frame_rate,nb_read_frames", str(clip)]
    assert subprocess.check_output(probe, text=True).strip() == "320,180,yuv420p,bt709,24/1,7"
    raw = subprocess.check_output([str(ROOT / "tools/ffmpeg/bin/ffmpeg.exe"), "-v", "error", "-i", str(clip),
                                   "-f", "rawvideo", "-pix_fmt", "rgb24", "-"])
    seen = np.frombuffer(raw, np.uint8).reshape(7, H, W, 3)[:, 90, 160].astype(int)
    assert np.abs(seen - [(40 + 20 * i, 90, 160) for i in range(1, 8)]).max() <= 4


def some_frames(folder, count, stamp, level=100):
    for i in range(1, count + 1):
        save(folder / f"{i:05}.png", np.full((H, W, 3), (level + 5 * i, 90, 160), np.uint8))
    files.write_json(folder / "job.json", {"frames": count, "stamp": stamp})


def test_a_clip_without_all_frames_is_refused(folder):
    some_frames(folder / "frames", 8, "a")
    (folder / "frames/00003.png").unlink()
    with pytest.raises(AppError) as error:
        blender.clip(folder / "frames", folder / "clip.mp4", 24)
    assert error.value.code == "clip_failed" and "8" in error.value.message
    assert [path.name for path in folder.iterdir()] == ["frames"]


def test_a_clip_is_kept_while_its_frames_are_the_same_and_made_again_after(folder):
    some_frames(folder / "frames", 5, "a")
    first = blender.clip(folder / "frames", folder / "clip.mp4", 24).stat().st_mtime_ns
    assert blender.clip(folder / "frames", folder / "clip.mp4", 24).stat().st_mtime_ns == first
    some_frames(folder / "frames", 5, "b", level=20)
    assert blender.clip(folder / "frames", folder / "clip.mp4", 24).stat().st_mtime_ns != first
