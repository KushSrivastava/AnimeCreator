"""Sound effects: which effect a drawn sound word stands for, and how it is made. All sounds are arithmetic, so nobody owns them."""
import re
import sys
import tomllib
import unicodedata
from functools import lru_cache

import numpy as np

from animecreator import ROOT

RATE, VENDOR = 48000, ROOT / "src/animecreator/vendor/anime_director"


def _short(word: str) -> str:
    """BOOOM!! becomes bom, and ドドドド becomes ド, so that every length of a word is found."""
    word = unicodedata.normalize("NFKC", word).lower()
    word = "".join(chr(ord(c) + 96) if "ぁ" <= c <= "ゖ" else c for c in word)           # hiragana to katakana
    word = re.sub(r"[\W_ーっッ]", "", word)
    return re.sub(r"(.{1,3}?)\1+", r"\1", word)


@lru_cache(maxsize=1)
def _table() -> dict[str, str]:
    kinds = tomllib.loads((ROOT / "config/sfx_words.toml").read_text(encoding="utf-8"))
    table = {}
    for kind, words in kinds.items():
        for word in words:
            table.setdefault(re.sub(r"[\W_]", "", word).lower(), kind)
            table.setdefault(_short(word), kind)
    return table


def for_word(text: str, lang: str) -> str | None:
    """The effect for a sound word, or None for a word that is not known. The words of all languages lie in one table."""
    exact = re.sub(r"[\W_]", "", text).lower()
    return _table().get(exact) or _table().get(_short(text))


# ---- making them

@lru_cache(maxsize=1)
def tools():
    """The sound maker of the anime-director skill: noise, tones, envelopes, and most of the effects."""
    sys.path.insert(0, str(VENDOR))
    try:
        import soundtrack                               # noqa: PLC0415
    finally:
        sys.path.remove(str(VENDOR))
    return soundtrack


def _n(seconds: float) -> int:
    return int(RATE * seconds)


def _add(sound: np.ndarray, part: np.ndarray, at: float) -> None:
    start = _n(at)
    end = min(len(sound), start + len(part))
    if end > start:
        sound[start:end] += part[:end - start]


def _explosion(t, rng, seconds):
    n = _n(seconds or 2.4)
    deep = t.sine(95 * np.exp(-np.arange(n) / RATE * 5) + 30, n) * t.env(n, 0.002, 1.1, 3)
    return 1.5 * deep + t.band(t.noise(n, rng), 60, 1200) * t.env(n, 0.002, 1.3, 3.2) * 1.3 + t.band(t.noise(n, rng), 1200, 9000) * t.env(n, 0.001, 0.16)


def _crash(t, rng, seconds):
    n = _n(seconds or 1.8)
    sound = 0.9 * t.sine(120 * np.exp(-np.arange(n) / RATE * 12) + 45, n) * t.env(n, 0.002, 0.35) + 1.3 * t.band(t.noise(n, rng), 250, 7000) * t.env(n, 0.001, 0.2)
    for _ in range(16):                                 # pieces that fall and roll
        m, at = _n(0.2), float(rng.uniform(0.05, 1.2))
        _add(sound, (t.sine(rng.uniform(260, 1500), m) * 0.5 + t.band(t.noise(m, rng), 500, 4000)) * t.env(m, 0.001, 0.06) * float(rng.uniform(0.15, 0.55)) * (1.4 - at), at)
    return sound


def _rumble(t, rng, seconds):
    n = _n(seconds or 2.2)
    return t.band(t.noise(n, rng), 28, 150) * t.lfo(n, rng, 9, 0.35, 1) * np.minimum(1, np.arange(n) / _n(0.08)) * np.linspace(1, 0, n) ** 0.7


def _wind(t, rng, seconds):
    n = _n(seconds or 2.4)
    shape = np.minimum(1, np.arange(n) / _n(0.5)) ** 0.7 * np.linspace(1, 0, n) ** 0.8
    return (t.band(t.noise(n, rng), 180, 900) * t.lfo(n, rng, 2.2, 0.4, 1) + 0.4 * t.band(t.noise(n, rng), 900, 2400) * t.lfo(n, rng, 3, 0, 1)) * shape


def _splash(t, rng, seconds):
    n = _n(seconds or 1.3)
    sound = 1.2 * t.band(t.noise(n, rng), 350, 5200) * t.env(n, 0.004, 0.3) + t.sine(260 * np.exp(-np.arange(n) / RATE * 9) + 70, n) * t.env(n, 0.002, 0.16)
    for _ in range(22):                                 # drops
        m, f = _n(0.07), float(rng.uniform(700, 2300))
        _add(sound, t.sine(np.linspace(f, 1.7 * f, m), m) * t.env(m, 0.003, 0.03) * float(rng.uniform(0.1, 0.4)), float(rng.uniform(0.12, 1.05)))
    return sound


