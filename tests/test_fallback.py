"""Tier C: the skill's renderer, fed with the same shot as Blender."""
import json
import subprocess

import cv2
import numpy as np
import pytest

from animecreator import ROOT, jobs
from animecreator.animate import blender, fallback
from animecreator.art import mouth
from animecreator.errors import AppError
from animecreator.schema import CameraKey, Layer, Shot, ShotArt
from pictures import centre, landscape, load, save, sticker

RED, SKIN = (230, 30, 30), (240, 200, 170)
BIN = ROOT / "tools/ffmpeg/bin"
CAMERA = [CameraKey(t=0, x=520, y=300, w=900), CameraKey(t=0.45, x=700, y=380, w=640, roll=4, ease="linear")]


def art(folder, cast=None, depth=0.6) -> ShotArt:
    layers = [Layer(id="plate", png=save(folder / "plate.png", landscape(1200, 675)), depth=depth, box=(0, 0, 1200, 675))]
    if cast is None:
        cast = Layer(id="ball", png=save(folder / "ball.png", sticker(120, 120, RED)), depth=-0.2, box=(560, 300, 680, 420), role="cast")
    return ShotArt(width=1200, height=675, layers=[*layers, cast])


def shot(**options) -> Shot:
    return Shot(**{"id": "SH01", "seconds": 0.5, "camera": CAMERA, "params": {"cast": {"ball": {"breath": 0, "sway": 0}}}, **options})


def about(clip) -> dict:
    said = subprocess.run([str(BIN / "ffprobe.exe"), "-v", "error", "-count_frames", "-select_streams", "v", "-show_entries",
                           "stream=width,height,r_frame_rate,nb_read_frames,pix_fmt", "-of", "json", str(clip)], capture_output=True, text=True)
    return json.loads(said.stdout)["streams"][0]


def look(path) -> np.ndarray:
    """One frame, 960 wide. All places and limits below are measured at this size."""
    return cv2.resize(load(path), (960, 540), interpolation=cv2.INTER_AREA).astype(int)


def frames(clip, folder) -> list[np.ndarray]:
    folder.mkdir()
    subprocess.run([str(BIN / "ffmpeg.exe"), "-v", "error", "-i", str(clip), str(folder / "%05d.png")], check=True)
    return [look(path) for path in sorted(folder.glob("*.png"))]


