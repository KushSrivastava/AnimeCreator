"""Mouths that follow the voice."""
import numpy as np

from animecreator.sound import voice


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
