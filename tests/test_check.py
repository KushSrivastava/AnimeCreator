"""The checks find what was broken on purpose, and a check that breaks itself is never a good one."""
import json
import shutil
import subprocess
from types import SimpleNamespace

import cv2
import numpy as np
import pytest
import yaml

from animecreator import check, edit, files, images, listen
from animecreator.animate.clips import BIN
from animecreator.schema import Planned
from animecreator.sound import mix, voice

SAY = {"l_1": "Swamp dragons are famous for their docile nature.", "l_2": "Pepper, wait for me at the old bridge!"}
AT = {"l_1": 0.25, "l_2": 3.25}


# ---- what is heard

LINES = [{"id": id, "start": at, "end": at + 2.4, "say": SAY[id]} for id, at in AT.items()]


def heard(*said, language="en"):
    """What Whisper would answer: words spread over the time of each line."""
    found = []
    for line, text in zip(LINES, said):
        parts = text.split()
        found += [[f" {word}", line["start"] + 2.4 * i / len(parts), line["start"] + 2.4 * (i + 1) / len(parts)] for i, word in enumerate(parts)]
    return [{"start": 0.1, "end": 6.0, "language": language, "sure": 0.95, "words": found}]


def test_good_voices_pass():
    report = listen.judge(LINES, heard("Swamp dragons are famous for their docile nature.", "pepper wait for me at the old bridge"))
    assert report.language == "en" and report.wer == 0 and not report.failed_lines


def test_a_missing_line_is_found():
    report = listen.judge(LINES, heard("swamp dragons are famous for their docile nature", ""), silent={"l_2"})
    assert [line["id"] for line in report.bad] == ["l_2"] and report.bad[0]["why"] == "silent"


def test_swapped_lines_are_found():
    assert {line["id"] for line in listen.judge(LINES, heard(SAY["l_2"], SAY["l_1"])).bad} == {"l_1", "l_2"}


def test_a_japanese_line_is_found():
    again = [{"start": 3.2, "end": 5.75, "language": "ja", "sure": 0.97, "words": [["ペッパー", 3.3, 4.0], ["待って", 4.1, 5.0]]}]
    report = listen.judge(LINES, heard(SAY["l_1"], "Peppa mate"), again)
    assert [(line["id"], line["why"]) for line in report.bad] == [("l_2", "not English (ja)")]


def test_a_film_in_another_language_is_found():
    report = listen.judge(LINES, heard("स्वागत है", "रुको", language="hi"))
    assert report.language == "hi" and len(report.bad) == 2


def test_one_wrong_word_is_listed_but_does_not_stop_the_film():
    report = listen.judge(LINES, heard("Swamp dragons are famous for their docile nature", "Peppa wait for me at the old bridge"))
    assert not report.bad and [line["id"] for line in report.failed_lines] == ["l_2"] and report.wer == pytest.approx(1 / 16)


def test_a_line_with_many_wrong_words_is_not_good():
    report = listen.judge(LINES, heard("Swamp dragons are famous for their docile nature", "Pepper wave from me at an old bridge"))
    assert [line["id"] for line in report.bad] == ["l_2"]


@pytest.mark.parametrize("written, said, good", [("Yes.", "no", False), ("Ok.", "Okay", True), ("Cayenne!", "Kayen", True), ("Hmm... For the Lightning Dragon...", "Hum, for the lightning dragon", True)])
def test_short_lines_are_judged_by_their_sound(written, said, good):
    line = [{"id": "l_1", "start": 0.0, "end": 1.0, "say": written}]
    words = [[f" {word}", i / 10, i / 10 + 0.1] for i, word in enumerate(said.split())]
    assert (listen.judge(line, [{"start": 0.0, "end": 1.2, "language": "en", "sure": 0.9, "words": words}]).bad == []) == good


@pytest.mark.parametrize("written, said, good", [("Haah...", "Hi", True), ("Yaah!", "Yeah", True), ("And hunt monsters,", "hunt monsters my", True), ("Let me go!", "Better not so", False), ("Run away!", "I like", False)])
def test_a_breath_is_no_word_and_a_neighbour_is_no_fault(written, said, good):
    """Nobody can spell a gasp. And a word at the edge of a short line may be counted for the line beside it."""
    test_short_lines_are_judged_by_their_sound(written, said, good)


def test_the_better_hearing_of_one_word_is_the_one_that_sounds_like_it():
    line = [{"id": "l_1", "start": 0.0, "end": 0.5, "say": "And..."}]
    first, second = ([{"start": 0.0, "end": 0.5, "language": "en", "sure": 0.9, "words": [[w, 0.1, 0.2] for w in said.split()]}] for said in ("your", "End it"))
    assert listen.judge(line, first).bad and not listen.judge(line, first, second).bad


