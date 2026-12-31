"""Characters breathe, turn, blink and talk, on held drawings, and nothing else in the picture moves."""
import cv2
import numpy as np
import pytest

from animecreator.animate import blender
from animecreator.schema import CameraKey, Layer
from pictures import H, W, centre, frame, job, landscape, plate, save

pytestmark = pytest.mark.blender
BOX = (90, 20, 230, 180)
SKIN, INK, GREEN = (240, 205, 180), (30, 25, 35), (40, 170, 70)


def person(folder) -> Layer:
    """140 x 160: head around (70, 45), neck at 78, open mouth at (70, 62), eyes at (55, 33) and (85, 33)."""
    art = np.zeros((160, 140, 4), np.uint8)
    cv2.fillPoly(art, [np.array([(30, 160), (45, 82), (95, 82), (110, 160)])], (70, 110, 180, 255), cv2.LINE_AA)
    cv2.ellipse(art, (70, 45), (34, 40), 0, 0, 360, (*SKIN, 255), -1, cv2.LINE_AA)
    for x in (55, 85):
        cv2.ellipse(art, (x, 33), (7, 9), 0, 0, 360, (*INK, 255), -1, cv2.LINE_AA)
    cv2.ellipse(art, (70, 64), (10, 8), 0, 0, 360, (150, 30, 40, 255), -1, cv2.LINE_AA)
    return Layer(id="girl", png=save(folder / "girl.png", art), role="cast", box=BOX)


POINTS = {"head": [160, 60], "neck": [160, 98], "chest": [160, 130],
          "mouth": {"x": 160, "y": 84, "w": 22, "h": 18, "drawn": "open"},
          "eyes": [{"x": 145, "y": 53, "w": 16, "h": 20}, {"x": 175, "y": 53, "w": 16, "h": 20}]}


def scene(folder, cast, frames, camera=None, ground=None, **options):
    back = plate(folder, landscape(seed=5) if ground is None else np.full((H, W, 3), ground, np.uint8), depth=0.5)
    return job([back, person(folder)], camera, frames=frames, params={"cast": {"girl": cast}}, **options)


def changed(a, b, limit=6):
    return np.abs(a - b).max(axis=2) > limit


@pytest.mark.parametrize("cadence", [2, 3])
def test_poses_are_held_while_the_camera_moves_on_every_frame(tmp_path, cadence):
    frames = 2 * cadence + 1
    still = scene(tmp_path / "a", {"breath": 4, "points": POINTS}, frames, cadence=cadence)
    blender.render(still, tmp_path / "still")
    new = [changed(frame(tmp_path / "still", n), frame(tmp_path / "still", n + 1), 2).any() for n in range(1, frames)]
    assert new == [n % cadence == 0 for n in range(1, frames)]
    pan = [CameraKey(t=0, x=130, y=90, w=250), CameraKey(t=0.5, x=190, y=90, w=250, ease="linear")]
    blender.render(scene(tmp_path / "b", {"breath": 4, "points": POINTS}, 4, pan, cadence=cadence), tmp_path / "pan")
    assert all(changed(frame(tmp_path / "pan", n), frame(tmp_path / "pan", n + 1)).any() for n in range(1, 4))


def test_without_any_points_the_character_still_lives_and_the_rest_stands_still(tmp_path):
    blender.render(scene(tmp_path, {}, 25), tmp_path / "out")
    first, later = frame(tmp_path / "out", 1), frame(tmp_path / "out", 25)
    moved = changed(first, later, 2)
    x0, y0, x1, y1 = BOX
    assert moved[y0:y1, x0:x1].any()
    moved[y0 - 5:y1 + 5, x0 - 5:x1 + 5] = False
    assert not moved.any()