def test_the_licence_travels_with_the_copied_code():
    vendor = ROOT / "src/animecreator/vendor/anime_director"
    assert "MIT" in (vendor / "LICENSE").read_text(encoding="utf-8") and (vendor / "NOTICE.md").exists()
    assert "vendor/anime_director" in (ROOT / "THIRD_PARTY.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("draft, size", [(True, (1280, 720)), (False, (1920, 1080))])
def test_clip_has_exact_frames_size_and_rate(tmp_path, draft, size):
    folder = tmp_path / "my [манга] 日本 100% #1 {a} test"
    save(folder / "tier-c-old" / "plate.png", landscape())                  # left behind by a run that was killed
    result = fallback.render(shot(seconds=7 / 24), art(folder), folder / "SH01.mp4", draft)
    assert sorted(path.name for path in folder.iterdir()) == ["SH01.mp4", "ball.png", "plate.png"], "its working files must be gone"
    seen = about(folder / "SH01.mp4")
    assert (seen["width"], seen["height"], seen["r_frame_rate"], int(seen["nb_read_frames"])) == (*size, "24/1", 7)
    assert seen["pix_fmt"] == "yuv420p"
    assert (result.frames, result.restarts) == (7, 0) and result.peak_mb > 50 and result.seconds_per_frame > 0


def test_mouth_and_eyes_follow_the_shot(tmp_path):
    face = np.dstack([np.full((300, 300, 3), SKIN, np.uint8), np.full((300, 300), 255, np.uint8)])
    cv2.ellipse(face, (150, 210), (40, 22), 0, 0, 360, (90, 20, 30, 255), -1, cv2.LINE_AA)
    cv2.circle(face, (150, 90), 22, (20, 20, 30, 255), -1, cv2.LINE_AA)
    who = Layer(id="who", png=save(tmp_path / "who.png", face), depth=0, box=(450, 200, 750, 500), role="cast")
    cast = {"who": {"breath": 0, "sway": 0, "mouth": [[0, "open"], [0.25, "closed"]], "blink": [1 / 6],
                    "points": {"mouth": {"x": 600, "y": 410, "w": 90, "h": 50, "drawn": "open"}, "eyes": [{"x": 600, "y": 290, "w": 50, "h": 50}]}}}
    camera = [CameraKey(x=600, y=337.5, w=1200)]
    fallback.render(shot(camera=camera, params={"cast": cast}), art(tmp_path, who, depth=0), tmp_path / "a.mp4", True)
    seen = frames(tmp_path / "a.mp4", tmp_path / "a")
    dark = [(np.array(picture)[..., :3].max(axis=2) < 150) for picture in seen]
    mouth, eye = [d[300:360, 440:520].sum() for d in dark], [d[205:260, 455:505].sum() for d in dark]
    assert mouth[0] > 1000 and mouth[8] < 0.35 * mouth[0]
    assert eye[0] > 600 and eye[5] < 0.35 * eye[0] and eye[11] > 0.95 * eye[0]


def test_a_mouth_that_was_drawn_closed_can_open(tmp_path):
    face = np.dstack([np.full((300, 300, 3), SKIN, np.uint8), np.full((300, 300), 255, np.uint8)])
    cv2.line(face, (115, 210), (185, 210), (40, 20, 30, 255), 4, cv2.LINE_AA)
    who = Layer(id="who", png=save(tmp_path / "who.png", face), depth=0, box=(450, 200, 750, 500), role="cast")
    cast = {"who": {"breath": 0, "sway": 0, "mouth": [[0, "closed"], [0.25, "open"]],
                    "points": {"mouth": {"x": 600, "y": 410, "w": 80, "h": 50, "drawn": "closed"}}}}
    fallback.render(shot(camera=[CameraKey(x=600, y=337.5, w=1200)], params={"cast": cast}), art(tmp_path, who, depth=0), tmp_path / "a.mp4", True)
    seen = frames(tmp_path / "a.mp4", tmp_path / "a")
    dark = [(picture[300:370, 440:520].max(axis=2) < 150).sum() for picture in seen]
    assert dark[9] > 4 * dark[0]


def test_a_problem_in_the_renderer_is_told(tmp_path):
    broken = art(tmp_path)
    (tmp_path / "ball.png").write_bytes(b"no picture")
    with pytest.raises(AppError) as error:
        fallback.render(shot(), broken, tmp_path / "a.mp4", True)
    assert error.value.code == "tier_c_failed" and "ball" in error.value.message
    assert not (tmp_path / "a.mp4").exists()


@pytest.mark.blender
def test_both_tiers_show_the_same_shot(tmp_path):
    """One description, two renderers: the same view, the same places, the same depth."""
    work, layers = shot(params={"cast": {"ball": {"breath": 0, "sway": 0, "move": [{"t": 0}, {"t": 0.45, "x": 60, "y": -40}]}}}), art(tmp_path)
    fallback.render(work, layers, tmp_path / "c.mp4", True)
    result = blender.render(blender.plan(work, layers, draft=True), tmp_path / "b")
    c = frames(tmp_path / "c.mp4", tmp_path / "c")
    assert len(c) == result.frames == 12
    for number in (0, 5, 11):
        b = look(tmp_path / "b" / f"{number + 1:05}.png")
        assert centre(b, RED) == pytest.approx(centre(c[number], RED), abs=1.0), number
        assert np.abs(b - c[number]).mean() < 5, number


@pytest.mark.blender
@pytest.mark.parametrize("effect", [{"type": "vignette", "alpha": 0.4}, {"type": "tint", "colour": "#1a1020", "alpha": 0.4}], ids=lambda effect: effect["type"])
def test_both_tiers_darken_a_picture_alike(tmp_path, effect):
    work = shot(camera=[CameraKey(x=600, y=337.5, w=1200)], params={"fx": [{"at": 0, "dur": 0.5, "fade": 0, **effect}]})
    grey = Layer(id="plate", png=save(tmp_path / "grey.png", np.full((675, 1200, 3), 150, np.uint8)), box=(0, 0, 1200, 675))
    b, c = (film(tier, tmp_path, work, ShotArt(width=1200, height=675, layers=[grey]))[6] for tier in "bc")
    for name, place in {"corner": np.s_[:60, :100], "side": np.s_[240:300, :60], "middle": np.s_[240:300, 450:510]}.items():
        assert c[place].mean() == pytest.approx(b[place].mean(), abs=8), name


@pytest.mark.parametrize("tier", ["c", pytest.param("b", marks=pytest.mark.blender)])
def test_a_near_layer_never_shows_where_the_art_ends(tmp_path, tier):
    """The strip is cut off by the right edge of the panel. The camera wants to go too far to the right."""
    strip = np.dstack([np.full((675, 100, 3), RED, np.uint8), np.full((675, 100), 255, np.uint8)])
    near = Layer(id="strip", png=save(tmp_path / "strip.png", strip), depth=-0.3, box=(1100, 0, 1200, 675), role="front")
    camera = [CameraKey(t=0, x=500, y=337, w=700), CameraKey(t=1 / 24, x=1100, y=337, w=700, ease="linear")]
    work = shot(seconds=2 / 24, camera=camera, params={"rest": {"x": 500, "y": 337, "w": 1000}})
    if tier == "c":
        fallback.render(work, art(tmp_path, near, depth=0), tmp_path / "a.mp4", True)
        seen = frames(tmp_path / "a.mp4", tmp_path / "a")[1]
    else:
        blender.render(blender.plan(work, art(tmp_path, near, depth=0), draft=True), tmp_path / "b")
        seen = look(tmp_path / "b/00002.png")
    red = (np.abs(seen - RED).max(axis=2) < 40).mean(axis=0) > 0.9
    assert red.any() and red[-4:-1].all(), "the strip must reach the edge of the picture"


@pytest.mark.parametrize("tier", ["c", pytest.param("b", marks=pytest.mark.blender)])
def test_a_closed_eye_is_its_upper_lash_line(tmp_path, tier):
    """The white of the eye goes away. The line of the upper lid keeps its thickness, as it does in drawn animation."""
    face = np.dstack([np.full((300, 300, 3), SKIN, np.uint8), np.full((300, 300), 255, np.uint8)])
    cv2.ellipse(face, (150, 150), (50, 40), 0, 0, 360, (255, 255, 255, 255), -1, cv2.LINE_AA)
    cv2.ellipse(face, (150, 150), (50, 40), 0, 0, 360, (20, 20, 30, 255), 9, cv2.LINE_AA)
    who = Layer(id="who", png=save(tmp_path / "who.png", face), depth=0, box=(450, 200, 750, 500), role="cast")
    cast = {"who": {"breath": 0, "sway": 0, "blink": [0], "points": {"eyes": [{"x": 600, "y": 350, "w": 110, "h": 90}]}}}
    work = shot(seconds=1 / 24, camera=[CameraKey(x=600, y=337.5, w=1200)], params={"cast": cast})
    if tier == "c":
        fallback.render(work, art(tmp_path, who, depth=0), tmp_path / "a.mp4", True)
        seen = frames(tmp_path / "a.mp4", tmp_path / "a")[0]
    else:
        blender.render(blender.plan(work, art(tmp_path, who, depth=0), draft=True), tmp_path / "b")
        seen = look(tmp_path / "b/00001.png")
    middle = seen[240:330, 470:490]
    dark, white = (middle.max(axis=2) < 130).sum(axis=0).mean(), (middle.min(axis=2) > 235).sum(axis=0).mean()
    assert 5 <= dark <= 12 and white <= 1.5, (dark, white)


@pytest.mark.parametrize("tier", ["c", pytest.param("b", marks=pytest.mark.blender)])
def test_nose_and_chin_stay_when_a_wide_open_mouth_closes(tmp_path, tier):
    """The chin of a laughing face is close under its mouth. Stretched, its line looked like a beard."""
    face = np.dstack([np.full((300, 300, 3), SKIN, np.uint8), np.full((300, 300), 255, np.uint8)])
    cv2.ellipse(face, (150, 150), (40, 40), 0, 0, 360, (40, 20, 90, 255), -1, cv2.LINE_AA)
    for y in (90, 216):                                 # nose and chin
        cv2.rectangle(face, (90, y), (210, y + 5), (20, 20, 30, 255), -1)
    who = Layer(id="who", png=save(tmp_path / "who.png", face), depth=0, box=(450, 200, 750, 500), role="cast")
    cast = {"who": {"breath": 0, "sway": 0, "mouth": [[0, "closed"]], "points": {"mouth": {"x": 600, "y": 350, "w": 80, "h": 80, "drawn": "open"}}}}
    work = shot(seconds=1 / 24, camera=[CameraKey(x=600, y=337.5, w=1200)], params={"cast": cast})
    if tier == "c":
        fallback.render(work, art(tmp_path, who, depth=0), tmp_path / "a.mp4", True)
        seen = frames(tmp_path / "a.mp4", tmp_path / "a")[0]
    else:
        blender.render(blender.plan(work, art(tmp_path, who, depth=0), draft=True), tmp_path / "b")
        seen = look(tmp_path / "b/00001.png")
    size = seen.shape[1] / 1200
    dark = (seen[:, round(595 * size):round(605 * size)].max(axis=2) < 150).mean(axis=1) > 0.5
    ends = np.flatnonzero(np.diff(np.r_[0, dark, 0].astype(int))).reshape(-1, 2) / size - 200         # rows of the face: nose, closed mouth, chin
    ends = ends[(ends[:, 0] > 5) & (ends[:, 1] < 295)]
    assert len(ends) == 3, ends
    nose, mouth, chin = ends
    assert np.abs(nose - (90, 96)).max() <= 5 and np.abs(chin - (216, 222)).max() <= 5 and mouth[1] - mouth[0] <= 14, ends


@pytest.mark.parametrize("tier", ["c", pytest.param("b", marks=pytest.mark.blender)])
def test_a_mouth_with_skin_under_it_closes_to_a_line(tmp_path, tier):
    """No step beside the mouth and nothing stretched: only the line of the lips is left."""
    face = np.dstack([np.full((300, 300, 3), SKIN, np.uint8), np.full((300, 300), 255, np.uint8)])
    cv2.ellipse(face, (150, 150), (50, 34), 20, 0, 360, (90, 40, 190, 255), -1, cv2.LINE_AA)
    cv2.ellipse(face, (150, 150), (50, 34), 20, 0, 360, (20, 20, 30, 255), 5, cv2.LINE_AA)
    found = mouth.take(face[..., :3], 150, 150, 96, 72)
    x0, y0, x1, y1 = found["box"]
    known = {"skin": str(save(tmp_path / "skin.png", found["skin"])), "lips": str(save(tmp_path / "lips.png", found["lips"])),
             "line": str(save(tmp_path / "line.png", found["line"])),
             "box": [x0 + 450, y0 + 200, x1 + 450, y1 + 200], "middle": [v + 200 for v in found["middle"]]}
    who = Layer(id="who", png=save(tmp_path / "who.png", face), depth=0, box=(450, 200, 750, 500), role="cast")
    cast = {"who": {"breath": 0, "sway": 0, "mouth": [[0, "open"], [1 / 24, "half"], [2 / 24, "closed"]], "cadence": 1,
                    "points": {"mouth": {"x": 600, "y": 350, "w": 96, "h": 72, "drawn": "open", **known}}}}
    work = shot(seconds=3 / 24, cadence=1, camera=[CameraKey(x=600, y=337.5, w=1200)], params={"cast": cast})
    if tier == "c":
        fallback.render(work, art(tmp_path, who, depth=0), tmp_path / "a.mp4", True)
        seen = frames(tmp_path / "a.mp4", tmp_path / "a")
    else:
        blender.render(blender.plan(work, art(tmp_path, who, depth=0), draft=True), tmp_path / "b")
        seen = [look(tmp_path / f"b/0000{n}.png") for n in (1, 2, 3)]
    size = seen[0].shape[1] / 1200
    inside = [np.abs(f[round(220 * size):round(480 * size), round(470 * size):round(730 * size)].astype(int) - SKIN).max(axis=2) > 40 for f in seen]
    high = [part.sum(axis=0).max() / size for part in inside]
    assert high[0] > 60 and 28 < high[1] < 52 and 2 <= high[2] <= 14, high
    ys, xs = np.nonzero(inside[2])
    assert (inside[2].any(axis=0)[xs.min():xs.max() + 1]).all(), "no dots"
    assert np.ptp(xs) / size > 60 and ys[xs > np.quantile(xs, 0.8)].mean() - ys[xs < np.quantile(xs, 0.2)].mean() > 8 * size, "a slanting line as wide as the mouth"


def test_a_small_lamp_does_not_light_the_whole_picture(tmp_path):
    """This renderer only knows a bloom over the whole frame, so a lamp counts by the part of the frame that it lights."""
    def film(name, r):
        fx = [{"type": "glow", "at": 0, "dur": 1, "x": x, "y": 340, "r": r, "strength": 0.6} for x in (300, 600, 900)] if r else []
        still = shot(seconds=1 / 24, camera=[CameraKey(x=600, y=337.5, w=1200)], params={"cast": {}, "fx": fx})
        fallback.render(still, art(tmp_path), tmp_path / f"{name}.mp4", True)
        return frames(tmp_path / f"{name}.mp4", tmp_path / name)[0]

    none, small, large = film("none", 0), film("small", 50), film("large", 600)
    little, much = (small - none).mean(), (large - none).mean()
    assert much > 5 and little < 0.1 * much, (little, much)


def test_a_clip_that_cannot_be_read_is_not_delivered(tmp_path, monkeypatch):
    broken, out = tmp_path / "broken.mp4", tmp_path / "a.mp4"
    broken.write_bytes(b"half a clip")
    out.write_bytes(b"the good clip of before")
    monkeypatch.setattr(jobs, "run_worker", lambda *_: {"clip": str(broken), "peak_mb": 1})
    with pytest.raises(AppError) as error:
        fallback.render(shot(), art(tmp_path), out, True)
    assert error.value.code == "tier_c_failed" and error.value.retry
    assert out.read_bytes() == b"the good clip of before"


def test_a_wide_picture_stays_sharp_in_a_close_view(tmp_path):
    """The renderer makes pictures smaller that are much wider than the film. In a close view that would blur the ink lines."""
    lines = np.full((900, 3200, 3), 235, np.uint8)
    lines[:, (np.arange(3200) // 3) % 2 == 0] = 30                           # ink lines, 3 pixels wide
    drawn = ShotArt(width=3200, height=900, layers=[Layer(id="plate", png=save(tmp_path / "plate.png", lines), box=(0, 0, 3200, 900))])
    fallback.render(shot(seconds=1 / 24, camera=[CameraKey(x=1600, y=450, w=800)], params={}), drawn, tmp_path / "a.mp4")
    subprocess.run([str(BIN / "ffmpeg.exe"), "-v", "error", "-i", str(tmp_path / "a.mp4"), str(tmp_path / "a.png")], check=True)
    row = load(tmp_path / "a.png")[500, 600:1300].astype(int).mean(axis=1)
    assert np.percentile(row, 90) - np.percentile(row, 10) > 190, "source: 205"


def film(tier, folder, work, drawn) -> list[np.ndarray]:
    if tier == "c":
        fallback.render(work, drawn, folder / "a.mp4", True)
        return frames(folder / "a.mp4", folder / "a")
    blender.render(blender.plan(work, drawn, draft=True), folder / "b")
    return [look(path) for path in sorted((folder / "b").glob("0*.png"))]


def solid(folder, name, box, depth, role) -> Layer:
    size = (box[3] - box[1], box[2] - box[0])
    return Layer(id=name, png=save(folder / f"{name}.png", np.dstack([np.full((*size, 3), RED, np.uint8), np.full(size, 255, np.uint8)])),
                 box=box, depth=depth, role=role)


both_tiers = pytest.mark.parametrize("tier", ["c", pytest.param("b", marks=pytest.mark.blender)])


@both_tiers
def test_pulling_out_never_shows_the_ends_of_a_near_strip(tmp_path, tier):
    """A near layer shrinks faster than the rest when the camera goes back. Here it runs from edge to edge of the panel."""
    ground = solid(tmp_path, "ground", (0, 575, 1200, 675), -0.3, "front")
    camera = [CameraKey(t=0, x=600, y=500, w=600), CameraKey(t=2 / 24, x=600, y=337, w=1200, ease="linear")]
    last = film(tier, tmp_path, shot(seconds=3 / 24, camera=camera, params={}), art(tmp_path, ground, depth=0))[-1]
    red = np.abs(last - RED).max(axis=2) < 60
    assert red[-8:].all(axis=0)[2:-2].all(), "the strip must reach both edges of the picture"


@both_tiers
def test_a_shake_does_not_lift_a_figure_off_the_edge_that_cuts_it(tmp_path, tier):
    man = solid(tmp_path, "man", (500, 200, 700, 675), 0.0, "cast")
    params = {"cast": {"man": {"breath": 0, "sway": 0}}, "fx": [{"type": "shake", "at": 0, "dur": 0.5, "power": 2}]}
    seen = film(tier, tmp_path, shot(camera=[CameraKey(x=600, y=337, w=1200)], params=params), art(tmp_path, man, depth=0))
    gaps = [539 - np.nonzero(np.abs(picture[:, 480] - RED).max(axis=1) < 60)[0].max() for picture in seen]
    assert len(seen) == 12 and max(gaps) <= 1, gaps