def test_a_breath_that_is_not_there_is_found():
    line = [{"id": "l_1", "start": 0.0, "end": 0.5, "say": "Haah..."}]
    assert [found["why"] for found in listen.judge(line, [], silent={"l_1"}).bad] == ["silent"]


def test_a_part_that_may_be_another_language_is_not_called_good(monkeypatch, tmp_path):
    report = listen.ListenReport("de", 0.0, [], [{"start": 0.0, "end": 5.0, "language": "de", "sure": 0.55}])
    monkeypatch.setattr(check, "spoken", lambda project: LINES)
    monkeypatch.setattr(check.stages, "effective", lambda project, name: {"lines": []})
    monkeypatch.setattr(check.listen, "run", lambda wav, lines: report)
    found = check._voices(SimpleNamespace(folder=tmp_path), {})
    assert found.status == "unchecked" and "de" in found.problems[0]


def test_a_line_that_was_heard_better_alone_counts_so():
    again = [{"start": 3.2, "end": 5.75, "language": "en", "sure": 0.9, "words": [[w, 3.3, 3.4] for w in SAY["l_2"].split()]}]
    assert not listen.judge(LINES, heard(SAY["l_1"], "Peppa wait")).bad == [] and not listen.judge(LINES, heard(SAY["l_1"], "Peppa wait"), again).failed_lines


def test_pieces_are_short_enough_and_cut_no_line():
    lines = [{"id": str(i), "start": 5.0 * i, "end": 5.0 * i + 4} for i in range(20)]
    pieces = listen.parts(lines)
    assert all(b - a <= 29 for a, b in pieces) and all(any(a <= line["start"] and line["end"] <= b for a, b in pieces) for line in lines)


# ---- a small film

def clip(path, seconds, look="testsrc2=s=1280x720:r=24"):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(BIN / "ffmpeg.exe"), "-y", "-v", "error", "-f", "lavfi", "-i", look, "-frames:v", str(round(seconds * 24)), "-vf", "format=yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20", str(path)], check=True)


def drawing():
    """A page that is one panel: a pattern, a balloon with letters, and a dark figure."""
    rng = np.random.default_rng(4)
    page = cv2.resize(rng.integers(60, 200, (40, 64, 3), dtype=np.uint8), (1920, 1080), interpolation=cv2.INTER_CUBIC)
    clean = page.copy()
    cv2.ellipse(page, (500, 250), (300, 130), 0, 0, 360, (255, 255, 255), -1)
    cv2.putText(page, "SWAMP DRAGONS", (290, 270), cv2.FONT_HERSHEY_SIMPLEX, 1.8, (0, 0, 0), 5, cv2.LINE_AA)
    changed = np.zeros((1080, 1920), np.uint8)
    cv2.ellipse(changed, (500, 250), (306, 136), 0, 0, 360, 255, -1)
    figure = np.zeros((1080, 1920), np.uint8)
    cv2.circle(figure, (1300, 640), 200, 255, -1)
    for picture in (page, clean):
        picture[figure > 0] = (40, 30, 90)
    return page, clean, changed, figure


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    folder = tmp_path_factory.mktemp("film")
    page, clean, changed, figure = drawing()
    images.write(folder / "pages/p.png", page)
    art, alpha = folder / "art/n_1", cv2.GaussianBlur(figure, (0, 0), 1)
    place = {"id": "n_1", "page": "p", "bbox": [0, 0, 1920, 1080], "order": 0}
    from animecreator.art import canvas
    from animecreator.schema import PanelNote
    x0, y0, x1, y1 = canvas.of(place, PanelNote(id="n_1")).crop
    inside = (slice(y0, y1), slice(x0, x1))
    images.write(art / "plate.png", clean[inside])
    images.write(art / "changed.png", changed[inside])
    images.write(art / "pepper.png", np.dstack([clean, alpha])[inside])
    size = (x1 - x0, y1 - y0)
    files.write_json(art / "layers.json", {"width": size[0], "height": size[1], "layers": [{"id": name, "png": f"{name}.png", "depth": 0, "box": [0, 0, *size], "role": role} for name, role in (("plate", "plate"), ("pepper", "cast"))]})
    shots = [Planned(id=f"sh_{n}", number=n, panels=["n_1"], beats=["b_1"], function="f", start="s", action="a", end="e", size="wide", seconds=3.0,
                     camera=[{"x": 950 if n % 2 else 1100, "y": 530, "w": 1880 if n % 2 else 1400}], art_size=size, lines=[{"id": f"l_{n}", "at": 0.25}] if n < 3 else []).model_dump(mode="json") for n in (1, 2, 3)]
    files.write_text(folder / "shots.yaml", yaml.safe_dump({"shots": shots}))
    files.write_json(folder / "read.json", {"pages": [{"id": "p", "file": "pages/p.png"}], "panels": [place], "texts": [{"id": "t_1", "panel": "n_1", "kind": "speech", "bbox": [280, 205, 720, 290], "source_text": "SWAMP DRAGONS", "source_lang": "en"}]})
    files.write_json(folder / "reading.json", {"problems": ["The reader could not be reached."], "panels": [{"id": "n_1"}], "texts": [{"id": "t_1", "kind": "speech", "english": ""}]})
    files.write_json(folder / "script.json", {"beats": [{"id": "b_1"}], "lines": [{"id": id, "text_en": text, "speaker": "pepper", "emotion": "neutral", "cut": False} for id, text in SAY.items()]})
    t = np.arange(round(48000 * 2.4)) / 48000
    for id, f in (("l_1", 160), ("l_2", 210)):
        voice.write(folder / f"audio/voice/{id}.wav", (0.14 * np.sin(2 * np.pi * f * t) * (0.75 + 0.25 * np.sin(2 * np.pi * 4 * t))).astype(np.float32))
    files.write_json(folder / "voice.json", {"lines": [{"id": id, "wav": f"audio/voice/{id}.wav", "seconds": 2.4, "say": text, "mouth": [[0, "open"], [2.4, "closed"]]} for id, text in SAY.items()]})
    for n in (1, 2, 3):
        clip(folder / f"clips/draft/sh_{n}.mp4", 3.0)
    settings = {"title": "Test", "end_card": 1.0, "subtitles": "burn", "draft": True, "rights": "own", "credit": "", "music": True}
    project = SimpleNamespace(folder=folder, settings=settings, read=lambda name: files.read_json(folder / f"{name}.json"))
    mix.run(project)
    edit.run(project)
    return project


