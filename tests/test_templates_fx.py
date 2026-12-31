"""Effects start and end on their frame, repeat exactly, and never flash too fast."""
import numpy as np
import pytest
from pydantic import ValidationError

from animecreator.animate import blender
from animecreator.schema import CameraKey, Layer, Shot
from pictures import H, W, frame, job, landscape, plate, save, sticker

EFFECTS = [
    {"type": "speed_lines", "x": 160, "y": 90}, {"type": "speed_lines", "angle": 20}, {"type": "impact", "x": 160, "y": 90},
    {"type": "flash"}, {"type": "shake", "power": 1.5}, {"type": "rain"},
    {"type": "snow"}, {"type": "embers"}, {"type": "dust"}, {"type": "smoke", "x": 60, "y": 120},
    {"type": "glow", "x": 160, "y": 90, "r": 60}, {"type": "light_rays", "x": 60, "y": 0, "angle": 60}, {"type": "tint", "colour": "#203060"},
    {"type": "vignette"},
]
SLOT, ON = 12, 5                    # every effect gets 12 frames and is on for the first 5


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    """All effects one after another in a single film, so Blender starts only once."""
    folder = tmp_path_factory.mktemp("fx")
    cat = Layer(id="cat", png=save(folder / "cat.png", sticker(70, 90, (240, 240, 235))), role="cast", box=(125, 60, 195, 150))
    fx = [{**effect, "at": (i * SLOT + 2) / 24, "dur": ON / 24} for i, effect in enumerate(EFFECTS)]
    work = job([plate(folder, landscape(), depth=0.6), cat], frames=len(EFFECTS) * SLOT, params={"fx": fx})
    blender.render(work, folder / "out")
    return folder / "out"


@pytest.mark.blender
@pytest.mark.parametrize("slot", range(len(EFFECTS)), ids=lambda i: f"{i}-{EFFECTS[i]['type']}")
def test_an_effect_shows_from_its_first_to_its_last_frame_only(film, slot):
    rest = frame(film, 1)
    changed = [np.abs(frame(film, slot * SLOT + n) - rest).max() > 4 for n in range(1, SLOT + 1)]
    # smoke, rays and glow may fade in and out, so their first and last frame may look like nothing
    soft = EFFECTS[slot]["type"] in ("smoke", "light_rays", "glow", "dust", "vignette", "tint", "snow", "embers")
    want = [2 < n <= 2 + ON for n in range(1, SLOT + 1)]
    if soft:
        assert not any(c and not w for c, w in zip(changed, want)) and sum(changed) >= 2
    else:
        assert changed == want


@pytest.mark.blender
def test_the_same_seed_gives_exactly_the_same_rain(tmp_path):
    films = []
    for run, seed in enumerate((5, 5, 6)):
        fx = [{"type": "rain", "seed": seed, "at": 0, "dur": 1}]
        blender.render(job([plate(tmp_path, landscape(), depth=0.6)], frames=3, params={"fx": fx}), tmp_path / str(run))
        films.append(np.stack([frame(tmp_path / str(run), n) for n in (1, 2, 3)]))
    assert np.array_equal(films[0], films[1]) and np.abs(films[0] - films[2]).max() > 20


@pytest.mark.blender
def test_the_impact_frame_is_two_coloured(film):
    seen = frame(film, 2 * SLOT + 4)
    light, dark = seen.min(axis=2) > 200, seen.max(axis=2) < 60
    assert (light | dark).mean() > 0.9 and light.mean() > 0.03 and dark.mean() > 0.3


@pytest.mark.blender
def test_soft_edges_do_not_turn_grey_in_an_impact_frame(tmp_path):
    """Cut-outs of smoke and fire have half clear pixels. Two flat colours leave no room for a third."""
    cloud = np.dstack([np.full((80, 80, 3), 240, np.uint8), np.full((80, 80), 128, np.uint8)])
    cloud[30:50, 30:50, 3] = 255
    who = Layer(id="cat", png=save(tmp_path / "cat.png", cloud), role="cast", box=(120, 50, 200, 130))
    fx = [{"type": "impact", "at": 0, "dur": 1, "x": 160, "y": 90, "count": 1}]
    blender.render(job([plate(tmp_path, landscape(), depth=0.6), who], params={"fx": fx}), tmp_path / "out")
    seen = frame(tmp_path / "out", 1)[54:126, 124:196]
    grey = (seen.min(axis=2) > 60) & (seen.max(axis=2) < 200)
    assert grey.mean() < 0.06 and seen[32:40, 32:40].min() > 200, grey.mean()


@pytest.mark.blender
def test_a_set_keeps_the_picture_and_adds_space(tmp_path):
    """At rest the floor looks like the source; when the camera moves, the near floor moves more than the far wall."""
    art = landscape()
    art[:, ::40] = (250, 40, 40)                        # upright lines to measure with
    params = {"set3d": {"layer": "plate", "horizon": 70, "floor": 180, "wall": 95}}
    camera = [CameraKey(t=0, x=160, y=90, w=280), CameraKey(t=1 / 24, x=175, y=90, w=280, ease="linear")]
    blender.render(job([plate(tmp_path, art)], camera, frames=2, template="set3d", params=params), tmp_path / "out")
    a, b = (frame(tmp_path / "out", n) for n in (1, 2))
    red = lambda row: np.abs(row - (250, 40, 40)).max(axis=1) < 90  # noqa: E731

    def shift(y):
        one, two = red(a[y]).astype(float), red(b[y]).astype(float)
        return max(range(0, 30), key=lambda s: (one[s:] * two[:W - s]).sum())

    assert shift(H - 8) >= 1.5 * shift(30) > 0


def test_flashes_closer_than_a_third_of_a_second_are_refused():
    def shot(*fx):
        return Shot(id="SH01", seconds=2, camera=[CameraKey(x=1, y=1, w=1)], params={"fx": list(fx)})

    shot({"type": "flash", "at": 0.2, "dur": 0.1}, {"type": "flash", "at": 0.6, "dur": 0.1})
    shot({"type": "impact", "at": 0.2, "dur": 0.1}, {"type": "flash", "at": 0.3, "dur": 0.1})   # one hit: impact, then its flash
    with pytest.raises(ValidationError, match="third of a second"):
        shot({"type": "flash", "at": 0.2, "dur": 0.05}, {"type": "flash", "at": 0.45, "dur": 0.05})
    with pytest.raises(ValidationError, match="third of a second"):         # one right after the other is flicker, not one flash
        shot(*[{"type": "flash", "at": i / 8, "dur": 1 / 8} for i in range(8)])
    with pytest.raises(ValidationError, match="third of a second"):         # only the first flash belongs to the impact
        shot({"type": "impact", "at": 0, "dur": 1 / 12}, {"type": "flash", "at": 1 / 12, "dur": 1 / 8}, {"type": "flash", "at": 5 / 24, "dur": 1 / 8})
    with pytest.raises(ValidationError, match="two frames"):                # each of its frames can swap light and dark
        shot({"type": "impact", "at": 0, "dur": 0.5})


def test_an_unknown_effect_is_refused():
    with pytest.raises(ValidationError, match="sparkle"):
        Shot(id="SH01", seconds=2, camera=[CameraKey(x=1, y=1, w=1)], params={"fx": [{"type": "sparkle", "at": 0, "dur": 1}]})
