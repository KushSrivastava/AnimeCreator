"""The finished sound keeps its peak below the limit in the film too, where it is compressed."""
import numpy as np
import soundfile

from animecreator.sound import mix


def test_the_peak_stays_below_the_limit_after_compression(tmp_path):
    rng, n = np.random.default_rng(3), 8 * mix.RATE
    sound = rng.normal(0, 0.09, (n, 2))
    for at in range(0, n - 4000, mix.RATE // 3):              # hard hits, which AAC draws higher than they are
        sound[at:at + 4000] += (np.sign(rng.normal(0, 1, (4000, 1))) * np.exp(-np.arange(4000) / 700)[:, None]) * 0.45
    soundfile.write(tmp_path / "raw.wav", sound.astype(np.float32), mix.RATE, "FLOAT")
    lufs, peak = mix._master(tmp_path / "raw.wav", tmp_path / "mix.wav")
    mix._ffmpeg("-y", "-i", tmp_path / "mix.wav", "-c:a", "aac", "-b:a", "256k", tmp_path / "film.m4a")
    heard = mix.loudness(tmp_path / "film.m4a")
    assert heard[1] < -1 and peak < -1, (heard, peak)
    assert abs(heard[0] - mix.LOUD) < 1, heard
    assert not list(tmp_path.glob("*.new.*")), "nothing stays behind"