@pytest.fixture(autouse=True)
def good_ears(monkeypatch):
    """The model itself is tested below. Here it hears what is written."""
    monkeypatch.setattr(listen, "hear", lambda wav, pieces: heard(*SAY.values()))


def result(project, name):
    seen = {"film": project.folder / project.read("edit")["film"]}
    if name in check.PICTURE:
        seen |= check._look(seen["film"])
    return check.CHECKS[name](project, seen)


def test_a_good_film_is_good(film):
    report = check.run(film)
    assert report.good, [(finding.name, finding.problems) for finding in report.checks if finding.status != "ok"]
    assert "The reader could not be reached." in report.notes
    assert check.check(film) == [] and images.read(film.folder / "out/contact.jpg").shape[1] > 1000


def test_a_shot_that_is_not_the_comics_drawing_is_named(film):
    """The art check looks at the prepared drawings. It can not see that a scene of its own shows something else."""
    assert not [note for note in check._notes(film, {}) if "scene of its own" in note]
    files.write_json(film.folder / "edits/shots.json", {"shots": {"sh_2": {"template": "scenes/leap.py"}}})
    try:
        assert [note for note in check._notes(film, {}) if "scene of its own" in note] == ["shot 2 (sh_2) is a scene of its own, scenes/leap.py. It does not show the comic's drawing, and the art check says nothing about it."]
    finally:
        (film.folder / "edits/shots.json").unlink()


def test_a_black_and_a_frozen_shot_are_found(film, tmp_path):
    """Both faults in one film, because making a film takes the longest. Then the good film is put back."""
    shutil.copytree(film.folder, tmp_path / "good")
    try:
        clip(film.folder / "clips/draft/sh_1.mp4", 3.0, "color=orange:s=1280x720:r=24")
        clip(film.folder / "clips/draft/sh_3.mp4", 3.0, "color=black:s=1280x720:r=24")
        edit.run(film)
        seen = {"film": film.folder / film.read("edit")["film"]}
        seen |= check._look(seen["film"])
        black, frozen = check.CHECKS["black"](film, seen), check.CHECKS["frozen"](film, seen)
        assert black.status == "failed" and black.shots == ["sh_3"]
        assert frozen.status == "failed" and "sh_1" in frozen.shots and "sh_2" not in frozen.shots
    finally:
        shutil.copytree(tmp_path / "good", film.folder, dirs_exist_ok=True)


def test_a_late_subtitle_is_found(film):
    path = (film.folder / film.read("edit")["film"]).with_suffix(".srt")
    good = path.read_text(encoding="utf-8")
    try:
        files.write_text(path, good.replace("00:00:03,250", "00:00:03,550"))
        found = result(film, "subtitles")
        assert found.status == "failed" and "l_2" in found.problems[0] and "300 ms" in found.problems[0]
    finally:
        files.write_text(path, good)


