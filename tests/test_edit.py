"""The finished film: exact length, readable subtitles in time, the credit, and no damage when something goes wrong."""
import re
import subprocess
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
import yaml

from animecreator import edit, files, images
from animecreator.animate.clips import BIN, look
from animecreator.errors import AppError
from animecreator.schema import Planned
from animecreator.sound import voice

COLOURS, LONG = ("red", "lime", "blue"), "Swamp dragons are famous for their docile nature, or so I was told by a very old witch, and nobody has ever said anything else about them to me."
SECONDS = (1.75, 2.0, 1.5)


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    folder = tmp_path_factory.mktemp("film with space's")
    shots = []
    for number, (colour, seconds) in enumerate(zip(COLOURS, SECONDS), 1):
        clip = folder / f"clips/draft/sh_{number}.mp4"
        clip.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(BIN / "ffmpeg.exe"), "-y", "-v", "error", "-f", "lavfi", "-i", f"color={colour}:s=1280x720:r=24", "-frames:v", str(round(seconds * 24)), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(clip)], check=True)
        shots.append(Planned(id=f"sh_{number}", number=number, panels=["n_1"], beats=[], function="f", start="s", action="a", end="e", size="wide", seconds=seconds, camera=[{"x": 960, "y": 540, "w": 1920}],
                             art_size=(1920, 1080), key=number == 2, transition="fade" if number == 3 else "cut", lines=[{"id": f"l_{number}", "at": 0.25}] if number < 3 else []).model_dump(mode="json"))
    files.write_text(folder / "shots.yaml", yaml.safe_dump({"shots": shots}))
    files.write_json(folder / "script.json", {"lines": [{"id": "l_1", "text_en": "Hello {there}!", "speaker": "pepper"}, {"id": "l_2", "text_en": LONG, "speaker": "narrator"}]})
    files.write_json(folder / "voice.json", {"lines": [{"id": "l_1", "seconds": 1.0, "mouth": [[0, "open"], [0.9, "closed"]]}, {"id": "l_2", "seconds": 1.6, "mouth": [[0, "open"], [0.8, "closed"], [1.0, "open"], [1.6, "closed"]]}]})
    head = {"who": "pepper", "box": [300, 500, 700, 1000], "head": [500, 850], "neck": [500, 950]}
    files.write_json(folder / "read.json", {"panels": [{"id": "n_1", "page": "p", "bbox": [0, 0, 1920, 1080], "order": 0}]})
    files.write_json(folder / "reading.json", {"panels": [{"id": "n_1", "figures": [head]}], "texts": []})
    sound = np.zeros((round(48000 * (sum(SECONDS) + 1)), 2), np.float32)
    for start, long in ((0.25, 1.0), (2.0, 1.6)):
        sound[round(48000 * start):round(48000 * (start + long))] = 0.2 * np.sin(np.arange(round(48000 * long)) / 20)[:, None]
    voice.write(folder / "audio/mix.wav", sound)
    settings = {"title": "Two Colours", "end_card": 1.0, "subtitles": "burn", "draft": True, "rights": "personal-use", "credit": "Drawn by Somebody, CC BY 4.0"}
    project = SimpleNamespace(folder=folder, settings=settings, read=lambda name: files.read_json(folder / f"{name}.json"))
    project.film = edit.run(project)
    return project