def test_mouth_and_eyes(tmp_path):
    cast = {"points": POINTS, "breath": 0, "sway": 0, "blink": [0.5], "mouth": [[0, "open"], [0.25, "closed"], [0.4, "open"]]}
    blender.render(scene(tmp_path, cast, 17), tmp_path / "out")
    opened, closed, blink = (frame(tmp_path / "out", n) for n in (1, 8, 14))
    red = lambda picture: (np.abs(picture - (150, 30, 40)).max(axis=2) < 40).sum()  # noqa: E731
    assert red(closed) < 0.4 * red(opened)
    dark = lambda picture: (picture[44:68, 135:185].max(axis=2) < 60).sum()  # noqa: E731
    assert dark(blink) < 0.5 * dark(opened) and dark(closed) == dark(opened)
    away = changed(opened, closed)
    away[65:104, 135:185] = False
    assert not away.any(), "only the mouth area changes when the mouth closes"


def test_a_mouth_drawn_closed_can_open(tmp_path):
    points = {**POINTS, "mouth": {"x": 160, "y": 90, "w": 22, "h": 10, "drawn": "closed", "inside": "#701020"}}
    cast = {"points": points, "breath": 0, "sway": 0, "mouth": [[0, "closed"], [0.25, "open"]]}
    blender.render(scene(tmp_path, cast, 9), tmp_path / "out")
    closed, opened = frame(tmp_path / "out", 1), frame(tmp_path / "out", 9)
    inside = (np.abs(opened - (0x70, 0x10, 0x20)).max(axis=2) < 40) & (np.abs(closed - opened).max(axis=2) > 20)
    assert inside.sum() > 40


def test_a_head_never_turns_further_than_eight_degrees(tmp_path):
    marks = []
    for name, roll in (("rest", 0), ("eight", 8), ("thirty", 30)):
        cast = {"points": POINTS, "breath": 0, "sway": 0, "head": [{"t": 0, "roll": roll, "turn": 0, "nod": 0}]}
        blender.render(scene(tmp_path / name, cast, 1), tmp_path / name / "out")
        marks.append(frame(tmp_path / name / "out", 1))
    rest, eight, thirty = marks
    assert changed(rest, eight).any() and np.abs(eight - thirty).max() <= 1
    assert not changed(rest, eight)[140:].any(), "the body below the neck stays"


def test_moves_follow_their_keys_and_a_smear_stretches_them(tmp_path):
    go = [{"t": 0, "x": -60, "y": 0}, {"t": 0.25, "x": -60, "y": 0}, {"t": 0.375, "x": 60, "y": 0, "ease": "linear"}]
    widths = []
    for name, fx in (("plain", []), ("smear", [{"type": "smear", "layer": "girl", "at": 0.25, "dur": 0.2, "lag": 0.06}])):
        work = scene(tmp_path / name, {"breath": 0, "sway": 0, "move": go, "cadence": 1}, 12, ground=(90, 120, 150))
        work.params["fx"] = fx
        blender.render(work, tmp_path / name / "out")
        first, middle, last = (frame(tmp_path / name / "out", n) for n in (1, 8, 12))
        assert centre(last, SKIN, 25)[0] - centre(first, SKIN, 25)[0] == pytest.approx(120, abs=2)
        seen = np.nonzero((np.abs(middle - SKIN).max(axis=2) < 25).any(axis=0))[0]
        widths.append(np.ptp(seen))
    assert widths[1] > widths[0] + 8


def test_flames_move_only_inside_their_mask_and_the_rim_stays_covered(tmp_path):
    mask = np.zeros((H, W, 3), np.uint8)
    cv2.circle(mask, (220, 110), 45, (255, 255, 255), -1)
    back = plate(tmp_path, np.maximum(landscape(seed=5), 100))
    flow = [{"amp": 8, "scale": 40, "speed": 1.5, "mask": str(save(tmp_path / "mask.png", mask))}]
    work = job([back], [CameraKey(x=160, y=90, w=316)], frames=9, params={
        "cast": {"plate": {"flow": flow, "breath": 0, "sway": 0, "grid": 80}}, "fx": [{"type": "shake", "at": 0.25, "dur": 0.2, "power": 3}]})
    blender.render(work, tmp_path / "out")
    first, later = frame(tmp_path / "out", 1), frame(tmp_path / "out", 5)
    moved = changed(first, later)
    assert moved[80:140, 190:250].mean() > 0.2
    assert not moved[:, :150].any()
    assert frame(tmp_path / "out", 7).min() > 40, "the shaken picture shows no empty rim"