def test_a_halo_is_found(film):
    path = film.folder / "art/n_1/pepper.png"
    good = path.read_bytes()
    layer = images.read(path, cv2.IMREAD_UNCHANGED)
    edge = (layer[..., 3] > 100) & (cv2.erode(layer[..., 3], images.disc(3)) < 250)
    layer[edge, :3] = 255
    try:
        images.write(path, layer)
        found = result(film, "art")
        assert found.status == "failed" and "edge" in " ".join(found.problems) and found.shots == ["sh_1", "sh_2", "sh_3"]
    finally:
        path.write_bytes(good)


@pytest.mark.parametrize("part", [slice(None), slice(600, 720)])
def test_leftover_lettering_is_found(film, part):
    """All of it, and also when only the last letters were forgotten."""
    path, page = film.folder / "art/n_1/plate.png", images.read(film.folder / "pages/p.png")
    good, plate = path.read_bytes(), images.read(path)
    off = (page.shape[1] - plate.shape[1]) // 2
    whole = page[off:off + plate.shape[0], off:off + plate.shape[1]]
    plate[200:300, part] = whole[200:300, part]
    try:
        images.write(path, plate)
        found = result(film, "lettering")
        assert found.status == "failed" and "SWAMP" in found.problems[0]
        files.write_json(film.folder / "edits/reading.json", {"texts": {"t_1": {"keep": True}}})
        assert result(film, "lettering").status == "ok", "words on a screen are meant to stay"
    finally:
        path.write_bytes(good)
        (film.folder / "edits/reading.json").unlink(missing_ok=True)


@pytest.mark.parametrize("box", [(-90, 20, -10, 60), (20, -90, 60, -10), (210, 20, 260, 60), (20, 130, 60, 160)])
def test_lettering_outside_its_picture_leaves_nothing_behind(box):
    picture = np.random.default_rng(1).integers(0, 255, (120, 200, 3)).astype(np.float32)
    assert check.leftover(picture, picture, box) == 0
    assert check.leftover(picture, picture, (20, 20, 120, 90)) > 0.9


def test_a_check_that_breaks_is_not_ok(film, monkeypatch):
    def broken(*_):
        raise RuntimeError("no ears")
    monkeypatch.setattr(listen, "hear", broken)
    report = check.run(film)
    found = next(finding for finding in report.checks if finding.name == "voices")
    assert found.status == "unchecked" and "no ears" in found.problems[0] and not report.good
    assert check.check(film) is None, "the step ends as unchecked"


# ---- the real model

SPEAK = """
import json, sys
import numpy as np, soundfile
from kokoro_onnx import Kokoro
job = json.load(open(sys.argv[1], encoding="utf-8"))
kokoro, sound, rate = Kokoro(job["model"], job["styles"]), [], 24000
for text, voice, lang in job["say"]:
    samples, rate = kokoro.create(text, voice=voice, speed=1.0, lang=lang)
    sound += [samples, np.zeros(rate // 2, np.float32)]
    print(len(samples) / rate)
soundfile.write(job["out"], np.concatenate(sound), rate)
"""


@pytest.mark.models
def test_the_model_hears_english_and_hindi(tmp_path, monkeypatch):
    monkeypatch.undo()
    from animecreator import models
    say = [[SAY["l_1"], "af_bella", "en-us"], ["आज मौसम बहुत अच्छा है और हम बाज़ार जा रहे हैं।", "hf_alpha", "hi"], [SAY["l_2"], "bf_emma", "en-gb"]]
    (tmp_path / "speak.py").write_text(SPEAK, encoding="utf-8")
    (tmp_path / "job.json").write_text(json.dumps({"model": str(models.path("voice")), "styles": str(models.path("voice_styles")), "say": say, "out": str(tmp_path / "all.wav")}), encoding="utf-8")
    done = subprocess.run([str(voice.PYTHON), str(tmp_path / "speak.py"), str(tmp_path / "job.json")], capture_output=True, encoding="utf-8", check=True)
    lines, at = [], 0.0
    for number, long in enumerate(map(float, done.stdout.split())):
        lines.append({"id": f"l_{number}", "start": at, "end": at + long, "say": ["Swamp dragons are famous for their docile nature.", "The weather is very nice today.", SAY["l_2"]][number]})
        at += long + 0.5
    report = listen.run(tmp_path / "all.wav", lines)
    assert [(line["id"], line["why"]) for line in report.bad] == [("l_1", "not English (hi)")]
    alone = listen.hear(tmp_path / "all.wav", [[lines[1]["start"], lines[1]["end"]]])
    assert alone[0]["language"] == "hi"