def frame(path, number):
    done = subprocess.run([str(BIN / "ffmpeg.exe"), "-v", "error", "-i", str(path), "-vf", f"select=eq(n\\,{number}),scale=in_color_matrix=bt709", "-frames:v", "1", "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True, check=True)
    return cv2.imdecode(np.frombuffer(done.stdout, np.uint8), cv2.IMREAD_COLOR).astype(int)


def srt(project):
    found = re.findall(r"(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)\n(.+?)\n\n", project.film.with_suffix(".srt").read_text(encoding="utf-8") + "\n", re.S)
    seconds = lambda h, m, s, ms: int(h) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
    return [(seconds(*cue[:4]), seconds(*cue[4:8]), cue[8]) for cue in found]


def test_the_film_is_as_long_as_its_shots(film):
    found = look(film.film)
    assert found == {"width": 1280, "height": 720, "fps": 24.0, "frames": 42 + 48 + 36 + 24}
    assert edit.check(film) == []


def test_each_shot_starts_in_its_frame(film):
    middle = [frame(film.film, n)[360, 640] for n in (12, 41, 42, 70, 105)]
    assert [int(np.argmax(colour)) for colour in middle] == [2, 2, 1, 1, 0]


def test_time_that_passes_is_seen_as_a_dip_to_black(film):
    assert frame(film.film, 90).max() < 40, "also no subtitle from the scene before"
    assert frame(film.film, 89)[360, 640].max() < 90 and frame(film.film, 80)[360, 640, 1] > 200


def test_subtitles_come_with_the_voice(film):
    cues, sound = srt(film), np.abs(voice.read(film.folder / "audio/mix.wav")[0][:, 0]) > 0.05
    first = [np.flatnonzero(sound)[0] / 48000, np.flatnonzero(sound[round(48000 * 1.75):])[0] / 48000 + 1.75]
    assert abs(cues[0][0] - first[0]) < 0.1 and abs(cues[1][0] - first[1]) < 0.1
    assert all(a[1] <= b[0] + 1e-6 for a, b in zip(cues, cues[1:])), "never two at once"


def test_subtitles_can_be_read(film):
    cues = srt(film)
    assert all(len(cue[2].split("\n")) <= 2 and max(map(len, cue[2].split("\n"))) <= 42 for cue in cues)
    assert " ".join(cue[2].replace("\n", " ") for cue in cues[1:]) == LONG, "no word is lost"


@pytest.mark.parametrize("text", ["No.", "Pneumonoultramicroscopicsilicovolcanoconiosisandmore words", "a " * 100, LONG * 3])
def test_any_text_can_be_split(text):
    parts = edit.split(text)
    assert all(len(part) <= 2 and max(map(len, part)) <= 42 for part in parts)
    assert "".join("".join(part) for part in parts).replace(" ", "") == text.replace(" ", "")


def test_a_subtitle_does_not_cover_a_face(film):
    """The only face is low in the picture, so the words go to the top. Letters are white on a coloured picture."""
    picture = frame(film.film, 20)
    white = picture.min(axis=2) > 200
    assert white[:180].sum() > 300 and white[540:].sum() == 0


@pytest.mark.parametrize("box, dark", [([700, 900, 1200, 1060], True), ([100, 300, 1800, 600], False)])
def test_a_subtitle_on_lettering_gets_a_dark_strip(film, box, dark):
    """White words on the words of a board cannot be read. The long line of the second shot lies at the bottom or, because of the face, at the top."""
    good = {name: (film.folder / f"{name}.json").read_bytes() for name in ("read", "reading")}
    try:
        read, reading = film.read("read"), film.read("reading")
        files.write_json(film.folder / "read.json", {**read, "texts": [{"id": "t_1", "panel": "n_1", "kind": "sign", "bbox": box}]})
        files.write_json(film.folder / "reading.json", {"panels": [{"id": "n_1"}], "texts": [{"id": "t_1", "kind": "sign"}]})
        found = edit.cues(film)
        assert found and all(cue.boxed == dark and not cue.top for cue in found)
        assert ("SaidBox,,0" in edit._ass(found)) == dark
    finally:
        for name, data in good.items():
            (film.folder / f"{name}.json").write_bytes(data)


def test_the_credit_is_in_the_picture_and_in_the_text(film):
    text = film.film.with_suffix(".txt").read_text(encoding="utf-8")
    assert "Two Colours" in text and "Drawn by Somebody, CC BY 4.0" in text
    assert (frame(film.film, 42 + 48 + 36 + 10).min(axis=2) > 180).sum() > 500
    assert images.read(film.film.with_suffix(".jpg")).shape == (720, 1280, 3)


def test_personal_use_is_said_and_written_down(film, capsys):
    edit.run(film)
    assert "personal use" in capsys.readouterr().out and "personal use" in files.read_json(film.folder / "edit.json")["warning"]


@pytest.mark.parametrize("other", ["sh_1", "sh_2", "sh_3"])
def test_clips_of_both_renderers_fit_together(film, other):
    """The simpler renderer counts 24000 ticks in a second and Blender's clips 12288. No picture may be lost or come at another time."""
    clip = film.folder / f"clips/draft/{other}.mp4"
    good = clip.read_bytes()
    try:
        subprocess.run([str(BIN / "ffmpeg.exe"), "-y", "-v", "error", "-i", str(clip), "-c", "copy", "-video_track_timescale", "24000", str(film.folder / "other.mp4")], check=True)
        clip.write_bytes((film.folder / "other.mp4").read_bytes())
        made = edit.run(film)
        assert look(made)["frames"] == 42 + 48 + 36 + 24
        assert [int(np.argmax(frame(made, n)[360, 640])) for n in (12, 41, 42, 70, 105)] == [2, 2, 1, 1, 0]
        assert frame(made, 90).max() < 40, "the dip to black stays where it was"
    finally:
        clip.write_bytes(good)


def test_the_old_film_stays_when_the_new_one_fails(film):
    before, clip = film.film.read_bytes(), film.folder / "clips/draft/sh_2.mp4"
    good = clip.read_bytes()
    clip.write_bytes(b"broken")
    try:
        with pytest.raises(AppError):
            edit.run(film)
        assert film.film.read_bytes() == before
    finally:
        clip.write_bytes(good)
