"""Mouths that follow the voice."""
import numpy as np

from animecreator.sound import voice
from test_voice import engine, spoken  # noqa: F401 - engine is a fixture


def tone(hertz, start, end, seconds=1.0):
    t = np.arange(round(seconds * voice.RATE)) / voice.RATE
    return (0.3 * np.sin(2 * np.pi * hertz * t) * ((t >= start) & (t < end))).astype(np.float32)


def test_lips_follow_loudness_within_one_frame():
    lips = voice.lips(tone(200, 0.25, 0.625))
    is_open = [open_ > 0.3 for open_, _ in lips]
    first, last = is_open.index(True), len(is_open) - 1 - is_open[::-1].index(True)
    assert len(lips) == 24 and abs(first - 6) <= 1 and abs(last - 14) <= 1
    assert all(is_open[first:last + 1]) and lips[-1][0] == 0


def test_dark_sounds_make_round_lips_and_bright_ones_wide_lips():
    dark, bright = (np.mean([wide for open_, wide in voice.lips(tone(hertz, 0, 1)) if open_ > 0.3]) for hertz in (250, 2600))
    assert dark < 0.3 and bright > 0.7


def test_silence_keeps_the_mouth_shut():
    assert {open_ for open_, _ in voice.lips(np.zeros(voice.RATE, np.float32))} == {0.0}


def heard(wav) -> tuple[float, float]:
    """The height of the tone in hertz and the loudness of the loud parts in decibels."""
    sound, rate = voice.read(wav)
    level = voice._levels(sound, 0.02)
    return float(np.argmax(np.abs(np.fft.rfft(sound))) * rate / len(sound)), float(20 * np.log10(np.sqrt(np.mean(level[level > 0.15 * level.max()] ** 2))))


def test_a_feeling_changes_tone_and_loudness_and_stays_the_same_person(engine, tmp_path):  # noqa: F811
    tone, loud = {}, {}
    for emotion in ("neutral", "shout", "whisper", "sad", "surprised"):
        tone[emotion], loud[emotion] = heard(voice.speak([spoken("One two three.", emotion=emotion)], tmp_path)[0].wav)
    assert tone["sad"] < tone["neutral"] < tone["surprised"], tone
    assert max(tone.values()) / min(tone.values()) < 1.12, "more would be another person"
    assert loud["whisper"] < loud["sad"] < loud["neutral"] < loud["shout"] and 4 < loud["shout"] - loud["whisper"] < 7, loud


def test_a_calm_line_stays_as_it_was(engine, tmp_path):  # noqa: F811
    from animecreator import files
    line = spoken("Hello there.")
    assert voice.speak([line], tmp_path)[0].wav.stem == files.digest("voice 1", line.say, line.voice, 1.0, 1.0), "nothing is spoken again without need"
