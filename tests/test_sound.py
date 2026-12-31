"""Sound words, made effects, and the mix: in time, loud enough, and quiet under speech."""
import tomllib
from types import SimpleNamespace

import numpy as np
import pytest
import yaml

from animecreator import ROOT, files, timeline
from animecreator.schema import Planned
from animecreator.sound import mix, sfx, voice

RATE = voice.RATE


@pytest.mark.parametrize("word, kind", [("ドン", "impact"), ("쾅", "impact"), ("BOOM", "impact"), ("BOOOOM!!", "impact"), ("ドドドドド", "rumble"), ("Cock-a-doodle-dooooo!!!", "rooster")])
def test_sound_words(word, kind):
    assert sfx.for_word(word, "") == kind


def test_an_unknown_word_is_no_effect():
    assert sfx.for_word("Xylqua", "en") is None


KINDS = sorted(tomllib.loads((ROOT / "config/sfx_words.toml").read_text(encoding="utf-8")))


@pytest.mark.parametrize("kind", KINDS)
def test_every_effect_can_be_made(kind):
    sound = sfx.make(kind, seed=3)
    assert sound.dtype == np.float32 and sound.ndim == 1 and 0.05 * RATE < len(sound) < 6 * RATE
    assert 0.3 < np.abs(sound).max() <= 1.0 and np.isfinite(sound).all() and abs(sound[-1]) < 0.02, "it ends in silence, without a click"
    assert (sound == sfx.make(kind, seed=3)).all(), "the same seed gives the same sound"
    assert np.flatnonzero(np.abs(sound) > 0.05 * np.abs(sound).max())[0] < RATE / 24 * 2.5, "it starts at once"


def test_a_blow_is_loudest_at_its_start():
    for kind in ("impact", "explosion", "crash", "pop", "door"):
        sound = np.abs(sfx.make(kind))
        assert sound[:RATE // 24].max() > 0.6 * sound.max(), kind


# ---- the mix

def tone(seconds, f=180):
    t = np.arange(int(RATE * seconds)) / RATE
    return (0.14 * np.sin(2 * np.pi * f * t) * (0.75 + 0.25 * np.sin(2 * np.pi * 4 * t))).astype(np.float32)


@pytest.fixture(scope="module")
def film(tmp_path_factory):
    """Three shots: 4 s with speech from 1 s to 3 s, 3 s with a blow at 1 s, 5 s without anything."""
    folder = tmp_path_factory.mktemp("film")
    voice.write(folder / "audio/voice/a.wav", tone(2.0))
    files.write_json(folder / "voice.json", {"lines": [{"id": "l_1", "wav": "audio/voice/a.wav", "seconds": 2.0, "onset": 0.0, "mouth": []}]})
    files.write_json(folder / "script.json", {"lines": [{"id": "l_1", "emotion": "neutral"}]})
    files.write_json(folder / "read.json", {"texts": [{"id": "t_9", "source_text": "Xylqua", "source_lang": "en"}]})
    files.write_json(folder / "reading.json", {"texts": [{"id": "t_9", "kind": "sfx", "english": ""}]})

    def shot(n, seconds, **more):
        return Planned(**{"id": f"sh_{n}", "number": n, "panels": ["n_1"], "beats": [], "function": "f", "start": "s", "action": "a", "end": "e", "size": "wide", "seconds": seconds,
                          "camera": [{"x": 1, "y": 1, "w": 1}], "art_size": (2, 2), "bed": "wind", "mood": "calm", **more}).model_dump(mode="json")
    files.write_text(folder / "shots.yaml", yaml.safe_dump({"shots": [shot(1, 4.0, lines=[{"id": "l_1", "at": 1.0}]), shot(2, 3.0, sounds=[{"kind": "impact", "at": 1.0}, {"kind": "kazoo", "at": 2.0}]), shot(3, 5.0, mood="action", bed="none")]}))
    project = SimpleNamespace(folder=folder, settings={"end_card": 2.0, "music": True}, read=lambda name: files.read_json(folder / f"{name}.json"))
    project.report = mix.run(project)
    return project


def test_the_film_is_as_loud_as_it_should_be(film):
    assert film.report.lufs == pytest.approx(-14, abs=1) and film.report.peak < -1
    sound, rate = voice.read(film.folder / "audio/mix.wav")
    assert rate == RATE and sound.shape == (14 * RATE, 2), "as long as the picture: 4 + 3 + 5 seconds and the end card"


def test_music_and_ambience_go_down_under_speech(film):
    assert film.report.duck_db >= 8
    assert mix.check(film) == []


def test_an_effect_is_heard_in_its_frame(film):
    sound = np.abs(voice.read(film.folder / "audio/mix.wav")[0]).max(axis=1)
    around = sound[int(4.8 * RATE):int(5.2 * RATE)]
    first = np.flatnonzero(around > 4 * np.median(around[:RATE // 10]))[0] / RATE + 4.8
    assert abs(first - 5.0) <= 1 / 24


def test_what_could_not_be_heard_is_listed(film):
    report = files.read_json(film.folder / "mix.json")
    assert any("kazoo" in entry for entry in report["left_out"]) and any("Xylqua" in entry for entry in report["left_out"])


def test_the_voices_lie_in_a_track_of_their_own(film):
    sound = voice.read(film.folder / "audio/voices.wav")[0]
    assert np.abs(sound[int(1.1 * RATE):int(2.9 * RATE)]).max() > 0.05 and np.abs(sound[int(3.1 * RATE):]).max() < 1e-3


def test_times_of_the_film(film):
    times = timeline.of(film)
    assert times.starts == {"sh_1": 0, "sh_2": 96, "sh_3": 168} and times.frames == 14 * 24 and times.card == 48


@pytest.mark.parametrize("bed", ["room", "wind", "fire", "swamp", "cave", "snow", "forest", "night", "sea", "city", "crowd", "rain"])
def test_every_ambience_can_be_made(bed):
    sound = mix.ambience(bed, 3 * RATE, np.random.default_rng(1))
    assert sound.shape == (3 * RATE, 2) and np.sqrt((sound ** 2).mean()) == pytest.approx(0.03, rel=0.3)
