"""The camera moves through the panel, and the art stays the art."""
import json

import cv2
import numpy as np
import pytest

from animecreator.animate import blender
from animecreator.art import layers
from animecreator.errors import AppError
from animecreator.schema import CameraKey, Layer
from pictures import H, W, centre, frame, job, landscape, load, plate, save, sticker

pytestmark = pytest.mark.blender
RED, BLUE = (230, 40, 40), (40, 60, 230)


def marked(folder, name, colour, depth, at) -> Layer:
    x, y = at
    return Layer(id=name, png=save(folder / f"{name}.png", sticker(40, 40, colour)), depth=depth, role="cast",
                 box=(x - 20, y - 20, x + 20, y + 20))


def test_near_moves_more_than_far(tmp_path):
    grey = np.full((H * 2, W * 2, 3), 200, np.uint8)
    camera = [CameraKey(t=0, x=300, y=180, w=320), CameraKey(t=1 / 24, x=340, y=180, w=320, ease="linear")]
    work = job([plate(tmp_path, grey, depth=1.0), marked(tmp_path, "far", BLUE, 0.7, (340, 130)), marked(tmp_path, "near", RED, 0.0, (340, 220))],
               camera, frames=2, art=(W * 2, H * 2))
    blender.render(work, tmp_path / "out")
    a, b = frame(tmp_path / "out", 1), frame(tmp_path / "out", 2)
    near, far = (abs(centre(a, c)[0] - centre(b, c)[0]) for c in (RED, BLUE))
    assert near == pytest.approx(40, abs=1.5)
    assert near >= 1.5 * far > 5


@pytest.mark.parametrize("template", ["parallax", "depth_plate"])
def test_no_empty_edge_even_when_the_camera_asks_for_too_much(tmp_path, template):
    camera = [CameraKey(t=0, x=0, y=0, w=400), CameraKey(t=0.5, x=320, y=180, w=200, roll=4), CameraKey(t=1, x=320, y=0, w=320, roll=-3)]
    ramp = np.repeat(np.linspace(0, 255, W, dtype=np.uint8)[None, :, None], H, 0).repeat(3, 2)
    params = {"depth_map": {"layer": "plate", "png": str(save(tmp_path / "depth.png", ramp)), "near": -0.15, "far": 0.6}}
    light = np.maximum(landscape(), 120)
    blender.render(job([plate(tmp_path, light, depth=0.5)], camera, frames=25, template=template, params=params), tmp_path / "out")
    for number in (1, 7, 13, 19, 25):
        assert frame(tmp_path / "out", number).min() > 50, f"frame {number} shows an empty part"


def test_a_very_near_part_of_a_depth_map_limits_the_camera(tmp_path):
    camera = [CameraKey(t=0, x=70, y=90, w=133), CameraKey(t=2 / 24, x=253, y=90, w=133, ease="linear")]
    white = save(tmp_path / "depth.png", np.full((H, W, 3), 255, np.uint8))
    params = {"depth_map": {"layer": "plate", "png": str(white), "near": -0.4, "far": 0.5}}
    work = job([plate(tmp_path, np.maximum(landscape(), 120))], camera, frames=3, template="depth_plate", params=params)
    blender.render(work, tmp_path / "out")
    assert min(frame(tmp_path / "out", number).min() for number in (1, 2, 3)) > 50


@pytest.mark.parametrize("template", ["parallax", "depth_plate"])
def test_at_rest_the_frame_is_the_source(tmp_path, template):
    ramp = cv2.GaussianBlur(np.random.default_rng(3).integers(0, 255, (H, W, 3), np.uint8), (0, 0), 12)
    ramp = cv2.normalize(ramp, None, 0, 255, cv2.NORM_MINMAX)
    params = {"depth_map": {"layer": "plate", "png": str(save(tmp_path / "depth.png", ramp)), "near": -0.1, "far": 0.4}}
    source = landscape()
    cat = marked(tmp_path, "cat", RED, 0.0, (100, 90))
    blender.render(job([plate(tmp_path, source, depth=0.5), cat], template=template, params=params, samples=4), tmp_path / "out")
    want = source.astype(float)
    sticker_, alpha = load(cat.png).astype(float), sticker(40, 40, RED)[..., 3:] / 255
    want[70:110, 80:120] = sticker_ * alpha + want[70:110, 80:120] * (1 - alpha)
    off = np.abs(frame(tmp_path / "out", 1) - want).max(axis=2)
    assert np.percentile(off, 99) <= 2 and off.mean() <= 1, f"99% within {np.percentile(off, 99):.1f}, mean {off.mean():.2f}"


def test_rest_can_be_anywhere_in_the_shot(tmp_path):
    """The layers fit together where the art was drawn, also when the camera starts somewhere else."""
    source = landscape(W * 2, H * 2)
    camera = [CameraKey(t=0, x=170, y=180, w=320), CameraKey(t=1 / 24, x=320, y=180, w=320, ease="linear")]
    cat = marked(tmp_path, "cat", RED, -0.2, (400, 200))
    work = job([plate(tmp_path, source, depth=1.0), cat], camera, frames=2, art=(W * 2, H * 2), params={"rest": {"x": 320, "y": 180, "w": 320}})
    blender.render(work, tmp_path / "out")
    assert centre(frame(tmp_path / "out", 2), RED)[0] == pytest.approx(400 - 160, abs=1)
    seen, want = frame(tmp_path / "out", 2), source[90:270, 160:480].astype(int)
    off = np.abs(seen - want).max(axis=2)
    off[85:135, 215:265] = 0
    assert np.percentile(off, 99) <= 2


@pytest.mark.parametrize("plate_colour, cut_colour", [((250, 250, 250), (30, 90, 40)), ((15, 15, 20), (240, 220, 200))])
def test_cut_outs_have_no_light_or_dark_ring(tmp_path, plate_colour, cut_colour):
    """Every edge pixel must lie between the two colours it mixes."""
    back = np.full((H, W, 3), plate_colour, np.uint8)
    cat = Layer(id="cat", png=save(tmp_path / "cat.png", sticker(120, 120, cut_colour, soft=1.5)), role="cast", box=(100, 30, 220, 150))
    camera = [CameraKey(x=161.3, y=90.4, w=290)]
    blender.render(job([plate(tmp_path, back, depth=0.4), cat], camera, samples=4), tmp_path / "out")
    seen = frame(tmp_path / "out", 1)
    low, high = np.minimum(plate_colour, cut_colour) - 3, np.maximum(plate_colour, cut_colour) + 3
    assert ((seen >= low) & (seen <= high)).all()


def test_layers_load(tmp_path):
    save(tmp_path / "a.png", landscape())
    entry = {"id": "a", "png": "a.png", "depth": 0.5, "box": [0, 0, W, H], "role": "plate"}
    (tmp_path / "layers.json").write_text(json.dumps({"width": W, "height": H, "layers": [entry]}), encoding="utf-8")
    art = layers.load(tmp_path)
    assert art.layers[0].png == tmp_path / "a.png" and art.layers[0].depth == 0.5
    (tmp_path / "a.png").unlink()
    with pytest.raises(AppError) as error:
        layers.load(tmp_path)
    assert error.value.code == "art_missing" and "a.png" in error.value.message
