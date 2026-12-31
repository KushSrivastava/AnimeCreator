"""The shot plan: nothing of the story is lost, speech sets the time, and every picture has a reason to move."""
from types import SimpleNamespace

import pytest

from animecreator import files, stages
from animecreator.schema import PanelNote, Planned, Shot
from animecreator.story import shots, tiers

FRAME = 1 / 24


@pytest.fixture
def make(tmp_path, monkeypatch):
    """`make(panels, lines)`: a project that has been read, spoken and whose art is ready. A panel is a note; a line is (panel, speaker, seconds)."""
    def build(panels, lines=(), soft=(), out=(), words=(), size=(2200, 1100), direction="ltr"):
        folder, w, h = tmp_path / "film", *size
        notes = [{"id": f"n_{i}", "mood": "calm", "action": f"action {i} ends", "function": "why", **note} for i, note in enumerate(panels)]
        files.write_json(folder / "read.json", {
            "direction": direction, "pages": [{"id": "p_1", "file": "pages/001.png", "number": 1, "name": "1", "width": 2400, "height": 9000}],
            "panels": [{"id": note["id"], "page": "p_1", "bbox": [100, 1200 * i, 100 + w, 1200 * i + h], "order": i, "borderless": False} for i, note in enumerate(notes)],
            "texts": [{"id": f"t_{n}", "page": "p_1", "panel": f"n_{p}", "bbox": [200, 1200 * p + 20, 500, 1200 * p + 120], "kind": "sfx", "order": 100 + n, "source_text": word,
                       "source_lang": "en", "confidence": 1.0} for n, (p, word) in enumerate(words)]})
        files.write_json(folder / "reading.json", {"reader": "handoff", "so_far": "", "problems": [], "panels": [PanelNote(**note).model_dump(mode="json") for note in notes],
                                                   "texts": [{"id": f"t_{n}", "kind": "sfx", "speaker": "", "english": word, "emotion": "neutral"} for n, (_, word) in enumerate(words)]})
        files.write_json(folder / "script.json", {
            "scenes": [{"id": "s_1", "place": "", "time": "", "mood": "calm"}], "silent": [],
            "beats": [{"id": f"b_{note['id']}", "scene": "s_1", "panels": [note["id"]], "function": note["function"], "action": note["action"]} for note in notes],
            "lines": [{"id": f"l_{i}", "text_ids": [f"x_{i}"], "beat": f"b_n_{panel}", "speaker": who, "source_text": "a", "source_lang": "en", "text_en": "a", "emotion": "neutral", "cut": False}
                      for i, (panel, who, _) in enumerate(lines)]})
        steps = lambda long: [[round(t / 4, 3), "closed" if t % 6 == 5 else ("open", "half")[t % 2]] for t in range(int(long * 4))] + [[long, "closed"]]  # noqa: E731
        files.write_json(folder / "voice.json", {"lines": [{"id": f"l_{i}", "wav": "x.wav", "seconds": long, "onset": 0.01, "mouth": steps(long), "say": "a", "voice": "af_bella"}
                                                           for i, (_, _, long) in enumerate(lines)]})
        for note in notes:
            place = shots.canvas.of({"bbox": [0, 0, w, h]}, PanelNote(**note))
            entries, about = [{"id": "plate", "png": "plate.png", "depth": 0.5, "box": [0, 0, place.width, place.height], "role": "plate"}], {"cut": {}, "soft": {}, "left_out": []}
            for name, figure in shots.layers.names(PanelNote(**note).figures):
                if name not in out:
                    about["soft" if name in soft else "cut"][name] = 1.0
                    entries.append({"id": name, "png": f"{name}.png", "depth": 0.0, "box": place.box(figure.box), "role": "cast"})
            entries += [{"id": f"sfx_t_{n}", "png": "s.png", "depth": -0.02, "box": [100, 20, 400, 120], "role": "front"} for n, (p, _) in enumerate(words) if f"n_{p}" == note["id"]]
            files.write_json(folder / "art" / note["id"] / "layers.json", {"width": place.width, "height": place.height, "layers": entries})
            files.write_json(folder / "art" / note["id"] / "about.json", about)
        project = SimpleNamespace(folder=folder, settings={"title": "Test", "end_card": 0}, read=lambda name: files.read_json(folder / f"{name}.json"))
        monkeypatch.setattr(stages, "STAGES", {"shots": shots.STAGE})
        result = stages.run(project, "shots")
        assert result.status == "done", result.error
        project.plan = [Planned(**shot) for shot in stages.effective(project, "shots")["shots"]]
        return project
    return build