def _fire(t, rng, seconds):
    n = _n(seconds or 1.9)
    sound = t.band(t.noise(n, rng), 70, 900) * t.lfo(n, rng, 11, 0.5, 1) * np.minimum(1, np.arange(n) / _n(0.12)) * np.linspace(1, 0, n) ** 0.8 * 1.4
    for _ in range(26):
        m = _n(0.02)
        _add(sound, t.band(t.noise(m, rng), 1500, 9000) * t.env(m, 0.0005, 0.006) * float(rng.uniform(0.3, 1.1)), float(rng.uniform(0.05, 1.6)))
    return sound


def _voiced(t, rng, pitch, n, breath=0.25):
    """A throat: a buzz with many overtones and some air."""
    phase = 2 * np.pi * np.cumsum(pitch * (1 + 0.03 * t.lfo(n, rng, 24, -1, 1))) / RATE
    buzz = sum(np.sin(k * phase) / k ** 0.8 for k in range(1, 26))
    return (buzz / 3 + breath * t.noise(n, rng)).astype(np.float32)


def _roar(t, rng, seconds):
    n = _n(seconds or 1.9)
    u = np.linspace(0, 1, n)
    throat = _voiced(t, rng, 78 + 46 * np.sin(np.pi * np.minimum(1, 1.5 * u)) - 26 * u, n, 0.9) * (0.62 + 0.38 * np.sign(np.sin(2 * np.pi * 31 * np.arange(n) / RATE)))
    shape = np.minimum(1, np.arange(n) / _n(0.09)) * np.clip((1 - u) / 0.45, 0, 1) ** 1.3
    return (t.band(throat, 70, 520) * 1.3 + t.band(throat, 620, 1500) * (0.4 + np.sin(np.pi * u)) + 0.5 * t.band(throat, 1500, 3800)) * shape


def _rooster(t, rng, seconds):
    n = _n(seconds or 1.95)
    at = np.arange(n) / RATE
    k = 1.95 * RATE / n
    pitch = np.interp(at * k, [0, 0.1, 0.17, 0.2, 0.32, 0.36, 0.46, 0.56, 0.72, 1.35, 1.75, 1.95], [430, 620, 560, 640, 700, 660, 800, 890, 930, 900, 690, 520])
    loud = np.interp(at * k, [0, 0.02, 0.13, 0.17, 0.2, 0.3, 0.34, 0.37, 0.46, 0.5, 0.55, 0.7, 1.4, 1.95], [0, 0.8, 0.7, 0.05, 0.8, 0.7, 0.05, 0.8, 0.8, 0.1, 0.9, 1, 0.85, 0])
    throat = _voiced(t, rng, pitch * (1 + 0.012 * np.sin(2 * np.pi * 27 * at)), n, 0.12)
    return (t.band(throat, 500, 1500) + 0.9 * t.band(throat, 1700, 3400) + 0.2 * t.band(throat, 3400, 7000)) * loud


def _pop(t, rng, seconds):
    n = _n(seconds or 0.24)
    return t.sine(np.geomspace(880, 190, n), n) * t.env(n, 0.001, 0.07) + 0.5 * t.band(t.noise(n, rng), 700, 6000) * t.env(n, 0.0005, 0.02)


def _click(t, rng, seconds):
    n, sound = _n(0.16), np.zeros(_n(0.16), np.float32)
    for at, loud in ((0, 1), (0.055, 0.6)):
        _add(sound, (t.band(t.noise(n, rng), 1800, 9000) + 0.6 * t.sine(2100, n)) * t.env(n, 0.0005, 0.012) * loud, at)
    return sound


OWN = {"explosion": _explosion, "crash": _crash, "rumble": _rumble, "wind": _wind, "splash": _splash, "fire": _fire, "roar": _roar, "rooster": _rooster, "pop": _pop, "click": _click}


def make(kind: str, seconds: float | None = None, seed: int = 1) -> np.ndarray:
    """One effect, mono at 48 kHz, loudest at 0.9. A ValueError says that the kind is not known."""
    t, rng = tools(), np.random.default_rng(seed)
    if kind in OWN:
        sound = OWN[kind](t, rng, seconds)
    elif kind in t.SFX:
        sound = t.sfx(kind, rng, seconds)
    else:
        raise ValueError(f"there is no effect '{kind}'")
    sound = np.asarray(sound, np.float32).copy()
    fade = min(len(sound) // 4, _n(0.03))
    sound[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    return sound * np.float32(0.9 / max(1e-6, np.abs(sound).max()))
