"""Voices: only approved English lines are spoken, nothing is spoken twice, and mouths follow the sound."""
import subprocess
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from animecreator import english, files, stages
from animecreator.errors import AppError
from animecreator.schema import Line, Term
from animecreator.sound import voice
from animecreator.story import cast


def spoken(text: str, id="l_1", name="af_heart", terms=(), **more) -> english.SpokenLine:
    line = Line(id=id, text_ids=["t_1"], beat="b_1", speaker="ann", source_text=text, source_lang="en", text_en=text, emotion=more.pop("emotion", "neutral"))
    return english.approve(line, list(terms), voice=name, **more)


@pytest.fixture
def engine(monkeypatch):
    """Instead of the voice program: a tone of half a second for each word, with silence around it. Keeps what it was asked."""
    asked = []

    def say(jobs):
        for job in jobs:
            asked.append(job)
            t = np.arange(int(12000 * len(job["say"].split()))) / 24000
            tone = 0.2 * np.sin(2 * np.pi * 200 * t) * (np.sin(2 * np.pi * 2 * t) > -0.3)
            voice.write(voice.Path(job["out"]), np.concatenate([np.zeros(12000), tone, np.zeros(9000)]).astype(np.float32), 24000)
    monkeypatch.setattr(voice, "_run_engine", say)
    return asked


def test_a_plain_string_is_never_spoken(engine, tmp_path):
    with pytest.raises(TypeError):
        voice.speak(["ドン"], tmp_path)
    with pytest.raises(TypeError):
        voice.speak([spoken("Hello."), "Hello."], tmp_path)
    assert engine == []


def test_a_line_starts_at_once_and_its_length_is_right(engine, tmp_path):
    made = voice.speak([spoken("One two three.")], tmp_path)[0]
    sound, rate = voice.read(made.wav)
    assert rate == 48000 and abs(made.seconds - len(sound) / rate) < 0.001
    assert 1.3 < made.seconds < 1.6 and made.onset < 0.05, "silence at both ends is cut off"
    assert np.abs(sound).max() < 0.9


def test_nothing_is_spoken_twice(engine, tmp_path):
    voice.speak([spoken("Hello there.")], tmp_path)
    voice.speak([spoken("Hello there.", id="l_2")], tmp_path)
    assert len(engine) == 1
    for other in (spoken("Hello here."), spoken("Hello there.", name="am_puck"), spoken("Hello there.", speed=0.95), spoken("Hello there.", pitch=1.1), spoken("Hello there.", emotion="tired")):
        voice.speak([other], tmp_path)
    assert len(engine) == 6


def test_the_pronunciation_of_the_glossary_is_what_the_engine_gets(engine, tmp_path):
    voice.speak([spoken("Thyme!", terms=[Term(source="Thyme", english="Thyme", say="Time", type="name")])], tmp_path)
    assert engine[0]["say"] == "Time!"


def test_pitch_changes_the_tone_and_not_the_length(engine, tmp_path):
    low, high = (voice.speak([spoken("One two three.", pitch=p)], tmp_path)[0] for p in (1.0, 1.2))
    assert abs(low.seconds - high.seconds) < 0.1

    def tone(wav):
        sound, rate = voice.read(wav)
        return np.argmax(np.abs(np.fft.rfft(sound))) * rate / len(sound)
    assert tone(high.wav) / tone(low.wav) == pytest.approx(1.2, abs=0.03)


def test_the_mouth_follows_the_sound(engine, tmp_path):
    made = voice.speak([spoken("One two three four.")], tmp_path)[0]
    states = [state for _, state in made.mouth]
    assert {"open", "closed"} <= set(states) and states[-1] == "closed"
    times = [t for t, _ in made.mouth]
    assert times == sorted(times) and min(np.diff(times)) >= 1 / 12 - 0.001 and times[-1] <= made.seconds + 0.001


def test_the_stage_speaks_each_line_that_was_not_cut(engine, tmp_path, monkeypatch):
    folder = tmp_path / "film"
    line = {"text_ids": ["t_1"], "beat": "b_1", "speaker": "ann", "source_text": "x", "source_lang": "en", "emotion": "neutral"}
    files.write_json(folder / "script.json", {"scenes": [], "beats": [], "silent": [], "lines": [{**line, "id": "l_1", "text_en": "Hello."}, {**line, "id": "l_2", "text_en": "Bye.", "cut": True}]})
    files.write_json(folder / "cast.json", {"people": [{"id": "ann", "name": "Ann", "voice": "af_bella", "speed": 1.1, "pitch": 1.05}]})
    files.write_json(folder / "glossary.json", {"terms": []})
    monkeypatch.setattr(stages, "STAGES", {"voice": voice.STAGE})
    project = SimpleNamespace(folder=folder, settings={}, read=lambda name: files.read_json(folder / f"{name}.json"))
    result = stages.run(project, "voice")
    assert result.status == "done", result.error
    made = files.read_json(folder / "voice.json")["lines"]
    assert [line["id"] for line in made] == ["l_1"] and (folder / made[0]["wav"]).exists()
    assert engine[0]["voice"] == "af_bella" and stages.run(project, "voice").status == "skipped"


def test_many_people_get_different_voices():
    from collections import Counter
    from animecreator.schema import Person
    people = [Person(id=f"p{i}", name=str(i), gender=("female", "male")[i % 2], age=("child", "young", "adult", "old")[i % 4]) for i in range(16)]
    voices = cast._voices(people, Counter(), {"narrator": "bm_george", "voices": {}})
    assert len({name for name, _, _ in voices.values()}) == 17


def test_the_app_never_loads_the_gpl_part():
    done = subprocess.run([sys.executable, "-c", "import sys, importlib.util, animecreator.film; print('phonemizer' in sys.modules, importlib.util.find_spec('phonemizer') is None)"],
                          capture_output=True, encoding="utf-8")
    assert done.stdout.split() == ["False", "True"], done.stderr


def test_a_missing_voice_program_says_what_to_do(monkeypatch, tmp_path):
    monkeypatch.setattr(voice, "PYTHON", tmp_path / "python.exe")
    with pytest.raises(AppError) as error:
        voice.speak([spoken("Hello.")], tmp_path)
    assert error.value.code == "voice_missing" and "setup.ps1" in error.value.next_step


@pytest.mark.models
def test_the_real_voice_speaks(tmp_path):
    made = voice.speak([spoken("Well? Impressed, aren't you?", name="af_bella"), spoken("Not really.", id="l_2", name="bf_emma")], tmp_path)
    assert 1.0 < made[0].seconds < 3.5 and 0.3 < made[1].seconds < 1.8