def person(who, x=500, **more):
    return {"who": who, "box": [x - 120, 150, x + 120, 980], "head": [x, 350], "neck": [x, 480], "chest": [x, 620], "motion": "talk",
            "mouth": {"x": x, "y": 420, "w": 25, "h": 20, "drawn": more.pop("drawn", "open")}, **more}


def spoken(plan) -> list[str]:
    return [line.id for shot in plan for line in shot.lines if line.at >= 0]


def test_every_line_and_every_beat_is_in_the_plan(make):
    project = make([{"figures": [person("ann", 200), person("bo", 800)]}, {}, {"figures": [person("ann")]}],
                   [(0, "ann", 2.0), (0, "bo", 2.5), (0, "ann", 1.0), (2, "ann", 3.0), (2, "narrator", 2.0)])
    assert spoken(project.plan) == [f"l_{i}" for i in range(5)]
    assert [shot.panels[0] for shot in project.plan] == sorted(shot.panels[0] for shot in project.plan) and {p for shot in project.plan for p in shot.panels} == {"n_0", "n_1", "n_2"}
    assert len({shot.id for shot in project.plan}) == len(project.plan) and all(shot.end and shot.function for shot in project.plan)


def test_speech_sets_the_length(make):
    shot, = make([{"figures": [person("ann")]}], [(0, "ann", 1.0), (0, "ann", 1.5), (0, "ann", 0.7)]).plan
    assert [line.at for line in shot.lines] == pytest.approx([0.20, 0.20 + 1.0 + 0.18, 0.20 + 1.0 + 0.18 + 1.5 + 0.18], abs=0.001)
    assert shot.lines[-1].at + 0.7 + 0.30 <= shot.seconds + 1e-6 < shot.lines[-1].at + 0.7 + 0.30 + FRAME
    assert shot.seconds * 24 == pytest.approx(round(shot.seconds * 24), abs=1e-4), "a whole number of frames"


def test_a_page_without_words_still_takes_its_time(make):
    plan = make([{}, {"look": [[200, 500], [500, 500], [900, 500]]}, {"figures": [person("ann", motion="drop_through")]}, {"camera": "hold"}]).plan
    assert all(1.6 - 1e-6 <= shot.seconds <= 4.0 + 1e-6 for shot in plan) and {shot.panels[0] for shot in plan} == {"n_0", "n_1", "n_2", "n_3"}


def test_a_long_speech_is_split_at_a_pause(make):
    project = make([{"figures": [person("ann")]}], [(0, "ann", 15.0)])                  # 40 words
    plan = project.plan
    assert len(plan) >= 2 and all(shot.seconds <= 9 for shot in plan) and spoken(plan) == ["l_0"]
    since = plan[0].seconds - plan[0].lines[0].at
    assert plan[1].lines[0].id == "l_0" and plan[1].lines[0].at == pytest.approx(-since, abs=0.001), "the same line goes on"
    mouth = project.read("voice")["lines"][0]["mouth"]
    assert next(state for at, state in reversed(mouth) if at <= since + 1e-6) == "closed", "the cut is in a pause"
    assert sum(shot.seconds for shot in plan) == pytest.approx(15.5, abs=0.1)


def test_many_lines_in_one_panel_become_several_shots_that_look_different(make):
    plan = make([{"figures": [person("ann")]}], [(0, "ann", 3.0)] * 5).plan
    assert len(plan) >= 3
    for a, b in zip(plan, plan[1:]):
        last, first = a.camera[-1], b.camera[0]
        assert max(last.w, first.w) / min(last.w, first.w) >= 1.2 or abs(last.x - first.x) >= 0.25 * first.w, (a.id, b.id)


def test_the_picture_goes_to_the_one_who_speaks(make):
    plan = make([{"figures": [person("ann", 150), person("bo", 850)]}], [(0, "ann", 2.5), (0, "bo", 2.5), (0, "ann", 2.5)]).plan
    assert [shot.lines[0].id for shot in plan] == ["l_0", "l_1", "l_2"]
    assert plan[1].camera[-1].x > 1300 and plan[2].camera[-1].x < 900


