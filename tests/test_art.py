"""Art: lettering goes, figures come loose, and everything else stays exactly as it was drawn."""
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from animecreator import files, images
from animecreator.art import canvas, clean, cutout, extend, layers, mouth
from animecreator.schema import Figure, PanelNote


def paint(picture, mask):
    """Instead of the painting model: the mean colour around the hole."""
    return cv2.inpaint(picture, (mask > 0).astype(np.uint8), 5, cv2.INPAINT_TELEA)


def scene(width=900, height=500, seed=1):
    """A soft picture with some texture."""
    rng = np.random.default_rng(seed)
    small = rng.integers(60, 190, (6, 10, 3)).astype(np.uint8)
    return cv2.resize(small, (width, height), interpolation=cv2.INTER_CUBIC)


def balloon(picture, middle=(250, 130), size=(150, 70), outline=False, fill=(255, 255, 255)):
    tail = np.array([[middle[0] - 20, middle[1] + size[1] - 10], [middle[0] + 20, middle[1] + size[1] - 10], [middle[0] + 60, middle[1] + size[1] + 70]])
    for colour, width in ([((0, 0, 0), 8)] if outline else []) + [(fill, -1)]:
        cv2.ellipse(picture, middle, size, 0, 0, 360, colour, width, cv2.LINE_AA)
        cv2.polylines(picture, [tail], True, colour, 8) if width > 0 else cv2.fillPoly(picture, [tail], colour, cv2.LINE_AA)
    cv2.putText(picture, "HELLO", (middle[0] - 75, middle[1] + 12), cv2.FONT_HERSHEY_DUPLEX, 1.6, (0, 0, 0), 3, cv2.LINE_AA)
    text = [middle[0] - 80, middle[1] - 35, middle[0] + 85, middle[1] + 20]
    return clean.Area(text, [text], [middle[0] - size[0], middle[1] - size[1], middle[0] + size[0], middle[1] + size[1]], "speech")


# ---- lettering

@pytest.mark.parametrize("look", [{}, {"outline": True}, {"fill": (190, 240, 250)}])
def test_a_balloon_goes_with_its_tail_and_letters(look):
    plain = scene()
    picture = plain.copy()
    area = balloon(picture, **look)
    done = clean.run(picture, [area], paint)
    assert (done.image[done.mask == 0] == picture[done.mask == 0]).all(), "outside the mask nothing changes"
    changed = np.abs(picture.astype(int) - plain).max(axis=2) > 12
    assert (done.mask[changed] > 0).mean() > 0.995, "balloon, outline, letters and tail are all under the mask"
    assert done.mask.mean() / 255 < 1.6 * changed.mean() + 0.02, "and not much more than that"


def test_a_white_balloon_in_a_white_sky_does_not_swallow_the_sky():
    picture = np.full((500, 900, 3), 255, np.uint8)
    cv2.putText(picture, "HELLO", (175, 142), cv2.FONT_HERSHEY_DUPLEX, 1.6, (0, 0, 0), 3, cv2.LINE_AA)
    done = clean.run(picture, [clean.Area([170, 95, 335, 150], [[170, 95, 335, 150]], [100, 60, 400, 200], "speech")], paint)
    assert (done.mask > 0).mean() < 0.15 and done.image.min() > 200


def test_letters_on_the_picture_go_without_a_box():
    plain = scene()
    picture = plain.copy()
    cv2.putText(picture, "BOOM", (300, 300), cv2.FONT_HERSHEY_DUPLEX, 4, (20, 20, 200), 12, cv2.LINE_AA)
    done = clean.run(picture, [clean.Area([295, 200, 680, 310], [[295, 200, 680, 310]], None, "sfx")], paint)
    letters = np.abs(picture.astype(int) - plain).max(axis=2) > 40
    assert (done.mask[letters] > 0).mean() > 0.98 and (done.mask > 0).mean() < 0.12


def test_a_long_thin_tail_goes_completely():
    plain = scene(1500, 500)
    picture = plain.copy()
    area = balloon(picture, (200, 130), (150, 70))
    path = np.array([[340, 120], [600, 150], [700, 120], [820, 160], [1000, 150], [1150, 180]])
    cv2.polylines(picture, [path], False, (255, 255, 255), 9, cv2.LINE_AA)
    done = clean.run(picture, [area], paint)
    changed = np.abs(picture.astype(int) - plain).max(axis=2) > 40
    assert (done.mask[changed] > 0).mean() > 0.99