def test_every_view_lies_on_the_art_and_is_not_blown_up(make):
    looks = [[0, 0], [1000, 1000]]
    project = make([{"figures": [person("ann", 80), person("bo", 930)], "look": looks, "camera": way} for way in ("auto", "push", "pull", "left", "right", "up", "down", "hold", "reveal")],
                   [(i, who, 2.0) for i in range(9) for who in ("ann", "bo")])
    for shot in project.plan:
        for key in shot.camera:
            assert 800 <= key.w <= shot.art_size[0] + 1 and key.w / 2 - 1 <= key.x <= shot.art_size[0] - key.w / 2 + 1, shot
            assert key.w * 9 / 32 - 1 <= key.y <= shot.art_size[1] - key.w * 9 / 32 + 1, shot
        assert len(shot.camera) > 1 and shot.camera[0] != shot.camera[-1], "something always moves a little"


def test_a_blow_comes_before_the_words_and_is_heard_when_it_is_seen(make):
    dragon = {"who": "dragon", "box": [70, 200, 520, 720], "head": [215, 470], "motion": "strike"}
    hero = {"who": "ann", "box": [600, 300, 890, 880], "head": [755, 470], "motion": "recoil"}
    project = make([{"figures": [dragon, hero], "impact": [262, 592], "sounds": [{"kind": "roar", "at": 0}, {"kind": "explosion", "at": 0.16}], "mood": "action"}], [(0, "ann", 1.0), (0, "ann", 4.0)])
    first = project.plan[0]
    hit = next(fx for fx in first.params["fx"] if fx["type"] == "impact")
    assert first.lines[0].at > hit["at"] + 0.3
    sounds = {sound.kind: sound.at for sound in first.sounds}
    assert abs(sounds["explosion"] - hit["at"]) <= FRAME and sounds["roar"] <= 0.1
    moves = first.params["cast"]
    assert min(key["t"] for key in moves["dragon"]["move"] if key["t"] > 0) < hit["at"] - 0.2, "it winds up first"
    assert moves["ann"]["move"][-1].get("rot", 0) == pytest.approx(0, abs=3), "and she ends as she was drawn"
    assert all(fx["type"] != "impact" for shot in project.plan[1:] for fx in shot.params["fx"]), "it happens once"


def test_mouths_move_only_with_their_own_words(make):
    shot, = make([{"figures": [person("ann", 400), person("bo", 600, drawn="closed")]}], [(0, "ann", 2.0)]).plan
    ann, bo = shot.params["cast"]["ann"], shot.params["cast"]["bo"]
    assert bo["mouth"] == [[0.0, "closed"]]
    opened = [at for at, state in ann["mouth"] if state != "closed"]
    assert opened[0] == pytest.approx(0.20, abs=FRAME) and max(opened) < 2.2 and ann["mouth"][-1][1] == "closed"


@pytest.mark.parametrize("kind", ["thought", "narration"])
def test_lips_stay_closed_while_someone_thinks_or_tells(make, kind):
    """Someone tells the story over pictures of themselves. The voice is theirs, but nobody says it in the picture."""
    project = make([{"figures": [person("ann", 150, drawn="closed"), person("bo", 850)]}], [(0, "ann", 2.5)])
    files.write_json(project.folder / "edits/reading.json", {"texts": {}})
    reading = project.read("reading")
    files.write_json(project.folder / "reading.json", {**reading, "texts": [{"id": "x_0", "kind": kind, "speaker": "ann", "english": "a", "emotion": "neutral"}]})
    assert stages.run(project, "shots").status == "done"
    shot, = [Planned(**shot) for shot in stages.effective(project, "shots")["shots"]]
    assert shot.lines[0].id == "l_0" and shot.params["cast"]["ann"]["mouth"] == [[0.0, "closed"]]
    assert shot.camera[-1].x < 1100, "the picture still shows who thinks"


def test_a_figure_without_a_clean_cut_hardly_moves(make):
    project = make([{"figures": [person("ann", 300, motion="shout"), person("bo", 700, motion="fly")]}], [(0, "ann", 2.0)], soft=("ann",), out=("bo",))
    for shot in project.plan:
        assert "bo" not in shot.params["cast"]
        assert all(abs(key.get("x", 0)) < 14 and abs(key.get("y", 0)) < 14 and 0.98 < key.get("sy", 1) < 1.02 for key in shot.params["cast"]["ann"].get("move", []))


def test_a_drawn_sound_word_is_heard_and_appears_then(make):
    shot = make([{}], words=[(0, "BOOM")]).plan[0]
    sound = next(s for s in shot.sounds if s.kind == "impact")
    keys = shot.params["cast"]["sfx_t_0"]["move"]
    grown = next(key["t"] for key in keys if key.get("sx", 1) >= 1)
    assert sound.at <= grown <= sound.at + 0.2 and keys[0]["sx"] < 0.01


def test_a_drawn_sound_word_is_seen_whole(make):
    for camera in ("auto", "push", "hold"):
        project = make([{"camera": camera, "figures": [person("ann", 1500 // 2.2)]}], [(0, "ann", 1.5)], words=[(0, "BOOM")])
        shot = next(shot for shot in project.plan if any(sound.kind == "impact" for sound in shot.sounds))
        for key in shot.camera:
            assert key.x - key.w / 2 <= 100 and key.x + key.w / 2 >= 400 and key.y - key.w * 9 / 32 <= 20, (camera, key)


def test_every_shot_can_be_rendered(make):
    motions = PanelNote.model_fields["figures"].annotation.__args__[0].model_fields["motion"].annotation.__args__
    air = [["snow"], ["rain"], ["embers", "fire"], ["dust"], ["smoke", "wind"]]
    notes = [{"figures": [person("ann", motion=motion)], "air": air[i % 5], "impact": [500, 500] if i % 3 == 0 else None, "smoke": [[300, 300]], "mood": ("tense", "action", "eerie")[i % 3],
              "lights": [{"x": 100, "y": 100, "r": 90, "rays": 45}]} for i, motion in enumerate(motions)]
    project = make(notes, [(i, "ann", 1.5) for i in range(0, len(motions), 2)])
    for shot in project.plan:
        Shot(id=shot.id, seconds=shot.seconds, camera=shot.camera, cadence=shot.cadence, params=shot.params, seed=shot.seed)       # known effects, safe flashes
        keys = shot.params["cast"].get("ann", {}).get("move", [])
        assert [key["t"] for key in keys] == sorted({key["t"] for key in keys}), (shot.id, keys)
        assert all(0 <= sound.at < shot.seconds for sound in shot.sounds)


def test_a_wrong_plan_is_refused_with_the_shot_and_the_field(make):
    project = make([{"figures": [person("ann")]}], [(0, "ann", 1.0), (0, "ann", 1.0)])
    data = stages.effective(project, "shots")

    def problems(change):
        plan = [Planned(**shot) for shot in data["shots"]]
        change(plan)
        return " / ".join(shots.validate(plan, project))
    shot = data["shots"][0]["id"]
    assert problems(lambda plan: None) == ""
    assert f"{shot}: end" in problems(lambda plan: setattr(plan[0], "end", " "))
    assert "l_1" in problems(lambda plan: plan[0].lines.pop())
    assert "l_0" in problems(lambda plan: plan[0].lines.append(plan[0].lines[0]))
    assert f"{shot}: seconds" in problems(lambda plan: setattr(plan[0], "seconds", 1.0))
    assert "b_n_0" in problems(lambda plan: plan.clear())
    assert f"{shot}: lines" in problems(lambda plan: setattr(plan[0].lines[1], "at", 0.5))


def test_corrections_win_and_stay(make):
    project = make([{}, {}])
    shot = project.plan[1]
    files.write_json(project.folder / "edits/shots.json", {"shots": {shot.id: {"seconds": 2.0}}})
    assert stages.effective(project, "shots")["shots"][1]["seconds"] == 2.0
    assert stages.run(project, "shots").status == "skipped"


# ---- tiers

def planned(make, **note):
    return make([{"key": True, "figures": [person("ann")], **note}], [(0, "ann", 2.0)]).plan[0]


def test_ai_video_is_never_chosen_while_it_is_off(make):
    shot = planned(make)
    assert shot.tier == "B" and tiers.choose(shot, {}) == "B" and tiers.choose(shot, {"kaggle": False, "quota": 9, "keyframes": {shot.id}}) == "B"
    ready = {"kaggle": True, "quota": 1, "keyframes": {shot.id}, "shots": 12, "chosen": 0}
    assert tiers.choose(shot, ready) == "A"
    for missing in ({"quota": 0}, {"keyframes": set()}, {"chosen": 2}):
        assert tiers.choose(shot, ready | missing) == "B"
    assert tiers.choose(shot.model_copy(update={"seconds": 6.0}), ready) == "B" and tiers.choose(shot.model_copy(update={"key": False}), ready) == "B"


def test_the_simple_renderer_takes_drafts_and_still_pictures(make):
    shot = planned(make)
    assert tiers.choose(shot, {"draft": True}) == "C"
    still = make([{"camera": "hold"}]).plan[0]
    assert tiers.choose(still, {}) == "C" and still.tier == "C"


def test_the_risk_grows_with_what_happens(make):
    calm = tiers.score(make([{}]).plan[0])
    fight = tiers.score(make([{"impact": [500, 500], "figures": [person("ann", 200, motion="strike"), person("bo", 500, motion="recoil"), person("cy", 800)]}], [(0, "ann", 5.0)]).plan[0])
    assert 0 <= calm <= 3 and 9 <= fight <= 18


@pytest.mark.parametrize("size", [(350, 500), (500, 600), (600, 450), (1100, 350), (650, 700), (1000, 500), (1200, 1200)])
@pytest.mark.parametrize("lines", [0, 1, 3])
def test_small_panels_get_a_plan_too(make, size, lines):
    """Most comics on the web are not 2400 pixels wide."""
    for people in ([], [person("ann")]):
        plan = make([{"figures": people}], [(0, "ann", 3.0)] * lines, size=size).plan
        for shot in plan:
            assert shot.camera[0] != shot.camera[-1], "something always moves a little"


def seen(plan, axis: int) -> tuple[float, float]:
    """From where to where the camera looks along one side of the picture, as parts of it."""
    size, half = plan[0].art_size[axis], (0.5, 9 / 32)[axis]
    keys = [key for shot in plan for key in shot.camera]
    return min((key.x, key.y)[axis] - half * key.w for key in keys) / size, max((key.x, key.y)[axis] + half * key.w for key in keys) / size


@pytest.mark.parametrize("size, axis", [((1600, 2400), 1), ((800, 2400), 1), ((2400, 700), 0)])
@pytest.mark.parametrize("lines", [0, 1, 3])
def test_a_long_picture_is_seen_from_end_to_end(make, size, axis, lines):
    """Without notes from a reader nobody knows what matters, so nothing is left out."""
    plan = make([{}], [(0, "narrator", 3.0)] * lines, size=size).plan
    first, last = seen(plan, axis)
    assert first < 0.03 and last > 0.97, (first, last)
    way = [(shot.camera[0].x, shot.camera[0].y)[axis] for shot in plan]
    assert way == sorted(way) and (plan[-1].camera[-1].x, plan[-1].camera[-1].y)[axis] > way[0], "in the order in which it is read"
    assert all(1.6 - 1e-6 <= shot.seconds <= 4.0 + 1e-6 for shot in plan) or lines


@pytest.mark.parametrize("camera, looks, size", [("up", [[500, 850], [500, 150]], (850, 2500)), ("down", [[500, 100], [400, 500], [500, 900]], (850, 2500)), ("right", [[100, 500], [900, 500]], (2400, 500))])
@pytest.mark.parametrize("lines", [[], [(0, "", 0.9)]])
def test_the_camera_never_races_through_a_long_picture(make, camera, looks, size, lines):
    """A short line must not push the camera through a tall picture of a strip in half a second."""
    shot = make([{"camera": camera, "look": looks}], lines, size=size).plan[0]
    for a, b in zip(shot.camera, shot.camera[1:]):
        assert ((a.x - b.x) ** 2 + (a.y - b.y) ** 2) ** 0.5 / b.w <= 0.5 * (b.t - a.t) + 0.02, (a, b)
    assert shot.seconds <= 7.5


def test_a_long_picture_of_a_manga_is_seen_from_the_right(make):
    plan = make([{}], size=(2400, 700), direction="rtl").plan
    assert plan[0].camera[0].x > plan[-1].camera[-1].x


@pytest.mark.parametrize("camera", ["auto", "left", "right", "up", "down", "push", "pull", "reveal"])
def test_a_cut_to_another_view_keeps_the_stops_of_the_camera(make, monkeypatch, camera):
    """Only the first view gives way, or a blow loses its hold and a long look its places."""
    wanted, views = [], shots.Panel.views

    def seen_views(self, *args):
        wanted.append(keys := views(self, *args))
        return [dict(key) for key in keys]
    monkeypatch.setattr(shots.Panel, "views", seen_views)
    for size in ((900, 600), (2200, 1100)):
        wanted.clear()
        plan = make([{"camera": camera, "look": [[100, 500], [500, 500], [900, 500]], "impact": [500, 500]}], [(0, "ann", 5.0)] * 4, size=size).plan
        assert len(plan) > 2 and [[key["t"] for key in keys] for keys in wanted] == [[key.t for key in shot.camera] for shot in plan]