@pytest.mark.parametrize("way", [(0, 1), (0, -1), (1, 1)])
def test_a_tail_behind_the_outline_goes_too(way):
    """Many programs draw the balloon over its tail, so a line lies between them."""
    plain = scene()
    picture, middle = plain.copy(), (400, 250)
    root = np.array([middle[0] + 90 * way[0], middle[1] + 62 * way[1]])
    tail = np.array([root - (16, 0), root + (16, 0), root + (50 * way[0], 90 * way[1])])
    cv2.fillPoly(picture, [tail], (255, 255, 255))
    cv2.polylines(picture, [tail], True, (0, 0, 0), 2)
    cv2.ellipse(picture, middle, (150, 70), 0, 0, 360, (255, 255, 255), -1)
    cv2.ellipse(picture, middle, (150, 70), 0, 0, 360, (0, 0, 0), 4)
    cv2.putText(picture, "HELLO", (325, 262), cv2.FONT_HERSHEY_DUPLEX, 1.6, (0, 0, 0), 3, cv2.LINE_AA)
    done = clean.run(picture, [clean.Area([320, 215, 485, 270], [[320, 215, 485, 270]], [250, 180, 550, 320], "speech")], paint)
    changed = np.abs(picture.astype(int) - plain).max(axis=2) > 12
    assert (done.mask[changed] > 0).mean() > 0.995


@pytest.mark.parametrize("box", [[300, -900, 600, -800], [300, 2000, 600, 2100], [-400, 100, -200, 200], [1500, 100, 1700, 200]])
@pytest.mark.parametrize("bubble", [True, False])
def test_lettering_far_from_its_picture_changes_nothing(box, bubble):
    """In a strip the captions stand on the paper between the pictures."""
    picture = scene()
    done = clean.run(picture, [clean.Area(box, [box], box if bubble else None, "speech")], paint)
    assert not done.mask.any() and (done.image == picture).all()


def test_a_balloon_that_only_reaches_into_the_picture_goes_too():
    page = scene(900, 750)
    empty = page.copy()
    area = balloon(page, (400, 190), (200, 110), outline=True)
    cut, move = 262, lambda box: [box[0], box[1] - 262, box[2], box[3] - 262]  # noqa: E731
    assert area.text[3] < cut < area.bubble[3], "the words are outside, the lower edge of the balloon is not"
    done = clean.run(page[cut:].copy(), [clean.Area(move(area.text), [], move(area.bubble), "speech")], paint)
    changed = cv2.absdiff(page[cut:], empty[cut:]).max(axis=2) > 8
    assert changed.any() and (done.mask[changed] > 0).all() and (done.mask > 0).mean() < 0.12


def test_a_white_thing_beside_a_balloon_stays():
    """A shirt or a cloud of the same white has no point that leads away from the balloon."""
    picture = scene()
    cv2.rectangle(picture, (330, 300), (470, 480), (255, 255, 255), -1)
    cv2.ellipse(picture, (400, 250), (150, 70), 0, 0, 360, (255, 255, 255), -1)
    cv2.ellipse(picture, (400, 250), (150, 70), 0, 0, 360, (0, 0, 0), 4)
    cv2.putText(picture, "HELLO", (325, 262), cv2.FONT_HERSHEY_DUPLEX, 1.6, (0, 0, 0), 3, cv2.LINE_AA)
    done = clean.run(picture, [clean.Area([320, 215, 485, 270], [[320, 215, 485, 270]], [250, 180, 550, 320], "speech")], paint)
    assert (done.mask[345:480] == 0).all()


def test_no_ghost_of_a_balloon_stays_in_a_smooth_sky():
    """Painting models get the tone a little wrong. In a smooth sky the eye sees that at once, as the outline of a balloon that is gone."""
    y, x = np.mgrid[0:500, 0:900]
    plain = np.dstack([90 + 0.12 * x, 120 + 0.1 * y, 140 + 0.05 * x + 0.05 * y]).astype(np.uint8)
    picture = plain.copy()
    area = balloon(picture)

    def careless(part, mask):
        grid = 5 * ((np.indices(mask.shape).sum(axis=0) // 4) % 2)[..., None]
        return np.where(mask[..., None] > 0, paint(part, mask) * 0.88 + 9 + grid, part).astype(np.uint8)
    done = clean.run(picture, [area], careless).image
    assert np.abs(done.astype(int) - plain).max() <= 4


def test_texture_is_still_painted_where_there_is_texture():
    rng = np.random.default_rng(3)
    plain = cv2.GaussianBlur(rng.integers(0, 255, (500, 900, 3)).astype(np.uint8), (0, 0), 2)
    picture = plain.copy()
    area = balloon(picture)
    done = clean.run(picture, [area], lambda part, mask: plain).image
    inside = cv2.erode(done * 0 + 255, None)[..., 0] > 0
    assert np.abs(done.astype(int) - plain)[inside].mean() < 1.5, "what the model painted is kept"


def test_a_reader_can_say_what_goes_on_behind_a_balloon(tmp_path):
    """The edge of a board lies behind it. A painting model only smears there. The colours come from what can be seen of each thing."""
    y, x = np.mgrid[0:900, 0:1600]
    plain = np.dstack([200 + 0.01 * x, 215 + 0 * x, 225 - 0.01 * x])
    board = y < 700 - 0.35 * x
    plain[board] = np.dstack([90 + 0.02 * y, 120 + 0 * x, 160 + 0.01 * x])[board]
    plain = plain.astype(np.uint8)
    picture = plain.copy()
    area = balloon(picture, (800, 420), (220, 110))
    behind = [{"outline": [(300, 1000), (300, 600), (1000, 140), (1000, 1000)]}, {"outline": [(0, 778), (1000, 156), (1000, 0), (0, 0)], "line": 1, "ink": "#a0785a"}]
    raw = {"id": "t", "text": area.text, "lines": area.lines, "bubble": area.bubble, "kind": "speech"}
    away = {}
    for name, note in (("without", PanelNote(id="n_1")), ("with", PanelNote(id="n_1", behind=behind))):
        layers.build(job_of(tmp_path / name, picture, note, [raw], [0, 0, 1600, 900]), lambda part, mask: np.where(mask[..., None] > 0, 60, part).astype(np.uint8), None)
        plate, mask = images.read(tmp_path / name / "n_1/plate.png").astype(int), images.read(tmp_path / name / "n_1/changed.png", cv2.IMREAD_GRAYSCALE) > 0
        assert (plate[~mask] == picture[3:897, 3:1597][~mask]).all(), "only what was removed is painted"
        away[name] = np.abs(plate - plain[3:897, 3:1597]).max(axis=2)[mask]
    assert (away["with"] < 12).mean() > 0.95 > (away["without"] < 12).mean() + 0.2


def job_of(tmp_path, page, note, areas, box):
    images.write(tmp_path / "page.png", page)
    return {"id": "n_1", "page": str(tmp_path / "page.png"), "out": str(tmp_path / "n_1"), "panel": {"bbox": box}, "areas": areas, "note": note.model_dump(mode="json")}


def test_the_ribbon_of_a_caption_goes_where_the_reader_marks_it(tmp_path):
    plain = scene(1600, 900)
    picture = plain.copy()
    cv2.fillPoly(picture, [np.array([[200, 100], [600, 90], [560, 150], [600, 220], [200, 210]])], (20, 90, 140), cv2.LINE_AA)
    note = PanelNote(id="n_1", erase=[[(115, 85), (385, 80), (385, 260), (115, 250)]])
    layers.build(job_of(tmp_path, picture, note, [], [0, 0, 1600, 900]), paint, None)
    plate = images.read(tmp_path / "n_1/plate.png")
    assert np.abs(plate[95:215, 200:590].astype(int) - plain[98:218, 203:593]).mean() < 25
    assert (plate[400:] == picture[403:897, 3:-3]).all(), "all else stays"


def test_a_drawn_sound_that_sticks_out_of_its_panel_comes_back_whole(tmp_path):
    page = np.full((800, 1400, 3), 255, np.uint8)
    page[150:750, 50:1350] = cv2.GaussianBlur(scene(1300, 600), (0, 0), 9)
    cv2.putText(page, "BOOM", (400, 260), cv2.FONT_HERSHEY_DUPLEX, 6, (20, 20, 160), 16, cv2.LINE_AA)          # reaches 45 pixels above the picture
    area = {"id": "t_1", "text": [380, 110, 900, 275], "lines": [], "bubble": None, "kind": "sfx"}
    layers.build(job_of(tmp_path, page, PanelNote(id="n_1"), [area], [50, 150, 1350, 750]), paint, None)
    art = layers.load(tmp_path / "n_1")
    word = next(layer for layer in art.layers if layer.id == "sfx_t_1")
    alpha = images.read(word.png, cv2.IMREAD_UNCHANGED)[..., 3]
    assert word.box[1] < art.layers[0].box[1] + 40 and 135 <= (alpha.max(axis=1) > 128).sum() <= 165, "all its height, also above the panel"
    assert (alpha > 128).mean() < 0.5, "only the letters, no piece of paper"


def test_a_reader_can_correct_where_lettering_is(tmp_path):
    from animecreator.art import stage
    images.write(tmp_path / "pages/01.png", scene())
    files.write_json(tmp_path / "read.json", {"pages": [{"id": "p_1", "file": "pages/01.png"}], "panels": [{"id": "n_1", "page": "p_1", "bbox": [100, 100, 600, 300]}],
                     "texts": [{"id": "t_1", "panel": "n_1", "bbox": [200, 110, 300, 140], "lines": [[200, 110, 300, 140]], "bubble": [190, 100, 320, 150], "kind": "sfx"}]})
    files.write_json(tmp_path / "reading.json", {"panels": [{"id": "n_1"}], "texts": [{"id": "t_1", "kind": "sfx", "box": [100, -50, 900, 500]}]})
    area = stage.panel_jobs(SimpleNamespace(folder=tmp_path, settings={}))[0]["areas"][0]
    assert area["text"] == [150, 90, 550, 200] and area["lines"] == [] and area["bubble"] is None


def test_words_on_a_screen_can_be_spoken_and_stay(tmp_path):
    from animecreator.art import stage
    images.write(tmp_path / "pages/01.png", scene())
    text = {"panel": "n_1", "bbox": [200, 110, 300, 140], "lines": [], "bubble": None, "kind": "speech"}
    files.write_json(tmp_path / "read.json", {"pages": [{"id": "p_1", "file": "pages/01.png"}], "panels": [{"id": "n_1", "page": "p_1", "bbox": [100, 100, 600, 300]}], "texts": [{"id": "t_1", **text}, {"id": "t_2", **text}]})
    files.write_json(tmp_path / "reading.json", {"panels": [{"id": "n_1"}], "texts": [{"id": "t_1", "kind": "speech", "keep": True}, {"id": "t_2", "kind": "speech"}]})
    assert [area["id"] for area in stage.panel_jobs(SimpleNamespace(folder=tmp_path, settings={}))[0]["areas"]] == ["t_2"]


# ---- more room around a picture

@pytest.mark.parametrize("size", [(900, 300), (300, 900)])
def test_a_wider_picture_keeps_the_original_exactly(size):
    picture = scene(*size)
    grown = extend.by(picture, (0, 40, 0, 30) if size[0] > size[1] else (50, 0, 20, 0), paint)
    x0, y0, x1, y1 = grown.original_box
    seam = round(0.015 * min(size)) + 1
    assert (x1 - x0, y1 - y0) == size
    assert (grown.image[y0 + seam:y1 - seam, x0 + seam:x1 - seam] == picture[seam:-seam, seam:-seam]).all()
    assert np.abs(grown.image[y0:y1, x0:x1].astype(int) - picture).max() < 60, "the seam is soft, not another picture"


def test_to_ratio_gives_the_ratio():
    grown = extend.to_ratio(scene(900, 300), 2.0, paint)
    assert grown.image.shape[1] / grown.image.shape[0] == pytest.approx(2.0, abs=0.02)


# ---- where things are

def test_places_in_a_panel_become_places_on_the_canvas():
    place, line = canvas.of({"bbox": [100, 200, 2100, 1200]}, PanelNote(id="n_1")), 4        # the drawn frame of the panel stays out
    assert place.crop == (100 + line, 200 + line, 2100 - line, 1200 - line)
    assert (place.width, place.height) == (2000 - 2 * line, 1000 - 2 * line) and place.point(500, 250) == [1000 - line, 250 - line] and place.pad == (0, 0, 0, 0)
    flat = canvas.of({"bbox": [0, 0, 2000, 600]}, PanelNote(id="n_1"))
    assert flat.pad[1] == flat.pad[3] > 0 and flat.pad[1] <= 0.12 * 600 and flat.point(0, 0) == [-line, flat.pad[1] - line]
    cut = canvas.of({"bbox": [0, 0, 2000, 1000]}, PanelNote(id="n_1", crop=[100, 0, 1000, 1000]))
    assert cut.crop == (200 + line, line, 2000 - line, 1000 - line) and cut.point(100, 0) == [-line, -line]
    huge = canvas.of({"bbox": [0, 0, 6000, 3400]}, PanelNote(id="n_1"))
    assert huge.width <= canvas.LONGEST and huge.point(1000, 1000) == pytest.approx([huge.width, huge.height], abs=6)


# ---- figures

def person(picture, x=600, y=150, colour=(40, 60, 200)):
    mask = np.zeros(picture.shape[:2], np.uint8)
    cv2.circle(mask, (x, y), 60, 255, -1)
    cv2.rectangle(mask, (x - 50, y + 40), (x + 50, y + 260), 255, -1)
    picture[mask > 0] = colour
    cv2.drawContours(picture, cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], -1, (10, 10, 20), 4)
    return mask


def note(**more):
    return Figure(who="ann", box=(520, 100, 820, 900), **more)


def build(tmp_path, picture, figures, find, paint=paint):
    page = cv2.copyMakeBorder(picture, 2, 2, 2, 2, cv2.BORDER_CONSTANT)                 # with its drawn frame
    images.write(tmp_path / "page.png", page)
    h, w = page.shape[:2]
    job = {"id": "n_1", "page": str(tmp_path / "page.png"), "out": str(tmp_path / "n_1"), "panel": {"bbox": [0, 0, w, h]}, "areas": [],
           "note": PanelNote(id="n_1", figures=figures).model_dump(mode="json")}
    layers.build(job, paint, find)
    return layers.load(tmp_path / "n_1")


def test_a_clear_figure_becomes_a_layer_without_a_halo(tmp_path):
    picture = scene(1000, 562)
    plain, mask = picture.copy(), person(picture)
    art = build(tmp_path, picture, [note(motion="run")], lambda part, box: cv2.GaussianBlur(mask, (0, 0), 1)[box[1]:box[3], box[0]:box[2]])
    assert [layer.role for layer in art.layers] == ["plate", "cast"]
    plate, cut = images.read(art.layers[0].png), images.read(art.layers[1].png, cv2.IMREAD_UNCHANGED)
    x0, y0, x1, y1 = (int(v) for v in art.layers[1].box)
    alpha = cut[..., 3:] / 255.0
    both = plate.astype(float)
    both[y0:y1, x0:x1] = both[y0:y1, x0:x1] * (1 - alpha) + cut[..., :3] * alpha
    assert np.abs(both - picture).max(axis=2).mean() < 1.5 and np.percentile(np.abs(both - picture), 99.5) <= 12, "put together again it is the drawing"
    inside = cv2.erode(mask, images.disc(6)) > 0
    assert np.abs(plate[inside].astype(int) - plain[inside]).mean() < 40, "behind the figure there is background, no figure"


def test_an_unclear_figure_that_stays_in_place_is_moved_as_a_soft_patch(tmp_path):
    picture = scene(1000, 562)
    person(picture)
    art = build(tmp_path, picture, [note(motion="talk", head=(600, 300))], lambda part, box: np.full(part.shape[:2], 90, np.uint8))
    plate, patch = art.layers
    assert (images.read(plate.png) == picture).all(), "nothing has to be painted"
    cut = images.read(patch.png, cv2.IMREAD_UNCHANGED)
    assert cut[..., 3].max() == 255 and cut[0, :, 3].max() < 30 and patch.depth == plate.depth


def test_an_unclear_figure_that_should_fly_stays_in_the_picture(tmp_path):
    picture = scene(1000, 562)
    art = build(tmp_path, picture, [note(motion="fly")], lambda part, box: np.full(part.shape[:2], 90, np.uint8))
    assert [layer.id for layer in art.layers] == ["plate"]
    assert "ann" in files.read_json(tmp_path / "n_1/about.json")["left_out"][0]


def test_an_outline_from_a_reader_is_used(tmp_path):
    picture = scene(1000, 562)
    mask = person(picture)
    outline = [(540, 268), (560, 185), (600, 162), (640, 185), (660, 268), (651, 340), (651, 728), (549, 728), (549, 340)]
    art = build(tmp_path, picture, [note(motion="run", outline=[outline])], lambda part, box: 1 / 0)
    cut = images.read(art.layers[1].png, cv2.IMREAD_UNCHANGED)
    x0, y0, x1, y1 = (int(v) for v in art.layers[1].box)
    solid, mask = cut[..., 3] > 128, cv2.dilate(mask, images.disc(4))        # its drawn line belongs to it
    assert (mask[y0:y1, x0:x1][solid] > 0).mean() > 0.97


def test_the_nearer_figure_covers_the_farther_one(tmp_path):
    picture = scene(1000, 562)
    person(picture, 560, 150, (200, 80, 40))
    person(picture, 640, 170)
    boxes = [note(motion="run", depth="far", outline=[[(500, 180), (620, 180), (620, 820), (500, 820)]]),
             note(motion="run", depth="near", outline=[[(580, 220), (700, 220), (700, 860), (580, 860)]])]
    art = build(tmp_path, picture, boxes, lambda part, box: 1 / 0)
    assert [layer.depth for layer in art.layers] == sorted((layer.depth for layer in art.layers), reverse=True) and len({layer.id for layer in art.layers}) == 3


def test_a_soft_patch_does_not_show_a_loose_figure_a_second_time(tmp_path):
    """The dentist stands in front of a dragon. When the dentist jumps, no second one may stay on the dragon."""
    picture = scene(1000, 562)
    person(picture)
    dragon = Figure(who="dragon", box=(400, 50, 950, 950), motion="talk", depth="far", layer="soft")
    art = build(tmp_path, picture, [dragon, note(motion="jump", depth="near", outline=[[(530, 130), (670, 130), (670, 760), (530, 760)]])], lambda part, box: 1 / 0)
    patch = next(layer for layer in art.layers if layer.id == "dragon")
    x0, y0 = (int(v) for v in patch.box[:2])
    middle = images.read(patch.png, cv2.IMREAD_UNCHANGED)[150 - y0:350 - y0, 580 - x0:620 - x0, :3].reshape(-1, 3)
    assert (np.abs(middle.astype(int) - (40, 60, 200)).max(axis=1) < 25).mean() < 0.05


def put_together(art) -> np.ndarray:
    """The layers over each other, in the way they are saved."""
    both = images.read(art.layers[0].png).astype(float)
    for layer in art.layers[1:]:
        x0, y0, x1, y1 = (int(v) for v in layer.box)
        cut = images.read(layer.png, cv2.IMREAD_UNCHANGED).astype(float)
        part = cut[..., 3:] / 255
        both[y0:y1, x0:x1] = both[y0:y1, x0:x1] * (1 - part) + cut[..., :3] * part
    return both


def poor_paint(picture, mask):
    """A painting model never hits the old background exactly."""
    wave = 14 * np.sin(np.arange(picture.shape[1]) / 9)[None, :, None] - 9
    return np.where(mask[..., None] > 0, paint(picture, mask) + wave, picture).clip(0, 255).astype(np.uint8)


def test_loose_figures_in_their_place_give_the_drawing_exactly(tmp_path):
    """Also in the narrow ring around a figure, where the background is painted and the figure has already ended."""
    picture = scene(1000, 562)
    far, near = person(picture, 540, 150, (200, 80, 40)), person(picture, 660, 170)
    seen = iter([far, near])

    def find(part, box):
        return cv2.GaussianBlur(next(seen), (0, 0), 1.5)[box[1]:box[3], box[0]:box[2]]
    figures = [Figure(who=who, box=box, motion="run", depth=depth) for who, box, depth in (("bo", (440, 100, 640, 900), "far"), ("ann", (560, 120, 760, 900), "near"))]
    art = build(tmp_path, picture, figures, find, poor_paint)
    assert [layer.role for layer in art.layers] == ["plate", "cast", "cast"]
    away = np.abs(put_together(art) - picture).max(axis=2)
    assert away.max() <= 2, (away.max(), (away > 2).sum())


def test_small_strokes_beside_a_figure_go_with_it(tmp_path):
    """Shiver marks and loose hair. Left in the background, they made the painting model invent a thing where the figure had been."""
    picture = scene(1000, 562)
    mask = person(picture)
    for y in (200, 240, 280):
        cv2.line(picture, (665, y), (665, y + 14), (10, 10, 20), 3, cv2.LINE_AA)
    art = build(tmp_path, picture, [note(motion="run")], lambda part, box: cv2.GaussianBlur(mask, (0, 0), 1)[box[1]:box[3], box[0]:box[2]])
    assert images.read(art.layers[0].png)[195:300, 660:676].max(axis=2).min() > 45, "no dark stroke in the background"
    assert np.abs(put_together(art) - picture).max() <= 2


def test_a_loose_figure_carries_no_specks_of_the_sky(tmp_path):
    """The painting is a shade off here and there. In a bright sky one shade became a visible speck, and it flew along with the figure."""
    rng = np.random.default_rng(5)
    picture = np.clip(np.full((562, 1000, 3), 250.0) + rng.normal(0, 1, (562, 1000, 1)), 0, 255).astype(np.uint8)
    mask = person(picture)
    art = build(tmp_path, picture, [note(motion="run")], lambda part, box: cv2.GaussianBlur(mask, (0, 0), 1)[box[1]:box[3], box[0]:box[2]])
    x0, y0, x1, y1 = (int(v) for v in art.layers[1].box)
    alpha = np.zeros(mask.shape)
    alpha[y0:y1, x0:x1] = images.read(art.layers[1].png, cv2.IMREAD_UNCHANGED)[..., 3]
    beside = cv2.dilate(mask, images.disc(6)) == 0
    assert alpha[beside].max() <= 5, ((alpha > 5) & beside).sum()
    assert np.abs(put_together(art) - picture).max() <= 5


def test_a_thing_beside_a_figure_can_stay_where_it_is(tmp_path):
    """The tip of a rock beside a leaping figure is no part of it."""
    picture = scene(1000, 562)
    mask = person(picture)
    cv2.rectangle(picture, (662, 300), (676, 420), (30, 60, 110), -1)
    rock = [(659, 525), (682, 525), (682, 760), (659, 760)]
    art = build(tmp_path, picture, [note(motion="run", stays=[rock])], lambda part, box: cv2.GaussianBlur(mask, (0, 0), 1)[box[1]:box[3], box[0]:box[2]])
    assert (images.read(art.layers[0].png)[302:418, 664:674] == picture[302:418, 664:674]).all()
    x0, y0 = (int(v) for v in art.layers[1].box[:2])
    assert images.read(art.layers[1].png, cv2.IMREAD_UNCHANGED)[302 - y0:418 - y0, 664 - x0:674 - x0, 3].max(initial=0) <= 2


def test_no_island_of_the_old_picture_stays_in_the_painted_background(tmp_path):
    """The bit of sky between an arm and a body would show as a spot as soon as the figure moves."""
    picture = scene(1000, 562)
    person(picture)
    cv2.rectangle(picture, (585, 270), (615, 330), (255, 255, 255), -1)
    body, gap = [(545, 160), (655, 160), (655, 740), (545, 740)], [(585, 480), (615, 480), (615, 587), (585, 587)]
    art = build(tmp_path, picture, [note(motion="run", outline=[body], minus=[gap])], lambda part, box: 1 / 0)
    middle = images.read(art.layers[0].png)[290:310, 595:605]
    assert middle.min(axis=2).mean() < 225, "painted as well"
    assert np.abs(put_together(art) - picture).max(axis=2)[270:330, 585:615].max() <= 2


def laughing(picture, x=300, y=200, skin=(150, 190, 235)):
    """A face with a slanting open mouth between nose and chin. Gives the shape of the mouth."""
    cv2.circle(picture, (x, y - 20), 110, skin, -1, cv2.LINE_AA)
    shape = np.zeros(picture.shape[:2], np.uint8)
    cv2.ellipse(shape, (x, y), (42, 24), 25, 0, 360, 255, -1, cv2.LINE_AA)
    picture[shape > 0] = (60, 40, 150)
    cv2.ellipse(picture, (x, y), (42, 24), 25, 0, 360, (30, 20, 40), 4, cv2.LINE_AA)
    for a, b in (((x - 12, y - 52), (x + 12, y - 44)), ((x - 50, y + 50), (x + 50, y + 56))):
        cv2.rectangle(picture, a, b, (30, 20, 40), -1)
    return shape


def test_there_is_skin_under_an_open_mouth():
    picture = scene(700, 450)
    shape = laughing(picture)
    found = mouth.take(picture, 300, 200, 78, 52)
    x0, y0, x1, y1 = found["box"]
    skin = found["skin"].astype(float)
    whole = picture.astype(float)
    part = skin[..., 3:] / 255
    whole[y0:y1, x0:x1] = whole[y0:y1, x0:x1] * (1 - part) + skin[..., :3] * part
    around = cv2.dilate(shape, images.disc(4)) > 0
    assert np.abs(whole[around] - (150, 190, 235)).max() <= 12, "the whole mouth is gone, also where it is wider than its box"
    beside = cv2.dilate(shape, images.disc(12)) == 0
    assert np.abs(whole - picture).max(axis=2)[beside].max() == 0, "nose and chin are as they were"
    lips = found["lips"].astype(float)
    part = lips[..., 3:] / 255
    whole[y0:y1, x0:x1] = whole[y0:y1, x0:x1] * (1 - part) + lips[..., :3] * part
    assert np.abs(whole - picture).max(axis=2).max() <= 25, "skin and mouth together are the drawing"
    assert found["middle"][-1] - found["middle"][0] > 10, "the line of the closed mouth slants like the mouth"


def test_a_mouth_at_the_edge_of_a_face_gets_no_skin():
    """In a profile the painted skin would spill over the background."""
    picture = np.full((450, 700, 3), (90, 120, 60), np.uint8)
    cv2.rectangle(picture, (0, 0), (300, 450), (150, 190, 235), -1)
    cv2.ellipse(picture, (290, 200), (40, 24), 0, 0, 360, (30, 20, 60), -1, cv2.LINE_AA)
    assert mouth.take(picture, 285, 200, 70, 50) is None


def test_a_line_beside_a_mouth_is_not_part_of_it():
    picture = np.full((450, 700, 3), (150, 190, 235), np.uint8)
    cv2.ellipse(picture, (300, 200), (40, 20), 0, 0, 360, (30, 20, 60), -1, cv2.LINE_AA)
    cv2.line(picture, (349, 120), (349, 280), (20, 20, 30), 4)
    found = mouth.take(picture, 300, 200, 80, 40)
    x0, y0 = found["box"][:2]
    assert found["skin"][200 - y0, 347 - x0:351 - x0, 3].max() <= 30 and found["skin"][200 - y0, 300 - x0, 3] == 255


def test_a_round_mouth_closes_to_a_level_line():
    picture = np.full((450, 700, 3), (150, 190, 235), np.uint8)
    cv2.ellipse(picture, (300, 200), (16, 28), 25, 0, 360, (30, 20, 60), -1, cv2.LINE_AA)
    middle = mouth.take(picture, 300, 200, 36, 56)["middle"]
    assert max(middle) - min(middle) < 3


def test_no_mouth_no_patch():
    picture = np.full((300, 400, 3), 180, np.uint8)
    assert mouth.take(picture, 200, 150, 60, 40) is None


def test_the_art_names_the_mouths_that_can_close(tmp_path):
    picture = scene(1000, 562)
    laughing(picture, 600, 260)
    figure = Figure(who="ann", box=(450, 200, 750, 800), motion="talk", mouth={"x": 600, "y": 463, "w": 78, "h": 92})
    build(tmp_path, picture, [figure], lambda part, box: np.full(part.shape[:2], 90, np.uint8))
    named = files.read_json(tmp_path / "n_1/about.json")["mouths"]["ann"]
    assert set(named) == {"skin", "lips", "line", "box", "middle"}
    assert images.read(tmp_path / "n_1" / named["skin"], cv2.IMREAD_UNCHANGED).shape[2] == 4 and (tmp_path / "n_1" / named["lips"]).exists()


def test_score_knows_a_good_cut_from_a_vague_one():
    mask = person(scene(1000, 562)).astype(np.float32) / 255
    good, vague = cv2.GaussianBlur(mask, (0, 0), 1), cv2.GaussianBlur(mask, (0, 0), 30)
    box = (500, 50, 700, 450)
    assert cutout.score(good, box, [(600, 150)]) > 0.7 > 0.4 > cutout.score(vague, box, [(600, 150)])
    assert cutout.score(good, box, [(520, 60)]) < 0.4, "the face is not in it"


def test_a_cut_out_that_ends_with_its_box_is_no_figure():
    """The model often takes the chair and the floor as well. Then the shape ends in a straight line where the box ends."""
    mask = person(scene(1000, 562)).astype(np.float32) / 255
    mask[330:450, 520:690] = 1
    whole = cv2.GaussianBlur(mask, (0, 0), 1)
    assert cutout.score(whole, (520, 50, 690, 450), [(600, 150)]) < 0.4
    low = np.zeros((500, 1000), np.float32)
    low[100:, 520:690] = 1
    assert cutout.score(cv2.GaussianBlur(low, (0, 0), 1), (480, 60, 730, 500), [(600, 150)]) > 0.7, "where the picture itself ends that is fine"


def test_a_figure_in_two_pieces_stays_together(tmp_path):
    """A white collar can look like background. The body below it still belongs to the head. A stranger in the box does not."""
    picture = scene(1000, 562)
    mask = person(picture)
    seen = cv2.GaussianBlur(mask, (0, 0), 1)
    seen[205:217] = 0                                   # nothing seen at the neck
    cv2.circle(seen, (770, 470), 22, 255, -1)           # someone else
    for more in ({"chest": (600, 550)}, {}):
        art = build(tmp_path, picture, [note(motion="run", head=(600, 270), **more)], lambda part, box: seen[box[1]:box[3], box[0]:box[2]], paint=lambda part, mask: part)
        x0, y0, x1, y1 = art.layers[1].box
        assert y0 < 100 and y1 > 400 and x1 < 720, more


def test_a_head_without_its_body_is_no_figure(tmp_path):
    """Otherwise the head moves and the chest stays behind."""
    picture = scene(1000, 562)
    seen = cv2.GaussianBlur(person(picture), (0, 0), 1)
    seen[215:330] = 0                                   # the model lost the chest
    art = build(tmp_path, picture, [note(motion="talk", chest=(600, 480))], lambda part, box: seen[box[1]:box[3], box[0]:box[2]], paint=lambda part, mask: part)
    assert files.read_json(art.layers[0].png.parent / "about.json")["soft"] == {"ann": 0.0}


def test_a_body_has_no_holes_of_glass(tmp_path):
    picture = scene(1000, 562)
    mask = person(picture)
    seen = cv2.GaussianBlur(mask, (0, 0), 1)
    seen[240:330, 570:630] = 120                        # the model is not sure about the dress
    art = build(tmp_path, picture, [note(motion="run")], lambda part, box: seen[box[1]:box[3], box[0]:box[2]], paint=lambda part, mask: part)
    cut = images.read(art.layers[1].png, cv2.IMREAD_UNCHANGED)
    x0, y0 = (int(v) for v in art.layers[1].box[:2])
    assert cut[245 - y0:325 - y0, 575 - x0:625 - x0, 3].min() > 250


# ---- with the real models

@pytest.mark.models
def test_a_real_panel_is_cleaned_and_cut(tmp_path):
    from animecreator import ROOT, jobs
    from animecreator.read.detect import TextArea
    from animecreator.read.ocr import Reader
    page = ROOT / "tests/pages/ep14/en/01.jpg"
    panel = {"bbox": [102, 1181, 2382, 2068]}
    area = {"text": [320, 1190, 780, 1330], "lines": [[320, 1190, 780, 1330]], "bubble": [320, 1181, 812, 1362], "kind": "speech"}
    job = {"id": "n_1", "page": str(page), "out": str(tmp_path / "n_1"), "panel": panel, "areas": [area],
           "note": PanelNote(id="n_1", figures=[Figure(who="cumin", box=(114, 68, 421, 1000), motion="talk", head=(298, 420))]).model_dump(mode="json")}
    answer = jobs.run_worker("animecreator.art.stage", {"panels": [job]}, 110)
    assert answer["peak_mb"] < 2500
    art = layers.load(tmp_path / "n_1")
    plate, source = images.read(art.layers[0].png), images.read(page)[1185:2064, 106:2378]             # without the drawn frame
    changed = np.abs(plate.astype(int) - source).max(axis=2) > 2
    changed[:, :960] = False                            # the balloon and the hole behind the figure
    assert not changed.any()
    left = Reader().read(plate, [TextArea((214, 5, 674, 145), "bubble", 1.0)], "en")
    assert not any(len(found.text) > 2 and found.confidence > 0.5 for found in left), left


def test_a_tiny_figure_does_not_stop_the_film(tmp_path):
    build(tmp_path, scene(1000, 562), [Figure(who="bee", box=(500, 500, 530, 530), motion="talk", layer="soft"), Figure(who="ant", box=(100, 500, 500, 540), motion="talk", layer="soft")], None)
    about = files.read_json(tmp_path / "n_1/about.json")
    assert any("bee" in left for left in about["left_out"]) and "bee" not in about["soft"]


@pytest.mark.parametrize("who", ["?", "..\\escaped", "../escaped", "a:b", "Red Dragon"])
def test_a_name_never_leaves_the_folder_of_its_panel(tmp_path, who):
    build(tmp_path, scene(1000, 562), [Figure(who=who, box=(200, 200, 800, 800), motion="talk", layer="soft")], None)
    assert not [path for path in tmp_path.rglob("*escaped*") if path.parent != tmp_path / "n_1"]
    layers_made = files.read_json(tmp_path / "n_1/layers.json")["layers"]
    assert len(layers_made) == 2 and (tmp_path / "n_1" / layers_made[1]["png"]).parent == tmp_path / "n_1" and (tmp_path / "n_1" / layers_made[1]["png"]).exists()


def test_large_balloons_are_told_and_do_not_stop_the_film(tmp_path, monkeypatch):
    from animecreator.art import stage
    build(tmp_path, scene(), [], None)
    (tmp_path / "art").mkdir()
    (tmp_path / "n_1").rename(tmp_path / "art/n_1")
    about = tmp_path / "art/n_1/about.json"
    files.write_json(about, {**files.read_json(about), "lettering": 0.44})
    monkeypatch.setattr(stage, "panel_jobs", lambda project: [{"id": "n_1", "out": str(tmp_path / "art/n_1")}])
    assert stage.check(None) == []
    assert any("n_1" in said and "44%" in said for said in stage.told(SimpleNamespace(folder=tmp_path, settings={})))
